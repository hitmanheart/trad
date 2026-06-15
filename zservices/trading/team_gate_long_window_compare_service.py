"""
文件路径：zservices/trading/team_gate_long_window_compare_service.py
文件名：team_gate_long_window_compare_service.py
文件职责：
- 用“18 个月历史窗口”的本地数据，离线验证 Team Gate 的 MarketEnv 权重策略是否值得从 shadow 提升到 apply。
- 目标是回答一个业务问题：开启 apply（会影响 default/team 计划融合权重）后，长期是否更赚钱/更稳。

设计约束（防脑裂/语义优先）：
- 全程本地离线：禁止隐式下载；
- 复用现有 canonical 能力：stock_selection replay / trading_plan_generation / paper_trading replay；
- 不引入第二套回测口径：复用 UnifiedTrainingEvaluator(T+1 open)；
- 不写入/覆盖主线 reports/runtime_data：默认在传入的 `--sandbox-root` 下工作（包含自己的 runtime_data/reports）。

当前定位（必须遵守）：
- 这是“长窗研究能力”的 canonical service，不是日常默认 cron 主线。
- 禁止在这里发明第二套回测口径；只允许编排已有 canonical 能力。
- 使用方式：由 scheduler manual task / CLI thin wrapper 调用；默认只写 sandbox。

模式说明（当前 fix-rl-2 正式口径）：
- `full_research`：完整长窗 apply/off 研究链；适合重大发布级研究。
- `decision_fast`：只读现有正式 SSOT，快速判断“当前实现值不值得继续做”。
- `summary_only`：只整理当前 sandbox 已有产物；若重 run 未完成，可输出 `status=partial` 阶段总结。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from zinfra.logging import get_logger

logger = get_logger(__name__)

RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _compare_usage_contract(*, compare_name: str) -> dict[str, Any]:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _json_dumps_stable(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fingerprint_payload(payload: dict[str, Any]) -> str:
    raw = _json_dumps_stable(payload).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _write_stage_progress(
    path: Path,
    *,
    stage: str,
    result: dict[str, Any],
    stage_input_fingerprint: str | None = None,
    artifact_summary: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "stage": str(stage),
        "result": dict(result or {}),
        "generated_at": _utc_now_iso(),
    }
    if stage_input_fingerprint:
        payload["stage_input_fingerprint"] = str(stage_input_fingerprint)
    if isinstance(artifact_summary, dict) and artifact_summary:
        payload["artifact_summary"] = dict(artifact_summary)
    _safe_write_json(path, payload)


def _load_stage_progress(path: Path) -> dict[str, Any] | None:
    payload = _load_json(path)
    return payload if isinstance(payload, dict) else None


def _is_stage_progress_reusable(
    path: Path,
    *,
    stage: str,
    stage_input_fingerprint: str,
) -> dict[str, Any] | None:
    payload = _load_stage_progress(path)
    if not isinstance(payload, dict):
        return None
    if str(payload.get("stage") or "") != str(stage):
        return None
    if str(payload.get("stage_input_fingerprint") or "") != str(stage_input_fingerprint):
        return None
    return payload


def _expected_extra_experiment_traders(*, trader_types: list[str], request_preset: str | None) -> int:
    preset_key = str(request_preset or "").strip().lower()
    extra = 0
    traders = [str(x).strip().lower() for x in trader_types if str(x).strip()]
    if "explorer" in traders:
        extra += 1
    if preset_key == "opportunistic_held_add_c2" and "opportunistic" in traders:
        extra += 1
    return int(extra)


def _parse_ymd(s: str) -> date:
    return date.fromisoformat(str(s)[:10])


def _ymd(d: date) -> str:
    return d.isoformat()


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


@dataclass
class _SelectionRunnerContext:
    """仅为 Team Gate sandbox 回放复用重对象，避免长窗阶段重复初始化。"""

    universe: list[str]
    data_manager: Any
    stock_pool: Any | None
    selector_cache: dict[str, Any]
    selector_config: dict[str, Any]
    selector_version_id: str


def _build_selection_runner_context(*, trace_id: str) -> _SelectionRunnerContext:
    from config import get_config_value
    from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
    from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
    from zservices.data.unified_symbol_service import UnifiedSymbolService

    symbol_service = UnifiedSymbolService()
    if hasattr(symbol_service, "is_initialized") and not symbol_service.is_initialized:
        symbol_service.initialize()
    cfg = SymbolServiceConfig(
        source=SymbolSource.STOCK_POOL_MANAGER,
        filter_st_stocks=True,
        config_manager=None,
    )
    res = symbol_service.get_stock_symbols(cfg)
    universe = [str(x) for x in list(res.symbols or []) if str(x).strip()]

    dm_factory = get_unified_data_manager_factory()
    data_manager = dm_factory.get_instance(source="local")

    stock_pool = None
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        stock_pool = spm.get_stock_pool()
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        logger.warning("Team Gate stock pool 初始化失败，回退到 SSOT universe 截断: %s [trace_id=%s]", exc, trace_id)

    selector_config = get_config_value("stock_selector", {})
    if not isinstance(selector_config, dict):
        selector_config = {}
    selector_version_id = ""
    try:
        from zservices.trading.stock_selector_config_registry import load_effective_stock_selector_config

        selector_config, resolved_version_id = load_effective_stock_selector_config(
            selector_config,
            env_tag="global",
        )
        selector_version_id = str(resolved_version_id or "")
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        logger.warning(
            "Team Gate replay 加载 StockSelector 配置版本失败，将继续使用基础配置: %s [trace_id=%s]",
            exc,
            trace_id,
        )

    return _SelectionRunnerContext(
        universe=universe,
        data_manager=data_manager,
        stock_pool=stock_pool,
        selector_cache={},
        selector_config=dict(selector_config),
        selector_version_id=str(selector_version_id),
    )


def _topk_ssot_stage1(*, trader_type: str) -> int:
    tt = str(trader_type or "").lower().strip()
    if tt == "stable":
        return 12
    if tt == "trend":
        return 18
    if tt == "opportunistic":
        return 25
    if tt == "explorer":
        return 30
    return 20


def _try_get_local_stock_daily_max_date_yyyymmdd() -> str | None:
    """优先读本地 preflight 事实；缺失时再扫描本地 raw 日线。"""
    p = Path("runtime_data") / "local_market_data_preflight_last.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mx = raw.get("max_date_global")
                if isinstance(mx, str) and len(mx) >= 8 and mx[:8].isdigit():
                    return mx[:8]
        except (OSError, json.JSONDecodeError):
            pass

    try:
        from config.path_manager import PathManager

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        daily_dir = Path(raw_root) / "stock" / "stock_daily" / "daily"
        if not daily_dir.exists():
            return None
        snaps = sorted([p for p in daily_dir.glob("*_stock_daily.csv") if p.name[:8].isdigit()], key=lambda x: x.name)
        if not snaps:
            return None
        return snaps[-1].name[:8]
    except (ImportError, OSError, TypeError, ValueError):
        return None


def _run_sl_selection(
    *,
    as_of_date: str,
    trader_type: str,
    trace_id: str,
    runner_ctx: _SelectionRunnerContext | None = None,
) -> dict[str, Any]:
    """复用正式 SL 选股链生成可回放快照，避免 Team Gate 继续依赖退役 MOE service。"""
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from strategies.stock_selector import create_stock_selector
        from zservices.trading.candidate_generation_service import generate_candidates_by_trader
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            coerce_market_snapshot_df,
            filter_universe_tradable_as_of_snapshot,
            run_stock_selection,
        )
    except ImportError as exc:  # pragma: no cover
        return {"success": False, "error": f"import_error:{exc}", "selected_symbols": []}

    ctx = runner_ctx or _build_selection_runner_context(trace_id=str(trace_id))
    universe = list(ctx.universe or [])
    if not universe:
        return {"success": False, "error": "empty_universe", "selected_symbols": []}

    candidate_universe: list[str] = []
    try:
        req_cg = CandidateGenerationRequest(
            as_of_date=str(as_of_date),
            universe_symbols=list(universe),
            trader_types=[str(trader_type)],
            max_candidates_by_trader={str(trader_type): 200},
            market_env=None,
            trace_id=str(trace_id),
        )
        if ctx.stock_pool is not None:
            cg_res = generate_candidates_by_trader(req_cg, stock_pool=ctx.stock_pool, config={})
        else:
            cg_res = None
        by_tt = cg_res.candidate_symbols_by_trader if cg_res is not None else None
        if isinstance(by_tt, dict):
            cand = by_tt.get(str(trader_type)) or by_tt.get(str(trader_type).lower())
            if isinstance(cand, list):
                candidate_universe = [str(x) for x in cand if str(x).strip()]
    except (RuntimeError, TypeError, ValueError, AttributeError):
        candidate_universe = []

    if not candidate_universe:
        candidate_universe = universe[:200]

    try:
        market_data = ctx.data_manager.load_equity_market_data(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
        )
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {"success": False, "error": f"load_market_data_failed:{exc}", "selected_symbols": []}

    candidate_universe_raw = [str(x) for x in list(candidate_universe or []) if str(x).strip()]
    raw_universe_size = int(len(candidate_universe))
    universe_exclusions: dict[str, Any] | None = None

    try:
        snap = coerce_market_snapshot_df(market_data)
        from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

        yyyymmdd = str(as_of_date).replace("-", "")
        kept, excl_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
            market_snapshot=snap,
            stk_limit=load_stk_limit_snapshot(yyyymmdd),
            suspended=load_suspend_snapshot(yyyymmdd),
            side="buy",
            price_field="open",
        )
        candidate_universe = list(kept)
        universe_exclusions = dict(excl_diag)
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        universe_exclusions = {
            "status": "error",
            "as_of_date": str(as_of_date),
            "reason": f"tradability_filter_error:{exc}",
            "facts_only": True,
            "source": "zservices.trading.team_gate_long_window_compare_service",
        }

    candidate_universe_tradable = [str(x) for x in list(candidate_universe or []) if str(x).strip()]

    selector = ctx.selector_cache.get("sl")
    if selector is None:
        selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
        ctx.selector_cache["sl"] = selector

    req = build_stock_selection_request(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe),
        trace_id=str(trace_id),
    )
    try:
        res = run_stock_selection(selector, req, market_data)
    except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
        return {"success": False, "error": f"run_stock_selection_failed:{exc}", "selected_symbols": []}

    full_syms = list(res.selected_symbols or [])
    full_scores = list(res.scores or [])
    topk = max(1, min(_topk_ssot_stage1(trader_type=str(trader_type)), len(full_syms)))
    selected = full_syms[:topk]
    scores: list[float] = []
    if full_scores and len(full_scores) == len(full_syms):
        try:
            scores = [float(x) for x in full_scores[:topk]]
        except (TypeError, ValueError, OverflowError):
            scores = []

    diagnostics = dict(res.diagnostics or {})
    diagnostics.setdefault("topk_policy", {"source": "fix-xuangu-1.K3", "topk": int(topk), "selected_full": int(len(full_syms))})

    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": "sl",
        "universe_size_raw": int(raw_universe_size),
        "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe))),
        "universe_exclusions": dict(universe_exclusions or {}),
        "candidate_universe": list(candidate_universe_raw),
        "candidate_universe_tradable": list(candidate_universe_tradable),
        "selected_symbols": list(selected),
        "scores": list(scores),
        "used_moe": bool(getattr(res, "used_moe", False)),
        "trace_id": str(trace_id),
        "diagnostics": diagnostics,
    }


def _resolve_local_stock_daily_end_date() -> str:
    """Prefer local max_date from existing preflight SSOT; fallback to scanning raw daily snapshots."""
    mx = _try_get_local_stock_daily_max_date_yyyymmdd()
    if not mx or len(mx) < 8:
        raise RuntimeError("cannot_resolve_local_stock_daily_max_date")
    return f"{mx[:4]}-{mx[4:6]}-{mx[6:8]}"


def _ensure_trading_days(*, start_date: str, end_date: str) -> list[str]:
    from zinfra.utils.offline_mode import enforce_offline_env
    from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready

    with enforce_offline_env(reason="team_gate_apply_18m_calendar", enabled=True):
        days = ensure_trading_calendar_ready(
            start_date=str(start_date),
            end_date=str(end_date),
            context={"tool": "run_team_gate_apply_compare_18m"},
        )
    out = [str(d) for d in (days or []) if isinstance(d, str) and str(d)]
    if not out:
        raise RuntimeError("trading_calendar_empty")
    return out


def _replay_stock_selection_history_for_days(
    *,
    trading_days: list[str],
    trader_types: list[str],
    snapshot_out_dir: Path,
    overwrite: bool,
    progress_path: Path | None,
    stage_input_fingerprint: str | None = None,
) -> dict[str, Any]:
    """在 Team Gate 内部复用正式 SL 选股链写历史快照，避免继续依赖退役 MOE service。"""
    t0 = time.perf_counter()
    trace_id = f"team_gate_apply_18m:{_utc_now_iso()}"
    snapshot_out_dir.mkdir(parents=True, exist_ok=True)
    runner_ctx = _build_selection_runner_context(trace_id=trace_id)
    selector_version_id = str(getattr(runner_ctx, "selector_version_id", "") or "")
    res: dict[str, Any] = {
        "success": True,
        "generated_at": datetime.now().isoformat(),
        "trace_id": str(trace_id),
        "trading_days": {"count": int(len(trading_days))},
        "trader_types": list(trader_types),
        "overwrite": bool(overwrite),
        "include_moe_shadow": False,
        "written": {"sl": 0, "moe_shadow": 0},
        "skipped": {"sl": 0, "moe_shadow": 0},
        "failed_days": 0,
        "errors": [],
        "stage": "replay_stock_selection_history",
        "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
    }

    def _dedup_keep_order(items: list[str], *, cap: int | None = None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in [str(x).strip() for x in (items or []) if str(x).strip()]:
            if item in seen:
                continue
            seen.add(item)
            out.append(item)
            if cap is not None and len(out) >= int(cap):
                break
        return out

    for day in [str(x) for x in trading_days if str(x).strip()]:
        sl_path = snapshot_out_dir / f"{day}_stock_selection_by_trader.json"
        if sl_path.exists() and not overwrite:
            res["skipped"]["sl"] = int((res.get("skipped") or {}).get("sl") or 0) + 1
            continue

        by_trader_sl: dict[str, Any] = {}
        cand_union_raw: list[str] = []
        cand_union_tradable: list[str] = []
        day_ok = True

        for trader_type in trader_types:
            try:
                trader_res = _run_sl_selection(
                    as_of_date=str(day),
                    trader_type=str(trader_type),
                    trace_id=f"{trace_id}:{day}:{trader_type}:sl",
                    runner_ctx=runner_ctx,
                )
            except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
                trader_res = {"success": False, "error": f"runner_exception:{exc}", "selected_symbols": []}

            if not isinstance(trader_res, dict) or not bool(trader_res.get("success", False)):
                day_ok = False
                res["errors"].append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": str((trader_res or {}).get("error") if isinstance(trader_res, dict) else "runner_failed"),
                    }
                )
                continue

            selected = [str(x) for x in (trader_res.get("selected_symbols") or []) if str(x).strip()]
            raw_scores = trader_res.get("scores") or []
            scores = [float(x) for x in raw_scores] if isinstance(raw_scores, list) else []
            aligned_scores = scores[: len(selected)]
            if len(aligned_scores) < len(selected):
                aligned_scores.extend([0.0] * (len(selected) - len(aligned_scores)))
            row: dict[str, Any] = {
                "trader_type": str(trader_type),
                "selection_count": int(len(selected)),
                "selected_symbols": selected,
                "scores": aligned_scores,
                "score_schema_version": "v2_float_aligned",
                "diagnostics": dict(trader_res.get("diagnostics") or {}) if isinstance(trader_res.get("diagnostics"), dict) else {},
                "used_moe": bool(trader_res.get("used_moe", False)),
                "trace_id": str(trader_res.get("trace_id") or f"{trace_id}:{day}:{trader_type}"),
            }
            if isinstance(trader_res.get("candidate_universe"), list):
                cand = [str(x) for x in (trader_res.get("candidate_universe") or []) if str(x).strip()]
                row["candidate_universe"] = cand
                cand_union_raw.extend(cand)
            if isinstance(trader_res.get("candidate_universe_tradable"), list):
                kept = [str(x) for x in (trader_res.get("candidate_universe_tradable") or []) if str(x).strip()]
                row["candidate_universe_tradable"] = kept
                cand_union_tradable.extend(kept)
            if "universe_size_raw" in trader_res:
                try:
                    row["universe_size_raw"] = int(trader_res.get("universe_size_raw") or 0)
                except (TypeError, ValueError, OverflowError):
                    pass
            if "universe_excluded_not_tradable" in trader_res:
                try:
                    row["universe_excluded_not_tradable"] = int(trader_res.get("universe_excluded_not_tradable") or 0)
                except (TypeError, ValueError, OverflowError):
                    pass
            if "universe_exclusions" in trader_res and isinstance(trader_res.get("universe_exclusions"), dict):
                row["universe_exclusions"] = dict(trader_res.get("universe_exclusions") or {})

            by_trader_sl[str(trader_type)] = row

        if by_trader_sl:
            payload: dict[str, Any] = {
                "as_of_date": str(day),
                "generated_at": datetime.now().isoformat(),
                "trace_id": str(trace_id),
                "snapshot_schema_version": "v2",
                "stock_selector_version_id": selector_version_id,
                "candidate_universe": _dedup_keep_order(cand_union_raw, cap=600),
                "candidate_universe_tradable": _dedup_keep_order(cand_union_tradable, cap=600),
                "stock_selection_by_trader": by_trader_sl,
                "replay": {"mode": "sl", "trader_types": list(trader_types)},
            }
            try:
                ue_by_trader: dict[str, Any] = {}
                for trader_type, row in dict(by_trader_sl).items():
                    if not isinstance(row, dict):
                        continue
                    universe_exclusions = row.get("universe_exclusions")
                    if isinstance(universe_exclusions, dict) and universe_exclusions:
                        ue_by_trader[str(trader_type)] = dict(universe_exclusions)
                if ue_by_trader:
                    payload["universe_exclusions"] = {
                        "status": "by_trader",
                        "facts_only": True,
                        "by_trader": ue_by_trader,
                        "source": "zservices.trading.team_gate_long_window_compare_service",
                    }
            except (TypeError, ValueError):
                pass
            sl_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            res["written"]["sl"] = int((res.get("written") or {}).get("sl") or 0) + 1
        else:
            day_ok = False

        if not day_ok:
            res["failed_days"] = int(res.get("failed_days") or 0) + 1

    res["elapsed_sec"] = float(time.perf_counter() - t0)
    if progress_path is not None:
        _write_stage_progress(
            progress_path,
            stage="replay_stock_selection_history",
            result=res,
            stage_input_fingerprint=stage_input_fingerprint,
            artifact_summary={
                "snapshot_count": _count_existing_paths(snapshot_out_dir, "*_stock_selection_by_trader.json"),
                "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
            },
        )
    return res


def _migrate_snapshots_to_v2(
    *,
    snapshot_root: Path,
    backup_dir: Path,
    progress_path: Path,
    stage_input_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Ensure snapshot schema matches what tp_v2_team_pipeline expects.

    If snapshots remain in legacy score-row schema, plan generation will fail-fast and emit no_signals,
    making any off/apply compare meaningless (paper trading trade_count=0).

    We reuse the canonical migration tool rather than re-implementing logic here (防脑裂).
    """
    t0 = time.perf_counter()
    cmd = [
        sys.executable,
        "tools/migrate_stock_selection_snapshots_to_v2.py",
        "--snapshot-root",
        str(snapshot_root).replace("\\\\", "/"),
        "--backup-dir",
        str(backup_dir).replace("\\\\", "/"),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603,S607
    out = {
        "cmd": cmd,
        "returncode": int(proc.returncode),
        "stdout_tail": (proc.stdout or "")[-2000:],
        "stderr_tail": (proc.stderr or "")[-2000:],
        "elapsed_sec": float(time.perf_counter() - t0),
        "facts_only": True,
    }
    if proc.returncode != 0:
        _write_stage_progress(
            progress_path,
            stage="migrate_snapshots_to_v2",
            result=out,
            stage_input_fingerprint=stage_input_fingerprint,
            artifact_summary={
                "snapshot_count": _count_existing_paths(snapshot_root, "*_stock_selection_by_trader.json"),
                "backup_count": _count_existing_paths(backup_dir, "*.json"),
            },
        )
        raise RuntimeError(f"snapshot_migration_failed: rc={proc.returncode}")
    _write_stage_progress(
        progress_path,
        stage="migrate_snapshots_to_v2",
        result=out,
        stage_input_fingerprint=stage_input_fingerprint,
        artifact_summary={
            "snapshot_count": _count_existing_paths(snapshot_root, "*_stock_selection_by_trader.json"),
            "backup_count": _count_existing_paths(backup_dir, "*.json"),
        },
    )
    return out


def _snapshot_path(snapshot_dir: Path, *, day: str) -> Path:
    return snapshot_dir / f"{str(day)}_stock_selection_by_trader.json"


def _plan_dir(plan_root: Path, *, day: str) -> Path:
    return plan_root / str(day)


def _plan_path(plan_root: Path, *, day: str, trader_type: str) -> Path:
    if str(trader_type) == "default":
        return _plan_dir(plan_root, day=day) / "trading_plan_default.json"
    return _plan_dir(plan_root, day=day) / f"trading_plan_{trader_type}.json"


def _mk_plan_inputs_for_snapshot(
    snapshot_path: Path,
    *,
    trader_type: str,
    request_preset: str | None = None,
) -> dict[str, Any]:
    payload = {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path).replace("\\\\", "/")}}}
    out = {str(trader_type): dict(payload)}
    preset_key = str(request_preset or "").strip().lower()
    trader_key = str(trader_type or "").strip().lower()
    if preset_key == "opportunistic_held_add_c2" and trader_key == "opportunistic":
        out["default"] = {
            "portfolio_context": {
                "experiment_flags": {
                    "opportunistic_held_add": True,
                }
            }
        }
    return out


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _with_research_account_seat_state_snapshot(
    *,
    plan_inputs: dict[str, Any],
    as_of_date: str,
    trader_types: list[str],
    account_config: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach a facts-only account seat snapshot for Team Gate research replay.

    The long-window compare runs per-trader plans before owner signals exist. The
    formal team budget builder marks seats without owner signals as limited, so
    replay needs an account-facts snapshot that lets RL see available cash without
    changing production budget rules.
    """
    if not isinstance(plan_inputs, dict) or not isinstance(account_config, dict):
        return plan_inputs

    default_payload = plan_inputs.get("default") if isinstance(plan_inputs.get("default"), dict) else {}
    portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    if isinstance(portfolio_context.get("seat_state_snapshot"), dict):
        return plan_inputs

    traders = [str(x).strip() for x in trader_types if str(x).strip() and str(x).strip() != "default"]
    if not traders:
        return plan_inputs

    available_cash = _to_float(account_config.get("available_cash"), _to_float(account_config.get("cash"), 0.0))
    cash = _to_float(account_config.get("cash"), available_cash)
    total_value = _to_float(account_config.get("total_value"), max(available_cash, cash, 1.0))
    if available_cash <= 0.0 and cash <= 0.0:
        return plan_inputs

    per_seat_cash = float(max(0.0, available_cash if available_cash > 0.0 else cash) / float(max(1, len(traders))))
    per_seat_capital = float(max(1.0, total_value / float(max(1, len(traders))), per_seat_cash))
    seat_ledger_meta = account_config.get("seat_ledger") if isinstance(account_config.get("seat_ledger"), dict) else {}
    seat_ledger_path = str(seat_ledger_meta.get("path") or "").strip() or None

    seats: dict[str, Any] = {}
    for trader in traders:
        seats[str(trader)] = {
            "owner_trader": str(trader),
            "status": "active" if per_seat_cash > 0.0 else "missing",
            "deployable_cash": float(per_seat_cash),
            "reserved_cash": 0.0,
            "committed_capital": 0.0,
            "approved_buying_power": float(per_seat_cash),
            "constraints_applied": ["team_gate_long_window_research_account_equal_cash"],
            "override_reason": "team_gate_long_window_research_account_snapshot",
            "performance_evidence_status": "missing",
            "evidence_source_summary": {
                "seat_ledger_status": "ok" if seat_ledger_path else "missing",
                "account_exposure_status": None,
                "performance_evidence_status": "missing",
                "risk_hard_limits_status": None,
                "deployable_cash_source": "account_config.available_cash_equal_split",
            },
            "positions_summary": {
                "symbol_count": 0,
                "sellable_symbol_count": 0,
                "locked_symbol_count": 0,
            },
            "feature_snapshot": {
                "status": "research_account_replay",
                "total_capital_estimate": float(per_seat_capital),
                "deployable_cash_ratio": float(min(1.0, max(0.0, per_seat_cash / per_seat_capital))),
                "reserved_cash_ratio": 0.0,
                "committed_capital_ratio": 0.0,
                "approved_buying_power_ratio": float(min(1.0, max(0.0, per_seat_cash / per_seat_capital))),
                "symbol_count": 0,
                "sellable_symbol_count": 0,
                "locked_symbol_count": 0,
            },
        }

    out = json.loads(json.dumps(plan_inputs, ensure_ascii=False))
    default_out = out.get("default") if isinstance(out.get("default"), dict) else {}
    portfolio_out = default_out.get("portfolio_context") if isinstance(default_out.get("portfolio_context"), dict) else {}
    portfolio_out["seat_state_snapshot"] = {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(as_of_date),
        "source_versions": {
            "seat_ledger_version": None,
            "exposure_version": None,
            "budget_version": "team_gate_long_window_research_account_equal_cash_v1",
        },
        "artifacts": {
            "seat_ledger_last_path": seat_ledger_path,
            "team_account_exposure_last_path": None,
            "team_seat_budget_last_path": None,
        },
        "seats": seats,
    }
    default_out["portfolio_context"] = portfolio_out
    out["default"] = default_out
    return out


def _generate_per_trader_plans(
    *,
    trading_days: list[str],
    trader_types: list[str],
    snapshot_dir: Path,
    plan_root: Path,
    overwrite: bool,
    progress_path: Path,
    request_preset: str | None = None,
    stage_input_fingerprint: str | None = None,
    account_snapshot_root: Path | None = None,
) -> dict[str, Any]:
    """Generate trading_plan_{trader}.json for each day, using the per-day snapshot as candidate pool input."""
    from zservices.trading.production_aligned_replay_service import (
        _build_historical_account_config_for_replay_day,
    )
    from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date

    started = _utc_now_iso()
    counts: dict[str, Any] = {"days": 0, "written": 0, "skipped": 0, "errors": 0, "written_by_trader": {}}
    errors: list[dict[str, Any]] = []

    for d in [str(x) for x in trading_days if str(x)]:
        counts["days"] = int(counts["days"]) + 1
        snap = _snapshot_path(snapshot_dir, day=d)
        if not snap.exists():
            counts["errors"] = int(counts["errors"]) + 1
            errors.append({"as_of_date": d, "error": "missing_snapshot", "path": str(snap).replace("\\\\", "/")})
            continue

        for tr in trader_types:
            out_dir = _plan_dir(plan_root, day=d)
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = _plan_path(plan_root, day=d, trader_type=str(tr))
            if out_path.exists() and not overwrite:
                counts["skipped"] = int(counts["skipped"]) + 1
                continue

            try:
                plan_inputs = _mk_plan_inputs_for_snapshot(
                    snap,
                    trader_type=str(tr),
                    request_preset=request_preset,
                )
                account_config = _build_historical_account_config_for_replay_day(
                    as_of_date=str(d),
                    account_snapshot_root=account_snapshot_root,
                )
                plan_inputs = _with_research_account_seat_state_snapshot(
                    plan_inputs=plan_inputs,
                    as_of_date=str(d),
                    trader_types=list(trader_types),
                    account_config=account_config if isinstance(account_config, dict) else None,
                )
                generate_trading_plan_for_date(
                    as_of_date=str(d),
                    trader_types=[str(tr)],
                    account_config=account_config,
                    output_dir=str(out_dir).replace("\\\\", "/"),
                    plan_inputs=plan_inputs,
                    prefer_governed_output=False,
                )
                if out_path.exists():
                    counts["written"] = int(counts["written"]) + 1
                    counts["written_by_trader"][str(tr)] = int(counts["written_by_trader"].get(str(tr), 0)) + 1
                else:
                    counts["errors"] = int(counts["errors"]) + 1
                    errors.append({"as_of_date": d, "trader_type": str(tr), "error": "plan_not_written"})
            except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
                counts["errors"] = int(counts["errors"]) + 1
                errors.append({"as_of_date": d, "trader_type": str(tr), "error": f"exception:{exc!s}"})
        if int(counts["days"]) == 1 or int(counts["days"]) % 10 == 0 or str(d) == str(trading_days[-1]):
            _write_stage_progress(
                progress_path,
                stage="generate_per_trader_plans",
                result={
                    "started_at": started,
                    "status": "running",
                    "latest_day": str(d),
                    "counts": dict(counts),
                    "errors_tail": errors[-20:],
                    "facts_only": True,
                },
                stage_input_fingerprint=stage_input_fingerprint,
                artifact_summary={
                    "trader_plan_file_count": _count_existing_paths(plan_root, "*/*trading_plan_*.json"),
                    "plan_root": str(plan_root).replace("\\", "/"),
                },
            )

    out = {"started_at": started, "finished_at": _utc_now_iso(), "counts": counts, "errors_tail": errors[-50:], "facts_only": True}
    _write_stage_progress(
        progress_path,
        stage="generate_per_trader_plans",
        result=out,
        stage_input_fingerprint=stage_input_fingerprint,
        artifact_summary={
            "trader_plan_file_count": _count_existing_paths(plan_root, "*/*trading_plan_*.json"),
            "plan_root": str(plan_root).replace("\\", "/"),
        },
    )
    return out


_ALLOWED_MODES = {"full_research", "decision_fast", "summary_only"}
_PRESET_OPPORTUNISTIC_HELD_ADD_C2 = "opportunistic_held_add_c2"


def _normalize_mode(mode: str | None) -> str:
    raw = str(mode or "").strip().lower() or "full_research"
    if raw not in _ALLOWED_MODES:
        raise ValueError(f"unsupported_mode:{raw}")
    return raw


@dataclass(frozen=True)
class FullResearchExecutionProfile:
    profile_name: str
    compare_required: bool
    multi_window_compare: bool
    paper_off_required: bool
    force_trader_types: tuple[str, ...]
    acceptance_profile: str
    headline: str
    note: str


def _build_full_research_execution_profile(
    *,
    trader_types: list[str],
    request_purpose: str | None,
    request_preset: str | None,
) -> FullResearchExecutionProfile:
    preset_key = str(request_preset or "").strip().lower()
    purpose_key = str(request_purpose or "").strip().lower()
    if preset_key == _PRESET_OPPORTUNISTIC_HELD_ADD_C2 or purpose_key == _PRESET_OPPORTUNISTIC_HELD_ADD_C2:
        return FullResearchExecutionProfile(
            profile_name="capability_validation",
            compare_required=False,
            multi_window_compare=False,
            paper_off_required=False,
            force_trader_types=("opportunistic",),
            acceptance_profile="capability_validation",
            headline="当前 full_research 按 D0 能力复核执行",
            note="重点先看动作表达、目标仓位、收益/回撤/换手三件套是否完整，不默认要求 off/apply 多窗口对照。",
        )
    traders = tuple(str(x).strip() for x in trader_types if str(x).strip())
    return FullResearchExecutionProfile(
        profile_name="publish_compare",
        compare_required=True,
        multi_window_compare=True,
        paper_off_required=True,
        force_trader_types=traders,
        acceptance_profile="publish_compare",
        headline="当前 full_research 按发布级长窗对照执行",
        note="保留 off/apply 与多窗口 compare，用于回答市场状态权重是否值得正式升级。",
    )


def _effective_full_research_flags(*, mode: str, resume: bool, reuse_existing_artifacts: bool) -> tuple[bool, bool]:
    if str(mode) != "full_research":
        return bool(resume), bool(reuse_existing_artifacts)
    return True, True


def _build_acceptance_focus(profile: FullResearchExecutionProfile) -> dict[str, Any]:
    if profile.acceptance_profile == "capability_validation":
        return {
            "profile": profile.acceptance_profile,
            "must_have": [
                "动作表达字段完整（held_add / held_reduce / held_exit）",
                "目标仓位字段已贯通到计划产物",
                "收益/回撤/换手三件套能稳定落到正式结果",
            ],
            "stop_rule": "若动作或三件套缺任一项，先修链路，不拿多窗口赚钱阈值卡 D0。",
        }
    return {
        "profile": profile.acceptance_profile,
        "must_have": [
            "off/apply 同口径长窗结果可复现",
            "project_compare_ready_windows >= 3",
            "project_compare_positive_delta_windows >= 2",
        ],
        "stop_rule": "若多窗口大多不占优或 compare 指标不完整，不升级发布级 apply 决策。",
    }


def _summarize_offline_eval_empty_universe(report: dict[str, Any] | None) -> dict[str, Any]:
    results = report.get("results") if isinstance(report, dict) and isinstance(report.get("results"), dict) else {}
    items = 0
    candidate_success = 0
    equal_weight_success = 0
    both_success = 0
    empty_universe = 0
    nonempty_universe_items = 0
    reason_counts: dict[str, int] = {}
    sample_keys: list[str] = []

    for key, per in results.items():
        if not isinstance(per, dict):
            continue
        items += 1
        if len(sample_keys) < 8:
            sample_keys.append(str(key))
        universe = per.get("universe")
        if isinstance(universe, list) and universe:
            nonempty_universe_items += 1
        candidate_metrics = (
            ((per.get("candidate") or {}).get("metrics") or {})
            if isinstance(per.get("candidate"), dict)
            else {}
        )
        baselines = per.get("baselines") if isinstance(per.get("baselines"), dict) else {}
        equal_weight_metrics = (
            ((baselines.get("equal_weight") or {}).get("metrics") or {})
            if isinstance(baselines.get("equal_weight"), dict)
            else {}
        )
        cand_ok = candidate_metrics.get("success") is True
        eq_ok = equal_weight_metrics.get("success") is True
        if cand_ok:
            candidate_success += 1
        if eq_ok:
            equal_weight_success += 1
        if cand_ok and eq_ok:
            both_success += 1
        reason = str(candidate_metrics.get("reason") or equal_weight_metrics.get("reason") or "").strip()
        if reason:
            reason_counts[reason] = int(reason_counts.get(reason, 0)) + 1
        if reason == "empty_universe":
            empty_universe += 1

    return {
        "result_items": int(items),
        "candidate_success_items": int(candidate_success),
        "equal_weight_success_items": int(equal_weight_success),
        "both_success_items": int(both_success),
        "empty_universe_items": int(empty_universe),
        "nonempty_universe_items": int(nonempty_universe_items),
        "all_items_empty_universe": bool(items > 0 and empty_universe == items),
        "reason_counts": dict(sorted(reason_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]),
        "sample_result_keys": list(sample_keys),
        "facts_only": True,
    }


def _summarize_policy_viability(policy: dict[str, Any] | None) -> dict[str, Any]:
    by_environment = (
        ((policy.get("policy") or {}).get("by_environment") or {})
        if isinstance(policy, dict) and isinstance(policy.get("policy"), dict)
        else {}
    )
    quality = policy.get("quality") if isinstance(policy, dict) and isinstance(policy.get("quality"), dict) else {}
    return {
        "status": str((policy or {}).get("status") or "missing") if isinstance(policy, dict) else "missing",
        "policy_environment_count": int(len(by_environment)) if isinstance(by_environment, dict) else 0,
        "has_policy_by_environment": bool(isinstance(by_environment, dict) and by_environment),
        "quality_status": str(quality.get("status") or ""),
        "quality_sample_count_total": int(quality.get("sample_count_total") or 0),
        "quality_sample_count_by_trader": (
            dict(quality.get("sample_count_by_trader"))
            if isinstance(quality.get("sample_count_by_trader"), dict)
            else {}
        ),
        "quality_sample_count_by_environment": (
            dict(quality.get("sample_count_by_environment"))
            if isinstance(quality.get("sample_count_by_environment"), dict)
            else {}
        ),
        "facts_only": True,
    }


def _build_policy_viability_diagnostics(
    *,
    offline_eval_report: dict[str, Any] | None,
    policy_report: dict[str, Any] | None,
    window_end: str,
) -> dict[str, Any]:
    offline_summary = _summarize_offline_eval_empty_universe(offline_eval_report)
    policy_summary = _summarize_policy_viability(policy_report)
    blocked = (
        policy_summary.get("has_policy_by_environment") is not True
        and int(offline_summary.get("result_items") or 0) > 0
        and int(offline_summary.get("both_success_items") or 0) == 0
    )
    reason = None
    if blocked and offline_summary.get("all_items_empty_universe") is True:
        reason = "offline_eval_all_empty_universe_policy_no_data"
    elif blocked:
        reason = "offline_eval_no_successful_policy_samples"
    return {
        "status": "blocked" if blocked else "ok",
        "reason": reason,
        "window_end": str(window_end),
        "offline_eval": dict(offline_summary),
        "policy": dict(policy_summary),
        "facts_only": True,
    }


def _collect_missing_snapshot_days(*, snapshot_dir: Path, trading_days: list[str]) -> list[str]:
    return [str(day) for day in trading_days if not _snapshot_path(snapshot_dir, day=str(day)).exists()]


def _inspect_snapshot_migration_status(snapshot_root: Path) -> dict[str, Any]:
    from tools.migrate_stock_selection_snapshots_to_v2 import _convert_trader_payload_scores_to_v2, _safe_read_json

    files = sorted([p for p in snapshot_root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return {"all_v2": False, "scanned_files": 0, "needs_migration_files": 0, "invalid_files": 0}

    needs_migration = 0
    invalid_files = 0
    for p in files:
        obj = _safe_read_json(p)
        sst = obj.get("stock_selection_by_trader") if isinstance(obj, dict) else None
        if not isinstance(sst, dict) or not sst:
            continue
        file_invalid = False
        file_changed = False
        for payload in sst.values():
            if not isinstance(payload, dict):
                continue
            try:
                _, payload_changed = _convert_trader_payload_scores_to_v2(payload)
            except ValueError:
                file_invalid = True
                break
            if payload_changed:
                file_changed = True
        if file_invalid:
            invalid_files += 1
            continue
        if file_changed:
            needs_migration += 1
    return {
        "all_v2": int(needs_migration) == 0 and int(invalid_files) == 0,
        "scanned_files": int(len(files)),
        "needs_migration_files": int(needs_migration),
        "invalid_files": int(invalid_files),
    }


def _write_loop_progress(
    path: Path,
    *,
    stage: str,
    profile: FullResearchExecutionProfile,
    completed: int,
    total: int,
    current_item: str | None,
    extra: dict[str, Any] | None = None,
) -> None:
    payload = {
        "stage": str(stage),
        "generated_at": _utc_now_iso(),
        "result": {
            "profile": profile.profile_name,
            "acceptance_profile": profile.acceptance_profile,
            "completed": int(completed),
            "total": int(total),
            "current_item": str(current_item or "") or None,
            "facts_only": True,
        },
    }
    if isinstance(extra, dict) and extra:
        payload["result"].update(dict(extra))
    _safe_write_json(path, payload)


def _build_skipped_report(*, status: str, reason: str) -> dict[str, Any]:
    return {
        "status": str(status),
        "reason": str(reason),
        "result": {"metrics_basic": {}},
        "facts_only": True,
    }


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_team_gate_long_window_sandbox_root(sandbox_root: str) -> dict[str, Any]:
    sandbox = Path(str(sandbox_root)).resolve()
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for root_name, root in protected_roots.items():
        if _is_path_equal_or_under(sandbox, root):
            return {
                "ok": False,
                "status": "error",
                "reason": "sandbox_root_points_to_formal_root",
                "protected_root": root_name,
                "sandbox_root": str(sandbox).replace("\\", "/"),
                "formal_root": str(root).replace("\\", "/"),
                "facts_only": True,
            }
    return {
        "ok": True,
        "sandbox": sandbox,
        "facts_only": True,
    }


def _build_inputs_payload(
    *,
    sandbox: Path,
    months: int,
    start_date: str | None,
    end_date_resolved: str,
    update_every_trading_days: int,
    warmup_trading_days: int,
    traders: list[str],
    mode: str,
    resume: bool,
    reuse_existing_artifacts: bool,
    stop_after_stage: str | None,
    request_id: str | None,
    request_source: str | None,
    request_purpose: str | None,
    request_preset: str | None,
) -> dict[str, Any]:
    return {
        "sandbox_root": str(sandbox),
        "months": int(months),
        "start_date": str(start_date or "").strip() or None,
        "end_date": str(end_date_resolved),
        "update_every_trading_days": int(update_every_trading_days),
        "warmup_trading_days": int(warmup_trading_days),
        "trader_types": list(traders),
        "mode": str(mode),
        "resume": bool(resume),
        "reuse_existing_artifacts": bool(reuse_existing_artifacts),
        "stop_after_stage": str(stop_after_stage or "").strip() or None,
        "request_id": str(request_id or "").strip() or None,
        "request_source": str(request_source or "").strip() or None,
        "request_purpose": str(request_purpose or "").strip() or None,
        "request_preset": str(request_preset or "").strip() or None,
        "facts_only": True,
    }


def _extract_progress_entry(path: Path) -> dict[str, Any]:
    payload = _load_json(path)
    result = payload.get("result") if isinstance(payload, dict) and isinstance(payload.get("result"), dict) else {}
    counts = result.get("counts") if isinstance(result.get("counts"), dict) else {}
    return {
        "file": str(path).replace("\\", "/"),
        "stage": str((payload or {}).get("stage") or path.stem),
        "generated_at": (payload or {}).get("generated_at"),
        "status": result.get("status"),
        "counts": dict(counts),
    }


def _latest_existing_path(root: Path, pattern: str) -> str | None:
    try:
        matches = sorted(root.glob(pattern))
    except (OSError, ValueError):
        matches = []
    if not matches:
        return None
    return str(matches[-1]).replace("\\", "/")


def _count_existing_paths(root: Path, pattern: str) -> int:
    try:
        return int(sum(1 for _ in root.glob(pattern)))
    except (OSError, ValueError):
        return 0


def _build_summary_only_report(
    *,
    exp_root: Path,
    final_summary_path: Path,
    inputs_payload: dict[str, Any],
    mode: str,
) -> dict[str, Any]:
    progress_dir = exp_root / "progress"
    snapshot_dir = exp_root / "stock_selection_history"
    backups_dir = exp_root / "snapshot_backups"
    plan_root_traders = exp_root / "reports" / "trader_plans_traders"
    plan_root_off = exp_root / "reports" / "trader_plans_off"
    plan_root_apply = exp_root / "reports" / "trader_plans_apply"
    existing_final = _load_json(final_summary_path)
    progress_files = sorted(progress_dir.glob("*.json")) if progress_dir.exists() else []
    progress_entries = [_extract_progress_entry(p) for p in progress_files[-12:]]
    summary_status = "ok" if isinstance(existing_final, dict) and str(existing_final.get("status") or "").strip() else "partial"
    if not isinstance(existing_final, dict):
        summary_status = "partial"
    summary = {
        "status": summary_status if summary_status == "ok" else "partial",
        "generated_at": _utc_now_iso(),
        "started_at": (existing_final or {}).get("started_at") if isinstance(existing_final, dict) else None,
        "window_start": (existing_final or {}).get("window_start") if isinstance(existing_final, dict) else None,
        "window_end": (existing_final or {}).get("window_end") if isinstance(existing_final, dict) else None,
        "inputs": dict(inputs_payload),
        "artifacts": {
            "final_summary_path": str(final_summary_path).replace("\\", "/"),
            "progress_dir": str(progress_dir).replace("\\", "/"),
            "existing_final_summary_found": bool(isinstance(existing_final, dict)),
            "latest_progress_path": str(progress_files[-1]).replace("\\", "/") if progress_files else None,
            "latest_snapshot_path": _latest_existing_path(snapshot_dir, "*_stock_selection_by_trader.json"),
            "latest_trader_plan_path": _latest_existing_path(plan_root_traders, "*/*trading_plan_*.json"),
            "latest_off_plan_path": _latest_existing_path(plan_root_off, "*/*trading_plan_default.json"),
            "latest_apply_plan_path": _latest_existing_path(plan_root_apply, "*/*trading_plan_default.json"),
        },
        "results": {
            "summary_only": {
                "mode": str(mode),
                "progress_file_count": int(len(progress_files)),
                "stock_selection_snapshot_count": _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json"),
                "snapshot_backup_count": _count_existing_paths(backups_dir, "*.json"),
                "trader_plan_file_count": _count_existing_paths(plan_root_traders, "*/*trading_plan_*.json"),
                "default_plan_off_count": _count_existing_paths(plan_root_off, "*/*trading_plan_default.json"),
                "default_plan_apply_count": _count_existing_paths(plan_root_apply, "*/*trading_plan_default.json"),
                "progress_tail": progress_entries,
                "existing_final_summary_excerpt": {
                    "status": existing_final.get("status"),
                    "generated_at": existing_final.get("generated_at"),
                    "mode": ((existing_final.get("inputs") or {}).get("mode") if isinstance(existing_final.get("inputs"), dict) else None),
                    "total_return_delta": ((((existing_final.get("results") or {}).get("diff") or {}).get("total_return_delta")) if isinstance(existing_final.get("results"), dict) else None),
                } if isinstance(existing_final, dict) else None,
                "note": "当前仅整理已有 sandbox 阶段产物；若完整长窗仍在跑，这份结论只能视为 partial。",
            }
        },
        "facts_only": True,
    }
    _safe_write_json(final_summary_path, summary)
    return summary


def _load_latest_phase25_note(*, trader_type: str) -> dict[str, Any]:
    candidates = sorted((Path("reports") / "trader_plans").glob("*/trading_plan_default.json"))
    if not candidates:
        return {
            "found": False,
            "path": None,
            "latest_plan_date": None,
            "headline": None,
            "note": None,
        }
    latest = candidates[-1]
    payload = _load_json(latest)
    diagnostics = payload.get("diagnostics") if isinstance(payload, dict) and isinstance(payload.get("diagnostics"), dict) else {}
    phase25 = diagnostics.get("phase25_verify_summary") if isinstance(diagnostics.get("phase25_verify_summary"), dict) else {}
    offline_verify = phase25.get("offline_eval_verify_summary") if isinstance(phase25.get("offline_eval_verify_summary"), dict) else {}
    by_trader = offline_verify.get("by_trader") if isinstance(offline_verify.get("by_trader"), dict) else {}
    trader_item = by_trader.get(str(trader_type)) if isinstance(by_trader.get(str(trader_type)), dict) else {}
    readout = trader_item.get("business_readout") if isinstance(trader_item.get("business_readout"), dict) else {}
    return {
        "found": bool(payload),
        "path": str(latest).replace("\\", "/"),
        "latest_plan_date": latest.parent.name,
        "headline": readout.get("headline"),
        "note": readout.get("note"),
    }


def _load_paper_trading_summary() -> dict[str, Any]:
    payload = _load_json(Path("runtime_data") / "paper_trading_last.json")
    result = payload.get("result") if isinstance(payload, dict) and isinstance(payload.get("result"), dict) else {}
    metrics = result.get("metrics_basic") if isinstance(result.get("metrics_basic"), dict) else {}
    execution_diagnostics = (
        result.get("execution_diagnostics")
        if isinstance(result.get("execution_diagnostics"), dict)
        else {}
    )
    cost = (
        execution_diagnostics.get("cost")
        if isinstance(execution_diagnostics.get("cost"), dict)
        else {}
    )
    cash_utilization = (
        execution_diagnostics.get("cash_utilization")
        if isinstance(execution_diagnostics.get("cash_utilization"), dict)
        else {}
    )
    signals_window = (
        execution_diagnostics.get("signals_window")
        if isinstance(execution_diagnostics.get("signals_window"), dict)
        else {}
    )
    return {
        "report_found": bool(isinstance(payload, dict)),
        "report_path": "runtime_data/paper_trading_last.json",
        "status": payload.get("status") if isinstance(payload, dict) else "report_missing",
        "window_end": payload.get("window_end") if isinstance(payload, dict) else None,
        "final_value": metrics.get("final_value"),
        "total_return": metrics.get("total_return"),
        "net_total_return_after_cost": metrics.get("total_return"),
        "sharpe_ratio": metrics.get("sharpe_ratio"),
        "max_drawdown": metrics.get("max_drawdown"),
        "trade_count": metrics.get("trade_count"),
        "turnover": cost.get("turnover"),
        "fees_total": cost.get("fees_total"),
        "slippage_cost_abs": cost.get("slippage_cost_abs"),
        "avg_invested_ratio": cash_utilization.get("avg_invested_ratio"),
        "avg_sum_target_position": signals_window.get("avg_sum_target_position"),
        "plan_coverage_ratio": payload.get("plan_coverage_ratio") if isinstance(payload, dict) else None,
    }


def _resolve_focus_trader(*, trader_types: list[str], request_preset: str | None) -> str:
    preset_key = str(request_preset or "").strip().lower()
    if preset_key == "opportunistic_held_add_c2":
        return "opportunistic"
    traders = [str(x).strip() for x in trader_types if str(x).strip()]
    return traders[0] if traders else "opportunistic"


def _extract_focus_promotion_gate(*, focus_trader: str) -> dict[str, Any]:
    payload = _load_json(Path("runtime_data") / "promotion_evidence_last.json")
    gate_key = f"{str(focus_trader).strip()}_held_add_gate"
    gate = payload.get(gate_key) if isinstance(payload, dict) and isinstance(payload.get(gate_key), dict) else {}
    recommendation = payload.get("recommendation") if isinstance(payload, dict) and isinstance(payload.get("recommendation"), dict) else {}
    positive_delta_windows = gate.get("project_compare_positive_delta_windows")
    if positive_delta_windows is None:
        positive_delta_windows = gate.get("project_compare_positive_windows")
    return {
        "report_found": bool(isinstance(payload, dict)),
        "report_path": "runtime_data/promotion_evidence_last.json",
        "generated_at": payload.get("generated_at") if isinstance(payload, dict) else None,
        "gate_key": gate_key,
        "gate_decision": gate.get("gate_decision"),
        "project_compare_status": gate.get("project_compare_status"),
        "project_compare_ready_windows": gate.get("project_compare_ready_windows"),
        "project_compare_positive_delta_windows": positive_delta_windows,
        "project_compare_positive_windows": positive_delta_windows,
        "gate_headline": gate.get("gate_headline"),
        "gate_claim_boundary": gate.get("gate_claim_boundary"),
        "gate_next_focus": gate.get("gate_next_focus"),
        "recommendation_decision": recommendation.get("decision"),
        "recommendation_reason": recommendation.get("reason"),
    }


def _derive_decision_fast_conclusion(*, offline_item: dict[str, Any], promotion_gate: dict[str, Any]) -> tuple[str, str]:
    decision = str(offline_item.get("decision") or "").strip()
    reason = str(offline_item.get("candidate_reason") or "").strip()
    delta = offline_item.get("candidate_minus_equal_weight_total_return")
    gate_decision = str(promotion_gate.get("gate_decision") or "").strip()
    compare_status = str(promotion_gate.get("project_compare_status") or "").strip()
    if decision == "pass":
        if gate_decision == "pass":
            return "continue", "offline_eval已跑赢equal_weight，且promotion gate已通过"
        if gate_decision == "defer" or compare_status:
            return "continue_observe", "offline_eval已给出正向证据，但promotion gate仍在补多窗口样本"
        return "continue_observe", "offline_eval已给出正向证据，可继续推进但仍需更多治理证据"
    if decision == "fail" and reason == "empty_universe":
        return "blocked_by_data", "当前先卡在本地数据覆盖，不宜把缺数据误判成策略无效"
    if decision == "defer":
        try:
            if delta is not None and float(delta) <= 0.0:
                return "pause_for_performance", "当前收益没有跑赢equal_weight，继续重研究性价比不高"
        except (TypeError, ValueError, OverflowError):
            pass
    return "observe_only", "当前证据不足以支持继续加大投入，建议先看轻量读板再决定"


def _build_decision_fast_report(
    *,
    sandbox: Path,
    exp_root: Path,
    final_summary_path: Path,
    inputs_payload: dict[str, Any],
    trader_types: list[str],
    request_preset: str | None,
) -> dict[str, Any]:
    from zservices.trading.trading_plan_generation_service import (
        _load_team_offline_eval_verify_summary,
        _load_team_promotion_verify_summary,
    )

    focus_trader = _resolve_focus_trader(trader_types=trader_types, request_preset=request_preset)
    cfg = SimpleNamespace(
        offline_eval_report_path="runtime_data/trading_plan_offline_eval_last.json",
        offline_eval_horizon=60,
    )
    offline_verify = _load_team_offline_eval_verify_summary(
        cfg=cfg,
        per_trader_diag={str(tt): {} for tt in trader_types},
    )
    offline_by_trader = offline_verify.get("by_trader") if isinstance(offline_verify.get("by_trader"), dict) else {}
    focus_offline = offline_by_trader.get(str(focus_trader)) if isinstance(offline_by_trader.get(str(focus_trader)), dict) else {}
    promotion_verify = _load_team_promotion_verify_summary()
    focus_promotion_gate = _extract_focus_promotion_gate(focus_trader=focus_trader)
    phase25_note = _load_latest_phase25_note(trader_type=focus_trader)
    paper_summary = _load_paper_trading_summary()
    recommendation, recommendation_reason = _derive_decision_fast_conclusion(
        offline_item=focus_offline,
        promotion_gate=focus_promotion_gate,
    )
    business_readout = focus_offline.get("business_readout") if isinstance(focus_offline.get("business_readout"), dict) else {}
    summary_headline = (
        str(focus_promotion_gate.get("gate_headline") or "").strip()
        or str(business_readout.get("headline") or "").strip()
        or str(phase25_note.get("headline") or "").strip()
        or f"{str(focus_trader)} decision_fast 结果"
    )
    summary_note = (
        str(phase25_note.get("note") or "").strip()
        or str(business_readout.get("note") or "").strip()
        or str(focus_promotion_gate.get("gate_claim_boundary") or "").strip()
        or str(recommendation_reason or "").strip()
    )
    next_focus = (
        str(focus_promotion_gate.get("gate_next_focus") or "").strip()
        or str(business_readout.get("next_focus") or "").strip()
        or str(recommendation_reason or "").strip()
    )
    summary = {
        "status": "decision_fast",
        "generated_at": _utc_now_iso(),
        "started_at": _utc_now_iso(),
        "window_start": None,
        "window_end": offline_verify.get("window_end") if isinstance(offline_verify, dict) else None,
        "inputs": dict(inputs_payload),
        "artifacts": {
            "final_summary_path": str(final_summary_path).replace("\\", "/"),
            "offline_eval_report_path": "runtime_data/trading_plan_offline_eval_last.json",
            "promotion_evidence_path": "runtime_data/promotion_evidence_last.json",
            "paper_trading_path": "runtime_data/paper_trading_last.json",
            "phase25_source_path": phase25_note.get("path"),
            "sandbox_root": str(sandbox).replace("\\", "/"),
            "experiment_root": str(exp_root).replace("\\", "/"),
        },
        "results": {
            "summary_headline": summary_headline,
            "summary_note": summary_note,
            "decision": str(recommendation),
            "next_focus": next_focus,
            "promotion_compare": {
                "gate_decision": focus_promotion_gate.get("gate_decision"),
                "project_compare_status": focus_promotion_gate.get("project_compare_status"),
                "project_compare_ready_windows": focus_promotion_gate.get("project_compare_ready_windows"),
                "project_compare_positive_delta_windows": focus_promotion_gate.get("project_compare_positive_delta_windows"),
                "project_compare_positive_windows": focus_promotion_gate.get("project_compare_positive_windows"),
            },
            "decision_fast": {
                "focus_trader": str(focus_trader),
                "recommendation": str(recommendation),
                "recommendation_reason": str(recommendation_reason),
                "offline_eval_verify": {
                    "status": offline_verify.get("status") if isinstance(offline_verify, dict) else "report_missing",
                    "window_end": offline_verify.get("window_end") if isinstance(offline_verify, dict) else None,
                    "business_readout": business_readout if isinstance(business_readout, dict) else None,
                    "evidence_snapshot": focus_offline.get("evidence_snapshot") if isinstance(focus_offline.get("evidence_snapshot"), dict) else None,
                    "decision": focus_offline.get("decision"),
                    "candidate_reason": focus_offline.get("candidate_reason"),
                },
                "promotion_verify": {
                    "status": promotion_verify.get("status") if isinstance(promotion_verify, dict) else "report_missing",
                    "decision": promotion_verify.get("decision") if isinstance(promotion_verify, dict) else None,
                    "reason": promotion_verify.get("reason") if isinstance(promotion_verify, dict) else None,
                    "business_readout": promotion_verify.get("business_readout") if isinstance(promotion_verify, dict) else None,
                },
                "promotion_gate": dict(focus_promotion_gate),
                "paper_trading": dict(paper_summary),
                "phase25_by_trader": dict(phase25_note),
                "note": "这份轻量报告只回答“当前值不值得继续推进”，不替代 full_research 的发布级长窗研究。",
            }
        },
        "facts_only": True,
    }
    _safe_write_json(final_summary_path, summary)
    return summary


def _compare_side_for_metric(delta: float | None, *, better_when: str) -> str:
    try:
        dv = float(delta)
    except (TypeError, ValueError):
        return "unknown"
    if abs(dv) <= 1e-12:
        return "tie"
    if str(better_when) == "lower":
        return "apply" if dv < 0.0 else "off"
    return "apply" if dv > 0.0 else "off"


def _delta_direction(delta: float | None) -> str:
    try:
        dv = float(delta)
    except (TypeError, ValueError):
        return "unknown"
    if abs(dv) <= 1e-12:
        return "flat"
    return "higher" if dv > 0.0 else "lower"


def _orders_signature(orders: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in orders:
        if not isinstance(item, dict):
            continue
        try:
            quantity = int(float(item.get("quantity") or 0))
        except (TypeError, ValueError):
            quantity = 0
        try:
            price = round(float(item.get("price") or 0.0), 6)
        except (TypeError, ValueError):
            price = 0.0
        out.append(
            {
                "symbol": str(item.get("symbol") or ""),
                "action": str(item.get("action") or item.get("side") or item.get("action_type") or ""),
                "quantity": int(quantity),
                "price": float(price),
            }
        )
    return out


def _signals_by_symbol(signals: list[Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in signals:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        if symbol:
            out[symbol] = item
    return out


def _float_or_none(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _max_abs_signal_delta(
    off_signals: dict[str, dict[str, Any]],
    apply_signals: dict[str, dict[str, Any]],
    field: str,
) -> float:
    max_delta = 0.0
    for symbol in set(off_signals) & set(apply_signals):
        off_v = _float_or_none(off_signals[symbol].get(field))
        apply_v = _float_or_none(apply_signals[symbol].get(field))
        if off_v is None or apply_v is None:
            continue
        max_delta = max(max_delta, abs(float(apply_v) - float(off_v)))
    return float(max_delta)


def _summarize_team_gate_order_sensitivity(*, plan_root_off: Path, plan_root_apply: Path) -> dict[str, Any]:
    off_paths = {p.parent.name: p for p in sorted(Path(plan_root_off).glob("*/trading_plan_default.json"))}
    apply_paths = {p.parent.name: p for p in sorted(Path(plan_root_apply).glob("*/trading_plan_default.json"))}
    common_days = sorted(set(off_paths) & set(apply_paths))
    compared_days = 0
    invalid_days = 0
    identical_order_days = 0
    changed_order_days = 0
    total_order_count_delta = 0
    max_team_score_delta = 0.0
    max_target_position_delta = 0.0
    max_local_intent_delta = 0.0
    max_weight_delta = 0.0
    sample_changed_days: list[dict[str, Any]] = []

    for day in common_days:
        off_payload = _load_json(off_paths[day])
        apply_payload = _load_json(apply_paths[day])
        if not isinstance(off_payload, dict) or not isinstance(apply_payload, dict):
            invalid_days += 1
            continue
        compared_days += 1
        off_signals_raw, off_orders_raw, _ = _extract_plan_trade_lists(off_payload)
        apply_signals_raw, apply_orders_raw, _ = _extract_plan_trade_lists(apply_payload)
        off_orders = _orders_signature(off_orders_raw)
        apply_orders = _orders_signature(apply_orders_raw)
        same_orders = off_orders == apply_orders
        if same_orders:
            identical_order_days += 1
        else:
            changed_order_days += 1
            if len(sample_changed_days) < 5:
                sample_changed_days.append(
                    {
                        "day": str(day),
                        "off_orders": off_orders[:8],
                        "apply_orders": apply_orders[:8],
                    }
                )
        total_order_count_delta += int(len(apply_orders) - len(off_orders))

        off_signals = _signals_by_symbol(off_signals_raw)
        apply_signals = _signals_by_symbol(apply_signals_raw)
        max_team_score_delta = max(
            max_team_score_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "team_score"),
        )
        max_target_position_delta = max(
            max_target_position_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "target_position"),
        )
        max_local_intent_delta = max(
            max_local_intent_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "local_intended_target_position_before_position_sizing"),
        )

        off_weights = (((off_payload.get("diagnostics") or {}).get("team_gate") or {}).get("weights_by_trader") or {})
        apply_weights = (((apply_payload.get("diagnostics") or {}).get("team_gate") or {}).get("weights_by_trader") or {})
        if isinstance(off_weights, dict) and isinstance(apply_weights, dict):
            for trader in set(off_weights) | set(apply_weights):
                off_w = _float_or_none(off_weights.get(trader)) or 0.0
                apply_w = _float_or_none(apply_weights.get(trader)) or 0.0
                max_weight_delta = max(max_weight_delta, abs(float(apply_w) - float(off_w)))

    if compared_days <= 0:
        status = "no_comparable_default_plans"
        conclusion = "no_readout"
    elif max_weight_delta > 1e-12 and max_team_score_delta > 1e-12 and changed_order_days <= 0:
        status = "weights_changed_but_orders_identical"
        conclusion = "not_trade_sensitive"
    elif changed_order_days > 0:
        status = "orders_changed"
        conclusion = "trade_sensitive"
    else:
        status = "no_observed_weight_or_order_delta"
        conclusion = "not_observed"

    return {
        "status": status,
        "conclusion": conclusion,
        "plan_root_off": str(Path(plan_root_off)).replace("\\", "/"),
        "plan_root_apply": str(Path(plan_root_apply)).replace("\\", "/"),
        "compared_days": int(compared_days),
        "invalid_days": int(invalid_days),
        "identical_order_days": int(identical_order_days),
        "changed_order_days": int(changed_order_days),
        "orders_identical_all_compared_days": bool(compared_days > 0 and identical_order_days == compared_days),
        "total_order_count_delta": int(total_order_count_delta),
        "max_weight_delta": float(max_weight_delta),
        "max_team_score_delta": float(max_team_score_delta),
        "max_target_position_delta": float(max_target_position_delta),
        "max_local_intent_delta": float(max_local_intent_delta),
        "sample_changed_days": list(sample_changed_days),
        "business_readout": {
            "headline": (
                "Team Gate 权重已改变但订单未改变"
                if status == "weights_changed_but_orders_identical"
                else "Team Gate 权重变化已传导到订单"
                if status == "orders_changed"
                else "Team Gate 订单敏感性证据不足"
            ),
            "note": (
                "这说明本轮收益无差异主要是交易执行层没有吃到权重差异，不宜继续用同一设置长跑证明 apply 价值。"
                if status == "weights_changed_but_orders_identical"
                else "可以继续看收益、回撤、换手和费用是否更好。"
                if status == "orders_changed"
                else "需要先确认默认计划和 policy 是否真实产生差异。"
            ),
        },
        "facts_only": True,
    }


def _build_full_research_compare_readout(*, results: dict[str, Any], compare_required: bool) -> dict[str, Any]:
    diff = results.get("diff") if isinstance(results.get("diff"), dict) else {}
    order_sensitivity = (
        results.get("order_sensitivity")
        if isinstance(results.get("order_sensitivity"), dict)
        else {}
    )
    if not compare_required:
        return {
            "summary_headline": "当前研究档位只跑 apply 单路，暂不提供 off/apply 正式结论",
            "decision": "observe_apply_only",
            "next_focus": "如需判断 Team Gate 是否值得正式启用，改走 compare 型 full_research。",
            "summary_note": "当前结果更适合看能力复核，不适合作为开关晋级证据。",
            "compare_scorecard": {
                "mode": "apply_only",
                "status": "not_requested_for_current_research_profile",
            },
        }

    return_side = _compare_side_for_metric(diff.get("net_total_return_after_cost_delta"), better_when="higher")
    sharpe_side = _compare_side_for_metric(diff.get("sharpe_ratio_delta"), better_when="higher")
    drawdown_side = _compare_side_for_metric(diff.get("max_drawdown_delta"), better_when="higher")
    turnover_side = _compare_side_for_metric(diff.get("turnover_delta"), better_when="lower")
    fees_side = _compare_side_for_metric(diff.get("fees_total_delta"), better_when="lower")
    slippage_side = _compare_side_for_metric(diff.get("slippage_cost_abs_delta"), better_when="lower")
    invested_direction = _delta_direction(diff.get("avg_invested_ratio_delta"))
    target_direction = _delta_direction(diff.get("avg_sum_target_position_delta"))

    core_apply_wins = sum(side == "apply" for side in (return_side, sharpe_side, drawdown_side))
    core_off_wins = sum(side == "off" for side in (return_side, sharpe_side, drawdown_side))
    cost_apply_wins = sum(side == "apply" for side in (turnover_side, fees_side, slippage_side))
    cost_off_wins = sum(side == "off" for side in (turnover_side, fees_side, slippage_side))

    no_trade_sensitivity = str(order_sensitivity.get("conclusion") or "") == "not_trade_sensitive"

    if no_trade_sensitivity:
        decision = "no_trade_sensitive_effect"
        summary_headline = "Team Gate apply 权重变了，但未传导到订单"
        next_focus = "先修权重到目标仓位/订单的传导，或调整研究样本与仓位门槛；修好前不建议继续同设置长窗复跑。"
    elif return_side == "apply" and core_off_wins == 0 and core_apply_wins >= 2 and cost_apply_wins >= 2:
        decision = "prefer_apply"
        summary_headline = "apply 在费后收益、稳健性和成本控制上整体更优"
        next_focus = "若更多窗口仍保持同向，可进入正式启用讨论。"
    elif return_side == "apply" and core_apply_wins >= 2:
        if cost_off_wins >= 2:
            decision = "apply_positive_but_costlier"
            summary_headline = "apply 收益更高，但成本压力也更大"
            next_focus = "优先复核换手、费用和滑点来源，避免把高交易频率误当成真钱优势。"
        else:
            decision = "apply_positive_mixed"
            summary_headline = "apply 收益侧偏强，但风险/成本证据仍偏混合"
            next_focus = "继续补更多窗口和仓位变化证据，确认不是阶段性波动。"
    elif return_side == "off" and core_off_wins >= 2:
        decision = "keep_off"
        summary_headline = "off 当前在赚钱质量上更稳，贸然启用 apply 可能拖累真实收益"
        next_focus = "先排查团队融合权重、换手抬升和滑点来源，再讨论是否重试 apply。"
    elif all(
        side == "tie"
        for side in (return_side, sharpe_side, drawdown_side, turnover_side, fees_side, slippage_side)
    ):
        decision = "no_observed_effect"
        summary_headline = "apply/off 无差异，Team Gate apply 未产生可观测效果"
        next_focus = "优先确认 policy 是否有可用环境权重样本；若 policy 为空，本轮不能证明 apply 价值。"
    else:
        decision = "manual_review"
        summary_headline = "apply/off 对照结果分裂，不能只看单一收益字段下结论"
        next_focus = "优先结合多窗口分布、成本和仓位变化做人审复核。"

    compare_scorecard = {
        "mode": "off_apply_compare",
        "economic_quality": {
            "net_total_return_after_cost": {
                "preferred_side": return_side,
                "better_when": "higher",
                "delta": diff.get("net_total_return_after_cost_delta"),
            },
            "sharpe_ratio": {
                "preferred_side": sharpe_side,
                "better_when": "higher",
                "delta": diff.get("sharpe_ratio_delta"),
            },
            "max_drawdown": {
                "preferred_side": drawdown_side,
                "better_when": "higher",
                "delta": diff.get("max_drawdown_delta"),
            },
        },
        "trading_cost": {
            "turnover": {
                "preferred_side": turnover_side,
                "better_when": "lower",
                "delta": diff.get("turnover_delta"),
            },
            "fees_total": {
                "preferred_side": fees_side,
                "better_when": "lower",
                "delta": diff.get("fees_total_delta"),
            },
            "slippage_cost_abs": {
                "preferred_side": slippage_side,
                "better_when": "lower",
                "delta": diff.get("slippage_cost_abs_delta"),
            },
        },
        "exposure_context": {
            "avg_invested_ratio": {
                "direction": invested_direction,
                "delta": diff.get("avg_invested_ratio_delta"),
                "note": "真实平均仓位变化，只作上下文，不单独判输赢。",
            },
            "avg_sum_target_position": {
                "direction": target_direction,
                "delta": diff.get("avg_sum_target_position_delta"),
                "note": "计划平均总仓位变化，只作上下文，不单独判输赢。",
            },
        },
        "order_sensitivity": dict(order_sensitivity) if order_sensitivity else {
            "status": "not_available",
            "facts_only": True,
        },
    }
    summary_note = (
        f"真实平均仓位 {invested_direction}，计划平均总仓位 {target_direction}；"
        "仓位变化只用于解释收益来源，不单独当成晋级理由。"
    )
    return {
        "summary_headline": summary_headline,
        "decision": decision,
        "next_focus": next_focus,
        "summary_note": summary_note,
        "compare_scorecard": compare_scorecard,
    }


def _extract_plan_trade_lists(payload: dict[str, Any]) -> tuple[list[Any], list[Any], str | None]:
    trading_plan = payload.get("trading_plan") if isinstance(payload.get("trading_plan"), dict) else {}
    raw_signals = payload.get("signals")
    if raw_signals is None:
        raw_signals = trading_plan.get("signals") if isinstance(trading_plan, dict) else None
    raw_orders = trading_plan.get("orders") if isinstance(trading_plan, dict) else None
    if raw_orders is None:
        raw_orders = payload.get("orders")
    if raw_orders is None:
        raw_orders = payload.get("order_recommendations")
    reason = trading_plan.get("reason") if isinstance(trading_plan, dict) else payload.get("reason")
    signals = list(raw_signals) if isinstance(raw_signals, list) else []
    orders = list(raw_orders) if isinstance(raw_orders, list) else []
    return signals, orders, str(reason) if reason is not None else None


def _summarize_default_plan_trade_evidence(plan_root: Path) -> dict[str, Any]:
    plan_paths = sorted(Path(plan_root).glob("*/trading_plan_default.json"))
    days = 0
    days_with_signals = 0
    days_with_orders = 0
    total_signals = 0
    total_orders = 0
    invalid_files = 0
    sample_no_signal_reasons: dict[str, int] = {}

    for path in plan_paths:
        payload = _load_json(path)
        if not isinstance(payload, dict):
            invalid_files += 1
            continue
        days += 1
        signals, orders, reason = _extract_plan_trade_lists(payload)
        signal_count = len(signals)
        order_count = len(orders)
        total_signals += signal_count
        total_orders += order_count
        if signal_count > 0:
            days_with_signals += 1
        if order_count > 0:
            days_with_orders += 1
        if signal_count <= 0 and order_count <= 0 and reason:
            sample_no_signal_reasons[reason] = int(sample_no_signal_reasons.get(reason, 0)) + 1

    return {
        "plan_root": str(Path(plan_root)).replace("\\", "/"),
        "plan_file_count": int(len(plan_paths)),
        "days": int(days),
        "days_with_signals": int(days_with_signals),
        "days_with_orders": int(days_with_orders),
        "total_signals": int(total_signals),
        "total_orders": int(total_orders),
        "invalid_files": int(invalid_files),
        "has_trade_evidence": bool(total_signals > 0 or total_orders > 0),
        "sample_no_signal_reasons": dict(sorted(sample_no_signal_reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:10]),
        "facts_only": True,
    }


def _build_insufficient_trade_evidence_summary(
    *,
    final_summary_path: Path,
    started: str,
    trading_days: list[str],
    inputs_payload: dict[str, Any],
    full_research_profile: object,
    last_offline_last: Path | None,
    last_policy_last: Path | None,
    replay_res: dict[str, Any],
    trader_plan_res: dict[str, Any],
    off_runs: list[dict[str, Any]],
    apply_runs: list[dict[str, Any]],
    plan_trade_evidence: dict[str, Any],
    window_count: int,
    execution_diagnostics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summary = {
        "status": "insufficient_trade_evidence",
        "reason": "default_plans_have_no_signals_or_orders",
        "generated_at": _utc_now_iso(),
        "started_at": started,
        "window_start": str(trading_days[0]) if trading_days else None,
        "window_end": str(trading_days[-1]) if trading_days else None,
        "inputs": dict(inputs_payload),
        "artifacts": {
            "final_summary_path": str(final_summary_path).replace("\\", "/"),
            "offline_eval_last_path": str(last_offline_last).replace("\\", "/") if last_offline_last else None,
            "policy_last_path": str(last_policy_last).replace("\\", "/") if last_policy_last else None,
        },
        "results": {
            "execution_profile": {
                "profile_name": full_research_profile.profile_name,
                "compare_required": bool(full_research_profile.compare_required),
                "multi_window_compare": bool(full_research_profile.multi_window_compare),
                "paper_off_required": bool(full_research_profile.paper_off_required),
                "forced_trader_types": list(full_research_profile.force_trader_types),
                "headline": full_research_profile.headline,
                "note": full_research_profile.note,
            },
            "decision": "blocked_insufficient_trade_evidence",
            "summary_headline": "default 计划没有形成信号或订单，本轮不能作为 apply/off 收益证据",
            "summary_note": "paper replay 已跳过；需要先修复信号/订单生成覆盖率，再比较 Team Gate 权重策略。",
            "next_focus": "优先排查 stock_selection 快照、per-trader 计划和 default/team 融合为何全部 no_signals。",
            "plan_trade_evidence": dict(plan_trade_evidence),
            "execution_diagnostics": dict(execution_diagnostics or {}),
            "diff": {
                "compare_mode": "off_apply_compare" if bool(full_research_profile.compare_required) else "apply_only",
                "status": "blocked_insufficient_trade_evidence",
            },
            "compare_scorecard": {
                "mode": "trade_evidence_guard",
                "status": "insufficient_trade_evidence",
            },
        },
        "progress": {
            "replay_stock_selection_history": dict(replay_res or {}),
            "generate_per_trader_plans": dict(trader_plan_res or {}),
            "generate_default_plans_off_runs": list(off_runs),
            "generate_default_plans_apply_runs": list(apply_runs),
            "window_count": int(window_count),
            "compare_required": bool(full_research_profile.compare_required),
            "plan_trade_evidence": dict(plan_trade_evidence),
            "paper_trading_replay": {
                "status": "skipped",
                "reason": "insufficient_trade_evidence",
                "facts_only": True,
            },
            "facts_only": True,
        },
        "facts_only": True,
    }
    _safe_write_json(final_summary_path, summary)
    return summary


def _build_invalid_policy_evidence_summary(
    *,
    final_summary_path: Path,
    started: str,
    trading_days: list[str],
    inputs_payload: dict[str, Any],
    full_research_profile: object,
    last_offline_last: Path | None,
    last_policy_last: Path | None,
    replay_res: dict[str, Any],
    trader_plan_res: dict[str, Any],
    off_runs: list[dict[str, Any]],
    apply_runs: list[dict[str, Any]],
    policy_viability: dict[str, Any],
    window_count: int,
    execution_diagnostics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reason = str(policy_viability.get("reason") or "market_env_trader_weight_policy_not_usable")
    summary = {
        "status": "invalid_policy_evidence",
        "reason": reason,
        "generated_at": _utc_now_iso(),
        "started_at": started,
        "window_start": str(trading_days[0]) if trading_days else None,
        "window_end": str(trading_days[-1]) if trading_days else None,
        "inputs": dict(inputs_payload),
        "artifacts": {
            "final_summary_path": str(final_summary_path).replace("\\", "/"),
            "offline_eval_last_path": str(last_offline_last).replace("\\", "/") if last_offline_last else None,
            "policy_last_path": str(last_policy_last).replace("\\", "/") if last_policy_last else None,
        },
        "results": {
            "execution_profile": {
                "profile_name": full_research_profile.profile_name,
                "compare_required": bool(full_research_profile.compare_required),
                "multi_window_compare": bool(full_research_profile.multi_window_compare),
                "paper_off_required": bool(full_research_profile.paper_off_required),
                "forced_trader_types": list(full_research_profile.force_trader_types),
                "headline": full_research_profile.headline,
                "note": full_research_profile.note,
            },
            "decision": "blocked_invalid_policy_evidence",
            "summary_headline": "Team Gate policy 没有可用环境权重样本，本轮不能作为 apply/off 收益证据",
            "summary_note": "offline_eval 没有成功样本，policy.by_environment 为空；继续长窗 compare 只会得到 apply 退化为 off 的无差异结果。",
            "next_focus": "优先修复 per-trader offline_eval 的 empty_universe 来源，再重建 policy/default plan/paper replay。",
            "policy_viability": dict(policy_viability),
            "execution_diagnostics": dict(execution_diagnostics or {}),
            "diff": {
                "compare_mode": "off_apply_compare" if bool(full_research_profile.compare_required) else "apply_only",
                "status": "blocked_invalid_policy_evidence",
            },
            "compare_scorecard": {
                "mode": "policy_viability_guard",
                "status": "invalid_policy_evidence",
            },
        },
        "progress": {
            "replay_stock_selection_history": dict(replay_res or {}),
            "generate_per_trader_plans": dict(trader_plan_res or {}),
            "generate_default_plans_off_runs": list(off_runs),
            "generate_default_plans_apply_runs": list(apply_runs),
            "window_count": int(window_count),
            "compare_required": bool(full_research_profile.compare_required),
            "policy_viability": dict(policy_viability),
            "paper_trading_replay": {
                "status": "skipped",
                "reason": "invalid_policy_evidence",
                "facts_only": True,
            },
            "facts_only": True,
        },
        "facts_only": True,
    }
    _safe_write_json(final_summary_path, summary)
    return summary


def generate_team_gate_long_window_compare_report(
    *,
    sandbox_root: str = "temp/team_gate_apply_18m",
    months: int = 18,
    start_date: str | None = None,
    end_date: str | None = None,
    update_every_trading_days: int = 5,
    warmup_trading_days: int = 60,
    trader_types: list[str] | None = None,
    mode: str = "full_research",
    resume: bool = False,
    reuse_existing_artifacts: bool = False,
    stop_after_stage: str | None = None,
    request_id: str | None = None,
    request_source: str | None = None,
    request_purpose: str | None = None,
    request_preset: str | None = None,
) -> dict[str, Any]:
    sandbox_validation = _validate_team_gate_long_window_sandbox_root(sandbox_root)
    if sandbox_validation.get("ok") is not True:
        return {
            "generated_at": _utc_now_iso(),
            "facts_only": True,
            "status": "error",
            "reason": sandbox_validation.get("reason"),
            "error": sandbox_validation,
        }
    sandbox = sandbox_validation["sandbox"]
    sandbox.mkdir(parents=True, exist_ok=True)
    resolved_mode = _normalize_mode(mode)
    raw_traders = list(trader_types or ["stable", "trend", "opportunistic", "explorer"])
    full_research_profile = _build_full_research_execution_profile(
        trader_types=list(raw_traders),
        request_purpose=request_purpose,
        request_preset=request_preset,
    )
    traders = list(full_research_profile.force_trader_types or tuple(raw_traders))
    effective_resume, effective_reuse_existing_artifacts = _effective_full_research_flags(
        mode=resolved_mode,
        resume=bool(resume),
        reuse_existing_artifacts=bool(reuse_existing_artifacts),
    )
    exp_root = sandbox / "runtime_data" / "experiments" / "team_gate_apply_18m"
    progress_dir = exp_root / "progress"
    snapshot_dir = exp_root / "stock_selection_history"
    backups_dir = exp_root / "snapshot_backups"
    plan_root_traders = exp_root / "reports" / "trader_plans_traders"
    plan_root_off = exp_root / "reports" / "trader_plans_off"
    plan_root_apply = exp_root / "reports" / "trader_plans_apply"
    offline_eval_out_dir = exp_root / "runtime_data" / "offline_eval"
    policy_out_dir = exp_root / "runtime_data" / "policy"
    paper_out_dir = exp_root / "runtime_data" / "paper"
    final_summary_path = exp_root / "final_summary.json"
    progress_dir.mkdir(parents=True, exist_ok=True)

    if end_date:
        end_date_resolved = str(end_date)
    else:
        end_date_resolved = _resolve_local_stock_daily_end_date()
    inputs_payload = _build_inputs_payload(
        sandbox=sandbox,
        months=int(months),
        start_date=start_date,
        end_date_resolved=end_date_resolved,
        update_every_trading_days=int(update_every_trading_days),
        warmup_trading_days=int(warmup_trading_days),
        traders=list(traders),
        mode=resolved_mode,
        resume=bool(effective_resume),
        reuse_existing_artifacts=bool(effective_reuse_existing_artifacts),
        stop_after_stage=stop_after_stage,
        request_id=request_id,
        request_source=request_source,
        request_purpose=request_purpose,
        request_preset=request_preset,
    )

    if resolved_mode == "summary_only":
        return _build_summary_only_report(
            exp_root=exp_root,
            final_summary_path=final_summary_path,
            inputs_payload=inputs_payload,
            mode=resolved_mode,
        )
    if resolved_mode == "decision_fast":
        return _build_decision_fast_report(
            sandbox=sandbox,
            exp_root=exp_root,
            final_summary_path=final_summary_path,
            inputs_payload=inputs_payload,
            trader_types=list(traders),
            request_preset=request_preset,
        )
    if bool(effective_resume or effective_reuse_existing_artifacts):
        existing_final = _load_json(final_summary_path)
        existing_mode = ((existing_final.get("inputs") or {}).get("mode") if isinstance(existing_final, dict) and isinstance(existing_final.get("inputs"), dict) else None)
        if isinstance(existing_final, dict) and str(existing_mode or "full_research") == "full_research" and not str(stop_after_stage or "").strip():
            if not isinstance(existing_final.get("inputs"), dict):
                existing_final["inputs"] = {}
            if isinstance(existing_final.get("inputs"), dict):
                existing_final["inputs"].setdefault("mode", "full_research")
                existing_final["inputs"].setdefault("resume", bool(effective_resume))
                existing_final["inputs"].setdefault("reuse_existing_artifacts", bool(effective_reuse_existing_artifacts))
                existing_final["inputs"].setdefault("stop_after_stage", str(stop_after_stage or "").strip() or None)
                for field in ("request_id", "request_source", "request_purpose", "request_preset"):
                    incoming = inputs_payload.get(field)
                    current = existing_final["inputs"].get(field)
                    if incoming is not None and not str(current or "").strip():
                        existing_final["inputs"][field] = incoming
                existing_final["inputs"]["execution_profile"] = {
                    "profile_name": full_research_profile.profile_name,
                    "compare_required": bool(full_research_profile.compare_required),
                    "multi_window_compare": bool(full_research_profile.multi_window_compare),
                    "paper_off_required": bool(full_research_profile.paper_off_required),
                    "forced_trader_types": list(full_research_profile.force_trader_types),
                    "acceptance_profile": full_research_profile.acceptance_profile,
                }
            _safe_write_json(final_summary_path, existing_final)
            return existing_final

    end_d = _parse_ymd(end_date_resolved)
    start_date_text = str(start_date or "").strip()
    if start_date_text:
        trading_days = _ensure_trading_days(start_date=start_date_text[:10], end_date=end_date_resolved)
    else:
        start_guess = end_d - timedelta(days=int(max(30, int(months) * 35)))
        trading_days = _ensure_trading_days(start_date=_ymd(start_guess), end_date=end_date_resolved)
        approx_days = max(1, int(months) * 21)
        trading_days = trading_days[-approx_days:] if len(trading_days) > approx_days else list(trading_days)
    if not trading_days:
        raise RuntimeError("no_trading_days_in_window")

    horizons = [5, 20, 60]
    horizon_days = int(min(max(len(trading_days), 1), 260))

    started = _utc_now_iso()
    run_started_monotonic = time.perf_counter()
    stage_timings: dict[str, float] = {}
    stage_started_monotonic = time.perf_counter()
    replay_progress_path = progress_dir / "01_replay_stock_selection_history.json"
    replay_stage_fingerprint = _fingerprint_payload(
        {
            "stage": "replay_stock_selection_history",
            "trading_days": list(trading_days),
            "trader_types": list(traders),
            "snapshot_out_dir": str(snapshot_dir).replace("\\", "/"),
        }
    )
    replay_cached = None
    if bool(effective_resume or effective_reuse_existing_artifacts):
        replay_cached = _is_stage_progress_reusable(
            replay_progress_path,
            stage="replay_stock_selection_history",
            stage_input_fingerprint=replay_stage_fingerprint,
        )
        if replay_cached and _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json") < int(len(trading_days)):
            replay_cached = None
    if replay_cached:
        replay_res = dict(replay_cached.get("result") or {})
        replay_res["reused_from_progress"] = True
    else:
        missing_snapshot_days = _collect_missing_snapshot_days(snapshot_dir=snapshot_dir, trading_days=list(trading_days))
        if bool(effective_resume or effective_reuse_existing_artifacts) and not missing_snapshot_days:
            replay_res = {
                "status": "ok",
                "trading_days": {"count": int(len(trading_days))},
                "reused_from_existing_snapshots": True,
                "missing_days_requested": 0,
                "existing_days_reused": int(len(trading_days)),
                "facts_only": True,
            }
            _write_stage_progress(
                replay_progress_path,
                stage="replay_stock_selection_history",
                result=replay_res,
                stage_input_fingerprint=replay_stage_fingerprint,
                artifact_summary={
                    "snapshot_count": _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json"),
                    "snapshot_out_dir": str(snapshot_dir).replace("\\", "/"),
                },
            )
        else:
            replay_res = _replay_stock_selection_history_for_days(
                trading_days=list(missing_snapshot_days or trading_days),
                trader_types=list(traders),
                snapshot_out_dir=snapshot_dir,
                overwrite=not bool(effective_resume or effective_reuse_existing_artifacts),
                progress_path=replay_progress_path,
                stage_input_fingerprint=replay_stage_fingerprint,
            )
            if bool(missing_snapshot_days):
                replay_res["missing_days_requested"] = int(len(missing_snapshot_days))
                replay_res["existing_days_reused"] = int(len(trading_days) - len(missing_snapshot_days))
    stage_timings["replay_stock_selection_history_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    if str(stop_after_stage or "").strip() == "replay_stock_selection_history":
        return _build_summary_only_report(
            exp_root=exp_root,
            final_summary_path=final_summary_path,
            inputs_payload=inputs_payload,
            mode="summary_only",
        )
    stage_started_monotonic = time.perf_counter()
    migrate_progress_path = progress_dir / "02_migrate_snapshots_to_v2.json"
    migrate_stage_fingerprint = _fingerprint_payload(
        {
            "stage": "migrate_snapshots_to_v2",
            "snapshot_count": _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json"),
            "snapshot_root": str(snapshot_dir).replace("\\", "/"),
        }
    )
    migrate_cached = None
    migration_inspection = _inspect_snapshot_migration_status(snapshot_dir)
    if bool(effective_resume or effective_reuse_existing_artifacts):
        migrate_cached = _is_stage_progress_reusable(
            migrate_progress_path,
            stage="migrate_snapshots_to_v2",
            stage_input_fingerprint=migrate_stage_fingerprint,
        )
        if migrate_cached and migration_inspection.get("all_v2") is not True and _count_existing_paths(backups_dir, "*.json") < _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json"):
            migrate_cached = None
    if migrate_cached:
        pass
    elif migration_inspection.get("all_v2") is True:
        _write_stage_progress(
            migrate_progress_path,
            stage="migrate_snapshots_to_v2",
            result={
                "status": "ok",
                "reason": "snapshots_already_v2",
                "scanned_files": migration_inspection.get("scanned_files"),
                "needs_migration_files": 0,
                "invalid_files": migration_inspection.get("invalid_files"),
                "facts_only": True,
            },
            stage_input_fingerprint=migrate_stage_fingerprint,
            artifact_summary={
                "snapshot_count": _count_existing_paths(snapshot_dir, "*_stock_selection_by_trader.json"),
                "backup_count": _count_existing_paths(backups_dir, "*.json"),
            },
        )
    else:
        _migrate_snapshots_to_v2(
            snapshot_root=snapshot_dir,
            backup_dir=backups_dir,
            progress_path=migrate_progress_path,
            stage_input_fingerprint=migrate_stage_fingerprint,
        )
    stage_timings["migrate_snapshots_to_v2_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    if str(stop_after_stage or "").strip() == "migrate_snapshots_to_v2":
        return _build_summary_only_report(
            exp_root=exp_root,
            final_summary_path=final_summary_path,
            inputs_payload=inputs_payload,
            mode="summary_only",
        )
    stage_started_monotonic = time.perf_counter()
    trader_plan_progress_path = progress_dir / "03_generate_per_trader_plans.json"
    trader_plan_stage_fingerprint = _fingerprint_payload(
        {
            "stage": "generate_per_trader_plans",
            "trading_days": list(trading_days),
            "trader_types": list(traders),
            "request_preset": str(request_preset or "").strip() or None,
            "plan_root": str(plan_root_traders).replace("\\", "/"),
        }
    )
    trader_plan_cached = None
    expected_plan_count = int(len(trading_days) * (len(traders) + _expected_extra_experiment_traders(trader_types=list(traders), request_preset=request_preset)))
    if bool(effective_resume or effective_reuse_existing_artifacts):
        trader_plan_cached = _is_stage_progress_reusable(
            trader_plan_progress_path,
            stage="generate_per_trader_plans",
            stage_input_fingerprint=trader_plan_stage_fingerprint,
        )
        if trader_plan_cached and _count_existing_paths(plan_root_traders, "*/*trading_plan_*.json") < expected_plan_count:
            trader_plan_cached = None
    if trader_plan_cached:
        trader_plan_res = dict(trader_plan_cached.get("result") or {})
        trader_plan_res["reused_from_progress"] = True
    else:
        trader_plan_res = _generate_per_trader_plans(
            trading_days=list(trading_days),
            trader_types=list(traders),
            snapshot_dir=snapshot_dir,
            plan_root=plan_root_traders,
            overwrite=not bool(effective_resume or effective_reuse_existing_artifacts),
            progress_path=trader_plan_progress_path,
            request_preset=request_preset,
            stage_input_fingerprint=trader_plan_stage_fingerprint,
        )
    stage_timings["generate_per_trader_plans_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    if str(stop_after_stage or "").strip() == "generate_per_trader_plans":
        return _build_summary_only_report(
            exp_root=exp_root,
            final_summary_path=final_summary_path,
            inputs_payload=inputs_payload,
            mode="summary_only",
        )

    idxs = sorted(_make_update_indices(n_days=len(trading_days), sched=UpdateSchedule(update_every_trading_days=int(update_every_trading_days), warmup_trading_days=int(warmup_trading_days))))
    if not idxs:
        idxs = [max(0, len(trading_days) - 1)]
    if not full_research_profile.multi_window_compare:
        idxs = [max(0, len(trading_days) - 1)]

    last_offline_last: Path | None = None
    last_policy_last: Path | None = None
    off_runs: list[dict[str, Any]] = []
    apply_runs: list[dict[str, Any]] = []
    policy_viability_last: dict[str, Any] | None = None
    invalid_policy_windows: list[dict[str, Any]] = []

    prev_idx = 0
    windows_progress_path = progress_dir / "04_window_loop_progress.json"
    stage_started_monotonic = time.perf_counter()
    for idx_u in idxs:
        window_end = str(trading_days[int(idx_u)])
        _write_loop_progress(
            windows_progress_path,
            stage="window_loop",
            profile=full_research_profile,
            completed=int(len(off_runs) if full_research_profile.compare_required else len(apply_runs)),
            total=int(len(idxs)),
            current_item=str(window_end),
            extra={"compare_required": bool(full_research_profile.compare_required)},
        )
        offline_policy_progress_path = progress_dir / f"04_generate_offline_eval_and_policy_{window_end}.json"
        offline_policy_stage_fingerprint = _fingerprint_payload(
            {
                "stage": "generate_offline_eval_and_policy",
                "window_end": str(window_end),
                "trader_types": list(traders),
                "horizons": list(horizons),
                "plan_root_traders": str(plan_root_traders).replace("\\", "/"),
            }
        )
        offline_policy_cached = None
        if bool(effective_resume or effective_reuse_existing_artifacts):
            offline_policy_cached = _is_stage_progress_reusable(
                offline_policy_progress_path,
                stage="generate_offline_eval_and_policy",
                stage_input_fingerprint=offline_policy_stage_fingerprint,
            )
        if offline_policy_cached:
            artifact_summary = offline_policy_cached.get("artifact_summary") if isinstance(offline_policy_cached.get("artifact_summary"), dict) else {}
            offline_last_candidate = Path(str(artifact_summary.get("offline_last_path") or ""))
            policy_last_candidate = Path(str(artifact_summary.get("policy_last_path") or ""))
            if offline_last_candidate.exists() and policy_last_candidate.exists():
                offline_last, policy_last = offline_last_candidate, policy_last_candidate
            else:
                offline_last, policy_last = _generate_offline_eval_and_policy(
                    plan_root_traders=plan_root_traders,
                    window_end=window_end,
                    trader_types=list(traders),
                    horizons=list(horizons),
                    offline_eval_out_dir=offline_eval_out_dir,
                    policy_out_dir=policy_out_dir,
                    progress_path=offline_policy_progress_path,
                    stage_input_fingerprint=offline_policy_stage_fingerprint,
                )
        else:
            offline_last, policy_last = _generate_offline_eval_and_policy(
                plan_root_traders=plan_root_traders,
                window_end=window_end,
                trader_types=list(traders),
                horizons=list(horizons),
                offline_eval_out_dir=offline_eval_out_dir,
                policy_out_dir=policy_out_dir,
                progress_path=offline_policy_progress_path,
                    stage_input_fingerprint=offline_policy_stage_fingerprint,
                )
        last_offline_last = offline_last
        last_policy_last = policy_last
        offline_eval_payload = _load_json(offline_last)
        policy_payload = _load_json(policy_last)
        policy_viability_last = _build_policy_viability_diagnostics(
            offline_eval_report=offline_eval_payload,
            policy_report=policy_payload,
            window_end=str(window_end),
        )
        if bool(full_research_profile.compare_required) and str(policy_viability_last.get("status") or "") == "blocked":
            invalid_policy_windows.append(
                {
                    "window_end": str(window_end),
                    "idx": int(idx_u),
                    "reason": policy_viability_last.get("reason"),
                    "policy_viability": dict(policy_viability_last),
                }
            )
            continue
        end_exclusive = min(int(idx_u) + 1, len(trading_days))
        if full_research_profile.compare_required:
            off_runs.append(
                _generate_default_plans_for_days(
                    trading_days=list(trading_days),
                    start_idx=int(prev_idx),
                    end_idx_exclusive=int(end_exclusive),
                    snapshot_dir=snapshot_dir,
                    plan_root_out=plan_root_off,
                    mode="off",
                    offline_eval_last_path=offline_last,
                    policy_last_path=policy_last,
                    progress_path=progress_dir / f"04_generate_default_plans_off_{window_end}.json",
                )
            )
        apply_runs.append(
            _generate_default_plans_for_days(
                trading_days=list(trading_days),
                start_idx=int(prev_idx),
                end_idx_exclusive=int(end_exclusive),
                snapshot_dir=snapshot_dir,
                plan_root_out=plan_root_apply,
                mode="apply",
                offline_eval_last_path=offline_last,
                policy_last_path=policy_last,
                progress_path=progress_dir / f"05_generate_default_plans_apply_{window_end}.json",
            )
        )
        prev_idx = end_exclusive
    if bool(full_research_profile.compare_required) and not off_runs and invalid_policy_windows:
        stage_timings["window_loop_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
        last_invalid = invalid_policy_windows[-1]
        return _build_invalid_policy_evidence_summary(
            final_summary_path=final_summary_path,
            started=started,
            trading_days=list(trading_days),
            inputs_payload=inputs_payload,
            full_research_profile=full_research_profile,
            last_offline_last=last_offline_last,
            last_policy_last=last_policy_last,
            replay_res=dict(replay_res or {}),
            trader_plan_res=dict(trader_plan_res or {}),
            off_runs=list(off_runs),
            apply_runs=list(apply_runs),
            policy_viability=dict(last_invalid.get("policy_viability") or policy_viability_last or {}),
            window_count=int(len(idxs)),
            execution_diagnostics={
                "stage_timings": dict(stage_timings),
                "invalid_policy_windows": list(invalid_policy_windows),
                "total_elapsed_seconds": round(time.perf_counter() - run_started_monotonic, 6),
                "facts_only": True,
            },
        )
    stage_timings["window_loop_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)

    stage_started_monotonic = time.perf_counter()
    plan_trade_evidence = {
        "off": _summarize_default_plan_trade_evidence(plan_root_off) if bool(full_research_profile.paper_off_required) else {
            "plan_root": str(plan_root_off).replace("\\", "/"),
            "status": "skipped_compare_not_requested",
            "has_trade_evidence": False,
            "facts_only": True,
        },
        "apply": _summarize_default_plan_trade_evidence(plan_root_apply),
        "facts_only": True,
    }
    order_sensitivity = (
        _summarize_team_gate_order_sensitivity(plan_root_off=plan_root_off, plan_root_apply=plan_root_apply)
        if bool(full_research_profile.compare_required)
        else {
            "status": "skipped_compare_not_requested",
            "facts_only": True,
        }
    )
    stage_timings["plan_trade_evidence_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    evidence_targets = [plan_trade_evidence["apply"]]
    if bool(full_research_profile.paper_off_required):
        evidence_targets.append(plan_trade_evidence["off"])
    if not any(bool((item or {}).get("has_trade_evidence")) for item in evidence_targets if isinstance(item, dict)):
        return _build_insufficient_trade_evidence_summary(
            final_summary_path=final_summary_path,
            started=started,
            trading_days=list(trading_days),
            inputs_payload=inputs_payload,
            full_research_profile=full_research_profile,
            last_offline_last=last_offline_last,
            last_policy_last=last_policy_last,
            replay_res=dict(replay_res or {}),
            trader_plan_res=dict(trader_plan_res or {}),
            off_runs=list(off_runs),
            apply_runs=list(apply_runs),
            plan_trade_evidence=plan_trade_evidence,
            window_count=int(len(idxs)),
            execution_diagnostics={
                "stage_timings": dict(stage_timings),
                "total_elapsed_seconds": round(time.perf_counter() - run_started_monotonic, 6),
                "facts_only": True,
            },
        )

    out_off = paper_out_dir / "paper_off.json"
    out_apply = paper_out_dir / "paper_apply.json"
    paper_out_dir.mkdir(parents=True, exist_ok=True)
    paper_off_progress_path = progress_dir / "06_paper_trading_replay_off.json"
    paper_off_stage_fingerprint = _fingerprint_payload(
        {
            "stage": "paper_trading_replay",
            "mode": "off",
            "plan_root": str(plan_root_off).replace("\\", "/"),
            "window_end": str(end_date_resolved),
            "horizon_trading_days": int(horizon_days),
        }
    )
    paper_off_cached = None
    if bool(effective_resume or effective_reuse_existing_artifacts):
        paper_off_cached = _is_stage_progress_reusable(
            paper_off_progress_path,
            stage="paper_trading_replay",
            stage_input_fingerprint=paper_off_stage_fingerprint,
        )
    if not full_research_profile.paper_off_required:
        stage_started_monotonic = time.perf_counter()
        rep_off = _build_skipped_report(status="skipped_compare_not_requested", reason="current_full_research_profile_is_apply_only")
        _write_stage_progress(
            paper_off_progress_path,
            stage="paper_trading_replay",
            result={"status": "skipped_compare_not_requested", "facts_only": True},
            stage_input_fingerprint=paper_off_stage_fingerprint,
            artifact_summary={"out_path": str(out_off).replace("\\", "/")},
        )
        stage_timings["paper_trading_replay_off_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    elif paper_off_cached and out_off.exists():
        stage_started_monotonic = time.perf_counter()
        rep_off = _load_json(out_off) or {"status": "error", "reason": "paper_off_cached_output_invalid"}
        stage_timings["paper_trading_replay_off_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    else:
        stage_started_monotonic = time.perf_counter()
        rep_off = _paper_trading_replay(
            plan_root=plan_root_off,
            window_end=end_date_resolved,
            horizon_trading_days=horizon_days,
            out_path=out_off,
            progress_path=paper_off_progress_path,
            stage_input_fingerprint=paper_off_stage_fingerprint,
        )
        stage_timings["paper_trading_replay_off_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)

    paper_apply_progress_path = progress_dir / "07_paper_trading_replay_apply.json"
    paper_apply_stage_fingerprint = _fingerprint_payload(
        {
            "stage": "paper_trading_replay",
            "mode": "apply",
            "plan_root": str(plan_root_apply).replace("\\", "/"),
            "window_end": str(end_date_resolved),
            "horizon_trading_days": int(horizon_days),
        }
    )
    paper_apply_cached = None
    if bool(effective_resume or effective_reuse_existing_artifacts):
        paper_apply_cached = _is_stage_progress_reusable(
            paper_apply_progress_path,
            stage="paper_trading_replay",
            stage_input_fingerprint=paper_apply_stage_fingerprint,
        )
    if paper_apply_cached and out_apply.exists():
        stage_started_monotonic = time.perf_counter()
        rep_apply = _load_json(out_apply) or {"status": "error", "reason": "paper_apply_cached_output_invalid"}
        stage_timings["paper_trading_replay_apply_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)
    else:
        stage_started_monotonic = time.perf_counter()
        rep_apply = _paper_trading_replay(
            plan_root=plan_root_apply,
            window_end=end_date_resolved,
            horizon_trading_days=horizon_days,
            out_path=out_apply,
            progress_path=paper_apply_progress_path,
            stage_input_fingerprint=paper_apply_stage_fingerprint,
        )
        stage_timings["paper_trading_replay_apply_seconds"] = round(time.perf_counter() - stage_started_monotonic, 6)

    def _extract_metric(report: dict[str, Any], *path_keys: str, default: float | None = None) -> float | None:
        cur: Any = report
        for k in path_keys:
            if not isinstance(cur, dict):
                return default
            cur = cur.get(k)
        try:
            return float(cur)
        except (TypeError, ValueError):
            return default

    def _extract_paper_replay_summary(report: dict[str, Any]) -> dict[str, Any]:
        total_return = _extract_metric(report, "result", "metrics_basic", "total_return")
        return {
            "status": str(report.get("status") or ""),
            "reason": report.get("reason") if isinstance(report, dict) else None,
            "final_value": _extract_metric(report, "result", "metrics_basic", "final_value"),
            "total_return": total_return,
            "net_total_return_after_cost": total_return,
            "sharpe_ratio": _extract_metric(report, "result", "metrics_basic", "sharpe_ratio"),
            "max_drawdown": _extract_metric(report, "result", "metrics_basic", "max_drawdown"),
            "trade_count": _extract_metric(report, "result", "metrics_basic", "trade_count"),
            "turnover": _extract_metric(report, "result", "execution_diagnostics", "cost", "turnover"),
            "fees_total": _extract_metric(report, "result", "execution_diagnostics", "cost", "fees_total"),
            "slippage_cost_abs": _extract_metric(
                report,
                "result",
                "execution_diagnostics",
                "cost",
                "slippage_cost_abs",
            ),
            "avg_invested_ratio": _extract_metric(
                report,
                "result",
                "execution_diagnostics",
                "cash_utilization",
                "avg_invested_ratio",
            ),
            "avg_sum_target_position": _extract_metric(
                report,
                "result",
                "execution_diagnostics",
                "signals_window",
                "avg_sum_target_position",
            ),
        }

    off_summary = _extract_paper_replay_summary(rep_off)
    apply_summary = _extract_paper_replay_summary(rep_apply)

    summary = {
        "status": "ok",
        "generated_at": _utc_now_iso(),
        "started_at": started,
        "window_start": str(trading_days[0]),
        "window_end": str(trading_days[-1]),
        "inputs": dict(inputs_payload),
        "artifacts": {
            "final_summary_path": str(final_summary_path).replace("\\", "/"),
            "paper_off_path": str(out_off).replace("\\", "/"),
            "paper_apply_path": str(out_apply).replace("\\", "/"),
            "offline_eval_last_path": str(last_offline_last).replace("\\", "/") if last_offline_last else None,
            "policy_last_path": str(last_policy_last).replace("\\", "/") if last_policy_last else None,
        },
        "results": {
            "execution_profile": {
                "profile_name": full_research_profile.profile_name,
                "compare_required": bool(full_research_profile.compare_required),
                "multi_window_compare": bool(full_research_profile.multi_window_compare),
                "paper_off_required": bool(full_research_profile.paper_off_required),
                "forced_trader_types": list(full_research_profile.force_trader_types),
                "headline": full_research_profile.headline,
                "note": full_research_profile.note,
            },
            "acceptance_focus": _build_acceptance_focus(full_research_profile),
            "off": dict(off_summary),
            "apply": dict(apply_summary),
            "execution_diagnostics": {
                "stage_timings": dict(stage_timings),
                "policy_viability": dict(policy_viability_last or {}),
                "invalid_policy_windows": list(invalid_policy_windows),
                "total_elapsed_seconds": round(time.perf_counter() - run_started_monotonic, 6),
                "facts_only": True,
            },
        },
        "progress": {
            "replay_stock_selection_history": dict(replay_res or {}),
            "generate_per_trader_plans": dict(trader_plan_res or {}),
            "generate_default_plans_off_runs": list(off_runs),
            "generate_default_plans_apply_runs": list(apply_runs),
            "window_count": int(len(idxs)),
            "compare_required": bool(full_research_profile.compare_required),
            "plan_trade_evidence": dict(plan_trade_evidence),
            "order_sensitivity": dict(order_sensitivity),
            "policy_viability": dict(policy_viability_last or {}),
            "invalid_policy_windows": list(invalid_policy_windows),
            "facts_only": True,
        },
        "usage_contract": _compare_usage_contract(compare_name="team_gate_long_window_compare"),
        "facts_only": True,
    }
    if full_research_profile.compare_required:
        summary["results"]["diff"] = {
            "compare_mode": "off_apply_compare",
            "final_value_delta": float((summary["results"]["apply"]["final_value"] or 0.0) - (summary["results"]["off"]["final_value"] or 0.0)),
            "total_return_delta": float((summary["results"]["apply"]["total_return"] or 0.0) - (summary["results"]["off"]["total_return"] or 0.0)),
            "net_total_return_after_cost_delta": float(
                (summary["results"]["apply"]["net_total_return_after_cost"] or 0.0)
                - (summary["results"]["off"]["net_total_return_after_cost"] or 0.0)
            ),
            "sharpe_ratio_delta": float((summary["results"]["apply"]["sharpe_ratio"] or 0.0) - (summary["results"]["off"]["sharpe_ratio"] or 0.0)),
            "max_drawdown_delta": float((summary["results"]["apply"]["max_drawdown"] or 0.0) - (summary["results"]["off"]["max_drawdown"] or 0.0)),
            "trade_count_delta": float((summary["results"]["apply"]["trade_count"] or 0.0) - (summary["results"]["off"]["trade_count"] or 0.0)),
            "turnover_delta": float((summary["results"]["apply"]["turnover"] or 0.0) - (summary["results"]["off"]["turnover"] or 0.0)),
            "fees_total_delta": float((summary["results"]["apply"]["fees_total"] or 0.0) - (summary["results"]["off"]["fees_total"] or 0.0)),
            "slippage_cost_abs_delta": float(
                (summary["results"]["apply"]["slippage_cost_abs"] or 0.0)
                - (summary["results"]["off"]["slippage_cost_abs"] or 0.0)
            ),
            "avg_invested_ratio_delta": float(
                (summary["results"]["apply"]["avg_invested_ratio"] or 0.0)
                - (summary["results"]["off"]["avg_invested_ratio"] or 0.0)
            ),
            "avg_sum_target_position_delta": float(
                (summary["results"]["apply"]["avg_sum_target_position"] or 0.0)
                - (summary["results"]["off"]["avg_sum_target_position"] or 0.0)
            ),
        }
        summary["results"]["order_sensitivity"] = dict(order_sensitivity)
    else:
        summary["results"]["diff"] = {
            "compare_mode": "apply_only",
            "status": "not_requested_for_current_research_profile",
            "final_value_delta": None,
            "total_return_delta": None,
            "net_total_return_after_cost_delta": None,
            "sharpe_ratio_delta": None,
            "max_drawdown_delta": None,
            "trade_count_delta": None,
            "turnover_delta": None,
            "fees_total_delta": None,
            "slippage_cost_abs_delta": None,
            "avg_invested_ratio_delta": None,
            "avg_sum_target_position_delta": None,
        }
        summary["results"]["order_sensitivity"] = dict(order_sensitivity)
    compare_readout = _build_full_research_compare_readout(
        results=summary["results"],
        compare_required=bool(full_research_profile.compare_required),
    )
    summary["results"]["summary_headline"] = compare_readout.get("summary_headline")
    summary["results"]["summary_note"] = compare_readout.get("summary_note")
    summary["results"]["decision"] = compare_readout.get("decision")
    summary["results"]["next_focus"] = compare_readout.get("next_focus")
    summary["results"]["compare_scorecard"] = compare_readout.get("compare_scorecard")
    _safe_write_json(final_summary_path, summary)
    return summary


@dataclass(frozen=True)
class UpdateSchedule:
    update_every_trading_days: int
    warmup_trading_days: int


def _make_update_indices(*, n_days: int, sched: UpdateSchedule) -> set[int]:
    out: set[int] = set()
    step = max(1, int(sched.update_every_trading_days))
    warm = max(0, int(sched.warmup_trading_days))
    # update at warm, warm+step, ... ; each update uses evidence up to day-1 (no lookahead)
    i = warm
    while i < int(n_days):
        out.add(int(i))
        i += step
    return out


def _generate_offline_eval_and_policy(
    *,
    plan_root_traders: Path,
    window_end: str,
    trader_types: list[str],
    horizons: list[int],
    offline_eval_out_dir: Path,
    policy_out_dir: Path,
    progress_path: Path | None = None,
    stage_input_fingerprint: str | None = None,
) -> tuple[Path, Path]:
    """Generate offline_eval_last + market_env_policy_last for this window_end (no lookahead, local-only)."""
    from zservices.trading.market_env_trader_weight_calibration_service import (
        generate_market_env_trader_weight_policy_report,
    )
    from zservices.trading.trading_plan_offline_evaluation_service import (
        generate_trading_plan_offline_evaluation_report,
    )

    offline_eval_out_dir.mkdir(parents=True, exist_ok=True)
    policy_out_dir.mkdir(parents=True, exist_ok=True)

    # 1) offline_eval (write=False; we write to our sandbox paths explicitly)
    rep = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_traders).replace("\\\\", "/"),
        window_end=str(window_end),
        trader_types=list(trader_types),
        horizons=list(horizons),
        retention_days=9999,
        write=False,
        write_last=False,
        write_history=False,
        cleanup_history=False,
        evidence_mode="backfill",
    )
    offline_last = offline_eval_out_dir / "trading_plan_offline_eval_last.json"
    hist_dir = offline_eval_out_dir / "trading_plan_offline_eval_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(rep.get("run_id") or "unknown")
    hist_path = hist_dir / f"{window_end}_{run_id}_trading_plan_offline_eval.json"
    _safe_write_json(offline_last, rep if isinstance(rep, dict) else {"status": "error", "reason": "invalid_report"})
    _safe_write_json(hist_path, rep if isinstance(rep, dict) else {"status": "error", "reason": "invalid_report"})

    # 2) market_env policy from offline_eval_history_dir (only includes what we generated so far)
    pol = generate_market_env_trader_weight_policy_report(
        offline_eval_history_dir=str(hist_dir).replace("\\\\", "/"),
        trader_types=list(trader_types),
        horizons=list(horizons),
        retention_days=540,
        write=False,
    )
    policy_last = policy_out_dir / "market_env_trader_weight_policy_last.json"
    p_hist_dir = policy_out_dir / "market_env_trader_weight_policy_history"
    p_hist_dir.mkdir(parents=True, exist_ok=True)
    p_run_id = str(pol.get("run_id") or "unknown")
    p_hist_path = p_hist_dir / f"{window_end}_{p_run_id}_market_env_trader_weight_policy.json"
    _safe_write_json(policy_last, pol if isinstance(pol, dict) else {"status": "error", "reason": "invalid_policy"})
    _safe_write_json(p_hist_path, pol if isinstance(pol, dict) else {"status": "error", "reason": "invalid_policy"})
    policy_viability = _build_policy_viability_diagnostics(
        offline_eval_report=rep if isinstance(rep, dict) else None,
        policy_report=pol if isinstance(pol, dict) else None,
        window_end=str(window_end),
    )

    if progress_path is not None:
        _write_stage_progress(
            progress_path,
            stage="generate_offline_eval_and_policy",
            result={
                "window_end": str(window_end),
                "offline_eval_run_id": str(run_id),
                "policy_run_id": str(p_run_id),
                "policy_viability": dict(policy_viability),
                "facts_only": True,
            },
            stage_input_fingerprint=stage_input_fingerprint,
            artifact_summary={
                "offline_last_path": str(offline_last).replace("\\", "/"),
                "offline_hist_path": str(hist_path).replace("\\", "/"),
                "policy_last_path": str(policy_last).replace("\\", "/"),
                "policy_hist_path": str(p_hist_path).replace("\\", "/"),
            },
        )

    return offline_last, policy_last


def _generate_default_plans_for_days(
    *,
    trading_days: list[str],
    start_idx: int,
    end_idx_exclusive: int,
    snapshot_dir: Path,
    plan_root_out: Path,
    mode: str,
    offline_eval_last_path: Path,
    policy_last_path: Path,
    progress_path: Path,
    account_snapshot_root: Path | None = None,
) -> dict[str, Any]:
    from zservices.trading.production_aligned_replay_service import (
        _build_historical_account_config_for_replay_day,
    )
    from zservices.trading.trading_plan_generation_service import (
        _build_trading_plan_generation_config_with_overrides,
        generate_trading_plan_for_date,
    )

    started = _utc_now_iso()
    counts = {"days": 0, "written": 0, "skipped": 0, "errors": 0}
    errors: list[dict[str, Any]] = []

    cfg = _build_trading_plan_generation_config_with_overrides(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_eval_last_path).replace("\\\\", "/"),
        offline_eval_horizon=60,
        # Research compare must measure the sandbox offline_eval/policy produced in this run.
        # Keep this scoped here: formal plan generation still uses SSOT/default gates.
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=9999,
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_mode=str(mode),
        market_env_weight_policy_path=str(policy_last_path).replace("\\\\", "/"),
        arbitration_weights_last_path_override=str(plan_root_out / "runtime_data" / "trading_plan_arbitration_weights_last.json").replace("\\\\", "/"),
        arbitration_weights_history_dir_override=str(plan_root_out / "runtime_data" / "trading_plan_arbitration_weights_history").replace("\\\\", "/"),
    )

    for i in range(int(start_idx), int(end_idx_exclusive)):
        d = str(trading_days[i])
        counts["days"] = int(counts["days"]) + 1
        out_dir = _plan_dir(plan_root_out, day=d)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = _plan_path(plan_root_out, day=d, trader_type="default")
        if out_path.exists():
            counts["skipped"] = int(counts["skipped"]) + 1
            continue

        snap = _snapshot_path(snapshot_dir, day=d)
        if not snap.exists():
            counts["errors"] = int(counts["errors"]) + 1
            errors.append({"as_of_date": d, "error": "missing_snapshot"})
            continue

        try:
            plan_inputs = {
                "default": {
                    "candidate_pool": {
                        "stock_selection_snapshot_paths": {"runtime_history": str(snap).replace("\\\\", "/")}
                    }
                }
            }
            account_config = _build_historical_account_config_for_replay_day(
                as_of_date=str(d),
                account_snapshot_root=account_snapshot_root,
            )
            generate_trading_plan_for_date(
                as_of_date=str(d),
                trader_types=None,
                account_config=account_config,
                output_dir=str(out_dir).replace("\\\\", "/"),
                plan_inputs=plan_inputs,
                config=cfg,
                prefer_governed_output=False,
            )
            if out_path.exists():
                counts["written"] = int(counts["written"]) + 1
            else:
                counts["errors"] = int(counts["errors"]) + 1
                errors.append({"as_of_date": d, "error": "default_plan_not_written"})
        except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
            counts["errors"] = int(counts["errors"]) + 1
            errors.append({"as_of_date": d, "error": f"exception:{exc!s}"})

    out = {"started_at": started, "finished_at": _utc_now_iso(), "counts": counts, "errors_tail": errors[-50:], "facts_only": True}
    _safe_write_json(progress_path, {"stage": f"generate_default_plans:{mode}", "result": out, "generated_at": _utc_now_iso()})
    return out


def _paper_trading_replay(
    *,
    plan_root: Path,
    window_end: str,
    horizon_trading_days: int,
    out_path: Path,
    progress_path: Path | None = None,
    stage_input_fingerprint: str | None = None,
) -> dict[str, Any]:
    from zservices.trading.trading_plan_offline_evaluation_service import generate_paper_trading_last_report

    rep = generate_paper_trading_last_report(
        plan_root=str(plan_root).replace("\\\\", "/"),
        trader_type="default",
        window_end=str(window_end),
        horizon=int(horizon_trading_days),
        retention_days=9999,
        write=False,
    )
    _safe_write_json(out_path, rep if isinstance(rep, dict) else {"status": "error", "reason": "invalid_report"})
    if progress_path is not None:
        _write_stage_progress(
            progress_path,
            stage="paper_trading_replay",
            result={
                "window_end": str(window_end),
                "horizon_trading_days": int(horizon_trading_days),
                "status": str((rep or {}).get("status") or "unknown") if isinstance(rep, dict) else "error",
                "facts_only": True,
            },
            stage_input_fingerprint=stage_input_fingerprint,
            artifact_summary={"out_path": str(out_path).replace("\\", "/")},
        )
    return rep if isinstance(rep, dict) else {"status": "error", "reason": "invalid_report"}


def main_cli() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sandbox-root", default="temp/team_gate_apply_18m", help="workspace-relative sandbox root")
    parser.add_argument("--months", type=int, default=18)
    parser.add_argument("--start-date", default=None, help="YYYY-MM-DD (optional exact window start)")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD (default: local stock_daily max)")
    parser.add_argument("--update-every-trading-days", type=int, default=5, help="offline_eval/policy refresh cadence")
    parser.add_argument("--warmup-trading-days", type=int, default=60, help="warmup before first refresh (avoid noisy early)")
    parser.add_argument("--traders", default="stable,trend,opportunistic,explorer")
    parser.add_argument("--mode", default="full_research", help="full_research / decision_fast / summary_only")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--reuse-existing-artifacts", action="store_true")
    parser.add_argument("--stop-after-stage", default=None)
    args = parser.parse_args()

    traders = [x.strip() for x in str(args.traders).split(",") if x.strip()]
    summary = generate_team_gate_long_window_compare_report(
        sandbox_root=str(args.sandbox_root),
        months=int(args.months),
        start_date=str(args.start_date) if args.start_date else None,
        end_date=str(args.end_date) if args.end_date else None,
        update_every_trading_days=int(args.update_every_trading_days),
        warmup_trading_days=int(args.warmup_trading_days),
        trader_types=list(traders),
        mode=str(args.mode),
        resume=bool(args.resume),
        reuse_existing_artifacts=bool(args.reuse_existing_artifacts),
        stop_after_stage=str(args.stop_after_stage) if args.stop_after_stage else None,
    )
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")


__all__ = ["generate_team_gate_long_window_compare_report", "main_cli"]
