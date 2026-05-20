"""
文件路径：zservices/trading/position_sizing_posterior_service.py
文件名：position_sizing_posterior_service.py
文件职责：
- Phase 1.5：基于离线评估历史（runtime_data/trading_plan_offline_eval_history）生成“仓位后验 SSOT”，
  用于 PositionSizer(bayes_kelly) 的仓位缩放（默认保守以缩仓为主；证据极强时允许小幅加仓，且仍受 cap 约束），并提供可审计的数字化证据。

核心约束（贴近赚钱 + 防脑裂）：
- facts-only：只读取 offline_eval_history 的结果（扣费后收益等事实产物），不拍脑袋写先验结论；
- deterministic：同一 history 输入 → 同一 posterior 输出；
- stale 保护：证据窗口过旧时必须 fail-closed（ready=false），避免用旧证据害你亏钱；
- governed-safe：生产 enforce 只允许 real_weekly/replay_weekly 证据；backfill 仅用于 paper(dev/验证)。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from zcore.position_sizing.bayes_posterior import (
    BayesPosteriorConfig,
    compute_edge_posterior,
    compute_win_posterior,
)
from zservices.trading.offline_eval_history_source_policy import (
    classify_offline_eval_history_source,
    summarize_offline_eval_history_sources,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "position_sizing_posterior_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "position_sizing_posterior_history"

OFFLINE_EVAL_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _parse_day_prefix(filename: str) -> datetime.date | None:
    try:
        # Example: 2026-03-02_xxx_trading_plan_offline_eval.json
        day = str(filename).split("_", 1)[0].strip()
        return datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return None


def _list_offline_eval_history_files(history_dir: Path) -> list[Path]:
    try:
        if not Path(history_dir).exists():
            return []
        files = [p for p in Path(history_dir).glob("*_trading_plan_offline_eval.json") if p.is_file()]
        files.sort(key=lambda p: p.name, reverse=True)
        return files
    except (OSError, TypeError, ValueError):
        return []


def _infer_evidence_mode(payload: dict[str, Any]) -> str:
    md = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    # Discipline aligned with score_return_calibration_service:
    # - missing => real_weekly (legacy scheduled jobs may omit the field)
    # - backfill scripts MUST write evidence_mode=backfill
    em = str(md.get("evidence_mode") or "").strip() or "real_weekly"
    return str(em)


def _get_generated_at(payload: dict[str, Any]) -> str:
    # ISO-ish string; used only for deterministic tie-break.
    return str(payload.get("generated_at") or "").strip()


def _pick_best_payload_by_mode(
    *,
    candidates: list[tuple[Path, dict[str, Any], str]],
    prefer_modes: list[str] | None,
) -> dict[str, Any] | None:
    if not candidates:
        return None

    prefer = [str(x) for x in (prefer_modes or []) if str(x)]
    pool = candidates
    if prefer:
        pool_pref = [t for t in candidates if str(t[2]) in set(prefer)]
        if pool_pref:
            pool = pool_pref

    # Deterministic: choose max(generated_at, filename).
    def _key(t: tuple[Path, dict[str, Any], str]) -> tuple[str, str]:
        p, payload, _em = t
        return (_get_generated_at(payload), str(p.name))

    pool.sort(key=_key, reverse=True)
    return pool[0][1]


@dataclass(frozen=True)
class PositionSizingPosteriorInputs:
    offline_eval_history_dir: str = str(OFFLINE_EVAL_HIST_DIR).replace("\\", "/")
    max_windows: int = 52
    retention_days: int = 400

    horizons_days: list[int] | None = None  # default [5,20,60]
    trader_types: list[str] | None = None  # default inferred from history keys

    # Readiness / stale guards
    min_windows_per_trader: int = 12
    max_age_days: int = 21

    # Edge definition for Bayes posterior (contract-sensitive; default MUST remain stable).
    # - excess_vs_equal_weight: candidate.total_return - equal_weight.total_return (net after costs)  [v1 default]
    # - absolute_total_return: candidate.total_return (net after costs)  [optional; future v2 candidate]
    #
    # 人话：这是“后验证据到底在统计什么”的核心口径，一旦变了就会导致历史/周评审/生产解释全变。
    # 因此 v1 默认保持与已发布契约一致：excess_vs_equal_weight。
    edge_definition: str = "excess_vs_equal_weight"

    bayes_cfg: BayesPosteriorConfig = BayesPosteriorConfig()


def _extract_edge_sample_from_result(entry: dict[str, Any], *, edge_definition: str) -> float | None:
    """
    Edge sample definition (facts-only; controlled by edge_definition):
    - excess_vs_equal_weight (v1 default): candidate.total_return - equal_weight.total_return
    - absolute_total_return: candidate.total_return
    人话：默认口径是“相对等权基准的超额收益”；如果未来明确要切到“绝对收益”，必须走 v2/显式配置。
    """
    try:
        cand = entry.get("candidate") if isinstance(entry.get("candidate"), dict) else {}
        base = entry.get("baselines") if isinstance(entry.get("baselines"), dict) else {}
        c_m = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
        b_eq = base.get("equal_weight") if isinstance(base.get("equal_weight"), dict) else {}
        b_m = b_eq.get("metrics") if isinstance(b_eq.get("metrics"), dict) else {}
        if not bool(c_m.get("success", True)):
            return None
        c_ret = c_m.get("total_return")
        if c_ret is None:
            return None
        ed = str(edge_definition or "").strip().lower() or "excess_vs_equal_weight"
        if ed == "excess_vs_equal_weight":
            if not bool(b_m.get("success", True)):
                return None
            b_ret = b_m.get("total_return")
            if b_ret is None:
                return None
            return float(c_ret) - float(b_ret)
        if ed == "absolute_total_return":
            return float(c_ret)
        # Unknown definition -> be conservative (no sample).
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_win_from_edge(edge: float | None) -> bool | None:
    if edge is None:
        return None
    return bool(float(edge) > 0.0)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(float(v) for v in values) / float(len(values)))


def _extract_market_regime_label(payload: dict[str, Any]) -> str | None:
    try:
        inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
        trader_ev = (
            inputs.get("trader_evidence_window_end")
            if isinstance(inputs.get("trader_evidence_window_end"), dict)
            else {}
        )
        for item in trader_ev.values():
            if not isinstance(item, dict):
                continue
            diag = item.get("diagnostics") if isinstance(item.get("diagnostics"), dict) else {}
            market_env = diag.get("market_env") if isinstance(diag.get("market_env"), dict) else {}
            label = str(market_env.get("environment") or "").strip()
            if label:
                return label
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return None


def _safe_posterior_float(row: dict[str, Any], *path: str) -> float | None:
    cur: Any = row
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    try:
        return float(cur)
    except (TypeError, ValueError, OverflowError):
        return None


def _build_trader_credibility_summary(
    *,
    posteriors: dict[str, Any],
    trader_types: list[str],
    horizons: list[int],
    min_windows_per_trader: int,
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    for trader_type in trader_types:
        horizon_rows: dict[str, Any] = {}
        edge_lcbs: list[float] = []
        p_win_means: list[float] = []
        sample_count = 0
        ready_horizons = 0
        for horizon in horizons:
            row = ((posteriors.get(str(trader_type)) or {}).get(str(horizon)) or {})
            edge = row.get("edge") if isinstance(row.get("edge"), dict) else {}
            n = int(edge.get("n") or 0)
            lcb = _safe_posterior_float(row, "edge", "lcb")
            p_mean = _safe_posterior_float(row, "p_win", "mean")
            sample_count += n
            if n >= int(min_windows_per_trader):
                ready_horizons += 1
                if lcb is not None:
                    edge_lcbs.append(float(lcb))
                if p_mean is not None:
                    p_win_means.append(float(p_mean))
            horizon_rows[str(horizon)] = {
                "n": n,
                "ready": bool(n >= int(min_windows_per_trader)),
                "edge_lcb": lcb,
                "p_win_mean": p_mean,
            }
        mean_edge_lcb = _mean(edge_lcbs)
        mean_p_win = _mean(p_win_means)
        if ready_horizons <= 0:
            bucket = "insufficient"
        elif mean_edge_lcb is not None and mean_edge_lcb > 0 and (mean_p_win is None or mean_p_win >= 0.5):
            bucket = "credible_positive"
        elif mean_edge_lcb is not None and mean_edge_lcb < 0:
            bucket = "credible_negative"
        else:
            bucket = "mixed_or_neutral"
        by_trader[str(trader_type)] = {
            "sample_count": int(sample_count),
            "ready_horizons": int(ready_horizons),
            "mean_edge_lcb": mean_edge_lcb,
            "mean_p_win": mean_p_win,
            "credibility_bucket": bucket,
            "horizons": horizon_rows,
            "policy": "readonly_reference_only",
        }
    return {
        "schema_version": "trader_credibility_summary_v0",
        "status": "ready" if any(v.get("ready_horizons", 0) for v in by_trader.values()) else "insufficient",
        "min_windows_per_trader": int(min_windows_per_trader),
        "by_trader": by_trader,
    }


def _build_rebalance_evidence_thresholds(
    *,
    posteriors: dict[str, Any],
    trader_types: list[str],
    horizons: list[int],
    min_windows_per_trader: int,
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    for trader_type in trader_types:
        horizon_rows: dict[str, Any] = {}
        for horizon in horizons:
            row = ((posteriors.get(str(trader_type)) or {}).get(str(horizon)) or {})
            edge = row.get("edge") if isinstance(row.get("edge"), dict) else {}
            n = int(edge.get("n") or 0)
            lcb = _safe_posterior_float(row, "edge", "lcb")
            ready = bool(n >= int(min_windows_per_trader))
            horizon_rows[str(horizon)] = {
                "n": n,
                "ready": ready,
                "edge_lcb": lcb,
                "worth_rebalance_candidate": bool(ready and lcb is not None and float(lcb) > 0.0),
            }
        by_trader[str(trader_type)] = horizon_rows
    return {
        "schema_version": "rebalance_evidence_thresholds_v0",
        "status": "readonly_diagnostic",
        "threshold_source": "edge_lcb_positive_v0",
        "min_edge_lcb_for_candidate": 0.0,
        "policy": "只读诊断，不直接触发换仓、不替代 reentry/seat_budget/promotion_evidence",
        "by_trader": by_trader,
    }


def generate_position_sizing_posterior_report(
    *,
    inputs: PositionSizingPosteriorInputs,
    write: bool = True,
) -> dict[str, Any]:
    hist_dir = Path(str(inputs.offline_eval_history_dir))
    files = _list_offline_eval_history_files(hist_dir)
    today = datetime.now(tz=timezone.utc).date()
    keep_after = today - timedelta(days=int(max(1, inputs.retention_days)))

    # Group files by window_end and collect evidence modes (for governed-safe selection).
    by_window_end: dict[str, list[tuple[Path, dict[str, Any], str]]] = {}
    window_end_modes_seen: dict[str, set[str]] = {}
    window_ends_all: list[str] = []
    evidence_modes_all: list[str] = []
    source_policy_reports: list[dict[str, Any]] = []

    for p in files:
        d = _parse_day_prefix(p.name)
        if d is None or d < keep_after:
            continue
        payload = _load_json_dict(p)
        if not payload:
            continue
        payload = dict(payload)
        payload["_path"] = str(p).replace("\\", "/")
        we = str(payload.get("window_end") or "").strip()
        if not we:
            continue
        em = _infer_evidence_mode(payload)
        source_policy = classify_offline_eval_history_source(payload)
        payload["_source_policy"] = dict(source_policy)
        source_policy_reports.append(payload)
        by_window_end.setdefault(we, []).append((p, payload, em))
        if bool(source_policy.get("formal_like")):
            window_end_modes_seen.setdefault(we, set()).add(str(em))
        window_ends_all.append(we)
        evidence_modes_all.append(str(em))

    # Unique window_end axis (latest first).
    window_ends_all = list(dict.fromkeys([str(x) for x in window_ends_all if str(x)]))
    window_ends_all.sort(reverse=True)

    max_windows = int(max(1, inputs.max_windows))
    window_ends_paper = window_ends_all[:max_windows]

    def _has_governed_safe_evidence(we: str) -> bool:
        modes = window_end_modes_seen.get(str(we), set())
        return ("real_weekly" in modes) or ("replay_weekly" in modes)

    window_ends_governed_all = [we for we in window_ends_all if _has_governed_safe_evidence(we)]
    window_ends_governed = window_ends_governed_all[:max_windows]

    # Pick payloads for each window_end, per mode.
    # - governed: prefer formal-like real_weekly/replay_weekly
    # - paper: allow any, prefer latest
    #
    # Important: sample extraction below must pick per result key, not one whole payload
    # per window. Some governed-safe refreshes only backfill `default__*`, while older
    # reset archives may contain the four single-trader keys. Whole-payload selection
    # would let a thin default-only refresh erase existing trader evidence for the
    # same window_end.
    def _payload_for_window_end(we: str, *, kind: str) -> dict[str, Any] | None:
        cands = by_window_end.get(str(we), [])
        if kind == "governed":
            formal_cands = [
                t for t in cands if bool((t[1].get("_source_policy") or {}).get("formal_like"))
            ]
            return _pick_best_payload_by_mode(candidates=list(formal_cands), prefer_modes=["real_weekly", "replay_weekly"])
        return _pick_best_payload_by_mode(candidates=list(cands), prefer_modes=None)

    def _payload_for_window_end_result_key(we: str, *, kind: str, result_key: str) -> dict[str, Any] | None:
        cands = by_window_end.get(str(we), [])
        with_key: list[tuple[Path, dict[str, Any], str]] = []
        for item in cands:
            payload = item[1]
            res = payload.get("results") if isinstance(payload.get("results"), dict) else {}
            if isinstance(res.get(str(result_key)), dict):
                with_key.append(item)
        if kind == "governed":
            with_key = [
                t for t in with_key if bool((t[1].get("_source_policy") or {}).get("formal_like"))
            ]
        with_sample: list[tuple[Path, dict[str, Any], str]] = []
        for item in with_key:
            payload = item[1]
            res = payload.get("results") if isinstance(payload.get("results"), dict) else {}
            entry = res.get(str(result_key)) if isinstance(res.get(str(result_key)), dict) else None
            if entry and _extract_edge_sample_from_result(entry, edge_definition=str(inputs.edge_definition)) is not None:
                with_sample.append(item)
        if with_sample:
            with_key = with_sample
        if kind == "governed":
            return _pick_best_payload_by_mode(candidates=list(with_key), prefer_modes=["real_weekly", "replay_weekly"])
        return _pick_best_payload_by_mode(candidates=list(with_key), prefer_modes=None)

    # Infer trader_types/horizons if not provided.
    horizons = inputs.horizons_days or [5, 20, 60]
    horizons = [int(x) for x in horizons if int(x) > 0]
    trader_types = [str(x) for x in (inputs.trader_types or []) if str(x)]
    if not trader_types:
        # Take from the latest paper payload (deterministic).
        latest_we = window_ends_paper[0] if window_ends_paper else None
        latest_payload = _payload_for_window_end(str(latest_we), kind="paper") if latest_we else None
        keys = (latest_payload or {}).get("results") if isinstance((latest_payload or {}).get("results"), dict) else {}
        seen: set[str] = set()
        for k in keys.keys():
            kk = str(k)
            if "__" not in kk:
                continue
            t, h = kk.split("__", 1)
            if t:
                seen.add(str(t))
        trader_types = sorted(seen)

    def _collect_samples(window_ends: list[str], *, kind: str) -> dict[str, dict[str, list[float]]]:
        out: dict[str, dict[str, list[float]]] = {t: {str(h): [] for h in horizons} for t in trader_types}
        for we in window_ends:
            for t in trader_types:
                for h in horizons:
                    key = f"{t}__{h}"
                    payload = _payload_for_window_end_result_key(str(we), kind=kind, result_key=key)
                    if not payload:
                        continue
                    res = payload.get("results") if isinstance(payload.get("results"), dict) else {}
                    entry = res.get(key) if isinstance(res.get(key), dict) else None
                    if not entry:
                        continue
                    edge = _extract_edge_sample_from_result(entry, edge_definition=str(inputs.edge_definition))
                    if edge is None:
                        continue
                    out[str(t)][str(h)].append(float(edge))
        return out

    samples_governed = _collect_samples(window_ends_governed, kind="governed")
    samples_paper = _collect_samples(window_ends_paper, kind="paper")

    def _collect_regime_samples(window_ends: list[str], *, kind: str) -> dict[str, dict[str, dict[str, list[float]]]]:
        out: dict[str, dict[str, dict[str, list[float]]]] = {}
        for we in window_ends:
            for t in trader_types:
                for h in horizons:
                    key = f"{t}__{h}"
                    payload = _payload_for_window_end_result_key(str(we), kind=kind, result_key=key)
                    if not payload:
                        continue
                    regime = _extract_market_regime_label(payload)
                    if not regime:
                        continue
                    res = payload.get("results") if isinstance(payload.get("results"), dict) else {}
                    regime_bucket = out.setdefault(str(regime), {tt: {str(hh): [] for hh in horizons} for tt in trader_types})
                    entry = res.get(key) if isinstance(res.get(key), dict) else None
                    if not entry:
                        continue
                    edge = _extract_edge_sample_from_result(entry, edge_definition=str(inputs.edge_definition))
                    if edge is not None:
                        regime_bucket.setdefault(str(t), {}).setdefault(str(h), []).append(float(edge))
        return out

    samples_by_regime_governed = _collect_regime_samples(window_ends_governed, kind="governed")
    samples_by_regime_paper = _collect_regime_samples(window_ends_paper, kind="paper")

    def _build_regime_summary(regime_samples: dict[str, dict[str, dict[str, list[float]]]]) -> dict[str, Any]:
        by_regime: dict[str, Any] = {}
        for regime, trader_map in sorted(regime_samples.items()):
            by_trader: dict[str, Any] = {}
            for t in trader_types:
                horizons_out: dict[str, Any] = {}
                for h in horizons:
                    xs = list(((trader_map.get(str(t)) or {}).get(str(h))) or [])
                    wins = sum(1 for edge in xs if float(edge) > 0.0)
                    losses = sum(1 for edge in xs if float(edge) <= 0.0)
                    horizons_out[str(h)] = {
                        "n": int(len(xs)),
                        "edge": compute_edge_posterior(edges=xs, cfg=inputs.bayes_cfg),
                        "p_win": compute_win_posterior(wins=int(wins), losses=int(losses), cfg=inputs.bayes_cfg),
                        "ready": bool(len(xs) >= int(inputs.min_windows_per_trader)),
                    }
                by_trader[str(t)] = horizons_out
            by_regime[str(regime)] = {"by_trader": by_trader}
        return {
            "schema_version": "regime_conditional_credibility_v0",
            "status": "ready" if by_regime else "missing_regime_labels",
            "regime_source": "offline_eval_history.inputs.trader_evidence_window_end.*.diagnostics.market_env.environment",
            "policy": "readonly_reference_only",
            "by_regime": by_regime,
        }

    def _build(kind: str, window_ends: list[str], samples: dict[str, dict[str, list[float]]], regime_samples: dict[str, dict[str, dict[str, list[float]]]]) -> dict[str, Any]:
        latest_we = window_ends[0] if window_ends else None
        # Use UTC "today" for age computation; consumers can recompute age vs as_of_date.
        age_days = None
        if latest_we:
            try:
                d = datetime.strptime(str(latest_we), "%Y-%m-%d").date()
                age_days = int((today - d).days)
            except ValueError:
                age_days = None

        posteriors: dict[str, Any] = {}
        for t in trader_types:
            posteriors[str(t)] = {}
            for h in horizons:
                xs = samples.get(str(t), {}).get(str(h), [])
                wins = 0
                losses = 0
                for e in xs:
                    w = _extract_win_from_edge(e)
                    if w is None:
                        continue
                    if w:
                        wins += 1
                    else:
                        losses += 1
                posteriors[str(t)][str(h)] = {
                    "edge": compute_edge_posterior(edges=list(xs), cfg=inputs.bayes_cfg),
                    "p_win": compute_win_posterior(wins=int(wins), losses=int(losses), cfg=inputs.bayes_cfg),
                }

        # Readiness: at least one trader/horizon must have enough mature windows.
        # Insufficient trader/horizon pairs remain diagnostics, but a missing 60d horizon must not block
        # mature 5d/20d evidence from shadow/paper validation.
        min_n = int(max(1, inputs.min_windows_per_trader))
        missing: list[str] = []
        ready_pairs: list[str] = []
        for t in trader_types:
            for h in horizons:
                n = int((((posteriors.get(str(t)) or {}).get(str(h)) or {}).get("edge") or {}).get("n") or 0)
                if n < min_n:
                    missing.append(f"{t}__{h}:{n}<{min_n}")
                else:
                    ready_pairs.append(f"{t}__{h}:{n}")

        ready = True
        reason = "ok"
        if latest_we is None:
            ready = False
            reason = "no_windows"
        elif age_days is not None and int(age_days) > int(inputs.max_age_days):
            ready = False
            reason = "stale_by_window_end_age"
        elif not ready_pairs:
            ready = False
            reason = "too_few_windows_per_trader"

        trader_credibility = _build_trader_credibility_summary(
            posteriors=posteriors,
            trader_types=trader_types,
            horizons=horizons,
            min_windows_per_trader=int(inputs.min_windows_per_trader),
        )
        return {
            "window_end_latest": str(latest_we) if latest_we else None,
            "window_start": str(window_ends[-1]) if window_ends else None,
            "window_ends_used": list(window_ends),
            "posteriors": dict(posteriors),
            "trader_credibility_summary": trader_credibility,
            "regime_conditional_credibility": _build_regime_summary(regime_samples),
            "rebalance_evidence_thresholds": _build_rebalance_evidence_thresholds(
                posteriors=posteriors,
                trader_types=trader_types,
                horizons=horizons,
                min_windows_per_trader=int(inputs.min_windows_per_trader),
            ),
            "diagnostics": {
                "age_days": int(age_days) if age_days is not None else None,
                "n_windows": int(len(window_ends)),
                "ready": bool(ready),
                "reason": str(reason),
                "insufficient_windows": list(missing)[:200],
                "ready_windows": list(ready_pairs)[:200],
                "ready_horizons": sorted(
                    {
                        int(str(item).split("__", 1)[1].split(":", 1)[0])
                        for item in ready_pairs
                        if "__" in str(item)
                    }
                ),
            },
        }

    governed_out = _build("governed", window_ends_governed, samples_governed, samples_by_regime_governed)
    paper_out = _build("paper", window_ends_paper, samples_paper, samples_by_regime_paper)

    # Evidence mode summary (overall; human review).
    evidence_mode_overall = (
        evidence_modes_all[0]
        if evidence_modes_all and len(set(evidence_modes_all)) == 1
        else "mixed"
        if evidence_modes_all
        else "unknown"
    )

    ed = str(inputs.edge_definition or "").strip().lower() or "excess_vs_equal_weight"
    if ed == "absolute_total_return":
        label_def = "edge = candidate.total_return (net after costs; from offline_eval_history)"
    else:
        # Default / contract v1
        label_def = "edge = candidate.total_return - baseline.equal_weight.total_return (net after costs; from offline_eval_history)"

    governed_trader_credibility = (
        governed_out.get("trader_credibility_summary")
        if isinstance(governed_out.get("trader_credibility_summary"), dict)
        else {}
    )
    governed_trader_rows = (
        governed_trader_credibility.get("by_trader")
        if isinstance(governed_trader_credibility.get("by_trader"), dict)
        else {}
    )
    governed_traders_ready_count = sum(
        1
        for row in governed_trader_rows.values()
        if isinstance(row, dict) and int(row.get("ready_horizons") or 0) > 0
    )

    out: dict[str, Any] = {
        "schema_id": "position_sizing_posterior_v1",
        "schema_version": 1,
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "inputs": {
            "offline_eval_history_dir": str(hist_dir).replace("\\", "/"),
            "max_windows": int(inputs.max_windows),
            "retention_days": int(inputs.retention_days),
            "horizons_days": [int(x) for x in horizons],
            "trader_types": list(trader_types),
            "min_windows_per_trader": int(inputs.min_windows_per_trader),
            "max_age_days": int(inputs.max_age_days),
            "evidence_mode_overall": str(evidence_mode_overall),
            "evidence_mode_default_for_missing": "real_weekly",
            "edge_definition": str(ed),
            "bayes_cfg": {
                "prior_mean": float(inputs.bayes_cfg.prior_mean),
                "prior_n": float(inputs.bayes_cfg.prior_n),
                "alpha0": float(inputs.bayes_cfg.alpha0),
                "beta0": float(inputs.bayes_cfg.beta0),
                "z_lcb": float(inputs.bayes_cfg.z_lcb),
            },
            "label_definition": str(label_def),
            "offline_eval_history_source_policy": {
                "official_like_only_for_governed": True,
                **summarize_offline_eval_history_sources(source_policy_reports),
            },
        },
        "governed": dict(governed_out),
        "paper": dict(paper_out),
        "diagnostics": {
            "status": "success" if bool(governed_out.get("diagnostics", {}).get("ready")) else "insufficient_posterior_data",
            "reason": str(governed_out.get("diagnostics", {}).get("reason") or ""),
            "ready_for_governed_enforce": bool(governed_out.get("diagnostics", {}).get("ready")),
            "ready_for_paper_enforce": bool(paper_out.get("diagnostics", {}).get("ready")),
            "windows_used": int(len(governed_out.get("window_ends_used") or [])),
            "traders_ready_count": int(governed_traders_ready_count),
            "min_windows_per_trader": int(inputs.min_windows_per_trader),
        },
    }

    if write:
        write_position_sizing_posterior_ssot(payload=out)
    return out


def write_position_sizing_posterior_ssot(*, payload: dict[str, Any]) -> None:
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    try:
        window_end = str(payload.get("governed", {}).get("window_end_latest") or payload.get("paper", {}).get("window_end_latest") or "")
    except (AttributeError, TypeError, ValueError):
        window_end = ""
    run_id = str(payload.get("generated_at") or "na").replace(":", "").replace("-", "")[:12]
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_position_sizing_posterior.json"
    OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_hist.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


__all__ = [
    "PositionSizingPosteriorInputs",
    "generate_position_sizing_posterior_report",
    "write_position_sizing_posterior_ssot",
]
