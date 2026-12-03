import os
import re
import sys

import django


project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)
os.environ["DJANGO_SETTINGS_MODULE"] = "task_manager_site.settings"
django.setup()

project = "Task Manager"
copyright = "2026, Task Manager contributors"
root_doc = "index"
language = "en"

exclude_patterns = ["_build"]
html_theme = "classic"
html_title = "Task Manager Documentation"


def remove_duplicate_viewport(app, pagename, templatename, context, doctree):
    """Remove duplicate viewport metadata emitted in the rendered page context."""
    context["metatags"] = re.sub(
        r'<meta\s+name=["\']viewport["\'][^>]*>\s*',
        "",
        context.get("metatags", ""),
        count=1,
        flags=re.IGNORECASE,
    )


def setup(app):
    """Register the HTML metadata cleanup."""
    app.connect("html-page-context", remove_duplicate_viewport)
