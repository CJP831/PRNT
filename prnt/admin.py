"""Django admin registrations and configuration for prnt models."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Article,
    CustomUser,
    Editor,
    Journalist,
    Newsletter,
    Publisher,
)

admin.site.register(
    [Article, Editor, Journalist, Newsletter, Publisher]
)


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    """Expose user roles and account permissions in the admin interface."""

    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        (
            'Personal info',
            {'fields': ('first_name', 'last_name', 'email')},
        ),
        ('Role', {'fields': ('role',)}),
        (
            'Permissions',
            {'fields': ('is_active', 'is_staff', 'is_superuser')},
        ),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (None, {'fields': ('role',)}),
    )
    list_display = UserAdmin.list_display + ('role',)
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active')

    def get_readonly_fields(self, request, obj=None):
        """Lock the role and staff flag of existing accounts."""
        readonly = super().get_readonly_fields(request, obj)
        if obj is not None:
            return (*readonly, 'role', 'is_staff')
        return readonly
