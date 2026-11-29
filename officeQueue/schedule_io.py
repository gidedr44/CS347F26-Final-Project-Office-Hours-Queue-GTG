"""Export schedules to JSON and office hours to iCalendar (.ics); import schedules from JSON or .ics.

The JSON file describes one schedule: its date range, its weekly sessions, any single dates
that were moved or cancelled, and the professor's busy times. It never contains database ids, so
a file exported on one site (or laptop) can be imported on another, and the schedule always goes
to whoever imports it. After importing, the professor links the schedule to courses by adding
office hours that use it; a busy time's course (for a class) is matched by course number and
section among the importing professor's courses.

Example:

    {
      "format": "officequeue-schedule",
      "version": 2,
      "schedule": {"name": "Fall 2026", "start_date": "2026-08-24", "end_date": "2026-12-15"},
      "sessions": [
        {"id": 1, "day_of_week": "Monday", "start_time": "10:00", "end_time": "11:00", "location": ""}
      ],
      "date_changes": [
        {"session": 1, "original_date": "2026-11-23", "date": "2026-11-24",
         "start_time": "14:00", "end_time": "15:00", "location": "Zoom", "cancelled": false}
      ],
      "busy_times": [
        {"kind": "Class", "day_of_week": "Tuesday", "date": null, "start_time": "13:00",
         "end_time": "14:15", "course": {"course_number": "CS 240", "section": "001"}, "note": ""}
      ]
    }
"""
import datetime
import json

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import BusyTime, Course, Schedule, ScheduleSession, SessionOverride

FORMAT_NAME = 'officequeue-schedule'
FORMAT_VERSION = 2
MAX_IMPORT_BYTES = 1024 * 1024  # 1 MB holds thousands of date changes; anything bigger is a mistake.
MAX_SESSIONS = 50
MAX_DATE_CHANGES = 2000
MAX_BUSY_TIMES = 500
MAX_ERRORS_SHOWN = 10

WEEKDAY_NAMES = [label for _value, label in ScheduleSession.Weekday.choices]
NAME_MAX_LENGTH = Schedule._meta.get_field('name').max_length
LOCATION_MAX_LENGTH = ScheduleSession._meta.get_field('location').max_length
NOTE_MAX_LENGTH = BusyTime._meta.get_field('note').max_length
# Busy times are written by their display name ("Class") so the file is easy to read.
BUSY_KIND_BY_LABEL = {label.lower(): value for value, label in BusyTime.Kind.choices}


class ScheduleImportError(Exception):
    """The uploaded file can't be imported. `errors` is a list of messages to show the user."""

    def __init__(self, errors):
        super().__init__('; '.join(errors))
        self.errors = errors


# --- JSON export --------------------------------------------------------------

def export_schedule(schedule):
    """A JSON-ready dict describing `schedule`, its weekly sessions and its date changes."""
    sessions = list(schedule.sessions.prefetch_related('overrides'))
    # Sessions are numbered 1, 2, 3... in day and time order, and date changes refer to them by number.
    numbers = {session.pk: number for number, session in enumerate(sessions, start=1)}
    changes = sorted(((session, override) for session in sessions for override in session.overrides.all()),
                     key=lambda pair: (pair[1].original_date, pair[0].start_time))
    return {
        'format': FORMAT_NAME,
        'version': FORMAT_VERSION,
        'exported_at': timezone.now().isoformat(timespec='seconds'),
        'schedule': {
            'name': schedule.name,
            'start_date': schedule.start_date.isoformat(),
            'end_date': schedule.end_date.isoformat(),
        },
        'sessions': [
            {
                'id': numbers[session.pk],
                'day_of_week': session.get_day_of_week_display(),
                'start_time': session.start_time.strftime('%H:%M'),
                'end_time': session.end_time.strftime('%H:%M'),
                'location': session.location,
            }
            for session in sessions
        ],
        'date_changes': [
            {
                'session': numbers[session.pk],
                'original_date': override.original_date.isoformat(),
                'date': override.date.isoformat(),
                'start_time': override.start_time.strftime('%H:%M'),
                'end_time': override.end_time.strftime('%H:%M'),
                'location': override.location,
                'cancelled': override.is_cancelled,
            }
            for session, override in changes
        ],
        'busy_times': [
            {
                'kind': busy.get_kind_display(),
                'day_of_week': busy.get_day_of_week_display() if busy.is_weekly else None,
                'date': None if busy.is_weekly else busy.date.isoformat(),
                'start_time': busy.start_time.strftime('%H:%M'),
                'end_time': busy.end_time.strftime('%H:%M'),
                'course': ({'course_number': busy.course.course_number, 'section': busy.course.section}
                           if busy.course else None),
                'note': busy.note,
            }
            for busy in schedule.busy_times.select_related('course')
        ],
    }


