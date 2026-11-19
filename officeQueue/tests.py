import datetime
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import (UserAccounts, Department, Course, OfficeHourSchedule, BlockSeries, CalendarBlock,
                     OfficeHourQueue)


class IndexViewTests(TestCase):
    def test_index_page_renders(self):
        response = self.client.get(reverse('index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Office Hours Queue Home')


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
        today = datetime.date.today()
        schedule = OfficeHourSchedule.objects.create(
            professor=cls.prof, schedule_name='Fall 2026 Office Hours',
            start_date=today, end_date=today + datetime.timedelta(days=90))
        cls.block = CalendarBlock.objects.create(
            schedule=schedule, course=cls.course, block_date=today + datetime.timedelta(days=1),
            start_time=datetime.time(10), end_time=datetime.time(11), description='CS 240 Office Hours')
        OfficeHourQueue.objects.create(
            block=cls.block, student=cls.student, question='Question about binary search trees',
            queue_position=1)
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

    def test_professor_profile_shows_courses_and_upcoming_hours(self):
        response = self.client.get(self.prof.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'CS 240')
        self.assertContains(response, self.block.get_absolute_url())

    def test_student_profile_shows_reservations(self):
        response = self.client.get(self.student.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Upcoming reservations')
        self.assertContains(response, self.block.get_absolute_url())

    def test_course_list_and_detail(self):
        response = self.client.get(reverse('courses'))
        self.assertContains(response, self.course.get_absolute_url())
        response = self.client.get(self.course.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Data Structures and Algorithms')
        self.assertContains(response, self.block.get_absolute_url())

    def test_block_detail_shows_queue(self):
        response = self.client.get(self.block.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ada Lovelace')
        self.assertContains(response, 'John Smith')
        self.assertContains(response, 'Question about binary search trees')

    def test_missing_records_return_404(self):
        for name in ('account-detail', 'course-detail', 'block-detail'):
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
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        cls.block = cls._make_block(cls.prof, tomorrow)
        other_block = cls._make_block(other_prof, tomorrow)
        past_block = cls._make_block(cls.prof, datetime.date.today() - datetime.timedelta(days=7))

        OfficeHourQueue.objects.create(block=cls.block, student=cls.student_user.profile,
                                       question='Recursion question', queue_position=1)
        OfficeHourQueue.objects.create(block=other_block, student=cls.other_user.profile,
                                       question='Other professor question', queue_position=1)
        OfficeHourQueue.objects.create(block=past_block, student=cls.student_user.profile,
                                       question='Old question', queue_position=1)
        OfficeHourQueue.objects.create(block=cls.block, student=cls.other_user.profile,
                                       question='Already helped', queue_position=2,
                                       status=OfficeHourQueue.Status.COMPLETED)

        cls.prof_user.user_permissions.add(Permission.objects.get(codename='can_manage_queue'))

    @staticmethod
    def _make_block(professor, date):
        schedule = OfficeHourSchedule.objects.create(
            professor=professor, schedule_name='Fall', start_date=date, end_date=date)
        return CalendarBlock.objects.create(
            schedule=schedule, block_date=date, start_time=datetime.time(10), end_time=datetime.time(11))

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

    def test_my_reservations_requires_login(self):
        response = self.client.get(reverse('my-reservations'))
        self.assertRedirects(response, '/accounts/login/?next=' + reverse('my-reservations'),
                             fetch_redirect_response=False)

    def test_my_reservations_lists_only_own_upcoming_entries(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-reservations'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.block.get_absolute_url())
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
        self.assertNotContains(response, 'Other professor question')
        self.assertNotContains(response, 'Old question')
        self.assertNotContains(response, 'Already helped')

    def test_sidebar_links_depend_on_login_and_permission(self):
        response = self.client.get(reverse('index'))
        self.assertNotContains(response, 'My reservations')

        self.client.force_login(self.student_user)
        response = self.client.get(reverse('index'))
        self.assertContains(response, 'My reservations')
        self.assertContains(response, self.student_user.profile.get_absolute_url())
        self.assertNotContains(response, 'Live queue')

        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('index'))
        self.assertContains(response, 'Live queue')

    def test_sidebar_swaps_student_browsing_links_for_my_office_hours_for_professors(self):
        student_links = [reverse('professors'), reverse('courses')]
        response = self.client.get(reverse('index'))  # anonymous visitors can still browse
        for url in student_links:
            self.assertContains(response, f'href="{url}"')
        self.assertNotContains(response, reverse('my-blocks'))

        self.client.force_login(self.student_user)
        response = self.client.get(reverse('index'))
        for url in student_links:
            self.assertContains(response, f'href="{url}"')
        self.assertNotContains(response, reverse('my-blocks'))

        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('index'))
        for url in student_links:
            self.assertNotContains(response, f'href="{url}"')
        self.assertContains(response, f'href="{reverse("my-blocks")}"')

    def test_my_blocks_requires_a_professor(self):
        url = reverse('my-blocks')
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_my_blocks_lists_only_own_upcoming_blocks_with_queue_counts(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-blocks'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/my_blocks.html')
        blocks = list(response.context['calendar_blocks'])
        self.assertEqual(blocks, [self.block])  # not the past block or the other professor's
        self.assertEqual(blocks[0].active_count, 1)  # the completed entry isn't counted

    def test_my_blocks_filters_by_course(self):
        course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                       professor=self.prof)
        course_block = CalendarBlock.objects.create(
            schedule=self.block.schedule, course=course, block_date=self.block.block_date,
            start_time=datetime.time(14), end_time=datetime.time(15))
        self.client.force_login(self.prof_user)
        url = reverse('my-blocks')

        response = self.client.get(url)
        self.assertContains(response, 'CS 327-001: Algorithms')  # the professor's courses are options
        self.assertEqual(list(response.context['calendar_blocks']), [self.block, course_block])

        response = self.client.get(url, {'course': course.pk})
        self.assertEqual(list(response.context['calendar_blocks']), [course_block])
        self.assertContains(response, 'Clear')

        response = self.client.get(url, {'course': 'none'})
        self.assertEqual(list(response.context['calendar_blocks']), [self.block])

        # Another professor's course isn't a valid choice, so nothing is filtered out.
        other_course = Course.objects.create(course_name='Other', course_number='CS 101', section='001',
                                             professor=UserAccounts.objects.get(name='Grace Hopper'))
        response = self.client.get(url, {'course': other_course.pk})
        self.assertIn('course', response.context['filter_form'].errors)
        self.assertEqual(len(response.context['calendar_blocks']), 2)

    def test_my_blocks_pagination_keeps_course_filter(self):
        course = Course.objects.create(course_name='Algorithms', course_number='CS 327', section='001',
                                       professor=self.prof)
        CalendarBlock.objects.bulk_create(CalendarBlock(
            schedule=self.block.schedule, course=course, block_date=self.block.block_date,
            start_time=datetime.time(10), end_time=datetime.time(11)) for _ in range(21))
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-blocks'), {'course': course.pk})
        self.assertContains(response, f'href="?course={course.pk}&amp;page=2"')
        response = self.client.get(reverse('my-blocks'), {'course': course.pk, 'page': 2})
        self.assertEqual(len(response.context['calendar_blocks']), 1)


class FormTests(TestCase):
    """Join queue, update queue status, and calendar block create/update/delete."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.today = datetime.date.today()
        cls.tomorrow = cls.today + datetime.timedelta(days=1)

        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        for codename in ('can_manage_queue', 'add_calendarblock', 'change_calendarblock',
                         'delete_calendarblock', 'add_officehourschedule'):
            cls.prof_user.user_permissions.add(Permission.objects.get(codename=codename))

        cls.other_prof_user = User.objects.create_user('grace', 'grace@jmu.edu', 'pw')
        other_prof = cls.other_prof_user.profile
        other_prof.role = UserAccounts.Role.PROFESSOR
        other_prof.save()
        cls.other_prof_user.user_permissions.add(*Permission.objects.filter(
            codename__in=['can_manage_queue', 'change_calendarblock', 'delete_calendarblock']))

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')
        cls.student = cls.student_user.profile

        cls.schedule = OfficeHourSchedule.objects.create(
            professor=cls.prof, schedule_name='Fall', start_date=cls.today,
            end_date=cls.today + datetime.timedelta(days=30))
        cls.other_schedule = OfficeHourSchedule.objects.create(
            professor=other_prof, schedule_name='Other', start_date=cls.today,
            end_date=cls.today + datetime.timedelta(days=30))
        cls.course = Course.objects.create(
            course_name='Data Structures', course_number='CS 240', section='001', professor=cls.prof)
        cls.block = CalendarBlock.objects.create(
            schedule=cls.schedule, course=cls.course, block_date=cls.tomorrow,
            start_time=datetime.time(10), end_time=datetime.time(11))

    def _block_data(self, **overrides):
        data = {
            'schedule': self.schedule.pk, 'course': self.course.pk,
            'block_type': CalendarBlock.BlockType.OFFICE_HOURS,
            'block_date': self.tomorrow.isoformat(), 'start_time': '13:00', 'end_time': '14:00',
            'description': 'King 248',
        }
        data.update(overrides)
        return data

    def _weekly_data(self, **overrides):
        """POST data for the add office hours form, which repeats on chosen weekdays."""
        data = self._block_data(days_of_week=['0', '2'])  # Mondays and Wednesdays
        del data['block_date']
        data.update(overrides)
        return data

    # --- Join queue ------------------------------------------------------

    def test_join_queue_requires_login(self):
        url = reverse('join-queue', args=[self.block.pk])
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)

    def test_join_queue_get_renders_form(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('join-queue', args=[self.block.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/join_queue.html')
        self.assertContains(response, 'csrfmiddlewaretoken')

    def test_join_queue_adds_student_to_end_of_queue(self):
        other = get_user_model().objects.create_user('mary', 'mary@jmu.edu', 'pw').profile
        OfficeHourQueue.objects.create(block=self.block, student=other, queue_position=1)

        self.client.force_login(self.student_user)
        response = self.client.post(reverse('join-queue', args=[self.block.pk]),
                                    {'question': '  Help with heaps  '})
        self.assertRedirects(response, reverse('my-reservations'))
        entry = OfficeHourQueue.objects.get(block=self.block, student=self.student)
        self.assertEqual(entry.queue_position, 2)
        self.assertEqual(entry.question, 'Help with heaps')

    def test_join_queue_twice_shows_error(self):
        OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.student_user)
        response = self.client.post(reverse('join-queue', args=[self.block.pk]), {'question': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already in the queue')
        self.assertEqual(OfficeHourQueue.objects.filter(student=self.student).count(), 1)

    def test_join_queue_rejects_past_blocks_and_professors(self):
        past = CalendarBlock.objects.create(
            schedule=self.schedule, block_date=self.today - datetime.timedelta(days=1),
            start_time=datetime.time(10), end_time=datetime.time(11))
        self.client.force_login(self.student_user)
        response = self.client.post(reverse('join-queue', args=[past.pk]), {})
        self.assertContains(response, 'already happened')

        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('join-queue', args=[self.block.pk]), {})
        self.assertContains(response, 'Only students')
        self.assertFalse(OfficeHourQueue.objects.exists())

    # --- Update queue entry ----------------------------------------------

    def test_update_queue_entry_forbidden_without_permission(self):
        entry = OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('queue-entry-update', args=[entry.pk]))
        self.assertEqual(response.status_code, 403)

    def test_update_queue_entry_404_for_other_professors_queue(self):
        entry = OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.other_prof_user)
        response = self.client.get(reverse('queue-entry-update', args=[entry.pk]))
        self.assertEqual(response.status_code, 404)

    def test_update_queue_entry_changes_status(self):
        entry = OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('my-queue'))
        self.assertContains(response, reverse('queue-entry-update', args=[entry.pk]))

        response = self.client.post(reverse('queue-entry-update', args=[entry.pk]),
                                    {'status': OfficeHourQueue.Status.COMPLETED})
        self.assertRedirects(response, reverse('my-queue'))
        entry.refresh_from_db()
        self.assertEqual(entry.status, OfficeHourQueue.Status.COMPLETED)

    def test_update_queue_entry_rejects_invalid_status(self):
        entry = OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('queue-entry-update', args=[entry.pk]), {'status': 'Z'})
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context['form'], 'status',
                             'Select a valid choice. Z is not one of the available choices.')

    # --- Schedule create -------------------------------------------------

    def _schedule_data(self, **overrides):
        data = {
            'schedule_name': 'Spring 2027',
            'start_date': self.today.isoformat(),
            'end_date': (self.today + datetime.timedelta(days=100)).isoformat(),
        }
        data.update(overrides)
        return data

    def test_schedule_create_requires_permission(self):
        url = reverse('schedule-create')
        response = self.client.get(url)
        self.assertRedirects(response, '/accounts/login/?next=' + url, fetch_redirect_response=False)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.other_prof_user)  # lacks add_officehourschedule
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_schedule_create_saves_for_logged_in_professor(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('schedule-create'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/officehourschedule_form.html')
        self.assertContains(response, 'csrfmiddlewaretoken')

        response = self.client.post(reverse('schedule-create'), self._schedule_data())
        schedule = OfficeHourSchedule.objects.get(schedule_name='Spring 2027')
        self.assertEqual(schedule.professor, self.prof)
        self.assertRedirects(response, f"{reverse('block-create')}?schedule={schedule.pk}")

        # The block form then has the new schedule preselected.
        response = self.client.get(response.url)
        self.assertEqual(response.context['form'].initial['schedule'], str(schedule.pk))

    def test_schedule_form_validation_errors(self):
        self.client.force_login(self.prof_user)
        yesterday = (self.today - datetime.timedelta(days=1)).isoformat()
        cases = {
            'end_date': [
                ({'start_date': self.tomorrow.isoformat(), 'end_date': self.today.isoformat()},
                 'End date must be on or after the start date.'),
                ({'start_date': yesterday, 'end_date': yesterday},
                 'Invalid date - the schedule cannot end in the past.'),
            ],
        }
        for field, field_cases in cases.items():
            for overrides, message in field_cases:
                response = self.client.post(reverse('schedule-create'), self._schedule_data(**overrides))
                self.assertFormError(response.context['form'], field, message)
        self.assertFalse(OfficeHourSchedule.objects.filter(schedule_name='Spring 2027').exists())

    def test_block_form_links_to_schedule_create_when_no_schedules(self):
        self.schedule.delete()
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-create'))
        self.assertContains(response, "You don't have any office hours schedules yet.")
        self.assertContains(response, reverse('schedule-create'))

    # --- Calendar block CRUD ---------------------------------------------

    def test_block_create_requires_permission(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('block-create')).status_code, 403)
        self.client.force_login(self.other_prof_user)  # has change/delete but not add
        self.assertEqual(self.client.get(reverse('block-create')).status_code, 403)

    def test_block_create_form_only_offers_own_schedules(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-create'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'officeQueue/calendarblock_form.html')
        self.assertEqual(list(response.context['form'].fields['schedule'].queryset), [self.schedule])
        self.assertEqual(response.context['form'].initial['block_type'], CalendarBlock.BlockType.OFFICE_HOURS)

        response = self.client.post(reverse('block-create'),
                                    self._weekly_data(schedule=self.other_schedule.pk))
        self.assertEqual(response.status_code, 200)
        self.assertIn('schedule', response.context['form'].errors)

    def test_block_create_form_offers_weekday_checkboxes_not_a_date(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-create'))
        self.assertNotIn('block_date', response.context['form'].fields)
        self.assertContains(response, 'type="checkbox" name="days_of_week" value="0"')
        self.assertContains(response, 'Wednesday')

    def test_block_create_adds_a_block_on_each_chosen_weekday_in_schedule(self):
        # Start the schedule in the past so only today onward gets blocks.
        self.schedule.start_date = self.today - datetime.timedelta(days=14)
        self.schedule.save()
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('block-create'), self._weekly_data(), follow=True)
        self.assertRedirects(response, self.prof.get_absolute_url())

        expected = [self.today + datetime.timedelta(days=n) for n in range(31)
                    if (self.today + datetime.timedelta(days=n)).weekday() in (0, 2)]
        new_blocks = CalendarBlock.objects.filter(description='King 248')
        self.assertEqual([b.block_date for b in new_blocks], expected)
        self.assertTrue(all(b.schedule == self.schedule and b.course == self.course
                            and b.start_time == datetime.time(13) and b.end_time == datetime.time(14)
                            for b in new_blocks))
        self.assertContains(response, f'Added {len(expected)} blocks to Fall.')

    def test_block_create_errors_when_no_chosen_day_falls_in_schedule(self):
        # A one-day schedule (tomorrow) can't hold blocks on any other weekday.
        self.schedule.start_date = self.schedule.end_date = self.tomorrow
        self.schedule.save()
        other_day = str((self.tomorrow.weekday() + 1) % 7)
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('block-create'), self._weekly_data(days_of_week=[other_day]))
        self.assertFormError(response.context['form'], 'days_of_week',
                             'None of the selected days fall on an upcoming date in this schedule.')

        response = self.client.post(reverse('block-create'), self._weekly_data(days_of_week=[]))
        self.assertFormError(response.context['form'], 'days_of_week', 'This field is required.')
        self.assertFalse(CalendarBlock.objects.filter(description='King 248').exists())

    def test_block_create_rejects_end_time_before_start(self):
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('block-create'),
                                    self._weekly_data(start_time='14:00', end_time='13:00'))
        self.assertFormError(response.context['form'], 'end_time', 'End time must be after the start time.')
        self.assertFalse(CalendarBlock.objects.filter(description='King 248').exists())

    def test_block_update_validation_errors(self):
        self.client.force_login(self.prof_user)
        url = reverse('block-update', args=[self.block.pk])
        cases = {
            'end_time': ({'start_time': '14:00', 'end_time': '13:00'}, 'End time must be after the start time.'),
            'block_date': ({'block_date': (self.today - datetime.timedelta(days=1)).isoformat()},
                           'Invalid date - office hours cannot be in the past.'),
        }
        for field, (overrides, message) in cases.items():
            response = self.client.post(url, self._block_data(**overrides))
            self.assertFormError(response.context['form'], field, message)

        outside = (self.schedule.end_date + datetime.timedelta(days=1)).isoformat()
        response = self.client.post(url, self._block_data(block_date=outside))
        self.assertIn('within the schedule', response.context['form'].errors['block_date'][0])
        self.assertFalse(CalendarBlock.objects.filter(description='King 248').exists())

    def test_block_update_changes_record(self):
        self.client.force_login(self.prof_user)
        response = self.client.get(self.block.get_absolute_url())
        self.assertContains(response, reverse('block-update', args=[self.block.pk]))

        response = self.client.post(reverse('block-update', args=[self.block.pk]),
                                    self._block_data(description='Moved to King 250'))
        self.assertRedirects(response, self.block.get_absolute_url())
        self.block.refresh_from_db()
        self.assertEqual(self.block.description, 'Moved to King 250')
        self.assertEqual(self.block.start_time, datetime.time(13))

    def test_block_update_and_delete_404_for_other_professor(self):
        self.client.force_login(self.other_prof_user)
        response = self.client.get(self.block.get_absolute_url())
        self.assertNotContains(response, reverse('block-update', args=[self.block.pk]))
        for name in ('block-update', 'block-delete'):
            self.assertEqual(self.client.get(reverse(name, args=[self.block.pk])).status_code, 404, name)
        self.client.post(reverse('block-delete', args=[self.block.pk]))
        self.assertTrue(CalendarBlock.objects.filter(pk=self.block.pk).exists())

    def test_block_delete_confirms_then_removes_block(self):
        OfficeHourQueue.objects.create(block=self.block, student=self.student, queue_position=1)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-delete', args=[self.block.pk]))
        self.assertContains(response, 'Are you sure')
        self.assertContains(response, str(self.student))

        response = self.client.post(reverse('block-delete', args=[self.block.pk]))
        self.assertRedirects(response, self.prof.get_absolute_url())
        self.assertFalse(CalendarBlock.objects.filter(pk=self.block.pk).exists())
        self.assertFalse(OfficeHourQueue.objects.exists())

    def test_block_detail_join_button_only_for_upcoming_office_hours(self):
        join_url = reverse('join-queue', args=[self.block.pk])
        self.assertContains(self.client.get(self.block.get_absolute_url()), join_url)
        self.client.force_login(self.prof_user)
        self.assertNotContains(self.client.get(self.block.get_absolute_url()), join_url)

    # --- Weekly series ---------------------------------------------------

    def _make_series(self):
        """A Wednesday series with blocks tomorrow, in a week, and in two weeks."""
        series = BlockSeries.objects.create(schedule=self.schedule, days_of_week='2')
        blocks = [CalendarBlock.objects.create(
            schedule=self.schedule, series=series, course=self.course, description='King 248',
            block_date=self.tomorrow + datetime.timedelta(weeks=n),
            start_time=datetime.time(13), end_time=datetime.time(14)) for n in range(3)]
        return series, blocks

    def _series_edit_data(self, block, **overrides):
        data = self._block_data(block_date=block.block_date.isoformat(), apply_to='following')
        data.update(overrides)
        return data

    def test_block_create_links_new_blocks_in_a_series(self):
        self.client.force_login(self.prof_user)
        self.client.post(reverse('block-create'), self._weekly_data(days_of_week=['2', '0']))
        series = BlockSeries.objects.get()
        self.assertEqual(series.days_of_week, '0,2')
        self.assertEqual(series.schedule, self.schedule)
        self.assertEqual(set(CalendarBlock.objects.filter(description='King 248')), set(series.blocks.all()))

        response = self.client.get(series.blocks.first().get_absolute_url())
        self.assertContains(response, 'Weekly on Monday, Wednesday')

    def test_block_update_form_only_offers_series_choice_for_series_blocks(self):
        _, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-update', args=[blocks[0].pk]))
        self.assertIn('apply_to', response.context['form'].fields)
        self.assertContains(response, 'This and all following blocks in the series')
        response = self.client.get(reverse('block-update', args=[self.block.pk]))
        self.assertNotIn('apply_to', response.context['form'].fields)

    def test_block_update_this_block_only_leaves_rest_of_series(self):
        _, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        self.client.post(reverse('block-update', args=[blocks[1].pk]),
                         self._series_edit_data(blocks[1], apply_to='this', start_time='15:00', end_time='16:00'))
        times = [b.start_time for b in CalendarBlock.objects.filter(pk__in=[b.pk for b in blocks])]
        self.assertEqual(times, [datetime.time(13), datetime.time(15), datetime.time(13)])

    def test_block_update_following_changes_this_and_later_blocks(self):
        _, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        response = self.client.post(
            reverse('block-update', args=[blocks[1].pk]),
            self._series_edit_data(blocks[1], start_time='15:00', end_time='16:00', description='King 250'),
            follow=True)
        self.assertRedirects(response, blocks[1].get_absolute_url())
        self.assertContains(response, 'Updated 2 blocks in this series.')
        updated = list(CalendarBlock.objects.filter(pk__in=[b.pk for b in blocks]))
        self.assertEqual([(b.start_time, b.description) for b in updated], [
            (datetime.time(13), 'King 248'),
            (datetime.time(15), 'King 250'),
            (datetime.time(15), 'King 250'),
        ])
        # Dates stay on their own weeks.
        self.assertEqual([b.block_date for b in updated], [b.block_date for b in blocks])

    def test_block_update_following_rejects_date_change(self):
        _, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        new_date = (blocks[0].block_date + datetime.timedelta(days=1)).isoformat()
        response = self.client.post(reverse('block-update', args=[blocks[0].pk]),
                                    self._series_edit_data(blocks[0], block_date=new_date))
        self.assertFormError(response.context['form'], 'apply_to',
                             'To change the date or schedule, choose "Only this block".')
        blocks[0].refresh_from_db()
        self.assertEqual(blocks[0].block_date, self.tomorrow)

    def test_block_delete_offers_series_choice_and_counts_following(self):
        _, blocks = self._make_series()
        OfficeHourQueue.objects.create(block=blocks[2], student=self.student, queue_position=1)
        self.client.force_login(self.prof_user)
        response = self.client.get(reverse('block-delete', args=[blocks[1].pk]))
        self.assertIn('apply_to', response.context['form'].fields)
        self.assertContains(response, 'removes 2 blocks')
        self.assertContains(response, '1 queue entry')

    def test_block_delete_this_block_only_keeps_rest_of_series(self):
        series, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        self.client.post(reverse('block-delete', args=[blocks[1].pk]), {'apply_to': 'this'})
        self.assertEqual(list(series.blocks.all()), [blocks[0], blocks[2]])

    def test_block_delete_following_removes_later_blocks_and_empty_series(self):
        series, blocks = self._make_series()
        self.client.force_login(self.prof_user)
        response = self.client.post(reverse('block-delete', args=[blocks[1].pk]),
                                    {'apply_to': 'following'}, follow=True)
        self.assertRedirects(response, self.prof.get_absolute_url())
        self.assertContains(response, 'Deleted 2 blocks from this series.')
        self.assertEqual(list(series.blocks.all()), [blocks[0]])

        self.client.post(reverse('block-delete', args=[blocks[0].pk]), {'apply_to': 'following'})
        self.assertFalse(BlockSeries.objects.filter(pk=series.pk).exists())


class ScheduleImportExportTests(TestCase):
    """My schedules list, weekly calendar, JSON export/import (claim I60) and .ics export."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        # A Monday, so the week grid (Sunday to Saturday) is easy to reason about.
        cls.monday = datetime.date(2026, 11, 23)

        cls.prof_user = User.objects.create_user('ada', 'ada@jmu.edu', 'pw')
        cls.prof = cls.prof_user.profile
        cls.prof.role = UserAccounts.Role.PROFESSOR
        cls.prof.save()
        cls.prof_user.user_permissions.add(*Permission.objects.filter(
            codename__in=['add_officehourschedule', 'add_calendarblock']))

        cls.other_user = User.objects.create_user('grace', 'grace@jmu.edu', 'pw')
        other = cls.other_user.profile
        other.role = UserAccounts.Role.PROFESSOR
        other.save()
        cls.other_user.user_permissions.add(Permission.objects.get(codename='add_officehourschedule'))
        cls.other_schedule = OfficeHourSchedule.objects.create(
            professor=other, schedule_name='Grace Fall', start_date=cls.monday, end_date=cls.monday)

        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')

        cls.course = Course.objects.create(
            course_name='Applied Software Engineering', course_number='CS 347', section='0001',
            professor=cls.prof)
        cls.schedule = OfficeHourSchedule.objects.create(
            professor=cls.prof, schedule_name='Fall 2026 Office Hours',
            start_date=datetime.date(2026, 11, 1), end_date=datetime.date(2026, 12, 15))
        series = BlockSeries.objects.create(schedule=cls.schedule, days_of_week='0,2')
        for offset in (0, 2, 7, 9):  # Mon/Wed for two weeks
            CalendarBlock.objects.create(
                schedule=cls.schedule, series=series, course=cls.course,
                block_date=cls.monday + datetime.timedelta(days=offset),
                start_time=datetime.time(10), end_time=datetime.time(11), description='ENGEO 2125')
        CalendarBlock.objects.create(
            schedule=cls.schedule, block_date=cls.monday + datetime.timedelta(days=4),
            start_time=datetime.time(14), end_time=datetime.time(15),
            block_type=CalendarBlock.BlockType.UNAVAILABLE, description='Faculty meeting; room 101, "B"')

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

    # --- Access ----------------------------------------------------------

    def test_pages_redirect_anonymous_to_login(self):
        self.client.logout()
        for url in (reverse('my-schedules'), reverse('schedule-import'),
                    reverse('schedule-calendar', args=[self.schedule.pk]),
                    reverse('schedule-export-json', args=[self.schedule.pk]),
                    reverse('schedule-export-ics', args=[self.schedule.pk]),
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

    # --- Who sees what on the calendar -------------------------------------

    def _calendar(self, week='2026-11-25'):
        return self.client.get(reverse('schedule-calendar', args=[self.schedule.pk]) + f'?week={week}')

    def test_owner_sees_every_block_and_edit_buttons(self):
        response = self._calendar()
        self.assertTrue(response.context['can_edit'])
        self.assertEqual(response.context['week_block_count'], 3)
        self.assertContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertContains(response, 'Add office hours')

    def test_student_sees_availability_read_only(self):
        CalendarBlock.objects.create(
            schedule=self.schedule, block_date=self.monday + datetime.timedelta(days=1),
            start_time=datetime.time(9), end_time=datetime.time(10), course=self.course,
            block_type=CalendarBlock.BlockType.CLASS, description='Lecture in ISAT 136')
        self.client.force_login(self.student_user)
        response = self._calendar()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_edit'])
        # Office hours, the class and the unavailable time all show...
        self.assertEqual(response.context['week_block_count'], 4)
        self.assertContains(response, 'Lecture in ISAT 136')
        self.assertContains(response, 'calendar-block-U')
        # ...but not why the professor is unavailable.
        self.assertNotContains(response, 'Faculty meeting')
        self.assertNotContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertNotContains(response, '?schedule=')  # no "Add office hours" button
        self.assertContains(response, reverse('schedule-export-ics', args=[self.schedule.pk]))

    def test_other_professor_sees_calendar_read_only(self):
        self.client.force_login(self.other_user)
        response = self._calendar()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_edit'])
        self.assertEqual(response.context['week_block_count'], 3)
        self.assertNotContains(response, 'Faculty meeting')

    def test_student_reservations_are_highlighted(self):
        monday_block, wednesday_block = self.schedule.blocks.filter(
            block_date__in=[self.monday, self.monday + datetime.timedelta(days=2)]).order_by('block_date')
        student = self.student_user.profile
        OfficeHourQueue.objects.create(block=monday_block, student=student, queue_position=2)
        OfficeHourQueue.objects.create(block=wednesday_block, student=student, queue_position=1,
                                       status=OfficeHourQueue.Status.CANCELLED)
        self.client.force_login(self.student_user)
        response = self._calendar()
        blocks = {b.pk: b for day in response.context['week_days'] for b in day['blocks']}
        self.assertEqual(blocks[monday_block.pk].my_entry.queue_position, 2)
        self.assertIsNone(blocks[wednesday_block.pk].my_entry)  # cancelled doesn't count
        self.assertContains(response, 'Reserved · #2 Waiting')
        self.assertContains(response, 'calendar-block-reserved', count=1)

    def test_my_calendar_shows_reservations_across_professors(self):
        student = self.student_user.profile
        mine = self.schedule.blocks.get(block_date=self.monday)
        grace_block = CalendarBlock.objects.create(
            schedule=self.other_schedule, block_date=self.monday,
            start_time=datetime.time(13), end_time=datetime.time(14))
        OfficeHourQueue.objects.create(block=mine, student=student, queue_position=1)
        OfficeHourQueue.objects.create(block=grace_block, student=student, queue_position=3)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('my-calendar') + '?week=2026-11-23')
        self.assertEqual(response.context['week_block_count'], 2)
        self.assertContains(response, 'Reserved · #1 Waiting')
        self.assertContains(response, 'Reserved · #3 Waiting')
        self.assertContains(response, '<br>ada')  # professor names are shown
        self.assertContains(response, '<br>grace')
        other_week = self.client.get(reverse('my-calendar') + '?week=2026-12-07')
        self.assertEqual(other_week.context['week_block_count'], 0)

    def test_my_calendar_is_there_even_when_empty(self):
        for user in (self.student_user, self.other_user):
            nobody = get_user_model().objects.create_user(f'new-{user.pk}', 'n@jmu.edu', 'pw')
            if user is self.other_user:
                profile = nobody.profile
                profile.role = UserAccounts.Role.PROFESSOR
                profile.save()
                nobody.user_permissions.add(Permission.objects.get(codename='add_officehourschedule'))
            self.client.force_login(nobody)
            response = self.client.get(reverse('my-calendar'))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context['week_days']), 7)
            self.assertContains(response, 'Nothing on the calendar this week.')
        # The empty professor is pointed at creating a schedule.
        self.assertContains(response, 'Your calendar is empty.')
        self.assertContains(response, reverse('schedule-create'))

    def test_professor_my_calendar_shows_all_own_blocks(self):
        spring = OfficeHourSchedule.objects.create(
            professor=self.prof, schedule_name='Other schedule', start_date=self.monday, end_date=self.monday)
        CalendarBlock.objects.create(schedule=spring, block_date=self.monday,
                                     start_time=datetime.time(15), end_time=datetime.time(16))
        response = self.client.get(reverse('my-calendar') + '?week=2026-11-25')
        self.assertTrue(response.context['is_professor'])
        # 2 series blocks + the Unavailable block + the block from the second schedule.
        self.assertEqual(response.context['week_block_count'], 4)
        self.assertContains(response, 'Faculty meeting')
        self.assertNotContains(response, 'Grace')

    def test_sidebar_links_to_my_calendar(self):
        for user in (self.prof_user, self.student_user):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse('my-reservations')), reverse('my-calendar'))

    def test_student_ics_has_office_hours_only(self):
        self.client.force_login(self.student_user)
        text = self.client.get(reverse('schedule-export-ics', args=[self.schedule.pk])).content.decode()
        self.assertEqual(text.count('BEGIN:VEVENT'), 4)
        self.assertNotIn('Faculty meeting', text)

    def test_admin_can_do_everything(self):
        admin = get_user_model().objects.create_superuser('boss', 'boss@jmu.edu', 'pw')
        self.client.force_login(admin)
        listing = self.client.get(reverse('my-schedules'))
        self.assertContains(listing, 'Fall 2026 Office Hours')
        self.assertContains(listing, 'Grace Fall')
        self.assertContains(listing, 'All schedules')
        calendar = self.client.get(reverse('schedule-calendar', args=[self.schedule.pk]) + '?week=2026-11-25')
        self.assertTrue(calendar.context['can_edit'])
        self.assertContains(calendar, 'Faculty meeting')
        self.assertEqual(self.client.get(
            reverse('schedule-export-json', args=[self.other_schedule.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('schedule-import')).status_code, 200)

    def test_my_schedules_lists_only_own_with_links(self):
        response = self.client.get(reverse('my-schedules'))
        self.assertContains(response, 'Fall 2026 Office Hours')
        self.assertNotContains(response, 'Grace Fall')
        self.assertContains(response, reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertContains(response, reverse('schedule-import'))
        self.assertEqual(response.context['schedules'][0].block_count, 5)

    # --- Weekly calendar -------------------------------------------------

    def test_calendar_shows_requested_week_sunday_to_saturday(self):
        url = reverse('schedule-calendar', args=[self.schedule.pk])
        response = self.client.get(url + '?week=2026-11-25')  # a Wednesday
        days = response.context['week_days']
        self.assertEqual(days[0]['date'], datetime.date(2026, 11, 22))  # Sunday
        self.assertEqual(days[6]['date'], datetime.date(2026, 11, 28))  # Saturday
        self.assertEqual([len(day['blocks']) for day in days], [0, 1, 0, 1, 0, 1, 0])
        self.assertEqual(response.context['week_block_count'], 3)
        self.assertContains(response, 'Faculty meeting')
        self.assertContains(response, '?week=2026-11-29')  # next week link

    def test_calendar_hides_arrows_past_schedule_edges(self):
        url = reverse('schedule-calendar', args=[self.schedule.pk])
        first = self.client.get(url + '?week=2026-11-01')
        self.assertFalse(first.context['has_previous'])
        last = self.client.get(url + '?week=2026-12-15')
        self.assertFalse(last.context['has_next'])

    def test_calendar_ignores_bad_week_parameter(self):
        response = self.client.get(reverse('schedule-calendar', args=[self.schedule.pk]) + '?week=nope')
        self.assertEqual(response.status_code, 200)

    # --- JSON export -----------------------------------------------------

    def test_export_json_is_a_download_without_database_ids(self):
        response = self.client.get(reverse('schedule-export-json', args=[self.schedule.pk]))
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn('attachment; filename="fall-2026-office-hours.json"', response['Content-Disposition'])
        data = response.json()
        self.assertEqual(data['format'], 'officequeue-schedule')
        self.assertEqual(data['schedule']['name'], 'Fall 2026 Office Hours')
        self.assertEqual(data['series'], [{'id': 1, 'days_of_week': ['Monday', 'Wednesday']}])
        self.assertEqual(len(data['blocks']), 5)
        self.assertEqual(data['blocks'][0], {
            'date': '2026-11-23', 'start_time': '10:00', 'end_time': '11:00', 'type': 'Office Hours',
            'course': {'course_number': 'CS 347', 'section': '0001'}, 'description': 'ENGEO 2125', 'series': 1})
        self.assertNotIn('id', data['schedule'])
        self.assertTrue(all('id' not in block for block in data['blocks']))

    # --- JSON import -----------------------------------------------------

    def test_export_then_import_round_trip(self):
        data = self._export()
        response = self._import(data, name='Spring copy')
        new = OfficeHourSchedule.objects.get(schedule_name='Spring copy')
        self.assertRedirects(response, reverse('schedule-calendar', args=[new.pk]))
        self.assertEqual(new.professor, self.prof)
        self.assertEqual(new.calendar_source, 'JSON import')
        self.assertEqual(new.blocks.count(), 5)
        self.assertEqual(new.block_series.count(), 1)
        self.assertEqual(new.block_series.get().weekdays, [0, 2])
        self.assertEqual(new.blocks.filter(series__isnull=False).count(), 4)
        self.assertEqual(new.blocks.filter(course=self.course).count(), 4)
        unavailable = new.blocks.get(block_type=CalendarBlock.BlockType.UNAVAILABLE)
        self.assertEqual(unavailable.description, 'Faculty meeting; room 101, "B"')
        # Imported schedules export to the same blocks.
        again = self._export(new)
        self.assertEqual(again['blocks'], data['blocks'])

    def test_import_keeps_file_name_when_no_new_name(self):
        self._import(self._export())
        self.assertEqual(OfficeHourSchedule.objects.filter(
            professor=self.prof, schedule_name='Fall 2026 Office Hours').count(), 2)

    def test_import_matches_courses_case_insensitively(self):
        data = self._export()
        data['blocks'][0]['course'] = {'course_number': 'cs 347', 'section': '0001'}
        self._import(data, name='Lowercase')
        new = OfficeHourSchedule.objects.get(schedule_name='Lowercase')
        self.assertEqual(new.blocks.filter(course=self.course).count(), 4)

    def test_import_rejects_unknown_course_and_saves_nothing(self):
        data = self._export()
        data['blocks'][1]['course'] = {'course_number': 'CS 999', 'section': '001'}
        before = OfficeHourSchedule.objects.count()
        response = self._upload(data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Block 2: you don&#x27;t teach a course CS 999-001")
        self.assertEqual(OfficeHourSchedule.objects.count(), before)

    def test_import_cannot_use_another_professors_course(self):
        # Grace imports Ada's file: Ada's CS 347 isn't Grace's course.
        self.client.force_login(self.other_user)
        response = self._upload(self._export_as_ada())
        self.assertContains(response, "you don&#x27;t teach a course CS 347-0001")

    def _export_as_ada(self):
        self.client.force_login(self.prof_user)
        data = self._export()
        self.client.force_login(self.other_user)
        return data

    def test_import_lists_every_problem(self):
        data = self._export()
        data['blocks'][0]['end_time'] = '09:00'
        data['blocks'][1]['date'] = '2027-05-01'
        data['blocks'][2]['type'] = 'Party'
        data['blocks'][3]['date'] = 'tomorrow'
        response = self._upload(data)
        errors = response.context['form'].errors['file']
        self.assertEqual(len(errors), 4)
        self.assertIn('Block 1: the end time must be after the start time.', errors)
        self.assertTrue(any('Block 2: 2027-05-01 is outside the schedule' in e for e in errors))
        self.assertTrue(any(e.startswith('Block 3: type must be one of') for e in errors))
        self.assertTrue(any('"tomorrow" is not a date' in e for e in errors))

    def test_import_rejects_files_that_are_not_schedules(self):
        cases = [
            (b'not json at all', 'is not valid JSON'),
            (b'\xff\xfe\x00binary', 'is not a text file'),
            (json.dumps({'hello': 'world'}).encode(), "isn&#x27;t an office hours schedule file"),
            (json.dumps({'format': 'officequeue-schedule', 'version': 99}).encode(), 'format version 99'),
        ]
        for content, message in cases:
            response = self._upload(content)
            self.assertContains(response, message, msg_prefix=repr(content))
        self.assertEqual(OfficeHourSchedule.objects.count(), 2)

    def test_import_rejects_bad_series_reference(self):
        data = self._export()
        data['blocks'][0]['series'] = 7
        response = self._upload(data)
        self.assertContains(response, 'Block 1: series 7 is not listed')

    # --- Import preview (step 2) ------------------------------------------

    def test_preview_shows_summary_and_saves_nothing_yet(self):
        before = OfficeHourSchedule.objects.count()
        self._upload(self._export(), name='Spring copy')
        self.assertEqual(OfficeHourSchedule.objects.count(), before)
        response = self.client.get(reverse('schedule-import-preview'))
        self.assertContains(response, 'Spring copy')
        self.assertContains(response, 'schedule.json')
        self.assertEqual(response.context['summary']['block_count'], 5)
        self.assertEqual(response.context['summary']['series'], ['Monday, Wednesday'])
        self.assertEqual(response.context['summary']['one_off_count'], 1)
        self.assertContains(response, '4 office hours')
        self.assertContains(response, 'Import 5 blocks')

    def test_preview_cancel_saves_nothing(self):
        before = OfficeHourSchedule.objects.count()
        self._upload(self._export())
        response = self.client.post(reverse('schedule-import-preview'), {'cancel': ''})
        self.assertRedirects(response, reverse('my-schedules'))
        self.assertEqual(OfficeHourSchedule.objects.count(), before)
        # The pending import is gone, so confirming now does nothing.
        response = self.client.post(reverse('schedule-import-preview'), {'confirm': ''})
        self.assertRedirects(response, reverse('schedule-import'))
        self.assertEqual(OfficeHourSchedule.objects.count(), before)

    def test_preview_without_upload_goes_back_to_import(self):
        self.assertRedirects(self.client.get(reverse('schedule-import-preview')), reverse('schedule-import'))

    def test_preview_notices_a_course_deleted_after_upload(self):
        self._upload(self._export())
        Course.objects.filter(pk=self.course.pk).delete()
        response = self.client.post(reverse('schedule-import-preview'), {'confirm': ''})
        self.assertRedirects(response, reverse('schedule-import'), fetch_redirect_response=False)
        self.assertFalse(OfficeHourSchedule.objects.filter(calendar_source='JSON import').exists())

    # --- Help page and example file -----------------------------------------

    def test_help_page_and_example_file(self):
        response = self.client.get(reverse('schedule-help'))
        self.assertContains(response, 'Importing and exporting schedules')
        self.assertContains(response, reverse('schedule-example-json'))
        example = self.client.get(reverse('schedule-example-json'))
        self.assertIn('example-office-hours.json', example['Content-Disposition'])
        self.assertEqual(example.json()['format'], 'officequeue-schedule')

    def test_example_file_imports_cleanly(self):
        example = self.client.get(reverse('schedule-example-json')).json()
        self._import(example)
        imported = OfficeHourSchedule.objects.get(schedule_name='Example Office Hours')
        self.assertEqual(imported.blocks.count(), 18)
        self.assertEqual(imported.block_series.count(), 1)

    # --- Calendar actions: join, queue counts, + to add -----------------------

    def _upcoming_block(self, days_ahead=3):
        day = datetime.date.today() + datetime.timedelta(days=days_ahead)
        schedule = OfficeHourSchedule.objects.create(
            professor=self.prof, schedule_name='Upcoming', start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=60))
        block = CalendarBlock.objects.create(
            schedule=schedule, block_date=day, start_time=datetime.time(10), end_time=datetime.time(11))
        return schedule, block

    def _week_url(self, schedule, day):
        return reverse('schedule-calendar', args=[schedule.pk]) + f'?week={day:%Y-%m-%d}'

    def test_student_can_join_from_calendar(self):
        schedule, block = self._upcoming_block()
        self.client.force_login(self.student_user)
        response = self.client.get(self._week_url(schedule, block.block_date))
        self.assertContains(response, reverse('join-queue', args=[block.pk]))
        # Once reserved, the badge replaces the button.
        OfficeHourQueue.objects.create(block=block, student=self.student_user.profile, queue_position=1)
        response = self.client.get(self._week_url(schedule, block.block_date))
        self.assertNotContains(response, reverse('join-queue', args=[block.pk]))
        self.assertContains(response, 'Reserved · #1 Waiting')

    def test_no_join_button_for_professors_or_past_blocks(self):
        schedule, block = self._upcoming_block()
        self.client.force_login(self.other_user)
        response = self.client.get(self._week_url(schedule, block.block_date))
        self.assertNotContains(response, reverse('join-queue', args=[block.pk]))
        self.client.force_login(self.student_user)
        past = self.client.get(reverse('schedule-calendar', args=[self.schedule.pk]) + '?week=2020-01-01')
        self.assertNotContains(past, 'Join queue')

    def test_owner_sees_queue_counts(self):
        schedule, block = self._upcoming_block()
        for position, status in enumerate([OfficeHourQueue.Status.WAITING, OfficeHourQueue.Status.IN_PROGRESS,
                                           OfficeHourQueue.Status.COMPLETED], start=1):
            OfficeHourQueue.objects.create(block=block, student=self.student_user.profile,
                                           queue_position=position, status=status)
        response = self.client.get(self._week_url(schedule, block.block_date))
        self.assertContains(response, '2 waiting')  # completed students don't count
        mine = self.client.get(reverse('my-calendar') + f'?week={block.block_date:%Y-%m-%d}')
        self.assertContains(mine, '2 waiting')
        self.client.force_login(self.student_user)
        self.assertNotContains(self.client.get(self._week_url(schedule, block.block_date)), 'waiting')

    def test_owner_gets_add_buttons_on_upcoming_days(self):
        schedule, block = self._upcoming_block()
        response = self.client.get(self._week_url(schedule, block.block_date))
        url = f"{reverse('block-create')}?schedule={schedule.pk}&amp;weekday={block.block_date.weekday()}"
        self.assertContains(response, url)
        self.client.force_login(self.student_user)
        self.assertNotContains(self.client.get(self._week_url(schedule, block.block_date)), 'calendar-add')

    def test_add_link_ticks_that_weekday(self):
        response = self.client.get(f"{reverse('block-create')}?schedule={self.schedule.pk}&weekday=2")
        self.assertEqual(response.context['form'].initial['days_of_week'], [2])
        bad = self.client.get(f"{reverse('block-create')}?weekday=9")
        self.assertNotIn('days_of_week', bad.context['form'].initial)

    def test_import_requires_permission(self):
        self.prof_user.user_permissions.clear()
        response = self.client.get(reverse('schedule-import'))
        self.assertEqual(response.status_code, 403)

    # --- .ics export -----------------------------------------------------

    def test_export_ics_has_one_event_per_block(self):
        response = self.client.get(reverse('schedule-export-ics', args=[self.schedule.pk]))
        self.assertEqual(response['Content-Type'], 'text/calendar; charset=utf-8')
        self.assertIn('fall-2026-office-hours.ics', response['Content-Disposition'])
        text = response.content.decode()
        self.assertTrue(text.startswith('BEGIN:VCALENDAR\r\n'))
        self.assertEqual(text.count('BEGIN:VEVENT'), 5)
        # 10:00 in New York on Nov 23 (EST, UTC-5) is 15:00 UTC.
        self.assertIn('DTSTART:20261123T150000Z', text)
        self.assertIn('SUMMARY:Office Hours - CS 347-0001', text)
        self.assertIn(r'DESCRIPTION:Faculty meeting\; room 101\, "B"', text)
        self.assertTrue(all(len(line.encode()) <= 75 for line in text.split('\r\n')))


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
        cls.prof_user.user_permissions.add(Permission.objects.get(codename='add_officehourschedule'))
        cls.course = Course.objects.create(course_name='Applied SE', course_number='CS 347', section='0001',
                                           professor=cls.prof)
        other = User.objects.create_user('grace', 'grace@jmu.edu', 'pw').profile
        cls.other_course = Course.objects.create(course_name='Other', course_number='CS 101', section='0001',
                                                 professor=other)
        cls.student_user = User.objects.create_user('john', 'john@jmu.edu', 'pw')

    def setUp(self):
        self.client.force_login(self.prof_user)

    def _post(self, content=GOOGLE_ICS, **fields):
        data = {'name': 'Spring 2027', 'start_date': '2027-01-10', 'end_date': '2027-01-31',
                'keyword': 'office hours', 'block_type': 'O', 'course': ''}
        data.update(fields)
        data['file'] = SimpleUploadedFile('work.ics', content.encode(), content_type='text/calendar')
        return self.client.post(reverse('schedule-import-ics'), data)

    def _confirm(self):
        return self.client.post(reverse('schedule-import-preview'), {'confirm': ''})

    def test_google_calendar_export_becomes_a_schedule(self):
        response = self._post()
        self.assertRedirects(response, reverse('schedule-import-preview'))
        preview = self.client.get(reverse('schedule-import-preview'))
        self.assertEqual(preview.context['summary']['block_count'], 6)
        self.assertEqual(preview.context['summary']['series'], ['Monday, Wednesday'])
        self.assertContains(preview, 'work.ics')
        self._confirm()

        schedule = OfficeHourSchedule.objects.get(schedule_name='Spring 2027')
        self.assertEqual(schedule.professor, self.prof)
        self.assertEqual(schedule.calendar_source, 'Google Calendar (.ics)')
        self.assertEqual((schedule.start_date, schedule.end_date),
                         (datetime.date(2027, 1, 10), datetime.date(2027, 1, 31)))
        blocks = list(schedule.blocks.order_by('block_date', 'start_time'))
        self.assertEqual([(b.block_date.day, b.start_time.hour) for b in blocks],
                         [(11, 10), (13, 10), (15, 14), (20, 14), (25, 10), (27, 10)])
        # Jan 18 was skipped in Google (EXDATE); Jan 20 was moved to 2 PM (RECURRENCE-ID).
        self.assertEqual(blocks[0].description, 'Office Hours · ENGEO 2125')
        self.assertTrue(all(b.block_type == CalendarBlock.BlockType.OFFICE_HOURS for b in blocks))
        # The repeating event is one weekly series; the one-off isn't.
        series = schedule.block_series.get()
        self.assertEqual(series.weekdays, [0, 2])
        self.assertEqual(schedule.blocks.filter(series=series).count(), 5)
        self.assertIsNone(blocks[2].series)  # 19:00 UTC = 2 PM in New York

    def test_preview_explains_what_was_left_out(self):
        self._post()
        preview = self.client.get(reverse('schedule-import-preview'))
        notes = preview.context['notes']
        self.assertIn('1 event(s) without "office hours" in the title', notes)  # the dentist
        self.assertIn('1 all-day event(s)', notes)
        self.assertIn('1 cancelled event(s)', notes)
        self.assertContains(preview, 'Left out:')

    def test_without_keyword_imports_every_timed_event(self):
        self._post(keyword='')
        self._confirm()
        schedule = OfficeHourSchedule.objects.get(schedule_name='Spring 2027')
        self.assertEqual(schedule.blocks.count(), 7)  # plus the dentist
        self.assertTrue(schedule.blocks.filter(description='Dentist').exists())

    def test_import_as_class_for_a_course(self):
        self._post(block_type='C', course=str(self.course.pk))
        self._confirm()
        schedule = OfficeHourSchedule.objects.get(schedule_name='Spring 2027')
        self.assertEqual(schedule.blocks.filter(block_type='C', course=self.course).count(), 6)

    def test_cannot_pick_another_professors_course(self):
        response = self._post(course=str(self.other_course.pk))
        self.assertEqual(response.status_code, 200)
        self.assertIn('course', response.context['form'].errors)

    def test_date_range_limits_the_import(self):
        self._post(start_date='2027-01-19', end_date='2027-01-26')
        preview = self.client.get(reverse('schedule-import-preview'))
        self.assertEqual(preview.context['summary']['block_count'], 2)  # Jan 20 (moved) and Jan 25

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
        self.assertFalse(OfficeHourSchedule.objects.exists())

    def test_students_cannot_import(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('schedule-import-ics')).status_code, 403)

    def test_page_links(self):
        self.assertContains(self.client.get(reverse('my-schedules')), reverse('schedule-import-ics'))
        self.assertContains(self.client.get(reverse('schedule-import')), reverse('schedule-import-ics'))
        page = self.client.get(reverse('schedule-import-ics'))
        self.assertContains(page, 'Import &amp; export')
