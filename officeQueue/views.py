import datetime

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
