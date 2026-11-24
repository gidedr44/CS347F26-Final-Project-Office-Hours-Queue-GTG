import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import (WEEKDAY_NAMES, BlockSeries, CalendarBlock, Course, OfficeHourQueue,
                     OfficeHourSchedule, UserAccounts)


class BootstrapFormMixin:
    """Give every widget Bootstrap's form classes so forms match the rest of the site."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.RadioSelect):  # also covers CheckboxSelectMultiple
                css = 'form-check-input'
            elif isinstance(widget, forms.Select):
                css = 'form-select'
            else:
                css = 'form-control'
            widget.attrs['class'] = f"{widget.attrs.get('class', '')} {css}".strip()

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                attrs = self.fields[name].widget.attrs
                attrs['class'] = f"{attrs.get('class', '')} is-invalid".strip()


class JoinQueueForm(BootstrapFormMixin, forms.Form):
    """A student adding themselves to the queue for one office hours block."""
    question = forms.CharField(
        max_length=500, required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        help_text=_("Optional. Briefly describe what you'd like help with."))

    def __init__(self, *args, block, student, **kwargs):
        self.block = block
        self.student = student
        super().__init__(*args, **kwargs)

    def clean_question(self):
        return self.cleaned_data['question'].strip()

    def clean(self):
        cleaned_data = super().clean()
        block, student = self.block, self.student

        if student is None or student.role != UserAccounts.Role.STUDENT:
            raise ValidationError(_('Only students can join an office hours queue.'))
        if block.block_type != CalendarBlock.BlockType.OFFICE_HOURS:
            raise ValidationError(_('This time block is not office hours.'))
        if block.block_date < timezone.localdate():
            raise ValidationError(_('These office hours have already happened.'))
        already_queued = block.queue_entries.filter(
            student=student,
            status__in=[OfficeHourQueue.Status.WAITING, OfficeHourQueue.Status.IN_PROGRESS],
        ).exists()
        if already_queued:
            raise ValidationError(_("You're already in the queue for these office hours."))
        return cleaned_data


class QueueEntryStatusForm(BootstrapFormMixin, forms.ModelForm):
    """A professor changing where a student is in the help process."""

    class Meta:
        model = OfficeHourQueue
        fields = ['status']
        help_texts = {'status': _('Mark the student as in progress, completed, or cancelled.')}


class OfficeHourScheduleForm(BootstrapFormMixin, forms.ModelForm):
    """Create a named date range (e.g. a semester) that a professor's office hours belong to."""

    class Meta:
        model = OfficeHourSchedule
        fields = ['schedule_name', 'start_date', 'end_date']
        labels = {'schedule_name': _('Name')}
        help_texts = {
            'start_date': _('First day these office hours run.'),
            'end_date': _('Last day these office hours run.'),
        }
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean_end_date(self):
        data = self.cleaned_data['end_date']
        if data < timezone.localdate():
            raise ValidationError(_('Invalid date - the schedule cannot end in the past.'))
        return data

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_date'), cleaned_data.get('end_date')
        if start and end and end < start:
            self.add_error('end_date', _('End date must be on or after the start date.'))
        return cleaned_data


