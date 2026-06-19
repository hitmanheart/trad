# 文件路径：tests/unit/zservices/preflight/test_research_replay_sandbox_index_service.py
# 文件名：test_research_replay_sandbox_index_service.py
# 文件职责：回归保护 preflight/research_replay_sandbox readout-only canonical 入口与顶层 shim 导入面的最小转发契约。

from __future__ import annotations

from typing import Any

import pytest

import zservices.preflight.research_replay_sandbox.index_service as index_service
import zservices.preflight.research_replay_sandbox_index_service as top_level_shim


def test_generate_research_replay_readout_artifact_dispatches_structure_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "artifact_kind": "structure_intent_research_readout"}

    monkeypatch.setattr(index_service, "generate_structure_intent_research_readout", _fake_generator)

    out = index_service.generate_research_replay_readout_artifact(
        artifact_kind="structure_intent_research_readout",
        input_root="runtime_data",
        output_root="runtime_data",
        write=False,
    )

    assert out == {"status": "ok", "artifact_kind": "structure_intent_research_readout"}
    assert calls == [{"input_root": "runtime_data", "output_root": "runtime_data", "write": False}]


def test_generate_research_replay_readout_artifact_dispatches_theme_forward_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "artifact_kind": "theme_structure_forward_validation"}

    monkeypatch.setattr(index_service, "generate_theme_structure_forward_validation", _fake_generator)

    out = index_service.generate_research_replay_readout_artifact(
        artifact_kind="theme_structure_forward_validation",
        as_of_start="2026-01-01",
        as_of_end="2026-01-31",
        write=False,
    )

    assert out == {"status": "ok", "artifact_kind": "theme_structure_forward_validation"}
    assert calls == [{"as_of_start": "2026-01-01", "as_of_end": "2026-01-31", "write": False}]


def test_generate_research_replay_readout_artifact_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_research_replay_readout_artifact_kind"):
        index_service.generate_research_replay_readout_artifact(artifact_kind="unknown")


def test_research_replay_sandbox_shim_preserves_canonical_dispatcher_import_surface() -> None:
    assert (
        top_level_shim.generate_research_replay_readout_artifact
        is index_service.generate_research_replay_readout_artifact
    )
