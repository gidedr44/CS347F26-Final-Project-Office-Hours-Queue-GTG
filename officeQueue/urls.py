import datetime
import pathlib

from django.urls import path, register_converter
from . import views

_this_dir = pathlib.Path(__file__).resolve().parent
assert not (_this_dir / "settings.py").exists(), "officeQueue/urls.py should NOT have a sibling named settings.py"
assert (_this_dir / "models.py").exists(), "officeQueue/urls.py should have a sibling named models.py"


class IsoDateConverter:
    """A date in a URL, written as YYYY-MM-DD."""
    regex = r'\d{4}-\d{2}-\d{2}'

    def to_python(self, value):
        return datetime.date.fromisoformat(value)  # an impossible date (ValueError) is a 404

    def to_url(self, value):
        return value.isoformat() if isinstance(value, datetime.date) else value


register_converter(IsoDateConverter, 'date')

urlpatterns = [
    path('', views.index, name='index'),
    path('professors/', views.ProfessorListView.as_view(), name='professors'),
    path('account/<int:pk>', views.AccountDetailView.as_view(), name='account-detail'),
    path('courses/', views.CourseListView.as_view(), name='courses'),
    path('course/<int:pk>', views.CourseDetailView.as_view(), name='course-detail'),
    path('course/create/', views.CourseCreate.as_view(), name='course-create'),
    path('office-hours/<int:pk>', views.OfficeHoursDetailView.as_view(), name='office-hours-detail'),
    path('office-hours/<int:pk>/session/<int:session_pk>/<date:date>',
         views.session_detail, name='session-detail'),
    path('office-hours/<int:pk>/session/<int:session_pk>/<date:date>/join/',
         views.join_queue, name='join-queue'),
    path('office-hours/<int:pk>/session/<int:session_pk>/<date:date>/change/',
         views.change_session_date, name='session-change'),
    path('my-reservations/', views.MyReservationsView.as_view(), name='my-reservations'),
    path('my-queue/', views.ProfessorQueueView.as_view(), name='my-queue'),
    path('my-queue/<int:pk>/update/', views.update_queue_entry, name='queue-entry-update'),
    path('my-office-hours/', views.MyOfficeHoursView.as_view(), name='my-office-hours'),
    path('my-calendar/', views.MyCalendarView.as_view(), name='my-calendar'),
    path('office-hours/<int:pk>/calendar/', views.OfficeHoursCalendarView.as_view(), name='office-hours-calendar'),
    path('office-hours/<int:pk>/export.ics', views.OfficeHoursExportICS.as_view(), name='office-hours-export-ics'),
    path('schedules/', views.MyScheduleListView.as_view(), name='my-schedules'),
    path('schedule/import/', views.ScheduleImport.as_view(), name='schedule-import'),
    path('schedule/import/ics/', views.ScheduleImportICS.as_view(), name='schedule-import-ics'),
    path('schedule/import/preview/', views.ScheduleImportPreview.as_view(), name='schedule-import-preview'),
    path('schedule/help/', views.ScheduleHelpView.as_view(), name='schedule-help'),
    path('schedule/example.json', views.schedule_example_json, name='schedule-example-json'),
    path('schedule/<int:pk>/export.json', views.ScheduleExportJSON.as_view(), name='schedule-export-json'),
    path('schedule/create/', views.ScheduleCreate.as_view(), name='schedule-create'),
    path('schedule/<int:pk>/update/', views.ScheduleUpdate.as_view(), name='schedule-update'),
    path('schedule/<int:pk>/delete/', views.ScheduleDelete.as_view(), name='schedule-delete'),
    path('office-hours/create/', views.OfficeHoursCreate.as_view(), name='office-hours-create'),
    path('office-hours/<int:pk>/update/', views.OfficeHoursUpdate.as_view(), name='office-hours-update'),
    path('office-hours/<int:pk>/delete/', views.OfficeHoursDelete.as_view(), name='office-hours-delete'),
    path('account/<int:pk>/student/update/', views.ProfileStudentUpdate.as_view(), name='profile-student-update'),
    path('account/<int:pk>/professor/update/', views.ProfileProfessorUpdate.as_view(), name='profile-professor-update'),
    path('account/<int:pk>/delete/', views.AccountDeleteView.as_view(), name='account-delete'),
]
