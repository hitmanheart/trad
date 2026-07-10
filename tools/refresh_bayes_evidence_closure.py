"""
文件路径：tools/refresh_bayes_evidence_closure.py
文件名：refresh_bayes_evidence_closure.py
文件职责：把 Bayes 仓位证据维护收口为一条最小闭环工具，统一执行 governed-safe 周度重放、校准、后验与 auto 模式读板刷新。

我们想做什么（目标）：
- 避免未来再靠人工手拼多条命令补 Bayes 证据；
- 确保"补 history -> 刷 calibration -> 刷 posterior -> 刷 mode policy"是一条统一入口。

为什么要做（贴近炒股赚钱）：
- 如果证据长期断档，仓位算法会持续退回更保守的模式，可能错过该放大的机会；
- 如果证据刷新顺序错了，看到的读板可能还是旧结果，会误导真实仓位决策。

做完如何判断有没有用（验收）：
- 工具能输出统一摘要；
- `score_return_calibration_last.json`、`position_sizing_posterior_last.json`、`position_sizing_mode_policy_last.json`
  状态清楚且可直接定位原因。

当前定位：
- 该工具仅保留为显式 research/compare 入口，不属于正式交易计划默认刷新链；
- 默认窗口跟随当前公平对比口径：25 个交易日。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _split_csv(s: str) -> list[str]:
    return [x.strip() for x in str(s or "").split(",") if x.strip()]


def _pick_first_non_empty(*vals: Any) -> str | None:
    for v in vals:
        s = str(v or "").strip()
        if s:
            return s
    return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _int_policy_default(policy: dict[str, object], key: str) -> int:
    value = policy[key]
    if isinstance(value, int):
        return value
    raise TypeError(f"policy default {key} must be int")


def _float_policy_default(policy: dict[str, object], key: str) -> float:
    value = policy[key]
    if isinstance(value, (int, float)):
        return float(value)
    raise TypeError(f"policy default {key} must be numeric")


def _call_tool_main(*, argv: list[str], entrypoint: Any) -> int:
    old_argv = list(sys.argv)
    try:
        sys.argv = list(argv)
        rc = entrypoint()
        return int(rc or 0)
    finally:
        sys.argv = old_argv


def _run_replay_step(args: argparse.Namespace) -> dict[str, Any]:
    from tools import replay_weekly_offline_eval_history as replay_tool

    argv = [
        "replay_weekly_offline_eval_history.py",
        "--plan-root",
        str(args.plan_root),
        "--start-day",
        str(args.start_day),
        "--end-day",
        str(args.end_day),
        "--trader-types",
        str(args.replay_trader_types),
        "--horizons",
        str(args.replay_horizons),
        "--retention-days",
        str(int(args.replay_retention_days)),
    ]
    if bool(args.allow_missing_weeks):
        argv.append("--allow-missing-weeks")
    if bool(args.no_write):
        argv.append("--dry-run")

    rc = _call_tool_main(argv=argv, entrypoint=replay_tool.main)
    return {
        "status": "ok" if rc == 0 else "error",
        "returncode": int(rc),
        "plan_root": str(args.plan_root).replace("\\", "/"),
        "start_day": str(args.start_day),
        "end_day": str(args.end_day),
        "trader_types": _split_csv(str(args.replay_trader_types)),
        "horizons": [int(x) for x in _split_csv(str(args.replay_horizons)) if str(x).isdigit()],
        "write_enabled": not bool(args.no_write),
    }


def _run_weekly_progress_step(args: argparse.Namespace) -> dict[str, Any]:
    from zservices.preflight.readout.index_service import generate_weekly_evidence_progress_report

    rep = generate_weekly_evidence_progress_report(
        min_weeks_target=int(args.progress_min_weeks_target),
        write=(not bool(args.no_write)),
    )
    summary = _as_dict(rep.get("summary"))
    return {
        "status": str(rep.get("status") or "unknown"),
        "min_weeks_target": int(args.progress_min_weeks_target),
        "governed_safe_weeks": summary.get("unique_window_ends_real_weekly"),
        "remaining_to_target": summary.get("weeks_remaining"),
    }


def _run_calibration_step(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    from zservices.trading.score_return_calibration_service import (
        ScoreReturnCalibrationInputs,
        generate_score_return_calibration_report,
    )

    rep = generate_score_return_calibration_report(
        inputs=ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(args.offline_eval_history_dir),
            plan_root=str(args.plan_root),
            trader_types=_split_csv(str(args.calibration_trader_types)) or ["default"],
            horizons_days=[int(x) for x in _split_csv(str(args.calibration_horizons)) if str(x).isdigit()] or [25],
            as_of_date=str(args.calibration_as_of_date or "").strip() or None,
            retention_days=int(args.calibration_retention_days),
            max_windows=int(args.calibration_max_windows),
            min_total_samples=int(args.calibration_min_total_samples),
            paper_min_total_samples=int(args.calibration_paper_min_total_samples),
            min_samples_per_bucket=int(args.calibration_min_samples_per_bucket),
            max_age_days=int(args.calibration_max_age_days),
        ),
        write=(not bool(args.no_write)),
    )
    diag = _as_dict(rep.get("diagnostics"))
    inputs = _as_dict(rep.get("inputs"))
    summary = {
        "status": str(diag.get("status") or rep.get("status") or "unknown"),
        "reason": str(diag.get("reason") or "") or None,
        "ready_for_governed_enforce": bool(diag.get("ready_for_governed_enforce")),
        "ready_for_paper_enforce": bool(diag.get("ready_for_paper_enforce")),
        "window_end_latest": str(inputs.get("window_end_latest") or "") or None,
        "n_samples_total": diag.get("n_samples_total"),
        "samples_by_horizon": _as_dict(diag.get("samples_by_horizon")),
        "paper_ready_horizons": _as_list(diag.get("paper_ready_horizons")),
        "paper_samples_by_horizon": _as_dict(diag.get("paper_samples_by_horizon")),
    }
    return rep, summary


def _run_posterior_step(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    from zcore.position_sizing.bayes_posterior import BayesPosteriorConfig
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    rep = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=str(args.offline_eval_history_dir),
            max_windows=int(args.posterior_max_windows),
            retention_days=int(args.posterior_retention_days),
            horizons_days=[int(x) for x in _split_csv(str(args.posterior_horizons)) if str(x).isdigit()] or [25],
            trader_types=_split_csv(str(args.posterior_trader_types)) or None,
            min_windows_per_trader=int(args.posterior_min_windows_per_trader),
            max_age_days=int(args.posterior_max_age_days),
            edge_definition=str(args.posterior_edge_definition),
            bayes_cfg=BayesPosteriorConfig(z_lcb=float(args.posterior_z_lcb)),
        ),
        write=(not bool(args.no_write)),
    )
    diag = _as_dict(rep.get("diagnostics"))
    governed = _as_dict(rep.get("governed"))
    summary = {
        "status": str(diag.get("status") or rep.get("status") or "unknown"),
        "reason": str(diag.get("reason") or "") or None,
        "ready_for_governed_enforce": bool(diag.get("ready_for_governed_enforce")),
        "ready_for_paper_enforce": bool(diag.get("ready_for_paper_enforce")),
        "window_end_latest": str(governed.get("window_end_latest") or "") or None,
        "window_ends_used": governed.get("window_ends_used"),
    }
    return rep, summary


def _run_mode_policy_step(
    args: argparse.Namespace,
    *,
    calibration_rep: dict[str, Any] | None,
    posterior_rep: dict[str, Any] | None,
) -> dict[str, Any]:
    from zservices.trading.position_sizing_mode_policy_service import (
        generate_position_sizing_mode_policy_report,
        get_position_sizing_mode_policy_defaults,
    )

    compare_path = Path(str(args.compare_batch_last_path))
    if not compare_path.exists():
        return {
            "status": "skipped",
            "reason": "compare_batch_missing",
            "compare_batch_last_path": str(compare_path).replace("\\", "/"),
        }

    calibration_inputs = _as_dict(_as_dict(calibration_rep).get("inputs"))
    posterior_governed = _as_dict(_as_dict(posterior_rep).get("governed"))
    as_of_date = _pick_first_non_empty(
        args.policy_as_of_date,
        args.end_day,
        calibration_inputs.get("window_end_latest"),
        posterior_governed.get("window_end_latest"),
    )
    policy_defaults = get_position_sizing_mode_policy_defaults()

    rep = generate_position_sizing_mode_policy_report(
        compare_batch_last_path=str(compare_path),
        as_of_date=str(as_of_date) if as_of_date else None,
        min_valid_windows=int(args.policy_min_valid_windows),
        min_delta_total_return=float(args.policy_min_delta_total_return),
        max_drawdown_worsen_allowed=float(args.policy_max_drawdown_worsen_allowed),
        max_age_days=int(args.policy_max_age_days),
        write=(not bool(args.no_write)),
        context={"tool": "refresh_bayes_evidence_closure"},
    )
    diagnostics = _as_dict(rep.get("diagnostics"))
    decision = _as_dict(rep.get("decision"))
    evidence = _as_dict(rep.get("evidence"))
    usage_contract = _as_dict(rep.get("usage_contract"))
    return {
        "status": str(rep.get("status") or diagnostics.get("status") or "unknown"),
        "reason": str(decision.get("reason_human") or decision.get("reason") or diagnostics.get("reason") or "") or None,
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "mode_selected": str(decision.get("mode_selected") or "") or None,
        "window_end_max": str(evidence.get("window_end_max") or "") or None,
        "compare_batch_last_path": str(compare_path).replace("\\", "/"),
        "as_of_date": str(as_of_date) if as_of_date else None,
        "policy_defaults": policy_defaults,
        "usage_contract": dict(usage_contract) if usage_contract else None,
    }


def _build_parser() -> argparse.ArgumentParser:
    from zservices.trading.position_sizing_mode_policy_service import get_position_sizing_mode_policy_defaults

    policy_defaults = get_position_sizing_mode_policy_defaults()
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", default="reports/trader_plans")
    ap.add_argument("--offline-eval-history-dir", default="runtime_data/trading_plan_offline_eval_history")
    ap.add_argument("--start-day", default="", help="YYYY-MM-DD；不传则必须配合 --skip-replay")
    ap.add_argument("--end-day", default="", help="YYYY-MM-DD；不传则必须配合 --skip-replay")
    ap.add_argument("--skip-replay", action="store_true", help="只刷新既有 history 上的 Bayes 证据，不补 governed-safe replay")
    ap.add_argument("--allow-missing-weeks", action="store_true", help="透传给 replay 工具；默认不建议")
    ap.add_argument("--no-write", action="store_true", help="只读演练，不写任何 SSOT")

    ap.add_argument("--replay-trader-types", default="stable,trend,opportunistic,explorer")
    ap.add_argument("--replay-horizons", default="25")
    ap.add_argument("--replay-retention-days", type=int, default=365)

    ap.add_argument("--progress-min-weeks-target", type=int, default=12)

    ap.add_argument("--calibration-trader-types", default="default")
    ap.add_argument("--calibration-horizons", default="25")
    ap.add_argument("--calibration-max-windows", type=int, default=52)
    ap.add_argument("--calibration-retention-days", type=int, default=400)
    ap.add_argument("--calibration-min-total-samples", type=int, default=200)
    ap.add_argument("--calibration-paper-min-total-samples", type=int, default=80)
    ap.add_argument("--calibration-min-samples-per-bucket", type=int, default=20)
    ap.add_argument("--calibration-max-age-days", type=int, default=21)
    ap.add_argument("--calibration-as-of-date", default="")

    ap.add_argument("--posterior-horizons", default="25")
    ap.add_argument("--posterior-trader-types", default="", help="留空表示从 history 推断")
    ap.add_argument("--posterior-max-windows", type=int, default=52)
    ap.add_argument("--posterior-retention-days", type=int, default=400)
    ap.add_argument("--posterior-min-windows-per-trader", type=int, default=12)
    ap.add_argument("--posterior-max-age-days", type=int, default=21)
    ap.add_argument("--posterior-z-lcb", type=float, default=1.28)
    ap.add_argument(
        "--posterior-edge-definition",
        default="excess_vs_equal_weight",
        choices=["excess_vs_equal_weight", "absolute_total_return"],
    )

    ap.add_argument("--compare-batch-last-path", default="runtime_data/position_sizing_mode_offline_compare_batch_last.json")
    ap.add_argument("--policy-as-of-date", default="")
    ap.add_argument(
        "--policy-min-valid-windows",
        type=int,
        default=_int_policy_default(policy_defaults, "min_valid_windows"),
    )
    ap.add_argument(
        "--policy-min-delta-total-return",
        type=float,
        default=_float_policy_default(policy_defaults, "min_delta_total_return"),
    )
    ap.add_argument(
        "--policy-max-drawdown-worsen-allowed",
        type=float,
        default=_float_policy_default(policy_defaults, "max_drawdown_worsen_allowed"),
    )
    ap.add_argument(
        "--policy-max-age-days",
        type=int,
        default=_int_policy_default(policy_defaults, "max_age_days"),
    )
    return ap


def main() -> int:
    args = _build_parser().parse_args()

    if not bool(args.skip_replay):
        if not str(args.start_day).strip() or not str(args.end_day).strip():
            raise SystemExit("未传 --skip-replay 时，必须同时提供 --start-day 与 --end-day")

    summary: dict[str, Any] = {
        "tool": "refresh_bayes_evidence_closure",
        "facts_only": True,
        "inputs": {
            "plan_root": str(args.plan_root).replace("\\", "/"),
            "offline_eval_history_dir": str(args.offline_eval_history_dir).replace("\\", "/"),
            "start_day": str(args.start_day or ""),
            "end_day": str(args.end_day or ""),
            "skip_replay": bool(args.skip_replay),
            "write_enabled": not bool(args.no_write),
        },
        "steps": {},
        "status": "ok",
        "warnings": [],
    }

    try:
        if bool(args.skip_replay):
            summary["steps"]["replay_weekly_offline_eval_history"] = {
                "status": "skipped",
                "reason": "skip_replay_requested",
            }
        else:
            replay_summary = _run_replay_step(args)
            summary["steps"]["replay_weekly_offline_eval_history"] = replay_summary
            if str(replay_summary.get("status")) != "ok":
                summary["status"] = "error"
                print(json.dumps(summary, ensure_ascii=False, indent=2))
                return 2

        summary["steps"]["weekly_evidence_progress"] = _run_weekly_progress_step(args)
        calibration_rep, calibration_summary = _run_calibration_step(args)
        summary["steps"]["score_return_calibration"] = calibration_summary
        posterior_rep, posterior_summary = _run_posterior_step(args)
        summary["steps"]["position_sizing_posterior"] = posterior_summary
        summary["steps"]["position_sizing_mode_policy"] = _run_mode_policy_step(
            args,
            calibration_rep=calibration_rep,
            posterior_rep=posterior_rep,
        )
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        summary["status"] = "error"
        summary["error"] = str(exc)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 2

    if not bool((summary["steps"].get("score_return_calibration") or {}).get("ready_for_governed_enforce")):
        summary["warnings"].append("score_return_calibration_not_ready_for_governed_enforce")
    if not bool((summary["steps"].get("position_sizing_posterior") or {}).get("ready_for_governed_enforce")):
        summary["warnings"].append("position_sizing_posterior_not_ready_for_governed_enforce")
    policy_step = summary["steps"].get("position_sizing_mode_policy") or {}
    if str(policy_step.get("status") or "") not in {"ok", "skipped"}:
        summary["warnings"].append("position_sizing_mode_policy_not_ready")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if str(summary.get("status")) == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
