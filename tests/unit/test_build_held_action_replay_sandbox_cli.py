"""
文件路径：tests/unit/test_build_held_action_replay_sandbox_cli.py
文件名：test_build_held_action_replay_sandbox_cli.py
文件职责：保护 held_action replay sandbox CLI 的最小契约。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_held_action_replay_sandbox.py")
    spec = importlib.util.spec_from_file_location("build_held_action_replay_sandbox", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_held_action_replay_sandbox_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    captured_kwargs: dict[str, Any] = {}
    bootstrap_called = {"value": False}

    monkeypatch.setattr(module, "_bootstrap_cli_services", lambda: bootstrap_called.__setitem__("value", True))

    monkeypatch.setattr(
        module,
        "run_held_action_replay_sandbox",
        lambda **kwargs: captured_kwargs.update(kwargs) or {
            "trace_id": "demo_trace",
            "artifacts": {
                "sandbox_root": "runtime_data/held_action_replay_sandboxes/demo_trace",
                "round2_plan_root": "runtime_data/held_action_replay_sandboxes/demo_trace/round2/generated_plans/fp2",
                "evidence_last_path": "runtime_data/held_action_replay_sandboxes/demo_trace/round2/evidence/tmp/held_action_formal_candidate_evidence_last.json",
            },
            "evidence": {"summary": {"headline": "扫描 2 个交易日，held 动作 1 条，同向候选 1 条"}},
        },
    )

    rc = module.main(
        [
            "--start-date",
            "2026-01-05",
            "--end-date",
            "2026-01-06",
            "--paper-trader-type",
            "trend",
        ]
    )
    captured = capsys.readouterr().out

    assert rc == 0
    assert bootstrap_called["value"] is True
    assert captured_kwargs["plan_root"] == "reports/trader_plans"
    assert captured_kwargs["round1_replay_mode"] == "rebuild_all_with_current_incumbents"
    assert captured_kwargs["paper_trader_type"] == "trend"
    assert captured_kwargs["enable_opportunistic_research_candidate_a"] is False
    assert "build_held_action_replay_sandbox ok" in captured
    assert "trace_id demo_trace" in captured
    assert "sandbox_root runtime_data/held_action_replay_sandboxes/demo_trace" in captured


def test_build_held_action_replay_sandbox_cli_can_enable_candidate_a(monkeypatch: pytest.MonkeyPatch) -> None:
    module = cast(Any, _load_module())
    captured_kwargs: dict[str, Any] = {}
    monkeypatch.setattr(module, "_bootstrap_cli_services", lambda: None)

    monkeypatch.setattr(
        module,
        "run_held_action_replay_sandbox",
        lambda **kwargs: captured_kwargs.update(kwargs) or {
            "trace_id": "demo_trace",
            "artifacts": {},
            "evidence": {"summary": {}},
        },
    )

    rc = module.main(
        [
            "--start-date",
            "2026-01-05",
            "--end-date",
            "2026-01-06",
            "--paper-trader-type",
            "opportunistic",
            "--enable-opportunistic-research-candidate-a",
        ]
    )

    assert rc == 0
    assert captured_kwargs["enable_opportunistic_research_candidate_a"] is True
