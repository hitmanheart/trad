#!/usr/bin/env python3
"""
文件路径：zservices/trading/position_sizing_mode_offline_compare_service.py
文件名：position_sizing_mode_offline_compare_service.py
文件职责：
- Phase 1.5 离线对照 canonical service（facts-only）：生成两套计划（PositionSizer kelly_cap_only vs bayes_kelly），并对比离线评估指标。

我们想做什么（目标）：
- 用同一份本地 SSOT，把“仓位模式（kelly_cap_only vs bayes_kelly）”的收益/回撤/交易次数差异数字化落盘，
  避免拍脑袋启用 bayes_kelly。

为什么要做（贴近炒股赚钱）：
- bayes_kelly 可能更稳（回撤更小/少折腾），也可能过度保守导致收益变差；必须用统一 offline_eval 口径做消融对照。

做完如何判断有没有用（验收）：
- 报告里必须给出：回测窗口（window_start/window_end/交易日数）、扣费后收益(total_return)、最大回撤(max_drawdown)、交易次数(trade_count)，
  以及 B-A 的差值（delta_*）；并写清 window_end 当天 PositionSizer 是否真的生效（mode_effective/apply_mode_effective/status/reason）。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import logging
import math
import os
import sys
import time
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeAlias

from zinfra.logging import get_logger
from zservices.trading.calendar_service import TradingCalendarService, get_calendar_service
from zservices.trading.research_evidence_resolver import (
    build_offline_compare_evidence_preflight,
    calibration_evidence_for_offline_compare,
    posterior_evidence_for_offline_compare,
    research_evidence_file_sha256,
    resolve_calibration_for_window,
    resolve_posterior_for_window,
)
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    apply_position_sizing_to_signals,
    build_executable_orders_from_signals,
    build_trading_plan_generation_config_with_overrides,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_offline_evaluation_service import generate_trading_plan_offline_evaluation_report

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "position_sizing_mode_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "position_sizing_mode_offline_compare_history"
OUT_BATCH_LAST = RUNTIME_DIR / "position_sizing_mode_offline_compare_batch_last.json"
OUT_BATCH_HIST_DIR = RUNTIME_DIR / "position_sizing_mode_offline_compare_batch_history"
OFF_EVAL_CACHE_ROOT_ENV = "POSITION_SIZING_MODE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT"
OFF_EVAL_CACHE_DIR = RUNTIME_DIR / "position_sizing_mode_offline_compare_off_eval_cache"
VERBOSE_IO_LOGS_ENV = "POSITION_SIZING_MODE_COMPARE_VERBOSE_IO_LOGS"
LOGGER = get_logger(__name__)
JsonDict: TypeAlias = dict[str, object]
JsonRows: TypeAlias = list[JsonDict]
RESEARCH_LOCAL_INTENT_CAP_MODE = "research_local_intent_cap_v1"


def _compare_usage_contract(*, compare_name: str) -> JsonDict:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def quiet_noisy_compare_loggers() -> None:
    """Reduce high-volume I/O debug logs during long offline compare runs."""
    if str(os.getenv(VERBOSE_IO_LOGS_ENV, "") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    get_logger("trad_data.sources.local.local_loader").setLevel(logging.WARNING)


def _off_eval_cache_dir() -> Path:
    override_root = str(os.getenv(OFF_EVAL_CACHE_ROOT_ENV, "") or "").strip()
    root = Path(override_root) if override_root else OFF_EVAL_CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str | bytes | bytearray):
            return float(value)
        if hasattr(value, "__float__"):
            return float(value)
        if hasattr(value, "__index__"):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _to_float(value: object, default: float = 0.0) -> float:
    coerced = _coerce_float(value)
    return float(default) if coerced is None else float(coerced)


def _to_int(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, str | bytes | bytearray):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)
    return int(default)


def _dedup_keep_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def build_compare_default_plan_inputs(*, snapshot_root: Path, day: str) -> JsonDict:
    snap = _snapshot_path_for(snapshot_root, day=str(day))
    snapshot = try_read_json(snap) or {}
    selected = [str(x) for x in _list_or_empty(snapshot.get("selected_symbols")) if str(x)]
    if not selected:
        by_trader = _dict_or_empty(snapshot.get("stock_selection_by_trader"))
        merged: list[str] = []
        for payload in by_trader.values():
            payload_dict = _dict_or_empty(payload)
            merged.extend([str(x) for x in _list_or_empty(payload_dict.get("selected_symbols")) if str(x)])
        selected = _dedup_keep_order(merged)

    snapshot_paths = {
        "runtime_history": str(snap).replace("\\", "/"),
        "runtime_latest": str(snap).replace("\\", "/"),
    }
    return {
        "default": {
            "as_of_date": str(day),
            "trader_type": "default",
            "candidate_pool": {
                "count": int(len(selected)),
                "preview": list(selected[:10]),
                "stock_selection_snapshot_paths": dict(snapshot_paths),
            },
        }
    }


def _resolve_account_snapshot_history_dir(account_snapshot_root: str | Path | None) -> Path | None:
    text = str(account_snapshot_root or "").strip()
    if not text:
        return None
    root = Path(text)
    if root.name == "account_snapshot_history":
        return root
    if root.name == "accounting":
        return root / "account_snapshot_history"
    candidate = root / "account_snapshot_history"
    return candidate if candidate.exists() else root


def _snapshot_has_effective_account_context(snapshot: Mapping[str, object]) -> bool:
    cash = _coerce_float(snapshot.get("cash"))
    total_value = _coerce_float(snapshot.get("current_portfolio_value"))
    if cash is None or not math.isfinite(cash) or cash < 0.0:
        return False
    if total_value is None or not math.isfinite(total_value) or total_value <= 0.0:
        return False
    return cash <= total_value


def _build_compare_account_config_from_snapshot(
    *, snapshot: Mapping[str, object], source: str, research_root: str | Path | None = None
) -> JsonDict:
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    positions = _dict_or_empty(snapshot.get("positions"))
    out: JsonDict = {
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": str(source),
        # Offline compare accounts are research inputs.  Keep the identity
        # explicit so team-fact writers never have to infer isolation from a
        # source-path spelling.
        "research_only": True,
        "research_root": str(research_root or "").replace("\\", "/"),
        "research_account_identity": {
            "source": "offline_compare_account_snapshot",
            "lane_id": "compare",
            "epoch_id": f"offline_compare:{source}",
            "as_of_date": str(snapshot.get("as_of_date") or ""),
            "research_only": True,
        },
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash),
        "available_cash": float(cash),
        "positions": dict(positions),
        "seats": _dict_or_empty(snapshot.get("seats")),
        "risk_inputs": {
            "current_portfolio_value": _to_float(snapshot.get("current_portfolio_value")),
            "peak_portfolio_value": _to_float(snapshot.get("peak_portfolio_value")),
            "day_start_portfolio_value": _to_float(snapshot.get("day_start_portfolio_value")),
            "intraday_peak_portfolio_value": _to_float(snapshot.get("intraday_peak_portfolio_value")),
        },
    }
    return out


def try_build_compare_account_config(
    *,
    day: str,
    account_snapshot_root: str | Path | None = None,
    research_root: str | Path | None = None,
) -> JsonDict:
    hist_dir = _resolve_account_snapshot_history_dir(account_snapshot_root)
    if hist_dir is not None:
        snap = try_read_json(hist_dir / f"{str(day)}_account_snapshot.json")
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if str(snap.get("as_of_date") or "") != str(day):
            return {}
        if not _snapshot_has_effective_account_context(snap):
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"isolated_account_snapshot_root({hist_dir.as_posix()})",
            research_root=research_root,
        )
    try:
        from zservices.accounting.account_snapshot_service import AccountSnapshotService

        snapshot_service = AccountSnapshotService()
        history_path = snapshot_service.paths.snapshot_history_path(as_of_date=str(day))
        snap = try_read_json(history_path)
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if str(snap.get("as_of_date") or "") != str(day):
            return {}
        if not _snapshot_has_effective_account_context(snap):
            return {}
        provenance_failure = snapshot_service.validate_snapshot_provenance(
            snapshot=snap,
            as_of_date=str(day),
            require_provenance=True,
        )
        if provenance_failure:
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"formal_account_snapshot_history_readonly({history_path.as_posix()})",
            research_root=research_root,
        )
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}


def _sha1_12(payload: Mapping[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _load_or_build_offline_eval_report(
    *,
    cache_key: Mapping[str, object] | None,
    plan_root: Path,
    window_end: str,
    hz: int,
) -> JsonDict:
    cache_path: Path | None = None
    if isinstance(cache_key, dict):
        cache_sha12 = _sha1_12(cache_key)
        cache_path = _off_eval_cache_dir() / f"{window_end}_{cache_sha12}_trading_plan_offline_eval.json"
        cached = try_read_json(cache_path)
        if isinstance(cached, dict):
            return cached

    rep = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",
    )
    payload = _dict_or_empty(rep) if isinstance(rep, dict) else {"error": "offline_eval_report_not_dict"}
    notes = payload.get("notes")
    notes_list: list[object] = notes if isinstance(notes, list) else []
    payload["notes"] = notes_list
    notes_list.append("generated_for=position_sizing_mode_offline_compare_service off-eval cache (facts-only)")
    if cache_path is not None:
        safe_write_json(cache_path, payload)
    return payload


def _build_off_eval_cache_key(
    *,
    plan_root: str,
    mode: str,
    apply_mode: str,
    eval_horizon_trading_days: int,
    max_trade_fraction_per_day: float,
    calibration_path: str | Path | None = None,
    posterior_path: str | Path | None = None,
) -> JsonDict:
    return {
        "schema_version": 5,
        "cache_scope": "position_sizing_mode_single_arm_offline_eval_v5",
        "plan_root": str(plan_root).replace("\\", "/"),
        "mode": str(mode),
        "apply_mode": str(apply_mode),
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": int(eval_horizon_trading_days),
        "max_trade_fraction_per_day": float(max_trade_fraction_per_day),
        "calibration_path": str(calibration_path or "").replace("\\", "/"),
        "calibration_sha256": research_evidence_file_sha256(calibration_path),
        "posterior_path": str(posterior_path or "").replace("\\", "/"),
        "posterior_sha256": research_evidence_file_sha256(posterior_path),
        "evidence_bridge_version": "paper_to_governed_in_memory_v1",
    }


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--window-end", help="YYYY-MM-DD (must have stock_selection_history snapshot)")
    g.add_argument("--window-ends", help="批量：用逗号或空格分隔多个 YYYY-MM-DD")
    g.add_argument("--window-ends-file", help="批量：文件路径；每行一个 YYYY-MM-DD（支持 # 注释）")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval window length (trading days)")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument("--calibration-path", default=None, help="显式隔离 score-return calibration 报告路径")
    ap.add_argument("--posterior-path", default=None, help="显式隔离 position-sizing posterior 报告路径")
    ap.add_argument(
        "--account-snapshot-root",
        default=None,
        help="研究 compare 可选：隔离账户快照根目录（accounting 或 account_snapshot_history）；默认仍读正式 runtime_data/accounting",
    )
    ap.add_argument("--plan-root-a", default="reports/position_sizing_mode_compare/plans_a")
    ap.add_argument("--plan-root-b", default="reports/position_sizing_mode_compare/plans_b")
    ap.add_argument(
        "--mode-a",
        default="kelly_cap_only",
        help=(
            "off|kelly_cap_only|bayes_kelly|bayes_kelly_sizing_overlay_v0|"
            "market_regime_position_overlay_v1|market_regime_position_overlay_4state_candidate_v1|"
            "research_local_intent_cap_v1(research only)"
        ),
    )
    ap.add_argument(
        "--mode-b",
        default="bayes_kelly",
        help=(
            "off|kelly_cap_only|bayes_kelly|bayes_kelly_sizing_overlay_v0|"
            "market_regime_position_overlay_v1|market_regime_position_overlay_4state_candidate_v1"
        ),
    )
    ap.add_argument("--apply-mode", default="enforce", help="shadow|enforce")
    ap.add_argument("--overwrite-plans", action="store_true", help="overwrite existing plan files under plan roots")
    ap.add_argument(
        "--skip-plan-generation",
        action="store_true",
        help="复用既有隔离计划，只跑 offline_eval；用于单窗口 apply_candidate 成本治理",
    )
    ap.add_argument(
        "--allow-long-plan-rebuild",
        action="store_true",
        help="允许大量重建隔离计划；未显式开启时，超过 --max-plan-build-count 会 fail-fast",
    )
    ap.add_argument(
        "--max-plan-build-count",
        type=int,
        default=40,
        help="未开启 --allow-long-plan-rebuild 时，最多允许新建/覆盖的隔离计划文件数量",
    )
    ap.add_argument("--resume", action="store_true", help="批量：若已存在相同参数的 history 结果则跳过（默认 fail-fast）")
    ap.add_argument("--continue-on-error", action="store_true", help="批量：某个窗口失败时继续跑下一个（默认遇错即停）")
    ap.add_argument("--max-trade-fraction-per-day", type=float, default=0.5, help="RebalanceScheduler 每日最多推进比例（0~1）")
    ap.add_argument("--require-evidence", action="store_true", help="若证据缺失/不就绪则直接失败（推荐开启）")
    ap.add_argument("--print-json", action="store_true", help="打印完整 JSON（默认只打印摘要一行，避免刷屏）")
    return ap.parse_args()


def _parse_window_ends(args: argparse.Namespace) -> list[str]:
    if getattr(args, "window_end", None):
        return [str(args.window_end).strip()]
    if getattr(args, "window_ends", None):
        raw = str(args.window_ends).strip().replace(",", " ")
        parts = [p.strip() for p in raw.split() if p.strip()]
        # Dedup while preserving order.
        seen: set[str] = set()
        out: list[str] = []
        for p in parts:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return out
    if getattr(args, "window_ends_file", None):
        path = Path(str(args.window_ends_file))
        if not path.exists():
            raise FileNotFoundError(f"window_ends_file_not_found:{path}")
        seen_file: set[str] = set()
        out_file: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            # Allow inline comment: "2026-03-02  # latest"
            token = s.split()[0].strip()
            if token and token not in seen_file:
                seen_file.add(token)
                out_file.append(token)
        return out_file
    raise RuntimeError("window_end_not_provided")


def _plan_path_for(plan_root: Path, *, day: str) -> Path:
    from zservices.trading.trading_plan_generation_shared import plan_path_for

    return Path(plan_path_for((plan_root / str(day)).as_posix(), None))


def _snapshot_path_for(snapshot_root: Path, *, day: str) -> Path:
    return snapshot_root / f"{str(day)}_stock_selection_by_trader.json"


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_position_sizing_mode_compare_plan_roots(*, plan_root_a: Path, plan_root_b: Path) -> JsonDict:
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for param_name, plan_root in {
        "plan_root_a": plan_root_a.resolve(),
        "plan_root_b": plan_root_b.resolve(),
    }.items():
        for root_name, root in protected_roots.items():
            if _is_path_equal_or_under(plan_root, root):
                return {
                    "ok": False,
                    "status": "error",
                    "reason": "position_sizing_mode_compare_plan_root_points_to_formal_root",
                    "parameter": param_name,
                    "protected_root": root_name,
                    "plan_root": str(plan_root).replace("\\", "/"),
                    "formal_root": str(root).replace("\\", "/"),
                    "facts_only": True,
                }
    return {"ok": True, "facts_only": True}


def _extract_metrics(rep: Mapping[str, object], *, trader_key: str) -> JsonDict:
    res = _dict_or_empty(rep.get("results"))
    blk = _dict_or_empty(res.get(trader_key))
    cand = _dict_or_empty(blk.get("candidate"))
    m = _dict_or_empty(cand.get("metrics"))
    cost = _dict_or_empty(cand.get("execution_diagnostics")).get("cost")
    return {
        "success": bool(m.get("success")),
        "reason": m.get("reason"),
        "total_return": m.get("total_return"),
        "max_drawdown": m.get("max_drawdown"),
        "sharpe_ratio": m.get("sharpe_ratio"),
        "volatility": m.get("volatility"),
        "trade_count": m.get("trade_count"),
        "plan_coverage_ratio": blk.get("plan_coverage_ratio"),
        "universe_size": blk.get("universe_size"),
        "window_start": blk.get("window_start"),
        "window_end": blk.get("window_end"),
        "plan_missing_days_count": blk.get("plan_missing_days_count"),
        "cost": cost,
    }


def _delta(a: object, b: object) -> float | None:
    a_f = _coerce_float(a)
    b_f = _coerce_float(b)
    if a_f is None or b_f is None:
        return None
    return float(b_f) - float(a_f)


def _summarize_sizer_effects_on_day(plan_path: Path) -> JsonDict | None:
    plan = try_read_json(plan_path)
    if not isinstance(plan, dict):
        return None
    diag = _dict_or_empty(plan.get("diagnostics"))
    ps = _dict_or_empty(diag.get("position_sizing"))
    per = _dict_or_empty(ps.get("per_symbol"))

    shrunk = 0
    shrink_ratios: list[float] = []
    top: list[tuple[str, float, float, float]] = []
    for sym, row in per.items():
        if not isinstance(row, dict):
            continue
        base = row.get("base_target_position")
        fin = row.get("final_target_position")
        try:
            base_f = float(base or 0.0)
            fin_f = float(fin or 0.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if base_f <= 1e-12:
            continue
        ratio = float(fin_f / base_f)
        shrink_ratios.append(ratio)
        if ratio < 0.999:
            shrunk += 1
            top.append((str(sym), float(base_f), float(fin_f), float(ratio)))

    top.sort(key=lambda x: x[3])  # smallest ratio first
    return {
        "window_end_day": str(plan_path.parent.name),
        "position_sizing_diag": {
            "mode_requested": ps.get("mode_requested"),
            "mode_effective": ps.get("mode_effective"),
            "apply_mode_requested": ps.get("apply_mode_requested"),
            "apply_mode_effective": ps.get("apply_mode_effective"),
            "status": ps.get("status"),
            "reason": ps.get("reason"),
            "cap_method": ps.get("cap_method"),
        },
        "symbol_count": int(len(per)),
        "shrunk_symbol_count": int(shrunk),
        "shrink_ratio_summary": {
            "n": int(len(shrink_ratios)),
            "min": float(min(shrink_ratios)) if shrink_ratios else None,
            "p50": float(sorted(shrink_ratios)[len(shrink_ratios) // 2]) if shrink_ratios else None,
        },
        "most_shrunk_top5": [
            {"symbol": s, "base_target_position": b, "final_target_position": f, "ratio": r} for (s, b, f, r) in top[:5]
        ],
    }


_preflight_evidence = build_offline_compare_evidence_preflight


def inputs_fingerprint_sha1_12(*, args: argparse.Namespace) -> tuple[str, JsonDict]:
    # Fingerprint should NOT include window_end, so resume works for batch loops.
    fp = {
        "schema_version": 4,
        "compare_fairness_contract": "same_trader_signals_position_sizing_and_orders_recomputed_v3",
        "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
        "snapshot_root": str(args.snapshot_root),
        "calibration_path": str(getattr(args, "calibration_path", "") or ""),
        "calibration_sha256": research_evidence_file_sha256(getattr(args, "calibration_path", None)),
        "posterior_path": str(getattr(args, "posterior_path", "") or ""),
        "posterior_sha256": research_evidence_file_sha256(getattr(args, "posterior_path", None)),
        "account_snapshot_root": str(getattr(args, "account_snapshot_root", "") or ""),
        "plan_root_a": str(args.plan_root_a),
        "plan_root_b": str(args.plan_root_b),
        "mode_a": str(args.mode_a),
        "mode_b": str(args.mode_b),
        "apply_mode": str(args.apply_mode),
        "max_trade_fraction_per_day": float(args.max_trade_fraction_per_day),
        "require_evidence": bool(args.require_evidence),
        "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
        "fair_replay_b_from_a": True,
        "apply_mode_note": "facts-only compare; ExitPolicy fixed off; RebalanceScheduler fixed static_urgency_v1(enforce)",
    }
    raw = json.dumps(fp, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12], fp


def _is_fair_replay_plan_for_mode(plan_path: Path, *, mode: str) -> bool:
    plan = try_read_json(plan_path)
    if not isinstance(plan, dict):
        return False
    diag = _dict_or_empty(plan.get("diagnostics"))
    fair = _dict_or_empty(diag.get("position_sizing_compare_fair_replay"))
    if str(fair.get("status") or "") != "success":
        return False
    if str(fair.get("mode_requested") or "") != str(mode):
        return False
    if str(fair.get("claim_boundary") or "") != "same_trader_signals_position_sizing_and_orders_recomputed_v3":
        return False
    if not bool(fair.get("orders_rebuilt")):
        return False
    if not str(fair.get("inputs_sha1_12") or "").strip():
        return False
    return True


def _plan_root_content_sha256(*, plan_root: Path, days: Sequence[str]) -> str:
    """Bind offline-eval cache identity to the actual isolated plan bytes."""
    digest = hashlib.sha256()
    for day in sorted({str(item) for item in days if str(item).strip()}):
        plan_path = _plan_path_for(plan_root, day=day)
        digest.update(day.encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(plan_path.read_bytes())
        except OSError:
            digest.update(b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()


def baseline_signals_for_position_sizing(plan: Mapping[str, object]) -> dict[str, JsonDict]:
    signals = _list_or_empty(plan.get("signals"))
    diag = _dict_or_empty(plan.get("diagnostics"))
    ps = _dict_or_empty(diag.get("position_sizing"))
    per = _dict_or_empty(ps.get("per_symbol"))
    out: dict[str, JsonDict] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        base = None
        prow = _dict_or_empty(per.get(sym))
        for candidate in (
            prow.get("base_target_position"),
            row.get("policy_original_target_position"),
            row.get("original_target_position"),
            row.get("local_intended_target_position_before_position_sizing"),
            row.get("target_position"),
        ):
            coerced = _coerce_float(candidate)
            if coerced is not None:
                base = float(coerced)
                break
        out_row = dict(row)
        if base is not None:
            out_row["target_position"] = float(max(0.0, base))
            out_row.setdefault("local_intended_target_position_before_position_sizing", float(max(0.0, base)))
            out_row.setdefault("local_intended_target_position_semantic", "position_sizing_compare_archive_replay_local_intent")
            out_row.setdefault("local_intended_target_position_role", "local_intent_for_position_sizing_rebalance_scheduler_h3")
            out_row.setdefault("local_intended_target_position_source", "position_sizing_mode_offline_compare_fair_replay_adapter")
        out[sym] = out_row
    return out


def _apply_research_local_intent_cap(
    signals: Mapping[str, Mapping[str, object]],
) -> tuple[dict[str, JsonDict], JsonDict]:
    """Research-only: retain formal constraints but never raise a valid local target."""
    out: dict[str, JsonDict] = {}
    capped_symbols: list[str] = []
    missing_local_intent: list[str] = []
    unchanged_symbols: list[str] = []
    for symbol, raw_row in signals.items():
        row = dict(raw_row)
        local_target = _coerce_float(row.get("local_intended_target_position_before_position_sizing"))
        formal_target = _coerce_float(row.get("target_position"))
        symbol_text = str(symbol).strip()
        if local_target is None or local_target < 0.0:
            missing_local_intent.append(symbol_text)
            out[str(symbol)] = row
            continue
        if formal_target is None or formal_target <= float(local_target) + 1e-12:
            unchanged_symbols.append(symbol_text)
            out[str(symbol)] = row
            continue
        row["target_position"] = float(local_target)
        row["research_local_intent_cap_applied"] = True
        row["research_local_intent_cap_source"] = "local_intended_target_position_before_position_sizing"
        capped_symbols.append(symbol_text)
        out[str(symbol)] = row
    return out, {
        "status": "research_only",
        "contract_id": RESEARCH_LOCAL_INTENT_CAP_MODE,
        "purpose": "test_no_formal_amplification_above_valid_local_intent",
        "risk_hard_limits_preserved": True,
        "capped_symbol_count": int(len(capped_symbols)),
        "capped_symbols": capped_symbols,
        "missing_or_invalid_local_intent_count": int(len(missing_local_intent)),
        "missing_or_invalid_local_intent_symbols": missing_local_intent,
        "unchanged_symbol_count": int(len(unchanged_symbols)),
    }


def _vol_evidence_from_plan(plan: Mapping[str, object]) -> JsonDict | None:
    diag = _dict_or_empty(plan.get("diagnostics"))
    preview = diag.get("position_sizing_preview") if isinstance(diag.get("position_sizing_preview"), dict) else None
    if isinstance(preview, dict) and preview.get("annualized_volatility_by_symbol"):
        return dict(preview)

    ps = _dict_or_empty(diag.get("position_sizing"))
    per = _dict_or_empty(ps.get("per_symbol"))
    vols: dict[str, float] = {}
    for sym, row in per.items():
        if not isinstance(row, dict):
            continue
        try:
            row_payload = _dict_or_empty(row)
            v = _to_float(row_payload.get("volatility_annualized"))
        except (TypeError, ValueError, OverflowError):
            continue
        if v > 0.0:
            vols[str(sym)] = float(v)
    if not vols:
        return None
    return {"status": "success", "lookback_days": None, "annualized_volatility_by_symbol": vols}


def _extract_shares_by_symbol_from_account_config(account_config: Mapping[str, object] | None) -> dict[str, float]:
    positions = _dict_or_empty(account_config.get("positions") if isinstance(account_config, dict) else None)
    out: dict[str, float] = {}
    for sym_raw, row_raw in positions.items():
        sym = str(sym_raw or "").strip()
        row = _dict_or_empty(row_raw)
        if not sym:
            continue
        for candidate in (row.get("shares"), row.get("shares_total"), row_raw):
            shares = _to_float(candidate)
            if shares > 0.0:
                out[sym] = float(shares)
                break
    return out


def _extract_shares_by_symbol_from_signals(signals: Sequence[Mapping[str, object]] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in signals or []:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        sellable = _to_float(row.get("sellable_shares"))
        locked = _to_float(row.get("locked_shares_today"))
        shares = float(max(0.0, sellable) + max(0.0, locked))
        if shares > 0.0:
            out[sym] = float(shares)
    return out


def _build_fair_replay_portfolio_context(
    *,
    source_plan: Mapping[str, object],
    account_config: Mapping[str, object] | None,
) -> tuple[JsonDict, dict[str, float]]:
    diagnostics = _dict_or_empty(source_plan.get("diagnostics"))

    account = _dict_or_empty(account_config)
    source_day = str(_dict_or_empty(source_plan.get("plan_metadata")).get("as_of_date") or "").strip()
    account_day = str(account.get("as_of_date") or "").strip()
    if not account_day or (source_day and account_day != source_day):
        raise RuntimeError("fair_replay_account_context_date_unavailable")

    total_value_raw = account.get("total_value")
    cash_value_raw = account.get("available_cash")
    if cash_value_raw is None:
        cash_value_raw = account.get("cash")
    total_value_f = _coerce_float(total_value_raw)
    cash_value_f = _coerce_float(cash_value_raw)
    if total_value_f is None or not math.isfinite(total_value_f) or total_value_f <= 0.0:
        raise RuntimeError("fair_replay_account_nav_unavailable")
    if cash_value_f is None or not math.isfinite(cash_value_f) or cash_value_f < 0.0:
        raise RuntimeError("fair_replay_account_cash_unavailable")
    if cash_value_f > total_value_f:
        raise RuntimeError("fair_replay_account_cash_exceeds_nav")
    seat_budget = _dict_or_empty(diagnostics.get("team_seat_budget"))
    budget_inputs = _dict_or_empty(seat_budget.get("inputs"))
    if "total_value" in budget_inputs:
        frozen_nav = _coerce_float(budget_inputs.get("total_value"))
        if frozen_nav is None or not math.isfinite(frozen_nav) or not math.isclose(frozen_nav, total_value_f, rel_tol=1e-9, abs_tol=1e-6) or str(seat_budget.get("as_of_date") or "") != account_day:
            raise RuntimeError("fair_replay_source_account_nav_mismatch")

    shares_by_symbol = _extract_shares_by_symbol_from_account_config(account)
    if not shares_by_symbol:
        signal_rows = [_dict_or_empty(row) for row in _list_or_empty(source_plan.get("signals")) if isinstance(row, dict)]
        shares_by_symbol = _extract_shares_by_symbol_from_signals(signal_rows)

    positions_detected = ""
    port_diag = _dict_or_empty(diagnostics.get("portfolio"))
    positions_detected = str(port_diag.get("positions_schema_detected") or "")

    positions_weight_view = {str(sym): 0.0 for sym, shares in shares_by_symbol.items() if str(sym).strip() and float(shares or 0.0) > 0.0}
    return (
        {
            "total_value": float(total_value_f),
            "cash": float(cash_value_f),
            "positions": dict(positions_weight_view),
            "source": "position_sizing_mode_offline_compare_fair_replay",
            "positions_schema_detected": positions_detected or None,
            "account_as_of_date": account_day,
        },
        shares_by_symbol,
    )


def _fair_replay_inputs_sha1_12(
    *,
    source_plan: Mapping[str, object],
    account_config: Mapping[str, object] | None,
    mode: str,
    apply_mode: str,
    cfg: TradingPlanGenerationConfig,
    calibration_evidence: Mapping[str, object] | None,
    posterior_evidence: Mapping[str, object] | None,
) -> str:
    return _sha1_12(
        {
            "source_plan": dict(source_plan),
            "account_config": dict(account_config or {}),
            "mode": str(mode),
            "apply_mode": str(apply_mode),
            "config": dict(cfg.__dict__),
            "calibration_evidence": dict(calibration_evidence or {}),
            "posterior_evidence": dict(posterior_evidence or {}),
        }
    )


def write_fair_replay_position_sizing_plan(
    *,
    source_plan_path: Path,
    target_plan_path: Path,
    mode: str,
    apply_mode: str,
    cfg: TradingPlanGenerationConfig,
    overwrite: bool,
    calibration_evidence: Mapping[str, object] | None = None,
    posterior_evidence: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> None:
    src = try_read_json(source_plan_path)
    if not isinstance(src, dict):
        raise RuntimeError("fair_replay_source_plan_unavailable")
    input_identity = _fair_replay_inputs_sha1_12(
        source_plan=src,
        account_config=account_config,
        mode=mode,
        apply_mode=apply_mode,
        cfg=cfg,
        calibration_evidence=calibration_evidence,
        posterior_evidence=posterior_evidence,
    )
    if target_plan_path.exists() and not overwrite:
        existing = try_read_json(target_plan_path) or {}
        existing_diag = _dict_or_empty(existing.get("diagnostics"))
        existing_fair = _dict_or_empty(existing_diag.get("position_sizing_compare_fair_replay"))
        if _is_fair_replay_plan_for_mode(target_plan_path, mode=str(mode)) and existing_fair.get("inputs_sha1_12") == input_identity:
            return
        raise RuntimeError("fair_replay_existing_plan_incompatible_with_current_contract")

    target: JsonDict = copy.deepcopy(src)
    diagnostics = _dict_or_empty(target.get("diagnostics"))
    target["diagnostics"] = diagnostics
    source_diagnostics = _dict_or_empty(src.get("diagnostics"))
    signals = baseline_signals_for_position_sizing(src)
    plan_metadata = _dict_or_empty(target.get("plan_metadata"))
    as_of_date = str(plan_metadata.get("as_of_date") or source_plan_path.parent.name)
    source_day = str(source_plan_path.parent.name)
    if as_of_date != source_day:
        raise RuntimeError("fair_replay_source_plan_date_mismatch")

    if signals:
        research_local_intent_cap = str(mode).strip() == RESEARCH_LOCAL_INTENT_CAP_MODE
        out_signals, ps_diag = apply_position_sizing_to_signals(
            as_of_date=str(as_of_date),
            cfg=cfg,
            signals=dict(signals),
            vol_evidence=_vol_evidence_from_plan(src),
            mode_requested="off" if research_local_intent_cap else str(mode),
            apply_mode_requested=str(apply_mode),
            calibration_evidence=dict(calibration_evidence) if calibration_evidence is not None else None,
            posterior_evidence=dict(posterior_evidence) if posterior_evidence is not None else None,
        )
        if research_local_intent_cap:
            out_signals, cap_diag = _apply_research_local_intent_cap(out_signals)
            ps_diag["mode_requested"] = RESEARCH_LOCAL_INTENT_CAP_MODE
            ps_diag["mode_effective"] = RESEARCH_LOCAL_INTENT_CAP_MODE
            ps_diag["research_local_intent_cap"] = cap_diag
        target["signals"] = [dict(out_signals[s]) for s in signals.keys() if s in out_signals]
        diagnostics["position_sizing"] = dict(ps_diag)
        portfolio, shares_by_symbol = _build_fair_replay_portfolio_context(
            source_plan=src,
            account_config=account_config,
        )
        portfolio_diagnostics = _dict_or_empty(source_diagnostics.get("portfolio"))
        risk_hard_limits = _dict_or_empty(source_diagnostics.get("risk_hard_limits"))
        if not risk_hard_limits:
            risk_hard_limits = _dict_or_empty(portfolio_diagnostics.get("risk_hard_limits"))
        seat_state_snapshot = None
        if isinstance(account_config, dict):
            try:
                from zservices.trading.trading_plan_generation_service import (
                    build_order_builder_seat_state_snapshot,
                )

                seat_state_snapshot = build_order_builder_seat_state_snapshot(
                    plan_inputs_payload=None,
                    as_of_date=str(as_of_date),
                    trader_type="default",
                    account_config=account_config,
                    diagnostics={
                        "team_account_exposure": _dict_or_empty(source_diagnostics.get("team_account_exposure")),
                        "team_seat_budget": _dict_or_empty(source_diagnostics.get("team_seat_budget")),
                    },
                    load_json=lambda path: try_read_json(Path(str(path))) if str(path or "").strip() else None,
                )
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
                seat_state_snapshot = None
        orders, exec_diag = build_executable_orders_from_signals(
            as_of_date=str(as_of_date),
            cfg=cfg,
            portfolio=portfolio,
            shares_by_symbol=dict(shares_by_symbol),
            signals=dict(out_signals or {}),
            seat_state_snapshot=seat_state_snapshot,
            risk_hard_limits=dict(risk_hard_limits or {}),
            enable_rebalance=True,
        )
        diagnostics["executable_orders"] = _dict_or_empty(exec_diag)
        fair_status = "success"
        fair_reason = "same_trader_signals_repriced_and_orders_rebuilt_by_position_sizing_mode"
    else:
        target["signals"] = []
        diagnostics.pop("position_sizing", None)
        diagnostics["executable_orders"] = {
            "status": "skipped",
            "reason": "source_plan_has_no_signals",
            "order_count": 0,
            "facts_only": True,
        }
        orders = []
        fair_status = "success"
        fair_reason = "source_plan_has_no_signals"

    diagnostics["position_sizing_compare_fair_replay"] = {
        "status": fair_status,
        "reason": fair_reason,
        "mode_requested": str(mode),
        "apply_mode_requested": str(apply_mode),
        "source_plan_path": str(source_plan_path).replace("\\", "/"),
        "source_plan_sha1_12": _sha1_12(src),
        "inputs_sha1_12": input_identity,
        "claim_boundary": "same_trader_signals_position_sizing_and_orders_recomputed_v3",
        "orders_rebuilt": True,
        "order_count": int(len(orders)),
        "offline_compare_paper_evidence_bridge": bool(
            isinstance(calibration_evidence, dict)
            and isinstance(calibration_evidence.get("diagnostics"), dict)
            and bool(calibration_evidence["diagnostics"].get("offline_compare_paper_evidence_bridge"))
        ),
        "account_config_source": str((account_config or {}).get("source") or "") or None,
        "facts_only": True,
    }
    plan = _dict_or_empty(target.get("trading_plan"))
    try:
        orders_total_value = sum(_to_float(_dict_or_empty(row).get("value")) for row in orders)
    except (TypeError, ValueError, OverflowError):
        orders_total_value = 0.0
    target["trading_plan"] = {
        **dict(plan),
        "orders": list(orders),
        "total_value": float(max(0.0, orders_total_value)),
        "status": "position_sizing_compare_replayed_orders",
        "reason": "orders_rebuilt_from_repriced_signals; offline_eval_replays_signals_and_orders",
    }
    safe_write_json(target_plan_path, target)


def _find_latest_history_for_window_end(window_end: str) -> Path | None:
    if not OUT_HIST_DIR.exists():
        return None
    # Pattern example: 2026-03-02_4482a49f_position_sizing_mode_offline_compare.json
    cands = list(OUT_HIST_DIR.glob(f"{window_end}_*_position_sizing_mode_offline_compare.json"))
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime)
    return cands[-1]


def _maybe_resume_skip(*, window_end: str, fp_sha12: str, fp_obj: Mapping[str, object]) -> JsonDict | None:
    """
    若存在同 fingerprint 的 ok 结果，则直接返回该结果（用于 batch resume）。
    返回 None 表示不跳过。
    """
    p = _find_latest_history_for_window_end(window_end)
    if p is None:
        return None
    prev = try_read_json(p)
    if not isinstance(prev, dict):
        return None
    if str(prev.get("status") or "") != "ok":
        return None
    fp_prev = _dict_or_empty(prev.get("inputs_fingerprint"))
    sha_prev = str(fp_prev.get("sha1_12") or "").strip()
    if not sha_prev or sha_prev != str(fp_sha12):
        return None
    artifacts = _dict_or_empty(prev.get("artifacts"))
    days = [str(item) for item in _list_or_empty(artifacts.get("window_days"))]
    if not days:
        return None
    for branch in ("a", "b"):
        root = Path(str(fp_obj.get(f"plan_root_{branch}") or ""))
        if artifacts.get(f"plan_content_sha256_{branch}") != _plan_root_content_sha256(plan_root=root, days=days):
            return None
    # Attach artifact hint, but keep original payload mostly intact.
    prev = dict(prev)
    prev["notes"] = _list_or_empty(prev.get("notes")) + [f"resume_hit:history={p.as_posix()}"]
    return prev


def _batch_item_from_result(
    *,
    window_end: str,
    status: str,
    result: Mapping[str, object],
    duration_sec: float,
    reason: str | None = None,
    used_history_path: object | None = None,
) -> JsonDict:
    reason_metrics = _dict_or_empty(result.get("reason_metrics"))
    metrics = _dict_or_empty(result.get("metrics"))
    metrics_a = _dict_or_empty(metrics.get("a"))
    metrics_b = _dict_or_empty(metrics.get("b"))
    artifacts = _dict_or_empty(result.get("artifacts"))
    item: JsonDict = {
        "window_end": str(window_end),
        "status": str(status),
        "reason": str(reason if reason is not None else result.get("reason") or ""),
        "delta_total_return": reason_metrics.get("delta_total_return"),
        "delta_max_drawdown": reason_metrics.get("delta_max_drawdown"),
        "delta_trade_count": reason_metrics.get("delta_trade_count"),
        "success_a": metrics_a.get("success"),
        "success_b": metrics_b.get("success"),
        "reason_a": metrics_a.get("reason"),
        "reason_b": metrics_b.get("reason"),
        "universe_size_a": metrics_a.get("universe_size"),
        "universe_size_b": metrics_b.get("universe_size"),
        "plan_coverage_ratio_a": metrics_a.get("plan_coverage_ratio"),
        "plan_coverage_ratio_b": metrics_b.get("plan_coverage_ratio"),
        "plan_missing_days_count_a": metrics_a.get("plan_missing_days_count"),
        "plan_missing_days_count_b": metrics_b.get("plan_missing_days_count"),
        "duration_sec": float(duration_sec),
    }
    if used_history_path is not None:
        item["used_history_path"] = used_history_path
    if artifacts.get("out_hist_path") is not None:
        item["out_hist_path"] = artifacts.get("out_hist_path")
    return item


def _utc_now_ts() -> float:
    return time.time()


def run_one(
    *,
    args: argparse.Namespace,
    window_end: str,
    fp_sha12: str,
    fp_obj: Mapping[str, object],
    cal_svc: TradingCalendarService,
    plan_cfg: TradingPlanGenerationConfig,
    preflight: Mapping[str, object],
    window_days_override: list[str] | None = None,
    skip_plan_generation: bool = False,
    off_eval_cache_key_a: Mapping[str, object] | None = None,
    off_eval_cache_key_b: Mapping[str, object] | None = None,
) -> JsonDict:
    hz = int(args.eval_horizon_trading_days)
    mode_a = str(args.mode_a).strip()
    mode_b = str(args.mode_b).strip()
    apply_mode = str(args.apply_mode).strip()
    overwrite = bool(args.overwrite_plans)
    max_frac = float(args.max_trade_fraction_per_day)

    snapshot_root = Path(str(args.snapshot_root))
    plan_root_a = Path(str(args.plan_root_a))
    plan_root_b = Path(str(args.plan_root_b))

    # Evidence is resolved per window.  A batch must never reuse a newer
    # calibration/posterior report for an older window (future-evidence leak).
    calibration_resolution = resolve_calibration_for_window(window_end=str(window_end), explicit_path=getattr(args, "calibration_path", None))
    posterior_resolution = resolve_posterior_for_window(window_end=str(window_end), explicit_path=getattr(args, "posterior_path", None))
    effective_calibration_path = str(calibration_resolution.get("path") or "").strip() or None
    effective_posterior_path = str(posterior_resolution.get("path") or "").strip() or None

    # Evidence preflight: bayes_kelly requires both calibration + posterior to be ready.
    pre = _preflight_evidence(
        calibration_path=effective_calibration_path,
        posterior_path=effective_posterior_path,
    )
    pre["resolution"] = {
        "calibration": dict(calibration_resolution),
        "posterior": dict(posterior_resolution),
        "policy": "research_evidence_asof_window_end_v1",
    }
    calibration_preflight = _dict_or_empty(pre.get("calibration"))
    posterior_preflight = _dict_or_empty(pre.get("posterior"))
    bayes_modes = {"bayes_kelly", "bayes_kelly_sizing_overlay_v0"}
    if mode_a in bayes_modes or mode_b in bayes_modes:
        if not bool(calibration_preflight.get("ready_for_offline_compare")):
            raise RuntimeError(f"calibration_not_ready:{calibration_preflight.get('status')}:{calibration_preflight.get('reason')}")
        if not bool(posterior_preflight.get("ready_for_offline_compare")):
            raise RuntimeError(f"posterior_not_ready:{posterior_preflight.get('status')}:{posterior_preflight.get('reason')}")

    # Resolve window days (allow precomputed to avoid O(windows*horizon) calendar calls in batch).
    if window_days_override is not None:
        window_days = [str(x) for x in window_days_override if str(x)]
    else:
        from datetime import timedelta  # local import to keep header small

        start_guess = (date.fromisoformat(str(window_end)) - timedelta(days=400)).isoformat()
        res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(window_end))
        days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(window_end)]
        if not days:
            raise RuntimeError("calendar_empty_for_window_end")
        window_days = days[-hz:] if len(days) > hz else list(days)

    run_id = uuid.uuid4().hex[:8]
    generated_at = _utc_now_iso()

    # Generate plan files for each day.
    cfg = plan_cfg

    def _gen_one_root(*, plan_root: Path, mode: str, days_to_build: list[str]) -> None:
        plan_root.mkdir(parents=True, exist_ok=True)
        for d in days_to_build:
            out_dir = plan_root / str(d)
            out_dir.mkdir(parents=True, exist_ok=True)
            plan_path = _plan_path_for(plan_root, day=str(d))
            if plan_path.exists() and not overwrite:
                continue
            snap = _snapshot_path_for(snapshot_root, day=str(d))
            if not snap.exists():
                # Skip: offline eval will carry-forward and record missing days (facts-only).
                continue
            day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=getattr(args, "calibration_path", None))
            day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=getattr(args, "posterior_path", None))
            cfg_for_mode = TradingPlanGenerationConfig(
                **{
                    **cfg.__dict__,
                    "position_sizing_mode_requested_override": str(mode),
                    "position_sizing_apply_mode_requested_override": str(apply_mode),
                    "position_sizing_calibration_path_override": (str(day_cal.get("path") or "").strip() or None),
                    "position_sizing_posterior_path_override": (str(day_post.get("path") or "").strip() or None),
                    "position_sizing_candidate_behavior_allowed_override": True,
                    "rebalance_scheduler_mode_requested_override": "static_urgency_v1",
                    "rebalance_scheduler_apply_mode_requested_override": "enforce",
                    "rebalance_scheduler_max_trade_fraction_per_day_override": float(max_frac),
                    "exit_policy_apply_mode_requested_override": "off",
                }
            )
            plan_inputs = build_compare_default_plan_inputs(snapshot_root=snapshot_root, day=str(d))
            generate_trading_plan_for_date(
                as_of_date=str(d),
                trader_types=None,
                account_config=try_build_compare_account_config(
                    day=str(d),
                    account_snapshot_root=getattr(args, "account_snapshot_root", None),
                    research_root=out_dir.parent,
                ),
                output_dir=str(out_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                config=cfg_for_mode,
                prefer_governed_output=False,
                position_sizing_calibration_evidence=calibration_evidence_for_offline_compare(str(day_cal.get("path") or "").strip() or None),
                position_sizing_posterior_evidence=posterior_evidence_for_offline_compare(str(day_post.get("path") or "").strip() or None),
            )

    def _gen_fair_replay_root(*, source_plan_root: Path, plan_root: Path, mode: str, days_to_build: list[str]) -> None:
        plan_root.mkdir(parents=True, exist_ok=True)
        for d in days_to_build:
            source_plan_path = _plan_path_for(source_plan_root, day=str(d))
            if not source_plan_path.exists():
                continue
            out_dir = plan_root / str(d)
            out_dir.mkdir(parents=True, exist_ok=True)
            day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=getattr(args, "calibration_path", None))
            day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=getattr(args, "posterior_path", None))
            write_fair_replay_position_sizing_plan(
                source_plan_path=source_plan_path,
                target_plan_path=_plan_path_for(plan_root, day=str(d)),
                mode=str(mode),
                apply_mode=str(apply_mode),
                cfg=cfg,
                overwrite=bool(overwrite),
                calibration_evidence=calibration_evidence_for_offline_compare(str(day_cal.get("path") or "").strip() or None),
                posterior_evidence=posterior_evidence_for_offline_compare(str(day_post.get("path") or "").strip() or None),
                account_config=try_build_compare_account_config(
                    day=str(d),
                    account_snapshot_root=getattr(args, "account_snapshot_root", None),
                    research_root=plan_root,
                ),
            )

    def _plan_generation_cost_for_root(*, plan_root: Path, days_to_build: list[str]) -> JsonDict:
        snapshot_days = 0
        existing = 0
        to_build = 0
        missing_snapshot = 0
        for d in days_to_build:
            snap = _snapshot_path_for(snapshot_root, day=str(d))
            if not snap.exists():
                missing_snapshot += 1
                continue
            snapshot_days += 1
            plan_path = _plan_path_for(plan_root, day=str(d))
            if plan_path.exists():
                existing += 1
                if overwrite:
                    to_build += 1
            else:
                to_build += 1
        return {
            "plan_root": str(plan_root).replace("\\", "/"),
            "snapshot_days": int(snapshot_days),
            "existing_plan_files": int(existing),
            "missing_snapshot_days": int(missing_snapshot),
            "planned_build_count": int(to_build),
            "overwrite_plans": bool(overwrite),
        }

    cost_a = _plan_generation_cost_for_root(plan_root=plan_root_a, days_to_build=list(window_days))
    cost_b = _plan_generation_cost_for_root(plan_root=plan_root_b, days_to_build=list(window_days))
    total_planned_build_count = _to_int(cost_a.get("planned_build_count")) + _to_int(cost_b.get("planned_build_count"))
    max_plan_build_count = _to_int(getattr(args, "max_plan_build_count", 40), 40)
    plan_generation_cost: JsonDict = {
        "a": dict(cost_a),
        "b": dict(cost_b),
        "total_planned_build_count": total_planned_build_count,
        "max_plan_build_count": max_plan_build_count,
        "allow_long_plan_rebuild": bool(getattr(args, "allow_long_plan_rebuild", False)),
        "skip_plan_generation": bool(skip_plan_generation),
        "guard_status": "not_checked",
    }
    if not bool(skip_plan_generation):
        max_build = _to_int(plan_generation_cost.get("max_plan_build_count"), 40)
        total_build = _to_int(plan_generation_cost.get("total_planned_build_count"))
        if total_build > max_build and not bool(plan_generation_cost["allow_long_plan_rebuild"]):
            plan_generation_cost["guard_status"] = "blocked"
            raise RuntimeError(
                "position_sizing_mode_compare_plan_rebuild_too_heavy:"
                f"planned_build_count={total_build}>max_plan_build_count={max_build}; "
                "rerun without --overwrite-plans to reuse existing isolation plans, "
                "or pass --allow-long-plan-rebuild after explicitly accepting the long I/O cost"
            )
        plan_generation_cost["guard_status"] = "passed"
    else:
        plan_generation_cost["guard_status"] = "skipped_plan_generation"

    if not bool(skip_plan_generation):
        _gen_one_root(plan_root=plan_root_a, mode=mode_a, days_to_build=list(window_days))
        _gen_fair_replay_root(
            source_plan_root=plan_root_a,
            plan_root=plan_root_b,
            mode=mode_b,
            days_to_build=list(window_days),
        )

    # Run offline-eval on both plan roots (write=False to avoid overwriting global SSOT last).
    for d in window_days:
        target_path = _plan_path_for(plan_root_b, day=str(d))
        if not target_path.exists():
            continue  # Missing coverage remains the evaluator's responsibility.
        target = try_read_json(target_path) or {}
        fair_diag = _dict_or_empty(_dict_or_empty(target.get("diagnostics")).get("position_sizing_compare_fair_replay"))
        source = try_read_json(_plan_path_for(plan_root_a, day=str(d)))
        if (
            not _is_fair_replay_plan_for_mode(target_path, mode=mode_b)
            or fair_diag.get("apply_mode_requested") != apply_mode
            or source is None
            or fair_diag.get("source_plan_sha1_12") != _sha1_12(source)
        ):
            raise RuntimeError(f"fair_replay_existing_plan_incompatible_with_current_contract:{d}")
        day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=getattr(args, "calibration_path", None))
        day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=getattr(args, "posterior_path", None))
        account = try_build_compare_account_config(
            day=str(d),
            account_snapshot_root=getattr(args, "account_snapshot_root", None),
            research_root=plan_root_b,
        )
        expected_identity = _fair_replay_inputs_sha1_12(
            source_plan=source,
            account_config=account,
            mode=mode_b,
            apply_mode=apply_mode,
            cfg=cfg,
            calibration_evidence=calibration_evidence_for_offline_compare(str(day_cal.get("path") or "") or None),
            posterior_evidence=posterior_evidence_for_offline_compare(str(day_post.get("path") or "") or None),
        )
        if fair_diag.get("inputs_sha1_12") != expected_identity:
            raise RuntimeError(f"fair_replay_existing_plan_inputs_changed:{d}")
    if bool(getattr(args, "resume", False)):
        prev = _maybe_resume_skip(window_end=window_end, fp_sha12=fp_sha12, fp_obj=fp_obj)
        if prev is not None:
            return prev
    plan_content_a = _plan_root_content_sha256(plan_root=plan_root_a, days=window_days)
    plan_content_b = _plan_root_content_sha256(plan_root=plan_root_b, days=window_days)
    rep_a = _load_or_build_offline_eval_report(
        cache_key=({**off_eval_cache_key_a, "plan_content_sha256": plan_content_a} if off_eval_cache_key_a is not None else None),
        plan_root=plan_root_a,
        window_end=str(window_end),
        hz=int(hz),
    )
    rep_b = _load_or_build_offline_eval_report(
        cache_key=({**off_eval_cache_key_b, "plan_content_sha256": plan_content_b} if off_eval_cache_key_b is not None else None),
        plan_root=plan_root_b,
        window_end=str(window_end),
        hz=int(hz),
    )

    trader_key = f"default__{int(hz)}"
    m_a = _extract_metrics(rep_a, trader_key=trader_key)
    m_b = _extract_metrics(rep_b, trader_key=trader_key)

    effects_a = _summarize_sizer_effects_on_day(_plan_path_for(plan_root_a, day=str(window_end)))
    effects_b = _summarize_sizer_effects_on_day(_plan_path_for(plan_root_b, day=str(window_end)))

    delta_total = _delta(m_a.get("total_return"), m_b.get("total_return"))
    delta_dd = _delta(m_a.get("max_drawdown"), m_b.get("max_drawdown"))
    delta_trades = _delta(m_a.get("trade_count"), m_b.get("trade_count"))
    window_td = int(len(window_days))
    reason_metrics = {
        "window_trading_days": window_td,
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "mode_a": str(mode_a),
        "mode_b": str(mode_b),
        "delta_total_return": delta_total,
        "delta_max_drawdown": delta_dd,
        "delta_trade_count": delta_trades,
    }
    reason = (
        f"window={reason_metrics['window_start']}→{reason_metrics['window_end']}({window_td} trading_days); "
        f"modes={mode_a}→{mode_b}; "
        f"delta_total_return={delta_total}; delta_max_drawdown={delta_dd}; delta_trade_count={delta_trades}"
    )

    artifacts: JsonDict = {
        "window_days": list(window_days),
        "plan_content_sha256_a": plan_content_a,
        "plan_content_sha256_b": plan_content_b,
        "window_days_count": int(window_td),
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "mode_effects_on_window_end_plan": {
            "a": effects_a,
            "b": effects_b,
        },
        "plan_generation_cost": dict(plan_generation_cost),
    }
    out: JsonDict = {
        "schema_version": 1,
        "run_id": str(run_id),
        "generated_at": str(generated_at),
        "status": "ok",
        "reason": str(reason),
        "reason_metrics": dict(reason_metrics),
        "inputs_fingerprint": {"sha1_12": str(fp_sha12), "inputs": dict(fp_obj)},
        "inputs": {
            "window_end": str(window_end),
            "eval_horizon_trading_days": int(hz),
            "snapshot_root": str(snapshot_root).replace("\\", "/"),
            "account_snapshot_root": (str(Path(str(args.account_snapshot_root))).replace("\\", "/") if str(getattr(args, "account_snapshot_root", "") or "").strip() else None),
            "plan_root_a": str(plan_root_a).replace("\\", "/"),
            "plan_root_b": str(plan_root_b).replace("\\", "/"),
            "mode_a": str(mode_a),
            "mode_b": str(mode_b),
            "apply_mode": str(apply_mode),
            "overwrite_plans": bool(overwrite),
            "skip_plan_generation": bool(skip_plan_generation),
            "max_trade_fraction_per_day": float(max_frac),
            "require_evidence": bool(args.require_evidence),
            "evidence_resolution": {
                "calibration": dict(calibration_resolution),
                "posterior": dict(posterior_resolution),
                "policy": "research_evidence_asof_window_end_v1",
            },
            "plan_generation_cost": dict(plan_generation_cost),
        },
        "preflight": dict(pre),
        "metrics": {
            "a": dict(m_a),
            "b": dict(m_b),
            "delta": {
                "total_return": delta_total,
                "max_drawdown": delta_dd,
                "sharpe_ratio": _delta(m_a.get("sharpe_ratio"), m_b.get("sharpe_ratio")),
                "volatility": _delta(m_a.get("volatility"), m_b.get("volatility")),
                "trade_count": delta_trades,
            },
        },
        "artifacts": artifacts,
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "本工具默认固定 RebalanceScheduler=static_urgency_v1(enforce)，并禁用 ExitPolicy，避免引入隐藏变量。",
        ],
        "usage_contract": _compare_usage_contract(compare_name="position_sizing_mode_offline_compare"),
    }

    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_position_sizing_mode_offline_compare.json"
    safe_write_json(OUT_LAST, out)
    safe_write_json(out_hist, out)
    artifacts["out_last_path"] = str(OUT_LAST).replace("\\", "/")
    artifacts["out_hist_path"] = str(out_hist).replace("\\", "/")
    return out


def run_compare_from_args(args: argparse.Namespace) -> JsonDict:
    quiet_noisy_compare_loggers()

    window_ends = _parse_window_ends(args)
    if not window_ends:
        raise RuntimeError("window_ends_empty")

    root_validation = _validate_position_sizing_mode_compare_plan_roots(
        plan_root_a=Path(str(args.plan_root_a)),
        plan_root_b=Path(str(args.plan_root_b)),
    )
    if root_validation.get("ok") is not True:
        return {
            "schema_version": 1,
            "run_id": "",
            "generated_at": _utc_now_iso(),
            "status": "error",
            "reason": root_validation.get("reason"),
            "error": root_validation,
            "facts_only": True,
        }

    fp_sha12, fp_obj = inputs_fingerprint_sha1_12(args=args)
    off_eval_cache_key_a: JsonDict | None = {
        **_build_off_eval_cache_key(
            plan_root=str(args.plan_root_a),
            mode=str(args.mode_a),
            apply_mode=str(args.apply_mode),
            eval_horizon_trading_days=int(args.eval_horizon_trading_days),
            max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
            calibration_path=getattr(args, "calibration_path", None),
            posterior_path=getattr(args, "posterior_path", None),
        )
    }
    off_eval_cache_key_b: JsonDict | None = {
        **_build_off_eval_cache_key(
            plan_root=str(args.plan_root_b),
            mode=str(args.mode_b),
            apply_mode=str(args.apply_mode),
            eval_horizon_trading_days=int(args.eval_horizon_trading_days),
            max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
            calibration_path=getattr(args, "calibration_path", None),
            posterior_path=getattr(args, "posterior_path", None),
        )
    }
    if bool(args.overwrite_plans):
        off_eval_cache_key_a = None
        off_eval_cache_key_b = None
    is_batch = len(window_ends) > 1
    preflight = _preflight_evidence(
        calibration_path=getattr(args, "calibration_path", None),
        posterior_path=getattr(args, "posterior_path", None),
    )
    cal_svc = get_calendar_service()
    plan_cfg = build_trading_plan_generation_config_with_overrides(local_market_data_max_behind_symbols=10)

    if bool(args.overwrite_plans) and bool(args.resume):
        # Overwrite means "regen no matter what"; resume would be misleading.
        args.resume = False
    if bool(getattr(args, "skip_plan_generation", False)) and bool(args.overwrite_plans):
        raise RuntimeError("skip_plan_generation_conflicts_with_overwrite_plans")

    batch_started_at = _utc_now_iso()
    batch_t0 = _utc_now_ts()
    items: list[JsonDict] = []

    # Batch acceleration (high value, no business semantic change):
    # - Precompute each window_end's trading-day window once;
    # - Prebuild all required daily plans once per mode;
    # This avoids O(windows*horizon) repeated plan generation when windows overlap heavily.
    window_days_by_end: dict[str, list[str]] = {}
    all_days: list[str] | None = None
    if is_batch:
        from datetime import timedelta  # local import

        hz = int(args.eval_horizon_trading_days)
        # Precompute window_days for each end date (52 calls is cheap vs 6k plan generations).
        for we in window_ends:
            we = str(we).strip()
            if not we:
                continue
            start_guess = (date.fromisoformat(str(we)) - timedelta(days=400)).isoformat()
            res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(we))
            days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(we)]
            if not days:
                continue
            window_days_by_end[str(we)] = days[-hz:] if len(days) > hz else list(days)

        # Union all required days.
        union: set[str] = set()
        for dd in window_days_by_end.values():
            for d in dd:
                if str(d):
                    union.add(str(d))
        all_days = sorted(list(union))

        # Prebuild plans once (respects --overwrite-plans); skip when caller explicitly reuses isolation plans.
        if all_days and not bool(getattr(args, "skip_plan_generation", False)):
            plan_root_a = Path(str(args.plan_root_a))
            plan_root_b = Path(str(args.plan_root_b))
            overwrite = bool(args.overwrite_plans)
            max_frac = float(args.max_trade_fraction_per_day)
            mode_a = str(args.mode_a).strip()
            mode_b = str(args.mode_b).strip()
            apply_mode = str(args.apply_mode).strip()
            snapshot_root = Path(str(args.snapshot_root))

            cfg = build_trading_plan_generation_config_with_overrides(local_market_data_max_behind_symbols=10)

            def _gen_all_days(*, plan_root: Path, mode: str) -> None:
                plan_root.mkdir(parents=True, exist_ok=True)
                for d in all_days or []:
                    out_dir = plan_root / str(d)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    plan_path = _plan_path_for(plan_root, day=str(d))
                    if plan_path.exists() and not overwrite:
                        continue
                    snap = _snapshot_path_for(snapshot_root, day=str(d))
                    if not snap.exists():
                        continue
                    day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=getattr(args, "calibration_path", None))
                    day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=getattr(args, "posterior_path", None))
                    cfg_for_mode = TradingPlanGenerationConfig(
                        **{
                            **cfg.__dict__,
                            "position_sizing_mode_requested_override": str(mode),
                            "position_sizing_apply_mode_requested_override": str(apply_mode),
                            "position_sizing_calibration_path_override": (str(day_cal.get("path") or "").strip() or None),
                            "position_sizing_posterior_path_override": (str(day_post.get("path") or "").strip() or None),
                            "position_sizing_candidate_behavior_allowed_override": True,
                            "rebalance_scheduler_mode_requested_override": "static_urgency_v1",
                            "rebalance_scheduler_apply_mode_requested_override": "enforce",
                            "rebalance_scheduler_max_trade_fraction_per_day_override": float(max_frac),
                            "exit_policy_apply_mode_requested_override": "off",
                        }
                    )
                    plan_inputs = build_compare_default_plan_inputs(snapshot_root=snapshot_root, day=str(d))
                    generate_trading_plan_for_date(
                        as_of_date=str(d),
                        trader_types=None,
                        account_config=try_build_compare_account_config(
                            day=str(d),
                            account_snapshot_root=getattr(args, "account_snapshot_root", None),
                            research_root=out_dir.parent,
                        ),
                        output_dir=str(out_dir).replace("\\", "/"),
                        plan_inputs=plan_inputs,
                        config=cfg_for_mode,
                        prefer_governed_output=False,
                    )

            def _gen_all_days_fair_replay(*, source_plan_root: Path, plan_root: Path, mode: str) -> None:
                plan_root.mkdir(parents=True, exist_ok=True)
                for d in all_days or []:
                    source_plan_path = _plan_path_for(source_plan_root, day=str(d))
                    if not source_plan_path.exists():
                        continue
                    out_dir = plan_root / str(d)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=getattr(args, "calibration_path", None))
                    day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=getattr(args, "posterior_path", None))
                    write_fair_replay_position_sizing_plan(
                        source_plan_path=source_plan_path,
                        target_plan_path=_plan_path_for(plan_root, day=str(d)),
                        mode=str(mode),
                        apply_mode=str(apply_mode),
                        cfg=cfg,
                        overwrite=bool(overwrite),
                        calibration_evidence=calibration_evidence_for_offline_compare(str(day_cal.get("path") or "").strip() or None),
                        posterior_evidence=posterior_evidence_for_offline_compare(str(day_post.get("path") or "").strip() or None),
                        account_config=try_build_compare_account_config(
                            day=str(d),
                            account_snapshot_root=getattr(args, "account_snapshot_root", None),
                            research_root=plan_root,
                        ),
                    )

            def _batch_plan_build_count(*, plan_root: Path) -> int:
                n = 0
                for d in all_days or []:
                    snap = _snapshot_path_for(snapshot_root, day=str(d))
                    if not snap.exists():
                        continue
                    plan_path = _plan_path_for(plan_root, day=str(d))
                    if bool(overwrite) or not plan_path.exists():
                        n += 1
                return int(n)

            planned_build_count = _batch_plan_build_count(plan_root=plan_root_a) + _batch_plan_build_count(plan_root=plan_root_b)
            max_build = int(getattr(args, "max_plan_build_count", 40) or 40)
            if planned_build_count > max_build and not bool(getattr(args, "allow_long_plan_rebuild", False)):
                raise RuntimeError(
                    "position_sizing_mode_compare_plan_rebuild_too_heavy:"
                    f"planned_build_count={planned_build_count}>max_plan_build_count={max_build}; "
                    "rerun with --resume and without --overwrite-plans to reuse existing isolation plans, "
                    "or pass --allow-long-plan-rebuild after explicitly accepting the long I/O cost"
                )

            _gen_all_days(plan_root=plan_root_a, mode=mode_a)
            _gen_all_days_fair_replay(source_plan_root=plan_root_a, plan_root=plan_root_b, mode=mode_b)

    for idx, we in enumerate(window_ends, start=1):
        we = str(we).strip()
        if not we:
            continue

        t0 = _utc_now_ts()
        started_at = _utc_now_iso()
        try:
            out = run_one(
                args=args,
                window_end=we,
                fp_sha12=fp_sha12,
                fp_obj=fp_obj,
                cal_svc=cal_svc,
                plan_cfg=plan_cfg,
                preflight=preflight,
                window_days_override=(window_days_by_end.get(str(we)) if is_batch else None),
                skip_plan_generation=bool(getattr(args, "skip_plan_generation", False) or (is_batch and all_days)),
                off_eval_cache_key_a=(dict(off_eval_cache_key_a) if isinstance(off_eval_cache_key_a, dict) else None),
                off_eval_cache_key_b=(dict(off_eval_cache_key_b) if isinstance(off_eval_cache_key_b, dict) else None),
            )
            notes = _list_or_empty(out.get("notes"))
            if is_batch and any(str(note).startswith("resume_hit:history=") for note in notes):
                items.append(
                    _batch_item_from_result(
                        window_end=we,
                        status="skipped",
                        result=out,
                        duration_sec=0.0,
                        reason="resume_skip_existing_ok",
                        used_history_path=notes[-1] if notes else "",
                    )
                )
                continue
            ended_at = _utc_now_iso()
            dur = float(_utc_now_ts() - t0)
            out["timing"] = {"started_at_utc": started_at, "ended_at_utc": ended_at, "duration_sec": dur}

            if bool(args.print_json) and not is_batch:
                sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
            else:
                rm = _dict_or_empty(out.get("reason_metrics"))
                out_last_posix = OUT_LAST.as_posix()
                summary_line = " ".join(
                    [
                        "position_sizing_mode_compare_done",
                        f"window_end={we}",
                        f"modes={rm.get('mode_a')}->{rm.get('mode_b')}",
                        f"delta_total_return={rm.get('delta_total_return')}",
                        f"delta_max_drawdown={rm.get('delta_max_drawdown')}",
                        f"delta_trade_count={rm.get('delta_trade_count')}",
                        f"duration_sec={dur:.2f}",
                        f"out_last={out_last_posix}",
                    ]
                )
                if is_batch:
                    LOGGER.info("%s", summary_line)
                else:
                    sys.stdout.write(summary_line + "\n")

            items.append(
                _batch_item_from_result(
                    window_end=we,
                    status="ok",
                    result=out,
                    duration_sec=dur,
                )
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            dur = float(_utc_now_ts() - t0)
            items.append({"window_end": we, "status": "error", "error": repr(e), "duration_sec": dur})
            LOGGER.exception(
                "position_sizing_mode_compare_error window_end=%s duration_sec=%.2f error=%r",
                we,
                dur,
                e,
            )
            if not bool(args.continue_on_error):
                raise

        # Batch progress line (easy to grep)
        if is_batch:
            LOGGER.info(
                "batch_progress %s/%s window_end=%s action=run duration_sec=%.2f",
                idx,
                len(window_ends),
                we,
                dur,
            )

    if is_batch:
        batch_ended_at = _utc_now_iso()
        batch_dur = float(_utc_now_ts() - batch_t0)
        OUT_BATCH_HIST_DIR.mkdir(parents=True, exist_ok=True)
        batch_id = uuid.uuid4().hex[:8]
        batch = {
            "schema_version": 1,
            "batch_id": str(batch_id),
            "generated_at": _utc_now_iso(),
            "status": "ok" if all(x.get("status") in ("ok", "skipped") for x in items) else "partial",
            "timing": {"started_at_utc": batch_started_at, "ended_at_utc": batch_ended_at, "duration_sec": batch_dur},
            "inputs_fingerprint": {"sha1_12": str(fp_sha12), "inputs": dict(fp_obj)},
            "inputs": {
                "window_ends": list(window_ends),
                # 防止口径分叉：batch 必须显式记录关键口径（尤其是 eval_horizon 与模式对照）。
                "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
                "mode_a": str(args.mode_a).strip(),
                "mode_b": str(args.mode_b).strip(),
                "apply_mode": str(args.apply_mode).strip(),
                "max_trade_fraction_per_day": float(args.max_trade_fraction_per_day),
                "snapshot_root": str(Path(str(args.snapshot_root))).replace("\\", "/"),
                "account_snapshot_root": (str(Path(str(args.account_snapshot_root))).replace("\\", "/") if str(getattr(args, "account_snapshot_root", "") or "").strip() else None),
                "plan_root_a": str(Path(str(args.plan_root_a))).replace("\\", "/"),
                "plan_root_b": str(Path(str(args.plan_root_b))).replace("\\", "/"),
                "overwrite_plans": bool(args.overwrite_plans),
                "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
                "require_evidence": bool(args.require_evidence),
                "resume": bool(args.resume),
                "continue_on_error": bool(args.continue_on_error),
            },
            "items": list(items),
            "notes": [
                "batch 汇总仅用于提速与可观测性；单窗口的事实口径以 history JSON 为准。",
                "若要断点续跑，建议同时使用 --resume，并保持相同参数（fingerprint 相同才会跳过）。",
            ],
        }
        out_hist = OUT_BATCH_HIST_DIR / f"{batch_started_at.replace(':', '').replace('-', '')}_{batch_id}_position_sizing_mode_offline_compare_batch.json"
        safe_write_json(OUT_BATCH_LAST, batch)
        safe_write_json(out_hist, batch)
        out_batch_posix = OUT_BATCH_LAST.as_posix()
        LOGGER.info(
            "position_sizing_mode_compare_batch_done n=%s duration_sec=%.2f out_batch_last=%s",
            len(window_ends),
            batch_dur,
            out_batch_posix,
        )

    if is_batch:
        return batch
    return out if "out" in locals() and isinstance(out, dict) else {"status": "error", "reason": "compare_output_missing"}


def generate_position_sizing_mode_offline_compare_report(
    *,
    window_end: str | None = None,
    window_ends: str | None = None,
    window_ends_file: str | None = None,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = "runtime_data/stock_selection_history",
    calibration_path: str | None = None,
    posterior_path: str | None = None,
    account_snapshot_root: str | None = None,
    plan_root_a: str = "reports/position_sizing_mode_compare/plans_a",
    plan_root_b: str = "reports/position_sizing_mode_compare/plans_b",
    mode_a: str = "kelly_cap_only",
    mode_b: str = "bayes_kelly",
    apply_mode: str = "enforce",
    overwrite_plans: bool = False,
    allow_long_plan_rebuild: bool = False,
    max_plan_build_count: int = 40,
    skip_plan_generation: bool = False,
    resume: bool = False,
    continue_on_error: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    require_evidence: bool = False,
    print_json: bool = False,
) -> JsonDict:
    args = argparse.Namespace(
        window_end=(str(window_end).strip() if window_end is not None and str(window_end).strip() else None),
        window_ends=(str(window_ends).strip() if window_ends is not None and str(window_ends).strip() else None),
        window_ends_file=(str(window_ends_file).strip() if window_ends_file is not None and str(window_ends_file).strip() else None),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        snapshot_root=str(snapshot_root),
        calibration_path=(str(calibration_path).strip() if calibration_path is not None else None),
        posterior_path=(str(posterior_path).strip() if posterior_path is not None else None),
        account_snapshot_root=(
            str(account_snapshot_root).strip() if account_snapshot_root is not None and str(account_snapshot_root).strip() else None
        ),
        plan_root_a=str(plan_root_a),
        plan_root_b=str(plan_root_b),
        mode_a=str(mode_a),
        mode_b=str(mode_b),
        apply_mode=str(apply_mode),
        overwrite_plans=bool(overwrite_plans),
        skip_plan_generation=bool(skip_plan_generation),
        allow_long_plan_rebuild=bool(allow_long_plan_rebuild),
        max_plan_build_count=int(max_plan_build_count),
        resume=bool(resume),
        continue_on_error=bool(continue_on_error),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
        require_evidence=bool(require_evidence),
        print_json=bool(print_json),
    )
    return run_compare_from_args(args)


def main() -> int:
    run_compare_from_args(_parse_args())
    return 0


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "OUT_BATCH_LAST",
    "OUT_BATCH_HIST_DIR",
    "OFF_EVAL_CACHE_DIR",
    "_sha1_12",
    "_load_or_build_offline_eval_report",
    "calibration_evidence_for_offline_compare",
    "posterior_evidence_for_offline_compare",
    "generate_position_sizing_mode_offline_compare_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
