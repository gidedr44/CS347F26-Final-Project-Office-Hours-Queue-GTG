import datetime

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (UserAccounts, Department, Course, Schedule, ScheduleSession, SessionOverride,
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
        office_hours=occurrence.office_hours, session=occurrence.session, session_date=occurrence.date,
        student=student, queue_position=position, **kwargs)


class IndexViewTests(TestCase):
    def test_index_page_renders(self):
        response = self.client.get('/officeQueue/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Office Hours Queue Home')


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
        self.assertEqual(len(response.context['schedules']), 2)
        self.assertNotContains(response, reverse('schedule-update', args=[self.office_hours.schedule.pk]))

        # Edit links show once the professor may change schedules.
        self.prof_user.user_permissions.add(Permission.objects.get(codename='change_schedule'))
        response = self.client.get(reverse('my-office-hours'))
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

    def _schedule_data(self, sessions=(('0', '13:00', '14:00', ''),), existing=(), **overrides):
        """POST data for the schedule form and its inline weekly sessions.

        `existing` are (session, delete) pairs for sessions already saved; `sessions` are new rows
        of (day, start, end, location).
        """
        data = {
            'name': 'Spring 2027',
            'start_date': self.today.isoformat(),
            'end_date': (self.today + datetime.timedelta(days=100)).isoformat(),
            'sessions-TOTAL_FORMS': str(len(existing) + len(sessions)),
            'sessions-INITIAL_FORMS': str(len(existing)),
            'sessions-MIN_NUM_FORMS': '1', 'sessions-MAX_NUM_FORMS': '1000',
        }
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
        self.client.force_login(self.other_prof_user)  # lacks add_schedule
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
        self.assertRedirects(response, reverse('my-office-hours'))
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
        self.assertContains(response, 'id="add-session"')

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
        self.assertRedirects(response, reverse('my-office-hours'))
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
        self.assertRedirects(response, reverse('my-office-hours'))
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
        self.client.force_login(self.other_prof_user)  # has change/delete but not add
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
