import datetime
from dataclasses import dataclass
from functools import cached_property

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.db.models import CheckConstraint, F, Max, OuterRef, Q, Subquery, UniqueConstraint
from django.db.models.functions import Coalesce, Lower
from django.utils import timezone
from django.utils.dateformat import format as date_format, time_format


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
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'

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
    # course id should only be used for backend
    course_id = models.PositiveBigIntegerField(unique=True, null=True, blank=True)
    section = models.CharField(max_length=10, help_text="e.g. 001")
    professor = models.ForeignKey(UserAccounts, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='courses', limit_choices_to={'role': UserAccounts.Role.PROFESSOR})
    student = models.ManyToManyField(UserAccounts, blank=True, related_name='student_courses',
                                limit_choices_to={'role': UserAccounts.Role.STUDENT})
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


class Schedule(models.Model):
    """A date range (e.g. a semester) and the weekly sessions held during it.

    A professor can reuse one schedule for several sets of office hours.
    """
    professor = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='schedules',
        limit_choices_to={'role': UserAccounts.Role.PROFESSOR})
    name = models.CharField(max_length=200, help_text="e.g. Fall 2026")
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        ordering = ['-start_date', 'name']
        constraints = [
            CheckConstraint(condition=Q(end_date__gte=F('start_date')), name='schedule_ends_after_start',
                            violation_error_message='End date must be on or after the start date.'),
        ]

    def __str__(self):
        return f'{self.name} ({date_format(self.start_date, "n/j/Y")} – {date_format(self.end_date, "n/j/Y")})'

    def get_sessions_display(self):
        return ', '.join(str(session) for session in self.sessions.all())

    def cancel_entries_outside_dates(self):
        """Cancel upcoming queue entries that no longer fall within the schedule; returns how many.

        Date changes outside the schedule are removed too, since those dates no longer exist.
        """
        today = timezone.localdate()
        outside = Q(session_date__lt=self.start_date) | Q(session_date__gt=self.end_date)
        cancelled = (OfficeHourQueue.objects
                     .filter(outside, session__schedule=self, session_date__gte=today,
                             status__in=OfficeHourQueue.ACTIVE_STATUSES)
                     .update(status=OfficeHourQueue.Status.CANCELLED))
        SessionOverride.objects.filter(
            Q(original_date__lt=self.start_date) | Q(original_date__gt=self.end_date),
            session__schedule=self, original_date__gte=today).delete()
        return cancelled


class ScheduleSession(models.Model):
    """A time slot that repeats every week of its schedule, e.g. Mondays 10–11."""

    class Weekday(models.IntegerChoices):
        MONDAY = 0, 'Monday'
        TUESDAY = 1, 'Tuesday'
        WEDNESDAY = 2, 'Wednesday'
        THURSDAY = 3, 'Thursday'
        FRIDAY = 4, 'Friday'
        SATURDAY = 5, 'Saturday'
        SUNDAY = 6, 'Sunday'

    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name='sessions')
    # Matches datetime.date.weekday(), where 0 is Monday.
    day_of_week = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    location = models.CharField(
        max_length=200, blank=True, help_text="Leave blank to use the office hours' location.")

    class Meta:
        ordering = ['day_of_week', 'start_time']
        constraints = [
            CheckConstraint(condition=Q(end_time__gt=F('start_time')), name='session_ends_after_start',
                            violation_error_message='End time must be after the start time.'),
        ]

    def __str__(self):
        return (f'{self.get_day_of_week_display()} '
                f'{time_format(self.start_time, "g:i A")} – {time_format(self.end_time, "g:i A")}')

    def dates(self, start=None, end=None):
        """Every date this session meets, within the schedule and between start and end if given."""
        first = max(self.schedule.start_date, start or self.schedule.start_date)
        last = min(self.schedule.end_date, end or self.schedule.end_date)
        day = first + datetime.timedelta(days=(self.day_of_week - first.weekday()) % 7)
        dates = []
        while day <= last:
            dates.append(day)
            day += datetime.timedelta(weeks=1)
        return dates

    def meets_on(self, date):
        """Whether this session regularly meets on `date` (ignoring any change to that one date)."""
        return (date.weekday() == self.day_of_week
                and self.schedule.start_date <= date <= self.schedule.end_date)

    def override_for(self, date):
        """The change made to this session's meeting on `date`, if any."""
        if 'overrides' in getattr(self, '_prefetched_objects_cache', {}):
            return next((override for override in self.overrides.all() if override.original_date == date), None)
        return self.overrides.filter(original_date=date).first()

    def reschedule_from(self, old_day_of_week):
        """After this session moves to a new day, bring its upcoming queues and date changes along.

        Each meeting moves to the next date on the new day (Monday 11/23 -> Wednesday 11/25), or to
        the new day earlier that week if the schedule ends first. Queue entries that can't move are
        cancelled. Returns (moved, cancelled) counts of queue entries.
        """
        today = timezone.localdate()
        shift = (self.day_of_week - old_day_of_week) % 7

        def new_date(old):
            for candidate in (old + datetime.timedelta(days=shift), old + datetime.timedelta(days=shift - 7)):
                if candidate >= today and self.meets_on(candidate):
                    return candidate
            return None

        old_dates = {*self.queue_entries.filter(session_date__gte=today).values_list('session_date', flat=True),
                     *self.overrides.filter(original_date__gte=today).values_list('original_date', flat=True)}
        moved = cancelled = 0
        for old in sorted(day for day in old_dates if day.weekday() == old_day_of_week):
            new = new_date(old)
            entries = self.queue_entries.filter(session_date=old)
            override = self.overrides.filter(original_date=old).first()
            if new is None:
                cancelled += entries.filter(status__in=OfficeHourQueue.ACTIVE_STATUSES).update(
                    status=OfficeHourQueue.Status.CANCELLED)
                if override:
                    override.delete()
                continue

            # Each office hours has its own queue; join the end of any queue already on the new date.
            for office_hours_id in set(entries.values_list('office_hours', flat=True)):
                last = self.queue_entries.filter(office_hours_id=office_hours_id, session_date=new).aggregate(
                    Max('queue_position'))['queue_position__max'] or 0
                moved += entries.filter(office_hours_id=office_hours_id).update(
                    session_date=new, queue_position=F('queue_position') + last)

            if override and self.overrides.filter(original_date=new).exists():
                override.delete()  # the new date already has its own change
            elif override:
                if override.date == old:  # only its time or place had changed, so it moves too
                    override.date = new
                override.original_date = new
                override.save()
        return moved, cancelled


