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
import hashlib
import json
import os
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    _build_trading_plan_generation_config_with_overrides,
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


def _off_eval_cache_dir() -> Path:
    override_root = str(os.getenv(OFF_EVAL_CACHE_ROOT_ENV, "") or "").strip()
    root = Path(override_root) if override_root else OFF_EVAL_CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _sha1_12(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _load_or_build_offline_eval_report(
    *,
    cache_key: dict[str, Any] | None,
    plan_root: Path,
    window_end: str,
    hz: int,
) -> dict[str, Any]:
    cache_path: Path | None = None
    if isinstance(cache_key, dict):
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
        evidence_mode="backfill",
    )
    payload = rep if isinstance(rep, dict) else {"error": "offline_eval_report_not_dict"}
    payload.setdefault("notes", [])
    if isinstance(payload.get("notes"), list):
        payload["notes"].append("generated_for=position_sizing_mode_offline_compare_service off-eval cache (facts-only)")
    if cache_path is not None:
        _safe_write_json(cache_path, payload)
    return payload


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--window-end", help="YYYY-MM-DD (must have stock_selection_history snapshot)")
    g.add_argument("--window-ends", help="批量：用逗号或空格分隔多个 YYYY-MM-DD")
    g.add_argument("--window-ends-file", help="批量：文件路径；每行一个 YYYY-MM-DD（支持 # 注释）")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval window length (trading days)")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument("--plan-root-a", default="reports/position_sizing_mode_compare/plans_a")
    ap.add_argument("--plan-root-b", default="reports/position_sizing_mode_compare/plans_b")
    ap.add_argument("--mode-a", default="kelly_cap_only", help="off|kelly_cap_only|bayes_kelly")
    ap.add_argument("--mode-b", default="bayes_kelly", help="off|kelly_cap_only|bayes_kelly")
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
        seen: set[str] = set()
        out: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            # Allow inline comment: "2026-03-02  # latest"
            token = s.split()[0].strip()
            if token and token not in seen:
                seen.add(token)
                out.append(token)
        return out
    raise RuntimeError("window_end_not_provided")


def _plan_path_for(plan_root: Path, *, day: str) -> Path:
    return plan_root / str(day) / "trading_plan_default.json"


def _snapshot_path_for(snapshot_root: Path, *, day: str) -> Path:
    return snapshot_root / f"{str(day)}_stock_selection_by_trader.json"


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_position_sizing_mode_compare_plan_roots(*, plan_root_a: Path, plan_root_b: Path) -> dict[str, Any]:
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


def _extract_metrics(rep: dict[str, Any], *, trader_key: str) -> dict[str, Any]:
    res = rep.get("results") if isinstance(rep.get("results"), dict) else {}
    blk = res.get(trader_key) if isinstance(res.get(trader_key), dict) else {}
    cand = blk.get("candidate") if isinstance(blk.get("candidate"), dict) else {}
    m = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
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
        "cost": (cand.get("execution_diagnostics") or {}).get("cost") if isinstance(cand.get("execution_diagnostics"), dict) else None,
    }


def _delta(a: Any, b: Any) -> float | None:
    try:
        if a is None or b is None:
            return None
        return float(b) - float(a)
    except Exception:
        return None


def _summarize_sizer_effects_on_day(plan_path: Path) -> dict[str, Any] | None:
    plan = _try_read_json(plan_path)
    if not isinstance(plan, dict):
        return None
    diag = plan.get("diagnostics") if isinstance(plan.get("diagnostics"), dict) else {}
    ps = diag.get("position_sizing") if isinstance(diag.get("position_sizing"), dict) else {}
    per = ps.get("per_symbol") if isinstance(ps.get("per_symbol"), dict) else {}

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
        except Exception:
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


