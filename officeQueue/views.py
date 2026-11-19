import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, ngettext
from django.views import generic

from .forms import (FOLLOWING_BLOCKS, BlockCourseFilterForm, CalendarBlockDeleteForm, CalendarBlockForm, JoinQueueForm,
                    OfficeHourScheduleForm, QueueEntryStatusForm, ScheduleImportForm, WeeklyCalendarBlockForm)
from . import schedule_io
from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue


def index(request):
    # Number of visits to this view, as counted in the session variable.
    num_visits = request.session.get('num_visits', 0)
    num_visits += 1
    request.session['num_visits'] = num_visits

    context = {
        'num_visits': num_visits,
    }
    return render(request, 'index.html', context=context)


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
        today = datetime.date.today()
        if account.is_professor:
            context['upcoming_blocks'] = (
                CalendarBlock.objects
                .filter(schedule__professor=account,
                        block_type=CalendarBlock.BlockType.OFFICE_HOURS,
                        block_date__gte=today)
                .select_related('course'))
        else:
            context['queue_entries'] = (
                account.queue_entries
                .filter(block__block_date__gte=today)
                .select_related('block', 'block__schedule__professor'))
        return context


class CourseListView(LoginRequiredMixin, generic.ListView):
    model = Course
    paginate_by = 10

    def get_queryset(self):
        return Course.objects.select_related('professor', 'department')


class CourseDetailView(generic.DetailView):
    model = Course


class CalendarBlockDetailView(generic.DetailView):
    """Hours detail view: where/when a block is and who is in its queue."""
    model = CalendarBlock
    # Not 'block': Django templates reserve that name inside {% block %} tags.
    context_object_name = 'calendar_block'
    template_name = 'officeQueue/block_detail.html'

    def get_queryset(self):
        return CalendarBlock.objects.select_related('schedule__professor', 'course', 'series')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_upcoming'] = self.object.block_date >= timezone.localdate()
        return context


def _profile_for(user):
    """The logged-in user's UserAccounts profile, or None if they don't have one."""
    try:
        return user.profile
    except UserAccounts.DoesNotExist:
        return None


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
        return (profile.queue_entries
                .filter(block__block_date__gte=datetime.date.today())
                .select_related('block__schedule__professor', 'block__course')
                .order_by('block__block_date', 'block__start_time', 'queue_position'))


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
        return (OfficeHourQueue.objects
                .filter(block__schedule__professor=profile,
                        block__block_date__gte=datetime.date.today(),
                        status__in=[OfficeHourQueue.Status.WAITING, OfficeHourQueue.Status.IN_PROGRESS])
                .select_related('block__course', 'student')
                .order_by('block__block_date', 'block__start_time', 'queue_position'))


class MyBlocksView(LoginRequiredMixin, UserPassesTestMixin, generic.ListView):
    """A professor's own upcoming calendar blocks, optionally filtered to one course."""
    model = CalendarBlock
    context_object_name = 'calendar_blocks'
    template_name = 'officeQueue/my_blocks.html'
    paginate_by = 20

    def test_func(self):
        profile = _profile_for(self.request.user)
        return profile is not None and profile.is_professor

    def get_queryset(self):
        profile = _profile_for(self.request.user)
        # Bound to the query string so the filter applies as soon as a course is chosen.
        self.filter_form = BlockCourseFilterForm(self.request.GET or None, professor=profile)
        active = Q(queue_entries__status__in=[OfficeHourQueue.Status.WAITING, OfficeHourQueue.Status.IN_PROGRESS])
        blocks = (CalendarBlock.objects
                  .filter(schedule__professor=profile, block_date__gte=timezone.localdate())
                  .select_related('course', 'series')
                  .annotate(active_count=Count('queue_entries', filter=active))
                  # Meta.ordering isn't applied to aggregate queries, so order explicitly.
                  .order_by('block_date', 'start_time'))
        return self.filter_form.filter(blocks)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filter_form'] = self.filter_form
        context['is_filtered'] = bool(self.request.GET.get('course'))
        return context


# --- Forms ---------------------------------------------------------------

