"""Routes for publisher and profile management."""

from django.urls import path

from . import publisher_views

urlpatterns = [
    path('', publisher_views.publisher_list, name='publisher_list'),
    path('new/', publisher_views.publisher_create, name='publisher_create'),
    path(
        '<int:pk>/', publisher_views.publisher_detail, name='publisher_detail'
    ),
    path(
        '<int:pk>/edit/',
        publisher_views.publisher_update,
        name='publisher_update',
    ),
    path(
        '<int:pk>/delete/',
        publisher_views.publisher_delete,
        name='publisher_delete',
    ),
    path(
        'profiles/<str:kind>/new/',
        publisher_views.profile_create,
        name='profile_create',
    ),
    path(
        'profiles/<str:kind>/<int:pk>/edit/',
        publisher_views.profile_update,
        name='profile_update',
    ),
]
