"""Database models for role-based news publishing and subscriptions."""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models, router

class CustomUser(AbstractUser):
    """User account with a role and role-specific publication relations."""

    class Role(models.TextChoices):
        """Application roles that determine permissions and content access."""

        READER = 'reader', 'Reader'
        EDITOR = 'editor', 'Editor'
        JOURNALIST = 'journalist', 'Journalist'

    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.READER,
    )
    # Blank emails are stored as NULL so they do not collide on the unique
    # index; addresses are stored lowercased so uniqueness ignores case on
    # every database.
    email = models.EmailField(
        'email address',
        unique=True,
        null=True,
        blank=True,
        error_messages={
            'unique': 'An account with this email address already exists.',
        },
    )
    subscribed_publishers = models.ManyToManyField(
        'Publisher',
        related_name='subscribers',
        blank=True,
    )
    subscribed_journalists = models.ManyToManyField(
        'Journalist',
        related_name='subscribers',
        blank=True,
    )

    @property
    def published_articles(self):
        """Return the journalist's articles, including drafts, or None."""
        if self.role != self.Role.JOURNALIST:
            return None
        journalist = getattr(self, 'journalist_profile', None)
        return journalist.articles if journalist else None

    @property
    def published_newsletters(self):
        """Return the journalist's newsletter manager, or None."""
        if self.role != self.Role.JOURNALIST:
            return None
        journalist = getattr(self, 'journalist_profile', None)
        return journalist.newsletters if journalist else None

    @staticmethod
    def normalize_email_value(email):
        """Return the stored form of an email: stripped, lowercase, or None."""
        return (email or '').strip().lower() or None

    def clean(self):
        """Normalise the email before uniqueness validation runs."""
        super().clean()
        self.email = self.normalize_email_value(self.email)

    def save(self, *args, **kwargs):
        """Normalise email and enforce role and staff rules on account saves.

        An existing role cannot be changed through this method; non-superuser
        accounts are saved without staff access. Partial saves that do not
        include the role leave the stored role unchanged.
        """
        self.email = self.normalize_email_value(self.email)
        database = (
            kwargs.get('using')
            or self._state.db
            or router.db_for_write(type(self), instance=self)
        )
        update_fields = kwargs.get('update_fields')
        if self.pk:
            if update_fields is None or 'role' in update_fields:
                stored_role = (
                    type(self)
                    .objects.using(database)
                    .filter(pk=self.pk)
                    .values_list('role', flat=True)
                    .first()
                )
                if stored_role and stored_role != self.role:
                    raise ValidationError(
                        'An account role cannot be changed; register a new '
                        'account under the new role instead.'
                    )

        if not self.is_superuser:
            self.is_staff = False
            if update_fields is not None:
                kwargs['update_fields'] = set(update_fields) | {'is_staff'}
        super().save(*args, **kwargs)


class Journalist(models.Model):
    """Journalist profile linked to its account and authored content."""

    name = models.CharField(max_length=150)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='journalist_profile',
    )

    def __str__(self):
        """Return the journalist's display name."""
        return self.name


class Editor(models.Model):
    """Editor profile linked to an optional user account."""

    name = models.CharField(max_length=150)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='editor_profile',
    )

    def __str__(self):
        """Return the editor's display name."""
        return self.name


class Publisher(models.Model):
    """Publishing organization associated with editors and journalists."""

    name = models.CharField(max_length=150)
    editors = models.ManyToManyField(
        Editor,
        related_name='publishers',
        blank=True,
    )
    journalists = models.ManyToManyField(
        Journalist,
        related_name='publishers',
        blank=True,
    )

    def __str__(self):
        """Return the publisher's name."""
        return self.name


class Article(models.Model):
    """Article by a journalist, optionally for a publisher, or a publisher."""

    title = models.CharField(max_length=255)
    content = models.TextField()
    author = models.ForeignKey(
        Journalist,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='articles',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    approved = models.BooleanField(default=False)
    publisher = models.ForeignKey(
        Publisher,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='articles',
    )

    class Meta:
        """Require an author, a publisher, or both (independent = author)."""

        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(author__isnull=False)
                    | models.Q(publisher__isnull=False)
                ),
                name='article_has_source',
            ),
        ]

    def __str__(self):
        """Return the article title."""
        return self.title


class Newsletter(models.Model):
    """Newsletter authored by a journalist and containing linked articles."""

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    author = models.ForeignKey(
        Journalist,
        on_delete=models.PROTECT,
        related_name='newsletters',
    )
    articles = models.ManyToManyField(
        Article,
        related_name='newsletters',
        blank=True,
    )

    def __str__(self):
        """Return the newsletter title."""
        return self.title
