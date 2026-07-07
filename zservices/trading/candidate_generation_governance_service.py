"""CandidateGeneration shadow 治理服务（最小实现，fail-fast + 显式输出）。

约束：
- 该模块的首要目标是补齐 DataUpdateScheduler 的导入链路，避免运行时 ImportError；
- 不做“静默降级”：当无法评估/样本不足时，返回显式 decision（含原因/证据/指标）；
- 默认不自动晋升（避免在缺乏收益评估口径时引入不可控行为变更），仅在显式参数触发时才写入注册表。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from zservices.trading.candidate_generation_config.index_service import CandidateGenerationConfigRegistry

JsonDict = dict[str, object]


@dataclass
class CandidateGenerationGovernanceDecision:
    action: str
    reason: str
    current_version_id: str | None
    challenger_version_id: str | None
    promoted: bool
    policy_version_id: str
    metrics: JsonDict
    evidence: JsonDict

    def to_dict(self) -> JsonDict:
        return {
            "action": self.action,
            "reason": self.reason,
            "current_version_id": self.current_version_id,
            "challenger_version_id": self.challenger_version_id,
            "promoted": bool(self.promoted),
            "policy_version_id": self.policy_version_id,
            "metrics": dict(self.metrics),
            "evidence": dict(self.evidence),
        }


def _parse_iso_date(value: str) -> date:
    if not value or not isinstance(value, str):
        raise ValueError("as_of_date must be a non-empty ISO date string")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid as_of_date: {value!r}") from exc


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _float_or_none(value: object) -> float | None:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _extract_candidate_symbols_by_trader(payload: object) -> dict[str, list[str]]:
    data = _json_dict(payload)
    by_trader = data.get("candidate_symbols_by_trader")
    if not isinstance(by_trader, dict):
        return {}
    result: dict[str, list[str]] = {}
    for k, v in by_trader.items():
        if isinstance(v, list):
            result[str(k)] = [str(x) for x in v if str(x).strip()]
    return result


def _jaccard(a: list[str], b: list[str]) -> float:
    sa = set([str(x) for x in a if str(x).strip()])
    sb = set([str(x) for x in b if str(x).strip()])
    if not sa and not sb:
        return 1.0
    denom = len(sa | sb)
    return (len(sa & sb) / denom) if denom else 0.0


def _normalise_close_df(df: object) -> pd.DataFrame:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    work = df.copy()
    if "date" in work.columns:
        work["date"] = pd.to_datetime(work["date"], errors="coerce")
        work = work.dropna(subset=["date"]).set_index("date")
    elif "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        work = work.dropna(subset=["trade_date"]).set_index("trade_date")
    elif "timestamp" in work.columns:
        work["timestamp"] = pd.to_datetime(work["timestamp"], errors="coerce")
        work = work.dropna(subset=["timestamp"]).set_index("timestamp")
    else:
        if not isinstance(work.index, pd.DatetimeIndex):
            return pd.DataFrame()

    try:
        work.index = pd.to_datetime(work.index, errors="coerce").normalize()
        valid_index_mask = pd.notna(work.index)
        work = work.loc[valid_index_mask]
    except (TypeError, ValueError):
        return pd.DataFrame()

    if "close" not in work.columns:
        return pd.DataFrame()
    work["close"] = pd.to_numeric(work["close"], errors="coerce")
    work = work.dropna(subset=["close"]).sort_index()
    return work


def _evaluate_candidate_returns(
    *,
    symbols: list[str],
    as_of_date: str,
    horizon_days: int,
    top_k: int,
    cache: dict[str, pd.DataFrame],
) -> JsonDict:
    """对候选集合计算真实 forward return 指标（无行情则丢弃并计数）。"""
    sym_list = [str(s).strip() for s in (symbols or []) if str(s).strip()][: int(top_k)]
    if not sym_list:
        return {
            "eval_count": 0,
            "drop_count": 0,
            "avg_return": None,
            "hit_rate": None,
            "p50": None,
            "p90": None,
        }

    try:
        base_ts = pd.Timestamp(as_of_date).normalize()
    except (TypeError, ValueError):
        return {
            "eval_count": 0,
            "drop_count": len(sym_list),
            "avg_return": None,
            "hit_rate": None,
            "p50": None,
            "p90": None,
        }

    from zinfra.persistence.unified_data_manager import get_unified_data_manager

    mgr = get_unified_data_manager()

    returns: list[float] = []
    drop = 0
    start = (base_ts - pd.Timedelta(days=120)).strftime("%Y-%m-%d")
    end = (base_ts + pd.Timedelta(days=max(7, int(horizon_days) + 30))).strftime("%Y-%m-%d")

    for sym in sym_list:
        df = cache.get(sym)
        if df is None:
            try:
                raw = mgr.get_stock_data(symbol=str(sym), start_date=start, end_date=end)
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                raw = None
            df = _normalise_close_df(raw)
            cache[sym] = df

        if df is None or df.empty:
            drop += 1
            continue

        try:
            pos0 = int(df.index.searchsorted(base_ts, side="left"))
        except (TypeError, ValueError):
            drop += 1
            continue
        pos1 = pos0 + int(horizon_days)
        if pos0 < 0 or pos0 >= len(df.index) or pos1 <= pos0 or pos1 >= len(df.index):
            drop += 1
            continue

        try:
            c0 = float(df.iloc[pos0]["close"])
            c1 = float(df.iloc[pos1]["close"])
        except (TypeError, ValueError, OverflowError):
            drop += 1
            continue
        if c0 <= 0.0:
            drop += 1
            continue
        returns.append((c1 / c0) - 1.0)

    if not returns:
        return {
            "eval_count": 0,
            "drop_count": drop,
            "avg_return": None,
            "hit_rate": None,
            "p50": None,
            "p90": None,
        }

    returns_sorted = sorted(returns)
    n = len(returns_sorted)
    avg_ret = float(sum(returns_sorted) / n)
    hit_rate = float(sum(1 for r in returns_sorted if r > 0.0) / n)
    p50 = float(returns_sorted[int(0.5 * (n - 1))])
    p90 = float(returns_sorted[int(0.9 * (n - 1))])
    return {
        "eval_count": int(n),
        "drop_count": int(drop),
        "avg_return": avg_ret,
        "hit_rate": hit_rate,
        "p50": p50,
        "p90": p90,
    }


def _list_candidate_history_dates(
    *,
    history_dir: str,
    current_version_id: str,
    challenger_version_id: str,
) -> list[date]:
    if not os.path.isdir(history_dir):
        return []

    dates: list[date] = []
    for name in os.listdir(history_dir):
        # 例：
        # 2025-01-01_candidate_symbols_by_trader__baseline.json
        # 2025-01-01_candidate_symbols_by_trader__shadow_challenger.json
        if not name.endswith(".json"):
            continue
        if (
            f"__{current_version_id}.json" not in name
            and f"__shadow_{challenger_version_id}.json" not in name
        ):
            continue
        prefix = name.split("_", 1)[0]
        try:
            dates.append(date.fromisoformat(prefix))
        except ValueError:
            continue
    return sorted(set(dates))


def _load_history_payload(history_dir: str, filename: str) -> JsonDict | None:
    path = os.path.join(history_dir, filename)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return _json_dict(data)


def evaluate_and_maybe_promote_candidate_generation(
    *,
    as_of_date: str,
    env_tag: str,
    horizon_days: int = 5,
    lookback_calendar_days: int = 45,
    min_samples: int = 15,
    dry_run: bool = False,
    force_promote: bool = False,
    min_avg_jaccard_to_promote: float | None = None,
    enable_return_eval: bool = False,
    eval_top_k: int = 50,
    registry: CandidateGenerationConfigRegistry | None = None,
    registry_base_dir: str | None = None,
) -> CandidateGenerationGovernanceDecision:
    """评估 CandidateGeneration current vs challenger（shadow）并按规则决定是否晋升。

    当前最小实现侧重“显式可回放”，不默认晋升：
    - 读取 `runtime_data/candidate_history/` 中由 scheduler 生成的版本化快照；
    - 计算候选集合重叠度（Jaccard）等基础指标；
    - 若样本不足，返回显式 HOLD；
    - 仅当 force_promote 或提供 min_avg_jaccard_to_promote 且满足阈值时，
      才会写入注册表交换 current/challenger。
    """
    from zservices.trading.candidate_generation_config.index_service import (
        CandidateGenerationConfigRegistry,
        get_candidate_generation_config_registry,
    )

    as_of = _parse_iso_date(str(as_of_date))
    if not env_tag:
        raise ValueError("env_tag is required")
    if int(horizon_days) <= 0:
        raise ValueError("horizon_days must be > 0")
    if int(lookback_calendar_days) <= 0:
        raise ValueError("lookback_calendar_days must be > 0")
    if int(min_samples) <= 0:
        raise ValueError("min_samples must be > 0")
    if int(eval_top_k) <= 0:
        raise ValueError("eval_top_k must be > 0")

    if registry is None:
        if registry_base_dir is not None:
            registry = CandidateGenerationConfigRegistry(base_dir=str(registry_base_dir))
        else:
            registry = get_candidate_generation_config_registry(bootstrap=True)

    if not hasattr(registry, "ensure_bootstrap_defaults"):
        raise TypeError("registry must be a CandidateGenerationConfigRegistry-like object")

    registry.ensure_bootstrap_defaults(env_tag=str(env_tag))
    current = registry.get_current(str(env_tag)) or {}
    challenger = registry.get_challenger(str(env_tag)) or {}
    current_version_id = current.get("version_id")
    challenger_version_id = challenger.get("version_id")
    if not current_version_id or not challenger_version_id:
        raise RuntimeError("candidate generation registry missing current/challenger version_id")

    current_version_id = str(current_version_id)
    challenger_version_id = str(challenger_version_id)

    if current_version_id == challenger_version_id:
        return CandidateGenerationGovernanceDecision(
            action="NOOP",
            reason="current_and_challenger_same",
            current_version_id=current_version_id,
            challenger_version_id=challenger_version_id,
            promoted=False,
            policy_version_id="cg_governance_v0",
            metrics={},
            evidence={"env_tag": str(env_tag), "as_of_date": str(as_of_date)},
        )

    base_dir = str(getattr(registry, "base_dir", registry_base_dir or "runtime_data"))
    history_dir = os.path.join(base_dir, "candidate_history")

    start = as_of - timedelta(days=int(lookback_calendar_days))
    available_dates = _list_candidate_history_dates(
        history_dir=history_dir,
        current_version_id=current_version_id,
        challenger_version_id=challenger_version_id,
    )
    window_dates = [d for d in available_dates if start <= d <= as_of]

    per_day: list[JsonDict] = []
    missing_pairs: list[str] = []
    return_eval_errors: list[str] = []

    ret_cache: dict[str, pd.DataFrame] = {}
    for d in window_dates:
        ds = d.isoformat()
        current_name = f"{ds}_candidate_symbols_by_trader__{current_version_id}.json"
        shadow_name = f"{ds}_candidate_symbols_by_trader__shadow_{challenger_version_id}.json"
        cur_payload = _load_history_payload(history_dir, current_name)
        sh_payload = _load_history_payload(history_dir, shadow_name)
        if cur_payload is None or sh_payload is None:
            missing_pairs.append(ds)
            continue
        cur_by_trader = _extract_candidate_symbols_by_trader(cur_payload)
        sh_by_trader = _extract_candidate_symbols_by_trader(sh_payload)
        traders = sorted(set(cur_by_trader.keys()) | set(sh_by_trader.keys()))
        by_trader_metrics: JsonDict = {}
        for t in traders:
            a = cur_by_trader.get(t) or []
            b = sh_by_trader.get(t) or []
            item: JsonDict = {
                "current_count": len(a),
                "challenger_count": len(b),
                "jaccard": _jaccard(a, b),
            }
            if enable_return_eval:
                try:
                    item["return_eval"] = {
                        "current": _evaluate_candidate_returns(
                            symbols=a,
                            as_of_date=ds,
                            horizon_days=int(horizon_days),
                            top_k=int(eval_top_k),
                            cache=ret_cache,
                        ),
                        "challenger": _evaluate_candidate_returns(
                            symbols=b,
                            as_of_date=ds,
                            horizon_days=int(horizon_days),
                            top_k=int(eval_top_k),
                            cache=ret_cache,
                        ),
                    }
                except (
                    RuntimeError,
                    OSError,
                    TypeError,
                    ValueError,
                    KeyError,
                    AttributeError,
                ) as exc:  # pragma: no cover - defensive
                    return_eval_errors.append(f"{ds}:{t}:{exc!s}")
            by_trader_metrics[str(t)] = item
        per_day.append({"date": ds, "by_trader": by_trader_metrics})

    sample_count = len(per_day)
    avg_jaccard: float | None = None
    if per_day:
        vals: list[float] = []
        for item in per_day:
            for m in _json_dict(item.get("by_trader")).values():
                j = _json_dict(m).get("jaccard")
                j_float = _float_or_none(j)
                if j_float is not None:
                    vals.append(j_float)
        if vals:
            avg_jaccard = sum(vals) / len(vals)

    metrics: JsonDict = {
        "sample_count": sample_count,
        "avg_jaccard": avg_jaccard,
        "window_start": start.isoformat(),
        "window_end": as_of.isoformat(),
        "per_day": per_day,
    }
    evidence: JsonDict = {
        "env_tag": str(env_tag),
        "as_of_date": str(as_of_date),
        "history_dir": history_dir,
        "missing_pair_dates": missing_pairs,
        "return_eval": {
            "enabled": bool(enable_return_eval),
            "horizon_days": int(horizon_days),
            "eval_top_k": int(eval_top_k),
            "errors": return_eval_errors,
        },
        "note": "v0 仅计算候选集合差异指标；未实现收益评估口径，因此默认不自动晋升。",
    }

    if sample_count < int(min_samples):
        return CandidateGenerationGovernanceDecision(
            action="HOLD",
            reason="insufficient_samples",
            current_version_id=current_version_id,
            challenger_version_id=challenger_version_id,
            promoted=False,
            policy_version_id="cg_governance_v0",
            metrics=metrics,
            evidence=evidence,
        )

    if dry_run:
        return CandidateGenerationGovernanceDecision(
            action="DRY_RUN_HOLD",
            reason="dry_run_no_write",
            current_version_id=current_version_id,
            challenger_version_id=challenger_version_id,
            promoted=False,
            policy_version_id="cg_governance_v0",
            metrics=metrics,
            evidence=evidence,
        )

    should_promote = bool(force_promote)
    if (min_avg_jaccard_to_promote is not None) and (avg_jaccard is not None):
        should_promote = should_promote or (avg_jaccard >= float(min_avg_jaccard_to_promote))

    if should_promote:
        if dry_run:
            return CandidateGenerationGovernanceDecision(
                action="DRY_RUN_PROMOTE",
                reason="explicit_promotion_triggered_but_dry_run",
                current_version_id=current_version_id,
                challenger_version_id=challenger_version_id,
                promoted=False,
                policy_version_id="cg_governance_v0",
                metrics=metrics,
                evidence=evidence,
            )

        _swap_registry_current_and_challenger(base_dir=base_dir, env_tag=str(env_tag))
        return CandidateGenerationGovernanceDecision(
            action="PROMOTE",
            reason="explicit_promotion_triggered",
            current_version_id=current_version_id,
            challenger_version_id=challenger_version_id,
            promoted=True,
            policy_version_id="cg_governance_v0",
            metrics=metrics,
            evidence=evidence,
        )

    return CandidateGenerationGovernanceDecision(
        action="HOLD",
        reason="policy_v0_no_performance_eval",
        current_version_id=current_version_id,
        challenger_version_id=challenger_version_id,
        promoted=False,
        policy_version_id="cg_governance_v0",
        metrics=metrics,
        evidence=evidence,
    )


def _swap_registry_current_and_challenger(*, base_dir: str, env_tag: str) -> None:
    if not base_dir:
        raise ValueError("base_dir is required")
    if not env_tag:
        raise ValueError("env_tag is required")
    safe = (env_tag or "global").replace("/", "_")
    path = os.path.join(str(base_dir), f"candidate_generation_registry__{safe}.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"candidate generation registry file not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise RuntimeError("candidate generation registry file must be a dict json")
    cur = data.get("current")
    ch = data.get("challenger")
    if not isinstance(cur, dict) or not isinstance(ch, dict):
        raise RuntimeError("candidate generation registry missing current/challenger")
    data["current"], data["challenger"] = ch, cur
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


__all__ = [
    "CandidateGenerationGovernanceDecision",
    "evaluate_and_maybe_promote_candidate_generation",
]
