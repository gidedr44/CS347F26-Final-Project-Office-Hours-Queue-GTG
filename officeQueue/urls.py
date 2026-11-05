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
]
