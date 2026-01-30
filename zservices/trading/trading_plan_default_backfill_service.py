"""
文件路径：zservices/trading/trading_plan_default_backfill_service.py
文件名：trading_plan_default_backfill_service.py
主要功能/职责：回填缺失的 team/default 交易计划文件（reports/trader_plans/<date>/trading_plan_default.json）。

业务语义（赚钱/真实交易角度）：
- “缺计划日”不等于“应该清仓/全现金”：真实操盘更接近“沿用上一计划/保持持仓直到新计划出现”；
- 但“缺计划文件”是决策链路缺口，会让监控指标失真、也会让回放无法复现真实行为；
- 本回填只补 SSOT 缺口：不覆盖已存在的 default plan；不访问外网；不强行提高仓位。

回填方法（facts-only）：
- 若同日存在 per-trader 计划（trading_plan_{trader}.json）但缺少 trading_plan_default.json：
  - 读取 per-trader 的 signals（目标仓位）并做加权合并（默认 equal-weight）。
  - 对合并后的 target_position 应用每股上限 max_position_size、以及总仓位上限 exposure_cap（缩放）。
  - 输出 signals-only 的 default plan（orders 为空），并在 diagnostics.backfill 写明方法与证据来源。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig


def _parse_iso_date(s: str) -> date:
    return date.fromisoformat(str(s))


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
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


def _plan_path_for(*, plan_dir: Path, trader_type: str) -> Path:
    if trader_type == "default":
        return plan_dir / "trading_plan_default.json"
    return plan_dir / f"trading_plan_{trader_type}.json"


def _extract_signals(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = payload.get("signals")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and str(item.get("symbol") or "").strip():
            out.append(dict(item))
    return out


def _extract_cost_model(payload: dict[str, Any]) -> dict[str, Any] | None:
    pm = payload.get("plan_metadata")
    if not isinstance(pm, dict):
        return None
    cm = pm.get("cost_model")
    return dict(cm) if isinstance(cm, dict) and cm else None


def _extract_snapshot_path_from_plan_inputs(payload: dict[str, Any]) -> str | None:
    """Best-effort extract runtime_history snapshot path from plan_inputs.*.candidate_pool.stock_selection_snapshot_paths."""
    pi = payload.get("plan_inputs")
    if not isinstance(pi, dict):
        return None
    for _k, v in pi.items():
        if not isinstance(v, dict):
            continue
        cp = v.get("candidate_pool")
        if not isinstance(cp, dict):
            continue
        ssp = cp.get("stock_selection_snapshot_paths")
        if not isinstance(ssp, dict):
            continue
        p = str(ssp.get("runtime_history") or "").strip()
        if p:
            return p
    return None


@dataclass(frozen=True)
class BackfillOneDayResult:
    as_of_date: str
    status: str  # written/skipped/error
    reason: str
    output_path: str | None = None


def build_default_plan_payload_from_per_trader_plans(
    *,
    as_of_date: str,
    per_trader_payloads: dict[str, dict[str, Any]],
    cfg: TradingPlanGenerationConfig,
) -> dict[str, Any]:
    """Create a signals-only default plan payload from existing per-trader plan payloads (facts-only)."""
    trader_types = sorted(str(k) for k in per_trader_payloads.keys())
    # Backfill should not *shrink* exposure mechanically.
    # We treat each trader plan as an independent "vote" on target_position and
    # aggregate them additively, then apply the team caps (per-name cap + exposure_cap).
    # This avoids the artifact "4 traders -> divide by 4 -> always light".
    weights_by_trader: dict[str, float] = {t: 1.0 for t in trader_types}

    # Merge per-trader target_position with weights.
    contrib: dict[str, dict[str, Any]] = {}
    for tr in trader_types:
        payload = per_trader_payloads.get(tr) or {}
        for sig in _extract_signals(payload):
            sym = str(sig.get("symbol") or "").strip()
            if not sym:
                continue
            try:
                tp = float(sig.get("target_position") or 0.0)
            except Exception:
                tp = 0.0
            if tp <= 0.0:
                continue
            try:
                rs = float(sig.get("raw_strength") or 0.0)
            except Exception:
                rs = 0.0
            if rs <= 0.0:
                # Fallback: use signal_strength as a non-negative proxy when raw_strength is missing.
                try:
                    rs = float(sig.get("signal_strength") or 0.0)
                except Exception:
                    rs = 0.0
            w = float(weights_by_trader.get(tr, 0.0))
            row = contrib.setdefault(
                sym,
                {
                    "score_by_trader": {},
                    "trader_weights": {},
                    "target_by_trader": {},
                    "source_traders": [],
                    "weighted_target_sum": 0.0,
                    "weighted_score_sum": 0.0,
                },
            )
            row["score_by_trader"][tr] = float(rs)
            row["trader_weights"][tr] = float(w)
            row["target_by_trader"][tr] = float(tp)
            row["source_traders"].append(str(tr))
            row["weighted_target_sum"] = float(row["weighted_target_sum"]) + float(w * tp)
            row["weighted_score_sum"] = float(row["weighted_score_sum"]) + float(max(0.0, rs) * w)

    max_pos = float(cfg.max_position_size)
    exposure_cap = float(getattr(cfg, "exposure_cap", cfg.target_gross_exposure))

    # Apply per-name cap first.
    raw_targets: dict[str, float] = {}
    for sym, row in contrib.items():
        try:
            v = float(row.get("weighted_target_sum") or 0.0)
        except Exception:
            v = 0.0
        raw_targets[str(sym)] = float(min(max_pos, max(0.0, v)))

    sum_pos = float(sum(raw_targets.values()))
    scale = float(min(1.0, exposure_cap / sum_pos)) if sum_pos > 0 else 1.0
    final_targets = {sym: float(tp * scale) for sym, tp in raw_targets.items() if tp > 0.0}
    final_sum = float(sum(final_targets.values()))

    # Build output signals list.
    signals: list[dict[str, Any]] = []
    for sym in sorted(final_targets.keys()):
        tp = float(final_targets.get(sym, 0.0))
        if tp <= 0.0:
            continue
        row = contrib.get(sym) or {}
        strength = float(tp / final_sum) if final_sum > 0 else 0.0
        signals.append(
            {
                "symbol": str(sym),
                "target_position": float(tp),
                "signal_strength": float(strength),
                "confidence": float(min(1.0, max(0.0, strength))),
                "source_traders": list(dict.fromkeys([str(x) for x in (row.get("source_traders") or []) if str(x)])),
                "team_score": float(row.get("weighted_score_sum") or 0.0),
                "score_by_trader": dict(row.get("score_by_trader") or {}),
                "trader_weights": dict(row.get("trader_weights") or {}),
                "rank_reason": "backfill_weighted_target(sum(w*target_position) then cap+scale)",
            }
        )

    # Cost model: pick the first available per-trader cost_model snapshot.
    cost_model: dict[str, Any] | None = None
    for tr in trader_types:
        cm = _extract_cost_model(per_trader_payloads.get(tr) or {})
        if cm:
            cost_model = dict(cm)
            break

    snapshot_path = None
    for tr in trader_types:
        sp = _extract_snapshot_path_from_plan_inputs(per_trader_payloads.get(tr) or {})
        if sp:
            snapshot_path = sp
            break

    out: dict[str, Any] = {
        "plan_metadata": {
            "as_of_date": str(as_of_date),
            "trader_type": "default",
            "generator_id": "backfill_default_team_plan_v1",
            "cost_model": dict(cost_model) if isinstance(cost_model, dict) else None,
        },
        "trading_plan": {
            "orders": [],
            "total_value": float(cfg.total_value_default),
            "status": "no_signals" if not signals else "backfilled_signals_only",
            "reason": "backfill_from_existing_per_trader_plans",
        },
        "signals": list(signals),
        "trader_evidence": {
            "facts_only": True,
            "mode": "backfill_from_per_trader",
            "per_trader_evidence": {
                tr: dict((per_trader_payloads.get(tr) or {}).get("trader_evidence") or {})
                for tr in trader_types
            },
        },
        "trade_gate": {"facts_only": True, "generated": False, "reason": "backfill_signals_only"},
        "diagnostics": {
            "facts_only": True,
            "backfill": {
                "method": "weighted_target_then_cap_then_scale",
                "weights_by_trader": dict(weights_by_trader),
                "max_position_size": float(max_pos),
                "exposure_cap": float(exposure_cap),
                "sum_target_before_scale": float(sum_pos),
                "scale_factor": float(scale),
                "sum_target_after_scale": float(final_sum),
                "source_trader_types": list(trader_types),
                "snapshot_path": str(snapshot_path or ""),
            },
        },
        "plan_inputs": {
            "default": {
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path or "")}
                    if snapshot_path
                    else None
                }
            }
        },
    }
    return out


def backfill_missing_default_team_plans(
    *,
    plan_root: str,
    end_date: str | None,
    horizon_trading_days: int,
    trader_types: list[str],
    cfg: TradingPlanGenerationConfig | None = None,
    dry_run: bool,
    rewrite_backfilled: bool = False,
) -> dict[str, Any]:
    """Backfill default team plan files under plan_root for the last N trading days (facts-only)."""
    cfg2 = cfg if cfg is not None else TradingPlanGenerationConfig()
    plan_root_path = Path(plan_root)
    if not plan_root_path.exists():
        raise RuntimeError(f"plan_root not found: {plan_root_path}")

    # Determine end date (default: latest existing directory).
    if end_date:
        end_day = _parse_iso_date(end_date)
    else:
        latest: date | None = None
        for p in plan_root_path.iterdir():
            if not p.is_dir():
                continue
            try:
                d = _parse_iso_date(p.name)
            except Exception:
                continue
            if latest is None or d > latest:
                latest = d
        if latest is None:
            raise RuntimeError("no_day_dirs_under_plan_root")
        end_day = latest

    hz = int(horizon_trading_days)
    if hz <= 0:
        hz = 60

    cal = get_calendar_service()
    start_guess = (end_day - timedelta(days=400)).isoformat()
    cal_result = cal.get_trading_days(start_date=start_guess, end_date=end_day.isoformat())
    trading_days = [str(x) for x in (cal_result.trading_days or []) if str(x)]
    days2 = [d for d in trading_days if d <= end_day.isoformat()]
    if not days2:
        raise RuntimeError("calendar_empty_for_end_date")
    days2 = days2[-hz:] if len(days2) > hz else list(days2)

    results: list[dict[str, Any]] = []
    written = 0
    skipped = 0
    errors = 0

    for d in days2:
        day_dir = plan_root_path / str(d)
        out_path = _plan_path_for(plan_dir=day_dir, trader_type="default")
        if out_path.exists():
            if bool(rewrite_backfilled):
                old = _try_read_json_dict(out_path) or {}
                pm = old.get("plan_metadata") if isinstance(old.get("plan_metadata"), dict) else {}
                gid = str((pm or {}).get("generator_id") or "").strip()
                if gid == "backfill_default_team_plan_v1":
                    # allowed to rewrite our own backfilled artifacts only
                    pass
                else:
                    skipped += 1
                    results.append(
                        BackfillOneDayResult(
                            as_of_date=str(d),
                            status="skipped",
                            reason="default_plan_exists",
                            output_path=str(out_path).replace("\\", "/"),
                        ).__dict__
                    )
                    continue
            else:
                skipped += 1
                results.append(
                    BackfillOneDayResult(
                        as_of_date=str(d),
                        status="skipped",
                        reason="default_plan_exists",
                        output_path=str(out_path).replace("\\", "/"),
                    ).__dict__
                )
                continue

        if not day_dir.exists():
            skipped += 1
            results.append(
                BackfillOneDayResult(
                    as_of_date=str(d), status="skipped", reason="day_dir_missing"
                ).__dict__
            )
            continue

        per_trader: dict[str, dict[str, Any]] = {}
        for tr in trader_types:
            p = _plan_path_for(plan_dir=day_dir, trader_type=str(tr))
            payload = _try_read_json_dict(p)
            if payload is None:
                continue
            per_trader[str(tr)] = payload

        if not per_trader:
            skipped += 1
            results.append(
                BackfillOneDayResult(
                    as_of_date=str(d), status="skipped", reason="no_per_trader_plans"
                ).__dict__
            )
            continue

        try:
            payload = build_default_plan_payload_from_per_trader_plans(
                as_of_date=str(d), per_trader_payloads=per_trader, cfg=cfg2
            )
            if not dry_run:
                out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            written += 1
            results.append(
                BackfillOneDayResult(
                    as_of_date=str(d),
                    status="written" if not dry_run else "dry_run",
                    reason="backfilled_from_per_trader",
                    output_path=str(out_path).replace("\\", "/"),
                ).__dict__
            )
        except Exception as exc:
            errors += 1
            results.append(
                BackfillOneDayResult(
                    as_of_date=str(d), status="error", reason=str(exc)
                ).__dict__
            )

    return {
        "facts_only": True,
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "plan_root": str(plan_root_path).replace("\\", "/"),
        "end_date": str(end_day.isoformat()),
        "horizon_trading_days": int(hz),
        "trader_types": list(trader_types),
        "dry_run": bool(dry_run),
        "rewrite_backfilled": bool(rewrite_backfilled),
        "counts": {
            "days_considered": int(len(days2)),
            "written": int(written),
            "skipped": int(skipped),
            "errors": int(errors),
        },
        "sample": results[:20],
        "results": results,
    }
