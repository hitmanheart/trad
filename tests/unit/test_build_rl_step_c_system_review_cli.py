"""
文件路径：tests/unit/test_build_rl_step_c_system_review_cli.py
文件名：test_build_rl_step_c_system_review_cli.py
文件职责：保护 Step C 系统级复核 CLI 的最小契约。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_rl_step_c_system_review.py")
    spec = importlib.util.spec_from_file_location("build_rl_step_c_system_review", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


def test_build_rl_step_c_system_review_cli_defaults_and_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: CaptureFixture[str],
) -> None:
    module = _load_module()

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        assert kwargs["artifact_kind"] == "rl_step_c_system_review"
        assert kwargs["field"] == "selection_scores_raw"
        assert kwargs["write"] is True
        return {
            "field": "selection_scores_raw",
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "ready_for_zero_behavior_cleanup",
            "path_blockers": [],
            "system_review_status": "blocked",
            "blocking_reason": "rl_closure_readiness_not_ready",
            "artifacts": {
                "last_path": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json",
            },
        }

    monkeypatch.setattr(module, "generate_review_readout_artifact", _fake_generate)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_rl_step_c_system_review.py",
            "--field",
            "selection_scores_raw",
        ],
    )

    module.main()
    captured = capsys.readouterr().out
    assert "build_rl_step_c_system_review ok field=selection_scores_raw" in captured
    assert "apply_path readonly_or_zero_behavior" in captured
    assert "apply_path_status ready_for_zero_behavior_cleanup" in captured
    assert "system_review_status blocked" in captured
    assert "blocking_reason rl_closure_readiness_not_ready" in captured
    assert "capability_migration_ready" not in captured
    assert "zero_behavior_apply_allowed" not in captured
    assert "formal_behavior_apply_allowed" not in captured
    assert "money_gate_status" not in captured


def test_build_rl_step_c_system_review_cli_ignores_non_string_path_blockers(
    monkeypatch: pytest.MonkeyPatch,
    capsys: CaptureFixture[str],
) -> None:
    module = _load_module()

    monkeypatch.setattr(
        module,
        "generate_review_readout_artifact",
        lambda **_kwargs: {
            "field": "selection_scores_raw",
            "path_blockers": ["registry_stale", "", 7, None],
            "artifacts": {},
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_rl_step_c_system_review.py", "--field", "selection_scores_raw"],
    )

    module.main()

    captured = capsys.readouterr().out
    assert "path_blockers registry_stale" in captured
    assert "path_blockers registry_stale,7" not in captured
