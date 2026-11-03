from django.shortcuts import render
from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue 


# Create your views here.
def index(request):
    return render(request, 'index.html')
