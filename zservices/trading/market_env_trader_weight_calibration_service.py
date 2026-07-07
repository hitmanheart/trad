"""
文件路径：zservices/trading/market_env_trader_weight_calibration_service.py
文件名：market_env_trader_weight_calibration_service.py
主要功能/职责：基于离线评估历史（trading_plan_offline_eval_history）与 MarketEnv 证据，
生成“MarketEnv→Trader 权重影响”的校准策略 SSOT。

设计原则（赚钱语义优先）：
- 不造假：证据不足时自然退化为 multiplier=1.0（不靠 enabled 开关）。
- 可回放：输入仅来自本地 SSOT（history + MarketEnv judge），输出落盘为 SSOT（+history）。
- 本服务只生产 policy SSOT，不直接下单；交易计划消费侧固定走 guarded apply，证据不足时自动 no-op。
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "market_env_trader_weight_policy_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "market_env_trader_weight_policy_history"
JsonDict = dict[str, object]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _json_dict(raw: Mapping[str, object]) -> JsonDict:
    return {str(key): value for key, value in raw.items()}


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_day_prefix(name: str) -> date | None:
    try:
        # expected: YYYY-MM-DD_<runid>_*.json
        d = str(name).split("_", 1)[0]
        return date.fromisoformat(d)
    except ValueError:
        return None


def _list_history_files(history_dir: Path) -> list[Path]:
    if not history_dir.exists():
        return []
    files = sorted(history_dir.glob("*_trading_plan_offline_eval.json"))
    out: list[Path] = []
    for p in files:
        if _parse_day_prefix(p.name) is None:
            continue
        out.append(p)
    return out


def _load_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return _json_dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        if not isinstance(v, (str, bytes, bytearray, int, float)):
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_dict(v: object) -> JsonDict:
    return _json_dict(v) if isinstance(v, dict) else {}


def _resolve_default_horizons() -> list[int]:
    try:
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        cfg = try_build_trading_plan_generation_config_from_ssot()
        preferred = int(getattr(cfg, "offline_eval_horizon", 25) or 25)
        if preferred > 0:
            return [preferred]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass
    return [25]


@dataclass(frozen=True)
class TraderEnvStats:
    sample_count: int
    mean_advantage: float
    evidence_quality_mean: float
    data_quality_mean: float


def _get_market_env_key_for_date(as_of_date: str) -> tuple[str, JsonDict]:
    # Reuse the canonical MarketEnv evidence logic (local-only, deterministic).
    from zservices.trading.trading_plan_generation_service import try_get_market_env_evidence

    ev = try_get_market_env_evidence(as_of_date=str(as_of_date))
    ev_dict = _safe_dict(ev)
    if not ev_dict or str(ev_dict.get("status") or "").lower() != "success":
        return "unknown", {"status": ev_dict.get("status"), "reason": ev_dict.get("reason")}
    env = str(ev_dict.get("environment") or "").strip() or "unknown"
    return env, ev_dict


def generate_market_env_trader_weight_policy_report(
    *,
    offline_eval_history_dir: str = "runtime_data/trading_plan_offline_eval_history",
    trader_types: list[str] | None = None,
    horizons: list[int] | None = None,
    retention_days: int = 180,
    write: bool = True,
) -> JsonDict:
    """Generate MarketEnv→Trader weight policy.

    Output SSOT:
    - runtime_data/market_env_trader_weight_policy_last.json
    - runtime_data/market_env_trader_weight_policy_history/{window_end}_{runid}_market_env_trader_weight_policy.json
    """
    tt = trader_types or ["stable", "trend", "opportunistic", "explorer"]
    hz_raw = horizons or _resolve_default_horizons()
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

    hist_dir = Path(offline_eval_history_dir)
    files = _list_history_files(hist_dir)
    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()

    out: JsonDict = {
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "no_data",
        "inputs": {
            "offline_eval_history_dir": str(hist_dir).replace("\\", "/"),
            "file_count": int(len(files)),
            "trader_types": list(tt),
            "horizons": list(hz),
            "horizon_mode": "fair_window_preferred_only" if horizons is None else "explicit_request",
        },
        "quality": {
            "status": "no_data",
            "source_type": "governed_safe_offline_eval_history",
            "source_history_dir": str(hist_dir).replace("\\", "/"),
            "window_end_latest": None,
            "window_count": 0,
            "environment_count": 0,
            "sample_count_total": 0,
            "sample_count_by_environment": {},
            "sample_count_by_trader": {},
            "min_sample_count_by_trader": 0,
            "coverage": {
                "trader_types_expected": list(tt),
                "horizons_expected": list(hz),
            },
            "producer_contract": "market_env_trader_weight_policy_quality_v1",
        },
        "policy": {"by_environment": {}},
    }
    if not files:
        if write:
            _safe_write_json(OUT_LAST, out)
        return out

    # Accumulate per-env/per-trader samples.
    samples: dict[str, dict[str, list[tuple[float, float, float]]]] = {}
    window_ends: list[str] = []
    env_evidence_by_window_end: dict[str, JsonDict] = {}

    for p in files:
        payload = _load_json(p)
        if not isinstance(payload, dict):
            continue
        we = str(payload.get("window_end") or "").strip()
        if not we:
            continue
        results = _safe_dict(payload.get("results"))
        if not results:
            continue

        env_key, ev = _get_market_env_key_for_date(we)
        env_evidence_by_window_end[we] = ev
        window_ends.append(we)

        for tr in tt:
            score_sum = 0.0
            weight_sum = 0.0
            attempted_w = 0.0
            success_w = 0.0
            dq_sum = 0.0
            dq_w_sum = 0.0

            for h in hz:
                if int(h) not in horizon_weights:
                    continue
                key = f"{tr}__{int(h)}"
                per = results.get(key)
                if not isinstance(per, dict) or not per:
                    continue
                w_h = float(horizon_weights.get(int(h), 0.0))
                attempted_w += w_h

                cand = _safe_dict(per.get("candidate"))
                base = _safe_dict(per.get("baselines"))
                eq_blk = _safe_dict(base.get("equal_weight"))

                cand_m = _safe_dict(cand.get("metrics"))
                eq_m = _safe_dict(eq_blk.get("metrics"))
                if not (cand_m.get("success") is True and eq_m.get("success") is True):
                    continue

                cand_ret = _safe_float(cand_m.get("total_return"))
                eq_ret = _safe_float(eq_m.get("total_return"))
                if cand_ret is None or eq_ret is None:
                    continue

                delta_ret = float(cand_ret - eq_ret)
                # Keep the signal simple here; the goal is to learn if MarketEnv conditioning
                # is useful at all. More complex objectives can evolve later with evidence.
                raw = 0.5 + max(-0.5, min(0.5, delta_ret))
                raw = float(max(0.05, min(1.0, raw)))

                score_sum += raw * w_h
                weight_sum += w_h
                success_w += w_h

                drop_ratio = _safe_float(per.get("universe_drop_ratio")) or 0.0
                dq = float(max(0.0, min(1.0, 1.0 - float(drop_ratio))))
                dq_sum += dq * w_h
                dq_w_sum += w_h

            if weight_sum <= 0.0:
                continue

            base_raw = float(score_sum) / float(weight_sum)
            evidence_quality = float(success_w) / float(attempted_w) if attempted_w > 0.0 else 0.0
            data_quality = float(dq_sum) / float(dq_w_sum) if dq_w_sum > 0.0 else 1.0

            # Use quality-weighted sample to reduce noisy/partial windows impact.
            advantage = float(base_raw)  # already derived from delta_ret signal
            sample_weight = float(max(0.0, evidence_quality) * max(0.0, data_quality))
            if sample_weight <= 0.0:
                continue

            samples.setdefault(env_key, {}).setdefault(str(tr), []).append(
                (float(advantage), float(evidence_quality), float(data_quality))
            )

    window_ends = sorted(set([str(x) for x in window_ends if str(x)]))
    if not window_ends:
        if write:
            _safe_write_json(OUT_LAST, out)
        return out

    latest_we = window_ends[-1]
    out["window_end_latest"] = str(latest_we)
    out["market_env_latest"] = env_evidence_by_window_end.get(latest_we)
    quality = _safe_dict(out.get("quality"))
    quality["window_end_latest"] = str(latest_we)
    quality["window_count"] = int(len(window_ends))

    policy_by_env: JsonDict = {}
    sample_count_by_env: dict[str, int] = {}
    sample_count_by_trader: dict[str, int] = {str(tr): 0 for tr in tt}
    for env_key, by_trader in sorted(samples.items(), key=lambda x: str(x[0])):
        stats: dict[str, TraderEnvStats] = {}
        means: dict[str, float] = {}
        confs: dict[str, float] = {}

        # Compute mean advantage per trader in this env bucket.
        max_n = 0
        for tr in tt:
            rows = by_trader.get(str(tr)) or []
            if not rows:
                continue
            max_n = max(max_n, len(rows))
        for tr in tt:
            rows = by_trader.get(str(tr)) or []
            if not rows:
                continue
            advs = [a for a, _eq, _dq in rows]
            eqs = [_eq for _a, _eq, _dq in rows]
            dqs = [_dq for _a, _eq, _dq in rows]
            mean_adv = float(sum(advs) / float(len(advs))) if advs else 0.0
            stats[str(tr)] = TraderEnvStats(
                sample_count=int(len(rows)),
                mean_advantage=float(mean_adv),
                evidence_quality_mean=float(sum(eqs) / float(len(eqs))) if eqs else 0.0,
                data_quality_mean=float(sum(dqs) / float(len(dqs))) if dqs else 0.0,
            )
            sample_count_by_env[str(env_key)] = int(sample_count_by_env.get(str(env_key), 0) + len(rows))
            sample_count_by_trader[str(tr)] = int(sample_count_by_trader.get(str(tr), 0) + len(rows))
            means[str(tr)] = float(mean_adv)
            # Data-driven confidence: relative sample size × quality.
            base_conf = float(len(rows)) / float(max(1, max_n)) if max_n > 0 else 0.0
            confs[str(tr)] = float(
                max(0.0, min(1.0, base_conf * stats[str(tr)].evidence_quality_mean * stats[str(tr)].data_quality_mean))
            )

        if not means:
            continue

        mean_all = float(sum(means.values()) / float(len(means)))
        centered = {k: float(v - mean_all) for k, v in means.items()}
        spread = max([abs(v) for v in centered.values()]) if centered else 0.0
        multipliers: dict[str, float] = {}

        if spread <= 1e-12:
            multipliers = {str(tr): 1.0 for tr in tt}
        else:
            for tr in tt:
                c = float(centered.get(str(tr), 0.0))
                conf = float(confs.get(str(tr), 0.0))
                # Natural fallback: when conf→0 or c≈0, multiplier→1.0
                multipliers[str(tr)] = float(math.exp((c / float(spread)) * conf))

        policy_by_env[str(env_key)] = {
            "traders": {
                k: {
                    "sample_count": int(v.sample_count),
                    "mean_advantage": float(v.mean_advantage),
                    "evidence_quality_mean": float(v.evidence_quality_mean),
                    "data_quality_mean": float(v.data_quality_mean),
                    "confidence": float(confs.get(k, 0.0)),
                }
                for k, v in stats.items()
            },
            "multipliers": dict(multipliers),
            "note": "monitoring_only; multipliers are evidence-derived and auto-shrink to 1.0 when data is weak",
        }

    out["status"] = "ok" if policy_by_env else "no_data"
    policy = _safe_dict(out.get("policy"))
    policy["by_environment"] = policy_by_env
    out["policy"] = policy

    present_counts = [int(sample_count_by_trader.get(str(tr), 0)) for tr in tt]
    min_count = min(present_counts) if present_counts else 0
    quality["status"] = "ok" if policy_by_env else "no_data"
    quality["environment_count"] = int(len(policy_by_env))
    quality["sample_count_total"] = int(sum(sample_count_by_env.values()))
    quality["sample_count_by_environment"] = dict(sample_count_by_env)
    quality["sample_count_by_trader"] = dict(sample_count_by_trader)
    quality["min_sample_count_by_trader"] = int(min_count)
    quality["all_expected_traders_have_samples"] = bool(all(int(x) > 0 for x in present_counts)) if present_counts else False
    quality["no_future_data_policy"] = "producer_uses_offline_eval_window_end_and_consumer_checks_window_end_latest_lag"
    quality["noop_meaning"] = "consumer_keeps_existing_weights_when_quality_or_freshness_is_not_usable"
    out["quality"] = quality

    # Cleanup history (best-effort).
    if retention_days > 0:
        try:
            from datetime import timedelta

            cutoff = date.today() - timedelta(days=int(retention_days))
        except (TypeError, ValueError, OverflowError):
            cutoff = None
        try:
            if cutoff and OUT_HIST_DIR.exists():
                for p in OUT_HIST_DIR.glob("*_market_env_trader_weight_policy.json"):
                    d = _parse_day_prefix(p.name)
                    if d is not None and d < cutoff:
                        try:
                            p.unlink()
                        except OSError:
                            continue
        except (OSError, TypeError, ValueError):
            pass

    if write:
        _safe_write_json(OUT_LAST, out)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{latest_we}_{run_id}_market_env_trader_weight_policy.json"
        _safe_write_json(hist_path, out)
        artifacts = _safe_dict(out.get("artifacts"))
        artifacts["last"] = str(OUT_LAST).replace("\\", "/")
        artifacts["history"] = str(hist_path).replace("\\", "/")
        out["artifacts"] = artifacts

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_market_env_trader_weight_policy_report",
]
