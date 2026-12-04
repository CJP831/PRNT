"""HTML routes for newsletter listing, detail, creation, and management."""

from django.urls import path

from . import views

urlpatterns = [
    path('', views.newsletter_list, name='newsletter_list'),
    path('new/', views.newsletter_create, name='newsletter_create'),
    path(
        '<int:pk>/edit/',
        views.newsletter_update,
        name='newsletter_update',
    ),
    path(
        '<int:pk>/delete/',
        views.newsletter_delete,
        name='newsletter_delete',
    ),
    path('<int:pk>/', views.newsletter_detail, name='newsletter_detail'),
]
