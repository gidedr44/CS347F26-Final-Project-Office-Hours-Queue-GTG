import datetime

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.shortcuts import render
from django.views import generic

from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue


def index(request):
    return render(request, 'index.html')


class ProfessorListView(generic.ListView):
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


class CourseListView(generic.ListView):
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
