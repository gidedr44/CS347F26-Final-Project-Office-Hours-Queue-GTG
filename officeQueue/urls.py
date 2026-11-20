import pathlib

from django.urls import path
from . import views

_this_dir = pathlib.Path(__file__).resolve().parent
assert not (_this_dir / "settings.py").exists(), "officeQueue/urls.py should NOT have a sibling named settings.py"
assert (_this_dir / "models.py").exists(), "officeQueue/urls.py should have a sibling named models.py"

urlpatterns = [
    path('', views.index, name='index'),
    path('professors/', views.ProfessorListView.as_view(), name='professors'),
    path('account/<int:pk>', views.AccountDetailView.as_view(), name='account-detail'),
    path('courses/', views.CourseListView.as_view(), name='courses'),
    path('course/<int:pk>', views.CourseDetailView.as_view(), name='course-detail'),
    path('block/<int:pk>', views.CalendarBlockDetailView.as_view(), name='block-detail'),
    path('my-reservations/', views.MyReservationsView.as_view(), name='my-reservations'),
    path('my-queue/', views.ProfessorQueueView.as_view(), name='my-queue'),
    path('my-office-hours/', views.MyBlocksView.as_view(), name='my-blocks'),
    path('my-queue/<int:pk>/update/', views.update_queue_entry, name='queue-entry-update'),
    path('block/<int:pk>/join/', views.join_queue, name='join-queue'),
    path('schedule/create/', views.OfficeHourScheduleCreate.as_view(), name='schedule-create'),
    path('schedules/', views.MyScheduleListView.as_view(), name='my-schedules'),
    path('my-calendar/', views.MyCalendarView.as_view(), name='my-calendar'),
    path('schedule/import/', views.ScheduleImport.as_view(), name='schedule-import'),
    path('schedule/import/ics/', views.ScheduleImportICS.as_view(), name='schedule-import-ics'),
    path('schedule/import/preview/', views.ScheduleImportPreview.as_view(), name='schedule-import-preview'),
    path('schedule/help/', views.ScheduleHelpView.as_view(), name='schedule-help'),
    path('schedule/example.json', views.schedule_example_json, name='schedule-example-json'),
    path('schedule/<int:pk>/calendar/', views.ScheduleCalendarView.as_view(), name='schedule-calendar'),
    path('schedule/<int:pk>/export.json', views.ScheduleExportJSON.as_view(), name='schedule-export-json'),
    path('schedule/<int:pk>/export.ics', views.ScheduleExportICS.as_view(), name='schedule-export-ics'),
    path('block/create/', views.CalendarBlockCreate.as_view(), name='block-create'),
    path('block/<int:pk>/update/', views.CalendarBlockUpdate.as_view(), name='block-update'),
    path('block/<int:pk>/delete/', views.CalendarBlockDelete.as_view(), name='block-delete'),
    path('account/<int:pk>/student/update/', views.ProfileStudentUpdate.as_view(), name='profile-student-update'),
    path('account/<int:pk>/professor/update/', views.ProfileProfessorUpdate.as_view(), name='profile-professor-update'),
]
