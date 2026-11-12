#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/walk_forward_governance_report.py
文件名：walk_forward_governance_report.py
文件职责：
- 基于调用方显式传入的隔离 replay offline-eval history 做"walk-forward 风格"的事实汇总：
  - 证据质量（evidence/data/plan_coverage）是否稳定、是否足以驱动权重周更
  - C 指标（风险调整后收益：sharpe_ratio）在不同 trader/horizon 上的分布与排名
  - 对"权重更新节奏（周更 vs 日更）/门禁阈值（是否需要放宽）"给出 facts-only 建议
- 输出为 SSOT（monitoring-only）：不修改生产配置、不改写生产权重。

设计取向（赚钱语义优先）：
- 不拍脑袋：阈值建议以"历史证据分布 + 当前系统配置"对照为主。
- 不复杂：只做统计与解释，不引入新模型/新策略。
"""

from __future__ import annotations

import argparse
import json
import statistics
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from zservices.trading.offline_eval_history_source_policy import (
    iter_offline_eval_history_reports,
    resolve_offline_eval_artifact_view,
)

RUNTIME_DIR = Path("runtime_data")

OUT_DIR = RUNTIME_DIR / "governance"
OUT_LAST_JSON = OUT_DIR / "walk_forward_governance_report_last.json"
OUT_LAST_MD = OUT_DIR / "walk_forward_governance_report_last.md"
OUT_HIST_DIR = OUT_DIR / "walk_forward_governance_report_history"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_day_prefix(name: str) -> date | None:
    try:
        # expected: YYYY-MM-DD_<runid>_trading_plan_offline_eval.json
        d = str(name).split("_", 1)[0]
        return date.fromisoformat(d)
    except ValueError:
        return None


def _load_history_reports(history_dir: Path) -> list[dict[str, Any]]:
    if not history_dir.exists():
        return []
    out: list[dict[str, Any]] = []
    for report in iter_offline_eval_history_reports(history_dir):
        path = Path(str(report.get("_path") or ""))
        if _parse_day_prefix(path.name) is None:
            continue
        view = resolve_offline_eval_artifact_view(report, view="history")
        if str(view.get("status") or "") != "ok":
            continue
        out.append(dict(report))
    return sorted(out, key=lambda report: Path(str(report.get("_path") or "")).name)


def _list_history_files(history_dir: Path) -> list[Path]:
    """Return paths for compatibility with the report's input summary only."""
    out: list[Path] = []
    for report in _load_history_reports(history_dir):
        out.append(Path(str(report.get("_path") or "")))
    return out


def _safe_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    try:
        return float(statistics.mean(values))
    except (TypeError, ValueError, statistics.StatisticsError):
        return None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    try:
        return float(statistics.median(values))
    except (TypeError, ValueError, statistics.StatisticsError):
        return None


@dataclass(frozen=True)
class QualitySnapshot:
    evidence_quality: float | None
    data_quality: float | None
    plan_coverage: float | None
    attempted_weight: float
    success_weight: float


