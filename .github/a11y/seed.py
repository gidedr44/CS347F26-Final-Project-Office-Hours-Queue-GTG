# Seeds demo data for the accessibility scan. Run with:
#   python manage.py shell -c "$(cat .github/a11y/seed.py)"
# after the action has created the a11ybot superuser.
import datetime

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.utils import timezone

from officeQueue.models import (
    Course, Department, OfficeHourQueue, OfficeHours, Schedule, ScheduleSession, UserAccounts,
)

User = get_user_model()
# Demo data for CI only; the student flow (.github/a11y/student.mjs) signs in with it.
STUDENT_PASSWORD = "a11y-demo-student"
today = timezone.localdate()

# allauth requires a verified email (ACCOUNT_EMAIL_VERIFICATION = 'mandatory').
bot = User.objects.get(username="a11ybot")
EmailAddress.objects.update_or_create(
    user=bot, email=bot.email, defaults={"verified": True, "primary": True})

dept, _ = Department.objects.get_or_create(department_name="Computer Science")

# The scan signs in as a11ybot, so make it a professor to reach the professor pages.
prof = bot.profile
prof.role = UserAccounts.Role.PROFESSOR
prof.name = "Ada Bot"
prof.department = dept
prof.save()

student_user = User.objects.create_user("student", "student@example.com", STUDENT_PASSWORD)
EmailAddress.objects.create(user=student_user, email=student_user.email, verified=True, primary=True)
student = student_user.profile
student.name = "Sam Student"
student.department = dept
student.save()

course = Course.objects.create(
    course_name="Data Structures and Algorithms", course_number="CS 240", section="001",
    professor=prof, department=dept)

schedule = Schedule.objects.create(
    professor=prof, name="Demo semester",
    start_date=today - datetime.timedelta(days=30), end_date=today + datetime.timedelta(days=180))
sessions = [
    ScheduleSession.objects.create(
        schedule=schedule, day_of_week=day,
        start_time=datetime.time(10), end_time=datetime.time(11))
    for day in range(7)
]

office_hours = OfficeHours.objects.create(professor=prof, schedule=schedule, location="King 248")
office_hours.courses.add(course)

# A waiting student, so the live queue and its update page have something to show.
tomorrow = today + datetime.timedelta(days=1)
OfficeHourQueue.objects.create(
    office_hours=office_hours, session=sessions[tomorrow.weekday()], session_date=tomorrow,
    student=student, question="How do I balance a red-black tree?", queue_position=1)

print("Seeded accessibility demo data.")
