"""
文件路径：tests/unit/test_build_held_action_same_direction_assist_apply_candidate_compare_cli.py
文件名：test_build_held_action_same_direction_assist_apply_candidate_compare_cli.py
文件职责：保护 held_action_score H2 apply_candidate compare CLI 外壳参数与输出契约。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_held_action_same_direction_assist_apply_candidate_compare.py")
    spec = importlib.util.spec_from_file_location(
        "build_held_action_same_direction_assist_apply_candidate_compare",
        path,
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_held_action_same_direction_assist_apply_candidate_compare_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    calls: list[dict[str, Any]] = []

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {
            "system_review_status": "pending",
            "blocking_reason": "same_direction_assist_apply_candidate_compare_not_run",
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json"
            },
        }

    monkeypatch.setattr(
        module,
        "generate_held_action_same_direction_assist_apply_candidate_compare",
        _fake_generate,
    )

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls and str(calls[0]["input_root"]).endswith("runtime_data")
    assert "build_held_action_same_direction_assist_apply_candidate_compare ok" in captured
    assert "system_review_status pending" in captured
    assert "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json" in captured


def test_build_held_action_same_direction_assist_apply_candidate_compare_cli_can_build_minimal_evidence(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    evidence_calls: list[dict[str, Any]] = []
    compare_calls: list[dict[str, Any]] = []

    def _fake_build_evidence(**kwargs: Any) -> dict[str, Any]:
        evidence_calls.append(kwargs)
        return {
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_evidence_last.json"
            }
        }

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        compare_calls.append(kwargs)
        return {
            "system_review_status": "passed",
            "blocking_reason": "",
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json"
            },
        }

    monkeypatch.setattr(module, "build_minimal_same_direction_assist_apply_candidate_compare_evidence", _fake_build_evidence)
    monkeypatch.setattr(module, "generate_held_action_same_direction_assist_apply_candidate_compare", _fake_generate)

    code = module.main(["--build-minimal-evidence"])
    captured = capsys.readouterr().out

    assert code == 0
    assert evidence_calls
    assert compare_calls
    assert str(compare_calls[0]["compare_evidence_path"]).endswith(
        "held_action_same_direction_assist_apply_candidate_compare_evidence_last.json"
    )
    assert "system_review_status passed" in captured
