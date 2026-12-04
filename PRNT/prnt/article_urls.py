"""HTML routes for article browsing, submission, and review."""

from django.urls import path

from . import views

urlpatterns = [
    path('', views.article_list, name='article_list'),
    path('new/', views.article_create, name='article_create'),
    path('review/', views.article_review_list, name='article_review_list'),
    path('<int:pk>/edit/', views.article_update, name='article_update'),
    path('<int:pk>/delete/', views.article_delete, name='article_delete'),
    path('<int:pk>/publish/', views.article_publish, name='article_publish'),
    path(
        '<int:pk>/approve/',
        views.article_approve,
        name='article_approve',
    ),
    path('<int:pk>/', views.article_detail, name='article_detail'),
]
