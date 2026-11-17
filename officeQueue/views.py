import datetime

from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Max
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views import generic

from .forms import CalendarBlockForm, JoinQueueForm, OfficeHourScheduleForm, QueueEntryStatusForm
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
        return CalendarBlock.objects.select_related('schedule__professor', 'course')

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


class CalendarBlockFormMixin(OwnCalendarBlockMixin):
    """Shared setup for the create and update views."""
    form_class = CalendarBlockForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['professor'] = _profile_for(self.request.user)
        return kwargs


class CalendarBlockCreate(PermissionRequiredMixin, CalendarBlockFormMixin, generic.CreateView):
    permission_required = 'officeQueue.add_calendarblock'
    initial = {'block_type': CalendarBlock.BlockType.OFFICE_HOURS}

    def get_initial(self):
        initial = super().get_initial()
        # ?schedule=<pk> preselects a schedule; the form only offers the professor's own.
        if 'schedule' in self.request.GET:
            initial['schedule'] = self.request.GET['schedule']
        return initial


class CalendarBlockUpdate(PermissionRequiredMixin, CalendarBlockFormMixin, generic.UpdateView):
    permission_required = 'officeQueue.change_calendarblock'


class CalendarBlockDelete(PermissionRequiredMixin, OwnCalendarBlockMixin, generic.DeleteView):
    permission_required = 'officeQueue.delete_calendarblock'

    def get_success_url(self):
        return _profile_for(self.request.user).get_absolute_url()


class ProfileStudentUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'major', 'minor', 'class_year']


class ProfileProfessorUpdate(generic.UpdateView):
    model = UserAccounts
    fields = ['name', 'university_id', 'department']