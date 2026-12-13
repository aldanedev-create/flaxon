"""Typed helper for attaching metadata attributes to functions and classes."""

from __future__ import annotations

from typing import Any

__all__ = ["tag"]


def tag(target: Any, **attributes: Any) -> None:
    """Attach ``attributes`` to a function or class, e.g. ``tag(wrapper, _flaxon_event="user.created")``.

    Decorators use this to record metadata that other components read back with ``getattr``. Going through
    a function keeps the assignment visible to type checkers, which reject unknown attributes on
    functions and ``type`` objects.
    """
    for name, value in attributes.items():
        setattr(target, name, value)
