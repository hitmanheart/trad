# 文件路径：tests/unit/zservices/preflight/test_offline_eval_compare_index_service.py
# 文件名：test_offline_eval_compare_index_service.py
# 文件职责：回归保护 preflight/offline_eval_compare canonical 入口与顶层 shim 导入面的最小转发契约。

from __future__ import annotations

from typing import Any

import pytest

import zservices.preflight.offline_eval_compare.index_service as index_service
import zservices.preflight.offline_eval_compare_index_service as top_level_shim


def test_generate_offline_eval_compare_artifact_dispatches_profit_path_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "artifact_kind": "profit_path_diagnostics"}

    monkeypatch.setattr(index_service, "generate_profit_path_diagnostics", _fake_generator)

    out = index_service.generate_offline_eval_compare_artifact(
        artifact_kind="profit_path_diagnostics",
        scene_type="official_offline_eval_latest",
        write=False,
        write_global_last=False,
    )

    assert out == {"status": "ok", "artifact_kind": "profit_path_diagnostics"}
    assert calls == [
        {
            "scene_type": "official_offline_eval_latest",
            "write": False,
            "write_global_last": False,
        }
    ]


def test_generate_offline_eval_compare_artifact_dispatches_d_track_compare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "artifact_kind": "distribution_d_track_exit_compare"}

    monkeypatch.setattr(index_service, "generate_distribution_d_track_exit_compare", _fake_generator)

    out = index_service.generate_offline_eval_compare_artifact(
        artifact_kind="distribution_d_track_exit_compare",
        runtime_root="runtime_data",
        write=False,
    )

    assert out == {"status": "ok", "artifact_kind": "distribution_d_track_exit_compare"}
    assert calls == [{"runtime_root": "runtime_data", "write": False}]


def test_generate_offline_eval_compare_artifact_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_offline_eval_compare_artifact_kind"):
        index_service.generate_offline_eval_compare_artifact(artifact_kind="unknown")


def test_offline_eval_compare_shim_preserves_canonical_dispatcher_import_surface() -> None:
    assert (
        top_level_shim.generate_offline_eval_compare_artifact
        is index_service.generate_offline_eval_compare_artifact
    )
