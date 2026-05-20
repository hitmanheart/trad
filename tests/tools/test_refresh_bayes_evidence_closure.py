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

from tools import refresh_bayes_evidence_closure as m


def test_refresh_bayes_evidence_closure_main_runs_steps_in_order(monkeypatch, capsys) -> None:
    calls: list[str] = []

    monkeypatch.setattr(
        m,
        "_run_replay_step",
        lambda args: calls.append("replay") or {"status": "ok", "returncode": 0},
    )
    monkeypatch.setattr(
        m,
        "_run_weekly_progress_step",
        lambda args: calls.append("progress") or {"status": "ok"},
    )
    monkeypatch.setattr(
        m,
        "_run_calibration_step",
        lambda args: ({"inputs": {"window_end_latest": "2026-04-03"}}, calls.append("calibration") or {"status": "ok"}),
    )
    monkeypatch.setattr(
        m,
        "_run_posterior_step",
        lambda args: ({"governed": {"window_end_latest": "2026-04-03"}}, calls.append("posterior") or {"status": "ok"}),
    )
    monkeypatch.setattr(
        m,
        "_run_mode_policy_step",
        lambda args, calibration_rep, posterior_rep: calls.append("policy")
        or {
            "status": "ok",
            "mode_selected": "bayes_kelly",
            "usage_contract": {
                "result_usage_scope": "position_sizing_mode_auto_policy_only",
                "facts_only": True,
            },
        },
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


def test_run_replay_step_reuses_canonical_replay_tool(monkeypatch) -> None:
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


def test_run_mode_policy_step_skips_when_compare_batch_missing(tmp_path) -> None:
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
