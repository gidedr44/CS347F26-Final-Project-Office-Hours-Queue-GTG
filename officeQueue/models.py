from django.db import models
from django.urls import reverse
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower


# Create your models here.
class UserAccounts(models.Model):
    # Define your model fields here
    pass


class Department(models.Model):
    # Define your model fields here
    pass


class Course(models.Model):
    # Define your model fields here
    pass


class OfficeHourSchedule(models.Model):
    # Define your model fields here
    pass


class CalendarBlock(models.Model):
    # Define your model fields here
    pass


class OfficeHourQueue(models.Model):
    # Define your model fields here
    pass