def _preflight_evidence() -> dict[str, Any]:
    calib_path = Path("runtime_data/score_return_calibration_last.json")
    post_path = Path("runtime_data/position_sizing_posterior_last.json")
    calib = _try_read_json(calib_path) or {}
    post = _try_read_json(post_path) or {}
    calib_diag = calib.get("diagnostics") if isinstance(calib.get("diagnostics"), dict) else {}
    post_diag = post.get("diagnostics") if isinstance(post.get("diagnostics"), dict) else {}
    return {
        "calibration": {
            "path": str(calib_path).replace("\\", "/"),
            "exists": bool(calib_path.exists()),
            "status": str(calib_diag.get("status") or "missing"),
            "reason": str(calib_diag.get("reason") or ""),
            "ready_for_governed_enforce": bool(calib_diag.get("ready_for_governed_enforce")),
            "window_end_latest": (calib.get("inputs") or {}).get("window_end_latest") if isinstance(calib.get("inputs"), dict) else None,
            "n_windows": int(calib_diag.get("n_windows") or 0) if isinstance(calib_diag, dict) else None,
            "n_samples_total": int(calib_diag.get("n_samples_total") or 0) if isinstance(calib_diag, dict) else None,
        },
        "posterior": {
            "path": str(post_path).replace("\\", "/"),
            "exists": bool(post_path.exists()),
            "status": str(post_diag.get("status") or "missing"),
            "reason": str(post_diag.get("reason") or ""),
            "ready_for_governed_enforce": bool(post_diag.get("ready_for_governed_enforce")),
            "window_end_latest": ((post.get("governed") or {}).get("window_end_latest")) if isinstance(post.get("governed"), dict) else None,
            "n_windows": int(((post.get("governed") or {}).get("diagnostics") or {}).get("n_windows") or 0)
            if isinstance((post.get("governed") or {}).get("diagnostics"), dict)
            else None,
        },
    }


def _inputs_fingerprint_sha1_12(*, args: argparse.Namespace) -> tuple[str, dict[str, Any]]:
    # Fingerprint should NOT include window_end, so resume works for batch loops.
    fp = {
        "schema_version": 1,
        "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
        "snapshot_root": str(args.snapshot_root),
        "plan_root_a": str(args.plan_root_a),
        "plan_root_b": str(args.plan_root_b),
        "mode_a": str(args.mode_a),
        "mode_b": str(args.mode_b),
        "apply_mode": str(args.apply_mode),
        "max_trade_fraction_per_day": float(args.max_trade_fraction_per_day),
        "require_evidence": bool(args.require_evidence),
        "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
        "apply_mode_note": "facts-only compare; ExitPolicy fixed off; RebalanceScheduler fixed static_urgency_v1(enforce)",
    }
    raw = json.dumps(fp, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12], fp


def _find_latest_history_for_window_end(window_end: str) -> Path | None:
    if not OUT_HIST_DIR.exists():
        return None
    # Pattern example: 2026-03-02_4482a49f_position_sizing_mode_offline_compare.json
    cands = list(OUT_HIST_DIR.glob(f"{window_end}_*_position_sizing_mode_offline_compare.json"))
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime)
    return cands[-1]


def _maybe_resume_skip(*, window_end: str, fp_sha12: str, fp_obj: dict[str, Any]) -> dict[str, Any] | None:
    """
    若存在同 fingerprint 的 ok 结果，则直接返回该结果（用于 batch resume）。
    返回 None 表示不跳过。
    """
    p = _find_latest_history_for_window_end(window_end)
    if p is None:
        return None
    prev = _try_read_json(p)
    if not isinstance(prev, dict):
        return None
    if str(prev.get("status") or "") != "ok":
        return None
    fp_prev = prev.get("inputs_fingerprint") if isinstance(prev.get("inputs_fingerprint"), dict) else {}
    sha_prev = str(fp_prev.get("sha1_12") or "").strip()
    if sha_prev:
        if sha_prev != str(fp_sha12):
            return None
    else:
        # Backward-compatible resume: older history may not have inputs_fingerprint.
        # In that case, compare core inputs fields.
        inp = prev.get("inputs") if isinstance(prev.get("inputs"), dict) else {}

        def _norm_path(x: Any) -> str:
            return str(x or "").strip().replace("\\", "/")

        def _norm_str(x: Any) -> str:
            return str(x or "").strip()

        def _norm_f(x: Any) -> float:
            try:
                return float(x)
            except Exception:
                return float("nan")

        same = True
        same = same and (_norm_str(inp.get("eval_horizon_trading_days")) == _norm_str(fp_obj.get("eval_horizon_trading_days")))
        same = same and (_norm_path(inp.get("snapshot_root")) == _norm_path(fp_obj.get("snapshot_root")))
        same = same and (_norm_path(inp.get("plan_root_a")) == _norm_path(fp_obj.get("plan_root_a")))
        same = same and (_norm_path(inp.get("plan_root_b")) == _norm_path(fp_obj.get("plan_root_b")))
        same = same and (_norm_str(inp.get("mode_a")) == _norm_str(fp_obj.get("mode_a")))
        same = same and (_norm_str(inp.get("mode_b")) == _norm_str(fp_obj.get("mode_b")))
        same = same and (_norm_str(inp.get("apply_mode")) == _norm_str(fp_obj.get("apply_mode")))
        same = same and (_norm_f(inp.get("max_trade_fraction_per_day")) == _norm_f(fp_obj.get("max_trade_fraction_per_day")))
        same = same and (bool(inp.get("require_evidence")) == bool(fp_obj.get("require_evidence")))
        if not same:
            return None
    # Attach artifact hint, but keep original payload mostly intact.
    prev = dict(prev)
    prev["notes"] = list(prev.get("notes") or []) + [f"resume_hit:history={p.as_posix()}"]
    return prev


