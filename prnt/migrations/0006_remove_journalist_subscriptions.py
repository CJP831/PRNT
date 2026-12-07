"""Remove existing subscription links owned by journalists."""

from django.db import migrations


def remove_journalist_subscriptions(apps, schema_editor):
    """Delete subscription links owned by journalist accounts."""
    user = apps.get_model('prnt', 'CustomUser')
    database = schema_editor.connection.alias
    for field in ('subscribed_publishers', 'subscribed_journalists'):
        through = user._meta.get_field(field).remote_field.through
        through.objects.using(database).filter(
            customuser__role='journalist'
        ).delete()


class Migration(migrations.Migration):
    """Apply the journalist subscription cleanup."""

    dependencies = [
        ('prnt', '0005_article_author_and_publisher'),
    ]

    operations = [
        migrations.RunPython(remove_journalist_subscriptions),
    ]
