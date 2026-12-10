import datetime
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (UserAccounts, Department, Course, Schedule, ScheduleSession, SessionOverride, BusyTime,
                     OfficeHours, OfficeHourQueue, SessionOccurrence)


def make_office_hours(professor, start, end=None, day=None, courses=(), location='King 248',
                      start_time=datetime.time(10), end_time=datetime.time(11)):
    """Office hours on a schedule from start to end (default: just start) with one weekly session.

    The session meets on `day` (default: start's weekday). Returns the office hours and session.
    """
    schedule = Schedule.objects.create(professor=professor, name='Fall', start_date=start, end_date=end or start)
    session = ScheduleSession.objects.create(
        schedule=schedule, day_of_week=start.weekday() if day is None else day,
        start_time=start_time, end_time=end_time)
    office_hours = OfficeHours.objects.create(professor=professor, schedule=schedule, location=location)
    office_hours.courses.set(courses)
    return office_hours, session


def queue(occurrence, student, position=1, **kwargs):
    return OfficeHourQueue.objects.create(
        office_hours=occurrence.office_hours, session=occurrence.session, session_date=occurrence.scheduled_date,
        student=student, queue_position=position, **kwargs)


class IndexViewTests(TestCase):
    def test_index_page_renders(self):
        response = self.client.get(reverse('index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Office Hours Queue Home')


class NotFoundPageTests(TestCase):
    """Claim B60: invalid URLs show the site's own 404 page. (Tests run with DEBUG=False.)"""

    def test_unknown_url_shows_custom_404(self):
        response = self.client.get('/no-such-page/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Page not found', status_code=404)
        self.assertContains(response, '/no-such-page/', status_code=404)
        # It keeps the site's navigation, so people can find their way back.
        self.assertContains(response, reverse('professors'), status_code=404)

    def test_missing_record_shows_custom_404(self):
        response = self.client.get(reverse('course-detail', args=[999999]))
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')

    def test_logged_in_users_get_their_calendar_link(self):
        self.client.force_login(get_user_model().objects.create_user('pat', 'pat@jmu.edu', 'pw'))
        response = self.client.get('/no-such-page/')
        self.assertContains(response, reverse('my-calendar'), status_code=404)


class ModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.prof = UserAccounts.objects.create(name='Ada Lovelace', role=UserAccounts.Role.PROFESSOR)
        # Monday 11/2/2026 through Monday 11/30/2026.
        cls.schedule = Schedule.objects.create(
            professor=cls.prof, name='Fall', start_date=datetime.date(2026, 11, 2),
            end_date=datetime.date(2026, 11, 30))
        cls.monday = ScheduleSession.objects.create(
            schedule=cls.schedule, day_of_week=ScheduleSession.Weekday.MONDAY,
            start_time=datetime.time(14), end_time=datetime.time(15))
        cls.wednesday = ScheduleSession.objects.create(
            schedule=cls.schedule, day_of_week=ScheduleSession.Weekday.WEDNESDAY,
            start_time=datetime.time(9), end_time=datetime.time(10), location='Zoom')
        cls.office_hours = OfficeHours.objects.create(professor=cls.prof, schedule=cls.schedule, location='King 248')

    def test_session_dates_fall_on_its_weekday_within_the_schedule(self):
        self.assertEqual(self.monday.dates(), [datetime.date(2026, 11, d) for d in (2, 9, 16, 23, 30)])
        self.assertEqual(self.wednesday.dates(), [datetime.date(2026, 11, d) for d in (4, 11, 18, 25)])
        self.assertEqual(self.monday.dates(datetime.date(2026, 11, 10), datetime.date(2026, 11, 23)),
                         [datetime.date(2026, 11, 16), datetime.date(2026, 11, 23)])
        self.assertEqual(self.monday.dates(datetime.date(2026, 12, 1)), [])

    def test_meets_on(self):
        self.assertTrue(self.monday.meets_on(datetime.date(2026, 11, 9)))
        self.assertFalse(self.monday.meets_on(datetime.date(2026, 11, 10)))  # a Tuesday
        self.assertFalse(self.monday.meets_on(datetime.date(2026, 12, 7)))  # after the schedule

    def test_occurrences_are_in_time_order_across_sessions(self):
        found = self.office_hours.occurrences(datetime.date(2026, 11, 2), datetime.date(2026, 11, 9))
        self.assertEqual([(o.date, o.session) for o in found], [
            (datetime.date(2026, 11, 2), self.monday),
            (datetime.date(2026, 11, 4), self.wednesday),
            (datetime.date(2026, 11, 9), self.monday),
        ])

    def test_session_location_defaults_to_the_office_hours_location(self):
        self.assertEqual(SessionOccurrence(self.office_hours, self.monday, datetime.date(2026, 11, 2)).location,
                         'King 248')
        self.assertEqual(SessionOccurrence(self.office_hours, self.wednesday, datetime.date(2026, 11, 4)).location,
                         'Zoom')

    def test_str(self):
        self.assertEqual(str(self.monday), 'Monday 2:00 PM – 3:00 PM')
        self.assertEqual(str(self.schedule), 'Fall (11/2/2026 – 11/30/2026)')


class GenericViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(department_name='Computer Science')
        cls.prof = UserAccounts.objects.create(
            name='Ada Lovelace', email='ada@jmu.edu', role=UserAccounts.Role.PROFESSOR,
            university_id='P1', department=cls.dept)
        cls.student = UserAccounts.objects.create(
            name='John Smith', email='john@jmu.edu', role=UserAccounts.Role.STUDENT,
            university_id='S1', department=cls.dept, major='Computer Science', class_year=2027)
        cls.course = Course.objects.create(
            course_name='Data Structures and Algorithms', course_number='CS 240', section='001',
            professor=cls.prof, department=cls.dept)
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        cls.office_hours, cls.session = make_office_hours(
            cls.prof, tomorrow, tomorrow + datetime.timedelta(days=90), courses=[cls.course])
        cls.occurrence = SessionOccurrence(cls.office_hours, cls.session, tomorrow)
        queue(cls.occurrence, cls.student, question='Question about binary search trees')
        cls.viewer = get_user_model().objects.create_user('viewer', 'viewer@jmu.edu', 'pw')

    def setUp(self):
        # The list pages require login; detail pages stay public.
        self.client.force_login(self.viewer)

    def test_list_pages_redirect_anonymous_to_login(self):
        self.client.logout()
        for name in ('professors', 'courses'):
            url = reverse(name)
            response = self.client.get(url)
            self.assertRedirects(response, '/accounts/login/?next=' + url,
                                 fetch_redirect_response=False, msg_prefix=name)

    def test_professor_list_shows_only_professors(self):
        response = self.client.get(reverse('professors'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/professor_list.html')
        self.assertContains(response, 'Ada Lovelace')
        self.assertNotContains(response, 'John Smith')

    def test_professor_list_is_paginated(self):
        for i in range(12):
            UserAccounts.objects.create(
                name=f'Prof {i:02}', email=f'p{i}@jmu.edu', role=UserAccounts.Role.PROFESSOR,
                university_id=f'PX{i}')
        response = self.client.get(reverse('professors'))
        self.assertTrue(response.context['is_paginated'])
        self.assertEqual(len(response.context['professor_list']), 10)
        response = self.client.get(reverse('professors') + '?page=2')
        self.assertEqual(len(response.context['professor_list']), 3)

    def test_professor_profile_shows_courses_and_upcoming_sessions(self):
        response = self.client.get(self.prof.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'CS 240')
        self.assertContains(response, self.occurrence.get_absolute_url())
        # Two weeks of a weekly session.
        self.assertEqual(len(response.context['upcoming_occurrences']), 2)

    def test_student_profile_shows_reservations(self):
        response = self.client.get(self.student.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Upcoming reservations')
        self.assertContains(response, self.occurrence.get_absolute_url())

    def test_course_list_and_detail(self):
        response = self.client.get(reverse('courses'))
        self.assertContains(response, self.course.get_absolute_url())
        response = self.client.get(self.course.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Data Structures and Algorithms')
        self.assertContains(response, self.office_hours.get_absolute_url())
        self.assertContains(response, str(self.session))
        self.assertContains(response, 'King 248')

    def test_office_hours_detail_lists_sessions_and_upcoming_dates(self):
        response = self.client.get(self.office_hours.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ada Lovelace')
        self.assertContains(response, str(self.course))
        self.assertContains(response, str(self.session))
        self.assertContains(response, self.occurrence.get_absolute_url())
        upcoming = response.context['upcoming']
        self.assertEqual(upcoming[0], (self.occurrence, 1))  # one student in tomorrow's queue
        self.assertEqual(upcoming[1][1], 0)  # nobody yet next week

    def test_session_detail_shows_queue(self):
        response = self.client.get(self.occurrence.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ada Lovelace')
        self.assertContains(response, 'John Smith')
        self.assertContains(response, 'Question about binary search trees')
        self.assertContains(response, 'King 248')

    def test_each_date_has_its_own_queue(self):
        next_week = SessionOccurrence(self.office_hours, self.session,
                                      self.occurrence.date + datetime.timedelta(weeks=1))
        response = self.client.get(next_week.get_absolute_url())
        self.assertContains(response, 'Nobody is in the queue yet.')
        self.assertNotContains(response, 'John Smith')

    def test_session_detail_404_when_session_does_not_meet_that_day(self):
        _, other_session = make_office_hours(self.prof, self.occurrence.date)
        dates = [
            self.occurrence.date + datetime.timedelta(days=1),  # wrong weekday
            self.occurrence.date - datetime.timedelta(weeks=1),  # before the schedule starts
        ]
        for date in dates:
            response = self.client.get(reverse('session-detail', args=[self.office_hours.pk, self.session.pk, date]))
            self.assertEqual(response.status_code, 404, date)
        # A session from a different schedule.
        response = self.client.get(reverse('session-detail', args=[
            self.office_hours.pk, other_session.pk, self.occurrence.date]))
        self.assertEqual(response.status_code, 404)
        # Not a real date.
        valid = self.occurrence.get_absolute_url()
        self.assertTrue(valid.endswith(self.occurrence.date.isoformat()))
        response = self.client.get(valid[:-len('YYYY-MM-DD')] + '2026-02-30')
        self.assertEqual(response.status_code, 404)

    def test_missing_records_return_404(self):
        for name in ('account-detail', 'course-detail', 'office-hours-detail'):
            response = self.client.get(reverse(name, args=[9999]))
            self.assertEqual(response.status_code, 404, name)


class ProfileAndPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        # The post_save signal creates each login's profile; fill in the rest.
        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw', first_name='Ada', last_name='Lovelace')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')
        cls.other_user = User.objects.create_user('mary', 'mary@jmu.edu', 'pw')

        other_prof = UserAccounts.objects.create(name='Grace Hopper', role=UserAccounts.Role.PROFESSOR)
        today = timezone.localdate()
        tomorrow = today + datetime.timedelta(days=1)
        last_week = today - datetime.timedelta(days=7)
        cls.office_hours, session = make_office_hours(cls.prof, tomorrow)
        cls.occurrence = SessionOccurrence(cls.office_hours, session, tomorrow)
        other_hours, other_session = make_office_hours(other_prof, tomorrow)
        past_hours, past_session = make_office_hours(cls.prof, last_week)

        queue(cls.occurrence, cls.student_user.profile, question='Recursion question')
        queue(SessionOccurrence(other_hours, other_session, tomorrow), cls.other_user.profile,
              question='Other professor question')
        queue(SessionOccurrence(past_hours, past_session, last_week), cls.student_user.profile,
              question='Old question')
        queue(cls.occurrence, cls.other_user.profile, position=2, question='Already helped',
              status=OfficeHourQueue.Status.COMPLETED)

        cls.prof_user.user_permissions.add(Permission.objects.get(codename='can_manage_queue'))

    def test_signal_creates_profile_for_new_user(self):
        user = get_user_model().objects.create_user('newbie', 'newbie@jmu.edu', 'pw')
        self.assertEqual(user.profile.name, 'newbie')
        self.assertEqual(user.profile.email, 'newbie@jmu.edu')
        self.assertEqual(self.prof.name, 'Ada Lovelace')

    def test_admin_add_user_then_edit_profile(self):
        admin = get_user_model().objects.create_superuser('admin', 'admin@jmu.edu', 'pw')
        self.client.force_login(admin)
        response = self.client.post('/admin/auth/user/add/', {
            'username': 'newprof', 'usable_password': 'true',
            'password1': 'Xk9!longpassword', 'password2': 'Xk9!longpassword'})
        user = get_user_model().objects.get(username='newprof')
        self.assertRedirects(response, f'/admin/auth/user/{user.pk}/change/')
        self.assertEqual(UserAccounts.objects.filter(user=user).count(), 1)

        # The change page shows the signal-created profile for editing.
        response = self.client.get(f'/admin/auth/user/{user.pk}/change/')
        self.assertContains(response, 'name="profile-0-role"')

    def test_admin_pages_for_new_models(self):
        admin = get_user_model().objects.create_superuser('admin', 'admin@jmu.edu', 'pw')
        self.client.force_login(admin)
        for model in ('schedule', 'schedulesession', 'officehours', 'officehourqueue'):
            self.assertEqual(self.client.get(f'/admin/officeQueue/{model}/').status_code, 200, model)
        response = self.client.get(f'/admin/officeQueue/schedule/{self.office_hours.schedule.pk}/change/')
        self.assertContains(response, 'name="sessions-0-day_of_week"')  # sessions are edited inline

    def test_my_reservations_requires_login(self):
        response = self.client.get(reverse('my-reservations'))
        self.assertRedirects(response, '/accounts/login/?next=' + reverse('my-reservations'),
                             fetch_redirect_response=False)

    def test_my_reservations_lists_only_own_upcoming_entries(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-reservations'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.occurrence.get_absolute_url())
        self.assertContains(response, '1 upcoming reservation.')
        self.assertEqual(len(response.context['queue_entries']), 1)

    def test_live_queue_redirects_anonymous_to_login(self):
        response = self.client.get(reverse('my-queue'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith('/accounts/login/'))

    def test_live_queue_forbidden_without_permission(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-queue'))
        self.assertEqual(response.status_code, 403)

    def test_live_queue_shows_only_this_professors_active_entries(self):
        # Not a superuser: the permission alone grants access.
        self.assertFalse(self.prof_user.is_superuser)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-queue'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Recursion question')
        self.assertContains(response, self.occurrence.get_absolute_url())
        self.assertNotContains(response, 'Other professor question')
        self.assertNotContains(response, 'Old question')
        self.assertNotContains(response, 'Already helped')

    def test_sidebar_links_depend_on_login_and_permission(self):
        response = self.client.get(reverse('index'))
        self.assertNotContains(response, 'My reservations')
        self.assertContains(response, f'href="{reverse("account_login")}" class="btn btn-primary">Sign in')

        self.client.force_login(self.student_user)
        self.assertNotContains(self.client.get(reverse('index')), '>Sign in<')
        response = self.client.get(reverse('index'))
        self.assertContains(response, 'My reservations')
        self.assertContains(response, self.student_user.profile.get_absolute_url())
        self.assertNotContains(response, 'Live queue')

        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('index'))
        self.assertContains(response, 'Live queue')
        self.assertNotContains(response, 'My reservations')  # reservations are for students

    def test_sidebar_swaps_student_browsing_links_for_my_office_hours_for_professors(self):
        student_links = [reverse('professors'), reverse('courses')]
        response = self.client.get(reverse('index'))  # anonymous visitors can still browse
        for url in student_links:
            self.assertContains(response, f'href="{url}"')
        self.assertNotContains(response, reverse('my-office-hours'))

        self.client.force_login(self.student_user)
        response = self.client.get(reverse('index'))
        for url in student_links:
            self.assertContains(response, f'href="{url}"')
        self.assertNotContains(response, reverse('my-office-hours'))

        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('index'))
        for url in student_links:
            self.assertNotContains(response, f'href="{url}"')
        self.assertContains(response, f'href="{reverse("my-office-hours")}"')

    def test_my_office_hours_requires_a_professor(self):
        url = reverse('my-office-hours')
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_my_office_hours_lists_own_office_hours_with_upcoming_queue_counts(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-office-hours'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/my_office_hours.html')
        listed = {office_hours: office_hours.active_count
                  for office_hours in response.context['office_hours_list']}
        past_hours = OfficeHours.objects.get(professor=self.prof, schedule__start_date__lt=timezone.localdate())
        # Not the other professor's; the completed and past entries aren't counted.
        self.assertEqual(listed, {self.office_hours: 1, past_hours: 0})
        self.assertContains(response, reverse('office-hours-calendar', args=[self.office_hours.pk]))
        self.assertContains(response, reverse('my-schedules'))

    def test_my_schedules_edit_links_need_permission(self):
        self.prof_user.groups.clear()  # only the permissions this test gives
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-schedules'))
        self.assertEqual(len(response.context['schedules']), 2)
        self.assertNotContains(response, reverse('schedule-update', args=[self.office_hours.schedule.pk]))

        # Edit links show once the professor may change schedules.
        self.prof_user.user_permissions.add(Permission.objects.get(codename='change_schedule'))
        response = self.client.get(reverse('my-schedules'))
        self.assertContains(response, reverse('schedule-update', args=[self.office_hours.schedule.pk]))

    def test_my_office_hours_filters_by_course(self):
        course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                       professor=self.prof)
        course_hours, _ = make_office_hours(self.prof, self.occurrence.date, courses=[course])
        self.client.force_login(self.prof_user)
        url = reverse('my-office-hours')

        response = self.client.get(url)
        self.assertContains(response, 'CS 327-001: Algorithms')  # the professor's courses are options
        self.assertEqual(len(response.context['office_hours_list']), 3)

        response = self.client.get(url, {'course': course.pk})
        self.assertEqual(list(response.context['office_hours_list']), [course_hours])
        self.assertContains(response, 'Clear')

        # Another professor's course isn't a valid choice, so nothing is filtered out.
        other_course = Course.objects.create(course_name='Other', course_number='CS 101', section='001',
                                             professor=UserAccounts.objects.get(name='Grace Hopper'))
        response = self.client.get(url, {'course': other_course.pk})
        self.assertIn('course', response.context['filter_form'].errors)
        self.assertEqual(len(response.context['office_hours_list']), 3)

    def test_my_office_hours_pagination_keeps_course_filter(self):
        course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                       professor=self.prof)
        for _ in range(21):
            make_office_hours(self.prof, self.occurrence.date, courses=[course])
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-office-hours'), {'course': course.pk})
        self.assertContains(response, f'href="?course={course.pk}&amp;page=2"')
        response = self.client.get(reverse('my-office-hours'), {'course': course.pk, 'page': 2})
        self.assertEqual(len(response.context['office_hours_list']), 1)


class FormTests(TestCase):
    """Join queue, update queue status, and schedule and office hours create/update/delete."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.today = timezone.localdate()
        cls.tomorrow = cls.today + datetime.timedelta(days=1)

        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        cls.prof_user.user_permissions.add(*Permission.objects.filter(codename__in=[
            'can_manage_queue', 'add_schedule', 'change_schedule', 'delete_schedule',
            'add_officehours', 'change_officehours', 'delete_officehours']))

        cls.other_prof_user = User.objects.create_user('grace', 'grace@jmu.edu', 'pw')
        other_prof = cls.other_prof_user.profile
        other_prof.role = UserAccounts.Role.PROFESSOR
        other_prof.save()
        cls.other_prof_user.user_permissions.add(*Permission.objects.filter(codename__in=[
            'can_manage_queue', 'change_schedule', 'delete_schedule', 'change_officehours', 'delete_officehours']))

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')
        cls.student = cls.student_user.profile

        cls.course = Course.objects.create(
            course_name='Data Structures', course_number='CS 240', section='001', professor=cls.prof)
        cls.office_hours, cls.session = make_office_hours(
            cls.prof, cls.today, cls.today + datetime.timedelta(days=30), day=cls.tomorrow.weekday(),
            courses=[cls.course])
        cls.schedule = cls.office_hours.schedule
        cls.occurrence = SessionOccurrence(cls.office_hours, cls.session, cls.tomorrow)
        cls.other_office_hours, _ = make_office_hours(other_prof, cls.today, cls.today + datetime.timedelta(days=30))
        cls.other_schedule = cls.other_office_hours.schedule

    # --- Join queue ------------------------------------------------------

    def test_join_queue_requires_login(self):
        url = self.occurrence.get_join_url()
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)

    def test_join_queue_get_renders_form(self):
        self.client.force_login(self.student_user)
        response = self.client.get(self.occurrence.get_join_url())
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/join_queue.html')
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertContains(response, 'King 248')

    def test_join_queue_adds_student_to_end_of_queue_for_that_date(self):
        other = get_user_model().objects.create_user('mary', 'mary@jmu.edu', 'pw').profile
        queue(self.occurrence, other)
        # Next week's queue is separate, so it doesn't affect today's positions.
        next_week = SessionOccurrence(self.office_hours, self.session, self.tomorrow + datetime.timedelta(weeks=1))
        queue(next_week, other, position=5)

        self.client.force_login(self.student_user)
        response = self.client.post(self.occurrence.get_join_url(), {'question': '  Help with heaps  '})
        self.assertRedirects(response, reverse('my-reservations'))
        entry = OfficeHourQueue.objects.get(student=self.student)
        self.assertEqual((entry.office_hours, entry.session, entry.session_date),
                         (self.office_hours, self.session, self.tomorrow))
        self.assertEqual(entry.queue_position, 2)
        self.assertEqual(entry.question, 'Help with heaps')

    def test_join_queue_twice_shows_error(self):
        queue(self.occurrence, self.student)
        self.client.force_login(self.student_user)
        response = self.client.post(self.occurrence.get_join_url(), {'question': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already in the queue')
        self.assertEqual(OfficeHourQueue.objects.filter(student=self.student).count(), 1)

    def test_join_queue_rejects_past_sessions_and_professors(self):
        self.schedule.start_date = self.today - datetime.timedelta(days=14)
        self.schedule.save()
        past = SessionOccurrence(self.office_hours, self.session, self.tomorrow - datetime.timedelta(weeks=1))
        self.client.force_login(self.student_user)
        response = self.client.post(past.get_join_url(), {})
        self.assertContains(response, 'already happened')

        self.client.force_login(self.prof_user)
        response = self.client.post(self.occurrence.get_join_url(), {})
        self.assertContains(response, 'Only students')
        self.assertFalse(OfficeHourQueue.objects.exists())

    def test_join_queue_404_when_session_does_not_meet_that_day(self):
        self.client.force_login(self.student_user)
        url = reverse('join-queue', args=[self.office_hours.pk, self.session.pk, self.today])
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_session_detail_join_button_only_for_students_and_upcoming_sessions(self):
        join_url = self.occurrence.get_join_url()
        self.assertContains(self.client.get(self.occurrence.get_absolute_url()), join_url)
        self.client.force_login(self.prof_user)
        self.assertNotContains(self.client.get(self.occurrence.get_absolute_url()), join_url)

    # --- Update queue entry ----------------------------------------------

    def test_update_queue_entry_forbidden_without_permission(self):
        entry = queue(self.occurrence, self.student)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('queue-entry-update', args=[entry.pk]))
        self.assertEqual(response.status_code, 403)

    def test_update_queue_entry_404_for_other_professors_queue(self):
        entry = queue(self.occurrence, self.student)
        self.client.force_login(self.other_prof_user)
        response = self.client.get(reverse('queue-entry-update', args=[entry.pk]))
        self.assertEqual(response.status_code, 404)

    def test_update_queue_entry_changes_status(self):
        entry = queue(self.occurrence, self.student)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-queue'))
        self.assertContains(response, reverse('queue-entry-update', args=[entry.pk]))

        response = self.client.post(reverse('queue-entry-update', args=[entry.pk]),
                                    {'status': OfficeHourQueue.Status.COMPLETED})
        self.assertRedirects(response, reverse('my-queue'))
        entry.refresh_from_db()
        self.assertEqual(entry.status, OfficeHourQueue.Status.COMPLETED)

    def test_update_queue_entry_rejects_invalid_status(self):
        entry = queue(self.occurrence, self.student)
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('queue-entry-update', args=[entry.pk]), {'status': 'Z'})
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context['form'], 'status',
                             'Select a valid choice. Z is not one of the available choices.')

    # --- Schedules -------------------------------------------------------

    def _schedule_data(self, sessions=(('0', '13:00', '14:00', ''),), existing=(), busy=(), existing_busy=(),
                       **overrides):
        """POST data for the schedule form and its inline weekly sessions and busy times.

        `existing` are (session, delete) pairs for sessions already saved; `sessions` are new rows
        of (day, start, end, location). `existing_busy` are (busy time, delete) pairs and `busy`
        are new busy time rows, as dicts of field values.
        """
        data = {
            'name': 'Spring 2027',
            'start_date': self.today.isoformat(),
            'end_date': (self.today + datetime.timedelta(days=100)).isoformat(),
            'sessions-TOTAL_FORMS': str(len(existing) + len(sessions)),
            'sessions-INITIAL_FORMS': str(len(existing)),
            'sessions-MIN_NUM_FORMS': '1', 'sessions-MAX_NUM_FORMS': '1000',
            'busy-TOTAL_FORMS': str(len(existing_busy) + len(busy)),
            'busy-INITIAL_FORMS': str(len(existing_busy)),
            'busy-MIN_NUM_FORMS': '0', 'busy-MAX_NUM_FORMS': '1000',
        }
        busy_rows = [({'id': busy_time.pk, 'kind': busy_time.kind,
                       'day_of_week': '' if busy_time.day_of_week is None else str(busy_time.day_of_week),
                       'date': busy_time.date.isoformat() if busy_time.date else '',
                       'start_time': busy_time.start_time.strftime('%H:%M'),
                       'end_time': busy_time.end_time.strftime('%H:%M'),
                       'course': busy_time.course_id or '', 'note': busy_time.note}, delete)
                     for busy_time, delete in existing_busy]
        busy_rows += [({'kind': 'C', 'day_of_week': '', 'date': '', 'course': '', 'note': '', **row}, False)
                      for row in busy]
        for i, (row, delete) in enumerate(busy_rows):
            data.update({f'busy-{i}-{field}': value for field, value in row.items()})
            if delete:
                data[f'busy-{i}-DELETE'] = 'on'
        rows = [(session.pk, str(session.day_of_week), session.start_time.strftime('%H:%M'),
                 session.end_time.strftime('%H:%M'), session.location, delete) for session, delete in existing]
        rows += [('', *row, False) for row in sessions]
        for i, (pk, day, start, end, location, delete) in enumerate(rows):
            data.update({f'sessions-{i}-id': pk, f'sessions-{i}-day_of_week': day,
                         f'sessions-{i}-start_time': start, f'sessions-{i}-end_time': end,
                         f'sessions-{i}-location': location})
            if delete:
                data[f'sessions-{i}-DELETE'] = 'on'
        data.update(overrides)
        return data

    def test_schedule_create_requires_permission(self):
        url = reverse('schedule-create')
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.other_prof_user.groups.clear()  # out of the Professors group, so it lacks add_schedule
        self.client.force_login(self.other_prof_user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_schedule_create_saves_schedule_and_sessions_for_logged_in_professor(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('schedule-create'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/schedule_form.html')
        self.assertContains(response, 'name="sessions-0-day_of_week"')
        self.assertContains(response, 'Wednesday')

        response = self.client.post(reverse('schedule-create'), self._schedule_data(sessions=[
            ('0', '13:00', '14:00', ''), ('2', '09:00', '10:30', 'Zoom')]))
        schedule = Schedule.objects.get(name='Spring 2027')
        self.assertEqual(schedule.professor, self.prof)
        self.assertEqual([(s.day_of_week, s.start_time, s.end_time, s.location) for s in schedule.sessions.all()], [
            (0, datetime.time(13), datetime.time(14), ''),
            (2, datetime.time(9), datetime.time(10, 30), 'Zoom'),
        ])
        self.assertRedirects(response, f"{reverse('office-hours-create')}?schedule={schedule.pk}")

        # The office hours form then has the new schedule preselected.
        response = self.client.get(response.url)
        self.assertEqual(response.context['form'].initial['schedule'], str(schedule.pk))

    def test_schedule_form_validation_errors(self):
        self.client.force_login(self.prof_user)
        yesterday = (self.today - datetime.timedelta(days=1)).isoformat()
        cases = [
            ({'start_date': self.tomorrow.isoformat(), 'end_date': self.today.isoformat()},
             'End date must be on or after the start date.'),
            ({'start_date': yesterday, 'end_date': yesterday},
             'Invalid date - the schedule cannot end in the past.'),
        ]
        for overrides, message in cases:
            response = self.client.post(reverse('schedule-create'), self._schedule_data(**overrides))
            self.assertFormError(response.context['form'], 'end_date', message)

        response = self.client.post(reverse('schedule-create'),
                                    self._schedule_data(sessions=[('0', '14:00', '13:00', '')]))
        self.assertFormError(response.context['session_formset'].forms[0], 'end_time',
                             'End time must be after the start time.')

        response = self.client.post(reverse('schedule-create'), self._schedule_data(sessions=[]))
        self.assertTrue(response.context['session_formset'].non_form_errors())  # at least one session
        self.assertFalse(Schedule.objects.filter(name='Spring 2027').exists())

    def test_schedule_update_adds_and_removes_sessions(self):
        self.client.force_login(self.prof_user)
        url = reverse('schedule-update', args=[self.schedule.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Edit schedule')

        response = self.client.post(url, self._schedule_data(
            name='Fall (updated)', existing=[(self.session, True)], sessions=[('4', '15:00', '16:00', '')]))
        self.assertRedirects(response, reverse('my-schedules'))
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.name, 'Fall (updated)')
        self.assertEqual([s.day_of_week for s in self.schedule.sessions.all()], [4])

    def test_new_schedule_form_has_no_remove_checkboxes(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('schedule-create'))
        self.assertNotContains(response, 'DELETE')
        self.assertNotContains(response, 'Remove')
        # The "Add another session" button copies a blank row.
        self.assertContains(response, 'name="sessions-__prefix__-day_of_week"')
        self.assertContains(response, 'data-add-row="sessions"')

    def test_edit_schedule_form_only_offers_remove_for_saved_sessions(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('schedule-update', args=[self.schedule.pk]))
        formset = response.context['session_formset']
        self.assertEqual(len(formset.forms), 1)  # just the saved session
        self.assertIn('DELETE', formset.forms[0].fields)
        self.assertContains(response, 'name="sessions-0-DELETE"')
        # Rows added with "Add another session" have nothing saved to remove.
        self.assertNotIn('DELETE', formset.empty_form.fields)
        self.assertNotContains(response, 'name="sessions-__prefix__-DELETE"')

        # A row added in the browser saves as a new session.
        response = self.client.post(reverse('schedule-update', args=[self.schedule.pk]), self._schedule_data(
            name='Fall', existing=[(self.session, False)], sessions=[('4', '15:00', '16:00', '')]))
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertEqual(self.schedule.sessions.count(), 2)

    def _move_session(self, new_day, **overrides):
        """Save the schedule with its one session on `new_day`, following the redirect."""
        data = {
            'name': 'Fall', 'start_date': self.schedule.start_date.isoformat(),
            'end_date': self.schedule.end_date.isoformat(),
            'sessions-0-id': self.session.pk, 'sessions-0-day_of_week': str(new_day),
            'sessions-0-start_time': '10:00', 'sessions-0-end_time': '11:00', 'sessions-0-location': '',
            'sessions-TOTAL_FORMS': '1', 'sessions-INITIAL_FORMS': '1',
        }
        data.update(overrides)
        return self.client.post(reverse('schedule-update', args=[self.schedule.pk]),
                                self._schedule_data(sessions=[], **data), follow=True)

    def test_moving_a_session_to_another_day_moves_its_upcoming_queues(self):
        other = get_user_model().objects.create_user('mary', 'mary@jmu.edu', 'pw').profile
        queue(self.occurrence, self.student, question='Heaps')
        next_week = SessionOccurrence(self.office_hours, self.session, self.tomorrow + datetime.timedelta(weeks=1))
        queue(next_week, other)
        SessionOverride.objects.create(session=self.session, original_date=self.tomorrow, date=self.tomorrow,
                                       start_time=datetime.time(15), end_time=datetime.time(16))
        self.client.force_login(self.prof_user)

        new_day = (self.tomorrow.weekday() + 2) % 7
        response = self._move_session(new_day)
        self.assertContains(response, 'Moved 2 queue entries')
        two_days_later = self.tomorrow + datetime.timedelta(days=2)
        entry = OfficeHourQueue.objects.get(student=self.student)
        self.assertEqual(entry.session_date, two_days_later)
        self.assertEqual(OfficeHourQueue.objects.get(student=other).session_date,
                         two_days_later + datetime.timedelta(weeks=1))
        # The one-date change came along too, and the moved meeting still shows its queue.
        override = SessionOverride.objects.get()
        self.assertEqual((override.original_date, override.date), (two_days_later, two_days_later))
        response = self.client.get(entry.occurrence.get_absolute_url())
        self.assertContains(response, 'Heaps')
        self.assertContains(response, '3:00 PM')

    def test_moving_a_session_past_the_schedule_end_uses_that_week_or_cancels(self):
        self.schedule.end_date = self.tomorrow
        self.schedule.save()
        queue(self.occurrence, self.student)
        self.client.force_login(self.prof_user)

        # Next week's day would be past the end, so it moves back to today instead.
        response = self._move_session(self.today.weekday())
        self.assertContains(response, 'Moved 1 queue entry')
        self.assertEqual(OfficeHourQueue.objects.get().session_date, self.today)

        # Back to tomorrow, then to the day after: neither that week nor the week before works.
        self.session.refresh_from_db()
        self._move_session(self.tomorrow.weekday())
        self.session.refresh_from_db()
        response = self._move_session((self.tomorrow.weekday() + 1) % 7)
        self.assertContains(response, 'Cancelled 1 queue entry')
        self.assertEqual(OfficeHourQueue.objects.get().status, OfficeHourQueue.Status.CANCELLED)

    def test_shortening_a_schedule_cancels_queue_entries_outside_it(self):
        later = SessionOccurrence(self.office_hours, self.session, self.tomorrow + datetime.timedelta(weeks=2))
        queue(later, self.student)
        queue(self.occurrence, self.student)
        self.client.force_login(self.prof_user)
        response = self._move_session(self.tomorrow.weekday(),
                                      end_date=(self.tomorrow + datetime.timedelta(days=7)).isoformat())
        self.assertContains(response, 'Cancelled 1 queue entry')
        self.assertEqual(OfficeHourQueue.objects.get(session_date=later.scheduled_date).status,
                         OfficeHourQueue.Status.CANCELLED)
        self.assertEqual(OfficeHourQueue.objects.get(session_date=self.tomorrow).status,
                         OfficeHourQueue.Status.WAITING)

    # --- Changing one date -----------------------------------------------

    def _change_data(self, **overrides):
        data = {'date': self.tomorrow.isoformat(), 'start_time': '10:00', 'end_time': '11:00', 'location': ''}
        data.update(overrides)
        return data

    def test_change_one_date_requires_owner_with_permission(self):
        url = self.occurrence.get_change_url()
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.other_prof_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get(self.occurrence.get_absolute_url()), url)

        self.client.force_login(self.prof_user)
        response = self.client.get(self.occurrence.get_absolute_url())
        self.assertContains(response, url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].initial['start_time'], datetime.time(10))

    def test_change_one_date_moves_and_retimes_just_that_meeting(self):
        queue(self.occurrence, self.student, question='Heaps')
        self.client.force_login(self.prof_user)
        moved_to = self.tomorrow + datetime.timedelta(days=1)
        response = self.client.post(self.occurrence.get_change_url(), self._change_data(
            date=moved_to.isoformat(), start_time='14:00', end_time='15:00', location='Zoom'), follow=True)
        self.assertRedirects(response, self.occurrence.get_absolute_url())
        self.assertContains(response, 'Changed for this date only')
        self.assertContains(response, '2:00 PM')
        self.assertContains(response, 'Zoom')
        self.assertContains(response, 'Heaps')  # the queue stays with the meeting

        meetings = self.office_hours.occurrences()
        changed = next(o for o in meetings if o.scheduled_date == self.tomorrow)
        self.assertEqual((changed.date, changed.start_time, changed.location), (moved_to, datetime.time(14), 'Zoom'))
        next_week = next(o for o in meetings if o.scheduled_date == self.tomorrow + datetime.timedelta(weeks=1))
        self.assertFalse(next_week.is_changed)
        self.assertContains(self.client.get(self.office_hours.get_absolute_url()), 'Changed')

    def test_cancel_one_date_stops_students_joining(self):
        self.client.force_login(self.prof_user)
        self.client.post(self.occurrence.get_change_url(), self._change_data(is_cancelled='on'))
        self.assertTrue(SessionOccurrence(self.office_hours, self.session, self.tomorrow).is_cancelled)

        self.client.force_login(self.student_user)
        response = self.client.get(self.occurrence.get_absolute_url())
        self.assertContains(response, 'are cancelled')
        self.assertNotContains(response, self.occurrence.get_join_url())
        response = self.client.post(self.occurrence.get_join_url(), {})
        self.assertContains(response, 'have been cancelled')
        self.assertFalse(OfficeHourQueue.objects.exists())

    def test_change_one_date_back_to_regular_removes_the_change(self):
        self.client.force_login(self.prof_user)
        self.client.post(self.occurrence.get_change_url(), self._change_data())  # nothing changed
        self.assertFalse(SessionOverride.objects.exists())

        self.client.post(self.occurrence.get_change_url(), self._change_data(start_time='14:00', end_time='15:00'))
        self.assertTrue(SessionOverride.objects.exists())
        response = self.client.get(self.occurrence.get_change_url())
        self.assertContains(response, 'Back to regular schedule')
        response = self.client.post(self.occurrence.get_change_url(), {'reset': ''})
        self.assertRedirects(response, self.occurrence.get_absolute_url())
        self.assertFalse(SessionOverride.objects.exists())

    def test_change_one_date_validation_errors(self):
        self.client.force_login(self.prof_user)
        url = self.occurrence.get_change_url()
        cases = [
            ('date', {'date': (self.today - datetime.timedelta(days=1)).isoformat()},
             'Invalid date - office hours cannot be moved into the past.'),
            ('end_time', {'start_time': '14:00', 'end_time': '13:00'}, 'End time must be after the start time.'),
        ]
        for field, overrides, message in cases:
            response = self.client.post(url, self._change_data(**overrides))
            self.assertFormError(response.context['form'], field, message)
        response = self.client.post(url, self._change_data(
            date=(self.schedule.end_date + datetime.timedelta(days=1)).isoformat()))
        self.assertIn('within the schedule', response.context['form'].errors['date'][0])
        self.assertFalse(SessionOverride.objects.exists())

    def test_meeting_moved_later_still_counts_as_upcoming(self):
        # A session that regularly met yesterday, moved to tomorrow.
        yesterday = self.today - datetime.timedelta(days=1)
        office_hours, session = make_office_hours(self.prof, yesterday, self.today + datetime.timedelta(days=30))
        SessionOverride.objects.create(session=session, original_date=yesterday, date=self.tomorrow,
                                       start_time=datetime.time(10), end_time=datetime.time(11))
        entry = queue(SessionOccurrence(office_hours, session, yesterday), self.student)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-reservations'))
        self.assertEqual(list(response.context['queue_entries']), [entry])
        self.assertContains(response, self.tomorrow.strftime('%A'))
        self.client.force_login(self.prof_user)
        self.assertEqual(list(self.client.get(reverse('my-queue')).context['queue_entries']), [entry])

    def test_schedule_update_and_delete_404_for_other_professor(self):
        self.client.force_login(self.other_prof_user)
        for name in ('schedule-update', 'schedule-delete'):
            self.assertEqual(self.client.get(reverse(name, args=[self.schedule.pk])).status_code, 404, name)
        self.client.post(reverse('schedule-delete', args=[self.schedule.pk]))
        self.assertTrue(Schedule.objects.filter(pk=self.schedule.pk).exists())

    def test_schedule_delete_warns_then_removes_its_office_hours(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('schedule-delete', args=[self.schedule.pk]))
        self.assertContains(response, 'Are you sure')
        self.assertContains(response, 'CS 240-001')

        response = self.client.post(reverse('schedule-delete', args=[self.schedule.pk]))
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertFalse(Schedule.objects.filter(pk=self.schedule.pk).exists())
        self.assertFalse(OfficeHours.objects.filter(pk=self.office_hours.pk).exists())

    # --- Office hours ----------------------------------------------------

    def _office_hours_data(self, **overrides):
        data = {'courses': [self.course.pk], 'schedule': self.schedule.pk, 'location': 'King 250'}
        data.update(overrides)
        return data

    def test_office_hours_form_links_to_schedule_create_when_no_schedules(self):
        self.schedule.delete()
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('office-hours-create'))
        self.assertContains(response, "You don't have any schedules yet.")
        self.assertContains(response, reverse('schedule-create'))

    def test_office_hours_create_requires_permission(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('office-hours-create')).status_code, 403)
        self.other_prof_user.groups.clear()  # out of the Professors group: has change/delete but not add
        self.client.force_login(self.other_prof_user)
        self.assertEqual(self.client.get(reverse('office-hours-create')).status_code, 403)

    def test_office_hours_create_only_offers_own_schedules_and_courses(self):
        other_course = Course.objects.create(course_name='Other', course_number='CS 101', section='001',
                                             professor=self.other_office_hours.professor)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('office-hours-create'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/officehours_form.html')
        form = response.context['form']
        self.assertEqual(list(form.fields['schedule'].queryset), [self.schedule])
        self.assertEqual(list(form.fields['courses'].queryset), [self.course])
        self.assertContains(response, 'type="checkbox" name="courses"')

        response = self.client.post(reverse('office-hours-create'), self._office_hours_data(
            schedule=self.other_schedule.pk, courses=[other_course.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn('schedule', response.context['form'].errors)
        self.assertIn('courses', response.context['form'].errors)
        self.assertFalse(OfficeHours.objects.filter(location='King 250').exists())

    def test_office_hours_can_be_created_without_courses_and_linked_later(self):
        self.course.delete()
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('office-hours-create'))
        self.assertContains(response, "You don't have any courses yet.")
        self.assertContains(response, reverse('course-create') + '?next=')

        response = self.client.post(reverse('office-hours-create'), self._office_hours_data(courses=[]))
        office_hours = OfficeHours.objects.get(location='King 250')
        self.assertRedirects(response, office_hours.get_absolute_url())
        self.assertFalse(office_hours.courses.exists())
        self.assertContains(self.client.get(office_hours.get_absolute_url()), 'None listed')

        course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                       professor=self.prof)
        self.client.post(reverse('office-hours-update', args=[office_hours.pk]),
                         self._office_hours_data(courses=[course.pk]))
        self.assertEqual(list(office_hours.courses.all()), [course])

    # --- Courses ---------------------------------------------------------

    def test_course_create_for_professors_returns_to_next_page(self):
        url = reverse('course-create')
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.prof_user)
        back = reverse('office-hours-create') + f'?schedule={self.schedule.pk}'
        response = self.client.get(url, {'next': back})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'name="next" value="{back}"'.replace('&', '&amp;'))

        data = {'course_name': 'Algorithms', 'course_number': 'CS 327', 'section': '001', 'next': back}
        response = self.client.post(url, data)
        self.assertRedirects(response, back)
        course = Course.objects.get(course_number='CS 327')
        self.assertEqual(course.professor, self.prof)
        # The new course is now offered on the office hours form.
        self.assertIn(course, self.client.get(back).context['form'].fields['courses'].queryset)

    def test_course_create_ignores_offsite_next(self):
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('course-create'), {
            'course_name': 'Algorithms', 'course_number': 'CS 327', 'section': '001',
            'next': 'https://evil.example.com/'})
        self.assertRedirects(response, Course.objects.get(course_number='CS 327').get_absolute_url())

    def test_course_create_rejects_duplicate_section(self):
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('course-create'), {
            'course_name': 'Again', 'course_number': 'CS 240', 'section': '001'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Course.objects.filter(course_number='CS 240').count(), 1)

    def test_office_hours_create_reuses_a_schedule(self):
        second_course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                              professor=self.prof)
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('office-hours-create'), self._office_hours_data(
            courses=[self.course.pk, second_course.pk]))
        office_hours = OfficeHours.objects.get(location='King 250')
        self.assertRedirects(response, office_hours.get_absolute_url())
        self.assertEqual(office_hours.professor, self.prof)
        self.assertEqual(set(office_hours.courses.all()), {self.course, second_course})
        self.assertEqual(self.schedule.office_hours.count(), 2)  # shared with the existing office hours

    def test_office_hours_update_changes_record(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(self.office_hours.get_absolute_url())
        self.assertContains(response, reverse('office-hours-update', args=[self.office_hours.pk]))

        response = self.client.post(reverse('office-hours-update', args=[self.office_hours.pk]),
                                    self._office_hours_data(location='Moved to King 250'))
        self.assertRedirects(response, self.office_hours.get_absolute_url())
        self.office_hours.refresh_from_db()
        self.assertEqual(self.office_hours.location, 'Moved to King 250')
        # Sessions without their own location follow the office hours.
        self.assertEqual(SessionOccurrence(self.office_hours, self.session, self.tomorrow).location,
                         'Moved to King 250')

    def test_office_hours_update_and_delete_404_for_other_professor(self):
        self.client.force_login(self.other_prof_user)
        response = self.client.get(self.office_hours.get_absolute_url())
        self.assertNotContains(response, reverse('office-hours-update', args=[self.office_hours.pk]))
        for name in ('office-hours-update', 'office-hours-delete'):
            self.assertEqual(self.client.get(reverse(name, args=[self.office_hours.pk])).status_code, 404, name)
        self.client.post(reverse('office-hours-delete', args=[self.office_hours.pk]))
        self.assertTrue(OfficeHours.objects.filter(pk=self.office_hours.pk).exists())

    def test_office_hours_delete_confirms_then_removes_office_hours_and_queue_but_keeps_schedule(self):
        queue(self.occurrence, self.student)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('office-hours-delete', args=[self.office_hours.pk]))
        self.assertContains(response, 'Are you sure')
        self.assertContains(response, '1 upcoming queue')

        response = self.client.post(reverse('office-hours-delete', args=[self.office_hours.pk]))
        self.assertRedirects(response, reverse('my-office-hours'))
        self.assertFalse(OfficeHours.objects.filter(pk=self.office_hours.pk).exists())
        self.assertFalse(OfficeHourQueue.objects.exists())
        self.assertTrue(Schedule.objects.filter(pk=self.schedule.pk).exists())


class ScheduleImportExportTests(TestCase):
    """My schedules list, weekly calendars, JSON export/import (claim I60) and .ics export."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        # A Monday, so the week grid (Sunday to Saturday) is easy to reason about.
        cls.monday = datetime.date(2026, 11, 23)
        cls.wednesday = cls.monday + datetime.timedelta(days=2)

        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        cls.prof_user.user_permissions.add(*Permission.objects.filter(
            codename__in=['add_schedule', 'change_schedule', 'add_officehours', 'can_manage_queue']))

        cls.other_user = User.objects.create_user('grace', 'grace@jmu.edu', 'pw')
        other = cls.other_user.profile
        other.role = UserAccounts.Role.PROFESSOR
        other.save()
        cls.other_user.user_permissions.add(Permission.objects.get(codename='add_schedule'))
        cls.other_hours, cls.other_session = make_office_hours(other, cls.monday, location='Grace room')
        cls.other_schedule = cls.other_hours.schedule
        cls.other_schedule.name = 'Grace Fall'
        cls.other_schedule.save()

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')
        cls.student = cls.student_user.profile

        cls.course = Course.objects.create(
            course_name='Applied Software Engineering', course_number='CS 347', section='0001',
            professor=cls.prof)
        cls.schedule = Schedule.objects.create(
            professor=cls.prof, name='Fall 2026 Office Hours',
            start_date=datetime.date(2026, 11, 1), end_date=datetime.date(2026, 12, 15))
        cls.monday_session = ScheduleSession.objects.create(
            schedule=cls.schedule, day_of_week=0, start_time=datetime.time(10), end_time=datetime.time(11))
        cls.wednesday_session = ScheduleSession.objects.create(
            schedule=cls.schedule, day_of_week=2, start_time=datetime.time(10), end_time=datetime.time(11),
            location='Room 101; "B", upstairs')
        # This week's Wednesday moved to the afternoon on Zoom; next Monday cancelled.
        SessionOverride.objects.create(
            session=cls.wednesday_session, original_date=cls.wednesday, date=cls.wednesday,
            start_time=datetime.time(14), end_time=datetime.time(15), location='Zoom')
        SessionOverride.objects.create(
            session=cls.monday_session, original_date=cls.monday + datetime.timedelta(weeks=1),
            date=cls.monday + datetime.timedelta(weeks=1),
            start_time=datetime.time(10), end_time=datetime.time(11), is_cancelled=True)
        cls.office_hours = OfficeHours.objects.create(professor=cls.prof, schedule=cls.schedule, location='ENGEO 2125')
        cls.office_hours.courses.set([cls.course])

    def setUp(self):
        self.client.force_login(self.prof_user)

    def _export(self, schedule=None):
        response = self.client.get(reverse('schedule-export-json', args=[(schedule or self.schedule).pk]))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _upload(self, data, name='', filename='schedule.json'):
        content = data if isinstance(data, bytes) else json.dumps(data).encode()
        return self.client.post(reverse('schedule-import'), {
            'file': SimpleUploadedFile(filename, content, content_type='application/json'),
            'name': name,
        })

    def _import(self, data, name=''):
        """Upload a file and confirm it on the preview page; returns the confirm response."""
        upload = self._upload(data, name=name)
        self.assertRedirects(upload, reverse('schedule-import-preview'))
        return self.client.post(reverse('schedule-import-preview'), {'confirm': ''})

    def _calendar(self, week='2026-11-25', office_hours=None):
        url = reverse('office-hours-calendar', args=[(office_hours or self.office_hours).pk])
        return self.client.get(f'{url}?week={week}')

    def _items(self, response):
        return [item for day in response.context['week_days'] for item in day['items']]

    # --- Access ----------------------------------------------------------

    def test_pages_redirect_anonymous_to_login(self):
        self.client.logout()
        for url in (reverse('my-schedules'), reverse('schedule-import'),
                    reverse('office-hours-calendar', args=[self.office_hours.pk]),
                    reverse('schedule-export-json', args=[self.schedule.pk]),
                    reverse('office-hours-export-ics', args=[self.office_hours.pk]),
                    reverse('my-calendar')):
            response = self.client.get(url)
            self.assertRedirects(response, '/accounts/login/?next=' + url,
                                 fetch_redirect_response=False, msg_prefix=url)

    def test_students_cannot_list_import_or_export_json(self):
        self.client.force_login(self.student_user)
        for url in (reverse('my-schedules'), reverse('schedule-import'),
                    reverse('schedule-export-json', args=[self.schedule.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_other_professors_cannot_export_json(self):
        response = self.client.get(reverse('schedule-export-json', args=[self.other_schedule.pk]))
        self.assertEqual(response.status_code, 404)

    def test_import_requires_permission(self):
        self.prof_user.user_permissions.clear()
        self.prof_user.groups.clear()
        self.assertEqual(self.client.get(reverse('schedule-import')).status_code, 403)

    # --- Who sees what on the calendar -------------------------------------

    def test_owner_sees_meetings_and_edit_buttons(self):
        response = self._calendar()
        self.assertTrue(response.context['can_edit'])
        self.assertEqual(response.context['week_meeting_count'], 2)
        self.assertContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertContains(response, 'Edit weekly sessions')
        # The moved Wednesday shows at its new time and place.
        self.assertContains(response, '2:00–3:00 PM')
        self.assertContains(response, 'Zoom')
        self.assertContains(response, 'Changed')

    def test_student_sees_calendar_read_only(self):
        self.client.force_login(self.student_user)
        response = self._calendar()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_edit'])
        self.assertEqual(response.context['week_meeting_count'], 2)
        self.assertNotContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertNotContains(response, 'calendar-add')
        self.assertNotContains(response, 'waiting')
        self.assertContains(response, reverse('office-hours-export-ics', args=[self.office_hours.pk]))

    def test_other_professor_sees_calendar_read_only(self):
        self.client.force_login(self.other_user)
        response = self._calendar()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_edit'])

    def test_cancelled_dates_show_as_cancelled(self):
        response = self._calendar(week='2026-11-30')
        cancelled = [item['occurrence'] for item in self._items(response) if item['occurrence'].is_cancelled]
        self.assertEqual([occurrence.date for occurrence in cancelled], [datetime.date(2026, 11, 30)])
        self.assertContains(response, 'calendar-block-cancelled', count=1)

    def test_student_reservations_are_highlighted(self):
        monday = SessionOccurrence(self.office_hours, self.monday_session, self.monday)
        wednesday = SessionOccurrence(self.office_hours, self.wednesday_session, self.wednesday)
        queue(monday, self.student, position=2)
        queue(wednesday, self.student, status=OfficeHourQueue.Status.CANCELLED)
        self.client.force_login(self.student_user)
        response = self._calendar()
        entries = {item['occurrence']: item['my_entry'] for item in self._items(response)}
        self.assertEqual(entries[monday].queue_position, 2)
        self.assertIsNone(entries[wednesday])  # a cancelled entry doesn't count
        self.assertContains(response, 'Reserved · #2 Waiting')
        self.assertContains(response, 'calendar-block-reserved', count=1)

    def test_my_calendar_shows_reservations_across_professors(self):
        queue(SessionOccurrence(self.office_hours, self.monday_session, self.monday), self.student)
        queue(SessionOccurrence(self.other_hours, self.other_session, self.monday), self.student, position=3)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-calendar') + '?week=2026-11-23')
        self.assertEqual(response.context['week_meeting_count'], 2)
        self.assertContains(response, 'Reserved · #1 Waiting')
        self.assertContains(response, 'Reserved · #3 Waiting')
        self.assertContains(response, 'ada<br>')  # professor names are shown
        self.assertContains(response, 'grace<br>')
        other_week = self.client.get(reverse('my-calendar') + '?week=2026-12-07')
        self.assertEqual(other_week.context['week_meeting_count'], 0)

    def test_my_calendar_shows_a_moved_reservation_on_its_new_day(self):
        # Reserved for a Monday that was moved to the Tuesday of the following week.
        SessionOverride.objects.create(
            session=self.monday_session, original_date=self.monday + datetime.timedelta(weeks=2),
            date=self.monday + datetime.timedelta(weeks=3, days=1),
            start_time=datetime.time(10), end_time=datetime.time(11))
        queue(SessionOccurrence(self.office_hours, self.monday_session,
                                self.monday + datetime.timedelta(weeks=2)), self.student)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('my-calendar') + '?week=2026-12-07')
                         .context['week_meeting_count'], 0)
        moved_week = self.client.get(reverse('my-calendar') + '?week=2026-12-14')
        self.assertEqual([item['occurrence'].date for item in self._items(moved_week)],
                         [datetime.date(2026, 12, 15)])

    def test_my_calendar_is_there_even_when_empty(self):
        for user in (self.student_user, self.other_user):
            nobody = get_user_model().objects.create_user(f'new-{user.pk}', 'n@jmu.edu', 'pw')
            if user is self.other_user:
                profile = nobody.profile
                profile.role = UserAccounts.Role.PROFESSOR
                profile.save()
                nobody.user_permissions.add(Permission.objects.get(codename='add_schedule'))
            self.client.force_login(nobody)
            response = self.client.get(reverse('my-calendar'))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context['week_days']), 7)
            self.assertContains(response, 'Nothing on the calendar this week.')
        # The empty professor is pointed at creating a schedule.
        self.assertContains(response, 'Your calendar is empty.')
        self.assertContains(response, reverse('schedule-create'))

    def test_professor_my_calendar_shows_all_own_office_hours(self):
        second, _ = make_office_hours(self.prof, self.monday, start_time=datetime.time(15),
                                      end_time=datetime.time(16), location='Second place')
        response = self.client.get(reverse('my-calendar') + '?week=2026-11-25')
        self.assertTrue(response.context['is_professor'])
        # Monday and the moved Wednesday, plus Monday from the second office hours.
        self.assertEqual(response.context['week_meeting_count'], 3)
        self.assertContains(response, 'Second place')
        self.assertNotContains(response, 'Grace room')

    def test_professor_with_schedule_but_no_office_hours_is_told_to_add_them(self):
        self.office_hours.delete()
        response = self.client.get(reverse('my-calendar'))
        self.assertContains(response, 'used by any office hours yet')

    def test_sidebar_links_to_my_calendar(self):
        for user in (self.prof_user, self.student_user):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse('index')), reverse('my-calendar'))
        self.assertContains(self.client.get(reverse('my-reservations')), reverse('my-calendar'))

    def test_admin_can_do_everything(self):
        admin = get_user_model().objects.create_superuser('boss', 'boss@jmu.edu', 'pw')
        self.client.force_login(admin)
        listing = self.client.get(reverse('my-schedules'))
        self.assertContains(listing, 'Fall 2026 Office Hours')
        self.assertContains(listing, 'Grace Fall')
        self.assertContains(listing, 'All schedules')
        self.assertTrue(self._calendar().context['can_edit'])
        self.assertEqual(self.client.get(
            reverse('schedule-export-json', args=[self.other_schedule.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('schedule-import')).status_code, 200)

    def test_my_schedules_lists_only_own_with_links(self):
        response = self.client.get(reverse('my-schedules'))
        self.assertContains(response, 'Fall 2026 Office Hours')
        self.assertNotContains(response, 'Grace Fall')
        self.assertContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertContains(response, reverse('schedule-import'))
        listed = response.context['schedules'][0]
        self.assertEqual((listed.change_count, listed.office_hours_count), (2, 1))

    # --- Weekly calendar -------------------------------------------------

    def test_calendar_shows_requested_week_sunday_to_saturday(self):
        response = self._calendar(week='2026-11-25')  # a Wednesday
        days = response.context['week_days']
        self.assertEqual(days[0]['date'], datetime.date(2026, 11, 22))  # Sunday
        self.assertEqual(days[6]['date'], datetime.date(2026, 11, 28))  # Saturday
        self.assertEqual([len(day['items']) for day in days], [0, 1, 0, 1, 0, 0, 0])
        self.assertContains(response, '?week=2026-11-29')  # next week link

    def test_calendar_hides_arrows_past_schedule_edges(self):
        self.assertFalse(self._calendar(week='2026-11-01').context['has_previous'])
        self.assertFalse(self._calendar(week='2026-12-15').context['has_next'])

    def test_calendar_ignores_bad_week_parameter(self):
        self.assertEqual(self._calendar(week='nope').status_code, 200)

    # --- Calendar actions: join, queue counts, + to add a session -------------

    def _upcoming(self, days_ahead=3):
        day = timezone.localdate() + datetime.timedelta(days=days_ahead)
        office_hours, session = make_office_hours(self.prof, timezone.localdate(),
                                                  timezone.localdate() + datetime.timedelta(days=60),
                                                  day=day.weekday())
        return SessionOccurrence(office_hours, session, day)

    def test_student_can_join_from_calendar(self):
        occurrence = self._upcoming()
        self.client.force_login(self.student_user)
        response = self._calendar(f'{occurrence.date:%Y-%m-%d}', occurrence.office_hours)
        self.assertContains(response, occurrence.get_join_url())
        # Once reserved, the badge replaces the button.
        queue(occurrence, self.student)
        response = self._calendar(f'{occurrence.date:%Y-%m-%d}', occurrence.office_hours)
        self.assertNotContains(response, occurrence.get_join_url())
        self.assertContains(response, 'Reserved · #1 Waiting')

    def test_no_join_button_for_professors_past_or_cancelled_meetings(self):
        occurrence = self._upcoming()
        self.client.force_login(self.other_user)
        response = self._calendar(f'{occurrence.date:%Y-%m-%d}', occurrence.office_hours)
        self.assertNotContains(response, occurrence.get_join_url())
        self.client.force_login(self.student_user)
        self.assertNotContains(self._calendar(week='2020-01-01'), 'Join queue')
        SessionOverride.objects.create(session=occurrence.session, original_date=occurrence.date,
                                       date=occurrence.date, start_time=datetime.time(10),
                                       end_time=datetime.time(11), is_cancelled=True)
        response = self._calendar(f'{occurrence.date:%Y-%m-%d}', occurrence.office_hours)
        self.assertNotContains(response, occurrence.get_join_url())

    def test_owner_sees_queue_counts(self):
        occurrence = self._upcoming()
        for position, status in enumerate([OfficeHourQueue.Status.WAITING, OfficeHourQueue.Status.IN_PROGRESS,
                                           OfficeHourQueue.Status.COMPLETED], start=1):
            queue(occurrence, self.student, position=position, status=status)
        week = f'{occurrence.date:%Y-%m-%d}'
        self.assertContains(self._calendar(week, occurrence.office_hours), '2 waiting')  # completed don't count
        self.assertContains(self.client.get(reverse('my-calendar') + f'?week={week}'), '2 waiting')
        self.client.force_login(self.student_user)
        self.assertNotContains(self._calendar(week, occurrence.office_hours), 'waiting')

    def test_owner_gets_add_session_buttons_on_upcoming_days(self):
        occurrence = self._upcoming()
        week = f'{occurrence.date:%Y-%m-%d}'
        url = (f"{reverse('schedule-update', args=[occurrence.office_hours.schedule.pk])}"
               f"?weekday={occurrence.date.weekday()}")
        self.assertContains(self._calendar(week, occurrence.office_hours), url)
        self.client.force_login(self.student_user)
        self.assertNotContains(self._calendar(week, occurrence.office_hours), 'calendar-add')

    def test_add_session_link_starts_a_row_on_that_weekday(self):
        response = self.client.get(reverse('schedule-update', args=[self.schedule.pk]) + '?weekday=4')
        formset = response.context['session_formset']
        self.assertEqual(len(formset.forms), 3)  # the two saved sessions plus a new Friday row
        self.assertEqual(formset.forms[2].initial['day_of_week'], 4)
        response = self.client.get(reverse('schedule-create') + '?weekday=4')
        self.assertEqual(response.context['session_formset'].forms[0].initial['day_of_week'], 4)
        bad = self.client.get(reverse('schedule-update', args=[self.schedule.pk]) + '?weekday=9')
        self.assertEqual(len(bad.context['session_formset'].forms), 2)

    def test_joining_a_moved_meeting_keeps_its_queue(self):
        occurrence = self._upcoming(days_ahead=3)
        SessionOverride.objects.create(
            session=occurrence.session, original_date=occurrence.date,
            date=occurrence.date + datetime.timedelta(days=1),
            start_time=datetime.time(14), end_time=datetime.time(15))
        self.client.force_login(self.student_user)
        self.client.post(occurrence.get_join_url(), {'question': 'Moved?'})
        entry = OfficeHourQueue.objects.get(student=self.student)
        self.assertEqual(entry.session_date, occurrence.scheduled_date)
        self.assertContains(self.client.get(occurrence.get_absolute_url()), 'Moved?')

    # --- JSON export -----------------------------------------------------

    def test_export_json_is_a_download_without_database_ids(self):
        response = self.client.get(reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn('attachment; filename="fall-2026-office-hours.json"', response['Content-Disposition'])
        data = response.json()
        self.assertEqual((data['format'], data['version']), ('officequeue-schedule', 2))
        self.assertEqual(data['schedule'], {'name': 'Fall 2026 Office Hours', 'start_date': '2026-11-01',
                                            'end_date': '2026-12-15'})
        self.assertEqual(data['sessions'], [
            {'id': 1, 'day_of_week': 'Monday', 'start_time': '10:00', 'end_time': '11:00', 'location': ''},
            {'id': 2, 'day_of_week': 'Wednesday', 'start_time': '10:00', 'end_time': '11:00',
             'location': 'Room 101; "B", upstairs'},
        ])
        self.assertEqual(data['date_changes'], [
            {'session': 2, 'original_date': '2026-11-25', 'date': '2026-11-25', 'start_time': '14:00',
             'end_time': '15:00', 'location': 'Zoom', 'cancelled': False},
            {'session': 1, 'original_date': '2026-11-30', 'date': '2026-11-30', 'start_time': '10:00',
             'end_time': '11:00', 'location': '', 'cancelled': True},
        ])

    # --- JSON import -----------------------------------------------------

    def test_export_then_import_round_trip(self):
        data = self._export()
        response = self._import(data, name='Spring copy')
        new = Schedule.objects.get(name='Spring copy')
        self.assertRedirects(response, f"{reverse('office-hours-create')}?schedule={new.pk}",
                             fetch_redirect_response=False)
        self.assertEqual(new.professor, self.prof)
        self.assertEqual(new.sessions.count(), 2)
        self.assertEqual(SessionOverride.objects.filter(session__schedule=new).count(), 2)
        # The imported schedule exports to the same sessions and changes.
        again = self._export(new)
        self.assertEqual((again['sessions'], again['date_changes']), (data['sessions'], data['date_changes']))
        # The office hours form that follows has the new schedule picked.
        self.assertEqual(self.client.get(response.url).context['form'].initial['schedule'], str(new.pk))

    def test_import_keeps_file_name_when_no_new_name(self):
        self._import(self._export())
        self.assertEqual(Schedule.objects.filter(professor=self.prof, name='Fall 2026 Office Hours').count(), 2)

    def test_import_lists_every_problem(self):
        data = self._export()
        data['sessions'][0]['end_time'] = '09:00'
        data['sessions'][1]['day_of_week'] = 'Someday'
        data['date_changes'] = [
            {'session': 1, 'original_date': '2027-05-03', 'start_time': '10:00', 'end_time': '11:00'},
            {'session': 1, 'original_date': 'tomorrow', 'start_time': '10:00', 'end_time': '11:00'},
        ]
        errors = self._upload(data).context['form'].errors['file']
        self.assertIn('Session 1: the end time must be after the start time.', errors)
        self.assertTrue(any(e.startswith('Session 2: "day_of_week" must be a day name') for e in errors))
        # Session 1 has problems, so changes to it can't be checked against it.
        self.assertTrue(any('Date change 1: session 1 is not listed' in e for e in errors))
        self.assertTrue(any('"tomorrow" is not a date' in e for e in errors))

    def test_import_rejects_date_changes_that_dont_fit_the_session(self):
        data = self._export()
        data['date_changes'] = [
            {'session': 1, 'original_date': '2026-11-24', 'start_time': '10:00', 'end_time': '11:00'},  # a Tuesday
            {'session': 1, 'original_date': '2027-05-03', 'start_time': '10:00', 'end_time': '11:00'},
            {'session': 7, 'original_date': '2026-11-23', 'start_time': '10:00', 'end_time': '11:00'},
        ]
        errors = self._upload(data).context['form'].errors['file']
        self.assertTrue(any('session 1 meets on Mondays, but 2026-11-24 is a Tuesday' in e for e in errors))
        self.assertTrue(any('2027-05-03 is outside the schedule' in e for e in errors))
        self.assertTrue(any('Date change 3: session 7 is not listed' in e for e in errors))

    def test_import_rejects_files_that_are_not_schedules(self):
        cases = [
            (b'not json at all', 'is not valid JSON'),
            (b'\xff\xfe\x00binary', 'is not a text file'),
            (json.dumps({'hello': 'world'}).encode(), "isn&#x27;t an office hours schedule file"),
            (json.dumps({'format': 'officequeue-schedule', 'version': 1}).encode(), 'format version 1'),
            (json.dumps({'format': 'officequeue-schedule', 'version': 2, 'schedule': {}, 'sessions': []}).encode(),
             'no weekly sessions'),
        ]
        for content, message in cases:
            self.assertContains(self._upload(content), message, msg_prefix=repr(content))
        self.assertEqual(Schedule.objects.count(), 2)

    # --- Import preview (step 2) ------------------------------------------

    def test_preview_shows_summary_and_saves_nothing_yet(self):
        before = Schedule.objects.count()
        self._upload(self._export(), name='Spring copy')
        self.assertEqual(Schedule.objects.count(), before)
        response = self.client.get(reverse('schedule-import-preview'))
        self.assertContains(response, 'Spring copy')
        self.assertContains(response, 'schedule.json')
        summary = response.context['summary']
        self.assertEqual([session['label'] for session in summary['sessions']],
                         ['Monday 10:00 AM – 11:00 AM', 'Wednesday 10:00 AM – 11:00 AM'])
        self.assertEqual((summary['cancelled_count'], summary['moved_count']), (1, 1))
        self.assertEqual(summary['meeting_count'], 13)  # 7 Mondays and 6 Wednesdays from 11/1 to 12/15
        self.assertContains(response, '1 cancelled, 1 moved or changed')

    def test_preview_cancel_saves_nothing(self):
        before = Schedule.objects.count()
        self._upload(self._export())
        response = self.client.post(reverse('schedule-import-preview'), {'cancel': ''})
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertEqual(Schedule.objects.count(), before)
        # The pending import is gone, so confirming now does nothing.
        response = self.client.post(reverse('schedule-import-preview'), {'confirm': ''})
        self.assertRedirects(response, reverse('schedule-import'))
        self.assertEqual(Schedule.objects.count(), before)

    def test_preview_without_upload_goes_back_to_import(self):
        self.assertRedirects(self.client.get(reverse('schedule-import-preview')), reverse('schedule-import'))

    # --- Help page and example file -----------------------------------------

    def test_help_page_and_example_file(self):
        response = self.client.get(reverse('schedule-help'))
        self.assertContains(response, 'Importing and exporting schedules')
        self.assertContains(response, reverse('schedule-example-json'))
        example = self.client.get(reverse('schedule-example-json'))
        self.assertIn('example-office-hours.json', example['Content-Disposition'])
        self.assertEqual(example.json()['format'], 'officequeue-schedule')

    def test_example_file_imports_cleanly(self):
        self._import(self.client.get(reverse('schedule-example-json')).json())
        imported = Schedule.objects.get(name='Example Office Hours')
        self.assertEqual(imported.sessions.count(), 2)
        self.assertEqual(SessionOverride.objects.filter(session__schedule=imported).count(), 2)

    # --- .ics export -----------------------------------------------------

    def test_export_ics_has_one_event_per_meeting(self):
        response = self.client.get(reverse('office-hours-export-ics', args=[self.office_hours.pk]))
        self.assertEqual(response['Content-Type'], 'text/calendar; charset=utf-8')
        self.assertIn('office-hours-ada-fall-2026-office-hours.ics', response['Content-Disposition'])
        text = response.content.decode()
        self.assertTrue(text.startswith('BEGIN:VCALENDAR\r\n'))
        # 13 meetings from 11/1 to 12/15, less the cancelled Monday.
        self.assertEqual(text.count('BEGIN:VEVENT'), 12)
        # 10:00 in New York on Nov 23 (EST, UTC-5) is 15:00 UTC; the moved Wednesday is at 2 PM.
        self.assertIn('DTSTART:20261123T150000Z', text)
        self.assertIn('DTSTART:20261125T190000Z', text)
        self.assertNotIn('DTSTART:20261130', text)
        self.assertIn('SUMMARY:Office hours: ada (CS 347-0001)', text)
        self.assertIn('LOCATION:ENGEO 2125', text)
        self.assertIn(r'LOCATION:Room 101\; "B"\, upstairs', text)
        self.assertTrue(all(len(line.encode()) <= 75 for line in text.split('\r\n')))

    def test_students_can_download_ics(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('office-hours-export-ics', args=[self.office_hours.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().count('BEGIN:VEVENT'), 12)


GOOGLE_ICS = """BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
CALSCALE:GREGORIAN
METHOD:PUBLISH
X-WR-CALNAME:Work
X-WR-TIMEZONE:America/New_York
BEGIN:VTIMEZONE
TZID:America/New_York
BEGIN:DAYLIGHT
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
TZNAME:EDT
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
TZNAME:EST
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270111T100000
DTEND;TZID=America/New_York:20270111T110000
RRULE:FREQ=WEEKLY;UNTIL=20270131T045959Z;BYDAY=MO,WE
EXDATE;TZID=America/New_York:20270118T100000
UID:oh-weekly@google.com
SUMMARY:Office Hours
LOCATION:ENGEO 2125
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270120T140000
DTEND;TZID=America/New_York:20270120T150000
RECURRENCE-ID;TZID=America/New_York:20270120T100000
UID:oh-weekly@google.com
SUMMARY:Office Hours (moved)
LOCATION:ENGEO 2125
END:VEVENT
BEGIN:VEVENT
DTSTART:20270115T190000Z
DTEND:20270115T200000Z
UID:extra@google.com
SUMMARY:Extra office hours before exam
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270112
DTEND;VALUE=DATE:20270113
UID:allday@google.com
SUMMARY:Office hours fair (all day)
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270113T153000
DTEND;TZID=America/New_York:20270113T163000
UID:dentist@google.com
SUMMARY:Dentist
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270114T100000
DTEND;TZID=America/New_York:20270114T110000
UID:cancelled@google.com
SUMMARY:Office hours
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR
""".replace('\n', '\r\n')


class IcsImportTests(TestCase):
    """Import from Google Calendar (.ics) into a new schedule, through the preview step."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        cls.prof_user.user_permissions.add(Permission.objects.get(codename='add_schedule'))
        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')

    def setUp(self):
        self.client.force_login(self.prof_user)

    def _post(self, content=GOOGLE_ICS, **fields):
        data = {'name': 'Spring 2027', 'start_date': '2027-01-10', 'end_date': '2027-01-31',
                'keyword': 'office hours'}
        data.update(fields)
        data['file'] = SimpleUploadedFile('work.ics', content.encode(), content_type='text/calendar')
        return self.client.post(reverse('schedule-import-ics'), data)

    def _confirm(self):
        return self.client.post(reverse('schedule-import-preview'), {'confirm': ''})

    def test_google_calendar_export_becomes_a_schedule(self):
        response = self._post()
        self.assertRedirects(response, reverse('schedule-import-preview'))
        preview = self.client.get(reverse('schedule-import-preview'))
        self.assertEqual([session['label'] for session in preview.context['summary']['sessions']],
                         ['Monday 10:00 AM – 11:00 AM', 'Wednesday 10:00 AM – 11:00 AM'])
        self.assertContains(preview, 'work.ics')
        self._confirm()

        schedule = Schedule.objects.get(name='Spring 2027')
        self.assertEqual(schedule.professor, self.prof)
        # From the first meeting (Mon Jan 11) to the last (Wed Jan 27).
        self.assertEqual((schedule.start_date, schedule.end_date),
                         (datetime.date(2027, 1, 11), datetime.date(2027, 1, 27)))
        self.assertEqual([(s.day_of_week, s.start_time, s.location) for s in schedule.sessions.all()], [
            (0, datetime.time(10), 'ENGEO 2125'), (2, datetime.time(10), 'ENGEO 2125')])
        # Jan 18 was skipped in Google (EXDATE); Jan 20 was moved to 2 PM (RECURRENCE-ID).
        changes = {(o.session.day_of_week, o.original_date): o
                   for o in SessionOverride.objects.filter(session__schedule=schedule)}
        self.assertEqual(set(changes), {(0, datetime.date(2027, 1, 18)), (2, datetime.date(2027, 1, 20))})
        self.assertTrue(changes[(0, datetime.date(2027, 1, 18))].is_cancelled)
        moved = changes[(2, datetime.date(2027, 1, 20))]
        self.assertEqual((moved.is_cancelled, moved.date, moved.start_time, moved.location),
                         (False, datetime.date(2027, 1, 20), datetime.time(14), ''))

    def test_preview_explains_what_was_left_out(self):
        self._post()
        preview = self.client.get(reverse('schedule-import-preview'))
        notes = preview.context['notes']
        self.assertIn('1 event(s) without "office hours" in the title', notes)  # the dentist
        self.assertIn('1 all-day event(s)', notes)
        self.assertIn('1 cancelled event(s)', notes)
        self.assertTrue(any(note.startswith('1 one-time event(s)') for note in notes))  # the extra hours
        self.assertContains(preview, 'Left out:')

    def test_without_keyword_one_time_events_are_still_left_out(self):
        self._post(keyword='')
        notes = self.client.get(reverse('schedule-import-preview')).context['notes']
        self.assertTrue(any(note.startswith('2 one-time event(s)') for note in notes))  # plus the dentist
        self._confirm()
        self.assertEqual(Schedule.objects.get(name='Spring 2027').sessions.count(), 2)

    def test_needs_an_event_that_repeats_in_the_range(self):
        # Only one Monday and the moved Wednesday fall in this range, so nothing repeats.
        response = self._post(start_date='2027-01-19', end_date='2027-01-26')
        self.assertContains(response, 'Only events that repeat at the same time each week')
        self.assertFalse(Schedule.objects.exists())

    def test_rejects_bad_input(self):
        cases = [
            ({'content': 'hello, not a calendar'}, "isn&#x27;t a calendar"),
            ({'keyword': 'yoga'}, 'have &quot;yoga&quot; in their title'),
            ({'start_date': '2027-02-01', 'end_date': '2027-01-01'}, 'end date must be on or after'),
            ({'start_date': '2027-01-01', 'end_date': '2029-01-01'}, 'a year or less'),
        ]
        for fields, message in cases:
            response = self._post(**fields)
            self.assertEqual(response.status_code, 200, fields)
            self.assertContains(response, message, msg_prefix=str(fields))
        self.assertFalse(Schedule.objects.exists())

    def test_students_cannot_import(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('schedule-import-ics')).status_code, 403)

    def test_page_links(self):
        self.assertContains(self.client.get(reverse('my-schedules')), reverse('schedule-import-ics'))
        self.assertContains(self.client.get(reverse('schedule-import')), reverse('schedule-import-ics'))
        self.assertContains(self.client.get(reverse('schedule-import-ics')), 'Import &amp; export')


class BusyTimeTests(TestCase):
    """Busy times on a schedule: editing them, overlap warnings, calendars and JSON import/export."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.today = timezone.localdate()
        cls.tomorrow = cls.today + datetime.timedelta(days=1)
        cls.session_day = cls.tomorrow.weekday()
        cls.other_day = (cls.session_day + 1) % 7

        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        cls.prof_user.user_permissions.add(*Permission.objects.filter(codename__in=[
            'add_schedule', 'change_schedule', 'can_manage_queue']))
        cls.course = Course.objects.create(course_name='Data Structures', course_number='CS 240', section='001',
                                           professor=cls.prof)
        cls.office_hours, cls.session = make_office_hours(
            cls.prof, cls.today, cls.today + datetime.timedelta(days=30), day=cls.session_day,
            courses=[cls.course])
        cls.schedule = cls.office_hours.schedule

        cls.other_user = User.objects.create_user('grace', 'grace@jmu.edu', 'pw')
        other = cls.other_user.profile
        other.role = UserAccounts.Role.PROFESSOR
        other.save()
        cls.other_course = Course.objects.create(course_name='Other', course_number='CS 101', section='001',
                                                 professor=other)
        cls.other_hours, _ = make_office_hours(other, cls.today, cls.today + datetime.timedelta(days=30))

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')

    def setUp(self):
        self.client.force_login(self.prof_user)

    def _busy(self, **fields):
        values = {'schedule': self.schedule, 'kind': BusyTime.Kind.CLASS, 'start_time': datetime.time(13),
                  'end_time': datetime.time(14)}
        values.update(fields)
        if 'date' not in values and 'day_of_week' not in values:
            values['day_of_week'] = self.other_day
        return BusyTime.objects.create(**values)

    def _save_schedule(self, busy=(), existing_busy=(), **overrides):
        """Post the schedule form with its one session unchanged, plus the given busy time rows."""
        data = FormTests._schedule_data(self, sessions=[], existing=[(self.session, False)], busy=busy,
                                        existing_busy=existing_busy, name='Fall',
                                        start_date=self.schedule.start_date.isoformat(),
                                        end_date=self.schedule.end_date.isoformat(), **overrides)
        return self.client.post(reverse('schedule-update', args=[self.schedule.pk]), data, follow=True)

    def _week(self, response):
        return [item for day in response.context['week_days'] for item in day['items']]

    def _calendar(self, office_hours=None, day=None):
        url = reverse('office-hours-calendar', args=[(office_hours or self.office_hours).pk])
        return self.client.get(f'{url}?week={(day or self.tomorrow):%Y-%m-%d}')

    # --- The model -------------------------------------------------------

    def test_weekly_and_one_time_dates(self):
        weekly = self._busy()
        once = self._busy(date=self.tomorrow, day_of_week=None)
        self.assertTrue(all(day.weekday() == self.other_day for day in weekly.dates()))
        self.assertTrue(4 <= len(weekly.dates()) <= 5)  # every week of a 31-day schedule
        self.assertEqual(once.dates(), [self.tomorrow])
        self.assertEqual(once.dates(self.today, self.today), [])
        self.assertTrue(once.happens_on(self.tomorrow))
        self.assertTrue(once.overlaps(datetime.time(13, 30), datetime.time(15)))
        self.assertFalse(once.overlaps(datetime.time(14), datetime.time(15)))  # back to back is fine

    def test_busy_time_is_weekly_or_once_not_both(self):
        busy = BusyTime(schedule=self.schedule, day_of_week=0, date=self.tomorrow,
                        start_time=datetime.time(13), end_time=datetime.time(14))
        with self.assertRaises(ValidationError):
            busy.full_clean()
        busy.day_of_week = busy.date = None
        with self.assertRaises(ValidationError):
            busy.full_clean()

    def test_label_shows_the_course_for_a_class(self):
        self.assertEqual(self._busy(course=self.course).get_label(), 'Class (CS 240-001)')
        self.assertEqual(self._busy(kind=BusyTime.Kind.UNAVAILABLE).get_label(), 'Unavailable')

    # --- Editing on the schedule form --------------------------------------

    def test_schedule_form_has_busy_times_section(self):
        response = self.client.get(reverse('schedule-update', args=[self.schedule.pk]))
        self.assertContains(response, 'Busy times')
        self.assertContains(response, 'data-add-row="busy"')
        self.assertContains(response, 'name="busy-__prefix__-kind"')
        # Only the professor's own courses can be picked for a class.
        courses = response.context['busy_formset'].empty_form.fields['course'].queryset
        self.assertEqual(list(courses), [self.course])

    def test_add_weekly_and_one_time_busy_times(self):
        response = self._save_schedule(busy=[
            {'kind': 'C', 'day_of_week': str(self.other_day), 'start_time': '13:00', 'end_time': '14:15',
             'course': self.course.pk},
            {'kind': 'U', 'date': (self.tomorrow + datetime.timedelta(days=7)).isoformat(),
             'start_time': '15:00', 'end_time': '16:00', 'note': 'Faculty meeting'},
        ])
        self.assertRedirects(response, reverse('my-schedules'))
        weekly, once = self.schedule.busy_times.order_by('date')
        self.assertEqual((weekly.day_of_week, weekly.course, weekly.end_time),
                         (self.other_day, self.course, datetime.time(14, 15)))
        self.assertEqual((once.kind, once.date, once.note),
                         (BusyTime.Kind.UNAVAILABLE, self.tomorrow + datetime.timedelta(days=7), 'Faculty meeting'))
        self.assertEqual(response.context['schedules'][0].busy_count, 2)

    def test_busy_time_validation_errors(self):
        outside = (self.schedule.end_date + datetime.timedelta(days=1)).isoformat()
        cases = [
            ({'start_time': '13:00', 'end_time': '14:00'}, 'day_of_week', 'Choose a day of the week, or a single date.'),
            ({'day_of_week': '1', 'date': self.tomorrow.isoformat(), 'start_time': '13:00', 'end_time': '14:00'},
             'date', 'Choose either a day of the week or a single date, not both.'),
            ({'date': outside, 'start_time': '13:00', 'end_time': '14:00'}, 'date', 'Date must fall within the schedule'),
            ({'day_of_week': '1', 'start_time': '14:00', 'end_time': '13:00'}, 'end_time',
             'End time must be after the start time.'),
            ({'day_of_week': '1', 'start_time': '13:00', 'end_time': '14:00', 'course': self.other_course.pk},
             'course', 'Select a valid choice.'),
        ]
        for row, field, message in cases:
            response = self._save_schedule(busy=[row])
            errors = response.context['busy_formset'].forms[0].errors.get(field, [])
            self.assertTrue(any(message in error for error in errors), (row, errors))
        self.assertFalse(BusyTime.objects.exists())

    def test_blank_busy_row_is_ignored_and_saved_rows_can_be_removed(self):
        busy = self._busy()
        response = self._save_schedule(existing_busy=[(busy, True)], busy=[{}])
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertFalse(BusyTime.objects.exists())

    def test_overlapping_office_hours_are_saved_with_a_warning(self):
        response = self._save_schedule(busy=[
            {'kind': 'C', 'day_of_week': str(self.session_day), 'start_time': '10:30', 'end_time': '11:30',
             'course': self.course.pk},
            {'kind': 'U', 'date': (self.tomorrow + datetime.timedelta(days=7)).isoformat(),
             'start_time': '09:00', 'end_time': '10:15'},
        ])
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertEqual(self.schedule.busy_times.count(), 2)
        warnings = [str(m) for m in response.context['messages'] if 'Heads up' in str(m)]
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any(f'Every {self.session} overlaps Class (CS 240-001)' in w for w in warnings))
        self.assertTrue(any('overlaps Unavailable' in w for w in warnings))

    def test_no_warning_for_a_cancelled_meeting(self):
        next_week = self.tomorrow + datetime.timedelta(days=7)
        SessionOverride.objects.create(session=self.session, original_date=next_week, date=next_week,
                                       start_time=datetime.time(10), end_time=datetime.time(11), is_cancelled=True)
        response = self._save_schedule(busy=[
            {'kind': 'U', 'date': next_week.isoformat(), 'start_time': '09:00', 'end_time': '12:00'}])
        self.assertNotContains(response, 'Heads up')

    def test_changing_one_date_onto_a_busy_time_warns(self):
        self._busy(kind=BusyTime.Kind.UNAVAILABLE, date=self.tomorrow, day_of_week=None)
        occurrence = SessionOccurrence(self.office_hours, self.session, self.tomorrow)
        response = self.client.post(occurrence.get_change_url(), {
            'date': self.tomorrow.isoformat(), 'start_time': '13:30', 'end_time': '14:30', 'location': ''},
            follow=True)
        self.assertContains(response, 'Saved the change')
        self.assertContains(response, 'overlaps Unavailable')
        # Cancelling that meeting doesn't warn.
        response = self.client.post(occurrence.get_change_url(), {
            'is_cancelled': 'on', 'date': self.tomorrow.isoformat(), 'start_time': '13:30',
            'end_time': '14:30', 'location': ''}, follow=True)
        self.assertNotContains(response, 'Heads up')

    # --- Calendars -------------------------------------------------------

    def test_students_see_busy_times_but_not_notes(self):
        self._busy(kind=BusyTime.Kind.CLASS, day_of_week=self.session_day, course=self.course,
                   note='Lecture in ISAT 136')
        self._busy(kind=BusyTime.Kind.UNAVAILABLE, date=self.tomorrow, day_of_week=None, note='Dentist')
        self.client.force_login(self.student_user)
        response = self._calendar()
        busy = [item['busy'] for item in self._week(response) if 'busy' in item]
        self.assertEqual(len(busy), 2)
        self.assertEqual(response.context['week_busy_count'], 2)
        self.assertContains(response, 'Busy: Class (CS 240-001)')
        self.assertContains(response, 'Busy: Unavailable')
        self.assertContains(response, 'calendar-block-busy-U')
        self.assertContains(response, 'Teaching a class')  # the key
        self.assertNotContains(response, 'Lecture in ISAT 136')
        self.assertNotContains(response, 'Dentist')

    def test_owner_sees_busy_notes(self):
        self._busy(kind=BusyTime.Kind.UNAVAILABLE, date=self.tomorrow, day_of_week=None, note='Dentist')
        self.assertContains(self._calendar(), 'Dentist')
        self.assertContains(self.client.get(reverse('my-calendar') + f'?week={self.tomorrow:%Y-%m-%d}'), 'Dentist')

    def test_busy_times_from_every_schedule_of_that_professor_show(self):
        # A class on a different schedule of the same professor still means they're busy.
        other_schedule = Schedule.objects.create(professor=self.prof, name='Teaching', start_date=self.today,
                                                 end_date=self.today + datetime.timedelta(days=30))
        self._busy(schedule=other_schedule, day_of_week=self.session_day)
        # Another professor's busy time doesn't.
        self._busy(schedule=self.other_hours.schedule, day_of_week=self.session_day)
        self.client.force_login(self.student_user)
        response = self._calendar()
        self.assertEqual(response.context['week_busy_count'], 1)

    def test_busy_times_and_meetings_are_in_time_order(self):
        self._busy(day_of_week=self.session_day, start_time=datetime.time(8), end_time=datetime.time(9))
        self._busy(day_of_week=self.session_day, start_time=datetime.time(15), end_time=datetime.time(16))
        response = self._calendar()
        day = next(day for day in response.context['week_days'] if day['date'] == self.tomorrow)
        self.assertEqual(['busy' if 'busy' in item else 'meeting' for item in day['items']],
                         ['busy', 'meeting', 'busy'])

    def test_professor_my_calendar_shows_busy_times_but_student_calendar_does_not(self):
        self._busy(day_of_week=self.session_day)
        week = f'?week={self.tomorrow:%Y-%m-%d}'
        self.assertEqual(self.client.get(reverse('my-calendar') + week).context['week_busy_count'], 1)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('my-calendar') + week).context['week_busy_count'], 0)

    def test_busy_week_is_not_shown_as_empty(self):
        self.office_hours.delete()
        self._busy(day_of_week=self.session_day)
        response = self.client.get(reverse('my-calendar') + f'?week={self.tomorrow:%Y-%m-%d}')
        self.assertNotContains(response, 'Nothing on the calendar this week.')

    # --- JSON export and import ----------------------------------------------

    def _export(self):
        return self.client.get(reverse('schedule-export-json', args=[self.schedule.pk])).json()

    def _upload(self, data):
        return self.client.post(reverse('schedule-import'), {
            'file': SimpleUploadedFile('schedule.json', json.dumps(data).encode(), content_type='application/json'),
            'name': 'Copy'})

    def test_export_includes_busy_times(self):
        self._busy(course=self.course, note='Lecture')
        self._busy(kind=BusyTime.Kind.UNAVAILABLE, date=self.tomorrow, day_of_week=None)
        busy = sorted(self._export()['busy_times'], key=lambda item: item['kind'])
        self.assertEqual(busy[0], {
            'kind': 'Class', 'day_of_week': ScheduleSession.Weekday(self.other_day).label, 'date': None,
            'start_time': '13:00', 'end_time': '14:00',
            'course': {'course_number': 'CS 240', 'section': '001'}, 'note': 'Lecture'})
        self.assertEqual((busy[1]['kind'], busy[1]['day_of_week'], busy[1]['date']),
                         ('Unavailable', None, self.tomorrow.isoformat()))

    def test_busy_times_round_trip_through_import(self):
        self._busy(course=self.course, note='Lecture')
        self._busy(kind=BusyTime.Kind.UNAVAILABLE, date=self.tomorrow, day_of_week=None)
        data = self._export()
        self.assertRedirects(self._upload(data), reverse('schedule-import-preview'))
        preview = self.client.get(reverse('schedule-import-preview'))
        self.assertEqual(len(preview.context['summary']['busy_times']), 2)
        self.assertContains(preview, 'Class (CS 240-001)')
        self.client.post(reverse('schedule-import-preview'), {'confirm': ''})
        copy = Schedule.objects.get(name='Copy')
        self.assertEqual(copy.busy_times.count(), 2)
        self.assertEqual(copy.busy_times.get(kind=BusyTime.Kind.CLASS).course, self.course)
        again = self.client.get(reverse('schedule-export-json', args=[copy.pk])).json()
        self.assertEqual(sorted(again['busy_times'], key=str), sorted(data['busy_times'], key=str))

    def test_import_checks_busy_times(self):
        data = self._export()
        data['busy_times'] = [
            {'kind': 'Nap', 'day_of_week': 'Monday', 'start_time': '13:00', 'end_time': '14:00'},
            {'kind': 'Class', 'day_of_week': 'Monday', 'date': self.tomorrow.isoformat(),
             'start_time': '13:00', 'end_time': '14:00'},
            {'kind': 'Class', 'day_of_week': 'Monday', 'start_time': '13:00', 'end_time': '14:00',
             'course': {'course_number': 'CS 101', 'section': '001'}},  # Grace's course, not Ada's
            {'kind': 'Unavailable', 'date': '2099-01-01', 'start_time': '13:00', 'end_time': '14:00'},
        ]
        errors = self._upload(data).context['form'].errors['file']
        self.assertTrue(any(e.startswith('Busy time 1: "kind" must be one of') for e in errors))
        self.assertTrue(any(e.startswith('Busy time 2: give either "day_of_week"') for e in errors))
        self.assertTrue(any("Busy time 3: you don't teach a course CS 101-001" in e for e in errors))
        self.assertTrue(any(e.startswith('Busy time 4: 2099-01-01 is outside the schedule') for e in errors))
        self.assertEqual(Schedule.objects.filter(name='Copy').count(), 0)

    def test_files_without_busy_times_still_import(self):
        data = self._export()
        del data['busy_times']
        self.assertRedirects(self._upload(data), reverse('schedule-import-preview'))

    def test_preview_notices_a_course_deleted_after_upload(self):
        self._busy(course=self.course)
        self._upload(self._export())
        self.course.delete()
        response = self.client.post(reverse('schedule-import-preview'), {'confirm': ''}, follow=True)
        self.assertRedirects(response, reverse('schedule-import'))
        self.assertContains(response, 'A course in this file was deleted')
        self.assertFalse(Schedule.objects.filter(name='Copy').exists())

    def test_example_file_has_busy_times(self):
        example = self.client.get(reverse('schedule-example-json')).json()
        self._upload(example)
        self.client.post(reverse('schedule-import-preview'), {'confirm': ''})
        imported = Schedule.objects.get(name='Copy')
        self.assertEqual(imported.busy_times.filter(kind=BusyTime.Kind.CLASS).count(), 2)
        self.assertEqual(imported.busy_times.filter(date__isnull=False).count(), 1)

    def test_admin_lists_busy_times(self):
        self._busy()
        admin = get_user_model().objects.create_superuser('boss', 'boss@jmu.edu', 'pw')
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/officeQueue/busytime/').status_code, 200)
        self.assertContains(self.client.get(f'/admin/officeQueue/schedule/{self.schedule.pk}/change/'),
                            'name="busy_times-0-kind"')


class ProfessorGroupTests(TestCase):
    """Professors get their permissions from the Professors group, which follows the profile role."""

    def _make(self, username, role):
        user = get_user_model().objects.create_user(username, f'{username}@jmu.edu', 'pw')
        profile = user.profile
        profile.role = role
        profile.save()
        return get_user_model().objects.get(pk=user.pk)  # fresh, so cached permissions are reloaded

    def test_group_exists_with_professor_permissions(self):
        from django.contrib.auth.models import Group
        from .professor_group import GROUP_NAME, codenames
        group = Group.objects.get(name=GROUP_NAME)
        self.assertEqual(set(group.permissions.values_list('codename', flat=True)), set(codenames()))

    def test_new_professor_can_do_professor_things(self):
        prof = self._make('ada', UserAccounts.Role.PROFESSOR)
        self.assertTrue(prof.groups.filter(name='Professors').exists())
        for perm in ('add_schedule', 'change_schedule', 'delete_schedule', 'add_officehours',
                     'change_officehours', 'delete_officehours', 'can_manage_queue'):
            self.assertTrue(prof.has_perm(f'officeQueue.{perm}'), perm)
        self.client.force_login(prof)
        home = self.client.get(reverse('index'))
        for name in ('schedule-create', 'office-hours-create', 'my-queue'):
            self.assertContains(home, reverse(name), msg_prefix=name)
        for name in ('schedule-create', 'office-hours-create', 'my-queue', 'schedule-import'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_student_gets_none_of_it(self):
        student = self._make('john', UserAccounts.Role.STUDENT)
        self.assertFalse(student.groups.exists())
        self.assertFalse(student.has_perm('officeQueue.add_schedule'))
        self.client.force_login(student)
        for name in ('schedule-create', 'office-hours-create', 'my-queue'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_changing_role_moves_user_in_and_out_of_the_group(self):
        user = self._make('pat', UserAccounts.Role.STUDENT)
        profile = user.profile
        profile.role = UserAccounts.Role.PROFESSOR
        profile.save()
        self.assertTrue(get_user_model().objects.get(pk=user.pk).has_perm('officeQueue.add_schedule'))
        profile.role = UserAccounts.Role.STUDENT
        profile.save()
        self.assertFalse(get_user_model().objects.get(pk=user.pk).has_perm('officeQueue.add_schedule'))

    def test_setting_role_in_admin_makes_a_working_professor(self):
        admin = get_user_model().objects.create_superuser('boss', 'boss@jmu.edu', 'pw')
        self.client.force_login(admin)
        self.client.post('/admin/auth/user/add/', {
            'username': 'newprof', 'password1': 'Zx9!long-pass-1', 'password2': 'Zx9!long-pass-1',
            'usable_password': 'true', '_save': 'Save'})
        new = get_user_model().objects.get(username='newprof')
        response = self.client.post(f'/admin/officeQueue/useraccounts/{new.profile.pk}/change/', {
            'user': new.pk, 'name': 'Dr New', 'email': '', 'role': 'P', 'university_id': '', 'major': '',
            'minor': '', 'class_year': '', 'canvas_account': '', '_save': 'Save'})
        self.assertIn(response.status_code, (200, 302))
        new = get_user_model().objects.get(pk=new.pk)
        self.assertEqual(new.profile.role, 'P', response.content.decode()[:0])
        self.assertTrue(new.has_perm('officeQueue.add_schedule'))
