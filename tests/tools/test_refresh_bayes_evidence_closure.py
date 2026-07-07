"""
文件路径：tests/tools/test_refresh_bayes_evidence_closure.py
文件名：test_refresh_bayes_evidence_closure.py
文件职责：验证 Bayes 证据闭环工具的最小契约稳定：
- 统一按既定顺序执行 replay / progress / calibration / posterior / mode_policy；
- replay 步骤复用 canonical replay 工具，不再造第二套逻辑；
- compare batch 缺失时，mode policy 明确给出 skipped，而不是静默假装成功。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from tools import refresh_bayes_evidence_closure as m


def test_refresh_bayes_evidence_closure_defaults_use_fair25d() -> None:
    args = m._build_parser().parse_args(
        [
            "--start-day",
            "2025-05-01",
            "--end-day",
            "2026-04-03",
            "--no-write",
        ]
    )

    assert args.replay_horizons == "25"
    assert args.calibration_horizons == "25"
    assert args.posterior_horizons == "25"


def test_refresh_bayes_evidence_closure_main_runs_steps_in_order(monkeypatch: Any, capsys: Any) -> None:
    calls: list[str] = []

    def _fake_replay(_args: argparse.Namespace) -> dict[str, Any]:
        calls.append("replay")
        return {"status": "ok", "returncode": 0}

    def _fake_progress(_args: argparse.Namespace) -> dict[str, Any]:
        calls.append("progress")
        return {"status": "ok"}

    def _fake_calibration(_args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
        calls.append("calibration")
        return {"inputs": {"window_end_latest": "2026-04-03"}}, {"status": "ok"}

    def _fake_posterior(_args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
        calls.append("posterior")
        return {"governed": {"window_end_latest": "2026-04-03"}}, {"status": "ok"}

    def _fake_policy(
        _args: argparse.Namespace,
        calibration_rep: dict[str, Any],
        posterior_rep: dict[str, Any],
    ) -> dict[str, Any]:
        assert calibration_rep
        assert posterior_rep
        calls.append("policy")
        return {
            "status": "ok",
            "mode_selected": "bayes_kelly",
            "usage_contract": {
                "result_usage_scope": "position_sizing_mode_auto_policy_only",
                "facts_only": True,
            },
        }

    monkeypatch.setattr(
        m,
        "_run_replay_step",
        _fake_replay,
    )
    monkeypatch.setattr(
        m,
        "_run_weekly_progress_step",
        _fake_progress,
    )
    monkeypatch.setattr(
        m,
        "_run_calibration_step",
        _fake_calibration,
    )
    monkeypatch.setattr(
        m,
        "_run_posterior_step",
        _fake_posterior,
    )
    monkeypatch.setattr(
        m,
        "_run_mode_policy_step",
        _fake_policy,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "refresh_bayes_evidence_closure.py",
            "--start-day",
            "2025-05-01",
            "--end-day",
            "2026-04-03",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert calls == ["replay", "progress", "calibration", "posterior", "policy"]
    out = capsys.readouterr().out
    assert '"tool": "refresh_bayes_evidence_closure"' in out
    assert '"status": "ok"' in out
    assert '"result_usage_scope": "position_sizing_mode_auto_policy_only"' in out


def test_run_replay_step_reuses_canonical_replay_tool(monkeypatch: Any) -> None:
    from tools import replay_weekly_offline_eval_history as replay_tool

    captured: dict[str, object] = {}

    def _fake_main() -> int:
        captured["argv"] = list(sys.argv)
        return 0

    monkeypatch.setattr(replay_tool, "main", _fake_main)

    args = argparse.Namespace(
        plan_root="reports/trader_plans",
        start_day="2025-05-01",
        end_day="2026-04-03",
        replay_trader_types="default",
        replay_horizons="5,20,60",
        replay_retention_days=365,
        allow_missing_weeks=False,
        no_write=True,
    )

    out = m._run_replay_step(args)

    assert out.get("status") == "ok"
    argv = captured.get("argv")
    assert isinstance(argv, list)
    assert argv[:2] == ["replay_weekly_offline_eval_history.py", "--plan-root"]
    assert "--dry-run" in argv


def test_run_mode_policy_step_skips_when_compare_batch_missing(tmp_path: Path) -> None:
    args = argparse.Namespace(
        compare_batch_last_path=str(tmp_path / "missing_batch.json"),
        policy_as_of_date="",
        end_day="2026-04-03",
        no_write=True,
        policy_min_valid_windows=8,
        policy_min_delta_total_return=0.0,
        policy_max_drawdown_worsen_allowed=0.0,
        policy_max_age_days=21,
    )

    out = m._run_mode_policy_step(args, calibration_rep={}, posterior_rep={})

    assert out.get("status") == "skipped"
    assert out.get("reason") == "compare_batch_missing"
