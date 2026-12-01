import datetime
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _, ngettext
from django.views import generic
from django.contrib.auth import logout

from . import schedule_io
from .forms import (BusyTimeFormSet, CourseForm, IcsImportForm, JoinQueueForm, OfficeHoursCourseFilterForm, OfficeHoursForm,
                    QueueEntryStatusForm, ScheduleForm, ScheduleImportForm, ScheduleSessionFormSet,
                    SessionOverrideForm, ProfileProfessorUpdateForm, ProfileStudentUpdateForm, AccountDeleteForm)
from .models import (BusyTime, UserAccounts, Course, Schedule, OfficeHours, OfficeHourQueue, SessionOccurrence,
                     SessionOverride, busy_conflicts, busy_occurrences, schedule_overlaps)


def index(request):
    # Number of visits to this view, as counted in the session variable.
    num_visits = request.session.get('num_visits', 0)
    num_visits += 1
    request.session['num_visits'] = num_visits

    context = {
        'num_visits': num_visits,
    }
    return render(request, 'index.html', context=context)


def _profile_for(user):
    """The logged-in user's UserAccounts profile, or None if they don't have one."""
    try:
        return user.profile
    except UserAccounts.DoesNotExist:
        return None


def _office_hours_with_sessions():
    """Office hours with what's needed to list their courses, weekly sessions and meetings."""
    return (OfficeHours.objects
            .select_related('professor', 'schedule')
            .prefetch_related('courses', 'schedule__sessions__overrides'))


def _upcoming_entries(queue_entries):
    """Queue entries for meetings that haven't happened yet, soonest first, ready to display."""
    return (queue_entries.upcoming()
            .select_related('office_hours__professor', 'session', 'student')
            .prefetch_related('office_hours__courses', 'session__overrides')
            .order_by('occurrence_date', 'session__start_time', 'office_hours', 'session', 'queue_position'))


def _upcoming_occurrences(office_hours_list, days=14):
    """Every dated session in the next `days` days across several office hours, in time order."""
    found = [occurrence for office_hours in office_hours_list
             for occurrence in office_hours.upcoming_occurrences(days)]
    return sorted(found, key=lambda occurrence: (occurrence.date, occurrence.start_time))


class ProfessorListView(LoginRequiredMixin, generic.ListView):
    """Student search page: every professor, with their department."""
    model = UserAccounts
    context_object_name = 'professor_list'
    template_name = 'officeQueue/professor_list.html'
    paginate_by = 10

    def get_queryset(self):
        return (UserAccounts.objects
                .filter(role=UserAccounts.Role.PROFESSOR)
                .select_related('department'))


class AccountDetailView(generic.DetailView):
    """Profile view for a student or professor."""
    model = UserAccounts
    context_object_name = 'account'
    template_name = 'officeQueue/account_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        account = self.object
        if account.is_professor:
            context['upcoming_occurrences'] = _upcoming_occurrences(
                _office_hours_with_sessions().filter(professor=account))
        else:
            context['queue_entries'] = _upcoming_entries(account.queue_entries)
        return context


class CourseListView(LoginRequiredMixin, generic.ListView):
    model = Course
    paginate_by = 10

    def get_queryset(self):
        return Course.objects.select_related('professor', 'department')


class CourseDetailView(generic.DetailView):
    model = Course

    def get_queryset(self):
        return Course.objects.prefetch_related(
            Prefetch('office_hours', queryset=_office_hours_with_sessions()))


class OfficeHoursDetailView(generic.DetailView):
    """Office hours' courses, location and weekly sessions, with links to the upcoming dates."""
    context_object_name = 'office_hours'

    def get_queryset(self):
        return _office_hours_with_sessions()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        upcoming = self.object.upcoming_occurrences()
        # How many students are waiting or being helped at each upcoming date.
        counts = {
            (row['session'], row['session_date']): row['count']
            for row in (self.object.queue_entries
                        .filter(status__in=OfficeHourQueue.ACTIVE_STATUSES)
                        .upcoming()
                        .order_by()
                        .values('session', 'session_date')
                        .annotate(count=Count('pk')))
        }
        context['upcoming'] = [(occurrence, counts.get((occurrence.session.pk, occurrence.scheduled_date), 0))
                               for occurrence in upcoming]
        return context


