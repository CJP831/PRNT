"""Model and migration signals for role setup and article approvals."""

import logging
import smtplib

import requests

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.db.models.signals import (
    m2m_changed,
    post_migrate,
    post_save,
    pre_save,
)
from django.dispatch import receiver

from .models import (
    Article,
    CustomUser,
    Editor,
    Journalist,
    Newsletter,
)

logger = logging.getLogger(__name__)

ROLE_PERMISSIONS = {
    'Reader': (
        ('article', 'view_article'),
        ('newsletter', 'view_newsletter'),
    ),
    'Editor': (
        ('article', 'view_article'),
        ('article', 'change_article'),
        ('article', 'delete_article'),
        ('newsletter', 'view_newsletter'),
        ('newsletter', 'change_newsletter'),
        ('newsletter', 'delete_newsletter'),
    ),
    'Journalist': (
        ('article', 'add_article'),
        ('article', 'view_article'),
        ('article', 'change_article'),
        ('article', 'delete_article'),
        ('newsletter', 'add_newsletter'),
        ('newsletter', 'view_newsletter'),
        ('newsletter', 'change_newsletter'),
        ('newsletter', 'delete_newsletter'),
    ),
}


def ensure_role_group(group_name, database):
    """Create a role group and synchronize its permissions."""
    group, _ = Group.objects.using(database).get_or_create(name=group_name)
    permissions = []
    for model_name, codename in ROLE_PERMISSIONS[group_name]:
        content_type = ContentType.objects.using(database).get(
            app_label='prnt',
            model=model_name,
        )
        permissions.append(
            Permission.objects.using(database).get(
                content_type=content_type,
                codename=codename,
            )
        )
    group.permissions.set(permissions)
    return group


@receiver(post_save, sender=CustomUser)
def assign_role_group(sender, instance, raw=False, **kwargs):
    """Assign the role group and profile; clear non-reader subscriptions."""
    if sender is not CustomUser or raw:
        return

    database = kwargs['using']
    role = instance.role
    update_fields = kwargs.get('update_fields')
    if update_fields is not None and 'role' not in update_fields:
        role = sender.objects.using(database).values_list(
            'role', flat=True
        ).get(pk=instance.pk)
    group_name = dict(CustomUser.Role.choices)[role]
    group = ensure_role_group(group_name, database)
    instance.groups.add(group)
    for cache_name in ('_perm_cache', '_group_perm_cache', '_user_perm_cache'):
        instance.__dict__.pop(cache_name, None)

    if role != CustomUser.Role.READER:
        instance.subscribed_publishers.clear()
        instance.subscribed_journalists.clear()

    profile_name = instance.get_full_name() or instance.get_username()
    if role == CustomUser.Role.JOURNALIST:
        Journalist.objects.using(database).get_or_create(
            user=instance,
            defaults={'name': profile_name},
        )
    else:
        Journalist.objects.using(database).filter(user=instance).update(
            user=None,
        )

    if role == CustomUser.Role.EDITOR:
        Editor.objects.using(database).get_or_create(
            user=instance,
            defaults={'name': profile_name},
        )
    else:
        Editor.objects.using(database).filter(user=instance).update(user=None)


@receiver(m2m_changed, sender=Newsletter.articles.through)
def validate_newsletter_articles(sender, instance, action, reverse, pk_set,
                                 using, **kwargs):
    """Reject unapproved article links added through either related manager."""
    if action != 'pre_add' or not pk_set:
        return
    if reverse:
        unapproved = not instance.approved
    else:
        unapproved = Article.objects.using(using).filter(
            pk__in=pk_set, approved=False
        ).exists()
    if unapproved:
        raise ValidationError(
            'Only approved articles can be added to a newsletter.'
        )


@receiver(m2m_changed, sender=CustomUser.subscribed_publishers.through)
@receiver(m2m_changed, sender=CustomUser.subscribed_journalists.through)
def validate_reader_subscriptions(sender, instance, action, reverse, pk_set,
                                  using, **kwargs):
    """Reject non-reader subscriptions added through either related manager."""
    if action != 'pre_add' or not pk_set:
        return
    users = CustomUser.objects.using(using)
    if reverse:
        users = users.filter(pk__in=pk_set)
    else:
        users = users.filter(pk=instance.pk)
    if users.exclude(role=CustomUser.Role.READER).exists():
        raise ValidationError(
            'Only readers can have subscriptions.'
        )


