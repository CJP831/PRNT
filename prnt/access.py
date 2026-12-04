"""Shared role checks used by views, permissions, and context processors."""

from .models import CustomUser


def is_editor(user, request=None):
    """Return whether an authenticated user has the Editor role or group.

    The role is checked first so the group query only runs for other roles.
    When a request is given, the result is cached on it for that request.
    """
    if not user.is_authenticated:
        return False
    if user.role == CustomUser.Role.EDITOR:
        return True
    if request is None:
        return user.groups.filter(name='Editor').exists()
    if not hasattr(request, '_is_editor'):
        request._is_editor = user.groups.filter(name='Editor').exists()
    return request._is_editor
