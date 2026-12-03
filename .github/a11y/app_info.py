# Prints JSON about the seeded data for the scan's flows. Run with:
#   python manage.py shell -v 0 -c "$(cat .github/a11y/app_info.py)"
import json

from django.urls import reverse
from django.utils import timezone

from officeQueue.models import OfficeHours, UserAccounts

student = UserAccounts.objects.get(user__username="student")
occurrence = OfficeHours.objects.get().upcoming_occurrences()[0]
print(json.dumps({
    "studentProfile": reverse("profile-student-update", args=[student.pk]),
    "joinQueue": reverse("join-queue", args=[
        occurrence.office_hours.pk, occurrence.session.pk, occurrence.date.isoformat()]),
}))
