"""Repair blank account emails left by earlier versions of migration 0003."""

from django.db import migrations


def normalize_blank_emails(apps, schema_editor):
    """Replace empty or whitespace-only addresses with NULL."""
    user_model = apps.get_model('prnt', 'CustomUser')
    users = user_model.objects.using(schema_editor.connection.alias)
    blank_ids = [
        pk for pk, email in users.exclude(email__isnull=True).values_list(
            'pk', 'email'
        ) if not email.strip()
    ]
    users.filter(pk__in=blank_ids).update(email=None)


class Migration(migrations.Migration):
    """Repair blanks on databases that already ran 0003.

    Reversing this data migration does not restore the original blank values.
    """

    dependencies = [
        ('prnt', '0006_remove_journalist_subscriptions'),
    ]

    operations = [
        migrations.RunPython(
            normalize_blank_emails, migrations.RunPython.noop
        ),
    ]
