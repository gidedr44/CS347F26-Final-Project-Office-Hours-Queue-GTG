import datetime

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from .models import (UserAccounts, Department, Course, OfficeHourSchedule, BlockSeries, CalendarBlock,
                     OfficeHourQueue)


class IndexViewTests(TestCase):
    def test_index_page_renders(self):
        response = self.client.get('/officeQueue/')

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