@receiver(pre_save, sender=Article)
def track_article_approval(sender, instance, raw=False, using='default',
                           update_fields=None, **kwargs):
    """Record whether this save transitions an article to approved."""
    if raw or (
        update_fields is not None and 'approved' not in update_fields
    ):
        instance._approval_transition = False
        return

    previous_approval = None
    if instance.pk:
        previous_approval = (
            sender.objects.using(using)
            .filter(pk=instance.pk)
            .values_list('approved', flat=True)
            .first()
        )
    instance._approval_transition = (
        instance.approved and previous_approval is not True
    )


@receiver(post_save, sender=Article)
def notify_article_approval(sender, instance, raw=False, using='default',
                            **kwargs):
    """Schedule subscriber notification after a new approval commits."""
    if raw or not getattr(instance, '_approval_transition', False):
        return

    instance._approval_transition = False
    transaction.on_commit(
        lambda: deliver_approved_article(instance.pk, using),
        using=using,
    )


def deliver_approved_article(article_id, database):
    """Notify reader subscribers and call the configured approval endpoint.

    Missing articles, missing callback tokens, SMTP errors, and HTTP request
    failures are logged. Delivery is scheduled after approval commits. An SMTP
    failure does not prevent the callback; a missing article or callback
    token skips the applicable notification.
    """
    try:
        article = (
            Article.objects.using(database)
            .select_related('author', 'publisher')
            .get(pk=article_id)
        )
    except Article.DoesNotExist:
        logger.warning('Approved article %s no longer exists.', article_id)
        return
    if article.publisher_id:
        source_type = 'publisher'
        source_name = article.publisher.name
    else:
        source_type = 'journalist'
        source_name = article.author.name
    followers = Q(pk__in=[])
    if article.author_id:
        followers |= Q(subscribed_journalists=article.author_id)
    if article.publisher_id:
        followers |= Q(subscribed_publishers=article.publisher_id)
    subscribers = CustomUser.objects.using(database).filter(
        followers, role=CustomUser.Role.READER
    )
    byline = (
        f'By {article.author.name} for {source_name}'
        if article.author_id and article.publisher_id
        else f'By {source_name}'
    )
    recipient_emails = list(
        subscribers.exclude(email__isnull=True)
        .exclude(email='')
        .values_list('email', flat=True)
        .distinct()
    )
    if recipient_emails:
        try:
            EmailMessage(
                subject=f'Approved article: {article.title}',
                body=(
                    f'{article.title}\n\n'
                    f'{byline}\n\n'
                    f'{article.content}'
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                bcc=recipient_emails,
            ).send(fail_silently=False)
        except (smtplib.SMTPException, OSError):
            logger.exception(
                'Could not email subscribers about article %s.', article.pk
            )

    if not settings.APPROVED_ARTICLE_API_TOKEN:
        logger.warning(
            'APPROVED_ARTICLE_API_TOKEN is not set; skipping the approval '
            'callback for article %s.',
            article.pk,
        )
        return

    try:
        response = requests.post(
            settings.APPROVED_ARTICLE_API_URL,
            json={
                'id': article.pk,
                'title': article.title,
                'content': article.content,
                'source': source_type,
                'source_name': source_name,
            },
            headers={
                'Authorization': (
                    f'Token {settings.APPROVED_ARTICLE_API_TOKEN}'
                ),
            },
            timeout=5,
        )
        response.raise_for_status()
    except requests.RequestException:
        logger.exception(
            'Approval callback failed for article %s.', article.pk
        )


@receiver(post_migrate)
def configure_role_groups(sender, **kwargs):
    """Create role groups and synchronize their model permissions."""
    if sender.label != 'prnt':
        return

    database = kwargs['using']
    for group_name in ROLE_PERMISSIONS:
        ensure_role_group(group_name, database)
