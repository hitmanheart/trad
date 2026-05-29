from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest

from config.path_manager import PathManager
from zinfra.config.path_settings import resolve_data_dir


def test_resolve_data_dir_rejects_unified_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", "/app/trad_data/unified")
    with pytest.raises(ValueError):
        resolve_data_dir()


def test_path_manager_testing_writes_to_test_unified(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TESTING", "true")

    pm = cast(Any, PathManager)()
    raw_dir = pm.get_data_dir("raw")
    assert str(raw_dir).replace("\\", "/").endswith("/test_unified/raw")


def test_get_data_dir_strips_double_unified(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TESTING", "true")

    pm = cast(Any, PathManager)()
    a = pm.get_data_dir("raw")
    b = pm.get_data_dir("unified/raw")
    assert a == b
