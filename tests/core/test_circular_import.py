from __future__ import annotations

import importlib

import pytest

# This is a minimal import-smoke test to catch obvious import regressions
# (including circular import failures) in the canonical import surfaces.
#
# Note: We intentionally avoid "find_spec" checks that can pass even when the
# actual import would fail.
_IMPORT_TARGETS = [
    "zinfra.app_config",
    "config.unified_config_v2",
    "zservices.commands.data_download_commands",
    "trad_data.loader.data_loader",
]


@pytest.mark.parametrize("module", _IMPORT_TARGETS)
def test_import_smoke(module: str) -> None:
    mod = importlib.import_module(module)
    assert mod is not None
