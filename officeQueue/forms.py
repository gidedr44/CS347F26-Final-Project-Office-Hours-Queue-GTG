from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import CalendarBlock, Course, OfficeHourQueue, OfficeHourSchedule, UserAccounts


class BootstrapFormMixin:
    """Give every widget Bootstrap's form classes so forms match the rest of the site."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            css = 'form-select' if isinstance(widget, forms.Select) else 'form-control'
            widget.attrs['class'] = f"{widget.attrs.get('class', '')} {css}".strip()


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


class CalendarBlockForm(BootstrapFormMixin, forms.ModelForm):
    """Create or edit a block of time on the logged-in professor's calendar."""

    class Meta:
        model = CalendarBlock
        fields = ['schedule', 'course', 'block_type', 'block_date', 'start_time', 'end_time', 'description']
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

    def clean_block_date(self):
        data = self.cleaned_data['block_date']
        # Only check new or changed dates, so an old block can still be edited.
        if 'block_date' in self.changed_data and data < timezone.localdate():
            raise ValidationError(_('Invalid date - office hours cannot be in the past.'))
        return data

    def clean(self):
        cleaned_data = super().clean()
        start, end = cleaned_data.get('start_time'), cleaned_data.get('end_time')
        if start and end and end <= start:
            self.add_error('end_time', _('End time must be after the start time.'))

        schedule, date = cleaned_data.get('schedule'), cleaned_data.get('block_date')
        if schedule and date and not (schedule.start_date <= date <= schedule.end_date):
            self.add_error('block_date', _(
                'Date must fall within the schedule (%(start)s to %(end)s).') % {
                    'start': schedule.start_date, 'end': schedule.end_date})
        return cleaned_data
