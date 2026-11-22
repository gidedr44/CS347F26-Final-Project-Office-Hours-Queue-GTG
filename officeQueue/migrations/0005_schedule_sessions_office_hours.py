# Replaces dated calendar blocks with schedules of weekly sessions.
#
# The old blocks and their queue entries don't map cleanly onto weekly sessions, so they are
# dropped rather than converted. Recreate any schedules you need after migrating.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('officeQueue', '0004_block_series'),
    ]

    operations = [
        # Children first, so nothing still points at the tables being dropped.
        migrations.DeleteModel(name='OfficeHourQueue'),
        migrations.DeleteModel(name='CalendarBlock'),
        migrations.DeleteModel(name='BlockSeries'),
        migrations.DeleteModel(name='OfficeHourSchedule'),

        migrations.CreateModel(
            name='Schedule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text='e.g. Fall 2026', max_length=200)),
                ('start_date', models.DateField()),
                ('end_date', models.DateField()),
                ('professor', models.ForeignKey(
                    limit_choices_to={'role': 'P'}, on_delete=django.db.models.deletion.CASCADE,
                    related_name='schedules', to='officeQueue.useraccounts')),
            ],
            options={
                'ordering': ['-start_date', 'name'],
                'constraints': [models.CheckConstraint(
                    condition=models.Q(('end_date__gte', models.F('start_date'))),
                    name='schedule_ends_after_start',
                    violation_error_message='End date must be on or after the start date.')],
            },
        ),
        migrations.CreateModel(
            name='ScheduleSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('day_of_week', models.PositiveSmallIntegerField(choices=[
                    (0, 'Monday'), (1, 'Tuesday'), (2, 'Wednesday'), (3, 'Thursday'), (4, 'Friday'),
                    (5, 'Saturday'), (6, 'Sunday')])),
                ('start_time', models.TimeField()),
                ('end_time', models.TimeField()),
                ('location', models.CharField(
                    blank=True, help_text="Leave blank to use the office hours' location.", max_length=200)),
                ('schedule', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='sessions',
                    to='officeQueue.schedule')),
            ],
            options={
                'ordering': ['day_of_week', 'start_time'],
                'constraints': [models.CheckConstraint(
                    condition=models.Q(('end_time__gt', models.F('start_time'))),
                    name='session_ends_after_start',
                    violation_error_message='End time must be after the start time.')],
            },
        ),
        migrations.CreateModel(
            name='OfficeHours',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('location', models.CharField(
                    help_text='e.g. King 248. Sessions use this unless they set their own.', max_length=200)),
                ('courses', models.ManyToManyField(related_name='office_hours', to='officeQueue.course')),
                ('professor', models.ForeignKey(
                    limit_choices_to={'role': 'P'}, on_delete=django.db.models.deletion.CASCADE,
                    related_name='office_hours', to='officeQueue.useraccounts')),
                ('schedule', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='office_hours',
                    to='officeQueue.schedule')),
            ],
            options={
                'verbose_name': 'office hours',
                'verbose_name_plural': 'office hours',
                'ordering': ['-schedule__start_date', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='OfficeHourQueue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('session_date', models.DateField()),
                ('question', models.CharField(blank=True, max_length=500)),
                ('queue_position', models.PositiveIntegerField()),
                ('status', models.CharField(
                    choices=[('W', 'Waiting'), ('I', 'In Progress'), ('C', 'Completed'), ('X', 'Cancelled')],
                    default='W', max_length=1)),
                ('joined_at', models.DateTimeField(auto_now_add=True)),
                ('office_hours', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='queue_entries',
                    to='officeQueue.officehours')),
                ('session', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='queue_entries',
                    to='officeQueue.schedulesession')),
                ('student', models.ForeignKey(
                    limit_choices_to={'role': 'S'}, on_delete=django.db.models.deletion.CASCADE,
                    related_name='queue_entries', to='officeQueue.useraccounts')),
            ],
            options={
                'verbose_name': 'office hour queue entry',
                'verbose_name_plural': 'office hour queue entries',
                'ordering': ['session_date', 'session__start_time', 'queue_position'],
                'permissions': [('can_manage_queue', 'Can view and manage the office hours queue')],
            },
        ),
    ]
