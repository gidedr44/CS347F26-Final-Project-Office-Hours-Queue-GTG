# The models in 0001_initial were empty placeholders (only an id column), so
# this migration drops them and recreates them with their real fields. This
# lets anyone who already applied 0001 just run `migrate` without resetting
# their database.

import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('officeQueue', '0001_initial'),
    ]

    operations = [
        # Drop the empty placeholder tables from 0001.
        migrations.DeleteModel(name='CalendarBlock'),
        migrations.DeleteModel(name='Course'),
        migrations.DeleteModel(name='Department'),
        migrations.DeleteModel(name='OfficeHourQueue'),
        migrations.DeleteModel(name='OfficeHourSchedule'),
        migrations.DeleteModel(name='UserAccounts'),

        # Recreate them with the fields from the README's Data section.
        migrations.CreateModel(
            name='Course',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('course_name', models.CharField(help_text='e.g. Data Structures and Algorithms', max_length=200)),
                ('course_number', models.CharField(help_text='e.g. CS 240', max_length=20)),
                ('section', models.CharField(help_text='e.g. 001', max_length=10)),
            ],
            options={
                'ordering': ['course_number', 'section'],
            },
        ),
        migrations.CreateModel(
            name='OfficeHourSchedule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('schedule_name', models.CharField(help_text='e.g. Fall 2026 Office Hours', max_length=200)),
                ('start_date', models.DateField()),
                ('end_date', models.DateField()),
                ('calendar_source', models.CharField(blank=True, help_text='e.g. Google Calendar, if imported', max_length=100)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['-start_date', 'schedule_name'],
            },
        ),
        migrations.CreateModel(
            name='CalendarBlock',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('block_date', models.DateField()),
                ('start_time', models.TimeField()),
                ('end_time', models.TimeField()),
                ('block_type', models.CharField(choices=[('O', 'Office Hours'), ('C', 'Class'), ('U', 'Unavailable')], default='O', max_length=1)),
                ('description', models.TextField(blank=True)),
                ('course', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='blocks', to='officeQueue.course')),
                ('schedule', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='blocks', to='officeQueue.officehourschedule')),
            ],
            options={
                'ordering': ['block_date', 'start_time'],
            },
        ),
        migrations.CreateModel(
            name='Department',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('department_name', models.CharField(help_text='e.g. Computer Science', max_length=100)),
            ],
            options={
                'ordering': ['department_name'],
                'constraints': [models.UniqueConstraint(django.db.models.functions.text.Lower('department_name'), name='department_name_case_insensitive_unique', violation_error_message='Department already exists (case insensitive match)')],
            },
        ),
        migrations.AddField(
            model_name='course',
            name='department',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='courses', to='officeQueue.department'),
        ),
        migrations.CreateModel(
            name='UserAccounts',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text='First and last name', max_length=200)),
                ('email', models.EmailField(max_length=254, unique=True)),
                ('role', models.CharField(choices=[('S', 'Student'), ('P', 'Professor')], default='S', max_length=1)),
                ('university_id', models.CharField(max_length=20, unique=True)),
                ('major', models.CharField(blank=True, max_length=100)),
                ('minor', models.CharField(blank=True, max_length=100)),
                ('class_year', models.PositiveIntegerField(blank=True, help_text='Expected graduation year (students only)', null=True)),
                ('canvas_account', models.CharField(blank=True, max_length=100)),
                ('department', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='users', to='officeQueue.department')),
            ],
            options={
                'verbose_name': 'user account',
                'verbose_name_plural': 'user accounts',
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='officehourschedule',
            name='professor',
            field=models.ForeignKey(limit_choices_to={'role': 'P'}, on_delete=django.db.models.deletion.CASCADE, related_name='schedules', to='officeQueue.useraccounts'),
        ),
        migrations.CreateModel(
            name='OfficeHourQueue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('question', models.CharField(blank=True, max_length=500)),
                ('queue_position', models.PositiveIntegerField()),
                ('status', models.CharField(choices=[('W', 'Waiting'), ('I', 'In Progress'), ('C', 'Completed'), ('X', 'Cancelled')], default='W', max_length=1)),
                ('joined_at', models.DateTimeField(auto_now_add=True)),
                ('block', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='queue_entries', to='officeQueue.calendarblock')),
                ('student', models.ForeignKey(limit_choices_to={'role': 'S'}, on_delete=django.db.models.deletion.CASCADE, related_name='queue_entries', to='officeQueue.useraccounts')),
            ],
            options={
                'verbose_name': 'office hour queue entry',
                'verbose_name_plural': 'office hour queue entries',
                'ordering': ['block', 'queue_position'],
            },
        ),
        migrations.AddField(
            model_name='course',
            name='professor',
            field=models.ForeignKey(limit_choices_to={'role': 'P'}, on_delete=django.db.models.deletion.CASCADE, related_name='courses', to='officeQueue.useraccounts'),
        ),
        migrations.AddConstraint(
            model_name='course',
            constraint=models.UniqueConstraint(fields=('course_number', 'section'), name='unique_course_section'),
        ),
    ]
