"""Export an office hours schedule to JSON or iCalendar (.ics), and import one back from JSON.

The JSON file describes one schedule and every block in it. It never contains database ids,
so a file exported on one site (or laptop) can be imported on another:

- The schedule always goes to whoever imports it.
- Courses are matched by course number and section among the importing professor's courses.
- Weekly series are numbered within the file, and each block says which series (if any) it is in.

Example:

    {
      "format": "officequeue-schedule",
      "version": 1,
      "schedule": {"name": "Fall 2026 Office Hours", "start_date": "2026-08-24",
                   "end_date": "2026-12-15", "calendar_source": ""},
      "series": [{"id": 1, "days_of_week": ["Monday", "Wednesday"]}],
      "blocks": [
        {"date": "2026-11-23", "start_time": "10:00", "end_time": "11:00",
         "type": "Office Hours", "course": {"course_number": "CS 240", "section": "001"},
         "description": "ENGEO 2125", "series": 1}
      ]
    }
"""
import datetime
import json

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import WEEKDAY_NAMES, BlockSeries, CalendarBlock, Course, OfficeHourSchedule

FORMAT_NAME = 'officequeue-schedule'
FORMAT_VERSION = 1
MAX_IMPORT_BYTES = 1024 * 1024  # 1 MB is thousands of blocks; anything bigger is a mistake.
MAX_BLOCKS = 2000
MAX_ERRORS_SHOWN = 10

# Block types are written by their display name ("Office Hours") so the file is easy to read.
TYPE_BY_LABEL = {label.lower(): value for value, label in CalendarBlock.BlockType.choices}


class ScheduleImportError(Exception):
    """The uploaded file can't be imported. `errors` is a list of messages to show the user."""

    def __init__(self, errors):
        super().__init__('; '.join(errors))
        self.errors = errors


# --- Export -------------------------------------------------------------------

def export_schedule(schedule):
    """A JSON-ready dict describing `schedule` and all of its blocks."""
    blocks = schedule.blocks.select_related('course').order_by('block_date', 'start_time')
    # Number series 1, 2, 3... in the order their first block appears.
    series_numbers = {}
    for block in blocks:
        if block.series_id and block.series_id not in series_numbers:
            series_numbers[block.series_id] = len(series_numbers) + 1
    series_by_id = BlockSeries.objects.in_bulk(series_numbers)

    return {
        'format': FORMAT_NAME,
        'version': FORMAT_VERSION,
        'exported_at': timezone.now().isoformat(timespec='seconds'),
        'schedule': {
            'name': schedule.schedule_name,
            'start_date': schedule.start_date.isoformat(),
            'end_date': schedule.end_date.isoformat(),
            'calendar_source': schedule.calendar_source,
        },
        'series': [
            {'id': number, 'days_of_week': [WEEKDAY_NAMES[day] for day in series_by_id[pk].weekdays]}
            for pk, number in series_numbers.items()
        ],
        'blocks': [
            {
                'date': block.block_date.isoformat(),
                'start_time': block.start_time.strftime('%H:%M'),
                'end_time': block.end_time.strftime('%H:%M'),
                'type': block.get_block_type_display(),
                'course': ({'course_number': block.course.course_number, 'section': block.course.section}
                           if block.course else None),
                'description': block.description,
                'series': series_numbers.get(block.series_id),
            }
            for block in blocks
        ],
    }


def export_filename(schedule, extension):
    """A safe download name such as fall-2026-office-hours.json."""
    slug = ''.join(c if c.isalnum() else '-' for c in schedule.schedule_name.lower())
    slug = '-'.join(part for part in slug.split('-') if part) or 'schedule'
    return f'{slug}.{extension}'


# --- iCalendar (.ics) export --------------------------------------------------

def _ics_escape(text):
    return (text.replace('\\', '\\\\').replace(';', r'\;').replace(',', r'\,')
            .replace('\r\n', r'\n').replace('\n', r'\n'))


def _ics_fold(line):
    """iCalendar lines must be at most 75 bytes; longer ones continue on lines starting with a space."""
    data = line.encode('utf-8')
    if len(data) <= 75:
        return [line]
    parts, current = [], b''
    for char in line:
        encoded = char.encode('utf-8')
        if len(current) + len(encoded) > (75 if not parts else 74):
            parts.append(current.decode('utf-8'))
            current = b''
        current += encoded
    parts.append(current.decode('utf-8'))
    return [parts[0]] + [' ' + part for part in parts[1:]]


def _ics_utc(date, time):
    """A local date and time as an iCalendar UTC timestamp, e.g. 20261123T150000Z."""
    local = timezone.make_aware(datetime.datetime.combine(date, time))
    return local.astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')


