"""REST viewsets for article listing and role-restricted management."""

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .access import is_editor
from .api_permissions import (
    IsEditor,
    IsEditorOrJournalist,
    IsJournalist,
    IsReader,
)
from .api_serializers import ArticleSerializer
from .models import Article, CustomUser, Journalist


class ArticleViewSet(viewsets.ModelViewSet):
    """List, create, update, delete, and approve articles through the API."""

    serializer_class = ArticleSerializer
    queryset = Article.objects.select_related('author', 'publisher')
    http_method_names = ['get', 'post', 'put', 'delete', 'head', 'options']

    def get_permissions(self):
        """Require authentication and apply action-specific role checks.

        Approval requires the Editor role, while update and deletion also
        permit Editor-group members or the article's journalist author.
        """
        role_permissions = {
            'create': [IsJournalist],
            'update': [IsEditorOrJournalist],
            'destroy': [IsEditorOrJournalist],
            'approve': [IsEditor],
            'subscribed': [IsReader],
        }.get(self.action, [])
        permission_classes = [IsAuthenticated, *role_permissions]
        return [permission() for permission in permission_classes]

    def get_queryset(self):
        """Filter lists and details by approval, role, and subscriptions."""
        articles = super().get_queryset()
        if self.action in {'list', 'subscribed'}:
            articles = articles.filter(approved=True)
        elif self.action == 'retrieve':
            user = self.request.user
            if not is_editor(user, self.request):
                articles = articles.filter(
                    Q(approved=True) | Q(author__user=user)
                    if user.role == CustomUser.Role.JOURNALIST
                    else Q(approved=True)
                )

        if self.action == 'subscribed':
            articles = articles.filter(
                Q(author__subscribers=self.request.user)
                | Q(publisher__subscribers=self.request.user)
            ).distinct()
        return articles

    def perform_create(self, serializer):
        """Save an independent article under the journalist's profile."""
        try:
            journalist = Journalist.objects.get(user=self.request.user)
        except Journalist.DoesNotExist as error:
            raise PermissionDenied(
                'The journalist account has no journalist profile.'
            ) from error
        serializer.save(author=journalist)

    @action(detail=False, methods=['get'])
    def subscribed(self, request):
        """Return approved articles from publishers or journalists followed."""
        serializer = self.get_serializer(self.get_queryset(), many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve an article as an Editor and return its representation."""
        article = get_object_or_404(self.get_queryset(), pk=pk)
        if not article.approved:
            article.approved = True
            article.save(update_fields=['approved'])
        return Response(
            self.get_serializer(article).data,
            status=status.HTTP_200_OK,
        )
