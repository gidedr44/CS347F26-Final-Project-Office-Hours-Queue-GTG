from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (UserAccounts, Department, Course, Schedule, ScheduleSession, SessionOverride, BusyTime,
                     OfficeHours, OfficeHourQueue)


class UserAccountsInline(admin.StackedInline):
    """Edit a user's profile on the same admin page as their login."""
    model = UserAccounts
    can_delete = False  # every login should keep its profile
    verbose_name_plural = 'profile'


class UserAdmin(BaseUserAdmin):
    inlines = [UserAccountsInline]

    def get_inlines(self, request, obj):
        # The post_save signal creates the profile when the user is added, so an inline on
        # the add page would insert a duplicate. Django sends you to the change page after
        # adding a user, and the profile can be filled in there.
        return self.inlines if obj else []


User = get_user_model()
admin.site.unregister(User)
admin.site.register(User, UserAdmin)

admin.site.register(UserAccounts)
admin.site.register(Department)
admin.site.register(Course)


class ScheduleSessionInline(admin.TabularInline):
    model = ScheduleSession
    extra = 1


class BusyTimeInline(admin.TabularInline):
    model = BusyTime
    extra = 0


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display = ['name', 'professor', 'start_date', 'end_date']
    inlines = [ScheduleSessionInline, BusyTimeInline]


@admin.register(BusyTime)
class BusyTimeAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'schedule', 'note']
    list_filter = ['kind']


class SessionOverrideInline(admin.TabularInline):
    model = SessionOverride
    extra = 0


@admin.register(ScheduleSession)
class ScheduleSessionAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'schedule', 'location']
    list_filter = ['day_of_week']
    inlines = [SessionOverrideInline]


@admin.register(SessionOverride)
class SessionOverrideAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'original_date', 'date', 'is_cancelled']
    list_filter = ['is_cancelled']


@admin.register(OfficeHours)
class OfficeHoursAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'professor', 'location']
    filter_horizontal = ['courses']


@admin.register(OfficeHourQueue)
class OfficeHourQueueAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'office_hours', 'session', 'session_date', 'status']
    list_filter = ['status', 'session_date']