def export_ics(schedule, host='officequeue', office_hours_only=False):
    """The schedule's blocks as an iCalendar file that Google, Apple and Outlook calendars can open.

    With office_hours_only, class and unavailable blocks are left out (for students and other viewers).
    """
    stamp = timezone.now().astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//GTG//Office Hours Queue//EN',
        'CALSCALE:GREGORIAN',
        f'X-WR-CALNAME:{_ics_escape(schedule.schedule_name)}',
    ]
    blocks = schedule.blocks.select_related('course').order_by('block_date', 'start_time')
    if office_hours_only:
        blocks = blocks.filter(block_type=CalendarBlock.BlockType.OFFICE_HOURS)
    for block in blocks:
        summary = block.get_block_type_display()
        if block.course:
            summary += f' - {block.course.course_number}-{block.course.section}'
        lines += [
            'BEGIN:VEVENT',
            f'UID:block-{block.pk}@{host}',
            f'DTSTAMP:{stamp}',
            f'DTSTART:{_ics_utc(block.block_date, block.start_time)}',
            f'DTEND:{_ics_utc(block.block_date, block.end_time)}',
            f'SUMMARY:{_ics_escape(summary)}',
        ]
        if block.description:
            lines.append(f'DESCRIPTION:{_ics_escape(block.description)}')
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ''.join(f'{folded}\r\n' for line in lines for folded in _ics_fold(line))


# --- Import -------------------------------------------------------------------

def parse_upload(uploaded_file):
    """Read an uploaded file as JSON, raising ScheduleImportError with a readable message."""
    if uploaded_file.size > MAX_IMPORT_BYTES:
        raise ScheduleImportError([_('The file is too large (the limit is 1 MB).')])
    try:
        return json.loads(uploaded_file.read().decode('utf-8-sig'))
    except UnicodeDecodeError:
        raise ScheduleImportError([_('The file is not a text file. Choose a .json file exported from this site.')])
    except json.JSONDecodeError as e:
        raise ScheduleImportError([_('The file is not valid JSON (line %(line)d, column %(col)d: %(msg)s).') % {
            'line': e.lineno, 'col': e.colno, 'msg': e.msg}])


def _date(value, where, errors):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        errors.append(_('%(where)s: "%(value)s" is not a date in YYYY-MM-DD form.') % {
            'where': where, 'value': value})


def _time(value, where, errors):
    try:
        return datetime.time.fromisoformat(value)
    except (TypeError, ValueError):
        errors.append(_('%(where)s: "%(value)s" is not a time in HH:MM form.') % {
            'where': where, 'value': value})