def export_filename(name, extension):
    """A safe download name such as fall-2026.json."""
    slug = ''.join(c if c.isalnum() else '-' for c in name.lower())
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


def export_ics(office_hours, host='officequeue'):
    """Every meeting of `office_hours` as an iCalendar file for Google, Apple or Outlook calendars.

    Each meeting is its own event, with any one-date change applied; cancelled dates are left out.
    """
    stamp = timezone.now().astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')
    title = _('Office hours: %(professor)s') % {'professor': office_hours.professor}
    courses = office_hours.get_courses_display()
    summary = f'{title} ({courses})' if courses else title
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//GTG//Office Hours Queue//EN',
        'CALSCALE:GREGORIAN',
        f'X-WR-CALNAME:{_ics_escape(summary)}',
    ]
    for occurrence in office_hours.occurrences():
        if occurrence.is_cancelled:
            continue
        lines += [
            'BEGIN:VEVENT',
            # Named by the regular date, so a moved meeting updates the same event in calendar apps.
            f'UID:officehours-{office_hours.pk}-session-{occurrence.session.pk}-'
            f'{occurrence.scheduled_date:%Y%m%d}@{host}',
            f'DTSTAMP:{stamp}',
            f'DTSTART:{_ics_utc(occurrence.date, occurrence.start_time)}',
            f'DTEND:{_ics_utc(occurrence.date, occurrence.end_time)}',
            f'SUMMARY:{_ics_escape(summary)}',
            f'LOCATION:{_ics_escape(occurrence.location)}',
            'END:VEVENT',
        ]
    lines.append('END:VCALENDAR')
    return ''.join(f'{folded}\r\n' for line in lines for folded in _ics_fold(line))


# --- JSON import --------------------------------------------------------------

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


def _location(value, where, errors):
    location = str(value or '').strip()
    if len(location) > LOCATION_MAX_LENGTH:
        errors.append(_('%(where)s: the location is longer than %(max)d characters.') % {
            'where': where, 'max': LOCATION_MAX_LENGTH})
    return location


def _times(item, where, errors):
    start = _time(item.get('start_time'), where, errors)
    end = _time(item.get('end_time'), where, errors)
    if start and end and end <= start:
        errors.append(_('%(where)s: the end time must be after the start time.') % {'where': where})
    return start, end


