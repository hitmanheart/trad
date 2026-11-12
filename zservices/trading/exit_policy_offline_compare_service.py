#!/usr/bin/env python3
"""
文件路径：zservices/trading/exit_policy_offline_compare_service.py
文件名：exit_policy_offline_compare_service.py
文件职责：ExitPolicy 离线对照 canonical service（facts-only）：生成两套计划（exit_policy off vs enforce），并对比离线评估指标。

我们想做什么（目标）：
- 用同一份本地 SSOT 数据，把 `开/关 ExitPolicy` 的收益差异数字化落盘，避免拍脑袋启用卖出逻辑。

为什么要做（贴近炒股赚钱）：
- 卖出/减仓逻辑一旦做错，最常见的后果是：频繁折腾、手续费吃掉收益、回撤更大、甚至把盈利单卖飞。

做完如何判断有没有用（验收）：
- 报告里必须给出：回测窗口（window_start/window_end/交易日数）、扣费后收益(total_return)、最大回撤(max_drawdown)、交易次数(trade_count)，
  以及 on-off 的差值（delta_*），并写清 `ExitPolicy 生效多少只票/改了多少目标仓位`。
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import statistics
import sys
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeAlias

from zinfra.logging import get_logger
from zservices.trading.calendar_service import TradingCalendarService, get_calendar_service
from zservices.trading.offline_eval_history_source_policy import (
    iter_offline_eval_history_reports,
)
from zservices.trading.phase0_offline_compare_service import try_build_compare_account_config
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_trading_plan_generation_config_with_overrides,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "exit_policy_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "exit_policy_offline_compare_history"
OUT_BATCH_LAST = RUNTIME_DIR / "exit_policy_offline_compare_batch_last.json"
OUT_BATCH_HIST_DIR = RUNTIME_DIR / "exit_policy_offline_compare_batch_history"
CALIB_ASOF_CACHE_DIR = RUNTIME_DIR / "score_return_calibration_asof_cache"
OFF_EVAL_CACHE_ROOT_ENV = "EXIT_POLICY_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT"
OFF_EVAL_CACHE_DIR = RUNTIME_DIR / "exit_policy_offline_compare_off_eval_cache"
LOGGER = get_logger(__name__)
JsonDict: TypeAlias = dict[str, object]


def _safe_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if not isinstance(value, str | bytes | bytearray | int | float):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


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


def _off_eval_cache_dir() -> Path:
    override_root = str(os.getenv(OFF_EVAL_CACHE_ROOT_ENV, "") or "").strip()
    root = Path(override_root) if override_root else OFF_EVAL_CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _sha1_12(payload: Mapping[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--window-end", help="YYYY-MM-DD (must have stock_selection_history snapshot)")
    # nargs='+' makes it ergonomic: `--window-ends 2026-03-02 2026-02-23 ...`
    # We still accept comma/space in a single string for backward compatibility.
    g.add_argument("--window-ends", nargs="+", help="批量：多个 YYYY-MM-DD（可用空格分隔；也兼容逗号分隔的单字符串）")
    g.add_argument("--window-ends-file", help="批量：文件路径；每行一个 YYYY-MM-DD（支持 # 注释）")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval window length (trading days)")
    ap.add_argument("--exit-policy-horizon-days", type=int, default=5, help="ExitPolicy calibration horizon used for decisions")
    ap.add_argument("--calib-min-samples-per-bucket", type=int, default=20, help="校准桶最小样本数（用于避免 ExitPolicy 永远 keep；仅影响本工具生成的 as_of 校准缓存）")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument(
        "--offline-eval-history-dir",
        required=True,
        help="显式隔离 replay 的 offline_eval_reports/history 根；不得指向旧全局或正式根",
    )
    ap.add_argument("--account-snapshot-root", default=None, help="研究隔离账户快照根；不得指向正式 accounting")
    ap.add_argument("--position-sizing-mode-requested", default="kelly_cap_only", help="两侧固定使用的 PositionSizing 模式")
    ap.add_argument("--plan-root-off", default="reports/exit_policy_compare/plans_off")
    ap.add_argument("--plan-root-on", default="reports/exit_policy_compare/plans_on")
    ap.add_argument("--overwrite-plans", action="store_true", help="overwrite existing plan files under plan roots")
    ap.add_argument("--resume", action="store_true", help="批量：若已存在相同参数的 history 结果则跳过")
    ap.add_argument("--continue-on-error", action="store_true", help="批量：某个窗口失败时继续跑下一个（默认遇错即停）")
    ap.add_argument("--print-json", action="store_true", help="批量：打印每个窗口的完整 JSON（默认仅输出进度/汇总，避免刷屏）")
    return ap.parse_args()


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


def _validate_exit_policy_compare_plan_roots(*, plan_root_off: Path, plan_root_on: Path) -> JsonDict:
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for param_name, plan_root in {
        "plan_root_off": plan_root_off.resolve(),
        "plan_root_on": plan_root_on.resolve(),
    }.items():
        for root_name, root in protected_roots.items():
            if _is_path_equal_or_under(plan_root, root):
                return {
                    "ok": False,
                    "status": "error",
                    "reason": "exit_policy_compare_plan_root_points_to_formal_root",
                    "parameter": param_name,
                    "protected_root": root_name,
                    "plan_root": str(plan_root).replace("\\", "/"),
                    "formal_root": str(root).replace("\\", "/"),
                    "facts_only": True,
                }
    return {"ok": True, "facts_only": True}


def _resolve_isolated_offline_eval_history_dir(raw_path: str) -> Path:
    value = str(raw_path or "").strip()
    if not value:
        raise ValueError("isolated_offline_eval_history_dir_required")
    path = Path(value).resolve()
    protected_roots = {
        "legacy_global_offline_eval_history": Path(
            "runtime_data/trading_plan_offline_eval_history"
        ).resolve(),
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for root_name, root in protected_roots.items():
        if _is_path_equal_or_under(path, root):
            raise ValueError(f"offline_eval_history_dir_points_to_{root_name}")
    return path


def _extract_metrics(off: Mapping[str, object], *, trader_key: str) -> JsonDict:
    res = _safe_dict(off.get("results"))
    blk = _safe_dict(res.get(trader_key))
    cand = _safe_dict(blk.get("candidate"))
    m = _safe_dict(cand.get("metrics"))
    return {
        "success": bool(m.get("success")),
        "total_return": m.get("total_return"),
        "max_drawdown": m.get("max_drawdown"),
        "sharpe_ratio": m.get("sharpe_ratio"),
        "volatility": m.get("volatility"),
        "trade_count": m.get("trade_count"),
        "plan_coverage_ratio": blk.get("plan_coverage_ratio"),
        "window_start": blk.get("window_start"),
        "window_end": blk.get("window_end"),
        "plan_missing_days_count": blk.get("plan_missing_days_count"),
    }


def _delta(a: object, b: object) -> float | None:
    left = _safe_float(a)
    right = _safe_float(b)
    if left is None or right is None:
        return None
    return right - left


def _try_read_json(path: Path) -> JsonDict | None:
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


def _list_weekly_window_ends(hist_dir: Path) -> list[str]:
    """List window_end dates present in offline_eval_history (sorted asc)."""
    if not hist_dir.exists():
        return []
    wes: list[str] = []
    for report in iter_offline_eval_history_reports(hist_dir):
        s = str(report.get("window_end") or "").strip()
        if not s:
            path_text = str(report.get("_path") or "")
            s = Path(path_text).name[:10]
        try:
            date.fromisoformat(s)
        except ValueError:
            continue
        wes.append(s)
    wes = sorted(list(dict.fromkeys([str(x) for x in wes if str(x)])))
    return wes


def _offline_eval_history_sha256(hist_dir: Path) -> str:
    digest = hashlib.sha256()
    reports = iter_offline_eval_history_reports(hist_dir)
    paths = sorted(
        (Path(str(report.get("_path") or "")) for report in reports),
        key=lambda path: path.name,
    )
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(path.read_bytes())
        except OSError as exc:
            raise RuntimeError(f"offline_eval_history_read_failed:{path}") from exc
        digest.update(b"\0")
    return digest.hexdigest()


def _latest_window_end_leq(day: str, *, wes_sorted_asc: list[str]) -> str | None:
    """Pick latest weekly window_end <= day. Return None when no eligible evidence exists yet."""
    if not wes_sorted_asc:
        return None
    d = str(day).strip()
    if not d:
        return None
    i = bisect.bisect_right(wes_sorted_asc, d) - 1
    return str(wes_sorted_asc[i]) if i >= 0 else None


def _ensure_calibration_asof_cached(
    *,
    as_of_window_end: str,
    horizons_days: list[int],
    max_windows: int,
    retention_days: int,
    min_total_samples: int,
    min_samples_per_bucket: int,
    max_age_days: int,
    offline_eval_history_dir: Path,
    cache: dict[str, Path],
) -> Path | None:
    """Build (or reuse) a score->return calibration report as-of a given weekly window_end.

    Why: avoid look-ahead when replaying older windows.
    """
    we = str(as_of_window_end).strip()
    if not we:
        return None
    if we in cache and cache[we].exists():
        return cache[we]

    fp_obj = {
        "as_of_date": str(we),
        "trader_types": ["default"],
        "horizons_days": [int(x) for x in horizons_days],
        "max_windows": int(max_windows),
        "retention_days": int(retention_days),
        "min_total_samples": int(min_total_samples),
        "min_samples_per_bucket": int(min_samples_per_bucket),
        "max_age_days": int(max_age_days),
        "offline_eval_history_dir": str(offline_eval_history_dir).replace("\\", "/"),
    }
    fp_raw = json.dumps(fp_obj, ensure_ascii=True, sort_keys=True).encode("utf-8")
    fp_sha12 = hashlib.sha1(fp_raw).hexdigest()[:12]
    out_path = CALIB_ASOF_CACHE_DIR / f"{we}_{fp_sha12}_score_return_calibration_asof.json"
    if out_path.exists():
        cache[we] = out_path
        return out_path

    from zservices.trading.score_return_calibration_service import (
        ScoreReturnCalibrationInputs,
        generate_score_return_calibration_report,
    )

    inp = ScoreReturnCalibrationInputs(
        offline_eval_history_dir=str(offline_eval_history_dir).replace("\\", "/"),
        plan_root="reports/trader_plans",
        trader_types=["default"],
        horizons_days=[int(x) for x in horizons_days],
        as_of_date=str(we),
        retention_days=int(retention_days),
        max_windows=int(max_windows),
        min_total_samples=int(min_total_samples),
        min_samples_per_bucket=int(min_samples_per_bucket),
        max_age_days=int(max_age_days),
    )
    rep = generate_score_return_calibration_report(inputs=inp, write=False)
    notes = rep.setdefault("notes", [])
    if isinstance(notes, list):
        notes.append("generated_for=exit_policy_offline_compare_service (facts-only cache; no production overwrite)")
    _safe_write_json(out_path, rep if isinstance(rep, dict) else {"error": "calibration_not_dict"})
    cache[we] = out_path
    return out_path


def _mean(xs: list[float]) -> float | None:
    if not xs:
        return None
    try:
        return float(statistics.mean(xs))
    except TypeError:
        return None


def _median(xs: list[float]) -> float | None:
    if not xs:
        return None
    try:
        return float(statistics.median(xs))
    except TypeError:
        return None


def _rate(xs: list[bool]) -> float | None:
    if not xs:
        return None
    try:
        return float(sum(1 for x in xs if x) / len(xs))
    except TypeError:
        return None


def _numeric_values(rows: Sequence[Mapping[str, object]], key: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        value = _safe_float(row.get(key))
        if value is not None:
            values.append(value)
    return values


def _parse_window_ends(args: argparse.Namespace) -> list[str]:
    if getattr(args, "window_end", None):
        return [str(args.window_end).strip()]
    if getattr(args, "window_ends", None):
        we = args.window_ends
        if isinstance(we, list):
            raw = " ".join(str(x) for x in we if str(x).strip())
        else:
            raw = str(we)
        raw = raw.strip().replace(",", " ")
        parts = [p.strip() for p in raw.split() if p.strip()]
        # Dedup while preserving order.
        seen_inline: set[str] = set()
        out_inline: list[str] = []
        for p in parts:
            if p not in seen_inline:
                seen_inline.add(p)
                out_inline.append(p)
        return out_inline
    if getattr(args, "window_ends_file", None):
        path = Path(str(args.window_ends_file))
        if not path.exists():
            raise FileNotFoundError(f"window_ends_file_not_found:{path}")
        seen_file: set[str] = set()
        out_file: list[str] = []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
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


def _resolve_window_days(*, cal_svc: TradingCalendarService, window_end: str, hz: int) -> list[str]:
    from datetime import timedelta

    start_guess = (date.fromisoformat(str(window_end)) - timedelta(days=400)).isoformat()
    res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(window_end))
    trading_days = res.trading_days if isinstance(res.trading_days, list) else []
    days = [str(x) for x in trading_days if str(x) and str(x) <= str(window_end)]
    if not days:
        raise RuntimeError("calendar_empty_for_window_end")
    return days[-hz:] if len(days) > hz else list(days)


def _index_positions(plan: Mapping[str, object]) -> dict[str, float]:
    """Extract target_position by symbol from a plan payload (best-effort)."""
    sigs = plan.get("signals")
    if not isinstance(sigs, list):
        return {}
    out: dict[str, float] = {}
    for s in sigs:
        if not isinstance(s, dict):
            continue
        sym = str(s.get("symbol") or s.get("ts_code") or "").strip()
        if not sym:
            continue
        try:
            tp = s.get("target_position")
            if tp is None:
                continue
            out[sym] = float(tp)
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _summarize_exit_policy_flags(plan_on: Mapping[str, object]) -> JsonDict:
    """Summarize ExitPolicy-applied markers emitted by the plan generator (facts-only)."""
    sigs = plan_on.get("signals")
    if not isinstance(sigs, list):
        return {"exit_policy_applied_symbols_count": 0, "by_action": {}}
    applied = 0
    by_action: dict[str, int] = {}
    for s in sigs:
        if not isinstance(s, dict):
            continue
        if bool(s.get("exit_policy_applied")):
            applied += 1
            act = str(s.get("exit_policy_action") or "unknown")
            by_action[act] = int(by_action.get(act, 0)) + 1
    return {"exit_policy_applied_symbols_count": int(applied), "by_action": dict(by_action)}


def _summarize_exit_effects(*, plan_off_path: Path, plan_on_path: Path) -> JsonDict | None:
    """Compare a single-day plan to quantify ExitPolicy effects (facts-only)."""
    off = _try_read_json(plan_off_path)
    on = _try_read_json(plan_on_path)
    if not isinstance(off, dict) or not isinstance(on, dict):
        return None
    off_pos = _index_positions(off)
    on_pos = _index_positions(on)
    off_syms = set(off_pos.keys())
    on_syms = set(on_pos.keys())
    only_in_off = sorted(off_syms - on_syms)
    only_in_on = sorted(on_syms - off_syms)
    common = sorted(off_syms & on_syms)
    changed = 0
    exits = 0
    reduces = 0
    increases = 0
    max_abs_diff = 0.0
    # We intentionally use a looser epsilon than 1e-12: plans may differ by tiny float jitter
    # even when business semantics is effectively identical.
    EPS = 1e-4
    for sym in common:
        a = float(off_pos.get(sym) or 0.0)
        b = float(on_pos.get(sym) or 0.0)
        diff = float(b - a)
        ad = abs(diff)
        if ad > max_abs_diff:
            max_abs_diff = ad
        if ad <= EPS:
            continue
        changed += 1
        if b <= 1e-12 and a > 1e-12:
            exits += 1
        elif b < a:
            reduces += 1
        elif b > a:
            increases += 1
    return {
        "window_end_day": plan_on_path.parent.name,
        "symbols_only_in_off_count": int(len(only_in_off)),
        "symbols_only_in_on_count": int(len(only_in_on)),
        "changed_symbols_count": int(changed),
        "max_abs_target_position_diff": float(max_abs_diff),
        "diff_epsilon": float(EPS),
        "exit_to_zero_count": int(exits),
        "reduced_position_count": int(reduces),
        "increased_position_count": int(increases),
        "invariant_expected": "cap-down only: if ExitPolicy applied on this day, among common symbols increased_position_count should be 0",
        # Prefer explicit flags for `ExitPolicy真改了哪些票`，避免因为计划复用/缓存导致 off/on 计划不一致而误判。
        "exit_policy_flags_on_plan": _summarize_exit_policy_flags(on),
        "note": "changed_* is a raw off/on plan diff; use exit_policy_flags_on_plan as ground truth for ExitPolicy action.",
    }


def _generate_plans_for_days(
    *,
    days: list[str],
    plan_root: Path,
    mode: str,
    ep_hz: int,
    snapshot_root: Path,
    overwrite: bool,
    wes_sorted_asc: list[str],
    calib_cache: dict[str, Path],
    calib_min_samples_per_bucket: int,
    offline_eval_history_dir: Path,
    account_snapshot_root: str | Path | None,
    position_sizing_mode_requested: str,
) -> None:
    cfg = build_trading_plan_generation_config_with_overrides(
        local_market_data_max_behind_symbols=10
    )
    plan_root.mkdir(parents=True, exist_ok=True)

    for d in days:
        out_dir = plan_root / str(d)
        out_dir.mkdir(parents=True, exist_ok=True)
        plan_path = _plan_path_for(plan_root, day=str(d))
        if plan_path.exists() and not overwrite:
            continue
        snap = _snapshot_path_for(snapshot_root, day=str(d))
        if not snap.exists():
            continue

        asof_we = _latest_window_end_leq(str(d), wes_sorted_asc=wes_sorted_asc)
        cal_path = None
        if asof_we and mode != "off":
            cal_path = _ensure_calibration_asof_cached(
                as_of_window_end=str(asof_we),
                horizons_days=[5, 20, 60],
                max_windows=16,
                retention_days=180,
                min_total_samples=200,
                min_samples_per_bucket=int(calib_min_samples_per_bucket),
                max_age_days=21,
                offline_eval_history_dir=offline_eval_history_dir,
                cache=calib_cache,
            )
        cal_path_str = str(cal_path).replace("\\", "/") if cal_path is not None else None
        cfg_for_day = TradingPlanGenerationConfig(
            **{
                **cfg.__dict__,
                "position_sizing_mode_requested_override": str(position_sizing_mode_requested),
                "position_sizing_apply_mode_requested_override": "enforce",
                "rebalance_scheduler_mode_requested_override": "static_urgency_v1",
                "rebalance_scheduler_apply_mode_requested_override": "enforce",
                "rebalance_scheduler_max_trade_fraction_per_day_override": 0.5,
                "exit_policy_apply_mode_requested_override": "off" if mode == "off" else "enforce",
                "exit_policy_horizon_days_override": int(ep_hz),
                "exit_policy_require_ack_override": False,
                "exit_policy_calibration_path_override": cal_path_str,
            }
        )

        plan_inputs = {
            "default": {
                "as_of_date": str(d),
                "trader_type": None,
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {
                        "runtime_history": str(snap).replace("\\", "/"),
                        "runtime_latest": str(snap).replace("\\", "/"),
                    }
                },
            }
        }
        generate_trading_plan_for_date(
            as_of_date=str(d),
            trader_types=None,
            account_config=try_build_compare_account_config(
                day=str(d),
                account_snapshot_root=account_snapshot_root,
                research_root=out_dir.parent,
            ),
            output_dir=str(out_dir).replace("\\", "/"),
            plan_inputs=plan_inputs,
            config=cfg_for_day,
            prefer_governed_output=False,
        )


def _load_or_build_off_eval_report(
    *,
    cache_key: Mapping[str, object],
    plan_root: Path,
    window_end: str,
    hz: int,
) -> JsonDict:
    cache_sha12 = _sha1_12(cache_key)
    cache_path = _off_eval_cache_dir() / f"{window_end}_{cache_sha12}_trading_plan_offline_eval.json"
    cached = _try_read_json(cache_path)
    if isinstance(cached, dict):
        return cached

    rep = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
    )
    payload = _safe_dict(rep) if isinstance(rep, dict) else {"error": "offline_eval_report_not_dict"}
    notes = payload.get("notes")
    notes_list: list[object] = notes if isinstance(notes, list) else []
    payload["notes"] = notes_list
    notes_list.append("generated_for=exit_policy_offline_compare_service off-branch cache (facts-only)")
    _safe_write_json(cache_path, payload)
    return payload


def _run_one_window_end(
    *,
    window_end: str,
    hz: int,
    ep_hz: int,
    snapshot_root: Path,
    plan_root_off: Path,
    plan_root_on: Path,
    overwrite: bool,
    inputs_fingerprint: Mapping[str, object],
    wes_sorted_asc: list[str],
    calib_cache: dict[str, Path],
    calib_min_samples_per_bucket: int,
    offline_eval_history_dir: Path,
    account_snapshot_root: str | Path | None,
    position_sizing_mode_requested: str,
    window_days_override: list[str] | None = None,
    skip_plan_generation: bool = False,
    off_eval_cache_key: Mapping[str, object] | None = None,
) -> JsonDict:
    cal = get_calendar_service()
    if window_days_override is not None:
        window_days = [str(x) for x in window_days_override if str(x)]
    else:
        window_days = _resolve_window_days(cal_svc=cal, window_end=str(window_end), hz=int(hz))

    run_id = uuid.uuid4().hex[:8]
    generated_at = _utc_now_iso()

    if not bool(skip_plan_generation):
        _generate_plans_for_days(
            days=list(window_days),
            plan_root=plan_root_off,
            mode="off",
            ep_hz=int(ep_hz),
            snapshot_root=snapshot_root,
            overwrite=bool(overwrite),
            wes_sorted_asc=list(wes_sorted_asc),
            calib_cache=calib_cache,
            calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
            offline_eval_history_dir=offline_eval_history_dir,
            account_snapshot_root=account_snapshot_root,
            position_sizing_mode_requested=str(position_sizing_mode_requested),
        )
        _generate_plans_for_days(
            days=list(window_days),
            plan_root=plan_root_on,
            mode="on",
            ep_hz=int(ep_hz),
            snapshot_root=snapshot_root,
            overwrite=bool(overwrite),
            wes_sorted_asc=list(wes_sorted_asc),
            calib_cache=calib_cache,
            calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
            offline_eval_history_dir=offline_eval_history_dir,
            account_snapshot_root=account_snapshot_root,
            position_sizing_mode_requested=str(position_sizing_mode_requested),
        )

    # Run offline-eval on both plan roots (write=False to avoid overwriting global SSOT last).
    if isinstance(off_eval_cache_key, dict):
        rep_off = _load_or_build_off_eval_report(
            cache_key=dict(off_eval_cache_key),
            plan_root=plan_root_off,
            window_end=str(window_end),
            hz=int(hz),
        )
    else:
        rep_off = generate_trading_plan_offline_evaluation_report(
            plan_root=str(plan_root_off).replace("\\", "/"),
            window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
    )
    rep_on = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_on).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
    )

    trader_key = f"default__{int(hz)}"
    m_off = _extract_metrics(rep_off, trader_key=trader_key)
    m_on = _extract_metrics(rep_on, trader_key=trader_key)

    # Quantify ExitPolicy effects on the final day plan (most relevant to operators).
    effects = _summarize_exit_effects(
        plan_off_path=_plan_path_for(plan_root_off, day=str(window_end)),
        plan_on_path=_plan_path_for(plan_root_on, day=str(window_end)),
    )

    # Human-readable numeric reason (no auto-switch here; purely evidence).
    delta_total = _delta(m_off.get("total_return"), m_on.get("total_return"))
    delta_dd = _delta(m_off.get("max_drawdown"), m_on.get("max_drawdown"))
    delta_trades = _delta(m_off.get("trade_count"), m_on.get("trade_count"))
    window_td = int(len(window_days))
    reason_metrics = {
        "window_trading_days": window_td,
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "delta_total_return": delta_total,
        "delta_max_drawdown": delta_dd,
        "delta_trade_count": delta_trades,
    }
    reason = (
        f"window={reason_metrics['window_start']}->{reason_metrics['window_end']}({window_td} trading_days); "
        f"delta_total_return={delta_total}; delta_max_drawdown={delta_dd}; delta_trade_count={delta_trades}"
    )

    out: JsonDict = {
        "schema_version": 1,
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "ok",
        "reason": reason,
        "reason_metrics": dict(reason_metrics),
        "inputs": {
            "window_end": window_end,
            "eval_horizon_trading_days": int(hz),
            "exit_policy_horizon_days": int(ep_hz),
            "snapshot_root": str(snapshot_root).replace("\\", "/"),
            "offline_eval_history_dir": str(offline_eval_history_dir).replace("\\", "/"),
            "account_snapshot_root": str(account_snapshot_root or "").replace("\\", "/"),
            "position_sizing_mode_requested": str(position_sizing_mode_requested),
            "plan_root_off": str(plan_root_off).replace("\\", "/"),
            "plan_root_on": str(plan_root_on).replace("\\", "/"),
            "overwrite_plans": bool(overwrite),
        },
        "inputs_fingerprint": dict(inputs_fingerprint),
        "metrics": {
            "off": dict(m_off),
            "on": dict(m_on),
            "delta": {
                "total_return": _delta(m_off.get("total_return"), m_on.get("total_return")),
                "max_drawdown": _delta(m_off.get("max_drawdown"), m_on.get("max_drawdown")),
                "sharpe_ratio": _delta(m_off.get("sharpe_ratio"), m_on.get("sharpe_ratio")),
                "volatility": _delta(m_off.get("volatility"), m_on.get("volatility")),
                "trade_count": _delta(m_off.get("trade_count"), m_on.get("trade_count")),
                "plan_coverage_ratio": _delta(m_off.get("plan_coverage_ratio"), m_on.get("plan_coverage_ratio")),
            },
        },
        "artifacts": {
            "window_days_count": int(len(window_days)),
            "window_start": str(window_days[0]) if window_days else None,
            "window_end": str(window_days[-1]) if window_days else None,
            "exit_policy_effects_on_window_end_plan": dict(effects) if isinstance(effects, dict) else None,
        },
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "若 plan_missing_days_count > 0，说明计划文件缺口会被 carry-forward；指标解释需结合 coverage。",
            "两侧固定相同 PositionSizing 与 RebalanceScheduler，只比较 ExitPolicy；隔离账户根仅供 research replay 使用。",
        ],
        "usage_contract": _compare_usage_contract(compare_name="exit_policy_offline_compare"),
    }

    # Write SSOT last + history.
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_exit_policy_offline_compare.json"
    tmp = OUT_LAST.with_suffix(OUT_LAST.suffix + ".tmp")
    _safe_write_json(tmp, out)
    tmp.replace(OUT_LAST)
    _safe_write_json(out_hist, out)
    artifacts = _safe_dict(out.get("artifacts"))
    artifacts["out_last"] = str(OUT_LAST).replace("\\", "/")
    artifacts["out_hist"] = str(out_hist).replace("\\", "/")
    out["artifacts"] = artifacts

    return out


def _run_compare_from_args(args: argparse.Namespace) -> JsonDict:
    offline_eval_history_dir = _resolve_isolated_offline_eval_history_dir(
        str(getattr(args, "offline_eval_history_dir", "") or "")
    )
    window_ends = _parse_window_ends(args=args)
    is_batch = len(window_ends) > 1

    hz = int(args.eval_horizon_trading_days)
    ep_hz = int(args.exit_policy_horizon_days)
    calib_min_samples_per_bucket = int(args.calib_min_samples_per_bucket)

    snapshot_root = Path(str(args.snapshot_root))
    overwrite = bool(args.overwrite_plans)
    account_snapshot_root = str(getattr(args, "account_snapshot_root", "") or "").strip() or None
    position_sizing_mode_requested = str(
        getattr(args, "position_sizing_mode_requested", "kelly_cap_only") or "kelly_cap_only"
    ).strip()
    if not position_sizing_mode_requested:
        raise ValueError("position_sizing_mode_requested_required")

    # Pre-scan weekly evidence axis for as-of replay mapping.
    wes_sorted_asc = _list_weekly_window_ends(offline_eval_history_dir)
    offline_eval_history_sha256 = _offline_eval_history_sha256(offline_eval_history_dir)
    calib_cache: dict[str, Path] = {}

    # Fingerprint: used for batch resume + isolated plan roots (avoid mixing across changes).
    # Calibration is resolved per as-of window into an isolated cache below;
    # never use the retired global latest as compare evidence or fingerprint input.
    calib: JsonDict = {}
    calib_diag: JsonDict = {}
    fp_obj: JsonDict = {
        "eval_horizon_trading_days": int(hz),
        "exit_policy_horizon_days": int(ep_hz),
        "exit_policy_algo_version": "v1.2_tail_risk_guard_only",
        "snapshot_root": str(snapshot_root).replace("\\", "/"),
        "offline_eval_history_dir": str(offline_eval_history_dir).replace("\\", "/"),
        "offline_eval_history_sha256": offline_eval_history_sha256,
        "overwrite_plans": bool(overwrite),
        "account_snapshot_root": str(account_snapshot_root or "").replace("\\", "/"),
        "fixed_position_sizing": {"mode_requested": str(position_sizing_mode_requested), "apply_mode_requested": "enforce"},
        "fixed_rebalance_scheduler": {"mode_requested": "static_urgency_v1", "apply_mode_requested": "enforce", "max_trade_fraction_per_day": 0.5},
        "score_return_calibration_asof_mode": "weekly_window_end_leq_day_v1",
        "score_return_calibration_asof_inputs": {
            "horizons_days": [5, 20, 60],
            "max_windows": 16,
            "retention_days": 180,
            "min_total_samples": 200,
            "min_samples_per_bucket": int(calib_min_samples_per_bucket),
            "max_age_days": 21,
        },
        "score_return_calibration": {
            "window_end": str(calib.get("window_end") or ""),
            "generated_at": str(calib.get("generated_at") or ""),
            "diagnostics_status": str(calib_diag.get("status") or ""),
        },
    }
    fp_raw = json.dumps(fp_obj, ensure_ascii=True, sort_keys=True).encode("utf-8")
    fp_sha12 = hashlib.sha1(fp_raw).hexdigest()[:12]
    fp: JsonDict = {"sha1_12": str(fp_sha12), "inputs": dict(fp_obj)}

    off_fp_obj: JsonDict = {
        "baseline_off_semantics_version": "v1",
        "eval_horizon_trading_days": int(hz),
        "snapshot_root": str(snapshot_root).replace("\\", "/"),
        "overwrite_plans": bool(overwrite),
        "account_snapshot_root": str(account_snapshot_root or "").replace("\\", "/"),
        "fixed_position_sizing": {"mode_requested": str(position_sizing_mode_requested), "apply_mode_requested": "enforce"},
        "fixed_rebalance_scheduler": {"mode_requested": "static_urgency_v1", "apply_mode_requested": "enforce", "max_trade_fraction_per_day": 0.5},
    }
    off_fp_sha12 = _sha1_12(off_fp_obj)
    off_eval_cache_key: JsonDict = {
        "baseline_off_sha1_12": str(off_fp_sha12),
        "eval_horizon_trading_days": int(hz),
        "plan_root_off": None,
    }

    plan_root_off_s = str(args.plan_root_off)
    plan_root_on_s = str(args.plan_root_on)
    if is_batch and plan_root_off_s == "reports/exit_policy_compare/plans_off" and plan_root_on_s == "reports/exit_policy_compare/plans_on":
        plan_root_off_s = f"reports/exit_policy_compare/baseline_{off_fp_sha12}/plans_off"
        plan_root_on_s = f"reports/exit_policy_compare/batch_{fp_sha12}/plans_on"

    plan_root_off = Path(plan_root_off_s)
    plan_root_on = Path(plan_root_on_s)
    root_validation = _validate_exit_policy_compare_plan_roots(
        plan_root_off=plan_root_off,
        plan_root_on=plan_root_on,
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
    off_eval_cache_key["plan_root_off"] = str(plan_root_off).replace("\\", "/")

    items: list[JsonDict] = []
    batch_started_at = _utc_now_iso()
    batch_t0 = datetime.now(tz=timezone.utc).timestamp()
    last_out: JsonDict | None = None

    window_days_by_end: dict[str, list[str]] = {}
    all_days: list[str] | None = None
    if is_batch:
        cal = get_calendar_service()
        for we in window_ends:
            we = str(we).strip()
            if not we:
                continue
            window_days_by_end[str(we)] = _resolve_window_days(cal_svc=cal, window_end=str(we), hz=int(hz))

        union: set[str] = set()
        for dd in window_days_by_end.values():
            for d in dd:
                if str(d):
                    union.add(str(d))
        all_days = sorted(list(union))

        if all_days:
            _generate_plans_for_days(
                days=list(all_days),
                plan_root=plan_root_off,
                mode="off",
                ep_hz=int(ep_hz),
                snapshot_root=snapshot_root,
                overwrite=bool(overwrite),
                wes_sorted_asc=list(wes_sorted_asc),
                calib_cache=calib_cache,
                calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
                offline_eval_history_dir=offline_eval_history_dir,
                account_snapshot_root=account_snapshot_root,
                position_sizing_mode_requested=str(position_sizing_mode_requested),
            )
            _generate_plans_for_days(
                days=list(all_days),
                plan_root=plan_root_on,
                mode="on",
                ep_hz=int(ep_hz),
                snapshot_root=snapshot_root,
                overwrite=bool(overwrite),
                wes_sorted_asc=list(wes_sorted_asc),
                calib_cache=calib_cache,
                calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
                offline_eval_history_dir=offline_eval_history_dir,
                account_snapshot_root=account_snapshot_root,
                position_sizing_mode_requested=str(position_sizing_mode_requested),
            )

    for idx, we in enumerate(window_ends, start=1):
        we = str(we).strip()
        if not we:
            continue

        if is_batch and bool(args.resume):
            try:
                hits = sorted(OUT_HIST_DIR.glob(f"{we}_*_exit_policy_offline_compare.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                hit = None
                for p in hits[:10]:
                    h = _try_read_json(p)
                    if not isinstance(h, dict):
                        continue
                    hfp = _safe_dict(h.get("inputs_fingerprint"))
                    if str(hfp.get("sha1_12") or "") == str(fp_sha12):
                        hit = h
                        break
                if hit is not None:
                    rm = _safe_dict(hit.get("reason_metrics"))
                    items.append(
                        {
                            "window_end": we,
                            "status": "skipped",
                            "reason": "resume_hit",
                            "delta_total_return": rm.get("delta_total_return"),
                            "delta_max_drawdown": rm.get("delta_max_drawdown"),
                            "delta_trade_count": rm.get("delta_trade_count"),
                        }
                    )
                    LOGGER.info(
                        "batch_progress %s/%s window_end=%s action=skip status=ok reason=resume_hit",
                        idx,
                        len(window_ends),
                        we,
                    )
                    continue
            except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
                pass

        t0 = datetime.now(tz=timezone.utc).timestamp()
        try:
            out = _run_one_window_end(
                window_end=we,
                hz=int(hz),
                ep_hz=int(ep_hz),
                snapshot_root=snapshot_root,
                plan_root_off=plan_root_off,
                plan_root_on=plan_root_on,
                overwrite=bool(overwrite),
                inputs_fingerprint=dict(fp),
                wes_sorted_asc=list(wes_sorted_asc),
                calib_cache=calib_cache,
                calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
                offline_eval_history_dir=offline_eval_history_dir,
                account_snapshot_root=account_snapshot_root,
                position_sizing_mode_requested=str(position_sizing_mode_requested),
                window_days_override=(window_days_by_end.get(str(we)) if is_batch else None),
                skip_plan_generation=bool(is_batch and all_days),
                off_eval_cache_key=dict(off_eval_cache_key),
            )
            dur = float(datetime.now(tz=timezone.utc).timestamp() - t0)
            rm = _safe_dict(out.get("reason_metrics"))
            out_artifacts = _safe_dict(out.get("artifacts"))
            items.append(
                {
                    "window_end": we,
                    "status": "ok",
                    "reason": str(out.get("reason") or ""),
                    "delta_total_return": rm.get("delta_total_return"),
                    "delta_max_drawdown": rm.get("delta_max_drawdown"),
                    "delta_trade_count": rm.get("delta_trade_count"),
                    "duration_sec": dur,
                    "out_hist_path": out_artifacts.get("out_hist"),
                }
            )
            last_out = out
            if (not is_batch) or bool(args.print_json):
                sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
            if is_batch:
                LOGGER.info(
                    "batch_progress %s/%s window_end=%s action=run duration_sec=%.2f",
                    idx,
                    len(window_ends),
                    we,
                    dur,
                )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            dur = float(datetime.now(tz=timezone.utc).timestamp() - t0)
            items.append({"window_end": we, "status": "error", "error": repr(e), "duration_sec": dur})
            if is_batch:
                LOGGER.exception(
                    "batch_progress %s/%s window_end=%s action=error duration_sec=%.2f error=%r",
                    idx,
                    len(window_ends),
                    we,
                    dur,
                    e,
                )
            else:
                raise
            if not bool(args.continue_on_error):
                raise

    if is_batch:
        batch_ended_at = _utc_now_iso()
        batch_dur = float(datetime.now(tz=timezone.utc).timestamp() - batch_t0)
        OUT_BATCH_HIST_DIR.mkdir(parents=True, exist_ok=True)
        batch_id = uuid.uuid4().hex[:8]
        # Note: resume-run will produce many `skipped` items with populated delta_*.
        # For summary metrics we intentionally treat (ok|skipped) as eligible, matching
        # the PositionSizing compare batch semantics used elsewhere in the project.
        ok_items = [x for x in items if x.get("status") == "ok"]
        skipped_items = [x for x in items if x.get("status") == "skipped"]
        ok_or_skipped_items = [x for x in items if x.get("status") in ("ok", "skipped")]
        err_items = [x for x in items if x.get("status") == "error"]

        dtr = _numeric_values(ok_or_skipped_items, "delta_total_return")
        ddd = _numeric_values(ok_or_skipped_items, "delta_max_drawdown")
        dtc = _numeric_values(ok_or_skipped_items, "delta_trade_count")
        dd_not_worse = [x >= -1e-12 for x in ddd]
        tr_better = [x > 0.0 for x in dtr]
        both_better = [tr_better[i] and dd_not_worse[i] for i in range(min(len(tr_better), len(dd_not_worse)))]

        win_span = (sorted(window_ends)[0], sorted(window_ends)[-1]) if window_ends else (None, None)
        window_ends_span = {"min": win_span[0], "max": win_span[1]}
        summary = {
            "window_ends_span": dict(window_ends_span),
            "n_total": int(len(window_ends)),
            "n_ok": int(len(ok_items)),
            "n_skipped": int(len(skipped_items)),
            "n_ok_or_skipped": int(len(ok_or_skipped_items)),
            "n_error": int(len(err_items)),
            "n_valid_delta_total_return": int(len(dtr)),
            "n_valid_delta_max_drawdown": int(len(ddd)),
            "n_valid_delta_trade_count": int(len(dtc)),
            "mean_delta_total_return": _mean(dtr),
            "median_delta_total_return": _median(dtr),
            "win_rate_total_return": _rate(tr_better),
            "mean_delta_max_drawdown": _mean(ddd),
            "median_delta_max_drawdown": _median(ddd),
            "rate_max_drawdown_not_worse": _rate(dd_not_worse),
            "mean_delta_trade_count": _mean(dtc),
            "median_delta_trade_count": _median(dtc),
            "rate_both_total_return_up_and_drawdown_not_worse": _rate(both_better),
        }
        reason = (
            f"span={window_ends_span['min']}->{window_ends_span['max']}; "
            f"n={summary['n_ok_or_skipped']}/{summary['n_total']}; "
            f"mean_delta_total_return={summary['mean_delta_total_return']}; "
            f"mean_delta_max_drawdown={summary['mean_delta_max_drawdown']}; "
            f"win_rate_total_return={summary['win_rate_total_return']}; "
            f"rate_dd_not_worse={summary['rate_max_drawdown_not_worse']}"
        )

        batch: JsonDict = {
            "schema_version": 1,
            "batch_id": str(batch_id),
            "generated_at": _utc_now_iso(),
            "status": "ok" if all(x.get("status") in ("ok", "skipped") for x in items) else "partial",
            "reason": reason,
            "summary": dict(summary),
            "timing": {"started_at_utc": batch_started_at, "ended_at_utc": batch_ended_at, "duration_sec": batch_dur},
            "inputs_fingerprint": dict(fp),
            "inputs": {
                "window_ends": list(window_ends),
                "resume": bool(args.resume),
                "continue_on_error": bool(args.continue_on_error),
            },
            "plan_roots": {"plan_root_off": str(plan_root_off).replace("\\", "/"), "plan_root_on": str(plan_root_on).replace("\\", "/")},
            "items": list(items),
            "notes": [
                "batch 汇总用于提速与可观测性；单窗口事实口径以 exit_policy_offline_compare_history JSON 为准。",
                "本工具会固定 PositionSizing=kelly_cap_only 与 RebalanceScheduler=static_urgency_v1，避免 confounding。",
            ],
        }
        out_hist = OUT_BATCH_HIST_DIR / f"{batch_started_at.replace(':', '').replace('-', '')}_{batch_id}_exit_policy_offline_compare_batch.json"
        tmp = OUT_BATCH_LAST.with_suffix(OUT_BATCH_LAST.suffix + ".tmp")
        _safe_write_json(tmp, batch)
        tmp.replace(OUT_BATCH_LAST)
        _safe_write_json(out_hist, batch)
        LOGGER.info(
            "exit_policy_compare_batch_done n=%s duration_sec=%.2f out_batch_last=%s",
            len(window_ends),
            batch_dur,
            OUT_BATCH_LAST.as_posix(),
        )

    if is_batch:
        return batch
    return last_out if last_out is not None else {"status": "error", "reason": "compare_output_missing"}


def generate_exit_policy_offline_compare_report(
    *,
    window_end: str | None = None,
    window_ends: list[str] | str | None = None,
    window_ends_file: str | None = None,
    eval_horizon_trading_days: int = 60,
    exit_policy_horizon_days: int = 5,
    calib_min_samples_per_bucket: int = 20,
    offline_eval_history_dir: str,
    snapshot_root: str = "runtime_data/stock_selection_history",
    account_snapshot_root: str | None = None,
    position_sizing_mode_requested: str = "kelly_cap_only",
    plan_root_off: str = "reports/exit_policy_compare/plans_off",
    plan_root_on: str = "reports/exit_policy_compare/plans_on",
    overwrite_plans: bool = False,
    resume: bool = False,
    continue_on_error: bool = False,
    print_json: bool = False,
) -> JsonDict:
    norm_window_ends: list[str] | str | None = None
    if isinstance(window_ends, list):
        norm_window_ends = [str(x).strip() for x in window_ends if str(x).strip()]
    elif window_ends is not None and str(window_ends).strip():
        norm_window_ends = str(window_ends).strip()
    args = argparse.Namespace(
        window_end=(str(window_end).strip() if window_end is not None and str(window_end).strip() else None),
        window_ends=norm_window_ends,
        window_ends_file=(str(window_ends_file).strip() if window_ends_file is not None and str(window_ends_file).strip() else None),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        exit_policy_horizon_days=int(exit_policy_horizon_days),
        calib_min_samples_per_bucket=int(calib_min_samples_per_bucket),
        offline_eval_history_dir=str(offline_eval_history_dir),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=(str(account_snapshot_root).strip() if account_snapshot_root is not None else None),
        position_sizing_mode_requested=str(position_sizing_mode_requested),
        plan_root_off=str(plan_root_off),
        plan_root_on=str(plan_root_on),
        overwrite_plans=bool(overwrite_plans),
        resume=bool(resume),
        continue_on_error=bool(continue_on_error),
        print_json=bool(print_json),
    )
    return _run_compare_from_args(args)


def main() -> int:
    _run_compare_from_args(_parse_args())
    return 0


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "OUT_BATCH_LAST",
    "OUT_BATCH_HIST_DIR",
    "OFF_EVAL_CACHE_DIR",
    "_sha1_12",
    "_load_or_build_off_eval_report",
    "generate_exit_policy_offline_compare_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