def _get_occurrence(pk, session_pk, date):
    """The meeting of a session that regularly falls on `date`, or a 404 if there isn't one."""
    office_hours = get_object_or_404(OfficeHours.objects.select_related('professor', 'schedule'), pk=pk)
    session = get_object_or_404(office_hours.schedule.sessions, pk=session_pk)
    if not session.meets_on(date):
        raise Http404('These office hours do not meet on that date.')
    return SessionOccurrence(office_hours, session, date)


def session_detail(request, pk, session_pk, date):
    """One meeting of an office hours session: when and where it is, and who is in its queue."""
    occurrence = _get_occurrence(pk, session_pk, date)
    context = {
        'occurrence': occurrence,
        'queue_entries': occurrence.queue_entries.select_related('student'),
        'is_owner': occurrence.professor.user_id == request.user.id,
        'shared_with': occurrence.session.schedule.office_hours.exclude(pk=occurrence.office_hours.pk).count(),
    }
    return render(request, 'officeQueue/session_detail.html', context)


@login_required
@permission_required('officeQueue.change_schedule', raise_exception=True)
def change_session_date(request, pk, session_pk, date):
    """A professor moves, retimes, relocates or cancels one meeting of their office hours."""
    occurrence = _get_occurrence(pk, session_pk, date)
    if occurrence.professor != _profile_for(request.user):
        raise Http404('These are not your office hours.')
    if not occurrence.is_upcoming:
        messages.error(request, _('These office hours have already happened, so they can no longer be changed.'))
        return HttpResponseRedirect(occurrence.get_absolute_url())

    override = occurrence.override or SessionOverride(
        session=occurrence.session, original_date=occurrence.scheduled_date)
    if request.method == 'POST' and 'reset' in request.POST:
        if override.pk:
            override.delete()
        messages.success(request, _('These office hours are back on their regular schedule.'))
        return HttpResponseRedirect(occurrence.get_absolute_url())

    if request.method == 'POST':
        form = SessionOverrideForm(request.POST, instance=override, occurrence=occurrence)
        if form.is_valid():
            if form.matches_regular_meeting():
                if override.pk:
                    override.delete()
            else:
                form.save()
            messages.success(request, _('Saved the change to these office hours.'))
            data = form.cleaned_data
            if not data['is_cancelled']:
                _warn_about_overlaps(request, [
                    _('The %(date)s meeting overlaps %(busy)s.') % {
                        'date': date_format(data['date'], 'n/j'), 'busy': busy}
                    for busy in busy_conflicts(occurrence.professor, data['date'],
                                               data['start_time'], data['end_time'])])
            return HttpResponseRedirect(occurrence.get_absolute_url())
    else:
        form = SessionOverrideForm(instance=override, occurrence=occurrence)

    context = {
        'form': form,
        'occurrence': occurrence,
        'shared_with': occurrence.session.schedule.office_hours.exclude(pk=occurrence.office_hours.pk).count(),
    }
    return render(request, 'officeQueue/session_change.html', context)


class MyReservationsView(LoginRequiredMixin, generic.ListView):
    """A student's upcoming office hours reservations."""
    model = OfficeHourQueue
    context_object_name = 'queue_entries'
    template_name = 'officeQueue/my_reservations.html'
    paginate_by = 10

    def get_queryset(self):
        profile = _profile_for(self.request.user)
        if profile is None:
            return OfficeHourQueue.objects.none()
        return _upcoming_entries(profile.queue_entries)


class ProfessorQueueView(PermissionRequiredMixin, generic.ListView):
    """Live queue: students waiting in the logged-in professor's upcoming office hours."""
    model = OfficeHourQueue
    permission_required = 'officeQueue.can_manage_queue'
    context_object_name = 'queue_entries'
    template_name = 'officeQueue/professor_queue.html'
    paginate_by = 10

    def get_queryset(self):
        profile = _profile_for(self.request.user)
        if profile is None:
            return OfficeHourQueue.objects.none()
        # Ordered so each meeting's queue stays together, even when two meetings start at the same time.
        return _upcoming_entries(OfficeHourQueue.objects.filter(
            office_hours__professor=profile, status__in=OfficeHourQueue.ACTIVE_STATUSES))


class ProfessorRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        profile = _profile_for(self.request.user)
        return profile is not None and profile.is_professor


