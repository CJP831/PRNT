"""Test environment-backed settings without connecting to a database server."""

import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase


class EnvironmentSettingsTests(SimpleTestCase):
    """Verify environment configuration and its validation."""

    def load_settings(self, directory, variables, dotenv_content=None):
        """Execute settings.py with the given environment and .env file."""
        base_dir = Path(directory)
        if dotenv_content is not None:
            (base_dir / '.env').write_text(dotenv_content, encoding='utf-8')
        source = (settings.BASE_DIR / 'news_app' / 'settings.py').read_text(
            encoding='utf-8'
        )
        namespace = {'__file__': str(base_dir / 'news_app' / 'settings.py')}
        with patch.dict(os.environ, variables, clear=True):
            exec(compile(source, namespace['__file__'], 'exec'), namespace)
        return namespace

    def test_dotenv_settings_and_process_environment_precedence(self):
        """Process variables override .env values, which override defaults."""
        with tempfile.TemporaryDirectory() as directory:
            result = self.load_settings(
                directory,
                {'DJANGO_SECRET_KEY': 'process-key'},
                '\n'.join([
                    'DJANGO_SECRET_KEY=file-key',
                    'DB_ENGINE=mariadb',
                    'DB_NAME=example_db',
                    'DB_USER=example_user',
                    'DB_PASSWORD=example_password',
                    'DB_HOST=db.example.invalid',
                    'DB_PORT=3307',
                    'EMAIL_BACKEND=django.core.mail.backends.smtp.'
                    'EmailBackend',
                    'EMAIL_HOST=mail.example.invalid',
                    'EMAIL_PORT=587',
                    'EMAIL_HOST_USER=example_user',
                    'EMAIL_HOST_PASSWORD=example_password',
                    'EMAIL_USE_TLS=true',
                    'EMAIL_USE_SSL=false',
                    'DEFAULT_FROM_EMAIL=sender@example.invalid',
                    'APPROVED_ARTICLE_API_TOKEN=example_token',
                ]),
            )
        self.assertEqual(result['SECRET_KEY'], 'process-key')
        database = result['DATABASES']['default']
        self.assertEqual(database['ENGINE'], 'django.db.backends.mysql')
        self.assertEqual(database['NAME'], 'example_db')
        self.assertEqual(database['USER'], 'example_user')
        self.assertEqual(database['PASSWORD'], 'example_password')
        self.assertEqual(database['HOST'], 'db.example.invalid')
        self.assertEqual(database['PORT'], '3307')
        self.assertEqual(
            result['EMAIL_BACKEND'],
            'django.core.mail.backends.smtp.EmailBackend',
        )
        self.assertEqual(result['EMAIL_HOST'], 'mail.example.invalid')
        self.assertEqual(result['EMAIL_PORT'], 587)
        self.assertEqual(result['EMAIL_HOST_USER'], 'example_user')
        self.assertEqual(result['EMAIL_HOST_PASSWORD'], 'example_password')
        self.assertTrue(result['EMAIL_USE_TLS'])
        self.assertFalse(result['EMAIL_USE_SSL'])
        self.assertEqual(
            result['DEFAULT_FROM_EMAIL'], 'sender@example.invalid'
        )
        self.assertEqual(result['APPROVED_ARTICLE_API_TOKEN'], 'example_token')

    def test_defaults_and_required_secret(self):
        """Require a secret key and default to MariaDB and console email."""
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesMessage(
                ImproperlyConfigured, 'DJANGO_SECRET_KEY must be set.'
            ):
                self.load_settings(directory, {})
            from_file = self.load_settings(
                directory, {}, 'DJANGO_SECRET_KEY=file-key\n'
            )
            self.assertEqual(from_file['SECRET_KEY'], 'file-key')
            result = self.load_settings(
                directory, {'DJANGO_SECRET_KEY': 'test-key'}
            )
        self.assertEqual(result['SECRET_KEY'], 'test-key')
        self.assertEqual(result['DB_ENGINE'], 'mariadb')
        database = result['DATABASES']['default']
        self.assertEqual(database['ENGINE'], 'django.db.backends.mysql')
        self.assertEqual(database['NAME'], 'news_app')
        self.assertEqual(database['USER'], 'news_app')
        sqlite = self.load_settings(
            directory,
            {'DJANGO_SECRET_KEY': 'test-key', 'DB_ENGINE': 'sqlite'},
        )
        self.assertEqual(
            sqlite['DATABASES']['default']['ENGINE'],
            'django.db.backends.sqlite3',
        )
        self.assertEqual(
            result['EMAIL_BACKEND'],
            'django.core.mail.backends.console.EmailBackend',
        )
        self.assertFalse(result['EMAIL_USE_TLS'])
        self.assertFalse(result['EMAIL_USE_SSL'])

    def test_invalid_email_settings_raise_configuration_errors(self):
        """Reject malformed ports and invalid or conflicting TLS flags."""
        cases = (
            {'EMAIL_PORT': 'invalid'},
            {'EMAIL_PORT': '0'},
            {'EMAIL_USE_TLS': 'yes'},
            {'EMAIL_USE_SSL': 'yes'},
            {'EMAIL_USE_TLS': 'true', 'EMAIL_USE_SSL': 'true'},
        )
        with tempfile.TemporaryDirectory() as directory:
            for values in cases:
                with self.subTest(values=values):
                    with self.assertRaises(ImproperlyConfigured):
                        self.load_settings(
                            directory,
                            {'DJANGO_SECRET_KEY': 'test-key', **values},
                        )