def _compute_quality_for_trader(
    *,
    results: dict[str, Any],
    trader_type: str,
    horizons: list[int],
    horizon_weights: dict[int, float],
) -> QualitySnapshot:
    attempted_w = 0.0
    success_w = 0.0
    plan_cov_w_sum = 0.0
    plan_cov_sum = 0.0
    data_q_w_sum = 0.0
    data_q_sum = 0.0

    for h in horizons:
        if int(h) not in horizon_weights:
            continue
        key = f"{trader_type}__{int(h)}"
        per = results.get(key)
        if not isinstance(per, dict) or not per:
            continue

        w_h = float(horizon_weights.get(int(h), 0.0))
        attempted_w += w_h

        # plan coverage ratio: expected vs present plan days
        pc = _safe_float(per.get("plan_coverage_ratio"))
        if pc is not None:
            plan_cov_sum += float(pc) * w_h
            plan_cov_w_sum += w_h

        # data quality proxy: 1 - universe_drop_ratio
        drop = _safe_float(per.get("universe_drop_ratio")) or 0.0
        dq = float(max(0.0, min(1.0, 1.0 - float(drop))))
        data_q_sum += dq * w_h
        data_q_w_sum += w_h

        # evidence success: candidate + equal_weight baseline must both be success
        cand = _as_dict(per.get("candidate"))
        base = _as_dict(per.get("baselines"))
        eq = _as_dict(base.get("equal_weight"))
        cand_m = _as_dict(cand.get("metrics"))
        eq_m = _as_dict(eq.get("metrics"))
        if cand_m.get("success") is True and eq_m.get("success") is True:
            success_w += w_h

    ev_q = float(success_w / attempted_w) if attempted_w > 0.0 else None
    plan_cov = float(plan_cov_sum / plan_cov_w_sum) if plan_cov_w_sum > 0.0 else None
    data_q = float(data_q_sum / data_q_w_sum) if data_q_w_sum > 0.0 else None
    return QualitySnapshot(
        evidence_quality=ev_q,
        data_quality=data_q,
        plan_coverage=plan_cov,
        attempted_weight=float(attempted_w),
        success_weight=float(success_w),
    )


def _extract_metric(
    *,
    per: dict[str, Any],
    metric_key: str,
    block: str = "candidate",
) -> float | None:
    blk = _as_dict(per.get(block))
    mets = _as_dict(blk.get("metrics"))
    return _safe_float(mets.get(metric_key))


def _tier_5(v01: float | None) -> float | None:
    """Map [0,1] to 5-tier labels: 0.1/0.2/0.3/0.4/0.5 (display-only)."""
    if v01 is None:
        return None
    x = float(max(0.0, min(1.0, float(v01))))
    if x < 0.2:
        return 0.1
    if x < 0.4:
        return 0.2
    if x < 0.6:
        return 0.3
    if x < 0.8:
        return 0.4
    return 0.5


def _compute_advantage_score_01(
    *,
    results: dict[str, Any],
    trader_type: str,
    horizons: list[int],
    horizon_weights: dict[int, float],
) -> float | None:
    """Compute a simple advantage score in [0,1] vs equal_weight baseline (display-only).

    Primary: sharpe_ratio diff (C 口径) per horizon; clamp to [-1, 1] then map to [0, 1].
    """
    s_sum = 0.0
    w_sum = 0.0
    for h in horizons:
        if int(h) not in horizon_weights:
            continue
        key = f"{trader_type}__{int(h)}"
        per = results.get(key)
        if not isinstance(per, dict) or not per:
            continue

        cand = _as_dict(per.get("candidate"))
        base = _as_dict(per.get("baselines"))
        eq_blk = _as_dict(base.get("equal_weight"))
        cand_m = _as_dict(cand.get("metrics"))
        eq_m = _as_dict(eq_blk.get("metrics"))

        if not (cand_m.get("success") is True and eq_m.get("success") is True):
            continue

        cand_sh = _safe_float(cand_m.get("sharpe_ratio"))
        eq_sh = _safe_float(eq_m.get("sharpe_ratio"))
        if cand_sh is None or eq_sh is None:
            continue

        diff = float(cand_sh - eq_sh)
        diff = float(max(-1.0, min(1.0, diff)))
        s01 = 0.5 + 0.5 * diff

        w_h = float(horizon_weights.get(int(h), 0.0))
        s_sum += float(s01) * w_h
        w_sum += w_h

    if w_sum <= 0.0:
        return None
    return float(s_sum / w_sum)


