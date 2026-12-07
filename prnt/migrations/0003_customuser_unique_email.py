"""Normalise account emails before enforcing uniqueness."""

from collections import defaultdict

from django.db import migrations, models


def normalise_emails(apps, schema_editor):
    """Strip and lowercase emails, storing empty values as NULL.

    Raise ``RuntimeError`` before updating any rows if normalized addresses
    collide. The error identifies the affected account IDs.
    """
    user_model = apps.get_model('prnt', 'CustomUser')
    database = schema_editor.connection.alias
    users = user_model.objects.using(database)
    owners = defaultdict(list)
    blank_ids = []
    for pk, email in users.values_list('pk', 'email'):
        normalised = (email or '').strip().lower()
        if normalised:
            owners[normalised].append(pk)
        else:
            blank_ids.append(pk)
    duplicates = {
        email: pks for email, pks in owners.items() if len(pks) > 1
    }
    if duplicates:
        raise RuntimeError(
            'Resolve duplicate account emails before migrating '
            f'(email: user ids): {duplicates}'
        )
    users.filter(pk__in=blank_ids).update(email=None)
    for email, pks in owners.items():
        users.filter(pk=pks[0]).update(email=email)


class Migration(migrations.Migration):
    """Make account emails nullable and unique after normalisation."""

    dependencies = [
        ('prnt', '0002_customuser_subscribed_journalists_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='customuser',
            name='email',
            field=models.EmailField(
                blank=True, max_length=254, null=True,
                verbose_name='email address',
            ),
        ),
        migrations.RunPython(normalise_emails, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='customuser',
            name='email',
            field=models.EmailField(
                blank=True,
                error_messages={
                    'unique': (
                        'An account with this email address already exists.'
                    ),
                },
                max_length=254,
                null=True,
                unique=True,
                verbose_name='email address',
            ),
        ),
    ]
