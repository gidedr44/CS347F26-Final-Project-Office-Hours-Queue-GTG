from django.conf import settings
from django.db import models
from django.urls import reverse
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower


class Department(models.Model):
    """An academic department that users and courses belong to."""
    department_name = models.CharField(max_length=100, help_text="e.g. Computer Science")

    class Meta:
        ordering = ['department_name']
        constraints = [
            UniqueConstraint(
                Lower('department_name'),
                name='department_name_case_insensitive_unique',
                violation_error_message="Department already exists (case insensitive match)",
            ),
        ]

    def __str__(self):
        return self.department_name


class UserAccounts(models.Model):
    """A student or professor using the application."""

    class Role(models.TextChoices):
        STUDENT = 'S', 'Student'
        PROFESSOR = 'P', 'Professor'

    # The login this profile belongs to, so views can use request.user.profile.
    # Optional so professors can be listed (e.g. added via admin) before they sign up.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='profile')
    name = models.CharField(max_length=200, help_text='Any name you would like other users to see')
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=1, choices=Role.choices, default=Role.STUDENT)
    # null=True so blank IDs are stored as NULL and don't collide on the unique constraint.
    university_id = models.CharField(max_length=20, unique=True, null=True, blank=True,
                                     help_text='ID# given by your university')
    department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    major = models.CharField(max_length=100, blank=True, help_text='Major degree you are currently pursuing')
    minor = models.CharField(max_length=100, blank=True, help_text='Minor degree you are currently pursuing (if applicable)')
    class_year = models.PositiveIntegerField(
        null=True, blank=True, help_text='Expected graduation year')
    canvas_account = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'user account'
        verbose_name_plural = 'user accounts'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        """Returns the URL of this user's profile page."""
        return reverse('account-detail', args=[str(self.id)])

    @property
    def is_professor(self):
        return self.role == self.Role.PROFESSOR

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT


class Course(models.Model):
    """A class section taught by a professor."""
    course_name = models.CharField(max_length=200, help_text="e.g. Data Structures and Algorithms")
    course_number = models.CharField(max_length=20, help_text="e.g. CS 240")
    section = models.CharField(max_length=10, help_text="e.g. 001")
    professor = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='courses',
        limit_choices_to={'role': UserAccounts.Role.PROFESSOR})
    department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='courses')

    class Meta:
        ordering = ['course_number', 'section']
        constraints = [
            UniqueConstraint(fields=['course_number', 'section'], name='unique_course_section'),
        ]

    def __str__(self):
        return f'{self.course_number}-{self.section}: {self.course_name}'

    def get_absolute_url(self):
        return reverse('course-detail', args=[str(self.id)])


class OfficeHourSchedule(models.Model):
    """A named set of office hours a professor holds over a date range."""
    professor = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='schedules',
        limit_choices_to={'role': UserAccounts.Role.PROFESSOR})
    schedule_name = models.CharField(max_length=200, help_text="e.g. Fall 2026 Office Hours")
    start_date = models.DateField()
    end_date = models.DateField()
    calendar_source = models.CharField(
        max_length=100, blank=True, help_text="e.g. Google Calendar, if imported")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date', 'schedule_name']

    def __str__(self):
        return f'{self.schedule_name} ({self.professor})'


WEEKDAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']


class BlockSeries(models.Model):
    """Calendar blocks added together that repeat weekly on the same days and times."""
    schedule = models.ForeignKey(OfficeHourSchedule, on_delete=models.CASCADE, related_name='block_series')
    days_of_week = models.CharField(
        max_length=13, help_text="Comma-separated weekday numbers, where 0 is Monday, e.g. 0,2")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'block series'

    def __str__(self):
        return f'{self.schedule.schedule_name}: weekly on {self.get_days_display()}'

    @property
    def weekdays(self):
        return [int(day) for day in self.days_of_week.split(',') if day]

    def get_days_display(self):
        return ', '.join(WEEKDAY_NAMES[day] for day in self.weekdays)


class CalendarBlock(models.Model):
    """A single block of time on a professor's calendar."""

    class BlockType(models.TextChoices):
        OFFICE_HOURS = 'O', 'Office Hours'
        CLASS = 'C', 'Class'
        UNAVAILABLE = 'U', 'Unavailable'

    schedule = models.ForeignKey(OfficeHourSchedule, on_delete=models.CASCADE, related_name='blocks')
    # Set when the block was added as part of a weekly series; blank for one-off blocks.
    series = models.ForeignKey(
        BlockSeries, on_delete=models.CASCADE, null=True, blank=True, related_name='blocks')
    course = models.ForeignKey(
        Course, on_delete=models.SET_NULL, null=True, blank=True, related_name='blocks')
    block_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    block_type = models.CharField(max_length=1, choices=BlockType.choices, default=BlockType.OFFICE_HOURS)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['block_date', 'start_time']

    def __str__(self):
        return f'{self.get_block_type_display()} {self.block_date} {self.start_time:%H:%M}-{self.end_time:%H:%M}'

    def get_absolute_url(self):
        return reverse('block-detail', args=[str(self.id)])

    @property
    def professor(self):
        return self.schedule.professor

    def following_in_series(self):
        """This block plus every later block in its series (just this block if it has no series)."""
        if self.series_id is None:
            return CalendarBlock.objects.filter(pk=self.pk)
        return self.series.blocks.filter(block_date__gte=self.block_date)


class OfficeHourQueue(models.Model):
    """One student's place in the queue for an office hours block."""

    class Status(models.TextChoices):
        WAITING = 'W', 'Waiting'
        IN_PROGRESS = 'I', 'In Progress'
        COMPLETED = 'C', 'Completed'
        CANCELLED = 'X', 'Cancelled'

    block = models.ForeignKey(CalendarBlock, on_delete=models.CASCADE, related_name='queue_entries')
    student = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='queue_entries',
        limit_choices_to={'role': UserAccounts.Role.STUDENT})
    question = models.CharField(max_length=500, blank=True)
    queue_position = models.PositiveIntegerField()
    status = models.CharField(max_length=1, choices=Status.choices, default=Status.WAITING)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['block', 'queue_position']
        verbose_name = 'office hour queue entry'
        verbose_name_plural = 'office hour queue entries'
        permissions = [('can_manage_queue', 'Can view and manage the office hours queue')]

    def __str__(self):
        return f'{self.queue_position}. {self.student} ({self.get_status_display()})'
