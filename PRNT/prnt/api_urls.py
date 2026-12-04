"""REST API routes for authentication and article resources."""

from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from .api_viewsets import ArticleViewSet

router = DefaultRouter()
router.register('articles', ArticleViewSet, basename='api-article')

urlpatterns = [
    path('token/', obtain_auth_token, name='api-token'),
    path('', include(router.urls)),
]