class SessionOverride(models.Model):
    """A change to one meeting of a weekly session: a new date, time or location, or cancelled.

    Queue entries keep the session's regular date, so moving a meeting doesn't move its queue away.
    """
    session = models.ForeignKey(ScheduleSession, on_delete=models.CASCADE, related_name='overrides')
    original_date = models.DateField(help_text="The date the session regularly meets.")
    date = models.DateField(help_text="The date it meets instead.")
    start_time = models.TimeField()
    end_time = models.TimeField()
    location = models.CharField(
        max_length=200, blank=True, help_text="Leave blank to use the session's usual location.")
    is_cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ['original_date']
        constraints = [
            UniqueConstraint(fields=['session', 'original_date'], name='one_override_per_session_date'),
            CheckConstraint(condition=Q(end_time__gt=F('start_time')), name='override_ends_after_start',
                            violation_error_message='End time must be after the start time.'),
        ]

    def __str__(self):
        change = 'cancelled' if self.is_cancelled else f'moved to {self.date} {self.start_time:%H:%M}'
        return f'{self.session} on {self.original_date}: {change}'


def times_overlap(start, end, other_start, other_end):
    """Whether two time ranges on the same day overlap (touching end to start doesn't count)."""
    return start < other_end and other_start < end


class BusyTime(models.Model):
    """A time the professor isn't available, such as a class they teach or a meeting.

    It either repeats every week of its schedule (`day_of_week`) or happens once (`date`).
    Students see that the professor is busy, and for a class, which course; the note is
    only shown to the professor.
    """

    class Kind(models.TextChoices):
        CLASS = 'C', 'Class'
        UNAVAILABLE = 'U', 'Unavailable'

    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name='busy_times')
    kind = models.CharField(max_length=1, choices=Kind.choices, default=Kind.CLASS)
    day_of_week = models.PositiveSmallIntegerField(
        choices=ScheduleSession.Weekday.choices, null=True, blank=True,
        help_text="For a busy time that repeats every week.")
    date = models.DateField(null=True, blank=True, help_text="For a busy time that happens once.")
    start_time = models.TimeField()
    end_time = models.TimeField()
    course = models.ForeignKey(
        Course, on_delete=models.SET_NULL, null=True, blank=True, related_name='busy_times',
        help_text="Optional. The course being taught, for a class.")
    note = models.CharField(max_length=200, blank=True, help_text="Only you see this, e.g. \"Faculty meeting\".")

    class Meta:
        ordering = ['day_of_week', 'date', 'start_time']
        verbose_name = 'busy time'
        constraints = [
            CheckConstraint(
                condition=(Q(day_of_week__isnull=False, date__isnull=True)
                           | Q(day_of_week__isnull=True, date__isnull=False)),
                name='busy_time_weekly_or_once',
                violation_error_message='Choose either a day of the week or a single date, not both.'),
            CheckConstraint(condition=Q(end_time__gt=F('start_time')), name='busy_time_ends_after_start',
                            violation_error_message='End time must be after the start time.'),
        ]

    def __str__(self):
        when = (f'{self.get_day_of_week_display()}s' if self.is_weekly
                else date_format(self.date, 'D n/j/Y'))
        return f'{self.get_label()}, {when} {time_format(self.start_time, "g:i A")} – {time_format(self.end_time, "g:i A")}'

    @property
    def is_weekly(self):
        return self.day_of_week is not None

    def get_label(self):
        """What students see, e.g. "Class (CS 240-001)" or "Unavailable"."""
        if self.kind == self.Kind.CLASS and self.course_id:
            return f'{self.get_kind_display()} ({self.course.course_number}-{self.course.section})'
        return self.get_kind_display()

    def dates(self, start=None, end=None):
        """Every date this busy time happens, within the schedule and between start and end if given."""
        first = max(self.schedule.start_date, start or self.schedule.start_date)
        last = min(self.schedule.end_date, end or self.schedule.end_date)
        if not self.is_weekly:
            return [self.date] if first <= self.date <= last else []
        day = first + datetime.timedelta(days=(self.day_of_week - first.weekday()) % 7)
        dates = []
        while day <= last:
            dates.append(day)
            day += datetime.timedelta(weeks=1)
        return dates

    def happens_on(self, date):
        return bool(self.dates(date, date))

    def overlaps(self, start, end):
        return times_overlap(self.start_time, self.end_time, start, end)


