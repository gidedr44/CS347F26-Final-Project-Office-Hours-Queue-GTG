from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UserAccounts

import requests
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from allauth.socialaccount.models import SocialToken

import logging
from . import canvas_api

logger = logging.getLogger(__name__)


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


@receiver(post_save, sender=UserAccounts)
def sync_professor_group(sender, instance, raw=False, **kwargs):
    """Keep the user in the Professors group exactly when their profile's role is Professor."""
    if raw:
        return
    from django.contrib.auth.models import Group
    from .professor_group import sync_membership
    sync_membership(instance.user, instance.is_professor, Group)


@receiver(user_logged_in)
def sync_courses_on_login(sender, request, user, **kwargs):
    if not canvas_api.has_canvas_token(user):
        return
    try:
        canvas_api.sync_user_canvas_courses(user)
    except Exception:
        # Never block a user from logging in if Canvas is temporarily down
        logger.exception('Failed to sync Canvas courses on login for user %s', user.pk)