def validate_schedule_data(data, professor=None):
    """Check parsed JSON and turn it into plain Python values ready to save.

    Courses on busy times are matched by course number and section among `professor`'s courses.
    Raises ScheduleImportError listing every problem found (up to MAX_ERRORS_SHOWN),
    so the professor can fix the whole file at once.
    """
    if not isinstance(data, dict) or data.get('format') != FORMAT_NAME:
        raise ScheduleImportError([_("This isn't an office hours schedule file. "
                                     "Choose a .json file made with this site's Export button.")])
    if data.get('version') != FORMAT_VERSION:
        raise ScheduleImportError([_('This file uses format version %(found)s, but this site reads version '
                                     '%(expected)s. Export the schedule again to get a new file.') % {
            'found': data.get('version'), 'expected': FORMAT_VERSION}])

    raw_schedule = data.get('schedule')
    raw_sessions = data.get('sessions', [])
    raw_changes = data.get('date_changes', [])
    raw_busy = data.get('busy_times', [])  # optional, so older files without busy times still import
    if not isinstance(raw_schedule, dict):
        raise ScheduleImportError([_('The file has no "schedule" section.')])
    if not all(isinstance(raw, list) for raw in (raw_sessions, raw_changes, raw_busy)):
        raise ScheduleImportError([_('"sessions", "date_changes" and "busy_times" must be lists.')])
    if not raw_sessions:
        raise ScheduleImportError([_('The file has no weekly sessions.')])
    if len(raw_sessions) > MAX_SESSIONS or len(raw_changes) > MAX_DATE_CHANGES or len(raw_busy) > MAX_BUSY_TIMES:
        raise ScheduleImportError([_('The file is too big: the limits are %(sessions)d sessions, '
                                     '%(changes)d date changes and %(busy)d busy times.') % {
            'sessions': MAX_SESSIONS, 'changes': MAX_DATE_CHANGES, 'busy': MAX_BUSY_TIMES}])

    errors = []

    # The schedule itself.
    name = str(raw_schedule.get('name') or '').strip()
    if not name:
        errors.append(_('Schedule: a name is required.'))
    elif len(name) > NAME_MAX_LENGTH:
        errors.append(_('Schedule: the name is longer than %(max)d characters.') % {'max': NAME_MAX_LENGTH})
    start = _date(raw_schedule.get('start_date'), _('Schedule start date'), errors)
    end = _date(raw_schedule.get('end_date'), _('Schedule end date'), errors)
    if start and end and end < start:
        errors.append(_('Schedule: the end date is before the start date.'))

    # Weekly sessions, keyed by the id used in this file.
    sessions = {}
    for index, item in enumerate(raw_sessions, start=1):
        where = _('Session %(n)d') % {'n': index}
        if not isinstance(item, dict) or not isinstance(item.get('id'), int):
            errors.append(_('%(where)s: needs a whole-number "id".') % {'where': where})
            continue
        if item['id'] in sessions:
            errors.append(_('%(where)s: id %(id)d is used twice.') % {'where': where, 'id': item['id']})
            continue
        session_errors = []
        day = item.get('day_of_week')
        if day not in WEEKDAY_NAMES:
            session_errors.append(_('%(where)s: "day_of_week" must be a day name such as "Monday".') % {
                'where': where})
        start_time, end_time = _times(item, where, session_errors)
        location = _location(item.get('location'), where, session_errors)
        errors += session_errors
        if not session_errors:
            sessions[item['id']] = {'day_of_week': WEEKDAY_NAMES.index(day), 'start_time': start_time,
                                    'end_time': end_time, 'location': location}

    # One-date changes, each pointing at a session by id.
    changes, seen = [], set()
    for index, item in enumerate(raw_changes, start=1):
        where = _('Date change %(n)d') % {'n': index}
        if not isinstance(item, dict):
            errors.append(_('%(where)s: must be an object.') % {'where': where})
            continue
        change_errors = []
        session = sessions.get(item.get('session'))
        if session is None:
            change_errors.append(_('%(where)s: session %(session)s is not listed in "sessions".') % {
                'where': where, 'session': item.get('session')})
        original = _date(item.get('original_date'), where, change_errors)
        date = _date(item.get('date', item.get('original_date')), where, change_errors)
        start_time, end_time = _times(item, where, change_errors)
        location = _location(item.get('location'), where, change_errors)
        for label, day in ((_('original date'), original), (_('date'), date)):
            if day and start and end and not (start <= day <= end):
                change_errors.append(_('%(where)s: the %(label)s %(day)s is outside the schedule '
                                       '(%(start)s to %(end)s).') % {
                    'where': where, 'label': label, 'day': day, 'start': start, 'end': end})
        if session and original and original.weekday() != session['day_of_week']:
            change_errors.append(_('%(where)s: session %(session)s meets on %(weekday)ss, but %(day)s is a '
                                   '%(actual)s.') % {
                'where': where, 'session': item['session'], 'weekday': WEEKDAY_NAMES[session['day_of_week']],
                'day': original, 'actual': WEEKDAY_NAMES[original.weekday()]})
        if (item.get('session'), original) in seen:
            change_errors.append(_('%(where)s: session %(session)s on %(day)s is changed twice.') % {
                'where': where, 'session': item.get('session'), 'day': original})
        errors += change_errors
        if not change_errors:
            seen.add((item['session'], original))
            changes.append({'session': item['session'], 'original_date': original, 'date': date,
                            'start_time': start_time, 'end_time': end_time, 'location': location,
                            'is_cancelled': bool(item.get('cancelled', False))})

    # Busy times: weekly on a day, or once on a date. Courses must be the importing professor's own.
    courses = {(course.course_number.lower(), course.section.lower()): course
               for course in Course.objects.filter(professor=professor)}
    busy_times = []
    for index, item in enumerate(raw_busy, start=1):
        where = _('Busy time %(n)d') % {'n': index}
        if not isinstance(item, dict):
            errors.append(_('%(where)s: must be an object.') % {'where': where})
            continue
        busy_errors = []
        kind = BUSY_KIND_BY_LABEL.get(str(item.get('kind', 'Class')).lower())
        if kind is None:
            busy_errors.append(_('%(where)s: "kind" must be one of %(kinds)s.') % {
                'where': where, 'kinds': ', '.join(label for _value, label in BusyTime.Kind.choices)})
        day, date = item.get('day_of_week'), None
        if day is not None and day not in WEEKDAY_NAMES:
            busy_errors.append(_('%(where)s: "day_of_week" must be a day name such as "Monday".') % {
                'where': where})
        if item.get('date') is not None:
            date = _date(item.get('date'), where, busy_errors)
        if (day is None) == (item.get('date') is None):
            busy_errors.append(_('%(where)s: give either "day_of_week" (every week) or "date" (once), '
                                 'not both.') % {'where': where})
        if date and start and end and not (start <= date <= end):
            busy_errors.append(_('%(where)s: %(day)s is outside the schedule (%(start)s to %(end)s).') % {
                'where': where, 'day': date, 'start': start, 'end': end})
        start_time, end_time = _times(item, where, busy_errors)
        course = None
        raw_course = item.get('course')
        if raw_course:
            key = ((str(raw_course.get('course_number', '')).lower(), str(raw_course.get('section', '')).lower())
                   if isinstance(raw_course, dict) else None)
            course = courses.get(key)
            if course is None:
                label = (f"{raw_course.get('course_number')}-{raw_course.get('section')}"
                         if isinstance(raw_course, dict) else raw_course)
                busy_errors.append(_("%(where)s: you don't teach a course %(course)s. "
                                     "Add it first, or remove the course from this busy time.") % {
                    'where': where, 'course': label})
        note = str(item.get('note') or '').strip()
        if len(note) > NOTE_MAX_LENGTH:
            busy_errors.append(_('%(where)s: the note is longer than %(max)d characters.') % {
                'where': where, 'max': NOTE_MAX_LENGTH})
        errors += busy_errors
        if not busy_errors:
            busy_times.append({'kind': kind, 'day_of_week': WEEKDAY_NAMES.index(day) if day else None,
                               'date': date, 'start_time': start_time, 'end_time': end_time,
                               'course': course, 'note': note})

    if errors:
        shown = errors[:MAX_ERRORS_SHOWN]
        if len(errors) > MAX_ERRORS_SHOWN:
            shown.append(_('…and %(count)d more problems.') % {'count': len(errors) - MAX_ERRORS_SHOWN})
        raise ScheduleImportError(shown)

    return {'schedule': {'name': name, 'start_date': start, 'end_date': end},
            'sessions': sessions, 'date_changes': changes, 'busy_times': busy_times}


