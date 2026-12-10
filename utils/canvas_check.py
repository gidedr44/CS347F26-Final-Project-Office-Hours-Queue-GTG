from canvasapi import Canvas
proxy = getattr(settings, 'CANVAS_PROXY', '') or os.environ.get('CANVAS_PROXY_URL', '')
import os
os.environ.get('CANVAS_PROXY_URL', '')
users = [u for u in User.objects.all()]
len(users)
users[5]
from officeQueue import canvas_api
token = canvas_api.get_canvas_token(users[5])
token
canvas = Canvas(proxy.rstrip('/'), token)
me = get_current_canvas_user(canvas)
me = canvas_api.get_current_canvas_user(canvas)
me.get_favorite_courses()[0]
me.get_favorite_courses()[0].get_enrollments()
es = [e for e in me.get_favorite_courses()[0].get_enrollments()]