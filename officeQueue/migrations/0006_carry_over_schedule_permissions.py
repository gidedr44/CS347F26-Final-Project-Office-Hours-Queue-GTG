# Anyone who could add/change/delete/view the old schedules or calendar blocks gets the same
# permission on the models that replaced them, so professors keep their access.

from django.db import migrations

# Old model -> the new models that took over its job.
REPLACEMENTS = {
    'officehourschedule': ['schedule', 'schedulesession'],
    'calendarblock': ['officehours'],
}
ACTIONS = ['add', 'change', 'delete', 'view']


def carry_over_permissions(apps, schema_editor):
    from django.contrib.auth.management import create_permissions

    # Permissions are normally created after all migrations run; make the new ones now.
    app_config = apps.get_app_config('officeQueue')
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None

    Permission = apps.get_model('auth', 'Permission')
    for old_model, new_models in REPLACEMENTS.items():
        for action in ACTIONS:
            old = Permission.objects.filter(
                content_type__app_label='officeQueue', codename=f'{action}_{old_model}').first()
            if old is None:
                continue
            new = Permission.objects.filter(
                content_type__app_label='officeQueue',
                codename__in=[f'{action}_{model}' for model in new_models])
            for group in old.group_set.all():
                group.permissions.add(*new)
            for user in old.user_set.all():
                user.user_permissions.add(*new)


class Migration(migrations.Migration):

    dependencies = [
        ('officeQueue', '0005_schedule_sessions_office_hours'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.RunPython(carry_over_permissions, migrations.RunPython.noop),
    ]