@transaction.atomic
def import_schedule(cleaned, professor, name=None):
    """Save validated data (from validate_schedule_data) as a new schedule for `professor`.

    Everything is saved in one transaction: a failure part way through saves nothing.
    """
    values = dict(cleaned['schedule'])
    if name:
        values['name'] = name
    schedule = Schedule.objects.create(professor=professor, **values)
    saved = {key: ScheduleSession.objects.create(schedule=schedule, **session)
             for key, session in cleaned['sessions'].items()}
    SessionOverride.objects.bulk_create([
        SessionOverride(session=saved[change['session']],
                        **{field: value for field, value in change.items() if field != 'session'})
        for change in cleaned['date_changes']
    ])
    BusyTime.objects.bulk_create([BusyTime(schedule=schedule, **busy) for busy in cleaned.get('busy_times', [])])
    return schedule


# --- Import preview: keep validated data in the session between steps -------

_DATE_FIELDS = ('start_date', 'end_date', 'original_date', 'date')
_TIME_FIELDS = ('start_time', 'end_time')


def _to_json(values):
    def convert(key, value):
        if value is None:
            return None
        if key in _DATE_FIELDS:
            return value.isoformat()
        if key in _TIME_FIELDS:
            return value.isoformat(timespec='minutes')
        if key == 'course':
            return value.pk
        return value
    return {key: convert(key, value) for key, value in values.items()}


