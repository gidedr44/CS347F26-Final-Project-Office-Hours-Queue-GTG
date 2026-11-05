import datetime

from django.test import TestCase
from django.urls import reverse

from .models import UserAccounts, Department, Course, OfficeHourSchedule, CalendarBlock, OfficeHourQueue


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
