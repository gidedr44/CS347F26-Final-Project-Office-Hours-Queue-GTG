"""Export schedules and office hours to iCalendar (.ics), and import schedules from .ics files.

.ics is the standard calendar file format, so the same files work with Google Calendar,
Apple Calendar and Outlook. Export writes every meeting as its own event (moved meetings at
their new time, cancelled ones left out). Import reads events that repeat at the same time
each week as weekly sessions; weeks they skipped become cancelled dates, and a single meeting
moved in the calendar app becomes a change to that one date.

Importing takes two steps: the checked data is kept in the session while the professor looks
at a preview, and nothing is saved until they confirm it.
"""
import datetime

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import BusyTime, Course, Schedule, ScheduleSession, SessionOverride

MAX_IMPORT_BYTES = 1024 * 1024  # 1 MB holds thousands of date changes; anything bigger is a mistake.
MAX_SESSIONS = 50
MAX_DATE_CHANGES = 2000

LOCATION_MAX_LENGTH = ScheduleSession._meta.get_field('location').max_length


class ScheduleImportError(Exception):
    """The uploaded file can't be imported. `errors` is a list of messages to show the user."""

    def __init__(self, errors):
        super().__init__('; '.join(errors))
        self.errors = errors


# --- File names -------------------------------------------------------------

def export_filename(name, extension):
    """A safe download name such as fall-2026.ics."""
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


def export_schedule_ics(schedule, host='officequeue'):
    """Every meeting of a schedule's weekly sessions as an iCalendar file.

    Like export_ics, but for a whole schedule, so it works before any office hours use it. A
    session with no location of its own uses the location of the office hours on the schedule
    (when they all share one).
    """
    stamp = timezone.now().astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')
    title = _('Office hours: %(professor)s') % {'professor': schedule.professor}
    summary = f'{title} ({schedule.name})'
    locations = {office_hours.location for office_hours in schedule.office_hours.all()}
    default_location = locations.pop() if len(locations) == 1 else ''
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//GTG//Office Hours Queue//EN',
        'CALSCALE:GREGORIAN',
        f'X-WR-CALNAME:{_ics_escape(summary)}',
    ]
    for session in schedule.sessions.prefetch_related('overrides'):
        for day in session.dates():
            override = session.override_for(day)
            if override and override.is_cancelled:
                continue
            date = override.date if override else day
            start = override.start_time if override else session.start_time
            end = override.end_time if override else session.end_time
            location = (override and override.location) or session.location or default_location
            lines += [
                'BEGIN:VEVENT',
                f'UID:schedule-{schedule.pk}-session-{session.pk}-{day:%Y%m%d}@{host}',
                f'DTSTAMP:{stamp}',
                f'DTSTART:{_ics_utc(date, start)}',
                f'DTEND:{_ics_utc(date, end)}',
                f'SUMMARY:{_ics_escape(summary)}',
            ]
            if location:
                lines.append(f'LOCATION:{_ics_escape(location)}')
            lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ''.join(f'{folded}\r\n' for line in lines for folded in _ics_fold(line))


# --- Saving an import -------------------------------------------------------

@transaction.atomic
def import_schedule(cleaned, professor, name=None):
    """Save checked import data (from ics_to_import_data) as a new schedule for `professor`.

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
    """Read an .ics file into the structure import_schedule saves.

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
