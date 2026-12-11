"""Discover checked-in extension files without editing a central list."""

import importlib
import pkgutil
from typing import TypeVar

T = TypeVar("T")


def validate_plugins(plugins: list[T], expected_type: type[T]) -> tuple[T, ...]:
    identifiers: set[str] = set()
    for plugin in plugins:
        if not isinstance(plugin, expected_type):
            raise TypeError(f"Expected {expected_type.__name__}, got {type(plugin).__name__}")
        if not plugin.id or plugin.id in identifiers:
            raise ValueError(f"Empty or duplicate plugin id: {plugin.id!r}")
        identifiers.add(plugin.id)
    return tuple(sorted(plugins, key=lambda plugin: plugin.id))


def discover_plugins(package_name: str, export: str, expected_type: type[T]) -> tuple[T, ...]:
    package = importlib.import_module(package_name)
    plugins = []
    for module in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
        if module.name.rsplit(".", 1)[-1].startswith("_"):
            continue
        imported = importlib.import_module(module.name)
        if not hasattr(imported, export):
            raise ValueError(f"{module.name} must export {export}")
        plugins.append(getattr(imported, export))
    return validate_plugins(plugins, expected_type)
