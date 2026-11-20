from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _, ngettext
from django.views import generic

from .forms import (CourseForm, JoinQueueForm, OfficeHoursCourseFilterForm, OfficeHoursForm,
                    QueueEntryStatusForm, ScheduleForm, ScheduleSessionFormSet, SessionOverrideForm)
from .models import (UserAccounts, Course, Schedule, OfficeHours, OfficeHourQueue, SessionOccurrence,
                     SessionOverride)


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
    """A professor's own office hours, optionally filtered to one course, and their schedules."""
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
        context['schedules'] = (Schedule.objects
                                .filter(professor=_profile_for(self.request.user))
                                .prefetch_related('sessions')
                                .annotate(office_hours_count=Count('office_hours'))
                                .order_by('-start_date', 'name'))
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
            OfficeHourQueue.objects.create(
                office_hours=occurrence.office_hours, session=occurrence.session, session_date=occurrence.date,
                student=student, question=form.cleaned_data['question'], queue_position=(last or 0) + 1)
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
    """Create or edit a schedule together with its weekly sessions."""
    model = Schedule
    form_class = ScheduleForm

    def get_session_formset(self):
        data = self.request.POST if self.request.method == 'POST' else None
        return ScheduleSessionFormSet(data, instance=self.object, prefix='sessions')

    def get_context_data(self, **kwargs):
        if 'session_formset' not in kwargs:
            kwargs['session_formset'] = self.get_session_formset()
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        form.instance.professor = _profile_for(self.request.user)
        formset = ScheduleSessionFormSet(self.request.POST, instance=form.instance, prefix='sessions')
        if not formset.is_valid():
            return self.render_to_response(self.get_context_data(form=form, session_formset=formset))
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
            cancelled += self.object.cancel_entries_outside_dates()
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
        formset = self.get_session_formset()
        formset.is_valid()  # so the sessions' errors show alongside the schedule's
        return self.render_to_response(self.get_context_data(form=form, session_formset=formset))


class ScheduleCreate(PermissionRequiredMixin, ScheduleSessionsMixin, generic.CreateView):
    """A professor creates a schedule (e.g. a semester) and the weekly sessions held during it."""
    permission_required = 'officeQueue.add_schedule'

    def get_success_url(self):
        # Go straight to adding office hours, with the new schedule preselected.
        return f"{reverse('office-hours-create')}?schedule={self.object.pk}"


class ScheduleUpdate(PermissionRequiredMixin, OwnedByProfessorMixin, ScheduleSessionsMixin, generic.UpdateView):
    permission_required = 'officeQueue.change_schedule'

    def get_success_url(self):
        return reverse('my-office-hours')


class ScheduleDelete(PermissionRequiredMixin, OwnedByProfessorMixin, generic.DeleteView):
    model = Schedule
    permission_required = 'officeQueue.delete_schedule'

    def get_success_url(self):
        return reverse('my-office-hours')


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


class ProfileStudentUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'major', 'minor', 'class_year']


class ProfileProfessorUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'department']
