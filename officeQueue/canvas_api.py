# officeQueue/canvas_api.py
import requests
import environ
import os
import logging
import re
from django.conf import settings
from allauth.socialaccount.models import SocialToken
from datetime import timedelta
from django.utils import timezone
from django.db import IntegrityError, transaction
from django.db.models import Q
from .models import Course, UserAccounts

# CANVAS API
from canvasapi import Canvas
from canvasapi.current_user import CurrentUser
from canvasapi.exceptions import CanvasException, Unauthorized

logger = logging.getLogger(__name__)

proxy = getattr(settings, 'CANVAS_PROXY', '') or os.environ.get('CANVAS_PROXY_URL', '')

class CanvasAPIError(Exception):
    pass


def _get_canvas_oauth_credentials():
    apps = settings.SOCIALACCOUNT_PROVIDERS.get('openid_connect', {}).get('APPS', [])
    for app in apps:
        if app.get('provider_id') == 'canvas':
            return app['client_id'], app['secret']
    raise CanvasAPIError('Canvas OAuth app is not configured in SOCIALACCOUNT_PROVIDERS.')


def refresh_canvas_token(social_token):
    """Exchange the stored refresh_token for a new 1-hour Canvas access token."""
    if not social_token.token_secret:
        raise CanvasAPIError('Canvas token expired and no refresh token is stored. Sign in with Canvas again.')

    proxy_url = getattr(settings, 'CANVAS_PROXY', '').rstrip('/')
    client_id, client_secret = _get_canvas_oauth_credentials()

    response = requests.post(
        f'{proxy_url}/login/oauth2/token',
        data={
            'grant_type': 'refresh_token',
            'client_id': client_id,
            'client_secret': client_secret,
            'refresh_token': social_token.token_secret,
        },
        timeout=10,
    )
    if not response.ok:
        raise CanvasAPIError(f'Failed to refresh Canvas token ({response.status_code}): {response.text}')

    data = response.json()
    social_token.token = data['access_token']
    if data.get('expires_in'):
        social_token.expires_at = timezone.now() + timedelta(seconds=int(data['expires_in']))
    # Canvas reuses the original refresh_token and typically omits it from refresh responses.
    if data.get('refresh_token'):
        social_token.token_secret = data['refresh_token']
    social_token.save(update_fields=['token', 'token_secret', 'expires_at'])
    return social_token.token


def has_canvas_token(user):
    """Cheap DB check for whether the user has any Canvas OAuth token saved."""
    return SocialToken.objects.filter(account__user=user, account__provider='canvas').exists()


def get_canvas_token(user, force_refresh=False):
    """Return a valid Canvas OAuth access token for the user, refreshing if expired."""
    social_token = (
        SocialToken.objects
        .filter(account__user=user, account__provider='canvas')
        .order_by('-id')
        .first()
    )
    if not social_token:
        return None

    is_expired = (
        social_token.expires_at is not None
        and social_token.expires_at <= timezone.now() + timedelta(seconds=60)
    )
    if force_refresh or is_expired:
        return refresh_canvas_token(social_token)

    return social_token.token


def get_canvas_client(user):
    """Return an authenticated canvasapi.Canvas client for the given user."""
    proxy_url = getattr(settings, 'CANVAS_PROXY', '').rstrip('/')
    if not proxy_url:
        raise CanvasAPIError('CANVAS_PROXY_URL is not configured.')

    token = get_canvas_token(user)
    if not token:
        raise CanvasAPIError('No Canvas account linked. Please sign in with Canvas.')

    return Canvas(proxy_url, token)


def get_current_canvas_user(canvas):
    """Build a CurrentUser for 'self' without calling GET /users/self."""
    me = CurrentUser.__new__(CurrentUser)
    super(CurrentUser, me).__init__(canvas._Canvas__requester, {'id': 'self'})
    return me


def _parse_canvas_course(course):
    """Extract (course_number, section, course_name) from a canvasapi Course."""
    code = (getattr(course, 'course_code', '') or '').strip()
    name = (getattr(course, 'name', '') or code or 'Untitled Course').strip()[:200]

    # Handles formats like "CS-240-001", "CS 240-0001", or "2026FA_CS_240_0001"
    match = re.search(
        r'(?<![A-Za-z0-9])([A-Za-z]{2,6})\s*[-_]?\s*(\d{3,4}[A-Za-z]?)(?:\s*[-_]\s*([A-Za-z0-9]{1,10}))?',
        code,
    )
    if match:
        dept, num, sec = match.groups()
        course_number = f'{dept.upper()} {num.upper()}'[:20]
        section = (sec or '001')[:10]
    else:
        parts = [p.strip() for p in code.split('-') if p.strip()]
        course_number = (parts[0] if parts else str(course.id))[:20]
        section = (parts[1] if len(parts) > 1 else '001')[:10]

    return course_number, section, name