class BaseCalendarBlockForm(BootstrapFormMixin, forms.ModelForm):
    """Fields and checks shared by the one-off and weekly calendar block forms."""

    class Meta:
        model = CalendarBlock
        fields = ['schedule', 'course', 'block_type', 'start_time', 'end_time', 'description']
        labels = {
            'block_type': _('Type'),
            'block_date': _('Date'),
        }
        help_texts = {
            'schedule': _('Which of your schedules this block belongs to.'),
            'course': _('Optional. Leave blank if these hours are open to all your students.'),
            'description': _('Where the hours are held and what students should bring or prepare.'),
        }
        widgets = {
            'block_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'start_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'end_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, professor, **kwargs):
        super().__init__(*args, **kwargs)
        # Professors may only attach blocks to their own schedules and courses.
        self.fields['schedule'].queryset = OfficeHourSchedule.objects.filter(professor=professor)
        self.fields['course'].queryset = Course.objects.filter(professor=professor)

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_time'), cleaned_data.get('end_time')
        if start and end and end <= start:
            self.add_error('end_time', _('End time must be after the start time.'))
        return cleaned_data


class WeeklyCalendarBlockForm(BaseCalendarBlockForm):
    """Add a block on chosen weekdays, repeated across the rest of a schedule's date range."""

    days_of_week = forms.TypedMultipleChoiceField(
        label=_('Days of the week'),
        choices=list(enumerate(WEEKDAY_NAMES)),
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        help_text=_("A block is added on each of these days from the schedule's start date "
                    "(or today, if later) through its end date."))

    field_order = ['schedule', 'course', 'block_type', 'days_of_week', 'start_time', 'end_time', 'description']

    def occurrence_dates(self):
        """Every upcoming date in the schedule that falls on one of the chosen weekdays."""
        schedule = self.cleaned_data['schedule']
        weekdays = set(self.cleaned_data['days_of_week'])
        day = max(schedule.start_date, timezone.localdate())
        dates = []
        while day <= schedule.end_date:
            if day.weekday() in weekdays:
                dates.append(day)
            day += datetime.timedelta(days=1)
        return dates

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('schedule') and cleaned_data.get('days_of_week') and not self.occurrence_dates():
            self.add_error('days_of_week', _(
                'None of the selected days fall on an upcoming date in this schedule.'))
        return cleaned_data

    def save(self, commit=True):
        """Create a series with one block per occurrence date, and return the list of new blocks."""
        values = {name: self.cleaned_data[name] for name in self._meta.fields}
        series = BlockSeries(
            schedule=values['schedule'],
            days_of_week=','.join(str(day) for day in sorted(set(self.cleaned_data['days_of_week']))))
        blocks = [CalendarBlock(block_date=day, series=series, **values) for day in self.occurrence_dates()]
        if commit:
            with transaction.atomic():
                series.save()
                blocks = CalendarBlock.objects.bulk_create(blocks)
        return blocks


# How far an edit or delete of a block in a series reaches.
THIS_BLOCK, FOLLOWING_BLOCKS = 'this', 'following'


def series_scope_field(label):
    return forms.ChoiceField(
        label=label, initial=THIS_BLOCK, widget=forms.RadioSelect,
        choices=[(THIS_BLOCK, _('Only this block')),
                 (FOLLOWING_BLOCKS, _('This and all following blocks in the series'))])


class CalendarBlockForm(BaseCalendarBlockForm):
    """Edit a block of time, and optionally the later blocks in its weekly series."""

    # Fields copied to the later blocks when editing "this and following".
    SERIES_FIELDS = ['course', 'block_type', 'start_time', 'end_time', 'description']

    apply_to = series_scope_field(_('Apply changes to'))

    class Meta(BaseCalendarBlockForm.Meta):
        fields = ['schedule', 'course', 'block_type', 'block_date', 'start_time', 'end_time', 'description']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.updated_count = 0
        if not self.instance.series_id:
            del self.fields['apply_to']

    def clean_block_date(self):
        data = self.cleaned_data['block_date']
        # Only check new or changed dates, so an old block can still be edited.
        if 'block_date' in self.changed_data and data < timezone.localdate():
            raise ValidationError(_('Invalid date - office hours cannot be in the past.'))
        return data

    def clean(self):
        cleaned_data = super().clean()
        schedule, date = cleaned_data.get('schedule'), cleaned_data.get('block_date')
        if schedule and date and not (schedule.start_date <= date <= schedule.end_date):
            self.add_error('block_date', _(
                'Date must fall within the schedule (%(start)s to %(end)s).') % {
                    'start': schedule.start_date, 'end': schedule.end_date})

        # Each block in a series has its own date, so a new date or schedule can't be copied to the rest.
        moved = {'block_date', 'schedule'} & set(self.changed_data)
        if cleaned_data.get('apply_to') == FOLLOWING_BLOCKS and moved:
            self.add_error('apply_to', _(
                'To change the date or schedule, choose "Only this block".'))
        return cleaned_data

    def save(self, commit=True):
        block = super().save(commit)
        self.updated_count = 1
        if commit and self.cleaned_data.get('apply_to') == FOLLOWING_BLOCKS:
            values = {name: self.cleaned_data[name] for name in self.SERIES_FIELDS}
            self.updated_count = block.following_in_series().update(**values)
        return block


class BlockCourseFilterForm(BootstrapFormMixin, forms.Form):
    """Narrow a professor's list of blocks to one of their courses."""
    NO_COURSE = 'none'

    course = forms.ChoiceField(label=_('Course'), required=False)

    def __init__(self, *args, professor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['course'].choices = [
            ('', _('All courses')),
            (self.NO_COURSE, _('No specific course')),
            *[(str(course.pk), str(course)) for course in Course.objects.filter(professor=professor)],
        ]

    def filter(self, blocks):
        """Apply the chosen course to a block queryset; an invalid choice leaves it unfiltered."""
        if not self.is_valid():
            return blocks
        course = self.cleaned_data['course']
        if course == self.NO_COURSE:
            return blocks.filter(course__isnull=True)
        if course:
            return blocks.filter(course_id=course)
        return blocks


class CalendarBlockDeleteForm(BootstrapFormMixin, forms.Form):
    """Confirm deleting a block, and for a block in a series, whether to delete the later ones too."""

    apply_to = series_scope_field(_('Delete'))

    def __init__(self, *args, calendar_block, **kwargs):
        super().__init__(*args, **kwargs)
        if not calendar_block.series_id:
            del self.fields['apply_to']


class ProfileStudentUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Update a student's profile information."""

    class_year = forms.TypedChoiceField(
        coerce=int,
        label=_('Class year'),
        help_text=_('Expected graduation year'),
    )

    class Meta:
        model = UserAccounts
        fields = ['name', 'university_id', 'major', 'minor', 'class_year']
        error_messages = {
            'name': {'max_length': _('Name cannot exceed 200 characters.')},
            'major': {'max_length': _('Major degree cannot exceed 100 characters. (Use an abreviation)')},
            'minor': {'max_length': _('Minor degree cannot exceed 100 characters. (Use an abreviation)')},
        }
        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': _('Enter your name')}),
            'university_id': forms.TextInput(attrs={
                'placeholder': _('9-digit university ID')}),
            'major': forms.TextInput(attrs={
                'placeholder': _('Major degree')}),
            'minor': forms.TextInput(attrs={
                'placeholder': _('Minor degree')}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ('university_id', 'major'):
            self.fields[field_name].required = True

        # Build the year list at request time so it never goes stale across calendar years.
        current_year = timezone.localdate().year
        years = list(range(current_year, current_year + 9))

        # Preserve an existing saved year even if it falls outside the default window.
        if self.instance.class_year and self.instance.class_year not in years:
            years.append(self.instance.class_year)
            years.sort()

        self.fields['class_year'].choices = [
            ('', _('Select graduation year')),
            *((year, str(year)) for year in years),
        ]

    def clean_university_id(self):
        university_id = self.cleaned_data['university_id'].strip()
        if not university_id.isdigit() or len(university_id) != 9:
            raise ValidationError(_('A valid university ID must be 9 digits long and contain only numbers.'))
        return university_id

    def clean_major(self):
        major = self.cleaned_data['major'].strip()
        if any(char.isdigit() for char in major):
            raise ValidationError(_('Cannot contain numbers'))
        return major

    def clean_minor(self):
        minor = self.cleaned_data['minor'].strip()
        if any(char.isdigit() for char in minor):
            raise ValidationError(_('Cannot contain numbers'))
        return minor

class ProfileProfessorUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Update a professor's profile information."""

    class Meta:
        model = UserAccounts
        fields = ['name', 'university_id', 'department']
        error_messages = {
            'name': {'max_length': _('Name cannot exceed 200 characters.')},
        }
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': _('Enter your name')}),
            'university_id': forms.TextInput(attrs={'placeholder': _('9-digit university ID')}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Mark fields required on this form even though they allow blank=True on the model.
        for field_name in ('university_id', 'department'):
            self.fields[field_name].required = True
        self.fields['department'].empty_label = _('Select a department')

    def clean_university_id(self):
        university_id = self.cleaned_data['university_id'].strip()
        if not university_id.isdigit() or len(university_id) != 9:
            raise ValidationError(_('A valid university ID must be 9 digits long and contain only numbers.'))
        return university_id


class AccountDeleteForm(BootstrapFormMixin, forms.Form):
    """Require the user to confirm their password before deleting their account."""
    password = forms.CharField(
        label=_('Password'),
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'current-password',
            'placeholder': _('Enter your current password'),
        }),
        help_text=_('Enter your password to confirm you want to permanently delete your account.'),
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data['password']
        if not self.user.check_password(password):
            raise ValidationError(_('Incorrect password. Please try again.'))
        return password