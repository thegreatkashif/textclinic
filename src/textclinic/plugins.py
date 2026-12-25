"""Explicit trusted Python transforms, separate from TextClinic's core cleanup."""
from __future__ import annotations

from collections.abc import Callable, Iterable
import re

Transform = Callable[[str], str]


class PluginRegistry:
    """A per-instance registry; no discovery, file imports or automatic execution.

    Registered callables execute as ordinary Python code with the caller's
    privileges. Register only code you trust. Plugins may intentionally change
    meaning; use core scan/clean for conservative Unicode handling instead.
    """

    def __init__(self) -> None:
        self._transforms: dict[str, Transform] = {}

    def register(self, name: str, transform: Transform) -> None:
        """Register a named callable; never replace an existing name."""
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", name):
            raise ValueError("plugin name must be 1-64 letters, digits, underscores or hyphens")
        if not callable(transform):
            raise TypeError("transform must be callable")
        if name in self._transforms:
            raise ValueError(f"plugin already registered: {name!r}")
        self._transforms[name] = transform

    @property
    def names(self) -> tuple[str, ...]:
        """Registered names, in registration order."""
        return tuple(self._transforms)

    def apply(self, text: str, *, names: Iterable[str]) -> str:
        """Apply explicitly selected plugins, in the requested order.

        Every name is validated before any callable executes. Exceptions from
        trusted plugins propagate; each callable must return a string.
        """
        if not isinstance(text, str):
            raise TypeError("text must be a str")
        if isinstance(names, (str, bytes)):
            raise TypeError("names must be an iterable of plugin names")
        transforms: list[tuple[str, Transform]] = []
        for name in names:
            if not isinstance(name, str):
                raise TypeError("plugin names must be strings")
            if name not in self._transforms:
                raise KeyError(f"unknown plugin: {name!r}")
            transforms.append((name, self._transforms[name]))
        for name, transform in transforms:
            text = transform(text)
            if not isinstance(text, str):
                raise TypeError(f"plugin {name!r} must return a str")
        return text
