"""Project URL routes for admin, API, authentication, and prnt pages."""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from prnt.api_views import approved_article
from prnt import views

urlpatterns = [
    path(
        '',
        RedirectView.as_view(pattern_name='article_list', permanent=False),
        name='home',
    ),
    path('admin/', admin.site.urls),
    path('api/approved/', approved_article, name='api_approved_article'),
    path('api/', include('prnt.api_urls')),
    path('accounts/register/', views.register, name='register'),
    path(
        'accounts/subscriptions/',
        views.subscription_manage,
        name='subscription_manage',
    ),
    path('accounts/', include('django.contrib.auth.urls')),
    path('articles/', include('prnt.article_urls')),
    path('publishers/', include('prnt.publisher_urls')),
    path('newsletters/', include('prnt.urls')),
]
