import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, ngettext
from django.views import generic
from django.contrib.auth import logout

from .forms import (FOLLOWING_BLOCKS, BlockCourseFilterForm, CalendarBlockDeleteForm, CalendarBlockForm, JoinQueueForm,
                    OfficeHourScheduleForm, ProfileProfessorUpdateForm, ProfileStudentUpdateForm, QueueEntryStatusForm,
                    WeeklyCalendarBlockForm, AccountDeleteForm)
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