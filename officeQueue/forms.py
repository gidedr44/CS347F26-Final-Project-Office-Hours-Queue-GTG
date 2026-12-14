import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.db import transaction
from django.db.models import Q

from . import schedule_io
from .models import (BusyTime, Course, OfficeHourQueue, OfficeHours, Schedule, ScheduleSession, SessionOverride,
                     UserAccounts)

from django.contrib.auth import get_user_model

User = get_user_model()


class BootstrapFormMixin:
    """Give every widget Bootstrap's form classes so forms match the rest of the site."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.RadioSelect, forms.CheckboxInput)):  # also covers CheckboxSelectMultiple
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
    """A student adding themselves to the queue for one office hours session on one date."""
    question = forms.CharField(
        max_length=500, required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        help_text=_("Optional. Briefly describe what you'd like help with."))

    def __init__(self, *args, occurrence, student, **kwargs):
        self.occurrence = occurrence
        self.student = student
        super().__init__(*args, **kwargs)

    def clean_question(self):
        return self.cleaned_data['question'].strip()

    def clean(self):
        cleaned_data = super().clean()
        if self.student is None or self.student.role != UserAccounts.Role.STUDENT:
            raise ValidationError(_('Only students can join an office hours queue.'))
        if self.occurrence.is_cancelled:
            raise ValidationError(_('These office hours have been cancelled.'))
        if not self.occurrence.is_upcoming:
            raise ValidationError(_('These office hours have already happened.'))
        already_queued = self.occurrence.queue_entries.filter(
            student=self.student, status__in=OfficeHourQueue.ACTIVE_STATUSES).exists()
        if already_queued:
            raise ValidationError(_("You're already in the queue for these office hours."))
        return cleaned_data


class QueueEntryStatusForm(BootstrapFormMixin, forms.ModelForm):
    """A professor changing where a student is in the help process."""

    class Meta:
        model = OfficeHourQueue
        fields = ['status']
        help_texts = {'status': _('Mark the student as in progress, completed, or cancelled.')}


class ScheduleForm(BootstrapFormMixin, forms.ModelForm):
    """A named date range (e.g. a semester); its weekly sessions are edited alongside it."""

    class Meta:
        model = Schedule
        fields = ['name', 'start_date', 'end_date']
        help_texts = {
            'name': _('e.g. Fall 2026. You can reuse a schedule for several sets of office hours.'),
            'start_date': _('First day these sessions run.'),
            'end_date': _('Last day these sessions run.'),
        }
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean_end_date(self):
        data = self.cleaned_data['end_date']
        # Only check new or changed dates, so an old schedule can still be edited.
        if 'end_date' in self.changed_data and data < timezone.localdate():
            raise ValidationError(_('Invalid date - the schedule cannot end in the past.'))
        return data

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_date'), cleaned_data.get('end_date')
        if start and end and end < start:
            self.add_error('end_date', _('End date must be on or after the start date.'))
        return cleaned_data


class ScheduleSessionForm(BootstrapFormMixin, forms.ModelForm):
    """One weekly time slot in a schedule."""

    class Meta:
        model = ScheduleSession
        fields = ['day_of_week', 'start_time', 'end_time', 'location']
        labels = {'day_of_week': _('Day')}
        widgets = {
            'start_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'end_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'location': forms.TextInput(attrs={'placeholder': _("Office hours' location")}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_time'), cleaned_data.get('end_time')
        if start and end and end <= start:
            self.add_error('end_time', _('End time must be after the start time.'))
        return cleaned_data


class BaseScheduleSessionFormSet(forms.BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        if 'DELETE' in form.fields:  # added after the form's own fields were styled
            form.fields['DELETE'].widget.attrs['class'] = 'form-check-input'


ScheduleSessionFormSet = forms.inlineformset_factory(
    Schedule, ScheduleSession, form=ScheduleSessionForm, formset=BaseScheduleSessionFormSet,
    # The form's "Add another session" button adds rows. Only saved sessions can be removed;
    # an added row that isn't wanted can just be left blank.
    extra=0, min_num=1, validate_min=True, can_delete=True, can_delete_extra=False)


class BusyTimeForm(BootstrapFormMixin, forms.ModelForm):
    """One time the professor is busy: every week on a day, or once on a date."""

    class Meta:
        model = BusyTime
        fields = ['kind', 'day_of_week', 'date', 'start_time', 'end_time', 'course', 'note']
        labels = {'day_of_week': _('Every'), 'date': _('Or once on')}
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'start_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'end_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'note': forms.TextInput(attrs={'placeholder': _('Only you see this')}),
        }

    def __init__(self, *args, professor=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the professor's own courses can be attached to a class.
        self.fields['course'].queryset = Course.objects.filter(professor=professor)

    def clean(self):
        cleaned_data = super().clean()
        day, date = cleaned_data.get('day_of_week'), cleaned_data.get('date')
        if day is None and date is None and not self.has_error('date'):
            self.add_error('day_of_week', _('Choose a day of the week, or a single date.'))
        elif day is not None and date is not None:
            self.add_error('date', _('Choose either a day of the week or a single date, not both.'))
        start, end = cleaned_data.get('start_time'), cleaned_data.get('end_time')
        if start and end and end <= start:
            self.add_error('end_time', _('End time must be after the start time.'))
        return cleaned_data


class BaseBusyTimeFormSet(BaseScheduleSessionFormSet):
    def clean(self):
        super().clean()
        schedule = self.instance
        if not (schedule.start_date and schedule.end_date):
            return  # the schedule's own dates have errors, which are shown instead
        for form in self.forms:
            date = getattr(form, 'cleaned_data', {}).get('date')
            if date and not form.cleaned_data.get('DELETE') and not (
                    schedule.start_date <= date <= schedule.end_date):
                form.add_error('date', _('Date must fall within the schedule (%(start)s to %(end)s).') % {
                    'start': schedule.start_date, 'end': schedule.end_date})


BusyTimeFormSet = forms.inlineformset_factory(
    Schedule, BusyTime, form=BusyTimeForm, formset=BaseBusyTimeFormSet,
    # Busy times are optional; the "Add a busy time" button adds rows.
    extra=0, can_delete=True, can_delete_extra=False)


class SessionOverrideForm(BootstrapFormMixin, forms.ModelForm):
    """Change one meeting of a weekly session: move it, change its time or place, or cancel it."""

    class Meta:
        model = SessionOverride
        fields = ['is_cancelled', 'date', 'start_time', 'end_time', 'location']
        labels = {'is_cancelled': _('Cancel this meeting')}
        help_texts = {
            'is_cancelled': _('Students will see that these office hours are cancelled and can no longer join.'),
            'location': _('Leave blank to use the usual location.'),
        }
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'start_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'end_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
        }

    def __init__(self, *args, occurrence, **kwargs):
        self.occurrence = occurrence
        session = occurrence.session
        if kwargs.get('instance') is None or kwargs['instance'].pk is None:
            # Nothing changed yet: start from the regular meeting.
            kwargs.setdefault('initial', {
                'date': occurrence.scheduled_date, 'start_time': session.start_time,
                'end_time': session.end_time, 'location': session.location})
        super().__init__(*args, **kwargs)
        self.fields['location'].widget.attrs['placeholder'] = session.location or occurrence.office_hours.location

    def clean_date(self):
        data = self.cleaned_data['date']
        if 'date' in self.changed_data and data < timezone.localdate():
            raise ValidationError(_('Invalid date - office hours cannot be moved into the past.'))
        schedule = self.occurrence.session.schedule
        if not schedule.start_date <= data <= schedule.end_date:
            raise ValidationError(_('Date must fall within the schedule (%(start)s to %(end)s).') % {
                'start': schedule.start_date, 'end': schedule.end_date})
        return data

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_time'), cleaned_data.get('end_time')
        if start and end and end <= start:
            self.add_error('end_time', _('End time must be after the start time.'))
        return cleaned_data

    def matches_regular_meeting(self):
        """True when the submitted values are just the session's usual date, time and place."""
        session, data = self.occurrence.session, self.cleaned_data
        return (not data['is_cancelled'] and data['date'] == self.occurrence.scheduled_date
                and data['start_time'] == session.start_time and data['end_time'] == session.end_time
                and data['location'] in ('', session.location))