def validate_schedule_data(data, professor):
    """Check parsed JSON and turn it into plain Python values ready to save.

    Raises ScheduleImportError listing every problem found (up to MAX_ERRORS_SHOWN),
    so the professor can fix the whole file at once.
    """
    if not isinstance(data, dict) or data.get('format') != FORMAT_NAME:
        raise ScheduleImportError([_("This isn't an office hours schedule file. "
                                     "Choose a .json file made with this site's Export button.")])
    if data.get('version') != FORMAT_VERSION:
        raise ScheduleImportError([_('This file uses format version %(found)s, but this site reads version '
                                     '%(expected)s.') % {'found': data.get('version'), 'expected': FORMAT_VERSION}])

    errors = []
    raw_schedule = data.get('schedule')
    raw_series = data.get('series', [])
    raw_blocks = data.get('blocks', [])
    if not isinstance(raw_schedule, dict):
        raise ScheduleImportError([_('The file has no "schedule" section.')])
    if not isinstance(raw_series, list) or not isinstance(raw_blocks, list):
        raise ScheduleImportError([_('"series" and "blocks" must be lists.')])
    if len(raw_blocks) > MAX_BLOCKS:
        raise ScheduleImportError([_('The file has %(count)d blocks; the limit is %(max)d.') % {
            'count': len(raw_blocks), 'max': MAX_BLOCKS}])

    # The schedule itself.
    name = str(raw_schedule.get('name') or '').strip()
    max_name = OfficeHourSchedule._meta.get_field('schedule_name').max_length
    if not name:
        errors.append(_('Schedule: a name is required.'))
    elif len(name) > max_name:
        errors.append(_('Schedule: the name is longer than %(max)d characters.') % {'max': max_name})
    start = _date(raw_schedule.get('start_date'), _('Schedule start date'), errors)
    end = _date(raw_schedule.get('end_date'), _('Schedule end date'), errors)
    if start and end and end < start:
        errors.append(_('Schedule: the end date is before the start date.'))
    source = str(raw_schedule.get('calendar_source') or '')[:100]

    # Weekly series, keyed by the number used in this file.
    series = {}
    for index, item in enumerate(raw_series, start=1):
        where = _('Series %(n)d') % {'n': index}
        if not isinstance(item, dict) or not isinstance(item.get('id'), int):
            errors.append(_('%(where)s: needs a whole-number "id".') % {'where': where})
            continue
        days = item.get('days_of_week')
        if not isinstance(days, list) or not days or any(day not in WEEKDAY_NAMES for day in days):
            errors.append(_('%(where)s: "days_of_week" must list day names such as "Monday".') % {'where': where})
            continue
        series[item['id']] = sorted({WEEKDAY_NAMES.index(day) for day in days})

    # Blocks. Courses are looked up once, among the importing professor's own courses.
    courses = {(c.course_number.lower(), c.section.lower()): c for c in Course.objects.filter(professor=professor)}
    blocks = []
    for index, item in enumerate(raw_blocks, start=1):
        where = _('Block %(n)d') % {'n': index}
        if not isinstance(item, dict):
            errors.append(_('%(where)s: must be an object.') % {'where': where})
            continue
        block_errors = []
        date = _date(item.get('date'), where, block_errors)
        start_time = _time(item.get('start_time'), where, block_errors)
        end_time = _time(item.get('end_time'), where, block_errors)
        if start_time and end_time and end_time <= start_time:
            block_errors.append(_('%(where)s: the end time must be after the start time.') % {'where': where})
        if date and start and end and not (start <= date <= end):
            block_errors.append(_('%(where)s: %(date)s is outside the schedule (%(start)s to %(end)s).') % {
                'where': where, 'date': date, 'start': start, 'end': end})

        block_type = TYPE_BY_LABEL.get(str(item.get('type', 'Office Hours')).lower())
        if block_type is None:
            block_errors.append(_('%(where)s: type must be one of %(types)s.') % {
                'where': where, 'types': ', '.join(label for _value, label in CalendarBlock.BlockType.choices)})

        course = None
        raw_course = item.get('course')
        if raw_course:
            key = (str(raw_course.get('course_number', '')).lower(), str(raw_course.get('section', '')).lower()) \
                if isinstance(raw_course, dict) else None
            course = courses.get(key)
            if course is None:
                label = (f"{raw_course.get('course_number')}-{raw_course.get('section')}"
                         if isinstance(raw_course, dict) else raw_course)
                block_errors.append(_("%(where)s: you don't teach a course %(course)s. "
                                      "Add it first, or remove the course from this block.") % {
                    'where': where, 'course': label})

        series_key = item.get('series')
        if series_key is not None and (not isinstance(series_key, int) or series_key not in series):
            block_errors.append(_('%(where)s: series %(series)s is not listed in "series".') % {
                'where': where, 'series': series_key})

        errors += block_errors
        if not block_errors:
            blocks.append({
                'block_date': date, 'start_time': start_time, 'end_time': end_time,
                'block_type': block_type, 'course': course,
                'description': str(item.get('description') or ''), 'series': series_key,
            })

    if errors:
        shown = errors[:MAX_ERRORS_SHOWN]
        if len(errors) > MAX_ERRORS_SHOWN:
            shown.append(_('…and %(count)d more problems.') % {'count': len(errors) - MAX_ERRORS_SHOWN})
        raise ScheduleImportError(shown)

    return {
        'schedule': {'schedule_name': name, 'start_date': start, 'end_date': end, 'calendar_source': source},
        'series': series,
        'blocks': blocks,
    }


@transaction.atomic
def import_schedule(cleaned, professor, name=None):
    """Save validated data (from validate_schedule_data) as a new schedule for `professor`.

    Everything is saved in one transaction: a failure part way through saves nothing.
    """
    values = dict(cleaned['schedule'])
    if name:
        values['schedule_name'] = name
    if not values['calendar_source']:
        values['calendar_source'] = 'JSON import'
    schedule = OfficeHourSchedule.objects.create(professor=professor, **values)

    # Only create the series that blocks actually use.
    used = {block['series'] for block in cleaned['blocks'] if block['series'] is not None}
    new_series = {
        key: BlockSeries.objects.create(
            schedule=schedule, days_of_week=','.join(str(day) for day in cleaned['series'][key]))
        for key in used
    }
    CalendarBlock.objects.bulk_create([
        CalendarBlock(schedule=schedule, **{**block, 'series': new_series.get(block['series'])})
        for block in cleaned['blocks']
    ])
    return schedule
