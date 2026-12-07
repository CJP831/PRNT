"""Allow articles to reference a journalist, a publisher, or both."""

from django.db import migrations, models


class Migration(migrations.Migration):
    """Replace the exclusive-source constraint with a required-source check."""

    dependencies = [
        ('prnt', '0004_revoke_non_superuser_staff'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='article',
            name='article_has_one_source',
        ),
        migrations.AddConstraint(
            model_name='article',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(author__isnull=False)
                    | models.Q(publisher__isnull=False)
                ),
                name='article_has_source',
            ),
        ),
    ]
