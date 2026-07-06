from __future__ import annotations

import importlib

CORE_PACKAGES = ("zcore", "zinfra", "zservices", "zapi", "zui")


def test_core_packages_are_importable() -> None:
    """Validate the current top-level package import surface."""
    imported_names: list[str] = []
    for module_name in CORE_PACKAGES:
        module = importlib.import_module(module_name)
        imported_names.append(module.__name__)

    assert imported_names == list(CORE_PACKAGES)