@dataclass(frozen=True)
class BusyOccurrence:
    """A busy time on one particular date, for showing on a calendar."""
    busy_time: BusyTime
    date: datetime.date

    @property
    def start_time(self):
        return self.busy_time.start_time

    @property
    def end_time(self):
        return self.busy_time.end_time


def busy_occurrences(busy_times, start, end):
    """Each date between start and end that any of `busy_times` happens on, in time order."""
    found = [BusyOccurrence(busy_time, day) for busy_time in busy_times for day in busy_time.dates(start, end)]
    return sorted(found, key=lambda busy: (busy.date, busy.start_time))


def schedule_overlaps(schedule):
    """Office hours sessions in `schedule` that overlap one of its busy times, as readable messages."""
    sessions = list(schedule.sessions.prefetch_related('overrides'))
    problems = []
    for busy in schedule.busy_times.select_related('course'):
        for session in sessions:
            if busy.is_weekly:
                if busy.day_of_week == session.day_of_week and busy.overlaps(session.start_time, session.end_time):
                    problems.append(f'Every {session} overlaps {busy}.')
            elif session.meets_on(busy.date):
                override = session.override_for(busy.date)
                if override is None:
                    start, end = session.start_time, session.end_time
                elif override.is_cancelled or override.date != busy.date:
                    continue  # that week's meeting isn't held on this date
                else:
                    start, end = override.start_time, override.end_time
                if busy.overlaps(start, end):
                    problems.append(f'{session} on {date_format(busy.date, "n/j")} overlaps {busy}.')
    return problems


def busy_conflicts(professor, date, start, end):
    """The professor's busy times (across all their schedules) on `date` that overlap start to end."""
    busy_times = BusyTime.objects.filter(schedule__professor=professor).select_related('schedule', 'course')
    return [busy for busy in busy_times if busy.happens_on(date) and busy.overlaps(start, end)]


class OfficeHours(models.Model):
    """A professor's office hours for some courses, held on a schedule's weekly sessions."""
    professor = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='office_hours',
        limit_choices_to={'role': UserAccounts.Role.PROFESSOR})
    # Optional, so office hours can be set up before the professor's courses are added.
    courses = models.ManyToManyField(Course, related_name='office_hours', blank=True)
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name='office_hours')
    location = models.CharField(
        max_length=200, help_text="e.g. King 248. Sessions use this unless they set their own.")

    class Meta:
        ordering = ['-schedule__start_date', 'pk']
        verbose_name = 'office hours'
        verbose_name_plural = 'office hours'

    def __str__(self):
        return f'{self.get_courses_display() or "Office hours"} – {self.schedule.name}'

    def get_absolute_url(self):
        return reverse('office-hours-detail', args=[str(self.id)])

    def get_courses_display(self):
        return ', '.join(f'{course.course_number}-{course.section}' for course in self.courses.all())

    def occurrences(self, start=None, end=None):
        """Each meeting held between start and end (inclusive), in time order.

        Uses each meeting's actual date, so one moved into or out of the range is counted correctly.
        """
        found = [SessionOccurrence(self, session, date)
                 for session in self.schedule.sessions.all()
                 for date in session.dates()]
        found = [occurrence for occurrence in found
                 if (start is None or occurrence.date >= start) and (end is None or occurrence.date <= end)]
        return sorted(found, key=lambda occurrence: (occurrence.date, occurrence.start_time))

    def upcoming_occurrences(self, days=14):
        today = timezone.localdate()
        return self.occurrences(today, today + datetime.timedelta(days=days - 1))


