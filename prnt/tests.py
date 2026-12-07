"""Tests for migrations, roles, publishing, notifications, and APIs."""

from importlib import import_module
import os
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

import requests

from django.conf import settings
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import (
    RequestFactory, TestCase, TransactionTestCase, override_settings,
)
from django.urls import NoReverseMatch, reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .api_serializers import NewsletterSerializer, UserSerializer
from .signals import deliver_approved_article
from .views import _visible_articles
from .models import (
    Article,
    CustomUser,
    Editor,
    Journalist,
    Newsletter,
    Publisher,
)


class AccountRegistrationTests(TestCase):
    """Verify account creation, login redirects, and the home route."""

    def test_home_redirects_to_article_list(self):
        """Redirect the home page to the article list."""
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('article_list'))

    def test_login_redirects_to_article_list(self):
        """Send a successfully authenticated user to the article list."""
        user = get_user_model().objects.create_user(
            username='existing-reader',
            password='StrongPass123!xyz',
        )

        response = self.client.post(
            reverse('login'),
            {
                'username': user.username,
                'password': 'StrongPass123!xyz',
            },
        )

        self.assertRedirects(response, reverse('article_list'))

    def test_logout_returns_to_project_login_and_templates(self):
        """Use project templates after logout and throughout password reset."""
        user = get_user_model().objects.create_user(
            username='logout-reader',
            password='StrongPass123!xyz',
        )
        self.client.force_login(user)

        response = self.client.post(reverse('logout'), follow=True)

        self.assertRedirects(response, reverse('login'))
        self.assertTemplateUsed(response, 'registration/login.html')
        self.assertTemplateUsed(response, 'prnt/base.html')
        self.assertTemplateNotUsed(response, 'admin/base_site.html')
        for name in (
            'password_reset', 'password_reset_done', 'password_reset_complete',
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertTemplateUsed(response, 'prnt/base.html')
                self.assertTemplateNotUsed(response, 'admin/base_site.html')

    def test_login_page_has_create_account_button(self):
        """Offer a registration link on the login page."""
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'href="{reverse("register")}"',
        )
        self.assertContains(response, 'Create new account')

    def test_registration_creates_and_logs_in_selected_role(self):
        """Assign each selected role and authenticate the new account."""
        for role, permission in (
            (CustomUser.Role.READER, 'view_article'),
            (CustomUser.Role.EDITOR, 'change_article'),
            (CustomUser.Role.JOURNALIST, 'add_article'),
        ):
            with self.subTest(role=role):
                self.client.logout()
                response = self.client.post(
                    reverse('register'),
                    {
                        'username': f'new-{role}',
                        'email': f'{role}@example.com',
                        'password1': 'StrongPass123!xyz',
                        'password2': 'StrongPass123!xyz',
                        'role': role,
                    },
                )

                self.assertRedirects(response, reverse('article_list'))
                user = get_user_model().objects.get(username=f'new-{role}')
                self.assertEqual(user.role, role)
                self.assertTrue(
                    user.groups.filter(name=user.get_role_display()).exists()
                )
                self.assertTrue(user.has_perm(f'prnt.{permission}'))
                self.assertFalse(user.is_staff)
                self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_registration_rejects_duplicate_email_ignoring_case(self):
        """Reject a new account whose email differs only by case."""
        get_user_model().objects.create_user(
            username='first',
            email='Shared@Example.com',
            password='StrongPass123!xyz',
        )
        self.assertEqual(
            get_user_model().objects.get(username='first').email,
            'shared@example.com',
        )

        response = self.client.post(
            reverse('register'),
            {
                'username': 'second',
                'email': 'SHARED@example.com',
                'password1': 'StrongPass123!xyz',
                'password2': 'StrongPass123!xyz',
                'role': CustomUser.Role.READER,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'],
            'email',
            'An account with this email address already exists.',
        )
        self.assertFalse(
            get_user_model().objects.filter(username='second').exists()
        )

    def test_accounts_without_email_do_not_conflict(self):
        """Allow multiple accounts whose email is stored as NULL."""
        user_model = get_user_model()
        user_model.objects.create_user(username='a', password='x')
        user_model.objects.create_user(username='b', password='x')
        self.assertEqual(user_model.objects.filter(email=None).count(), 2)

    def test_registration_displays_roles_and_rejects_invalid_role(self):
        """Display available roles and reject an unsupported role."""
        response = self.client.get(reverse('register'))
        self.assertContains(response, 'name="role"')
        for label in ('Reader', 'Editor', 'Journalist'):
            self.assertContains(response, label)

        response = self.client.post(
            reverse('register'),
            {
                'username': 'invalid-role',
                'password1': 'StrongPass123!xyz',
                'password2': 'StrongPass123!xyz',
                'role': 'administrator',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(username='invalid-role').exists()
        )

    def test_empty_registration_submission_shows_required_errors(self):
        """Display required-field errors without creating an account."""
        response = self.client.post(reverse('register'), {})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
        self.assertFalse(
            get_user_model().objects.filter(username='').exists()
        )


class EmailNormalizationMigrationTests(TransactionTestCase):
    """Verify legacy account emails before the unique constraint is applied."""

    migrate_from = ('prnt', '0002_customuser_subscribed_journalists_and_more')
    migrate_to = ('prnt', '0003_customuser_unique_email')

    def setUp(self):
        """Rewind to the schema before email normalization."""
        super().setUp()
        executor = MigrationExecutor(connection)
        # Fake the reverse of these data-only migrations; 0006 is irreversible.
        executor.migrate(
            [('prnt', '0005_article_author_and_publisher')], fake=True
        )
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        self.old_apps = executor.loader.project_state([self.migrate_from]).apps
        self.legacy_users = self.old_apps.get_model('prnt', 'CustomUser')

    def tearDown(self):
        """Remove test accounts and restore all migrations for later tests."""
        self.legacy_users.objects.all().delete()
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_rejects_duplicate_emails_without_normalizing_any_accounts(self):
        """Reject collisions after normalization without updating accounts."""
        first = self.legacy_users.objects.create(
            username='first', email=' Shared@Example.com '
        )
        second = self.legacy_users.objects.create(
            username='second', email='shared@example.com'
        )

        with self.assertRaisesRegex(
            RuntimeError, 'Resolve duplicate account emails'
        ):
            MigrationExecutor(connection).migrate([self.migrate_to])

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.email, ' Shared@Example.com ')
        self.assertEqual(second.email, 'shared@example.com')

    def test_normalizes_addresses_and_blank_values(self):
        """Normalize addresses and store all blank values as NULL."""
        self.legacy_users.objects.create(
            username='address', email=' Mixed@Example.com '
        )
        self.legacy_users.objects.create(username='empty', email='')
        self.legacy_users.objects.create(username='spaces', email='   ')

        MigrationExecutor(connection).migrate([self.migrate_to])
        users = MigrationExecutor(connection).loader.project_state(
            [self.migrate_to]
        ).apps.get_model('prnt', 'CustomUser')
        self.assertEqual(
            users.objects.get(username='address').email, 'mixed@example.com'
        )
        self.assertIsNone(users.objects.get(username='empty').email)
        self.assertIsNone(users.objects.get(username='spaces').email)


class BlankEmailRepairMigrationTests(TransactionTestCase):
    """Verify repair of databases that previously applied migration 0003."""

    def test_repairs_whitespace_without_changing_valid_addresses(self):
        """Replace only blank legacy email values."""
        before = ('prnt', '0006_remove_journalist_subscriptions')
        after = ('prnt', '0007_normalize_blank_emails')
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        users = executor.loader.project_state([before]).apps.get_model(
            'prnt', 'CustomUser'
        )
        try:
            users.objects.create(username='spaces', email='   ')
            users.objects.create(username='empty', email=None)
            users.objects.create(username='valid', email='user@example.com')

            MigrationExecutor(connection).migrate([after])
            self.assertIsNone(users.objects.get(username='spaces').email)
            self.assertIsNone(users.objects.get(username='empty').email)
            self.assertEqual(
                users.objects.get(username='valid').email, 'user@example.com'
            )
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())


