from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UserAccounts


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, raw=False, **kwargs):
    """Create a UserAccounts profile whenever a new login is created."""
    # raw is True while loaddata installs a fixture, which brings its own profiles.
    if created and not raw:
        UserAccounts.objects.get_or_create(
            user=instance,
            defaults={
                'name': instance.get_full_name() or instance.get_username(),
                'email': instance.email,
            },
        )
