# 文件路径：tests/unit/zservices/preflight/test_asset_manifest_index_service.py
# 文件名：test_asset_manifest_index_service.py
# 文件职责：回归保护 preflight/asset_manifest canonical 入口与旧 shim 导入面的最小转发契约。

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import zservices.preflight.asset_manifest.index_service as index_service
import zservices.preflight.asset_manifest_index_service as top_level_shim


def test_generate_asset_manifest_dispatches_context_hub(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "manifest_kind": "context_hub"}

    monkeypatch.setattr(index_service, "generate_context_hub_manifest", _fake_generator)
    input_root = tmp_path / "input"
    output_root = tmp_path / "output"

    out = index_service.generate_asset_manifest(
        manifest_kind="context_hub",
        input_root=input_root,
        output_root=output_root,
        write=False,
    )

    assert out == {"status": "ok", "manifest_kind": "context_hub"}
    assert calls == [{"input_root": input_root, "output_root": output_root, "write": False}]


def test_generate_asset_manifest_rejects_unknown_kind(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported_manifest_kind"):
        index_service.generate_asset_manifest(
            manifest_kind="unknown",
            input_root=tmp_path / "input",
            output_root=tmp_path / "output",
            write=False,
        )


def test_asset_manifest_shim_preserves_canonical_dispatcher_import_surface() -> None:
    assert top_level_shim.generate_asset_manifest is index_service.generate_asset_manifest
