"""
文件路径：zservices/preflight/paper_trading_feedback_service.py
文件名：paper_trading_feedback_service.py
主要功能/职责：
- 从本地 SSOT `runtime_data/paper_trading_last.json` 派生一个"可被治理链路稳定消费"的小型反馈摘要（facts-only）。
- 不触发下载/不依赖数据库/不修改交易行为；仅做事实汇总与可回放指针。

动机：
- `paper_trading_last.json` 可能包含较大的 history 序列（portfolio/trade/order history），直接在治理链路频繁读取会放大 I/O 与解析成本；
- 将核心字段（窗口、计划覆盖、核心指标）收敛为一个稳定小 SSOT，便于 promotion_evidence / paper 晋升门禁消费。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
)

RUNTIME_DIR = Path("runtime_data")
PAPER_LAST_DEFAULT = RUNTIME_DIR / "paper_trading_last.json"
OUT_LAST_DEFAULT = RUNTIME_DIR / "paper_trading_feedback_last.json"
CONFIG_PATH_DEFAULT = Path("config/system/paper_feedback_gate_config.json")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_float(x: object) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def _safe_int(x: object) -> int | None:
    try:
        if x is None:
            return None
        return int(x)
    except (TypeError, ValueError):
        return None


def _try_compute_recent_plan_coverage(
    *,
    plan_root: str | None,
    window_end: str | None,
    recent_horizon_trading_days: int = 60,
) -> dict[str, Any] | None:
    """Compute plan coverage for the most recent N trading days (best-effort).

    人话：长周期（例如 260 天）里早期缺计划会把 plan_coverage_ratio 拉低，
    但我们更关心"最近一段时间是否链路完整"，用于 paper-only 的自反馈门禁更合理。
    """

    pr = str(plan_root or "").strip()
    we = str(window_end or "").strip()
    hz = int(recent_horizon_trading_days)
    if (not pr) or (not we) or hz <= 0:
        return None

    try:
        try:
            end_d = date.fromisoformat(we)
        except ValueError:
            return None

        # calendar_service 仅用于"交易日列表"（本地、确定性）；若不可用则直接降级不计算。
        try:
            from zservices.trading.calendar_service import get_calendar_service
        except (ImportError, AttributeError):
            return None

        cal = get_calendar_service()
        start_guess = (end_d - timedelta(days=500)).isoformat()
        res = cal.get_trading_days(start_date=start_guess, end_date=we)
        days = [str(x) for x in (res.trading_days or []) if str(x)]
        if not days:
            return None

        tail = days[-hz:] if len(days) >= hz else list(days)
        expected = int(len(tail))
        present = 0
        missing = 0
        root = Path(pr)
        for d in tail:
            plan_dir = root / str(d)
            if resolve_current_formal_team_plan_path(plan_dir) is not None:
                present += 1
            else:
                missing += 1

        cov = float(present / expected) if expected > 0 else 0.0
        return {
            "recent_horizon_trading_days": int(hz),
            "plan_root": str(pr).replace("\\", "/"),
            "window_end": str(we),
            "plan_days_expected_recent": int(expected),
            "plan_days_present_recent": int(present),
            "plan_missing_days_count_recent": int(missing),
            "plan_coverage_ratio_recent": float(cov),
        }
    except (OSError, AttributeError, TypeError, ValueError):
        return None


def load_paper_feedback_gate_config(*, config_path: str | Path | None = None) -> dict[str, Any]:
    """Load paper self-feedback gate config (git-tracked). Missing file is allowed.

    Notes:
    - This config controls *paper-only* governance gates (promotion evidence / auto evolution).
    - Default is conservative-but-non-blocking on missing feedback to avoid business interruption.
    """

    default: dict[str, Any] = {
        "schema_version": 1,
        # If true: missing paper_trading_feedback_last.json becomes a blocker for promotion decisions.
        # Default false: missing feedback is treated as "not ready yet" (warn-only).
        "enforce_missing_feedback": False,
        # Hard thresholds (paper-only):
        "min_plan_coverage_ratio": 0.90,
        "min_portfolio_days": 20,
    }

    p = Path(config_path) if config_path is not None else CONFIG_PATH_DEFAULT
    raw = _safe_read_json_dict(p)
    if isinstance(raw, dict) and raw:
        out = dict(default)
        out.update(dict(raw))
        return out
    return dict(default)


def generate_paper_trading_feedback_report(
    *,
    paper_last_path: str | Path | None = None,
    out_last_path: str | Path | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Derive a small facts-only feedback summary from paper_trading_last.json."""

    p = Path(paper_last_path) if paper_last_path is not None else PAPER_LAST_DEFAULT
    out_p = Path(out_last_path) if out_last_path is not None else OUT_LAST_DEFAULT

    base: dict[str, Any] = {
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "inputs": {"paper_last_path": str(p).replace("\\", "/")},
        "status": "missing",
        "reason": "",
        "paper": {},
        "summary": {},
        "metrics_basic": {},
        "metrics_periodic_summary": {},
    }

    paper_last = _safe_read_json_dict(p)
    if not isinstance(paper_last, dict) or not paper_last:
        base["reason"] = "paper_last_missing_or_invalid"
        if write:
            _safe_write_json(out_p, base)
        return base

    paper_status = str(paper_last.get("status") or "")
    reasons = paper_last.get("reasons") if isinstance(paper_last.get("reasons"), list) else []
    window_end = str(paper_last.get("window_end") or "").strip() or None
    window_start = str(paper_last.get("window_start") or "").strip() or None

    result = paper_last.get("result") if isinstance(paper_last.get("result"), dict) else {}
    mb = result.get("metrics_basic") if isinstance(result.get("metrics_basic"), dict) else {}
    mp = result.get("metrics_periodic") if isinstance(result.get("metrics_periodic"), dict) else {}

    ph = result.get("portfolio_history")
    portfolio_days = int(len(ph) - 1) if isinstance(ph, list) and len(ph) >= 2 else 0

    plan_cov = _safe_float(paper_last.get("plan_coverage_ratio"))
    plan_expected = _safe_int(paper_last.get("plan_days_expected"))
    plan_present = _safe_int(paper_last.get("plan_days_present"))
    plan_missing_cnt = _safe_int(paper_last.get("plan_missing_days_count"))
    universe_size = _safe_int(paper_last.get("universe_size"))
    plan_root = None
    epoch_reset_day = None
    try:
        inputs = paper_last.get("inputs") if isinstance(paper_last.get("inputs"), dict) else {}
        plan_root = str(inputs.get("plan_root") or "").strip() or None
    except (AttributeError, TypeError, ValueError):
        plan_root = None
    try:
        epoch = paper_last.get("epoch") if isinstance(paper_last.get("epoch"), dict) else {}
        epoch_reset_day = str(epoch.get("reset_day") or "").strip() or None
    except (AttributeError, TypeError, ValueError):
        epoch_reset_day = None

    gate_cfg = load_paper_feedback_gate_config()
    min_portfolio_days = int(gate_cfg.get("min_portfolio_days", 20) or 20)
    portfolio_days_remaining = int(max(0, int(min_portfolio_days) - int(portfolio_days)))
    blocker_source = (
        f"account_epoch_reset_at:{epoch_reset_day}"
        if epoch_reset_day and portfolio_days_remaining > 0
        else "paper_trading_window"
    )

    mb_success = bool(mb.get("success")) if isinstance(mb, dict) else False

    # Status mapping (facts-only, but avoid false blocking):
    # - "partial_data" is common when some symbols are dropped due to missing market data,
    #   yet the replay and metrics are still valid for the kept universe.
    paper_status_norm = paper_status.strip().lower()
    warnings: list[str] = []
    if (
        paper_status_norm == "partial_data"
        and "paper_window_too_short_after_epoch_reset" in {str(item) for item in reasons}
    ):
        status = "no_data"
        reason = "paper_window_too_short_after_epoch_reset"
    elif paper_status_norm in {"ok", "partial_data"} and mb_success:
        status = "ok"
        reason = ""
        if paper_status_norm == "partial_data":
            warnings.append("paper_last_partial_data")
    elif paper_status_norm in {"no_data", "missing", ""}:
        status = "no_data"
        reason = "paper_last_no_data"
    else:
        status = "error"
        reason = "paper_last_not_ok_or_metrics_failed"

    base["status"] = status
    base["reason"] = reason
    if warnings:
        base["warnings"] = list(warnings)
    base["paper"] = {
        "run_id": str(paper_last.get("run_id") or ""),
        "paper_status": paper_status,
        "reasons": list(reasons),
        "window_start": window_start,
        "window_end": window_end,
        "plan_root": str(plan_root or ""),
        "plan_coverage_ratio": plan_cov,
        "plan_days_expected": plan_expected,
        "plan_days_present": plan_present,
        "plan_missing_days_count": plan_missing_cnt,
        "universe_size": universe_size,
        "epoch_reset_day": epoch_reset_day,
    }

    # Keep only a stable, small subset for governance consumption.
    base["metrics_basic"] = {
        "success": bool(mb.get("success")) if isinstance(mb, dict) else False,
        "reason": str(mb.get("reason") or "") if isinstance(mb, dict) else "",
        "total_return": _safe_float(mb.get("total_return") if isinstance(mb, dict) else None),
        "sharpe_ratio": _safe_float(mb.get("sharpe_ratio") if isinstance(mb, dict) else None),
        "max_drawdown": _safe_float(mb.get("max_drawdown") if isinstance(mb, dict) else None),
        "win_rate": _safe_float(mb.get("win_rate") if isinstance(mb, dict) else None),
        "profit_factor": _safe_float(mb.get("profit_factor") if isinstance(mb, dict) else None),
        "volatility": _safe_float(mb.get("volatility") if isinstance(mb, dict) else None),
        "portfolio_days": int(portfolio_days),
    }

    weekly = mp.get("weekly") if isinstance(mp.get("weekly"), dict) else {}
    monthly = mp.get("monthly") if isinstance(mp.get("monthly"), dict) else {}
    base["metrics_periodic_summary"] = {
        "weekly": {
            "latest_period_return": _safe_float(weekly.get("latest_period_return")),
            "wow_return_delta": _safe_float(weekly.get("wow_return_delta")),
        },
        "monthly": {
            "latest_period_return": _safe_float(monthly.get("latest_period_return")),
            "mom_return_delta": _safe_float(monthly.get("mom_return_delta")),
            "yoy_return_delta": _safe_float(monthly.get("yoy_return_delta")),
        },
    }

    base["summary"] = {
        "window_end": window_end,
        "portfolio_days": int(portfolio_days),
        "min_portfolio_days": int(min_portfolio_days),
        "portfolio_days_remaining": int(portfolio_days_remaining),
        "portfolio_days_ready": bool(portfolio_days >= min_portfolio_days),
        "blocker_source": str(blocker_source),
        "plan_coverage_ratio": plan_cov,
        "total_return": _safe_float(base["metrics_basic"].get("total_return")),
        "max_drawdown_abs": abs(float(base["metrics_basic"].get("max_drawdown") or 0.0)),
    }

    recent = _try_compute_recent_plan_coverage(
        plan_root=plan_root,
        window_end=window_end,
        recent_horizon_trading_days=60,
    )
    if isinstance(recent, dict) and recent:
        # Keep keys stable and explicit; avoid breaking existing consumers.
        base["summary"]["plan_coverage_ratio_recent_60d"] = recent.get("plan_coverage_ratio_recent")
        base["summary"]["plan_days_expected_recent_60d"] = recent.get("plan_days_expected_recent")
        base["summary"]["plan_days_present_recent_60d"] = recent.get("plan_days_present_recent")
        base["summary"]["plan_missing_days_count_recent_60d"] = recent.get("plan_missing_days_count_recent")
        base["summary"]["recent_horizon_trading_days"] = recent.get("recent_horizon_trading_days")

    if write:
        _safe_write_json(out_p, base)
    return base


__all__ = ["PAPER_LAST_DEFAULT", "OUT_LAST_DEFAULT", "generate_paper_trading_feedback_report"]