class ArticleModelTests(TestCase):
    """Verify article source constraints and Reader subscription relations."""

    def setUp(self):
        """Create article sources for the model tests."""
        self.journalist = Journalist.objects.create(name='Jordan Lee')
        self.publisher = Publisher.objects.create(name='Daily News')

    def test_independent_article_is_linked_to_journalist(self):
        """Create an unapproved independent article with an author."""
        article = Article.objects.create(
            title='Independent story',
            content='Article content',
            author=self.journalist,
        )

        self.assertEqual(article.author, self.journalist)
        self.assertIsNone(article.publisher)
        self.assertFalse(article.approved)
        self.assertIsNotNone(article.created_at)

    def test_publisher_article_is_linked_to_publisher(self):
        """Allow a publisher article without a journalist author."""
        article = Article.objects.create(
            title='Publisher story',
            content='Article content',
            publisher=self.publisher,
        )

        self.assertIsNone(article.author)
        self.assertEqual(article.publisher, self.publisher)

    def test_publisher_can_have_multiple_editors_and_journalists(self):
        """Allow a publisher to associate multiple profiles of each kind."""
        editors = [
            Editor.objects.create(name='Alex Morgan'),
            Editor.objects.create(name='Sam Taylor'),
        ]
        journalists = [
            Journalist.objects.create(name='Casey Jordan'),
            Journalist.objects.create(name='Riley Quinn'),
        ]

        self.publisher.editors.add(*editors)
        self.publisher.journalists.add(*journalists)

        self.assertCountEqual(self.publisher.editors.all(), editors)
        self.assertCountEqual(self.publisher.journalists.all(), journalists)

    def test_reader_can_subscribe_to_publishers_and_journalists(self):
        """Store multiple publisher and journalist subscriptions."""
        reader = CustomUser.objects.create_user(
            username='reader',
            password='test-password',
        )
        publishers = [
            Publisher.objects.create(name='Daily News'),
            Publisher.objects.create(name='City Times'),
        ]
        journalists = [
            Journalist.objects.create(name='Casey Jordan'),
            Journalist.objects.create(name='Riley Quinn'),
        ]

        reader.subscribed_publishers.add(*publishers)
        reader.subscribed_journalists.add(*journalists)

        self.assertCountEqual(reader.subscribed_publishers.all(), publishers)
        self.assertCountEqual(reader.subscribed_journalists.all(), journalists)

    def test_article_requires_at_least_one_source(self):
        """Reject missing sources while allowing both sources together."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Article.objects.create(
                    title='Invalid story', content='Article content'
                )
        article = Article.objects.create(
            title='Both sources',
            content='Article content',
            author=self.journalist,
            publisher=self.publisher,
        )
        self.assertEqual(article.publisher, self.publisher)


class PublisherManagementTests(TestCase):
    """Verify publisher management, profiles, and access restrictions."""

    def setUp(self):
        """Create users for each role and an existing publisher."""
        self.editor = CustomUser.objects.create_user(
            username='publisher-editor', role=CustomUser.Role.EDITOR
        )
        self.journalist = CustomUser.objects.create_user(
            username='publisher-journalist', role=CustomUser.Role.JOURNALIST
        )
        self.reader = CustomUser.objects.create_user(
            username='publisher-reader'
        )
        self.publisher = Publisher.objects.create(name='Existing publisher')

    def test_management_requires_editor_or_superuser(self):
        """Restrict publisher and profile pages to editors and superusers."""
        urls = [
            reverse('publisher_list'),
            reverse('publisher_detail', args=[self.publisher.pk]),
            reverse('publisher_create'),
            reverse('publisher_update', args=[self.publisher.pk]),
            reverse('publisher_delete', args=[self.publisher.pk]),
            reverse('profile_create', args=['editor']),
            reverse(
                'profile_update',
                args=['journalist', self.journalist.journalist_profile.pk],
            ),
        ]
        for url in urls:
            with self.subTest(url=url, user='anonymous'):
                self.assertEqual(self.client.get(url).status_code, 302)
            for user in (self.reader, self.journalist):
                with self.subTest(url=url, user=user.username):
                    self.client.force_login(user)
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(
                        self.client.post(url, {}).status_code, 403
                    )
                    self.client.logout()

        self.client.force_login(self.editor)
        self.assertContains(
            self.client.get(reverse('article_list')), 'Manage publishers'
        )
        self.assertEqual(
            self.client.get(reverse('publisher_list')).status_code, 200
        )
        superuser = CustomUser.objects.create_superuser(
            username='publisher-admin'
        )
        self.client.force_login(superuser)
        self.assertEqual(
            self.client.get(reverse('publisher_list')).status_code, 200
        )

    def test_create_and_update_publisher_memberships(self):
        """Persist publisher names and editor and journalist memberships."""
        self.client.force_login(self.editor)
        editor = self.editor.editor_profile
        journalist = self.journalist.journalist_profile
        response = self.client.post(reverse('publisher_create'), {
            'name': 'New publisher',
            'editors': [editor.pk],
            'journalists': [journalist.pk],
        })
        publisher = Publisher.objects.get(name='New publisher')
        self.assertRedirects(
            response, reverse('publisher_detail', args=[publisher.pk])
        )
        self.assertCountEqual(publisher.editors.all(), [editor])
        self.assertCountEqual(publisher.journalists.all(), [journalist])
        response = self.client.post(
            reverse('publisher_update', args=[publisher.pk]),
            {'name': 'Updated publisher', 'journalists': [journalist.pk]},
        )
        self.assertRedirects(
            response, reverse('publisher_detail', args=[publisher.pk])
        )
        publisher.refresh_from_db()
        self.assertEqual(publisher.name, 'Updated publisher')
        self.assertFalse(publisher.editors.exists())
        self.assertCountEqual(publisher.journalists.all(), [journalist])
        self.assertContains(self.client.get(response.url), journalist.name)

    def test_invalid_publisher_membership_is_rejected(self):
        """Reject publisher forms with nonexistent profile IDs."""
        self.client.force_login(self.editor)
        response = self.client.post(reverse('publisher_create'), {
            'name': 'Invalid publisher', 'editors': ['999999'],
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Publisher.objects.filter(name='Invalid publisher').exists()
        )

    def test_delete_requires_post_and_preserves_protected_publishers(self):
        """Confirm deletion and retain publishers referenced by articles."""
        self.client.force_login(self.editor)
        url = reverse('publisher_delete', args=[self.publisher.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(
            Publisher.objects.filter(pk=self.publisher.pk).exists()
        )
        Article.objects.create(
            title='Published article',
            content='Content',
            publisher=self.publisher,
        )
        response = self.client.post(url, follow=True)
        self.assertContains(
            response, 'cannot be deleted while it has articles'
        )
        self.assertTrue(
            Publisher.objects.filter(pk=self.publisher.pk).exists()
        )

        empty_publisher = Publisher.objects.create(name='Empty publisher')
        response = self.client.post(
            reverse('publisher_delete', args=[empty_publisher.pk])
        )
        self.assertRedirects(response, reverse('publisher_list'))
        self.assertFalse(
            Publisher.objects.filter(pk=empty_publisher.pk).exists()
        )

    def test_create_edit_profiles_and_validate_account_role(self):
        """Manage profiles and reject accounts with the wrong role."""
        self.client.force_login(self.editor)
        for kind, model in (('editor', Editor), ('journalist', Journalist)):
            with self.subTest(kind=kind):
                response = self.client.post(
                    reverse('profile_create', args=[kind]),
                    {'name': f'New {kind}', 'user': self.reader.pk},
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    model.objects.filter(name=f'New {kind}').exists()
                )
                response = self.client.post(
                    reverse('profile_create', args=[kind]),
                    {'name': f'New {kind}'},
                )
                self.assertRedirects(response, reverse('publisher_list'))
                profile = model.objects.get(name=f'New {kind}')
                response = self.client.post(
                    reverse('profile_update', args=[kind, profile.pk]),
                    {'name': f'Updated {kind}'},
                )
                self.assertRedirects(response, reverse('publisher_list'))
                profile.refresh_from_db()
                self.assertEqual(profile.name, f'Updated {kind}')
        self.assertEqual(
            self.client.get(
                reverse('profile_create', args=['other'])
            ).status_code,
            404,
        )

    def test_profile_link_requires_matching_available_account(self):
        """Reject an account already linked to another journalist profile."""
        self.client.force_login(self.editor)
        profile = Journalist.objects.create(name='Unlinked journalist')
        url = reverse('profile_update', args=['journalist', profile.pk])
        response = self.client.post(url, {
            'name': profile.name, 'user': self.journalist.pk,
        })
        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertIsNone(profile.user)

        existing_profile = self.journalist.journalist_profile
        existing_profile.user = None
        existing_profile.save()
        response = self.client.post(url, {
            'name': profile.name, 'user': self.journalist.pk,
        })
        self.assertRedirects(response, reverse('publisher_list'))
        profile.refresh_from_db()
        self.assertEqual(profile.user, self.journalist)

    def test_role_management_views_are_gone(self):
        """Keep legacy role-management routes unavailable."""
        with self.assertRaises(NoReverseMatch):
            reverse('user_role_list')
        with self.assertRaises(NoReverseMatch):
            reverse('user_role_update', args=[self.reader.pk])
        self.client.force_login(self.editor)
        response = self.client.get('/publishers/users/')
        self.assertEqual(response.status_code, 404)

    def test_editor_sees_no_admin_link_and_cannot_open_admin(self):
        """Keep normal editor accounts out of Django administration."""
        self.client.force_login(self.editor)
        self.assertFalse(self.editor.is_staff)
        response = self.client.get(reverse('publisher_list'))
        self.assertNotContains(response, '/admin/')
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        self.assertEqual(self.client.get('/admin/prnt/').status_code, 302)


class FixedRoleTests(TestCase):
    """Verify roles are fixed and no role grants admin access."""

    def test_role_cannot_change_after_creation(self):
        """Reject role changes without assigning a new group or profile."""
        user = CustomUser.objects.create_user(username='fixed')
        user.role = CustomUser.Role.EDITOR
        with self.assertRaises(ValidationError):
            user.save()
        user.refresh_from_db()
        self.assertEqual(user.role, CustomUser.Role.READER)
        self.assertFalse(user.groups.filter(name='Editor').exists())
        self.assertFalse(Editor.objects.filter(user=user).exists())

    def test_role_cannot_change_with_update_fields(self):
        """Reject role changes even during a partial save."""
        user = CustomUser.objects.create_user(username='fixed-fields')
        user.role = CustomUser.Role.JOURNALIST
        with self.assertRaises(ValidationError):
            user.save(update_fields=['role'])

    def test_only_superusers_are_staff(self):
        """Remove staff status from users while retaining superuser access."""
        editor = CustomUser.objects.create_user(
            username='ed', role=CustomUser.Role.EDITOR, is_staff=True
        )
        self.assertFalse(editor.is_staff)
        editor.is_staff = True
        editor.save()
        editor.refresh_from_db()
        self.assertFalse(editor.is_staff)
        root = CustomUser.objects.create_superuser(username='root-staff')
        self.assertTrue(root.is_staff)

    def test_admin_shows_role_read_only_for_existing_accounts(self):
        """Prevent changing an existing account's role through Django admin."""
        root = CustomUser.objects.create_superuser(username='root-admin')
        user = CustomUser.objects.create_user(username='target')
        self.client.force_login(root)
        response = self.client.get(
            reverse('admin:prnt_customuser_change', args=[user.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('role', response.context['adminform'].form.fields)


class RoleSubscriptionInvariantTests(TestCase):
    """Verify role-specific subscription and profile relations."""

    def test_editors_cannot_add_subscriptions_from_either_side(self):
        """Reject editor subscriptions through both relation managers."""
        publisher = Publisher.objects.create(name='Publisher')
        journalist_profile = Journalist.objects.create(name='Journalist')
        user = CustomUser.objects.create_user(
            username='editor',
            role=CustomUser.Role.EDITOR,
        )
        for relation, target in (
            (user.subscribed_publishers, publisher),
            (user.subscribed_journalists, journalist_profile),
            (publisher.subscribers, user),
            (journalist_profile.subscribers, user),
        ):
            with self.subTest(relation=relation):
                with self.assertRaises(ValidationError):
                    with transaction.atomic():
                        relation.add(target)
        self.assertFalse(user.subscribed_publishers.exists())
        self.assertFalse(user.subscribed_journalists.exists())

    def test_journalists_cannot_add_subscriptions_from_either_side(self):
        """Reject journalist subscriptions through both relation managers."""
        publisher = Publisher.objects.create(name='Publisher')
        other = Journalist.objects.create(name='Other')
        user = CustomUser.objects.create_user(
            username='sub-journalist', role=CustomUser.Role.JOURNALIST
        )
        for relation, target in (
            (user.subscribed_publishers, publisher),
            (user.subscribed_journalists, other),
            (publisher.subscribers, user),
            (other.subscribers, user),
        ):
            with self.subTest(relation=relation):
                with self.assertRaises(ValidationError):
                    with transaction.atomic():
                        relation.add(target)

    def test_legacy_journalist_subscriptions_are_hidden_and_cleared(self):
        """Hide legacy non-reader subscriptions and clear them on user save."""
        publisher = Publisher.objects.create(name='Publisher')
        other = Journalist.objects.create(name='Other')
        user = CustomUser.objects.create_user(
            username='legacy-journalist', role=CustomUser.Role.JOURNALIST
        )
        user.subscribed_publishers.through.objects.create(
            customuser=user, publisher=publisher
        )
        user.subscribed_journalists.through.objects.create(
            customuser=user, journalist=other
        )
        data = UserSerializer(user).data
        self.assertEqual(data['subscribed_publishers'], [])
        self.assertEqual(data['subscribed_journalists'], [])
        self.client.force_login(user)
        self.assertFalse(user.subscribed_publishers.exists())
        self.assertFalse(user.subscribed_journalists.exists())

    def test_migration_removes_only_journalist_subscription_links(self):
        """Remove journalist links while preserving reader subscriptions."""
        publisher = Publisher.objects.create(name='Publisher')
        other = Journalist.objects.create(name='Other')
        reader = CustomUser.objects.create_user(username='legacy-reader')
        journalist = CustomUser.objects.create_user(
            username='legacy-journalist', role=CustomUser.Role.JOURNALIST
        )
        reader.subscribed_publishers.add(publisher)
        reader.subscribed_journalists.add(other)
        journalist.subscribed_publishers.through.objects.create(
            customuser=journalist, publisher=publisher
        )
        journalist.subscribed_journalists.through.objects.create(
            customuser=journalist, journalist=other
        )
        migration = import_module(
            'prnt.migrations.0006_remove_journalist_subscriptions'
        )
        migration.remove_journalist_subscriptions(
            apps, SimpleNamespace(connection=connection)
        )
        self.assertFalse(journalist.subscribed_publishers.exists())
        self.assertFalse(journalist.subscribed_journalists.exists())
        self.assertTrue(reader.subscribed_publishers.filter(pk=publisher.pk))
        self.assertTrue(reader.subscribed_journalists.filter(pk=other.pk))

    def test_editor_account_has_no_subscriptions_or_articles(self):
        """Create an editor without subscriptions or authored articles."""
        user = CustomUser.objects.create_user(
            username='role-editor', role=CustomUser.Role.EDITOR
        )
        self.assertTrue(user.editor_profile)
        self.assertFalse(user.subscribed_publishers.exists())
        self.assertFalse(user.subscribed_journalists.exists())
        self.assertIsNone(user.published_articles)


class ReaderSubscriptionTests(TestCase):
    """Verify reader-managed subscriptions and their effect on the API feed."""

    def setUp(self):
        """Create readers, sources, approved articles, and hidden drafts."""
        self.reader = CustomUser.objects.create_user(username='feed-reader')
        self.journalist = CustomUser.objects.create_user(
            username='feed-journalist', role=CustomUser.Role.JOURNALIST
        )
        self.editor = CustomUser.objects.create_user(
            username='feed-editor', role=CustomUser.Role.EDITOR
        )
        self.publisher = Publisher.objects.create(name='Feed publisher')
        self.other_publisher = Publisher.objects.create(name='Other publisher')
        self.profile = self.journalist.journalist_profile
        self.journalist_article = Article.objects.create(
            title='Journalist story', content='Content',
            author=self.profile, approved=True,
        )
        self.publisher_article = Article.objects.create(
            title='Publisher story', content='Content',
            publisher=self.publisher, approved=True,
        )
        Article.objects.create(
            title='Draft', content='Content', author=self.profile,
        )
        Article.objects.create(
            title='Unsubscribed story', content='Content',
            publisher=self.other_publisher, approved=True,
        )

    def test_reader_updates_subscriptions_and_api_feed(self):
        """Check selections, article redirects, and the subscriber feed."""
        self.client.force_login(self.reader)
        url = reverse('subscription_manage')
        self.assertContains(
            self.client.get(reverse('article_list')), 'Subscriptions'
        )
        self.assertContains(self.client.get(url), self.publisher.name)
        response = self.client.post(url, {
            'subscribed_publishers': [self.publisher.pk],
            'subscribed_journalists': [self.profile.pk],
        })
        self.assertRedirects(response, reverse('article_list'))
        self.assertCountEqual(
            self.reader.subscribed_publishers.all(), [self.publisher]
        )
        self.assertCountEqual(
            self.reader.subscribed_journalists.all(), [self.profile]
        )
        response = self.client.get(url)
        self.assertContains(response, ' checked', count=2)
        self.assertIn(self.publisher.pk, [
            item.pk for item in response.context['form'].initial[
                'subscribed_publishers'
            ]
        ])
        self.assertIn(self.profile.pk, [
            item.pk for item in response.context['form'].initial[
                'subscribed_journalists'
            ]
        ])
        api = APIClient()
        token = Token.objects.create(user=self.reader)
        api.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = api.get(reverse('api-article-subscribed'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item['id'] for item in response.data},
            {self.journalist_article.pk, self.publisher_article.pk},
        )

        self.assertRedirects(
            self.client.post(url, {}), reverse('article_list')
        )
        self.assertEqual(api.get(reverse('api-article-subscribed')).data, [])

    def test_invalid_selection_preserves_existing_subscriptions(self):
        """Preserve subscriptions and show errors for invalid selections."""
        self.reader.subscribed_publishers.add(self.publisher)
        self.client.force_login(self.reader)
        response = self.client.post(reverse('subscription_manage'), {
            'subscribed_publishers': ['999999'],
            'subscribed_journalists': [self.profile.pk],
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertCountEqual(
            self.reader.subscribed_publishers.all(), [self.publisher]
        )
        self.assertFalse(self.reader.subscribed_journalists.exists())

    def test_subscription_management_excludes_non_readers(self):
        """Deny subscription management to anonymous and non-reader users."""
        url = reverse('subscription_manage')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, {
                'subscribed_publishers': [self.publisher.pk],
            }).status_code,
            403,
        )
        self.assertFalse(self.editor.subscribed_publishers.exists())

        self.client.force_login(self.journalist)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(
            self.client.get(reverse('article_list')), 'Subscriptions'
        )
        response = self.client.post(url, {
            'subscribed_publishers': [self.publisher.pk],
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.journalist.subscribed_publishers.exists())


class NewsletterAccessTests(TestCase):
    """Verify article and newsletter workflows across application roles."""

    def setUp(self):
        """Create accounts, approved and draft articles, and a newsletter."""
        user_model = get_user_model()
        self.journalist_user = user_model.objects.create_user(
            username='journalist',
            password='test-password',
            role=CustomUser.Role.JOURNALIST,
        )
        self.journalist = Journalist.objects.get(user=self.journalist_user)
        self.other_journalist = Journalist.objects.create(
            name='Taylor Morgan',
        )
        self.editor_user = user_model.objects.create_user(
            username='editor',
            password='test-password',
            role=CustomUser.Role.EDITOR,
        )
        self.editor = Editor.objects.get(user=self.editor_user)
        self.reader_user = user_model.objects.create_user(
            username='reader',
            password='test-password',
        )
        self.article = Article.objects.create(
            title='Approved story',
            content='Article content',
            author=self.journalist,
            approved=True,
        )
        self.unapproved_article = Article.objects.create(
            title='Unapproved story',
            content='Draft content',
            author=self.journalist,
        )
        self.newsletter = Newsletter.objects.create(
            title='Weekly briefing',
            description='Top stories',
            author=self.journalist,
        )
        self.newsletter.articles.add(self.article)

    def test_newsletters_only_accept_approved_articles(self):
        """Exclude and reject drafts in both roles' newsletter forms."""
        self.client.force_login(self.journalist_user)
        response = self.client.get(reverse('newsletter_create'))
        self.assertContains(response, self.article.title)
        self.assertNotContains(response, self.unapproved_article.title)

        response = self.client.post(
            reverse('newsletter_create'),
            {
                'title': 'Sneaky briefing',
                'articles': [self.unapproved_article.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Newsletter.objects.filter(title='Sneaky briefing').exists()
        )

        response = self.client.post(
            reverse('newsletter_update', args=[self.newsletter.pk]),
            {
                'title': 'Weekly briefing',
                'articles': [self.article.pk, self.unapproved_article.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.newsletter.articles.count(), 1)

        self.client.force_login(self.editor_user)
        response = self.client.get(
            reverse('newsletter_update', args=[self.newsletter.pk])
        )
        self.assertNotContains(response, self.unapproved_article.title)

    def test_model_layer_rejects_unapproved_newsletter_articles(self):
        """Reject draft links through either many-to-many relation manager."""
        with self.assertRaises(ValidationError):
            with transaction.atomic():
                self.newsletter.articles.add(self.unapproved_article)
        with self.assertRaises(ValidationError):
            with transaction.atomic():
                self.unapproved_article.newsletters.add(self.newsletter)
        self.assertEqual(self.newsletter.articles.count(), 1)

    def test_newsletter_hides_legacy_unapproved_articles(self):
        """Hide legacy draft links from journalist and editor detail pages."""
        self.newsletter.articles.through.objects.create(
            newsletter=self.newsletter, article=self.unapproved_article
        )
        for user in (self.journalist_user, self.editor_user):
            self.client.force_login(user)
            response = self.client.get(
                reverse('newsletter_detail', args=[self.newsletter.pk])
            )
            self.assertContains(response, self.article.title)
            self.assertNotContains(response, self.unapproved_article.title)

    def test_shared_navigation_shows_role_appropriate_links(self):
        """Show each user's role and the navigation links available to them."""
        self.client.force_login(self.reader_user)
        response = self.client.get(reverse('article_list'))
        self.assertContains(response, 'reader (Reader)')
        self.assertContains(response, 'Articles')
        self.assertNotContains(response, 'Create article')
        self.assertContains(response, 'Newsletters')
        self.assertContains(response, 'Log out')
        self.assertNotContains(response, 'Review articles')
        self.assertNotContains(response, 'Create newsletter')

        self.client.force_login(self.journalist_user)
        response = self.client.get(reverse('article_list'))
        self.assertContains(response, 'journalist (Journalist)')
        self.assertContains(response, 'Create article')
        self.assertNotContains(response, 'Create newsletter')
        response = self.client.get(reverse('newsletter_list'))
        self.assertContains(response, 'Create newsletter')

        self.client.force_login(self.editor_user)
        response = self.client.get(reverse('article_list'))
        self.assertContains(response, 'editor (Editor)')
        self.assertContains(response, 'Review articles')
        self.assertNotContains(response, 'Create article')
        self.assertNotContains(response, 'Create newsletter')

    def test_journalist_chooses_independent_or_own_publisher(self):
        """Limit article publisher choices to the journalist's memberships."""
        member = Publisher.objects.create(name='Member Press')
        member.journalists.add(self.journalist)
        other = Publisher.objects.create(name='Other Press')
        self.client.force_login(self.journalist_user)

        response = self.client.get(reverse('article_create'))
        self.assertContains(response, 'Independent (no publisher)')
        self.assertContains(response, 'Member Press')
        self.assertNotContains(response, 'Other Press')

        response = self.client.post(
            reverse('article_create'),
            {'title': 'Press story', 'content': 'Body',
             'publisher': member.pk},
        )
        article = Article.objects.get(title='Press story')
        self.assertRedirects(
            response, reverse('article_detail', args=[article.pk])
        )
        self.assertEqual(article.author, self.journalist)
        self.assertEqual(article.publisher, member)

        response = self.client.post(
            reverse('article_create'),
            {'title': 'Bad press', 'content': 'Body', 'publisher': other.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Article.objects.filter(title='Bad press').exists())

        self.client.post(
            reverse('article_update', args=[article.pk]),
            {'title': 'Press story', 'content': 'Body', 'publisher': ''},
        )
        article.refresh_from_db()
        self.assertIsNone(article.publisher)

    def test_journalist_can_create_an_article_for_review(self):
        """Create an independent draft under the current journalist."""
        self.client.force_login(self.journalist_user)

        response = self.client.post(
            reverse('article_create'),
            {'title': 'New report', 'content': 'Article body'},
        )

        article = Article.objects.get(title='New report')
        self.assertRedirects(
            response,
            reverse('article_detail', args=[article.pk]),
        )
        self.assertEqual(article.author, self.journalist)
        self.assertIsNone(article.publisher)
        self.assertFalse(article.approved)

    def test_only_journalists_can_create_articles(self):
        """Deny article creation to reader and editor accounts."""
        for user in (self.reader_user, self.editor_user):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse('article_create'))
                self.assertEqual(response.status_code, 403)
                response = self.client.post(
                    reverse('article_create'),
                    {'title': 'Not allowed', 'content': 'Article body'},
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(Article.objects.filter(title='Not allowed').exists())

    def test_readers_can_view_newsletters_and_only_approved_articles(self):
        """Show readers newsletters and published articles but not drafts."""
        self.client.force_login(self.reader_user)
        response = self.client.get(reverse('newsletter_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.newsletter.title)

        response = self.client.get(
            reverse('newsletter_detail', args=[self.newsletter.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.article.title)
        self.assertNotContains(response, self.unapproved_article.title)

        response = self.client.get(reverse('article_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.article.title)
        self.assertNotContains(response, self.unapproved_article.title)

    def test_only_journalists_can_create_newsletters(self):
        """Deny anonymous and reader access to newsletter creation."""
        response = self.client.get(reverse('newsletter_create'))
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.reader_user)
        response = self.client.get(reverse('newsletter_create'))
        self.assertEqual(response.status_code, 403)

    def test_empty_newsletter_submission_shows_required_errors(self):
        """Show required errors for journalists and deny editor creation."""
        self.client.force_login(self.journalist_user)

        response = self.client.post(reverse('newsletter_create'), {})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
        self.assertFalse(Newsletter.objects.filter(title='').exists())

        self.client.force_login(self.editor_user)
        response = self.client.get(reverse('newsletter_create'))
        self.assertEqual(response.status_code, 403)

    def test_journalist_can_create_and_update_newsletters(self):
        """Allow journalists to create and edit only their own newsletters."""
        self.client.force_login(self.journalist_user)
        response = self.client.post(
            reverse('newsletter_create'),
            {
                'title': 'Journalist briefing',
                'description': 'A reporter-curated issue',
                'articles': [self.article.pk],
            },
        )
        newsletter = Newsletter.objects.get(title='Journalist briefing')
        self.assertEqual(newsletter.author, self.journalist)
        self.assertEqual(response.status_code, 302)

        response = self.client.post(
            reverse('newsletter_update', args=[self.newsletter.pk]),
            {
                'title': 'Updated briefing',
                'description': 'Updated by its author',
                'articles': [self.article.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.newsletter.refresh_from_db()
        self.assertEqual(self.newsletter.title, 'Updated briefing')

        other_newsletter = Newsletter.objects.create(
            title='Other briefing',
            description='Owned by another journalist',
            author=self.other_journalist,
        )
        response = self.client.post(
            reverse('newsletter_update', args=[other_newsletter.pk]),
            {
                'title': 'Updated by a journalist',
                'description': 'Journalists can edit newsletters',
                'articles': [self.article.pk],
            },
        )
        self.assertEqual(response.status_code, 403)
        other_newsletter.refresh_from_db()
        self.assertEqual(
            other_newsletter.title,
            'Other briefing',
        )

    def test_editor_can_edit_but_not_create_newsletters(self):
        """Allow editors to edit content and authors but not create issues."""
        self.client.force_login(self.editor_user)
        response = self.client.post(
            reverse('newsletter_create'),
            {'title': 'Editor briefing'},
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            reverse('newsletter_update', args=[self.newsletter.pk]),
            {
                'title': 'Edited briefing',
                'description': 'Edited by an editor',
                'author': self.other_journalist.pk,
                'articles': [self.article.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.newsletter.refresh_from_db()
        self.assertEqual(self.newsletter.title, 'Edited briefing')
        self.assertEqual(self.newsletter.author, self.other_journalist)

    def test_journalist_can_delete_only_own_newsletter(self):
        """Require author ownership and confirmation; preserve articles."""
        other_newsletter = Newsletter.objects.create(
            title='Another journalist', author=self.other_journalist,
        )
        self.client.force_login(self.journalist_user)
        own_url = reverse('newsletter_delete', args=[self.newsletter.pk])
        other_url = reverse('newsletter_delete', args=[other_newsletter.pk])
        self.assertContains(
            self.client.get(
                reverse('newsletter_detail', args=[self.newsletter.pk])
            ),
            own_url,
        )
        self.assertNotContains(
            self.client.get(reverse('newsletter_detail', args=[
                other_newsletter.pk
            ])),
            other_url,
        )
        self.assertEqual(self.client.get(other_url).status_code, 403)
        self.assertEqual(self.client.post(other_url).status_code, 403)
        self.assertTrue(
            Newsletter.objects.filter(pk=other_newsletter.pk).exists()
        )
        self.assertEqual(self.client.get(own_url).status_code, 200)
        self.assertTrue(
            Newsletter.objects.filter(pk=self.newsletter.pk).exists()
        )
        self.assertEqual(self.client.put(own_url).status_code, 405)
        self.assertRedirects(
            self.client.post(own_url), reverse('newsletter_list')
        )
        self.assertFalse(
            Newsletter.objects.filter(pk=self.newsletter.pk).exists()
        )
        self.assertTrue(Article.objects.filter(pk=self.article.pk).exists())

    def test_editor_can_delete_newsletter_after_confirmation(self):
        """Let editors confirm deletion without deleting linked articles."""
        self.client.force_login(self.editor_user)
        detail_url = reverse('newsletter_detail', args=[self.newsletter.pk])
        delete_url = reverse('newsletter_delete', args=[self.newsletter.pk])
        response = self.client.get(reverse('newsletter_list'))
        self.assertContains(response, detail_url)
        response = self.client.get(detail_url)
        self.assertContains(response, delete_url)
        self.assertContains(response, 'Delete newsletter')

        response = self.client.get(delete_url)
        self.assertContains(response, 'Delete Weekly briefing?')
        self.assertContains(response, detail_url)
        self.assertTrue(
            Newsletter.objects.filter(pk=self.newsletter.pk).exists()
        )
        self.assertEqual(self.client.put(delete_url).status_code, 405)
        self.assertRedirects(
            self.client.post(delete_url), reverse('newsletter_list')
        )
        self.assertFalse(
            Newsletter.objects.filter(pk=self.newsletter.pk).exists()
        )
        self.assertTrue(Article.objects.filter(pk=self.article.pk).exists())

    def test_reader_cannot_delete_newsletters(self):
        """Deny readers deletion even if granted the model permission."""
        url = reverse('newsletter_delete', args=[self.newsletter.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.force_login(self.reader_user)
        self.assertNotContains(
            self.client.get(
                reverse('newsletter_detail', args=[self.newsletter.pk])
            ),
            url,
        )
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.reader_user.user_permissions.add(
            Permission.objects.get(codename='delete_newsletter')
        )
        self.client.force_login(self.reader_user)
        self.assertNotContains(
            self.client.get(
                reverse('newsletter_detail', args=[self.newsletter.pk])
            ),
            url,
        )
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(
            Newsletter.objects.filter(pk=self.newsletter.pk).exists()
        )


class ArticleReviewAccessTests(TestCase):
    """Verify article review and approval require the Editor role."""

    def setUp(self):
        """Create role accounts and approved and pending articles."""
        self.editor = get_user_model().objects.create_user(
            username='review-editor',
            password='test-password',
            role=CustomUser.Role.EDITOR,
        )
        self.group_editor = get_user_model().objects.create_user(
            username='group-editor',
            password='test-password',
        )
        self.group_editor.groups.add(Group.objects.get(name='Editor'))
        self.reader = get_user_model().objects.create_user(
            username='review-reader',
            password='test-password',
        )
        self.journalist_user = get_user_model().objects.create_user(
            username='review-journalist',
            password='test-password',
            role=CustomUser.Role.JOURNALIST,
        )
        journalist = Journalist.objects.create(name='Jordan Lee')
        self.pending_article = Article.objects.create(
            title='Pending article',
            content='Awaiting editor review',
            author=journalist,
        )
        self.approved_article = Article.objects.create(
            title='Published article',
            content='Already approved',
            author=journalist,
            approved=True,
        )

    def test_journalist_cannot_publish_own_independent_article(self):
        """Deny independent self-approval even with Editor-group membership."""
        journalist = Journalist.objects.get(user=self.journalist_user)
        article = Article.objects.create(
            title='Independent draft', content='Body', author=journalist
        )
        url = reverse('article_publish', args=[article.pk])
        for editor_group in (False, True):
            with self.subTest(editor_group=editor_group):
                if editor_group:
                    self.journalist_user.groups.add(
                        Group.objects.get(name='Editor')
                    )
                self.client.force_login(self.journalist_user)
                response = self.client.get(
                    reverse('article_detail', args=[article.pk])
                )
                self.assertNotContains(response, 'Publish article')
                self.assertNotContains(response, 'Review articles')
                with patch('prnt.signals.deliver_approved_article') as deliver:
                    with self.captureOnCommitCallbacks(execute=True):
                        response = self.client.post(url)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(
                        self.client.post(
                            reverse('article_approve', args=[article.pk])
                        ).status_code,
                        403,
                    )
                    deliver.assert_not_called()
        article.refresh_from_db()
        self.assertFalse(article.approved)
        self.client.force_login(self.reader)
        self.assertEqual(
            self.client.get(
                reverse('article_detail', args=[article.pk])
            ).status_code,
            404,
        )

    def test_journalist_cannot_approve_with_article_form(self):
        """Ignore an approval field submitted with an article edit."""
        journalist = Journalist.objects.get(user=self.journalist_user)
        article = Article.objects.create(
            title='Independent draft', content='Body', author=journalist
        )
        self.client.force_login(self.journalist_user)
        response = self.client.post(
            reverse('article_update', args=[article.pk]),
            {
                'title': article.title,
                'content': article.content,
                'approved': 'on',
            },
        )
        self.assertRedirects(
            response, reverse('article_detail', args=[article.pk])
        )
        article.refresh_from_db()
        self.assertFalse(article.approved)

    def test_publish_rejects_other_authors_and_publisher_articles(self):
        """Reject journalist and reader requests to the publish route."""
        journalist = Journalist.objects.get(user=self.journalist_user)
        publisher = Publisher.objects.create(name='Review publisher')
        associated = Article.objects.create(
            title='Publisher draft', content='Body', author=journalist,
            publisher=publisher,
        )
        own_url = reverse('article_publish', args=[associated.pk])
        other_url = reverse('article_publish', args=[self.pending_article.pk])
        self.client.force_login(self.journalist_user)
        self.assertNotContains(
            self.client.get(reverse('article_detail', args=[associated.pk])),
            'Publish article',
        )
        self.assertEqual(self.client.post(own_url).status_code, 403)
        self.assertEqual(self.client.post(other_url).status_code, 403)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(own_url).status_code, 403)
        associated.refresh_from_db()
        self.pending_article.refresh_from_db()
        self.assertFalse(associated.approved)
        self.assertFalse(self.pending_article.approved)

    def test_assigning_publisher_after_publication_requires_review(self):
        """Return approved articles to review when assigned a publisher."""
        journalist = Journalist.objects.get(user=self.journalist_user)
        publisher = Publisher.objects.create(name='Review publisher')
        publisher.journalists.add(journalist)
        article = Article.objects.create(
            title='Published independent', content='Body', author=journalist,
            approved=True,
        )
        self.client.force_login(self.journalist_user)
        response = self.client.post(
            reverse('article_update', args=[article.pk]),
            {'title': article.title, 'content': article.content,
             'publisher': publisher.pk},
        )
        self.assertRedirects(
            response, reverse('article_detail', args=[article.pk])
        )
        article.refresh_from_db()
        self.assertEqual(article.publisher, publisher)
        self.assertFalse(article.approved)
        self.assertEqual(
            self.client.post(
                reverse('article_publish', args=[article.pk])
            ).status_code,
            403,
        )

    def test_editor_role_can_review_and_approve_articles(self):
        """Show pending articles to editors and approve them only via POST."""
        self.client.force_login(self.editor)

        response = self.client.get(reverse('article_review_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.pending_article.title)
        self.assertNotContains(response, self.approved_article.title)

        response = self.client.get(
            reverse('article_approve', args=[self.pending_article.pk])
        )
        self.assertEqual(response.status_code, 405)

        response = self.client.post(
            reverse('article_approve', args=[self.pending_article.pk])
        )

        self.assertRedirects(response, reverse('article_review_list'))
        self.pending_article.refresh_from_db()
        self.assertTrue(self.pending_article.approved)

    def test_article_edit_and_delete_limited_to_editors_and_author(self):
        """Restrict article management to editors or the journalist author."""
        own = Article.objects.create(
            title='Own article',
            content='Own body',
            author=Journalist.objects.get(user=self.journalist_user),
        )
        edit_url = reverse('article_update', args=[own.pk])
        delete_url = reverse('article_delete', args=[own.pk])

        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(edit_url).status_code, 403)

        self.client.force_login(self.journalist_user)
        other_edit = reverse('article_update', args=[self.pending_article.pk])
        self.assertEqual(self.client.get(other_edit).status_code, 403)
        response = self.client.post(
            edit_url, {'title': 'Renamed', 'content': 'New body'}
        )
        self.assertRedirects(
            response, reverse('article_detail', args=[own.pk])
        )
        own.refresh_from_db()
        self.assertEqual(own.title, 'Renamed')

        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        self.assertRedirects(
            self.client.post(delete_url), reverse('article_list')
        )
        self.assertFalse(Article.objects.filter(pk=own.pk).exists())

    def test_editor_group_without_editor_role_cannot_review_or_approve(self):
        """Deny approval when group membership lacks the Editor role."""
        self.assertTrue(
            self.group_editor.groups.filter(name='Editor').exists()
        )
        self.client.force_login(self.group_editor)

        response = self.client.get(reverse('article_review_list'))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            reverse('article_approve', args=[self.pending_article.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.pending_article.refresh_from_db()
        self.assertFalse(self.pending_article.approved)

    def test_editor_can_approve_using_legacy_publish_route(self):
        """Allow the Editor role to use the retained publication route."""
        self.client.force_login(self.editor)
        response = self.client.post(
            reverse('article_publish', args=[self.pending_article.pk])
        )
        self.assertRedirects(
            response, reverse('article_detail', args=[self.pending_article.pk])
        )
        self.pending_article.refresh_from_db()
        self.assertTrue(self.pending_article.approved)

    def test_admin_approval_field_requires_editor_role(self):
        """Allow only Editor-role superusers to change approval in admin."""
        for role, expected in (
            (CustomUser.Role.JOURNALIST, False),
            (CustomUser.Role.EDITOR, True),
        ):
            with self.subTest(role=role):
                admin_user = get_user_model().objects.create_superuser(
                    username=f'approval-admin-{role}', role=role
                )
                article = Article.objects.create(
                    title=f'Admin draft {role}', content='Body',
                    author=Journalist.objects.get(user=self.journalist_user),
                )
                self.client.force_login(admin_user)
                response = self.client.post(
                    reverse('admin:prnt_article_change', args=[article.pk]),
                    {'title': article.title, 'content': article.content,
                     'author': article.author_id,
                     'approved': 'on', '_save': 'Save'},
                )
                self.assertEqual(response.status_code, 302)
                article.refresh_from_db()
                self.assertEqual(article.approved, expected)

    def test_non_editors_cannot_review_or_approve_articles(self):
        """Deny review and approval to readers and journalists."""
        for user in (self.reader, self.journalist_user):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse('article_review_list'))
                self.assertEqual(response.status_code, 403)

                response = self.client.post(
                    reverse(
                        'article_approve',
                        args=[self.pending_article.pk],
                    )
                )
                self.assertEqual(response.status_code, 403)

        self.client.logout()
        response = self.client.get(reverse('article_review_list'))
        self.assertEqual(response.status_code, 302)

        self.pending_article.refresh_from_db()
        self.assertFalse(self.pending_article.approved)


class CustomUserRoleTests(TestCase):
    """Verify role groups, permissions, and profile relationships."""

    def test_recreated_role_group_receives_permissions(self):
        """Restore journalist permissions when its role group is recreated."""
        Group.objects.get(name='Journalist').delete()
        user = get_user_model().objects.create_user(
            username='new-journalist',
            role=CustomUser.Role.JOURNALIST,
        )

        self.assertTrue(user.has_perm('prnt.add_article'))
        self.assertTrue(user.has_perm('prnt.add_newsletter'))

    def test_partial_save_uses_persisted_role(self):
        """Keep group and profile assignment aligned with the stored role."""
        user = get_user_model().objects.create_user(username='partial-save')
        user.role = CustomUser.Role.JOURNALIST
        user.first_name = 'Updated'
        user.save(update_fields=['first_name'])

        user.refresh_from_db()
        self.assertEqual(user.role, CustomUser.Role.READER)
        self.assertEqual(
            set(user.groups.values_list('name', flat=True)), {'Reader'}
        )
        self.assertFalse(Journalist.objects.filter(user=user).exists())

    def test_roles_assign_the_expected_group_permissions(self):
        """Assign role-specific content permissions without staff access."""
        user_model = get_user_model()
        role_expectations = (
            (
                CustomUser.Role.READER,
                {'view_article', 'view_newsletter'},
                False,
            ),
            (
                CustomUser.Role.EDITOR,
                {
                    'view_article',
                    'change_article',
                    'delete_article',
                    'view_newsletter',
                    'change_newsletter',
                    'delete_newsletter',
                },
                False,
            ),
            (
                CustomUser.Role.JOURNALIST,
                {
                    'add_article',
                    'view_article',
                    'change_article',
                    'delete_article',
                    'add_newsletter',
                    'view_newsletter',
                    'change_newsletter',
                    'delete_newsletter',
                },
                False,
            ),
        )
        all_permissions = {
            'add_article',
            'view_article',
            'change_article',
            'delete_article',
            'add_newsletter',
            'view_newsletter',
            'change_newsletter',
            'delete_newsletter',
        }

        for role, expected_permissions, _staff in role_expectations:
            with self.subTest(role=role):
                user = user_model.objects.create_user(
                    username=role,
                    password='test-password',
                    role=role,
                )
                self.assertFalse(user.is_staff)
                self.assertEqual(
                    set(user.groups.values_list('name', flat=True)),
                    {user.get_role_display()},
                )
                for codename in all_permissions:
                    self.assertEqual(
                        user.has_perm(f'prnt.{codename}'),
                        codename in expected_permissions,
                    )

    def test_no_role_can_access_django_admin(self):
        """Deny ordinary accounts of every role access to article admin."""
        article_admin_url = reverse('admin:prnt_article_changelist')
        for role in CustomUser.Role.values:
            with self.subTest(role=role):
                user = get_user_model().objects.create_user(
                    username=f'admin-{role}',
                    password='test-password',
                    role=role,
                )
                self.client.force_login(user)
                response = self.client.get(article_admin_url)
                self.assertEqual(response.status_code, 302)

    def test_journalist_content_is_linked_through_profile(self):
        """Expose a journalist's authored content via the account profile."""
        user = get_user_model().objects.create_user(
            username='role-relations',
            password='test-password',
            role=CustomUser.Role.JOURNALIST,
        )
        profile = Journalist.objects.get(user=user)
        article = Article.objects.create(
            title='Independent story',
            content='Article content',
            author=profile,
        )
        newsletter = Newsletter.objects.create(
            title='Independent briefing',
            author=profile,
        )
        self.assertIn(article, user.published_articles.all())
        self.assertIn(newsletter, user.published_newsletters.all())

        reader = get_user_model().objects.create_user(username='plain')
        self.assertIsNone(reader.published_articles)
        self.assertIsNone(reader.published_newsletters)


class ArticleApprovalNotificationTests(TestCase):
    """Verify article approval emails and API notifications."""

    def setUp(self):
        """Create a draft and a reader following its journalist author."""
        self.journalist = Journalist.objects.create(name='Jordan Lee')
        self.subscriber = get_user_model().objects.create_user(
            username='subscriber',
            password='test-password',
            email='reader@example.com',
        )
        self.article = Article.objects.create(
            title='Approval notification',
            content='Article body',
            author=self.journalist,
        )
        self.subscriber.subscribed_journalists.add(self.journalist)

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        APPROVED_ARTICLE_API_URL='http://127.0.0.1:8000/api/approved/',
        APPROVED_ARTICLE_API_TOKEN='test-callback-token',
    )
    def test_journalist_approval_emails_subscribers_and_posts_once(self):
        """Notify followers once when a journalist's article is approved."""
        with patch('prnt.signals.requests.post') as post:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                self.article.approved = True
                self.article.save(update_fields=['approved'])
                self.article.title = 'Updated after approval'
                self.article.save(update_fields=['title'])

            self.assertEqual(len(callbacks), 1)
            post.assert_called_once_with(
                'http://127.0.0.1:8000/api/approved/',
                json={
                    'id': self.article.pk,
                    'title': 'Updated after approval',
                    'content': 'Article body',
                    'source': 'journalist',
                    'source_name': self.journalist.name,
                },
                headers={'Authorization': 'Token test-callback-token'},
                timeout=5,
            )

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].bcc,
            ['reader@example.com'],
        )
        self.assertIn('Updated after approval', mail.outbox[0].body)

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        APPROVED_ARTICLE_API_URL='http://127.0.0.1:8000/api/approved/',
        APPROVED_ARTICLE_API_TOKEN='test-callback-token',
    )
    def test_publisher_approval_emails_publisher_subscribers(self):
        """Notify publisher subscribers after an article is approved."""
        publisher = Publisher.objects.create(name='Daily News')
        subscriber = get_user_model().objects.create_user(
            username='publisher-subscriber',
            password='test-password',
            email='publisher-reader@example.com',
        )
        subscriber.subscribed_publishers.add(publisher)
        article = Article.objects.create(
            title='Publisher article',
            content='Publisher article body',
            publisher=publisher,
        )

        with patch('prnt.signals.requests.post') as post:
            with self.captureOnCommitCallbacks(execute=True):
                article.approved = True
                article.save(update_fields=['approved'])

        post.assert_called_once()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].bcc,
            ['publisher-reader@example.com'],
        )

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        APPROVED_ARTICLE_API_TOKEN='',
    )
    def test_article_for_publisher_notifies_both_followings(self):
        """Notify reader followers of either source, excluding non-readers."""
        publisher = Publisher.objects.create(name='Daily News')
        user_model = get_user_model()
        for name, relation, target in (
            ('follows-pub', 'subscribed_publishers', publisher),
            ('follows-journalist', 'subscribed_journalists', self.journalist),
        ):
            follower = user_model.objects.create_user(
                username=name, email=f'{name}@example.com'
            )
            getattr(follower, relation).add(target)
        legacy = user_model.objects.create_user(
            username='legacy-follower', role=CustomUser.Role.JOURNALIST,
            email='legacy@example.com',
        )
        legacy.subscribed_publishers.through.objects.create(
            customuser=legacy, publisher=publisher
        )
        legacy.subscribed_journalists.through.objects.create(
            customuser=legacy, journalist=self.journalist
        )
        article = Article.objects.create(
            title='Both', content='Body',
            author=self.journalist, publisher=publisher,
        )

        with self.captureOnCommitCallbacks(execute=True):
            article.approved = True
            article.save(update_fields=['approved'])

        self.assertEqual(len(mail.outbox), 1)
        self.assertCountEqual(
            mail.outbox[0].bcc,
            ['follows-pub@example.com', 'follows-journalist@example.com',
             'reader@example.com'],
        )
        self.assertIn('By Jordan Lee for Daily News', mail.outbox[0].body)

    def test_approved_article_api_validates_json_posts(self):
        """Accept and log a valid callback and reject an incomplete payload."""
        token = Token.objects.create(user=self.subscriber)
        authorization = f'Token {token.key}'
        with self.assertLogs('prnt.api_views', level='INFO') as logs:
            response = self.client.post(
                reverse('api_approved_article'),
                data='{"id": 1, "title": "Approved", "content": "Body", '
                '"source": "journalist", "source_name": "Jordan Lee"}',
                content_type='application/json',
                HTTP_AUTHORIZATION=authorization,
            )
        self.assertIn('Approved article received: id=1', logs.output[0])

        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.json(),
            {'status': 'received', 'article_id': 1},
        )
        self.assertEqual(
            self.client.post(
                reverse('api_approved_article'),
                data='{}',
                content_type='application/json',
                HTTP_AUTHORIZATION=authorization,
            ).status_code,
            400,
        )

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        APPROVED_ARTICLE_API_TOKEN='',
    )
    def test_missing_notification_token_skips_callback_only(self):
        """Keep approval successful when the callback token is missing."""
        with patch('prnt.signals.requests.post') as post:
            with self.assertLogs('prnt.signals', level='WARNING'):
                with self.captureOnCommitCallbacks(execute=True):
                    self.article.approved = True
                    self.article.save(update_fields=['approved'])
        post.assert_not_called()
        self.article.refresh_from_db()
        self.assertTrue(self.article.approved)

    @override_settings(APPROVED_ARTICLE_API_TOKEN='test-callback-token')
    def test_callback_failure_is_logged_not_raised(self):
        """Keep approval committed when the notification callback fails."""
        with patch(
            'prnt.signals.requests.post',
            side_effect=requests.ConnectionError('down'),
        ):
            with self.assertLogs('prnt.signals', level='ERROR'):
                with self.captureOnCommitCallbacks(execute=True):
                    self.article.approved = True
                    self.article.save(update_fields=['approved'])
        self.article.refresh_from_db()
        self.assertTrue(self.article.approved)

    @override_settings(APPROVED_ARTICLE_API_TOKEN='test-callback-token')
    def test_email_failure_is_logged_and_callback_still_runs(self):
        """Preserve approval and attempt the callback when SMTP fails."""
        with patch(
            'prnt.signals.EmailMessage.send', side_effect=OSError('down')
        ):
            with patch('prnt.signals.requests.post') as post:
                with self.assertLogs('prnt.signals', level='ERROR') as logs:
                    with self.captureOnCommitCallbacks(execute=True):
                        self.article.approved = True
                        self.article.save(update_fields=['approved'])
        self.assertIn('Could not email subscribers', logs.output[0])
        post.assert_called_once()
        self.article.refresh_from_db()
        self.assertTrue(self.article.approved)

    def test_missing_approved_article_is_logged(self):
        """Handle an article deleted before its notification is delivered."""
        article_id = self.article.pk
        self.article.delete()
        with self.assertLogs('prnt.signals', level='WARNING') as logs:
            deliver_approved_article(article_id, 'default')
        self.assertIn('no longer exists', logs.output[0])

    def test_notification_token_authenticates_with_callback(self):
        """Send a valid token when invoking the approval callback."""
        token = Token.objects.create(user=self.subscriber)
        api_client = APIClient()

        def post_callback(url, json, headers, timeout):
            """Route the mocked callback through the local API client."""
            return api_client.post(
                reverse('api_approved_article'),
                json,
                format='json',
                HTTP_AUTHORIZATION=headers['Authorization'],
            )

        with override_settings(APPROVED_ARTICLE_API_TOKEN=token.key):
            with patch('prnt.signals.requests.post') as post:
                def deliver(*args, **kwargs):
                    """Validate the callback and return the mock response."""
                    response = post_callback(*args, **kwargs)
                    self.assertEqual(response.status_code, 202)
                    return post.return_value
                post.side_effect = deliver
                with self.captureOnCommitCallbacks(execute=True):
                    self.article.approved = True
                    self.article.save(update_fields=['approved'])
                post.assert_called_once()

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_editor_approval_delivers_email_and_authenticated_callback(self):
        """Deliver email and an authenticated callback on editor approval."""
        editor = CustomUser.objects.create_user(
            username='notification-editor', role=CustomUser.Role.EDITOR
        )
        token = Token.objects.create(user=editor)
        api_client = APIClient()
        self.client.force_login(editor)
        self.assertContains(
            self.client.get(reverse('article_review_list')),
            self.article.title,
        )

        def deliver(url, json, headers, timeout):
            """Validate arguments and dispatch to the local endpoint."""
            self.assertEqual(url, settings.APPROVED_ARTICLE_API_URL)
            self.assertEqual(timeout, 5)
            callback = api_client.post(
                reverse('api_approved_article'),
                json,
                format='json',
                HTTP_AUTHORIZATION=headers['Authorization'],
            )
            self.assertEqual(callback.status_code, 202)
            self.assertEqual(callback.data['article_id'], self.article.pk)
            return post.return_value

        with override_settings(APPROVED_ARTICLE_API_TOKEN=token.key):
            with patch('prnt.signals.requests.post') as post:
                post.side_effect = deliver
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(
                        reverse('article_approve', args=[self.article.pk])
                    )

        self.assertRedirects(response, reverse('article_review_list'))
        self.article.refresh_from_db()
        self.assertTrue(self.article.approved)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].bcc, [self.subscriber.email])
        post.assert_called_once()


@skipUnless(
    os.environ.get('PRNT_TEST_SMTP_PORT')
    and os.environ.get('PRNT_TEST_MAILPIT_HTTP_PORT'),
    'Set PRNT_TEST_SMTP_PORT and PRNT_TEST_MAILPIT_HTTP_PORT to test SMTP.',
)
class SmtpIntegrationTests(TestCase):
    """Verify SMTP delivery to Mailpit on loopback when both ports are set."""

    def test_approval_sends_to_smtp_server(self):
        """Send an approval email and inspect Mailpit's received messages."""
        journalist = Journalist.objects.create(name='SMTP journalist')
        subscriber = CustomUser.objects.create_user(
            username='smtp-subscriber', email='subscriber@example.invalid'
        )
        subscriber.subscribed_journalists.add(journalist)
        title = f'SMTP integration {uuid4().hex}'
        article = Article.objects.create(
            title=title, content='SMTP integration body', author=journalist
        )
        with override_settings(
            EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
            EMAIL_HOST='127.0.0.1',
            EMAIL_PORT=int(os.environ['PRNT_TEST_SMTP_PORT']),
            EMAIL_HOST_USER='',
            EMAIL_HOST_PASSWORD='',
            EMAIL_USE_TLS=False,
            EMAIL_USE_SSL=False,
            DEFAULT_FROM_EMAIL='sender@example.invalid',
            APPROVED_ARTICLE_API_TOKEN='',
        ):
            with self.assertLogs('prnt.signals', level='WARNING'):
                with self.captureOnCommitCallbacks(execute=True):
                    article.approved = True
                    article.save(update_fields=['approved'])

        response = requests.get(
            'http://127.0.0.1:'
            f"{int(os.environ['PRNT_TEST_MAILPIT_HTTP_PORT'])}"
            '/api/v1/messages',
            timeout=5,
        )
        response.raise_for_status()
        messages = response.json()['messages']
        self.assertTrue(any(
            message['Subject'] == f'Approved article: {title}'
            and 'SMTP integration body' in message['Snippet']
            for message in messages
        ))


class ArticleApiTests(TestCase):
    """Verify token-protected article API permissions and actions."""

    def setUp(self):
        """Create role tokens, article sources, drafts, and subscriptions."""
        user_model = get_user_model()
        self.journalist_user = user_model.objects.create_user(
            username='api-journalist',
            password='test-password',
            role=CustomUser.Role.JOURNALIST,
        )
        self.journalist = Journalist.objects.get(user=self.journalist_user)
        self.editor = user_model.objects.create_user(
            username='api-editor',
            password='test-password',
            role=CustomUser.Role.EDITOR,
        )
        self.reader = user_model.objects.create_user(
            username='api-reader',
            password='test-password',
            email='api-reader@example.com',
        )
        self.group_editor = user_model.objects.create_user(
            username='api-group-editor',
            password='test-password',
        )
        self.group_editor.groups.add(Group.objects.get(name='Editor'))
        self.other_journalist = Journalist.objects.create(
            name='Riley Quinn',
        )
        self.publisher = Publisher.objects.create(name='Daily News')
        self.approved_article = Article.objects.create(
            title='Approved story',
            content='Approved body',
            author=self.journalist,
            approved=True,
        )
        self.pending_article = Article.objects.create(
            title='Pending story',
            content='Pending body',
            author=self.journalist,
        )
        self.other_article = Article.objects.create(
            title='Other approved story',
            content='Other body',
            author=self.other_journalist,
            approved=True,
        )
        self.publisher_article = Article.objects.create(
            title='Publisher story',
            content='Publisher body',
            publisher=self.publisher,
            approved=True,
        )
        self.reader.subscribed_journalists.add(self.journalist)
        self.reader.subscribed_publishers.add(self.publisher)
        self.tokens = {
            user: Token.objects.create(user=user)
            for user in (
                self.journalist_user,
                self.editor,
                self.reader,
                self.group_editor,
            )
        }
        self.client = APIClient()

    def authenticate(self, user):
        """Send subsequent API requests with the user's token."""
        self.client.credentials(
            HTTP_AUTHORIZATION=f'Token {self.tokens[user].key}'
        )

    def test_journalist_cannot_retrieve_other_journalists_drafts(self):
        """Show journalists their drafts but not another author's drafts."""
        other_user = get_user_model().objects.create_user(
            username='other-api-journalist',
            password='test-password',
            role=CustomUser.Role.JOURNALIST,
        )
        draft = Article.objects.create(
            title='Other draft',
            content='Secret',
            author=Journalist.objects.get(user=other_user),
        )
        self.authenticate(self.journalist_user)

        own = self.client.get(
            reverse('api-article-detail', args=[self.pending_article.pk])
        )
        other = self.client.get(
            reverse('api-article-detail', args=[draft.pk])
        )
        self.assertEqual(own.status_code, 200)
        self.assertEqual(other.status_code, 404)
        request = RequestFactory().get('/')
        request.user = self.journalist_user
        visible = set(_visible_articles(request))
        self.assertIn(self.pending_article, visible)
        self.assertIn(self.other_article, visible)
        self.assertNotIn(draft, visible)

    def test_api_requires_token_auth_and_provides_token_endpoint(self):
        """Require authentication and issue tokens for valid credentials."""
        response = self.client.get(reverse('api-article-list'))
        self.assertEqual(response.status_code, 401)

        response = self.client.post(
            reverse('api-token'),
            {'username': self.reader.username, 'password': 'test-password'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('token', response.data)

    def test_invalid_token_is_rejected(self):
        """Reject an invalid authentication token."""
        self.client.credentials(HTTP_AUTHORIZATION='Token invalid-token')

        response = self.client.get(reverse('api-article-list'))

        self.assertEqual(response.status_code, 401)

    def test_all_protected_endpoints_reject_missing_and_invalid_tokens(self):
        """Require valid tokens on every protected API route."""
        routes = (
            ('get', reverse('api-article-list')),
            ('post', reverse('api-article-list')),
            ('get', reverse('api-article-subscribed')),
            ('get', reverse(
                'api-article-detail', args=[self.pending_article.pk]
            )),
            ('put', reverse(
                'api-article-detail', args=[self.pending_article.pk]
            )),
            ('delete', reverse(
                'api-article-detail', args=[self.pending_article.pk]
            )),
            ('post', reverse(
                'api-article-approve', args=[self.pending_article.pk]
            )),
            ('post', reverse('api_approved_article')),
        )
        for token in ('', 'Token invalid-token'):
            self.client.credentials(HTTP_AUTHORIZATION=token)
            for method, url in routes:
                with self.subTest(token=token, method=method, url=url):
                    response = getattr(self.client, method)(url, format='json')
                    self.assertEqual(response.status_code, 401)

    def test_session_or_inactive_account_cannot_replace_valid_token(self):
        """Reject session-only authentication and tokens for inactive users."""
        self.client.force_login(self.reader)
        self.assertEqual(
            self.client.get(reverse('api-article-list')).status_code, 401
        )
        self.authenticate(self.reader)
        self.reader.is_active = False
        self.reader.save(update_fields=['is_active'])
        self.assertEqual(
            self.client.get(reverse('api-article-list')).status_code, 401
        )
        self.assertEqual(
            self.client.post(reverse('api_approved_article')).status_code, 401
        )

    def test_approved_callback_accepts_valid_token_and_rejects_bad_json(self):
        """Authenticate callback requests and reject malformed JSON."""
        self.authenticate(self.reader)
        url = reverse('api_approved_article')
        response = self.client.post(url, {
            'id': 42,
            'title': 'Approved',
            'content': 'Body',
            'source': 'journalist',
            'source_name': 'Jordan Lee',
        }, format='json')
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data['article_id'], 42)
        response = self.client.post(
            url, data='{', content_type='application/json'
        )
        self.assertEqual(response.status_code, 400)

    def test_list_detail_and_subscribed_articles_only_return_approved(self):
        """Limit reader article lists, details, and feeds to approved items."""
        self.authenticate(self.reader)

        response = self.client.get(reverse('api-article-list'))
        self.assertEqual(response.status_code, 200)
        listed_ids = {item['id'] for item in response.data}
        self.assertEqual(
            listed_ids,
            {
                self.approved_article.pk,
                self.other_article.pk,
                self.publisher_article.pk,
            },
        )

        response = self.client.get(
            reverse('api-article-detail', args=[self.pending_article.pk])
        )
        self.assertEqual(response.status_code, 404)

        response = self.client.get(reverse('api-article-subscribed'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item['id'] for item in response.data},
            {self.approved_article.pk, self.publisher_article.pk},
        )

    def test_editor_cannot_access_subscribed_articles(self):
        """Restrict the subscribed article feed to readers."""
        self.authenticate(self.editor)
        response = self.client.get(reverse('api-article-subscribed'))
        self.assertEqual(response.status_code, 403)

    def test_journalist_cannot_access_subscribed_articles(self):
        """Reject journalist access to the reader subscription feed."""
        self.authenticate(self.journalist_user)
        response = self.client.get(reverse('api-article-subscribed'))
        self.assertEqual(response.status_code, 403)

    def test_subscribed_feed_tracks_reader_subscriptions(self):
        """Update the reader feed as subscriptions are added or removed."""
        self.authenticate(self.reader)
        url = reverse('api-article-subscribed')
        self.reader.subscribed_journalists.clear()
        self.reader.subscribed_publishers.clear()
        self.assertEqual(self.client.get(url).data, [])

        self.reader.subscribed_journalists.add(self.journalist)
        self.assertEqual(
            {item['id'] for item in self.client.get(url).data},
            {self.approved_article.pk},
        )
        self.reader.subscribed_publishers.add(self.publisher)
        self.assertEqual(
            {item['id'] for item in self.client.get(url).data},
            {self.approved_article.pk, self.publisher_article.pk},
        )
        self.reader.subscribed_journalists.remove(self.journalist)
        self.assertEqual(
            {item['id'] for item in self.client.get(url).data},
            {self.publisher_article.pk},
        )

    def test_all_roles_can_authenticate_to_approval_callback(self):
        """Accept valid callback tokens from each account role."""
        payload = {
            'id': self.approved_article.pk,
            'title': 'Approved story',
            'content': 'Approved body',
            'source': 'journalist',
            'source_name': self.journalist.name,
        }
        for user in (self.reader, self.editor, self.journalist_user):
            with self.subTest(role=user.role):
                self.authenticate(user)
                response = self.client.post(
                    reverse('api_approved_article'), payload, format='json'
                )
                self.assertEqual(response.status_code, 202)

    def test_only_journalists_can_create_articles(self):
        """Allow journalist creation while keeping approval read-only."""
        self.authenticate(self.reader)
        response = self.client.post(
            reverse('api-article-list'),
            {'title': 'Reader attempt', 'content': 'Not allowed'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)

        self.authenticate(self.journalist_user)
        response = self.client.post(
            reverse('api-article-list'),
            {'title': 'New article', 'content': 'By journalist',
             'approved': True},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        article = Article.objects.get(title='New article')
        self.assertEqual(article.author, self.journalist)
        self.assertFalse(article.approved)

    def test_journalist_cannot_approve_using_article_update(self):
        """Ignore approval values submitted with journalist API updates."""
        self.authenticate(self.journalist_user)
        response = self.client.put(
            reverse('api-article-detail', args=[self.pending_article.pk]),
            {'title': 'Updated story', 'content': 'Updated body',
             'approved': True},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.pending_article.refresh_from_db()
        self.assertFalse(self.pending_article.approved)

    def test_invalid_article_payload_is_rejected(self):
        """Reject article creation when required content is missing."""
        self.authenticate(self.journalist_user)

        response = self.client.post(
            reverse('api-article-list'),
            {'title': 'Missing content'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Article.objects.filter(title='Missing content').exists()
        )

    def test_journalists_update_and_delete_only_their_own_articles(self):
        """Restrict journalist API updates and deletion to owned articles."""
        self.authenticate(self.journalist_user)
        response = self.client.put(
            reverse('api-article-detail', args=[self.pending_article.pk]),
            {'title': 'Updated story', 'content': 'Updated body'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.pending_article.refresh_from_db()
        self.assertEqual(self.pending_article.title, 'Updated story')

        response = self.client.put(
            reverse('api-article-detail', args=[self.other_article.pk]),
            {'title': 'Unauthorized update', 'content': 'No'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.delete(
            reverse('api-article-detail', args=[self.other_article.pk])
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.delete(
            reverse('api-article-detail', args=[self.pending_article.pk])
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Article.objects.filter(pk=self.pending_article.pk).exists()
        )

    @override_settings(APPROVED_ARTICLE_API_TOKEN='test-callback-token')
    def test_editor_can_approve_and_group_editor_can_update(self):
        """Require the Editor role for approval but allow group management."""
        self.authenticate(self.reader)
        response = self.client.post(
            reverse(
                'api-article-approve',
                args=[self.pending_article.pk],
            )
        )
        self.assertEqual(response.status_code, 403)

        self.journalist_user.groups.add(Group.objects.get(name='Editor'))
        self.authenticate(self.journalist_user)
        response = self.client.post(
            reverse(
                'api-article-approve',
                args=[self.pending_article.pk],
            )
        )
        self.assertEqual(response.status_code, 403)
        self.authenticate(self.group_editor)
        self.assertEqual(
            self.client.post(
                reverse('api-article-approve', args=[self.pending_article.pk])
            ).status_code,
            403,
        )
        self.pending_article.refresh_from_db()
        self.assertFalse(self.pending_article.approved)
        publisher_draft = Article.objects.create(
            title='Publisher draft', content='Body', author=self.journalist,
            publisher=self.publisher,
        )
        self.authenticate(self.journalist_user)
        self.assertEqual(
            self.client.post(
                reverse('api-article-approve', args=[publisher_draft.pk])
            ).status_code,
            403,
        )
        publisher_draft.refresh_from_db()
        self.assertFalse(publisher_draft.approved)

        self.authenticate(self.editor)
        with patch('prnt.signals.requests.post'):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    reverse(
                        'api-article-approve',
                        args=[self.pending_article.pk],
                    )
                )
        self.assertEqual(response.status_code, 200)
        self.pending_article.refresh_from_db()
        self.assertTrue(self.pending_article.approved)

        self.authenticate(self.group_editor)
        response = self.client.put(
            reverse('api-article-detail', args=[self.other_article.pk]),
            {'title': 'Editor update', 'content': 'Updated'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.delete(
            reverse('api-article-detail', args=[self.other_article.pk])
        )
        self.assertEqual(response.status_code, 204)

    def test_readers_cannot_update_or_delete(self):
        """Deny readers article update and deletion through the API."""
        self.authenticate(self.reader)
        response = self.client.put(
            reverse('api-article-detail', args=[self.approved_article.pk]),
            {'title': 'Reader update', 'content': 'Not allowed'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.delete(
            reverse('api-article-detail', args=[self.approved_article.pk])
        )
        self.assertEqual(response.status_code, 403)


class NewsletterApiSerializerTests(TestCase):
    """Verify serialized newsletter author and article relationships."""

    def test_newsletter_serializes_its_author_and_articles(self):
        """Serialize the author name and linked approved article IDs."""
        journalist = Journalist.objects.create(name='Jordan Lee')
        article = Article.objects.create(
            title='Newsletter story',
            content='Newsletter article content',
            author=journalist,
            approved=True,
        )
        newsletter = Newsletter.objects.create(
            title='Weekly briefing',
            description='Top stories',
            author=journalist,
        )
        newsletter.articles.add(article)

        response_data = NewsletterSerializer(newsletter).data

        self.assertEqual(response_data['title'], newsletter.title)
        self.assertEqual(response_data['author'], journalist.name)
        self.assertEqual(response_data['articles'], [article.pk])
