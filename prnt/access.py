"""Shared role checks used by views, permissions, and context processors."""

from .models import CustomUser


def has_editor_role(user):
    """Return whether the authenticated user has the current Editor role.

    Article review and approval use this check; group membership is not enough.
    """
    return user.is_authenticated and user.role == CustomUser.Role.EDITOR


def is_editor(user, request=None):
    """Recognize the Editor role or group for content management.

    The role is checked first so the group query only runs for other roles.
    When a request is given, the result is cached on it for that request.
    Article review and approval instead use ``has_editor_role``.
    """
    if not user.is_authenticated:
        return False
    if has_editor_role(user):
        return True
    if request is None:
        return user.groups.filter(name='Editor').exists()
    if not hasattr(request, '_is_editor'):
        request._is_editor = user.groups.filter(name='Editor').exists()
    return request._is_editor