def _utc_now_ts() -> float:
    return time.time()


def _run_one(
    *,
    args: argparse.Namespace,
    window_end: str,
    fp_sha12: str,
    fp_obj: dict[str, Any],
    cal_svc: Any,
    plan_cfg: TradingPlanGenerationConfig,
    preflight: dict[str, Any],
    window_days_override: list[str] | None = None,
    skip_plan_generation: bool = False,
    off_eval_cache_key_a: dict[str, Any] | None = None,
    off_eval_cache_key_b: dict[str, Any] | None = None,
) -> dict[str, Any]:
    hz = int(args.eval_horizon_trading_days)
    mode_a = str(args.mode_a).strip()
    mode_b = str(args.mode_b).strip()
    apply_mode = str(args.apply_mode).strip()
    overwrite = bool(args.overwrite_plans)
    max_frac = float(args.max_trade_fraction_per_day)

    snapshot_root = Path(str(args.snapshot_root))
    plan_root_a = Path(str(args.plan_root_a))
    plan_root_b = Path(str(args.plan_root_b))

    # Evidence preflight: bayes_kelly requires both calibration + posterior to be ready.
    pre = dict(preflight)
    if bool(args.require_evidence):
        if mode_a == "bayes_kelly" or mode_b == "bayes_kelly":
            if not bool(pre["calibration"]["ready_for_governed_enforce"]):
                raise RuntimeError(f"calibration_not_ready:{pre['calibration']['status']}:{pre['calibration']['reason']}")
            if not bool(pre["posterior"]["ready_for_governed_enforce"]):
                raise RuntimeError(f"posterior_not_ready:{pre['posterior']['status']}:{pre['posterior']['reason']}")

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

    def _set_env_for(*, mode: str) -> None:
        # Keep compare deterministic: clear related envs first.
        for k in [
            "TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED",
            "TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED",
            "TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY",
        ]:
            if k in os.environ:
                os.environ.pop(k, None)

        # Isolate: always disable ExitPolicy here (it has a dedicated compare tool).
        os.environ["TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED"] = "off"

        # Keep scheduler fixed (真实链路默认启用；不在这里把变量引入“隐藏变化”).
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED"] = "static_urgency_v1"
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED"] = "enforce"
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY"] = str(max_frac)

        os.environ["TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED"] = str(mode)
        os.environ["TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED"] = str(apply_mode)

    def _gen_one_root(*, plan_root: Path, mode: str, days_to_build: list[str]) -> None:
        plan_root.mkdir(parents=True, exist_ok=True)
        _set_env_for(mode=mode)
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
                account_config={},
                output_dir=str(out_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                config=cfg,
                prefer_governed_output=False,
            )

    def _plan_generation_cost_for_root(*, plan_root: Path, days_to_build: list[str]) -> dict[str, Any]:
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
    plan_generation_cost = {
        "a": dict(cost_a),
        "b": dict(cost_b),
        "total_planned_build_count": int(cost_a["planned_build_count"]) + int(cost_b["planned_build_count"]),
        "max_plan_build_count": int(getattr(args, "max_plan_build_count", 40) or 40),
        "allow_long_plan_rebuild": bool(getattr(args, "allow_long_plan_rebuild", False)),
        "skip_plan_generation": bool(skip_plan_generation),
        "guard_status": "not_checked",
    }
    if not bool(skip_plan_generation):
        max_build = int(plan_generation_cost["max_plan_build_count"])
        total_build = int(plan_generation_cost["total_planned_build_count"])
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
        _gen_one_root(plan_root=plan_root_b, mode=mode_b, days_to_build=list(window_days))

    # Run offline-eval on both plan roots (write=False to avoid overwriting global SSOT last).
    rep_a = _load_or_build_offline_eval_report(
        cache_key=(dict(off_eval_cache_key_a) if isinstance(off_eval_cache_key_a, dict) else None),
        plan_root=plan_root_a,
        window_end=str(window_end),
        hz=int(hz),
    )
    rep_b = _load_or_build_offline_eval_report(
        cache_key=(dict(off_eval_cache_key_b) if isinstance(off_eval_cache_key_b, dict) else None),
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

    out = {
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
            "plan_root_a": str(plan_root_a).replace("\\", "/"),
            "plan_root_b": str(plan_root_b).replace("\\", "/"),
            "mode_a": str(mode_a),
            "mode_b": str(mode_b),
            "apply_mode": str(apply_mode),
            "overwrite_plans": bool(overwrite),
            "skip_plan_generation": bool(skip_plan_generation),
            "max_trade_fraction_per_day": float(max_frac),
            "require_evidence": bool(args.require_evidence),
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
        "artifacts": {
            "window_days_count": int(window_td),
            "window_start": (str(window_days[0]) if window_days else None),
            "window_end": (str(window_days[-1]) if window_days else None),
            "mode_effects_on_window_end_plan": {
                "a": effects_a,
                "b": effects_b,
            },
            "plan_generation_cost": dict(plan_generation_cost),
        },
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "本工具默认固定 RebalanceScheduler=static_urgency_v1(enforce)，并禁用 ExitPolicy，避免引入隐藏变量。",
        ],
    }

    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_position_sizing_mode_offline_compare.json"
    _safe_write_json(OUT_LAST, out)
    _safe_write_json(out_hist, out)
    out["artifacts"]["out_last_path"] = str(OUT_LAST).replace("\\", "/")
    out["artifacts"]["out_hist_path"] = str(out_hist).replace("\\", "/")
    return out


