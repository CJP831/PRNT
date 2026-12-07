"""Role-based permission classes for the REST API."""

from rest_framework.permissions import BasePermission

from .access import has_editor_role, is_editor
from .models import CustomUser


class IsJournalist(BasePermission):
    """Allow API access only to users with the Journalist role."""

    def has_permission(self, request, view):
        """Check that the request user is a journalist."""
        return (
            request.user.is_authenticated
            and request.user.role == CustomUser.Role.JOURNALIST
        )


class IsReader(BasePermission):
    """Allow API access only to users with the Reader role."""

    def has_permission(self, request, view):
        """Check that the request user is a reader."""
        return (
            request.user.is_authenticated
            and request.user.role == CustomUser.Role.READER
        )


class IsEditor(BasePermission):
    """Require the Editor role for article approval, not group membership."""

    def has_permission(self, request, view):
        """Check whether the request user is an editor."""
        return has_editor_role(request.user)


class IsEditorOrJournalist(BasePermission):
    """Allow Editor-role/group members or authors to manage articles."""

    def has_permission(self, request, view):
        """Check whether the request user is an editor or journalist."""
        return (
            is_editor(request.user, request)
            or (
                request.user.is_authenticated
                and request.user.role == CustomUser.Role.JOURNALIST
            )
        )

    def has_object_permission(self, request, view, article):
        """Limit journalists to their own articles while editors manage all."""
        return is_editor(request.user, request) or (
            request.user.role == CustomUser.Role.JOURNALIST
            and article.author_id is not None
            and article.author.user_id == request.user.pk
        )