class MyOfficeHoursView(ProfessorRequiredMixin, generic.ListView):
    """A professor's own office hours, optionally filtered to one course."""
    model = OfficeHours
    context_object_name = 'office_hours_list'
    template_name = 'officeQueue/my_office_hours.html'
    paginate_by = 20

    def get_queryset(self):
        profile = _profile_for(self.request.user)
        # Bound to the query string so the filter applies as soon as a course is chosen.
        self.filter_form = OfficeHoursCourseFilterForm(self.request.GET or None, professor=profile)
        office_hours = self.filter_form.filter(_office_hours_with_sessions().filter(professor=profile))
        active_count = (OfficeHourQueue.objects
                        .filter(office_hours=OuterRef('pk'), status__in=OfficeHourQueue.ACTIVE_STATUSES)
                        .upcoming()
                        .order_by().values('office_hours').annotate(count=Count('pk')).values('count'))
        return (office_hours
                .annotate(active_count=Coalesce(Subquery(active_count), 0))
                # Meta.ordering isn't applied to aggregate queries, so order explicitly.
                .order_by('-schedule__start_date', 'pk'))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filter_form'] = self.filter_form
        context['is_filtered'] = bool(self.request.GET.get('course'))
        return context


# --- Forms ---------------------------------------------------------------

@login_required
def join_queue(request, pk, session_pk, date):
    """A student adds themselves to the end of one office hours session's queue."""
    occurrence = _get_occurrence(pk, session_pk, date)
    student = _profile_for(request.user)

    if request.method == 'POST':
        form = JoinQueueForm(request.POST, occurrence=occurrence, student=student)
        if form.is_valid():
            last = occurrence.queue_entries.aggregate(Max('queue_position'))['queue_position__max']
            # Queue entries keep the regular date, even when this one meeting was moved.
            OfficeHourQueue.objects.create(
                office_hours=occurrence.office_hours, session=occurrence.session,
                session_date=occurrence.scheduled_date, student=student,
                question=form.cleaned_data['question'], queue_position=(last or 0) + 1)
            return HttpResponseRedirect(reverse('my-reservations'))
    else:
        form = JoinQueueForm(occurrence=occurrence, student=student)

    context = {'form': form, 'occurrence': occurrence}
    return render(request, 'officeQueue/join_queue.html', context)


@login_required
@permission_required('officeQueue.can_manage_queue', raise_exception=True)
def update_queue_entry(request, pk):
    """A professor updates the status of a student in one of their own queues."""
    # Filtering by professor means other professors' entries are a 404.
    entry = get_object_or_404(
        OfficeHourQueue.objects.select_related('student', 'office_hours', 'session'),
        pk=pk, office_hours__professor=_profile_for(request.user))

    if request.method == 'POST':
        form = QueueEntryStatusForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect(reverse('my-queue'))
    else:
        form = QueueEntryStatusForm(instance=entry)

    context = {'form': form, 'entry': entry}
    return render(request, 'officeQueue/queue_entry_update.html', context)


class OwnedByProfessorMixin:
    """Limit a view to the logged-in professor's own objects (others get a 404)."""

    def get_queryset(self):
        return super().get_queryset().filter(professor=_profile_for(self.request.user))


