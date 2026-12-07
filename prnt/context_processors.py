"""Template context helpers for role-aware navigation."""

from .access import has_editor_role, is_editor


def role_navigation(request):
    """Expose review and publisher-management access for navigation.

    Review requires the Editor role; publisher management also permits
    Editor-group members and superusers.
    """
    user = request.user
    return {
        'can_review_articles': has_editor_role(user),
        'can_manage_publishers': user.is_authenticated and (
            user.is_superuser or is_editor(user, request)
        ),
    }