class CourseForm(BootstrapFormMixin, forms.ModelForm):
    """A professor adding one of their own courses."""

    class Meta:
        model = Course
        fields = ['course_name', 'course_number', 'section', 'department']


class OfficeHoursForm(BootstrapFormMixin, forms.ModelForm):
    """Which courses some office hours are for, which schedule they follow, and where they're held."""

    class Meta:
        model = OfficeHours
        fields = ['courses', 'schedule', 'location']
        help_texts = {
            'courses': _('Optional. Students see these office hours on each course\'s page. '
                         'You can link courses later.'),
            'schedule': _('The dates and weekly sessions these office hours are held on.'),
            'location': _("e.g. King 248. A session can set its own location in its schedule."),
        }
        widgets = {'courses': forms.CheckboxSelectMultiple}

    def __init__(self, *args, professor, **kwargs):
        super().__init__(*args, **kwargs)
        # Professors may only use their own schedules and courses.
        self.fields['schedule'].queryset = Schedule.objects.filter(professor=professor)
        self.fields['courses'].queryset = Course.objects.filter(professor=professor)


class OfficeHoursCourseFilterForm(BootstrapFormMixin, forms.Form):
    """Narrow a professor's list of office hours to one of their courses."""

    course = forms.ChoiceField(label=_('Course'), required=False)

    def __init__(self, *args, professor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['course'].choices = [
            ('', _('All courses')),
            *[(str(course.pk), str(course)) for course in Course.objects.filter(professor=professor)],
        ]

    def filter(self, office_hours):
        """Apply the chosen course to an office hours queryset; an invalid choice leaves it unfiltered."""
        if self.is_valid() and self.cleaned_data['course']:
            return office_hours.filter(courses=self.cleaned_data['course'])
        return office_hours


class IcsImportForm(BootstrapFormMixin, forms.Form):
    """Upload a calendar (.ics) file, e.g. exported from Google Calendar, to create a schedule."""
    MAX_DAYS = schedule_io.MAX_ICS_DAYS

    file = forms.FileField(
        label=_('Calendar file'),
        widget=forms.ClearableFileInput(attrs={'accept': '.ics,text/calendar'}),
        help_text=_('An .ics file from Google Calendar, Apple Calendar or Outlook.'))
    name = forms.CharField(
        label=_('New schedule name'), max_length=200, initial=_('Imported from Google Calendar'))
    start_date = forms.DateField(
        label=_('From'), widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        help_text=_('Only events on or after this date are imported.'))
    end_date = forms.DateField(
        label=_('To'), widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        help_text=_('Only events on or before this date. The new schedule runs from the first '
                    'imported meeting to the last.'))
    keyword = forms.CharField(
        label=_('Only events whose title contains'), max_length=100, required=False,
        help_text=_('Optional, e.g. "office hours". Leave blank to look at every timed event in the range.'))

    def __init__(self, *args, professor=None, **kwargs):
        self.import_data, self.notes = None, []
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields['start_date'].initial = today
        self.fields['end_date'].initial = today + datetime.timedelta(weeks=16)

    def clean_name(self):
        return self.cleaned_data['name'].strip()

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_date'), cleaned_data.get('end_date')
        if start and end:
            if end < start:
                self.add_error('end_date', _('The end date must be on or after the start date.'))
            elif (end - start).days > self.MAX_DAYS:
                self.add_error('end_date', _('Choose a range of a year or less.'))
        if self.errors or not cleaned_data.get('file'):
            return cleaned_data
        try:
            self.import_data, self.notes = schedule_io.ics_to_import_data(
                cleaned_data['file'], name=cleaned_data['name'], start_date=start, end_date=end,
                keyword=cleaned_data.get('keyword', ''))
        except schedule_io.ScheduleImportError as e:
            self.add_error('file', e.errors)
        return cleaned_data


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


class ProfileCoursesForm(BootstrapFormMixin, forms.Form):
    """Checkbox list for a student or professor to update their courses."""
    courses = forms.ModelMultipleChoiceField(
        queryset=Course.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label=_('Select your courses'),
    )

    def __init__(self, *args, account, **kwargs):
        self.account = account
        super().__init__(*args, **kwargs)

        if account.is_professor:
            # Show the professor's own courses plus any unassigned courses
            # so they can't accidentally reassign another professor's section.
            self.fields['courses'].queryset = (
                Course.objects
                .filter(Q(professor=account) | Q(professor__isnull=True))
                .select_related('department')
            )
            self.fields['courses'].initial = account.courses.all()
        else:
            self.fields['courses'].queryset = Course.objects.select_related('professor', 'department')
            self.fields['courses'].initial = account.student_courses.all()

    def save(self):
        selected = self.cleaned_data['courses']
        if self.account.is_professor:
            with transaction.atomic():
                # Unassign courses this professor unchecked
                self.account.courses.exclude(pk__in=selected).update(professor=None)
                # Assign checked courses to this professor
                selected.update(professor=self.account)
        else:
            self.account.student_courses.set(selected)