def _from_json(values, courses=None):
    def convert(key, value):
        if value is None:
            return None
        if key in _DATE_FIELDS:
            return datetime.date.fromisoformat(value)
        if key in _TIME_FIELDS:
            return datetime.time.fromisoformat(value)
        if key == 'course':
            if value not in courses:
                raise ScheduleImportError([_('A course in this file was deleted. Upload the file again.')])
            return courses[value]
        return value
    return {key: convert(key, value) for key, value in values.items()}


def to_session(cleaned):
    """Validated import data as plain JSON values, to keep in the session until it's confirmed."""
    return {
        'schedule': _to_json(cleaned['schedule']),
        'sessions': {str(key): _to_json(session) for key, session in cleaned['sessions'].items()},
        'date_changes': [_to_json(change) for change in cleaned['date_changes']],
        'busy_times': [_to_json(busy) for busy in cleaned.get('busy_times', [])],
    }


def from_session(stored, professor=None):
    """Undo to_session. Courses are looked up again among the professor's own courses."""
    courses = Course.objects.filter(professor=professor).in_bulk()
    return {
        'schedule': _from_json(stored['schedule']),
        'sessions': {int(key): _from_json(session) for key, session in stored['sessions'].items()},
        'date_changes': [_from_json(change) for change in stored['date_changes']],
        'busy_times': [_from_json(busy, courses) for busy in stored.get('busy_times', [])],
    }


def summarize(cleaned):
    """What the import will create, for the preview page."""
    schedule = cleaned['schedule']
    preview = Schedule(name=schedule['name'], start_date=schedule['start_date'], end_date=schedule['end_date'])
    sessions = {key: ScheduleSession(schedule=preview, **values) for key, values in cleaned['sessions'].items()}
    ordered = sorted(sessions.values(), key=lambda session: (session.day_of_week, session.start_time))
    changes = sorted(cleaned['date_changes'], key=lambda change: (change['original_date'], change['start_time']))
    return {
        'sessions': [{'label': str(session), 'location': session.location} for session in ordered],
        'meeting_count': sum(len(session.dates()) for session in ordered),
        'changes': [{**change, 'session_label': str(sessions[change['session']])} for change in changes],
        'cancelled_count': sum(1 for change in changes if change['is_cancelled']),
        'moved_count': sum(1 for change in changes if not change['is_cancelled']),
        'busy_times': [str(BusyTime(schedule=preview, **busy)) for busy in cleaned.get('busy_times', [])],
    }


# --- Example file for the help page -------------------------------------------

def example_schedule(today):
    """A small schedule file that imports cleanly for any professor.

    It starts on the Monday of the current week and runs for eight weeks, with Monday and
    Wednesday sessions, one cancelled Monday and one Wednesday moved to the afternoon, a class
    taught every Tuesday and Thursday, and a one-time meeting.
    """
    monday = today - datetime.timedelta(days=today.weekday())
    end = monday + datetime.timedelta(weeks=8, days=-1)
    return {
        'format': FORMAT_NAME,
        'version': FORMAT_VERSION,
        'schedule': {'name': 'Example Office Hours', 'start_date': monday.isoformat(), 'end_date': end.isoformat()},
        'sessions': [
            {'id': 1, 'day_of_week': 'Monday', 'start_time': '10:00', 'end_time': '11:00', 'location': ''},
            {'id': 2, 'day_of_week': 'Wednesday', 'start_time': '10:00', 'end_time': '11:00',
             'location': 'ENGEO 2125'},
        ],
        'date_changes': [
            {'session': 1, 'original_date': (monday + datetime.timedelta(weeks=3)).isoformat(),
             'date': (monday + datetime.timedelta(weeks=3)).isoformat(),
             'start_time': '10:00', 'end_time': '11:00', 'location': '', 'cancelled': True},
            {'session': 2, 'original_date': (monday + datetime.timedelta(weeks=1, days=2)).isoformat(),
             'date': (monday + datetime.timedelta(weeks=1, days=2)).isoformat(),
             'start_time': '14:00', 'end_time': '15:00', 'location': 'Zoom', 'cancelled': False},
        ],
        'busy_times': [
            {'kind': 'Class', 'day_of_week': day, 'date': None, 'start_time': '13:00', 'end_time': '14:15',
             'course': None, 'note': 'Lecture in ISAT 136'}
            for day in ('Tuesday', 'Thursday')
        ] + [
            {'kind': 'Unavailable', 'day_of_week': None,
             'date': (monday + datetime.timedelta(weeks=1, days=4)).isoformat(),
             'start_time': '14:00', 'end_time': '15:00', 'course': None, 'note': 'Faculty meeting'},
        ],
    }