def sync_professor_canvas_courses(user):
    """Create local Course objects for a professor's favorited Canvas courses.

    Existing courses (matching Canvas course_id or course_number + section) are left untouched.
    Returns the number of newly created courses.
    """
    try:
        profile = user.profile
    except UserAccounts.DoesNotExist:
        return 0

    token = get_canvas_token(user)
    if not token:
        return 0

    canvas = Canvas(proxy.rstrip('/'), token)
    me = get_current_canvas_user(canvas)
    
    if not profile.role == 'P':
        return 0

    favorites = list(me.get_favorite_courses())
    created_count = 0

    for course in favorites:
        canvas_id = getattr(course, 'id', None)
        if not canvas_id:
            continue

        # Already synced from Canvas -> do nothing
        if Course.objects.filter(course_id=canvas_id).exists():
            continue

        course_number, section, course_name = _parse_canvas_course(course)

        # Avoid colliding with Course's unique_course_section constraint
        if Course.objects.filter(course_number=course_number, section=section).exists():
            logger.info(
                'Skipping Canvas course %s: %s-%s already exists.',
                canvas_id, course_number, section,
            )
            continue

        try:
            with transaction.atomic():
                Course.objects.create(
                    course_id=canvas_id,
                    course_name=course_name,
                    course_number=course_number,
                    section=section,
                    # professor=profile,
                    department=profile.department,
                )
            created_count += 1
        except IntegrityError:
            logger.warning(
                'Skipped Canvas course %s (%s-%s) due to unique constraint conflict.',
                canvas_id, course_number, section,
            )

    return created_count


def sync_student_canvas_courses(user):
    """Link a student's favorited Canvas courses to existing local Course objects.

    Courses that do not exist in the local database are ignored; students never create courses.
    Returns the number of matched local courses.
    """
    try:
        profile = user.profile
    except UserAccounts.DoesNotExist:
        return 0

    if not profile.role == 'S':
        return 0

    token = get_canvas_token(user)
    if not token:
        return 0
    
    canvas = Canvas(proxy.rstrip('/'), token)
    me = get_current_canvas_user(canvas)

    favorites = list(me.get_favorite_courses())
    if not favorites:
        return 0

    favorite_ids = [
        getattr(course, 'id', None)
        for course in favorites
        if getattr(course, 'id', None)
    ]
    parsed_pairs = [_parse_canvas_course(course)[:2] for course in favorites]

    match_query = Q()
    if favorite_ids:
        match_query |= Q(course_id__in=favorite_ids)
    for course_number, section in parsed_pairs:
        match_query |= Q(course_number__iexact=course_number, section__iexact=section)

    if not match_query:
        return 0

    matched_courses = list(Course.objects.filter(match_query).distinct())
    if matched_courses:
        profile.student_courses.add(*matched_courses)
    return len(matched_courses)


def sync_user_canvas_courses(user):
    """Sync Canvas favorite courses according to the user's role."""
    try:
        profile = user.profile
    except UserAccounts.DoesNotExist:
        return 0

    if profile.is_professor:
        return sync_professor_canvas_courses(user)
    if profile.is_student:
        return sync_student_canvas_courses(user)
    return 0


# Function only used for testing
def fetch_favorite_courses_debug(user):
    """Run the favorite_courses.py logic and return template-ready context."""
    proxy = getattr(settings, 'CANVAS_PROXY', '') or os.environ.get('CANVAS_PROXY_URL', '')

    token = get_canvas_token(user)
    token_source = 'OAuth SocialToken'
    if not token:
        token = os.environ.get('CANVAS_PROXY_TOKEN', '')
        token_source = 'CANVAS_PROXY_TOKEN env var'

    if not proxy or not token:
        return {
            'canvas_error': 'Missing CANVAS_PROXY_URL or token (no SocialToken and no CANVAS_PROXY_TOKEN).',
            'canvas_profile': None,
            'canvas_courses': [],
            'canvas_how': None,
            'canvas_token_source': None,
        }

    try:
        canvas = Canvas(proxy.rstrip('/'), token)
        me = CurrentUser.__new__(CurrentUser)
        super(CurrentUser, me).__init__(canvas._Canvas__requester, {'id': 'self'})
        profile = me.get_profile()

        try:
            courses = list(me.get_favorite_courses())
            how = 'favorites endpoint'
        except CanvasException:
            listed = list(canvas.get_courses(include=['favorites']))
            if listed and not any(hasattr(c, 'is_favorite') for c in listed):
                return {
                    'canvas_error': 'Favorites endpoint was refused and Canvas ignored include[]=favorites.',
                    'canvas_profile': profile,
                    'canvas_courses': [],
                    'canvas_how': None,
                    'canvas_token_source': token_source,
                }
            courses = [c for c in listed if getattr(c, 'is_favorite', False)]
            how = 'course list'

        return {
            'canvas_error': None,
            'canvas_profile': profile,
            'canvas_courses': [
                {
                    'id': c.id,
                    'course_code': getattr(c, 'course_code', ''),
                    'name': getattr(c, 'name', ''),
                }
                for c in courses
            ],
            'canvas_how': how,
            'canvas_token_source': token_source,
        }
    except Exception as exc:
        return {
            'canvas_error': str(exc),
            'canvas_profile': None,
            'canvas_courses': [],
            'canvas_how': None,
            'canvas_token_source': token_source,
        }