@login_required
def join_queue(request, pk):
    """A student adds themselves to the end of an office hours block's queue."""
    calendar_block = get_object_or_404(
        CalendarBlock.objects.select_related('schedule__professor', 'course'), pk=pk)
    student = _profile_for(request.user)

    if request.method == 'POST':
        form = JoinQueueForm(request.POST, block=calendar_block, student=student)
        if form.is_valid():
            last = calendar_block.queue_entries.aggregate(Max('queue_position'))['queue_position__max']
            OfficeHourQueue.objects.create(
                block=calendar_block, student=student,
                question=form.cleaned_data['question'],
                queue_position=(last or 0) + 1)
            return HttpResponseRedirect(reverse('my-reservations'))
    else:
        form = JoinQueueForm(block=calendar_block, student=student)

    context = {'form': form, 'calendar_block': calendar_block}
    return render(request, 'officeQueue/join_queue.html', context)


@login_required
@permission_required('officeQueue.can_manage_queue', raise_exception=True)
def update_queue_entry(request, pk):
    """A professor updates the status of a student in one of their own queues."""
    # Filtering by professor means other professors' entries are a 404.
    entry = get_object_or_404(
        OfficeHourQueue.objects.select_related('student', 'block__course'),
        pk=pk, block__schedule__professor=_profile_for(request.user))

    if request.method == 'POST':
        form = QueueEntryStatusForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect(reverse('my-queue'))
    else:
        form = QueueEntryStatusForm(instance=entry)

    context = {'form': form, 'entry': entry}
    return render(request, 'officeQueue/queue_entry_update.html', context)


class OfficeHourScheduleCreate(PermissionRequiredMixin, generic.CreateView):
    """A professor creates a schedule (e.g. a semester) to hold their office hours blocks."""
    model = OfficeHourSchedule
    form_class = OfficeHourScheduleForm
    permission_required = 'officeQueue.add_officehourschedule'

    def form_valid(self, form):
        form.instance.professor = _profile_for(self.request.user)
        return super().form_valid(form)

    def get_success_url(self):
        # Go straight to adding office hours, with the new schedule preselected.
        return f"{reverse('block-create')}?schedule={self.object.pk}"


class OwnCalendarBlockMixin:
    """Limit block views to the logged-in professor's own blocks (others get a 404)."""
    model = CalendarBlock
    # Not 'block': Django templates reserve that name inside {% block %} tags.
    context_object_name = 'calendar_block'

    def get_queryset(self):
        return CalendarBlock.objects.filter(schedule__professor=_profile_for(self.request.user))


class ProfessorFormKwargsMixin:
    """Pass the logged-in professor to the form so it only offers their schedules and courses."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['professor'] = _profile_for(self.request.user)
        return kwargs


class CalendarBlockCreate(PermissionRequiredMixin, ProfessorFormKwargsMixin, generic.FormView):
    """Add a block on chosen weekdays, once per week across the schedule's date range."""
    permission_required = 'officeQueue.add_calendarblock'
    form_class = WeeklyCalendarBlockForm
    template_name = 'officeQueue/calendarblock_form.html'
    initial = {'block_type': CalendarBlock.BlockType.OFFICE_HOURS}

    def get_initial(self):
        initial = super().get_initial()
        # ?schedule=<pk> preselects a schedule; the form only offers the professor's own.
        if 'schedule' in self.request.GET:
            initial['schedule'] = self.request.GET['schedule']
        return initial

    def form_valid(self, form):
        blocks = form.save()
        messages.success(self.request, ngettext(
            'Added %(count)d block to %(schedule)s.',
            'Added %(count)d blocks to %(schedule)s.',
            len(blocks)) % {'count': len(blocks), 'schedule': form.cleaned_data['schedule'].schedule_name})
        return super().form_valid(form)

    def get_success_url(self):
        # The professor's profile lists their upcoming office hours.
        return _profile_for(self.request.user).get_absolute_url()


class CalendarBlockUpdate(PermissionRequiredMixin, ProfessorFormKwargsMixin, OwnCalendarBlockMixin,
                          generic.UpdateView):
    permission_required = 'officeQueue.change_calendarblock'
    form_class = CalendarBlockForm

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.updated_count > 1:
            messages.success(self.request, _('Updated %(count)d blocks in this series.') % {
                'count': form.updated_count})
        return response