class ScheduleSessionsMixin:
    """Create or edit a schedule together with its weekly sessions and busy times."""
    model = Schedule
    form_class = ScheduleForm

    def get_busy_formset(self, instance=None):
        data = self.request.POST if self.request.method == 'POST' else None
        return BusyTimeFormSet(data, instance=instance or self.object, prefix='busy',
                               form_kwargs={'professor': _profile_for(self.request.user)})

    def get_session_formset(self):
        if self.request.method == 'POST':
            return ScheduleSessionFormSet(self.request.POST, instance=self.object, prefix='sessions')
        # ?weekday=N (0 = Monday), e.g. from a day's + button on the calendar, starts a new row on that day.
        weekday = self.request.GET.get('weekday', '')
        if weekday not in [str(day) for day in range(7)]:
            return ScheduleSessionFormSet(instance=self.object, prefix='sessions')
        formset = ScheduleSessionFormSet(instance=self.object, prefix='sessions',
                                         initial=[{'day_of_week': int(weekday)}])
        if formset.initial_form_count():
            formset.extra = 1  # a blank row after the saved sessions, for the initial day to go in
        return formset

    def get_context_data(self, **kwargs):
        if 'session_formset' not in kwargs:
            kwargs['session_formset'] = self.get_session_formset()
        if 'busy_formset' not in kwargs:
            kwargs['busy_formset'] = self.get_busy_formset()
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        form.instance.professor = _profile_for(self.request.user)
        formset = ScheduleSessionFormSet(self.request.POST, instance=form.instance, prefix='sessions')
        busy_formset = self.get_busy_formset(instance=form.instance)
        if not (formset.is_valid() & busy_formset.is_valid()):  # & so both show their errors
            return self.render_to_response(self.get_context_data(
                form=form, session_formset=formset, busy_formset=busy_formset))
        # Saved sessions moving to a different day, and the day each one is moving from.
        old_days = {session_form.instance.pk: session_form.initial['day_of_week']
                    for session_form in formset.initial_forms
                    if 'day_of_week' in session_form.changed_data and session_form not in formset.deleted_forms}
        moved = cancelled = 0
        with transaction.atomic():
            self.object = form.save()
            formset.instance = self.object
            for session in formset.save():
                if session.pk in old_days:
                    session_moved, session_cancelled = session.reschedule_from(old_days[session.pk])
                    moved += session_moved
                    cancelled += session_cancelled
            busy_formset.instance = self.object
            busy_formset.save()
            cancelled += self.object.cancel_entries_outside_dates()
        _warn_about_overlaps(self.request, schedule_overlaps(self.object))
        if moved:
            messages.info(self.request, ngettext(
                'Moved %(count)d queue entry to its session\'s new day.',
                'Moved %(count)d queue entries to their sessions\' new days.', moved) % {'count': moved})
        if cancelled:
            messages.warning(self.request, ngettext(
                'Cancelled %(count)d queue entry that no longer falls within the schedule.',
                'Cancelled %(count)d queue entries that no longer fall within the schedule.',
                cancelled) % {'count': cancelled})
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        formset, busy_formset = self.get_session_formset(), self.get_busy_formset()
        # So the sessions' and busy times' errors show alongside the schedule's.
        formset.is_valid()
        busy_formset.is_valid()
        return self.render_to_response(self.get_context_data(
            form=form, session_formset=formset, busy_formset=busy_formset))


MAX_OVERLAP_WARNINGS = 5


def _warn_about_overlaps(request, problems):
    """Tell the professor about office hours that overlap their busy times (they're still saved)."""
    for problem in problems[:MAX_OVERLAP_WARNINGS]:
        messages.warning(request, _('Heads up: %(problem)s Students will see you as busy then.') % {
            'problem': problem})
    if len(problems) > MAX_OVERLAP_WARNINGS:
        messages.warning(request, _('…and %(count)d more overlaps.') % {
            'count': len(problems) - MAX_OVERLAP_WARNINGS})


class ScheduleCreate(PermissionRequiredMixin, ScheduleSessionsMixin, generic.CreateView):
    """A professor creates a schedule (e.g. a semester) and the weekly sessions held during it."""
    permission_required = 'officeQueue.add_schedule'

    def get_success_url(self):
        # Go straight to adding office hours, with the new schedule preselected.
        return f"{reverse('office-hours-create')}?schedule={self.object.pk}"


class ScheduleUpdate(PermissionRequiredMixin, OwnedByProfessorMixin, ScheduleSessionsMixin, generic.UpdateView):
    permission_required = 'officeQueue.change_schedule'

    def get_success_url(self):
        return reverse('my-schedules')


class ScheduleDelete(PermissionRequiredMixin, OwnedByProfessorMixin, generic.DeleteView):
    model = Schedule
    permission_required = 'officeQueue.delete_schedule'

    def get_success_url(self):
        return reverse('my-schedules')


