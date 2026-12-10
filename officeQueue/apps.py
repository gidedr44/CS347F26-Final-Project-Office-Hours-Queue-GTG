from django.apps import AppConfig


class OfficequeueConfig(AppConfig):
    name = 'officeQueue'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        # Connect the signal that creates a profile for each new user.
        from . import signals  # noqa: F401
