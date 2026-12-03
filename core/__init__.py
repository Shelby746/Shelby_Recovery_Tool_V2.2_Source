"""Core services for Shelby Recovery Tool.

Nothing in this package imports Qt widgets, so it can be tested without a display."""

from .paths import APP_EXE_NAME, APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION", "APP_EXE_NAME"]
