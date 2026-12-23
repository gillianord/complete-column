"""Resolve project resource paths for development and PyInstaller bundles."""

import os
import sys


def project_dir():
    """Directory containing top-level bundled assets."""
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(*parts):
    """Join *parts* under the project resource root."""
    return os.path.join(project_dir(), *parts)
