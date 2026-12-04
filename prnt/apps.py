"""Django application configuration for prnt."""

from importlib import import_module

from django.apps import AppConfig


class PrntConfig(AppConfig):
    """Load prnt signal handlers when Django initializes the app."""

    name = 'prnt'

    def ready(self):
        """Import signal handlers so their receivers are registered."""
        import_module(f'{self.name}.signals')
