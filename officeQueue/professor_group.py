"""The "Professors" group: every user whose profile role is Professor is in it.

Views check Django permissions (add_schedule, can_manage_queue, ...), so a professor needs
them to create schedules and office hours or run their queue. Instead of an admin ticking
permissions by hand for each professor, the group holds them and membership follows the role.
"""

GROUP_NAME = 'Professors'

# (model, actions) pairs in the officeQueue app, plus the custom queue permission.
MODEL_PERMISSIONS = {
    'schedule': ['add', 'change', 'delete', 'view'],
    'schedulesession': ['add', 'change', 'delete', 'view'],
    'sessionoverride': ['add', 'change', 'delete', 'view'],
    'busytime': ['add', 'change', 'delete', 'view'],
    'officehours': ['add', 'change', 'delete', 'view'],
    'course': ['add', 'change', 'view'],
    'officehourqueue': ['view'],
}
EXTRA_CODENAMES = ['can_manage_queue']


def codenames():
    return [f'{action}_{model}' for model, actions in MODEL_PERMISSIONS.items() for action in actions] + EXTRA_CODENAMES


def sync_membership(user, is_professor, Group):
    """Put the user in the group if they're a professor, and take them out if not."""
    group = Group.objects.filter(name=GROUP_NAME).first()
    if group is None or user is None:
        return
    if is_professor:
        user.groups.add(group)
    else:
        user.groups.remove(group)