def generate_walk_forward_governance_report(
    *,
    offline_eval_history_dir: Path,
    trader_types: list[str] | None = None,
    horizons: list[int] | None = None,
    max_files: int = 80,
    write: bool = True,
) -> dict[str, Any]:
    history_dir = Path(offline_eval_history_dir)
    if not str(history_dir).strip():
        raise ValueError("isolated_offline_eval_history_dir_required")
    if history_dir.as_posix().rstrip("/") == "runtime_data/trading_plan_offline_eval_history":
        raise ValueError("legacy_global_offline_eval_history_retired")
    tt = trader_types or ["stable", "trend", "opportunistic", "explorer"]
    hz_raw = horizons or [25]
    hz: list[int] = []
    for item in hz_raw:
        try:
            value = int(item)
        except (TypeError, ValueError, OverflowError):
            continue
        if value > 0:
            hz.append(value)
    if not hz:
        hz = [25]
    horizon_weights: dict[int, float] = {int(h): 1.0 for h in hz}

    reports = _load_history_reports(history_dir)
    reports = reports[-int(max(1, max_files)) :]

    # Read current production thresholds (facts-only) from SSOT-configured TradingPlanGenerationConfig.
    cfg_diag: dict[str, Any] = {"status": "skipped"}
    thresholds: dict[str, float] = {
        "min_evidence_quality": 0.7,
        "min_data_quality": 0.9,
        "min_plan_coverage": 0.9,
    }
    max_low_quality_traders = 1
    try:
        from zservices.trading.trading_plan_generation_service import try_build_trading_plan_generation_config_from_ssot

        cfg = try_build_trading_plan_generation_config_from_ssot()
        thresholds = {
            "min_evidence_quality": float(cfg.offline_eval_min_evidence_quality),
            "min_data_quality": float(cfg.offline_eval_min_data_quality),
            "min_plan_coverage": float(cfg.offline_eval_min_plan_coverage),
        }
        max_low_quality_traders = int(cfg.offline_eval_max_low_quality_traders)
        cfg_diag = {
            "status": "success",
            "source": "TradingPlanGenerationConfig(SSOT)",
            "thresholds": dict(thresholds),
            "max_low_quality_traders": int(max_low_quality_traders),
        }
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        cfg_diag = {"status": "error", "reason": str(exc), "thresholds_fallback": dict(thresholds)}

    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()

    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "no_data",
        "inputs": {
            "offline_eval_history_dir": str(Path(offline_eval_history_dir)).replace("\\", "/"),
            "file_count_total": int(len(_list_history_files(Path(offline_eval_history_dir)))),
            "file_count_used": int(len(reports)),
            "trader_types": list(tt),
            "horizons": list(hz),
            "horizon_weights": dict(horizon_weights),
        },
        "production_quality_thresholds": dict(thresholds),
        "production_thresholds_source": dict(cfg_diag),
        "walk_forward": {"windows": []},
        "quality_summary": {},
        "cadence_suggestion": {},
        "facts_only": True,
    }
    if not reports:
        if write:
            _safe_write_json(OUT_LAST_JSON, out)
        return out

    windows: list[dict[str, Any]] = []
    window_ends: list[str] = []

    # Accumulators for quality distributions.
    per_trader_q: dict[str, dict[str, list[float]]] = {tr: {"evidence": [], "data": [], "coverage": []} for tr in tt}
    per_trader_gate_pass: dict[str, list[bool]] = {tr: [] for tr in tt}

    for payload in reports:
        p = Path(str(payload.get("_path") or ""))
        we = str(payload.get("window_end") or "").strip()
        if not we:
            continue
        results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
        if not results:
            continue

        window_ends.append(we)
        row: dict[str, Any] = {
            "window_end": we,
            "source_path": str(p).replace("\\", "/"),
            "per_trader": {},
            "quality_gate": {"would_update_weights": None, "low_quality_traders": []},
        }

        low_quality: list[str] = []
        for tr in tt:
            q = _compute_quality_for_trader(results=results, trader_type=str(tr), horizons=hz, horizon_weights=horizon_weights)

            # Track distributions.
            if q.evidence_quality is not None:
                per_trader_q[str(tr)]["evidence"].append(float(q.evidence_quality))
            if q.data_quality is not None:
                per_trader_q[str(tr)]["data"].append(float(q.data_quality))
            if q.plan_coverage is not None:
                per_trader_q[str(tr)]["coverage"].append(float(q.plan_coverage))

            # Determine if this trader is "low quality" under current production thresholds.
            ev_ok = (q.evidence_quality is not None) and (float(q.evidence_quality) >= float(thresholds["min_evidence_quality"]))
            dq_ok = (q.data_quality is not None) and (float(q.data_quality) >= float(thresholds["min_data_quality"]))
            pc_ok = (q.plan_coverage is not None) and (float(q.plan_coverage) >= float(thresholds["min_plan_coverage"]))
            is_low = not (ev_ok and dq_ok and pc_ok)
            if is_low:
                low_quality.append(str(tr))
            per_trader_gate_pass[str(tr)].append(not is_low)

            adv01 = _compute_advantage_score_01(
                results=results,
                trader_type=str(tr),
                horizons=hz,
                horizon_weights=horizon_weights,
            )
            # Conservative quality factor: push low-quality evidence into low tiers.
            qf = None
            if q.evidence_quality is not None and q.data_quality is not None and q.plan_coverage is not None:
                qf = float(max(0.0, min(1.0, min(float(q.evidence_quality), float(q.data_quality), float(q.plan_coverage)))))
            gov01 = float(adv01 * qf) if (adv01 is not None and qf is not None) else None

            # Pull key performance metrics for C + stability constraints (per horizon).
            per_h: dict[str, Any] = {}
            for h in hz:
                key = f"{tr}__{int(h)}"
                per = results.get(key)
                if not isinstance(per, dict) or not per:
                    continue
                cand_sharpe = _extract_metric(per=per, metric_key="sharpe_ratio", block="candidate")
                cand_ret = _extract_metric(per=per, metric_key="total_return", block="candidate")
                cand_mdd = _extract_metric(per=per, metric_key="max_drawdown", block="candidate")
                eq_sharpe = _extract_metric(per=per, metric_key="sharpe_ratio", block="baselines")  # will be None
                # equal_weight lives under baselines.equal_weight
                base = _as_dict(per.get("baselines"))
                eq_blk = _as_dict(base.get("equal_weight"))
                eq_sharpe = _extract_metric(per={"candidate": eq_blk}, metric_key="sharpe_ratio", block="candidate")
                eq_ret = _extract_metric(per={"candidate": eq_blk}, metric_key="total_return", block="candidate")

                per_h[str(int(h))] = {
                    "candidate": {
                        "sharpe_ratio": cand_sharpe,
                        "total_return": cand_ret,
                        "max_drawdown": cand_mdd,
                    },
                    "equal_weight": {
                        "sharpe_ratio": eq_sharpe,
                        "total_return": eq_ret,
                    },
                    "plan_coverage_ratio": _safe_float(per.get("plan_coverage_ratio")),
                    "universe_drop_ratio": _safe_float(per.get("universe_drop_ratio")),
                }

            # Display-only tier: use "advantage vs baseline" * "quality factor" (C 为主 + 稳定性约束代理).
            tier = _tier_5(gov01)
            row["per_trader"][str(tr)] = {
                "quality": {
                    "evidence_quality": q.evidence_quality,
                    "data_quality": q.data_quality,
                    "plan_coverage": q.plan_coverage,
                    "advantage_score_01": adv01,
                    "governance_score_01": gov01,
                    "display_tier_5": tier,
                },
                "by_horizon": per_h,
            }

        row["quality_gate"]["low_quality_traders"] = list(low_quality)
        row["quality_gate"]["would_update_weights"] = bool(len(low_quality) <= int(max_low_quality_traders))
        windows.append(row)

    windows.sort(key=lambda x: str(x.get("window_end") or ""))
    out["walk_forward"]["windows"] = windows
    out["status"] = "ok"

    # Quality summary across windows (distribution + pass rates).
    qsum: dict[str, Any] = {}
    for tr in tt:
        evs = per_trader_q[str(tr)]["evidence"]
        dqs = per_trader_q[str(tr)]["data"]
        pcs = per_trader_q[str(tr)]["coverage"]
        passes = per_trader_gate_pass[str(tr)]
        qsum[str(tr)] = {
            "evidence_quality": {"mean": _mean(evs), "median": _median(evs), "samples": int(len(evs))},
            "data_quality": {"mean": _mean(dqs), "median": _median(dqs), "samples": int(len(dqs))},
            "plan_coverage": {"mean": _mean(pcs), "median": _median(pcs), "samples": int(len(pcs))},
            "pass_rate_under_production_thresholds": float(sum(1 for x in passes if x) / len(passes)) if passes else None,
            "samples_windows": int(len(passes)),
        }
    out["quality_summary"] = qsum

    # Cadence suggestion (facts-only):
    # - If offline_eval history is sparse (e.g. weekly), recommend weekly updates.
    # - If dense, still recommend weekly as default when stability/low turnover is preferred.
    cadence = {
        "recommended": "weekly",
        "reason": "prefer_stability_low_turnover; offline_eval evidence naturally aligns to weekend jobs",
        "observed_window_ends": {"count": int(len(sorted(set(window_ends)))), "last": (sorted(set(window_ends))[-1] if window_ends else None)},
        "notes": [
            "周内证据缺失时：carry-forward 上次权重（有上限），避免乱跳。",
            "若未来引入日更：必须先证明交易成本后净收益稳定提升，否则不建议。",
        ],
    }
    out["cadence_suggestion"] = cadence

    # Render a small markdown summary for humans (facts-only).
    md_lines: list[str] = []
    md_lines.append("# Walk-Forward 治理复盘报告（facts-only）")
    md_lines.append("")
    md_lines.append(f"- generated_at: {generated_at}")
    md_lines.append(f"- windows_used: {len(windows)}")
    md_lines.append(f"- recommended_cadence: {cadence.get('recommended')}")
    md_lines.append("")
    md_lines.append("## 质量分布摘要（按 trader）")
    for tr in tt:
        s = qsum.get(str(tr)) or {}
        md_lines.append(f"- {tr}")
        md_lines.append(
            f"  - evidence_quality mean/median: {s.get('evidence_quality', {}).get('mean')} / {s.get('evidence_quality', {}).get('median')}"
        )
        md_lines.append(
            f"  - plan_coverage mean/median: {s.get('plan_coverage', {}).get('mean')} / {s.get('plan_coverage', {}).get('median')}"
        )
        md_lines.append(
            f"  - data_quality mean/median: {s.get('data_quality', {}).get('mean')} / {s.get('data_quality', {}).get('median')}"
        )
        md_lines.append(f"  - pass_rate_under_prod_thresholds: {s.get('pass_rate_under_production_thresholds')}")
    md_lines.append("")
    md_lines.append("## 说明（不改生产）")
    md_lines.append("- 本报告只读取本地 SSOT（offline_eval_history），输出监控/治理建议。")
    md_lines.append("- 若 production 阈值/权重规则需要改动，必须走发布级变更与测试验证。")
    md = "\n".join(md_lines) + "\n"

    if write:
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST_JSON, out)
        _safe_write_text(OUT_LAST_MD, md)
        hist_path = OUT_HIST_DIR / f"{(windows[-1].get('window_end') or 'unknown')}_{run_id}_walk_forward_governance_report.json"
        _safe_write_json(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last_json"] = str(OUT_LAST_JSON).replace("\\", "/")
            out["artifacts"]["last_md"] = str(OUT_LAST_MD).replace("\\", "/")
            out["artifacts"]["history_json"] = str(hist_path).replace("\\", "/")

    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline-eval-history-dir", required=True, help="显式隔离 replay 的 offline_eval_reports 目录")
    ap.add_argument("--max-files", type=int, default=80)
    ap.add_argument("--no-write", action="store_true", help="不落盘（仅 stdout 输出 JSON 摘要）")
    args = ap.parse_args()

    out = generate_walk_forward_governance_report(
        offline_eval_history_dir=Path(str(args.offline_eval_history_dir)),
        max_files=int(args.max_files),
        write=not bool(args.no_write),
    )
    # Keep stdout small by default.
    print(json.dumps({"status": out.get("status"), "artifacts": out.get("artifacts"), "run_id": out.get("run_id")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
