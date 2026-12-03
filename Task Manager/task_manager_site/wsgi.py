import os

from django.core.wsgi import get_wsgi_application


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "task_manager_site.settings")
application = get_wsgi_application()