# --- Import from Google Calendar (or any .ics file) ---------------------------
#
# Google Calendar: Settings > Import & export > Export gives a .zip with one .ics per calendar.
# Apple Calendar and Outlook can save .ics files too. A calendar usually holds much more than
# office hours, so the professor picks a date range and can keep only events whose title contains
# a word (such as "office hours").
#
# Events that happen at the same weekday, time and place at least twice become a weekly session.
# Weeks where that session didn't happen become cancelled dates, and a single repeat that was moved
# in the calendar app becomes a one-date change. One-time events are left out, since a schedule
# only holds weekly sessions; the preview says how many.

MAX_ICS_DAYS = 366


def _local(value):
    """An iCalendar date-time as a naive local datetime (in settings.TIME_ZONE)."""
    if timezone.is_aware(value):
        return timezone.localtime(value).replace(tzinfo=None)
    return value  # "floating" times are already local


def ics_to_import_data(uploaded_file, *, name, start_date, end_date, keyword=''):
    """Read an .ics file into the same validated structure as validate_schedule_data.

    Returns (data, notes), where notes explain any events that were left out. Raises
    ScheduleImportError if no weekly sessions are found.
    """
    import icalendar
    import recurring_ical_events

    if uploaded_file.size > MAX_IMPORT_BYTES * 5:
        raise ScheduleImportError([_('The file is too large (the limit is 5 MB). '
                                     'Export only the calendar that has your office hours.')])
    try:
        calendar = icalendar.Calendar.from_ical(uploaded_file.read())
    except (ValueError, IndexError, KeyError) as e:
        raise ScheduleImportError([_("This isn't a calendar (.ics) file, or it's damaged (%(error)s).") % {
            'error': e}])
    if calendar.name != 'VCALENDAR':
        raise ScheduleImportError([_("This isn't a calendar (.ics) file.")])
    try:
        found = recurring_ical_events.of(calendar).between(start_date, end_date + datetime.timedelta(days=1))
    except Exception as e:  # malformed repeat rules come in many shapes
        raise ScheduleImportError([_("Couldn't read the repeating events in this file (%(error)s).") % {
            'error': e}])

    keyword = keyword.strip().lower()
    skipped = {'all_day': 0, 'keyword': 0, 'multi_day': 0, 'cancelled': 0, 'no_end': 0, 'one_time': 0}
    meetings = []  # (start, end, location, original start if this repeat was moved)
    for event in found:
        if event.name != 'VEVENT':
            continue
        if str(event.get('STATUS', '')).upper() == 'CANCELLED':
            skipped['cancelled'] += 1
            continue
        if keyword and keyword not in str(event.get('SUMMARY', '')).lower():
            skipped['keyword'] += 1
            continue
        start = event.get('DTSTART').dt
        if not isinstance(start, datetime.datetime):
            skipped['all_day'] += 1  # all-day events have dates, not times
            continue
        if 'DTEND' in event:
            end = event['DTEND'].dt
        elif 'DURATION' in event:
            end = start + event['DURATION'].dt
        else:
            skipped['no_end'] += 1
            continue
        start, end = _local(start), _local(end)
        if end.date() != start.date() or end <= start:
            skipped['multi_day'] += 1
            continue
        if not (start_date <= start.date() <= end_date):
            continue
        recurrence = event.get('RECURRENCE-ID')
        original = _local(recurrence.dt) if recurrence and isinstance(recurrence.dt, datetime.datetime) else None
        location = str(event.get('LOCATION', '')).strip()[:LOCATION_MAX_LENGTH]
        meetings.append((start.replace(second=0, microsecond=0), end.replace(second=0, microsecond=0),
                         location, original))

    # Group by weekday, time and place; a slot used at least twice is a weekly session.
    slots = {}
    for meeting in meetings:
        start, end, location, _original = meeting
        slots.setdefault((start.weekday(), start.time(), end.time(), location), []).append(meeting)
    weekly = {slot: group for slot, group in slots.items() if len(group) > 1}
    sessions = {number: {'day_of_week': day, 'start_time': start, 'end_time': end, 'location': location}
                for number, (day, start, end, location) in enumerate(sorted(weekly), start=1)}
    if not sessions:
        message = _('No weekly office hours between %(start)s and %(end)s') % {'start': start_date, 'end': end_date}
        if keyword:
            message += _(' have "%(keyword)s" in their title') % {'keyword': keyword}
        raise ScheduleImportError([message + '. ' + _(
            'Only events that repeat at the same time each week can be imported. '
            'Try a wider date range or a different word.')])
    if len(sessions) > MAX_SESSIONS:
        raise ScheduleImportError([_('That would create %(count)d weekly sessions; the limit is %(max)d. '
                                     'Choose a word to filter by.') % {'count': len(sessions), 'max': MAX_SESSIONS}])

    # A one-off that is a moved repeat of a weekly session becomes a change to that one date.
    moved = {}
    for slot, group in slots.items():
        if slot in weekly:
            continue
        for start, end, location, original in group:
            match = next((number for number, session in sessions.items()
                          if original and session['day_of_week'] == original.weekday()
                          and session['start_time'] == original.time()), None)
            if match is None or (match, original.date()) in moved:
                skipped['one_time'] += 1
                continue
            moved[(match, original.date())] = {
                'session': match, 'original_date': original.date(), 'date': start.date(),
                'start_time': start.time(), 'end_time': end.time(),
                'location': '' if location == sessions[match]['location'] else location, 'is_cancelled': False}

    # The new schedule runs from the first imported meeting to the last.
    kept = [meeting for slot, group in weekly.items() for meeting in group]
    kept_dates = [start.date() for start, _end, _location, _original in kept] + [
        day for change in moved.values() for day in (change['date'], change['original_date'])]
    first, last = min(kept_dates), max(kept_dates)

    # Weeks a session didn't meet (and wasn't moved) become cancelled dates.
    met = {(number, start.date()) for number, slot in enumerate(sorted(weekly), start=1)
           for start, _end, _location, _original in weekly[slot]}
    changes = list(moved.values())
    preview = Schedule(start_date=first, end_date=last)
    for number, values in sessions.items():
        for day in ScheduleSession(schedule=preview, **values).dates():
            if (number, day) not in met and (number, day) not in moved:
                changes.append({'session': number, 'original_date': day, 'date': day,
                                'start_time': values['start_time'], 'end_time': values['end_time'],
                                'location': '', 'is_cancelled': True})
    if len(changes) > MAX_DATE_CHANGES:
        raise ScheduleImportError([_('That would create %(count)d date changes; the limit is %(max)d. '
                                     'Choose fewer dates or a word to filter by.') % {
            'count': len(changes), 'max': MAX_DATE_CHANGES}])

    notes = []
    labels = {
        'one_time': _('%(n)d one-time event(s) (a schedule only holds sessions that repeat weekly; '
                      'you can add these as one-date changes after importing)'),
        'keyword': _('%(n)d event(s) without "%(keyword)s" in the title'),
        'all_day': _('%(n)d all-day event(s)'),
        'multi_day': _('%(n)d event(s) that span more than one day'),
        'cancelled': _('%(n)d cancelled event(s)'),
        'no_end': _('%(n)d event(s) with no end time'),
    }
    for key, count in skipped.items():
        if count:
            notes.append(labels[key] % {'n': count, 'keyword': keyword})

    data = {'schedule': {'name': name, 'start_date': first, 'end_date': last},
            'sessions': sessions, 'date_changes': changes}
    return data, notes
