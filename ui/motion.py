"""Animation settings helper.

Animations are cosmetic. Turning them off only removes the motion."""

from __future__ import annotations


def animations_enabled(settings) -> bool:
    try:
        return bool(settings.get("behaviour", "animations", True))
    except Exception:
        return True
