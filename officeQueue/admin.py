from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue


class UserAccountsInline(admin.StackedInline):
    """Edit a user's profile on the same admin page as their login."""
    model = UserAccounts
    can_delete = False  # every login should keep its profile
    verbose_name_plural = 'profile'


class UserAdmin(BaseUserAdmin):
    inlines = [UserAccountsInline]


User = get_user_model()
admin.site.unregister(User)
admin.site.register(User, UserAdmin)

admin.site.register(UserAccounts)
admin.site.register(Department)
admin.site.register(Course)
admin.site.register(OfficeHourSchedule)
admin.site.register(CalendarBlock)
admin.site.register(OfficeHourQueue)