def _run_compare_from_args(args: argparse.Namespace) -> dict[str, Any]:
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

    fp_sha12, fp_obj = _inputs_fingerprint_sha1_12(args=args)
    off_eval_cache_key_a = {
        "schema_version": 1,
        "compare_inputs_sha1_12": str(fp_sha12),
        "branch": "a",
        "plan_root": str(args.plan_root_a).replace("\\", "/"),
        "mode": str(args.mode_a),
        "apply_mode": str(args.apply_mode),
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
    }
    off_eval_cache_key_b = {
        "schema_version": 1,
        "compare_inputs_sha1_12": str(fp_sha12),
        "branch": "b",
        "plan_root": str(args.plan_root_b).replace("\\", "/"),
        "mode": str(args.mode_b),
        "apply_mode": str(args.apply_mode),
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
    }
    is_batch = len(window_ends) > 1
    preflight = _preflight_evidence()
    cal_svc = get_calendar_service()
    plan_cfg = _build_trading_plan_generation_config_with_overrides(
        local_market_data_max_behind_symbols=10
    )

    if bool(args.overwrite_plans) and bool(args.resume):
        # Overwrite means "regen no matter what"; resume would be misleading.
        args.resume = False
    if bool(getattr(args, "skip_plan_generation", False)) and bool(args.overwrite_plans):
        raise RuntimeError("skip_plan_generation_conflicts_with_overwrite_plans")

    batch_started_at = _utc_now_iso()
    batch_t0 = _utc_now_ts()
    items: list[dict[str, Any]] = []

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

            cfg = _build_trading_plan_generation_config_with_overrides(
                local_market_data_max_behind_symbols=10
            )

            def _set_env_for(*, mode: str) -> None:
                for k in [
                    "TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED",
                    "TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED",
                    "TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED",
                    "TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED",
                    "TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED",
                    "TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY",
                ]:
                    if k in os.environ:
                        os.environ.pop(k, None)

                os.environ["TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED"] = "off"
                os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED"] = "static_urgency_v1"
                os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED"] = "enforce"
                os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY"] = str(max_frac)
                os.environ["TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED"] = str(mode)
                os.environ["TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED"] = str(apply_mode)

            def _gen_all_days(*, plan_root: Path, mode: str) -> None:
                plan_root.mkdir(parents=True, exist_ok=True)
                _set_env_for(mode=mode)
                for d in all_days or []:
                    out_dir = plan_root / str(d)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    plan_path = _plan_path_for(plan_root, day=str(d))
                    if plan_path.exists() and not overwrite:
                        continue
                    snap = _snapshot_path_for(snapshot_root, day=str(d))
                    if not snap.exists():
                        continue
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
                        account_config={},
                        output_dir=str(out_dir).replace("\\", "/"),
                        plan_inputs=plan_inputs,
                        config=cfg,
                        prefer_governed_output=False,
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

            planned_build_count = _batch_plan_build_count(plan_root=plan_root_a) + _batch_plan_build_count(
                plan_root=plan_root_b
            )
            max_build = int(getattr(args, "max_plan_build_count", 40) or 40)
            if planned_build_count > max_build and not bool(getattr(args, "allow_long_plan_rebuild", False)):
                raise RuntimeError(
                    "position_sizing_mode_compare_plan_rebuild_too_heavy:"
                    f"planned_build_count={planned_build_count}>max_plan_build_count={max_build}; "
                    "rerun with --resume and without --overwrite-plans to reuse existing isolation plans, "
                    "or pass --allow-long-plan-rebuild after explicitly accepting the long I/O cost"
                )

            _gen_all_days(plan_root=plan_root_a, mode=mode_a)
            _gen_all_days(plan_root=plan_root_b, mode=mode_b)

    for idx, we in enumerate(window_ends, start=1):
        we = str(we).strip()
        if not we:
            continue

        # Resume: skip only if same fingerprint and previous status ok.
        if is_batch and bool(args.resume):
            prev = _maybe_resume_skip(window_end=we, fp_sha12=fp_sha12, fp_obj=fp_obj)
            if prev is not None:
                items.append(
                    {
                        "window_end": we,
                        "status": "skipped",
                        "reason": "resume_skip_existing_ok",
                        "used_history_path": (prev.get("notes") or [""])[-1],
                        "delta_total_return": (prev.get("reason_metrics") or {}).get("delta_total_return"),
                        "delta_max_drawdown": (prev.get("reason_metrics") or {}).get("delta_max_drawdown"),
                        "delta_trade_count": (prev.get("reason_metrics") or {}).get("delta_trade_count"),
                        # 质量诊断（DataQuality）：用于解释为何有些窗口 delta_* 为 null（典型是计划覆盖不足）。
                        "success_a": ((prev.get("metrics") or {}).get("a") or {}).get("success")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "success_b": ((prev.get("metrics") or {}).get("b") or {}).get("success")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "plan_coverage_ratio_a": ((prev.get("metrics") or {}).get("a") or {}).get("plan_coverage_ratio")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "plan_coverage_ratio_b": ((prev.get("metrics") or {}).get("b") or {}).get("plan_coverage_ratio")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "plan_missing_days_count_a": ((prev.get("metrics") or {}).get("a") or {}).get("plan_missing_days_count")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "plan_missing_days_count_b": ((prev.get("metrics") or {}).get("b") or {}).get("plan_missing_days_count")
                        if isinstance(prev.get("metrics"), dict)
                        else None,
                        "duration_sec": 0.0,
                    }
                )
                print(
                    "batch_progress",
                    f"{idx}/{len(window_ends)}",
                    f"window_end={we}",
                    "action=skip",
                    "status=ok",
                    "reason=resume_hit",
                )
                continue

        t0 = _utc_now_ts()
        started_at = _utc_now_iso()
        try:
            out = _run_one(
                args=args,
                window_end=we,
                fp_sha12=fp_sha12,
                fp_obj=fp_obj,
                cal_svc=cal_svc,
                plan_cfg=plan_cfg,
                preflight=preflight,
                window_days_override=(window_days_by_end.get(str(we)) if is_batch else None),
                skip_plan_generation=bool(getattr(args, "skip_plan_generation", False) or (is_batch and all_days)),
                off_eval_cache_key_a=dict(off_eval_cache_key_a),
                off_eval_cache_key_b=dict(off_eval_cache_key_b),
            )
            ended_at = _utc_now_iso()
            dur = float(_utc_now_ts() - t0)
            out["timing"] = {"started_at_utc": started_at, "ended_at_utc": ended_at, "duration_sec": dur}

            if bool(args.print_json) and not is_batch:
                print(json.dumps(out, ensure_ascii=False, indent=2))
            else:
                rm = out.get("reason_metrics") if isinstance(out.get("reason_metrics"), dict) else {}
                out_last_posix = OUT_LAST.as_posix()
                print(
                    "position_sizing_mode_compare_done",
                    f"window_end={we}",
                    f"modes={rm.get('mode_a')}->{rm.get('mode_b')}",
                    f"delta_total_return={rm.get('delta_total_return')}",
                    f"delta_max_drawdown={rm.get('delta_max_drawdown')}",
                    f"delta_trade_count={rm.get('delta_trade_count')}",
                    f"duration_sec={dur:.2f}",
                    f"out_last={out_last_posix}",
                )

            items.append(
                {
                    "window_end": we,
                    "status": "ok",
                    "reason": str(out.get("reason") or ""),
                    "delta_total_return": (out.get("reason_metrics") or {}).get("delta_total_return"),
                    "delta_max_drawdown": (out.get("reason_metrics") or {}).get("delta_max_drawdown"),
                    "delta_trade_count": (out.get("reason_metrics") or {}).get("delta_trade_count"),
                    # 质量诊断（DataQuality）：用于解释“为何部分窗口 delta_* 为 null”，而不是一句笼统的“样本不足”。
                    "success_a": ((out.get("metrics") or {}).get("a") or {}).get("success") if isinstance(out.get("metrics"), dict) else None,
                    "success_b": ((out.get("metrics") or {}).get("b") or {}).get("success") if isinstance(out.get("metrics"), dict) else None,
                    "plan_coverage_ratio_a": ((out.get("metrics") or {}).get("a") or {}).get("plan_coverage_ratio") if isinstance(out.get("metrics"), dict) else None,
                    "plan_coverage_ratio_b": ((out.get("metrics") or {}).get("b") or {}).get("plan_coverage_ratio") if isinstance(out.get("metrics"), dict) else None,
                    "plan_missing_days_count_a": ((out.get("metrics") or {}).get("a") or {}).get("plan_missing_days_count") if isinstance(out.get("metrics"), dict) else None,
                    "plan_missing_days_count_b": ((out.get("metrics") or {}).get("b") or {}).get("plan_missing_days_count") if isinstance(out.get("metrics"), dict) else None,
                    "duration_sec": dur,
                    "out_hist_path": ((out.get("artifacts") or {}).get("out_hist_path") if isinstance(out.get("artifacts"), dict) else None),
                }
            )
        except Exception as e:
            dur = float(_utc_now_ts() - t0)
            items.append({"window_end": we, "status": "error", "error": repr(e), "duration_sec": dur})
            print("position_sizing_mode_compare_error", f"window_end={we}", f"duration_sec={dur:.2f}", f"error={repr(e)}")
            if not bool(args.continue_on_error):
                raise

        # Batch progress line (easy to grep)
        if is_batch:
            print("batch_progress", f"{idx}/{len(window_ends)}", f"window_end={we}", "action=run", f"duration_sec={dur:.2f}")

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
        _safe_write_json(OUT_BATCH_LAST, batch)
        _safe_write_json(out_hist, batch)
        out_batch_posix = OUT_BATCH_LAST.as_posix()
        print(
            "position_sizing_mode_compare_batch_done",
            f"n={len(window_ends)}",
            f"duration_sec={batch_dur:.2f}",
            f"out_batch_last={out_batch_posix}",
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
) -> dict[str, Any]:
    args = argparse.Namespace(
        window_end=(str(window_end).strip() if window_end is not None and str(window_end).strip() else None),
        window_ends=(str(window_ends).strip() if window_ends is not None and str(window_ends).strip() else None),
        window_ends_file=(str(window_ends_file).strip() if window_ends_file is not None and str(window_ends_file).strip() else None),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        snapshot_root=str(snapshot_root),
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
    "_load_or_build_offline_eval_report",
    "generate_position_sizing_mode_offline_compare_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
