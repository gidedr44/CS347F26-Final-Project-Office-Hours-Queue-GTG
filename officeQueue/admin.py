from django.contrib import admin
from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue

# Register your models here.
admin.site.register(UserAccounts)
admin.site.register(Department)
admin.site.register(Course)
admin.site.register(OfficeHourSchedule)
admin.site.register(CalendarBlock)
admin.site.register(OfficeHourQueue)
