# Creates the "Professors" group with the permissions professors need, and adds every
# existing professor to it. New and changed profiles are kept in step by officeQueue/signals.py.

from django.db import migrations

from officeQueue.professor_group import GROUP_NAME, codenames


def create_group(apps, schema_editor):
    from django.contrib.auth.management import create_permissions

    # Permissions are normally created after all migrations run; make sure they exist now.
    app_config = apps.get_app_config('officeQueue')
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None

    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    UserAccounts = apps.get_model('officeQueue', 'UserAccounts')

    group, _ = Group.objects.get_or_create(name=GROUP_NAME)
    group.permissions.set(Permission.objects.filter(
        content_type__app_label='officeQueue', codename__in=codenames()))
    for profile in UserAccounts.objects.filter(role='P', user__isnull=False).select_related('user'):
        profile.user.groups.add(group)


def remove_group(apps, schema_editor):
    apps.get_model('auth', 'Group').objects.filter(name=GROUP_NAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('officeQueue', '0013_course_course_id'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.RunPython(create_group, remove_group),
    ]
