"""
文件路径：tests/tools/test_build_structure_intent_research_readout.py
文件名：test_build_structure_intent_research_readout.py
文件职责：验证结构意图 research-only 摘要 CLI 默认 no-write，且仅在显式传参时才写盘。
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from zservices.preflight.research_replay_sandbox.index_service import (
    STRUCTURE_INTENT_READOUT_LAST_RELATIVE_PATH,
)


def test_build_structure_intent_research_readout_cli_defaults_to_no_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.build_structure_intent_research_readout")
    captured: dict[str, object] = {}

    def _fake_generate_structure_intent_research_readout(
        *,
        input_root: Path,
        output_root: Path,
        write: bool,
        history_keep: int,
    ) -> dict[str, object]:
        captured["input_root"] = str(input_root)
        captured["output_root"] = str(output_root)
        captured["write"] = write
        captured["history_keep"] = history_keep
        return {
            "status": "ready",
            "current_candidate_readout": {"candidate_count": 0, "readout_counts": {}},
            "deeper_candidate_recommendation": {"status": "not_ready"},
        }

    monkeypatch.setattr(
        module,
        "generate_structure_intent_research_readout",
        _fake_generate_structure_intent_research_readout,
    )

    rc = module.main([])

    assert rc == 0
    assert captured["write"] is False
    assert captured["history_keep"] == 10


def test_build_structure_intent_research_readout_cli_supports_explicit_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.build_structure_intent_research_readout")
    captured: dict[str, object] = {}

    def _fake_generate_structure_intent_research_readout(
        *,
        input_root: Path,
        output_root: Path,
        write: bool,
        history_keep: int,
    ) -> dict[str, object]:
        captured["write"] = write
        return {
            "status": "ready",
            "current_candidate_readout": {"candidate_count": 0, "readout_counts": {}},
            "deeper_candidate_recommendation": {"status": "not_ready"},
            "artifacts": {
                "last_path": (
                    Path("runtime_data") / STRUCTURE_INTENT_READOUT_LAST_RELATIVE_PATH
                ).as_posix()
            },
        }

    monkeypatch.setattr(
        module,
        "generate_structure_intent_research_readout",
        _fake_generate_structure_intent_research_readout,
    )

    rc = module.main(["--write"])

    assert rc == 0
    assert captured["write"] is True