class ProfessorFormKwargsMixin:
    """Pass the logged-in professor to the form so it only offers their schedules and courses."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['professor'] = _profile_for(self.request.user)
        return kwargs


class OfficeHoursCreate(PermissionRequiredMixin, ProfessorFormKwargsMixin, generic.CreateView):
    model = OfficeHours
    form_class = OfficeHoursForm
    permission_required = 'officeQueue.add_officehours'
    context_object_name = 'office_hours'

    def get_initial(self):
        initial = super().get_initial()
        # ?schedule=<pk> preselects a schedule; the form only offers the professor's own.
        if 'schedule' in self.request.GET:
            initial['schedule'] = self.request.GET['schedule']
        return initial

    def form_valid(self, form):
        form.instance.professor = _profile_for(self.request.user)
        return super().form_valid(form)


class OfficeHoursUpdate(PermissionRequiredMixin, ProfessorFormKwargsMixin, OwnedByProfessorMixin,
                        generic.UpdateView):
    model = OfficeHours
    form_class = OfficeHoursForm
    permission_required = 'officeQueue.change_officehours'
    context_object_name = 'office_hours'


class OfficeHoursDelete(PermissionRequiredMixin, OwnedByProfessorMixin, generic.DeleteView):
    model = OfficeHours
    permission_required = 'officeQueue.delete_officehours'
    context_object_name = 'office_hours'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['upcoming_entry_count'] = self.object.queue_entries.upcoming().count()
        return context

    def get_success_url(self):
        return reverse('my-office-hours')


class CourseCreate(ProfessorRequiredMixin, generic.CreateView):
    """A professor adds one of their own courses, then goes back to where they came from."""
    model = Course
    form_class = CourseForm

    def form_valid(self, form):
        form.instance.professor = _profile_for(self.request.user)
        return super().form_valid(form)

    def get_next_url(self):
        next_url = self.request.POST.get('next') or self.request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()):
            return next_url
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['next_url'] = self.get_next_url()
        return context

    def get_success_url(self):
        messages.success(self.request, _('Added %(course)s.') % {'course': self.object})
        return self.get_next_url() or self.object.get_absolute_url()


class ProfileStudentUpdate(LoginRequiredMixin, generic.UpdateView):
    """Allow a student to edit their own profile."""
    model = UserAccounts
    form_class = ProfileStudentUpdateForm

    # This function shouldn't trigger unless their is the bug
    # where the user can reach this page without signing in
    def get_queryset(self):
        return UserAccounts.objects.filter(
            user=self.request.user,
            role=UserAccounts.Role.STUDENT,
        )

    def form_valid(self, form):
        series = self.object.series
        if form.cleaned_data.get('apply_to') == FOLLOWING_BLOCKS:
            blocks = self.object.following_in_series()
        else:
            blocks = CalendarBlock.objects.filter(pk=self.object.pk)
        count = blocks.count()
        with transaction.atomic():
            blocks.delete()
            # Don't leave behind a series with no blocks in it.
            if series is not None and not series.blocks.exists():
                series.delete()
        if count > 1:
            messages.success(self.request, _('Deleted %(count)d blocks from this series.') % {'count': count})
        return HttpResponseRedirect(self.get_success_url())


class ProfileStudentUpdate(LoginRequiredMixin, generic.UpdateView):
    """Allow a student to edit their own profile."""
    model = UserAccounts
    form_class = ProfileStudentUpdateForm

    # This function shouldn't trigger unless their is the bug
    # where the user can reach this page without signing in
    def get_queryset(self):
        return UserAccounts.objects.filter(
            user=self.request.user,
            role=UserAccounts.Role.STUDENT,
        )

    def form_valid(self, form):
        messages.success(self.request, _('Your profile has been updated.'))
        return super().form_valid(form)


class ProfileProfessorUpdate(LoginRequiredMixin, generic.UpdateView):
    """Allow a professor to edit their own profile."""
    model = UserAccounts
    form_class = ProfileProfessorUpdateForm

    # This function shouldn't trigger unless their is the bug
    # where the user can reach this page without signing in
    def get_queryset(self):
        return UserAccounts.objects.filter(
            user=self.request.user,
            role=UserAccounts.Role.PROFESSOR,
        )

    def form_valid(self, form):
        messages.success(self.request, _('Your profile has been updated.'))
        return super().form_valid(form)


class AccountDeleteView(LoginRequiredMixin, generic.DeleteView):
    """Permanently delete the logged-in user's account and all associated data."""
    model = UserAccounts
    form_class = AccountDeleteForm
    context_object_name = 'account'
    template_name = 'officeQueue/account_confirm_delete.html'

    def get_queryset(self):
        return UserAccounts.objects.filter(user=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        user = self.request.user
        # Log out before deleting so the session is cleanly invalidated.
        logout(self.request)
        with transaction.atomic():
            user.delete()
        # Add the message after logout(), since logout() flushes the old session.
        messages.success(self.request, _('Your account and all associated data have been permanently deleted.'))
        return HttpResponseRedirect(reverse('index'))


# --- Schedules: list, weekly calendars, import/export ----------------------
#
# Who can do what:
#   - Admins (superusers) can see, export and import every schedule.
#   - A professor can edit, export and import their own schedules.
#   - Any logged-in user can view any office hours' calendar and download it as .ics,
#     and students see their own reservations highlighted on it.

class ProfessorOrAdminMixin(ProfessorRequiredMixin):
    """Only logged-in professors and admins; anyone else gets a 403 (or the login page if logged out)."""

    def test_func(self):
        return self.request.user.is_superuser or super().test_func()


def _visible_schedules(user):
    """Every schedule for admins; otherwise the professor's own."""
    schedules = Schedule.objects.select_related('professor')
    if user.is_superuser:
        return schedules
    return schedules.filter(professor=_profile_for(user))


class MyScheduleListView(ProfessorOrAdminMixin, generic.ListView):
    """A professor's schedules (every schedule, for admins), with edit and import/export links."""
    model = Schedule
    context_object_name = 'schedules'
    template_name = 'officeQueue/my_schedules.html'
    paginate_by = 10

    def get_queryset(self):
        return (_visible_schedules(self.request.user)
                .prefetch_related('sessions')
                .annotate(office_hours_count=Count('office_hours', distinct=True),
                          change_count=Count('sessions__overrides', distinct=True),
                          busy_count=Count('busy_times', distinct=True))
                .order_by('-start_date', 'name'))


def _week_start(day):
    """The Sunday on or before `day` (weeks run Sunday to Saturday, like the design sketch)."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def _week_from_request(request, default):
    try:
        return _week_start(datetime.date.fromisoformat(request.GET['week']))
    except (KeyError, ValueError):
        return _week_start(default)


def _week_range(week_start):
    return week_start, week_start + datetime.timedelta(days=6)


def _week_context(week_start, items, first_day=None, last_day=None, busy=()):
    """Template context for a Sunday-to-Saturday grid.

    `items` are dicts with an `occurrence` (already limited to the week), and optionally the
    student's `my_entry` and the owner's `active_count`. `busy` are BusyOccurrences in the week,
    shown alongside the meetings in time order.
    """
    today = timezone.localdate()
    days = [week_start + datetime.timedelta(days=i) for i in range(7)]
    items_by_day = {day: [] for day in days}
    everything = list(items) + [{'busy': busy_occurrence} for busy_occurrence in busy]
    for item in sorted(everything, key=lambda item: (_item_date(item), _item_start(item))):
        items_by_day[_item_date(item)].append(item)
    return {
        'today': today,
        'week_days': [{'date': day, 'items': items_by_day[day], 'is_today': day == today, 'weekday': day.weekday(),
                       'in_range': (first_day is None or day >= first_day) and (last_day is None or day <= last_day)}
                      for day in days],
        'week_start': days[0],
        'week_end': days[-1],
        'previous_week': days[0] - datetime.timedelta(days=7),
        'next_week': days[0] + datetime.timedelta(days=7),
        'this_week': _week_start(today),
        'has_previous': first_day is None or days[0] > first_day,
        'has_next': last_day is None or days[-1] < last_day,
        'week_meeting_count': len(items),
        'week_busy_count': len(busy),
    }


def _item_date(item):
    return (item.get('occurrence') or item['busy']).date


def _item_start(item):
    return (item.get('occurrence') or item['busy']).start_time


def _week_busy_times(professor, week_start):
    """The professor's busy times (from all of their schedules) during one week."""
    busy_times = BusyTime.objects.filter(schedule__professor=professor).select_related('schedule', 'course')
    return busy_occurrences(busy_times, *_week_range(week_start))


def _occurrence_key(occurrence):
    return occurrence.office_hours.pk, occurrence.session.pk, occurrence.scheduled_date


def _active_counts(office_hours_ids):
    """Waiting or in-progress students per meeting, keyed like _occurrence_key."""
    rows = (OfficeHourQueue.objects
            .filter(office_hours__in=office_hours_ids, status__in=OfficeHourQueue.ACTIVE_STATUSES)
            .order_by().values('office_hours', 'session', 'session_date').annotate(count=Count('pk')))
    return {(row['office_hours'], row['session'], row['session_date']): row['count'] for row in rows}


class OfficeHoursCalendarView(LoginRequiredMixin, generic.DetailView):
    """One week of some office hours as a Sunday-to-Saturday grid. ?week=YYYY-MM-DD picks the week.

    The professor's busy times (from any of their schedules) show too, so students can see when
    they're free; only the owner and admins see each busy time's note. The owner (and admins)
    also see how many students are waiting at each meeting, and the owner gets a + on each
    upcoming day to add a weekly session on that day. Students' own reservations are highlighted,
    and they can join a queue right from the calendar.
    """
    context_object_name = 'office_hours'
    template_name = 'officeQueue/officehours_calendar.html'

    def get_queryset(self):
        return _office_hours_with_sessions()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        office_hours, schedule = self.object, self.object.schedule
        user, profile = self.request.user, _profile_for(self.request.user)
        is_owner = profile is not None and office_hours.professor_id == profile.pk
        can_edit = is_owner or user.is_superuser
        today = timezone.localdate()
        # Default to this week while the schedule is running, otherwise its first week.
        default = today if schedule.start_date <= today <= schedule.end_date else schedule.start_date
        week_start = _week_from_request(self.request, default)

        items = [{'occurrence': occurrence} for occurrence in office_hours.occurrences(*_week_range(week_start))]
        if can_edit:
            counts = _active_counts([office_hours.pk])
            for item in items:
                item['active_count'] = counts.get(_occurrence_key(item['occurrence']), 0)
        if profile is not None:
            mine = {(entry.office_hours_id, entry.session_id, entry.session_date): entry
                    for entry in profile.queue_entries.filter(office_hours=office_hours)
                    .exclude(status=OfficeHourQueue.Status.CANCELLED)}
            for item in items:
                item['my_entry'] = mine.get(_occurrence_key(item['occurrence']))

        context.update(_week_context(week_start, items, schedule.start_date, schedule.end_date,
                                     busy=_week_busy_times(office_hours.professor, week_start)))
        context['can_edit'] = can_edit
        context['show_busy_notes'] = can_edit
        context['show_queue_counts'] = can_edit
        if is_owner and user.has_perm('officeQueue.change_schedule'):
            context['add_session_url'] = reverse('schedule-update', args=[schedule.pk]) + '?'
        context['show_join'] = profile is not None and profile.is_student
        return context


class MyCalendarView(LoginRequiredMixin, generic.TemplateView):
    """Everyone's own weekly calendar, shown even when it's empty.

    Professors see every meeting of all of their office hours, and their busy times; students
    see the meetings they've reserved, across all of their professors.
    """
    template_name = 'officeQueue/my_calendar.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        week_start = _week_from_request(self.request, timezone.localdate())
        week = _week_range(week_start)
        profile = _profile_for(self.request.user)
        is_professor = profile is not None and profile.is_professor
        busy = []

        if is_professor:
            busy = _week_busy_times(profile, week_start)
            context['show_busy_notes'] = True
            office_hours_list = list(_office_hours_with_sessions().filter(professor=profile))
            counts = _active_counts([office_hours.pk for office_hours in office_hours_list])
            items = [{'occurrence': occurrence, 'active_count': counts.get(_occurrence_key(occurrence), 0)}
                     for office_hours in office_hours_list for occurrence in office_hours.occurrences(*week)]
            context['has_schedules'] = profile.schedules.exists()
            context['has_office_hours'] = bool(office_hours_list)
            context['show_queue_counts'] = True
        elif profile is not None:
            entries = (profile.queue_entries.with_occurrence_date()
                       .filter(occurrence_date__range=week)
                       .exclude(status=OfficeHourQueue.Status.CANCELLED)
                       .select_related('office_hours__professor', 'session')
                       .prefetch_related('office_hours__courses', 'session__overrides'))
            items = [{'occurrence': entry.occurrence, 'my_entry': entry} for entry in entries]
        else:
            items = []

        context.update(_week_context(week_start, items, busy=busy))
        context['is_professor'] = is_professor
        # Students see whose office hours each meeting is; a professor's are all their own.
        context['show_professor'] = not is_professor
        return context


class ScheduleExportJSON(ProfessorOrAdminMixin, generic.DetailView):
    """Download a schedule, its sessions and its date changes as a .json file Import can read back."""

    def get_queryset(self):
        return _visible_schedules(self.request.user)

    def render_to_response(self, context, **response_kwargs):
        response = JsonResponse(schedule_io.export_schedule(self.object), json_dumps_params={'indent': 2})
        response['Content-Disposition'] = (
            f'attachment; filename="{schedule_io.export_filename(self.object.name, "json")}"')
        return response


class OfficeHoursExportICS(LoginRequiredMixin, generic.DetailView):
    """Download every meeting of some office hours as an .ics file for a calendar app."""

    def get_queryset(self):
        return _office_hours_with_sessions()

    def render_to_response(self, context, **response_kwargs):
        response = HttpResponse(schedule_io.export_ics(self.object, host=self.request.get_host()),
                                content_type='text/calendar; charset=utf-8')
        name = f'office hours {self.object.professor.name} {self.object.schedule.name}'
        response['Content-Disposition'] = f'attachment; filename="{schedule_io.export_filename(name, "ics")}"'
        return response


IMPORT_SESSION_KEY = 'schedule_import'


class ScheduleImport(PermissionRequiredMixin, ProfessorOrAdminMixin, generic.FormView):
    """Step 1 of 2: upload a schedule .json file. The checked data waits for the preview page."""
    permission_required = 'officeQueue.add_schedule'
    form_class = ScheduleImportForm
    template_name = 'officeQueue/schedule_import.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['professor'] = _profile_for(self.request.user)
        return kwargs

    def form_valid(self, form):
        self.request.session[IMPORT_SESSION_KEY] = {
            'data': schedule_io.to_session(form.import_data),
            'name': form.cleaned_data.get('name', ''),
            'filename': form.cleaned_data['file'].name,
            'notes': form.notes,
        }
        return HttpResponseRedirect(reverse('schedule-import-preview'))


class ScheduleImportICS(ScheduleImport):
    """Upload a calendar (.ics) file, e.g. from Google Calendar; then the same preview as JSON."""
    form_class = IcsImportForm
    template_name = 'officeQueue/schedule_import_ics.html'


class ScheduleImportPreview(PermissionRequiredMixin, ProfessorOrAdminMixin, generic.TemplateView):
    """Step 2 of 2: show what the uploaded file will create, then Import or Cancel."""
    permission_required = 'officeQueue.add_schedule'
    template_name = 'officeQueue/schedule_import_preview.html'
    MAX_ROWS = 15

    def _pending(self):
        stored = self.request.session.get(IMPORT_SESSION_KEY)
        if not stored:
            return None
        try:
            return stored, schedule_io.from_session(stored['data'], _profile_for(self.request.user))
        except schedule_io.ScheduleImportError as e:
            # e.g. a course in the file was deleted after uploading.
            messages.error(self.request, e.errors[0])
            self.request.session.pop(IMPORT_SESSION_KEY, None)
            return None

    def get(self, request, *args, **kwargs):
        pending = self._pending()
        if pending is None:
            return HttpResponseRedirect(reverse('schedule-import'))
        stored, data = pending
        summary = schedule_io.summarize(data)
        context = self.get_context_data(
            schedule=data['schedule'],
            name=stored['name'] or data['schedule']['name'],
            filename=stored['filename'],
            notes=stored.get('notes', []),
            summary=summary,
            change_rows=summary['changes'][:self.MAX_ROWS],
            more_rows=max(0, len(summary['changes']) - self.MAX_ROWS),
        )
        return self.render_to_response(context)

    def post(self, request, *args, **kwargs):
        if 'cancel' in request.POST:
            request.session.pop(IMPORT_SESSION_KEY, None)
            messages.info(request, _('Import cancelled. Nothing was saved.'))
            return HttpResponseRedirect(reverse('my-schedules'))
        pending = self._pending()
        if pending is None:
            return HttpResponseRedirect(reverse('schedule-import'))
        stored, data = pending
        schedule = schedule_io.import_schedule(data, _profile_for(request.user), name=stored['name'])
        request.session.pop(IMPORT_SESSION_KEY, None)
        count = len(data['sessions'])
        messages.success(request, ngettext(
            'Imported "%(name)s" with %(count)d weekly session. Now choose its courses and location.',
            'Imported "%(name)s" with %(count)d weekly sessions. Now choose its courses and location.',
            count) % {'name': schedule.name, 'count': count})
        # Students only see a schedule once office hours (courses and a location) use it.
        return HttpResponseRedirect(f"{reverse('office-hours-create')}?schedule={schedule.pk}")


class ScheduleHelpView(LoginRequiredMixin, generic.TemplateView):
    """How to export, import and share schedules, with the file format explained."""
    template_name = 'officeQueue/schedule_help.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['example_json'] = json.dumps(schedule_io.example_schedule(timezone.localdate()), indent=2)
        return context


@login_required
def schedule_example_json(request):
    """Download an example schedule file that any professor can import as-is."""
    response = JsonResponse(schedule_io.example_schedule(timezone.localdate()), json_dumps_params={'indent': 2})
    response['Content-Disposition'] = 'attachment; filename="example-office-hours.json"'
    return response