@dataclass(frozen=True)
class SessionOccurrence:
    """One meeting of a weekly session for some office hours. Each meeting has its own queue.

    Not stored in the database. It's identified by the date the session regularly meets on
    (`scheduled_date`); if the professor changed that one meeting, `date`, the times and the
    location reflect the change.
    """
    office_hours: OfficeHours
    session: ScheduleSession
    scheduled_date: datetime.date

    @cached_property
    def override(self):
        return self.session.override_for(self.scheduled_date)

    @property
    def date(self):
        return self.override.date if self.override else self.scheduled_date

    @property
    def start_time(self):
        return self.override.start_time if self.override else self.session.start_time

    @property
    def end_time(self):
        return self.override.end_time if self.override else self.session.end_time

    @property
    def location(self):
        return ((self.override and self.override.location)
                or self.session.location or self.office_hours.location)

    @property
    def is_cancelled(self):
        return bool(self.override and self.override.is_cancelled)

    @property
    def is_changed(self):
        """Moved, retimed or relocated (but not cancelled) for this one date."""
        return self.override is not None and not self.override.is_cancelled

    @property
    def professor(self):
        return self.office_hours.professor

    @property
    def is_upcoming(self):
        return self.date >= timezone.localdate()

    @property
    def queue_entries(self):
        return OfficeHourQueue.objects.filter(
            office_hours=self.office_hours, session=self.session, session_date=self.scheduled_date)

    def _url_args(self):
        return [self.office_hours.pk, self.session.pk, self.scheduled_date]

    def get_absolute_url(self):
        return reverse('session-detail', args=self._url_args())

    def get_join_url(self):
        return reverse('join-queue', args=self._url_args())

    def get_change_url(self):
        return reverse('session-change', args=self._url_args())


class OfficeHourQueueQuerySet(models.QuerySet):
    def with_occurrence_date(self):
        """Annotate `occurrence_date`: when the meeting actually happens, after any change to it."""
        moved_to = SessionOverride.objects.filter(
            session=OuterRef('session'), original_date=OuterRef('session_date')).values('date')[:1]
        return self.annotate(occurrence_date=Coalesce(Subquery(moved_to), F('session_date')))

    def upcoming(self):
        return self.with_occurrence_date().filter(occurrence_date__gte=timezone.localdate())


class OfficeHourQueue(models.Model):
    """One student's place in the queue for an office hours session on a given date."""

    class Status(models.TextChoices):
        WAITING = 'W', 'Waiting'
        IN_PROGRESS = 'I', 'In Progress'
        COMPLETED = 'C', 'Completed'
        CANCELLED = 'X', 'Cancelled'

    ACTIVE_STATUSES = [Status.WAITING, Status.IN_PROGRESS]

    office_hours = models.ForeignKey(OfficeHours, on_delete=models.CASCADE, related_name='queue_entries')
    session = models.ForeignKey(ScheduleSession, on_delete=models.CASCADE, related_name='queue_entries')
    # The date the session regularly meets on, even if that one meeting was moved.
    session_date = models.DateField()
    student = models.ForeignKey(
        UserAccounts, on_delete=models.CASCADE, related_name='queue_entries',
        limit_choices_to={'role': UserAccounts.Role.STUDENT})
    question = models.CharField(max_length=500, blank=True)
    queue_position = models.PositiveIntegerField()
    status = models.CharField(max_length=1, choices=Status.choices, default=Status.WAITING)
    joined_at = models.DateTimeField(auto_now_add=True)

    objects = OfficeHourQueueQuerySet.as_manager()

    class Meta:
        ordering = ['session_date', 'session__start_time', 'queue_position']
        verbose_name = 'office hour queue entry'
        verbose_name_plural = 'office hour queue entries'
        permissions = [('can_manage_queue', 'Can view and manage the office hours queue')]

    def __str__(self):
        return f'{self.queue_position}. {self.student} ({self.get_status_display()})'

    @cached_property
    def occurrence(self):
        return SessionOccurrence(self.office_hours, self.session, self.session_date)
