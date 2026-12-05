# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import os
import sys

import django

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'news_app.settings')
django.setup()

# -- Project information -----------------------------------------------------
project = 'PRNT'
copyright = '2026, PRNT contributors'
author = 'PRNT contributors'

# -- General configuration ---------------------------------------------------
extensions = []

exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

# -- Options for HTML output -------------------------------------------------
html_theme = 'alabaster'
