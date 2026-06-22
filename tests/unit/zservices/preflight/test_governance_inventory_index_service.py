# 文件路径：tests/unit/zservices/preflight/test_governance_inventory_index_service.py
# 文件名：test_governance_inventory_index_service.py
# 文件职责：回归保护 preflight/governance_inventory canonical 入口的最小调度契约。

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import zservices.preflight.governance_inventory.index_service as index_service


def test_generate_governance_inventory_dispatches_formal_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "inventory_kind": "formal_fallback"}

    monkeypatch.setattr(index_service, "generate_formal_fallback_inventory", _fake_generator)

    out = index_service.generate_governance_inventory(
        inventory_kind="formal_fallback",
        project_root=tmp_path,
        scan_roots=("zservices",),
        write=False,
    )

    assert out == {"status": "ok", "inventory_kind": "formal_fallback"}
    assert calls == [{"repo_root": tmp_path, "scan_roots": ("zservices",), "write": False}]


def test_generate_governance_inventory_dispatches_raw_snapshot_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "inventory_kind": "raw_snapshot_coverage"}

    monkeypatch.setattr(index_service, "generate_raw_snapshot_coverage_audit_report", _fake_generator)

    out = index_service.generate_governance_inventory(
        inventory_kind="raw_snapshot_coverage",
        end_day="2026-01-02",
        lookback_years=1,
        write=False,
    )

    assert out == {"status": "ok", "inventory_kind": "raw_snapshot_coverage"}
    assert calls == [{"end_day": "2026-01-02", "lookback_years": 1.0, "write": False}]


def test_generate_governance_inventory_dispatches_import_surface_audit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "inventory_kind": "import_surface_audit"}

    monkeypatch.setattr(index_service, "generate_import_surface_audit_report", _fake_generator)

    out = index_service.generate_governance_inventory(
        inventory_kind="import_surface_audit",
        project_root=tmp_path,
        include_paths=["zservices"],
        write=False,
    )

    assert out == {"status": "ok", "inventory_kind": "import_surface_audit"}
    assert calls == [
        {
            "repo_root": tmp_path,
            "include_paths": ["zservices"],
            "write": False,
        }
    ]


def test_generate_governance_inventory_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_inventory_kind"):
        index_service.generate_governance_inventory(inventory_kind="unknown")