class CalendarBlockDelete(PermissionRequiredMixin, OwnCalendarBlockMixin, generic.DeleteView):
    permission_required = 'officeQueue.delete_calendarblock'
    form_class = CalendarBlockDeleteForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['calendar_block'] = self.object
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.object.series_id:
            following = self.object.following_in_series()
            context['following_count'] = following.count()
            context['following_entry_count'] = OfficeHourQueue.objects.filter(block__in=following).count()
        return context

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

    def get_success_url(self):
        return _profile_for(self.request.user).get_absolute_url()


class ProfileStudentUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'major', 'minor', 'class_year']


class ProfileProfessorUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'department']

# --- Schedules: list, weekly calendar, import/export ----------------------
#
# Who can do what:
#   - Admins (superusers) can see, export and import every schedule.
#   - A professor can edit, export and import their own schedules.
#   - Any logged-in user can view any schedule's calendar, read-only and office hours only,
#     and students see their own reservations highlighted on it.

def _can_edit_schedule(user, schedule):
    if user.is_superuser:
        return True
    profile = _profile_for(user)
    return profile is not None and schedule.professor_id == profile.pk


class ProfessorRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only logged-in professors and admins; anyone else gets a 403 (or the login page if logged out)."""

    def test_func(self):
        if self.request.user.is_superuser:
            return True
        profile = _profile_for(self.request.user)
        return profile is not None and profile.is_professor


class OwnScheduleMixin(ProfessorRequiredMixin):
    """Limit to the professor's own schedules (others get a 404); admins get every schedule."""
    model = OfficeHourSchedule
    context_object_name = 'schedule'

    def get_queryset(self):
        schedules = OfficeHourSchedule.objects.select_related('professor')
        if self.request.user.is_superuser:
            return schedules
        return schedules.filter(professor=_profile_for(self.request.user))


class MyScheduleListView(ProfessorRequiredMixin, generic.ListView):
    """A professor's schedules (every schedule, for admins), with calendar and import/export links."""
    model = OfficeHourSchedule
    context_object_name = 'schedules'
    template_name = 'officeQueue/my_schedules.html'
    paginate_by = 10

    def get_queryset(self):
        schedules = OfficeHourSchedule.objects.select_related('professor')
        if not self.request.user.is_superuser:
            schedules = schedules.filter(professor=_profile_for(self.request.user))
        return schedules.annotate(block_count=Count('blocks')).order_by('-start_date', 'schedule_name')


