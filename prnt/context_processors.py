"""Template context helpers for role-aware navigation."""

from .access import is_editor


def role_navigation(request):
    """Expose access flags for article review and publisher management."""
    user = request.user
    can_review_articles = is_editor(user, request)
    return {
        'can_review_articles': can_review_articles,
        'can_manage_publishers': user.is_authenticated and (
            user.is_superuser or can_review_articles
        ),
    }
