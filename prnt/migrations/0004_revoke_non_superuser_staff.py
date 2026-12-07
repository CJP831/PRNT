"""Remove Django admin access from non-superuser accounts."""

from django.db import migrations


def revoke_staff(apps, schema_editor):
    """Remove admin access from every account that is not a superuser."""
    user_model = apps.get_model('prnt', 'CustomUser')
    user_model.objects.using(schema_editor.connection.alias).filter(
        is_staff=True, is_superuser=False
    ).update(is_staff=False)


class Migration(migrations.Migration):
    """Revoke staff status without altering superusers."""

    dependencies = [
        ('prnt', '0003_customuser_unique_email'),
    ]

    operations = [
        migrations.RunPython(revoke_staff, migrations.RunPython.noop),
    ]