def _week_start(day):
    """The Sunday on or before `day` (weeks run Sunday to Saturday, like the design sketch)."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def _week_from_request(request, default):
    try:
        return _week_start(datetime.date.fromisoformat(request.GET['week']))
    except (KeyError, ValueError):
        return _week_start(default)


def _week_context(week_start, blocks, first_day=None, last_day=None):
    """Template context for a Sunday-to-Saturday grid of `blocks` (already limited to the week)."""
    today = timezone.localdate()
    days = [week_start + datetime.timedelta(days=i) for i in range(7)]
    blocks_by_day = {day: [] for day in days}
    for calendar_block in blocks:
        blocks_by_day[calendar_block.block_date].append(calendar_block)
    return {
        'week_days': [{'date': day, 'blocks': blocks_by_day[day], 'is_today': day == today,
                       'in_range': (first_day is None or day >= first_day) and (last_day is None or day <= last_day)}
                      for day in days],
        'week_start': days[0],
        'week_end': days[-1],
        'previous_week': days[0] - datetime.timedelta(days=7),
        'next_week': days[0] + datetime.timedelta(days=7),
        'this_week': _week_start(today),
        'has_previous': first_day is None or days[0] > first_day,
        'has_next': last_day is None or days[-1] < last_day,
        'week_block_count': len(blocks),
    }


def _mark_reservations(blocks, profile):
    """Set `my_entry` on each block the user is queued for (not cancelled), for highlighting."""
    if profile is None:
        return
    entries = {entry.block_id: entry for entry in OfficeHourQueue.objects.filter(
        student=profile, block__in=[b.pk for b in blocks]).exclude(status=OfficeHourQueue.Status.CANCELLED)}
    for calendar_block in blocks:
        calendar_block.my_entry = entries.get(calendar_block.pk)


class ScheduleCalendarView(LoginRequiredMixin, generic.DetailView):
    """One week of a schedule as a Sunday-to-Saturday grid. ?week=YYYY-MM-DD picks the week.

    The owner (and admins) see every block and the edit/export buttons; everyone else sees
    office hours only, read-only, with their own reservations highlighted.
    """
    model = OfficeHourSchedule
    context_object_name = 'schedule'
    template_name = 'officeQueue/schedule_calendar.html'

    def get_queryset(self):
        return OfficeHourSchedule.objects.select_related('professor')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        schedule = self.object
        can_edit = _can_edit_schedule(self.request.user, schedule)
        today = timezone.localdate()
        # Default to this week while the schedule is running, otherwise its first week.
        default = today if schedule.start_date <= today <= schedule.end_date else schedule.start_date
        week_start = _week_from_request(self.request, default)

        blocks = (schedule.blocks
                  .filter(block_date__range=(week_start, week_start + datetime.timedelta(days=6)))
                  .select_related('course', 'series')
                  .order_by('block_date', 'start_time'))
        if not can_edit:
            blocks = blocks.filter(block_type=CalendarBlock.BlockType.OFFICE_HOURS)
        blocks = list(blocks)
        _mark_reservations(blocks, _profile_for(self.request.user))

        context.update(_week_context(week_start, blocks, schedule.start_date, schedule.end_date))
        context['can_edit'] = can_edit
        return context


class MyCalendarView(LoginRequiredMixin, generic.TemplateView):
    """Everyone's own weekly calendar, shown even when it's empty.

    Professors see all of their blocks across every schedule; students see the office hours
    they've reserved, across all of their professors.
    """
    template_name = 'officeQueue/my_calendar.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        week_start = _week_from_request(self.request, timezone.localdate())
        week = (week_start, week_start + datetime.timedelta(days=6))
        profile = _profile_for(self.request.user)
        is_professor = profile is not None and profile.is_professor

        if is_professor:
            blocks = list(CalendarBlock.objects
                          .filter(schedule__professor=profile, block_date__range=week)
                          .select_related('course', 'series', 'schedule')
                          .order_by('block_date', 'start_time'))
            context['has_schedules'] = profile.schedules.exists()
        else:
            entries = (OfficeHourQueue.objects
                       .filter(student=profile, block__block_date__range=week)
                       .exclude(status=OfficeHourQueue.Status.CANCELLED)
                       .select_related('block__course', 'block__series', 'block__schedule__professor')
                       .order_by('block__block_date', 'block__start_time'))
            blocks = []
            for entry in entries:
                entry.block.my_entry = entry
                blocks.append(entry.block)

        context.update(_week_context(week_start, blocks))
        context['is_professor'] = is_professor
        # Students see whose office hours each block is; a professor's are all their own.
        context['show_professor'] = not is_professor
        return context


class ScheduleExportJSON(OwnScheduleMixin, generic.DetailView):
    """Download a schedule and all its blocks as a .json file that Import can read back."""

    def render_to_response(self, context, **response_kwargs):
        response = JsonResponse(schedule_io.export_schedule(self.object), json_dumps_params={'indent': 2})
        response['Content-Disposition'] = (
            f'attachment; filename="{schedule_io.export_filename(self.object, "json")}"')
        return response


class ScheduleExportICS(LoginRequiredMixin, generic.DetailView):
    """Download a schedule as an .ics file for Google Calendar, Apple Calendar or Outlook.

    Anyone logged in can download a professor's office hours; the owner and admins get every block.
    """
    model = OfficeHourSchedule

    def render_to_response(self, context, **response_kwargs):
        office_hours_only = not _can_edit_schedule(self.request.user, self.object)
        response = HttpResponse(
            schedule_io.export_ics(self.object, host=self.request.get_host(), office_hours_only=office_hours_only),
            content_type='text/calendar; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="{schedule_io.export_filename(self.object, "ics")}"')
        return response


class ScheduleImport(PermissionRequiredMixin, ProfessorRequiredMixin, ProfessorFormKwargsMixin, generic.FormView):
    """Upload a schedule .json file to create a new schedule with all of its blocks."""
    permission_required = 'officeQueue.add_officehourschedule'
    form_class = ScheduleImportForm
    template_name = 'officeQueue/schedule_import.html'

    def form_valid(self, form):
        self.schedule = form.save()
        count = self.schedule.blocks.count()
        messages.success(self.request, ngettext(
            'Imported "%(name)s" with %(count)d block.',
            'Imported "%(name)s" with %(count)d blocks.',
            count) % {'name': self.schedule.schedule_name, 'count': count})
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('schedule-calendar', args=[self.schedule.pk])
