"""
文件路径：zservices/trading/score_return_calibration_service.py
文件名：score_return_calibration_service.py
文件职责：Score->Return 校准报告（facts-only）。

目标（赚钱语义）：
- 把 `当日信号的可解释分数（例如 policy_entry_score）` 校准为 `扣费后期望收益 + 不确定性`，
  供后续 switch_value_gate / exit_policy / learned_urgency 等模块复用；
- 只读本地 SSOT（计划文件 + 本地行情 + 交易日历），不触网取数；
- 产出研究证据，不自动改写生产配置；默认只返回内存报告，旧全局 last/history 仅供显式兼容迁移。

重要约束：
- fail-closed：证据不足（样本不足 / stale）时，报告必须显式标记为不可用于 governed/enforce；
- 口径明确：收益口径、成本假设、时间窗口（window_end 列表）必须写入报告。
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol, cast, runtime_checkable

import pandas as pd

from zservices.governance.version_control import get_git_commit_hash
from zservices.trading.offline_eval_history_source_policy import (
    is_formal_artifact_identity,
    resolve_offline_eval_artifact_identity,
)
from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "score_return_calibration_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "score_return_calibration_history"
GOVERNED_SAFE_EVIDENCE_MODES = {"real_weekly", "replay_weekly"}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class TradingCalendarLike(Protocol):
    def get_trading_dates(self, start_date: str, end_date: str) -> list[str]: ...


@runtime_checkable
class StockDataManagerLike(Protocol):
    def load_stock_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame | None: ...


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_day_prefix(name: str) -> date | None:
    try:
        d = str(name).split("_", 1)[0]
        return date.fromisoformat(d)
    except ValueError:
        return None


def _list_offline_eval_history_files(history_dir: Path) -> list[Path]:
    if not history_dir.exists():
        return []
    files = sorted(history_dir.glob("*_trading_plan_offline_eval.json"))
    out: list[Path] = []
    for p in files:
        if _parse_day_prefix(p.name) is None:
            continue
        out.append(p)
    return out


def _load_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _try_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        if not isinstance(v, (str, bytes, bytearray, int, float)):
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_zero(v: object) -> int:
    try:
        if v is None or v == "":
            return 0
        return int(float(str(v).strip()))
    except (TypeError, ValueError, OverflowError):
        return 0


def _safe_list(v: object) -> list[object]:
    return list(v) if isinstance(v, list) else []


def _safe_dict(v: object) -> JsonDict:
    return cast(JsonDict, v) if isinstance(v, dict) else {}


def _json_bucket(payload: JsonDict, key: str) -> JsonDict:
    value = payload.get(key)
    if isinstance(value, dict):
        return cast(JsonDict, value)
    bucket: JsonDict = {}
    payload[key] = bucket
    return bucket


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, float(x))))


def _plan_path_for(*, plan_root: Path, window_end: str, trader_type: str) -> Path:
    if str(trader_type) == "default":
        day_dir = plan_root / str(window_end)
        resolved = resolve_current_formal_team_plan_path(day_dir)
        if resolved is not None:
            return resolved
        return day_dir / "trading_plan_final.json"
    return plan_root / str(window_end) / f"trading_plan_{str(trader_type)}.json"


def _norm_path_str(v: object) -> str:
    return str(v or "").strip().replace("\\", "/")


def _append_unique(xs: list[str], v: object) -> None:
    s = _norm_path_str(v)
    if s and s not in xs:
        xs.append(s)


def _extract_signals(payload: JsonDict) -> JsonRows:
    raw = payload.get("signals")
    if not isinstance(raw, list):
        return []
    return [dict(x) for x in raw if isinstance(x, dict)]


def _pick_score_from_signal(
    signal: JsonDict,
    *,
    score_fields: list[str],
) -> tuple[float, str] | None:
    for k in score_fields:
        v = _try_float(signal.get(k))
        if v is None:
            continue
        return float(v), str(k)
    return None


def _is_policy_hold_carry_forward_without_score(
    signal: JsonDict,
    *,
    score_fields: list[str],
) -> bool:
    """Return True for policy carry-forward rows that should not enter score calibration.

    人话：
    - 这类记录表达的是 `交易政策把原本 0 仓位/无信号的标的继续留在组合里`；
    - 它不是一个可回放的 `模型入场打分` 样本；
    - 若把它硬塞进 score->return 校准，只会制造大量 missing_score 噪音。
    """
    if not isinstance(signal, dict):
        return False
    source_traders = _safe_list(signal.get("source_traders"))
    tags = {str(x).strip() for x in source_traders if str(x).strip()}
    if "policy_hold_carry_forward" not in tags:
        return False
    if _pick_score_from_signal(signal, score_fields=score_fields) is not None:
        return False
    original_target = _try_float(signal.get("policy_original_target_position")) or 0.0
    return abs(float(original_target)) <= 1e-12


def _resolve_next_trading_day(*, cal: TradingCalendarLike, day: str) -> str | None:
    """Return the next trading day after `day` (T+1)."""
    try:
        d0 = date.fromisoformat(str(day))
    except ValueError:
        return None
    # Search a small forward window; trading calendar is local-file only.
    end = (d0 + timedelta(days=45)).isoformat()
    days = cal.get_trading_dates(str(day), str(end))
    if not isinstance(days, list) or not days:
        return None
    ds = [str(x) for x in days if isinstance(x, str) and x]
    if not ds:
        return None
    if str(day) in ds:
        idx = ds.index(str(day))
        return ds[idx + 1] if idx + 1 < len(ds) else None
    # If day is not a trading day (e.g. backfill dir), take the first trading day after it.
    return ds[0]


def _add_trading_days(*, cal: TradingCalendarLike, day: str, n: int) -> str | None:
    """Return the trading day that is `n` trading days after `day` (day itself is n=0)."""
    n2 = int(n)
    if n2 <= 0:
        return str(day)
    try:
        d0 = date.fromisoformat(str(day))
    except (TypeError, ValueError):
        return None
    # Avoid overshooting calendar coverage: try progressively larger windows until we have enough trading days.
    # Typical rules of thumb:
    # - 20 trading days ~= 30-40 calendar days
    # - 60 trading days ~= 90-110 calendar days
    spans = [
        int(max(30, n2 * 2 + 15)),
        int(max(60, n2 * 3 + 30)),
        int(max(120, n2 * 5 + 60)),
    ]
    for span in spans:
        end = (d0 + timedelta(days=int(span))).isoformat()
        days = cal.get_trading_dates(str(day), str(end))
        if not isinstance(days, list) or not days:
            continue
        ds = [str(x) for x in days if isinstance(x, str) and x]
        if not ds:
            continue
        if str(day) not in ds:
            # If `day` is not a trading day, start from the first trading day in range.
            base = ds[0]
            return _add_trading_days(cal=cal, day=base, n=n2)
        idx = ds.index(str(day))
        j = idx + n2
        if j < len(ds):
            return ds[j]
    return None


def _extract_price_row(df: pd.DataFrame, *, day: str) -> pd.Series | None:
    if df is None or df.empty:
        return None
    d = pd.to_datetime(str(day), errors="coerce")
    if pd.isna(d):
        return None
    # Preferred: explicit date column (some loaders keep it as a column).
    if "date" in df.columns:
        sub = df[df["date"] == d]
        if sub.empty:
            return None
        return sub.iloc[-1]

    # Common SSOT path: DatetimeIndex named trade_date (unified manager output).
    try:
        idx = getattr(df, "index", None)
        if isinstance(idx, pd.DatetimeIndex):
            if d not in idx:
                return None
            row = df.loc[d]
            # When duplicate index exists, loc returns a DataFrame.
            if isinstance(row, pd.DataFrame):
                return row.iloc[-1]
            return row
    except (KeyError, TypeError, ValueError, AttributeError):
        return None

    return None


def _get_open_close(df: pd.DataFrame, *, entry_day: str, exit_day: str) -> tuple[float | None, float | None]:
    r0 = _extract_price_row(df, day=str(entry_day))
    r1 = _extract_price_row(df, day=str(exit_day))
    if r0 is None or r1 is None:
        return None, None
    o = _try_float(r0.get("open"))
    c = _try_float(r1.get("close"))
    return o, c


def _bucket_id(lo: float, hi: float, *, is_last: bool) -> str:
    if is_last:
        return f"[{lo:.2f},{hi:.2f}]"
    return f"[{lo:.2f},{hi:.2f})"


def _ready_horizons_from_samples(*, samples_by_horizon: dict[str, int], min_total_samples: int) -> list[int]:
    ready: list[int] = []
    threshold = int(max(1, min_total_samples))
    for k, v in sorted((samples_by_horizon or {}).items(), key=lambda item: int(item[0])):
        try:
            horizon = int(k)
            n = int(v or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if n >= threshold:
            ready.append(int(horizon))
    return ready


def _summarize_bucket(values: list[float]) -> JsonDict:
    if not values:
        return {"n_samples": 0}
    vs = [float(x) for x in values if isinstance(x, (int, float)) and math.isfinite(float(x))]
    if not vs:
        return {"n_samples": 0}
    vs.sort()
    n = int(len(vs))
    mean = float(sum(vs) / float(n))
    p50 = float(vs[int(round((n - 1) * 0.50))])
    p10 = float(vs[int(round((n - 1) * 0.10))])
    p90 = float(vs[int(round((n - 1) * 0.90))])
    # Uncertainty: simple and stable; consumers can evolve later.
    var = float(sum((x - mean) ** 2 for x in vs) / float(max(1, n - 1))) if n >= 2 else 0.0
    std = float(var**0.5)
    se = float(std / float(n**0.5)) if n >= 2 else None
    return {
        "n_samples": int(n),
        "expected_net_return_mean": float(mean),
        "expected_net_return_p50": float(p50),
        "expected_net_return_p10": float(p10),
        "expected_net_return_p90": float(p90),
        "uncertainty_std": float(std),
        "uncertainty_se": float(se) if se is not None else None,
    }


@dataclass(frozen=True)
class ScoreReturnCalibrationInputs:
    offline_eval_history_dir: str
    plan_root: str = "reports/trader_plans"
    trader_types: list[str] | None = None
    horizons_days: list[int] | None = None
    # When set, build calibration using only evidence with window_end <= as_of_date.
    # Human meaning: "simulate what we could have known at that time" (avoid look-ahead in offline replay).
    as_of_date: str | None = None
    # Only calibrate one score semantics per trader_type to avoid "口径脑裂".
    score_fields_default_plan: list[str] | None = None
    score_fields_other_plans: list[str] | None = None
    bucket_edges: list[float] | None = None
    retention_days: int = 180
    max_windows: int = 16
    # fail-closed rules
    min_total_samples: int = 200
    # Optional lower threshold for paper/dev evidence only. None means "same as governed".
    paper_min_total_samples: int | None = None
    min_samples_per_bucket: int = 20
    max_age_days: int = 21


def generate_score_return_calibration_report(
    *,
    inputs: ScoreReturnCalibrationInputs,
    write: bool = False,
    data_manager: StockDataManagerLike | None = None,
    calendar: TradingCalendarLike | None = None,
) -> JsonDict:
    """Generate score->return calibration report (facts-only).

    Legacy compatibility output (not current SSOT):
    - runtime_data/score_return_calibration_last.json
    - runtime_data/score_return_calibration_history/{window_end}_{runid}_score_return_calibration.json
    Callers must supply an isolated history root; the global writer is retained only
    for explicitly authorized compatibility/research migration paths.
    """
    inp = inputs
    trader_types = inp.trader_types or ["default"]
    horizons = inp.horizons_days or [25]
    bucket_edges = inp.bucket_edges or [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    bucket_edges = [float(x) for x in bucket_edges if isinstance(x, (int, float))]
    bucket_edges = sorted(list(dict.fromkeys(bucket_edges)))
    if len(bucket_edges) < 2:
        bucket_edges = [0.0, 1.0]

    score_fields_default = inp.score_fields_default_plan or [
        # Prefer the explicit policy entry score (stable 0..1 scale).
        "policy_entry_score",
        # Backward compatibility for older plans.
        "team_score",
        "score",
        "confidence",
    ]
    score_fields_other = inp.score_fields_other_plans or [
        # Per-trader plans do not share a stable score semantics yet; keep fallback for future use.
        "policy_entry_score",
        "selection_score",
        "score",
        "confidence",
        "signal_strength",
    ]

    history_root = str(inp.offline_eval_history_dir or "").strip()
    if not history_root:
        raise ValueError("isolated_offline_eval_history_dir_required")
    hist_dir = Path(history_root)
    if hist_dir.as_posix().rstrip("/") == "runtime_data/trading_plan_offline_eval_history":
        raise ValueError("legacy_global_offline_eval_history_retired")
    plan_root = Path(str(inp.plan_root))

    # Calendar is required for horizon viability checks. This stays local-file only.
    if calendar is None:
        from zservices.trading.calendar_service import get_calendar_service

        calendar = get_calendar_service()

    files = _list_offline_eval_history_files(hist_dir)
    if inp.as_of_date:
        try:
            today = date.fromisoformat(str(inp.as_of_date))
        except ValueError:
            today = datetime.now(tz=timezone.utc).date()
    else:
        today = datetime.now(tz=timezone.utc).date()
    keep_after = today - timedelta(days=int(max(1, inp.retention_days)))
    window_ends_all: list[str] = []
    # Evidence mode discipline:
    # - missing/blank => real_weekly (historical scheduled jobs may not write this field)
    # - backfill scripts MUST write evidence_mode=backfill
    evidence_modes_all: list[str] = []
    window_end_modes_seen: dict[str, set[str]] = {}
    plan_roots_by_window_governed: dict[str, list[str]] = {}

    for p in files:
        d = _parse_day_prefix(p.name)
        if d is None or d < keep_after:
            continue
        # as_of replay discipline: never include "future" window_end evidence.
        if d > today:
            continue
        payload = _load_json_dict(p)
        if not payload:
            continue
        we = str(payload.get("window_end") or "").strip()
        if not we:
            continue
        window_ends_all.append(we)
        md = _safe_dict(payload.get("inputs"))
        em = str(md.get("evidence_mode") or payload.get("evidence_mode") or "").strip() or "real_weekly"
        evidence_modes_all.append(em)
        window_end_modes_seen.setdefault(we, set()).add(em)
        plan_root_from_history = _norm_path_str(md.get("plan_root"))
        artifact_identity = resolve_offline_eval_artifact_identity(payload)
        if em in GOVERNED_SAFE_EVIDENCE_MODES and is_formal_artifact_identity(
            artifact_identity.get("artifact_identity")
        ):
            plan_roots_by_window_governed.setdefault(str(we), [])
            _append_unique(plan_roots_by_window_governed[str(we)], plan_root_from_history)

    # Keep unique, latest first (window_end is the weekly sample axis).
    window_ends_all = list(dict.fromkeys([str(x) for x in window_ends_all if str(x)]))
    window_ends_all.sort(reverse=True)

    # Select windows for calibration:
    # - We MUST include recent windows (to keep calibration "fresh" for short horizons).
    # - We MUST include sufficiently old windows (so long horizons like 60d have realized exit_day, no waiting).
    #
    # High-level rule (high ROI, low complexity):
    #   window_ends_used = recent(max_windows) ∪ long_horizon_eligible(max_windows)
    #
    # This prevents "exit_day_in_future -> horizon60 has 0 samples" when we only look at the most recent weeks.
    max_windows = int(max(1, inp.max_windows))
    recent_paper = list(window_ends_all[:max_windows])
    cutoff_day = today.isoformat()
    max_h = int(max(horizons)) if horizons else 0

    def _eligible_for_max_horizon(we: str) -> bool:
        try:
            entry_day = _resolve_next_trading_day(cal=calendar, day=str(we))
            if not entry_day:
                return False
            exit_day = _add_trading_days(cal=calendar, day=str(entry_day), n=int(max_h))
            if not exit_day:
                return False
            return str(exit_day) <= str(cutoff_day)
        except (TypeError, ValueError):
            return False

    long_paper = [we for we in window_ends_all if _eligible_for_max_horizon(str(we))][:max_windows]
    # Keep order: latest first, unique.
    window_ends_paper = list(dict.fromkeys([*recent_paper, *long_paper]))

    # Governed windows: ONLY "governed-safe" evidence is allowed to drive production enforce.
    #
    # Governed-safe evidence modes:
    # - real_weekly: scheduled weekly evidence (or missing field => treated as real_weekly)
    # - replay_weekly: strict replay generated by the canonical tool (continuous weeks, no cherry-pick)
    #
    # Note: a window_end may appear in both governed-safe and backfill histories (e.g. later dev backfill).
    # Governed selection is based on "has any governed-safe evidence", and we still surface "mixed" for human audit.
    def _window_end_mode(we: str) -> str:
        modes = window_end_modes_seen.get(str(we), set())
        governed_safe = ("real_weekly" in modes) or ("replay_weekly" in modes)
        if governed_safe and "backfill" in modes:
            return "mixed"
        if "real_weekly" in modes:
            return "real_weekly"
        if "replay_weekly" in modes:
            return "replay_weekly"
        if "backfill" in modes:
            return "backfill"
        if len(modes) == 1:
            try:
                return list(modes)[0]
            except (IndexError, TypeError):
                return "unknown"
        if modes:
            return "mixed"
        return "unknown"

    def _has_governed_safe_evidence(we: str) -> bool:
        modes = window_end_modes_seen.get(str(we), set())
        return bool(modes.intersection(GOVERNED_SAFE_EVIDENCE_MODES))

    window_ends_governed_all = [we for we in window_ends_all if _has_governed_safe_evidence(we)]
    recent_governed = list(window_ends_governed_all[:max_windows])
    long_governed = [we for we in window_ends_governed_all if _eligible_for_max_horizon(str(we))][:max_windows]
    window_ends_governed = list(dict.fromkeys([*recent_governed, *long_governed]))

    # Evidence mode summary (overall; used for human review only).
    evidence_mode_overall = (
        evidence_modes_all[0]
        if evidence_modes_all and len(set(evidence_modes_all)) == 1
        else "mixed"
        if evidence_modes_all
        else "real_weekly"
    )

    run_id = uuid.uuid4().hex[:8]
    generated_at = _utc_now_iso()
    code_version = str(get_git_commit_hash() or "N/A")

    # For human review: expose the evidence span explicitly (window_end list is the weekly sample axis).
    governed_latest = (window_ends_governed[0] if window_ends_governed else None)
    governed_start = (window_ends_governed[-1] if window_ends_governed else None)
    paper_latest = (window_ends_paper[0] if window_ends_paper else None)
    paper_start = (window_ends_paper[-1] if window_ends_paper else None)

    out: JsonDict = {
        "schema_version": 1,
        "schema_id": "score_return_calibration_v1",
        "run_id": run_id,
        "generated_at": generated_at,
        "code_version": code_version,
        # window_end: governed 优先（用于 ack item_id / 审计；避免 backfill window_end 误导生产决策）
        "window_end": governed_latest or paper_latest,
        # evidence_mode: overall evidence composition (human review); governed readiness uses real_weekly-only subset.
        "evidence_mode": str(evidence_mode_overall),
        "horizons_days": [int(x) for x in horizons],
        "label_definition": {
            "entry": "T+1 open",
            "exit": "close at T+1 + horizon_trading_days",
            "net_return": "gross_return - 2*(commission+slippage)",
            "note": "facts-only 近似口径；用于校准/门禁，不直接替代 full backtest 结论",
        },
        "cost_assumptions": {},
        "inputs": {
            "offline_eval_history_dir": str(hist_dir).replace("\\", "/"),
            "plan_root": str(plan_root).replace("\\", "/"),
            "as_of_date": str(inp.as_of_date) if inp.as_of_date else None,
            # Backward-compatible keys: window_ends_used/window_start/window_end_latest refer to governed subset.
            "window_start": governed_start,
            "window_end_latest": governed_latest,
            "window_ends_used": list(window_ends_governed),
            # Safe extension: also expose paper subset (may include backfill) for dev/verify.
            "paper_window_start": paper_start,
            "paper_window_end_latest": paper_latest,
            "paper_window_ends_used": list(window_ends_paper),
            # Extra transparency (helps explain "why governed not ready yet").
            "evidence_mode_overall": str(evidence_mode_overall),
            "window_end_modes": {
                str(we): _window_end_mode(str(we)) for we in list(dict.fromkeys(window_ends_paper))[:50]
            },
            "trader_types": list(trader_types),
            "bucket_edges": list(bucket_edges),
            "window_selection_policy": {
                "recent_max_windows": int(max_windows),
                "max_horizon_days": int(max_h),
                "note_human": "人话：为了让 60 天这类长周期不等现实时间，这里会额外选取一批 `足够久远、能算出真实收益` 的 window_end；同时保留最近窗口以保证短周期校准的新鲜度。",
            },
            "plan_root_resolution_policy": {
                "mode": "governed_safe_history_plan_root_only",
                "allowed_history_roots": ["reports/trader_plans", "runtime_data/reset_archives/**/reports__trader_plans"],
                "input_plan_root": str(plan_root).replace("\\", "/"),
                "input_plan_root_ignored_for_governed": True,
                "research_roots_excluded_from_governed": True,
            },
        },
        "stale_policy": {
            "max_age_days": int(inp.max_age_days),
            "min_total_samples": int(inp.min_total_samples),
            "paper_min_total_samples": int(
                inp.paper_min_total_samples
                if inp.paper_min_total_samples is not None
                else inp.min_total_samples
            ),
            "min_samples_per_bucket": int(inp.min_samples_per_bucket),
            "fail_closed": True,
        },
        "results": {},
        "diagnostics": {
            "status": "no_data",
            "reason": "no_offline_eval_history",
            "age_days": None,
            "n_windows": int(len(window_ends_governed)),
            "n_samples_total": 0,
            "skipped": {},
            # Explainability: show overall evidence composition even when governed uses a subset.
            "evidence_mode_overall": str(evidence_mode_overall),
            "paper_n_windows": int(len(window_ends_paper)),
        },
    }
    inputs_payload = _json_bucket(out, "inputs")
    diagnostics_payload = _json_bucket(out, "diagnostics")

    if not window_ends_paper and not window_ends_governed:
        if write:
            write_score_return_calibration_ssot(payload=out)
        return out

    # Resolve cost model from SSOT config (same source as offline-eval/backtest).
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        commission = float(getattr(bt, "commission", 0.0) or 0.0)
        slippage = float(getattr(bt, "slippage", 0.0) or 0.0)
        out["cost_assumptions"] = {
            "commission": float(commission),
            "slippage": float(slippage),
            "round_trip_cost_rate": float(2.0 * (commission + slippage)),
            "source": "ssot(config.backtest)",
        }
    except (RuntimeError, TypeError, ValueError, AttributeError) as exc:
        out["cost_assumptions"] = {"source": "unknown", "error": str(exc)}

    if data_manager is None:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

        resolved_data_manager = get_local_unified_data_manager()
        if not isinstance(resolved_data_manager, StockDataManagerLike):
            raise TypeError("local unified data manager must provide load_stock_data")
        data_manager = resolved_data_manager

    # Collect samples: (score, net_return) by trader_type and horizon.
    # We collect for governed/paper subsets in one pass to avoid duplicated IO.
    samples_governed: dict[str, dict[int, list[tuple[float, float]]]] = {}
    samples_paper: dict[str, dict[int, list[tuple[float, float]]]] = {}
    skipped: dict[str, int] = {
        "missing_plan_file": 0,
        "invalid_plan_json": 0,
        "missing_calendar": 0,
        "exit_day_in_future": 0,
        "missing_price": 0,
        "missing_score": 0,
        "policy_carry_forward_without_score": 0,
    }

    paper_set = set([str(x) for x in window_ends_paper if str(x)])
    governed_set = set([str(x) for x in window_ends_governed if str(x)])
    window_ends_union = sorted(paper_set.union(governed_set), reverse=True)
    plan_root_by_window_end: dict[str, str] = {}
    plan_root_resolution_counts: dict[str, int] = {
        "history_governed_safe": 0,
        "missing": 0,
    }

    def _load_plan_payload_for_window(*, window_end: str, trader_type: str) -> tuple[JsonDict | None, str | None, str]:
        candidates: list[str] = []
        for root_s in plan_roots_by_window_governed.get(str(window_end), []):
            _append_unique(candidates, root_s)

        empty_payload: tuple[JsonDict, str, str] | None = None
        for root_s in candidates:
            p = _plan_path_for(plan_root=Path(root_s), window_end=str(window_end), trader_type=str(trader_type))
            payload = _load_json_dict(p)
            if payload is None:
                continue
            source = "history_governed_safe"
            if _extract_signals(payload):
                return payload, _norm_path_str(root_s), source
            if empty_payload is None:
                empty_payload = (payload, _norm_path_str(root_s), source)
        if empty_payload is not None:
            payload, root_s, source = empty_payload
            return payload, root_s, source
        return None, None, "missing"

    for we in window_ends_union:
        for tr in trader_types:
            payload, resolved_plan_root, resolution_source = _load_plan_payload_for_window(
                window_end=str(we),
                trader_type=str(tr),
            )
            if payload is None:
                skipped["missing_plan_file"] += 1
                plan_root_resolution_counts["missing"] += 1
                continue
            if resolved_plan_root:
                plan_root_by_window_end[str(we)] = str(resolved_plan_root)
            if resolution_source in plan_root_resolution_counts:
                plan_root_resolution_counts[str(resolution_source)] += 1
            sigs = _extract_signals(payload)
            if not sigs:
                continue

            entry_day = _resolve_next_trading_day(cal=calendar, day=str(we))
            if not entry_day:
                skipped["missing_calendar"] += 1
                continue

            sf = score_fields_default if str(tr) == "default" else score_fields_other

            for h in horizons:
                exit_day = _add_trading_days(cal=calendar, day=str(entry_day), n=int(h))
                if not exit_day:
                    skipped["missing_calendar"] += 1
                    continue
                # If exit day is in the future, we cannot compute realized return (no lookahead).
                if str(exit_day) > str(cutoff_day):
                    skipped["exit_day_in_future"] += 1
                    continue

                for s in sigs:
                    sym = str(s.get("symbol") or "").strip()
                    if not sym:
                        continue
                    if _is_policy_hold_carry_forward_without_score(s, score_fields=sf):
                        skipped["policy_carry_forward_without_score"] += 1
                        continue
                    picked = _pick_score_from_signal(s, score_fields=sf)
                    if picked is None:
                        skipped["missing_score"] += 1
                        continue
                    score, _src = picked
                    score = _clamp01(float(score))

                    try:
                        df = data_manager.load_stock_data(sym, start_date=str(entry_day), end_date=str(exit_day))
                    except (RuntimeError, OSError, KeyError, TypeError, ValueError, AttributeError):
                        df = None
                    if df is None or getattr(df, "empty", True):
                        skipped["missing_price"] += 1
                        continue
                    o, c = _get_open_close(df, entry_day=str(entry_day), exit_day=str(exit_day))
                    if o is None or c is None or o <= 0:
                        skipped["missing_price"] += 1
                        continue

                    gross = float(c / o - 1.0)
                    rt_cost = _try_float(_safe_dict(out.get("cost_assumptions")).get("round_trip_cost_rate")) or 0.0
                    net = float(gross - float(rt_cost))
                    if str(we) in paper_set:
                        samples_paper.setdefault(str(tr), {}).setdefault(int(h), []).append((float(score), float(net)))
                    if str(we) in governed_set:
                        samples_governed.setdefault(str(tr), {}).setdefault(int(h), []).append((float(score), float(net)))

    # Compute diagnostics (stale) for governed/paper subsets.
    latest_we_governed = (window_ends_governed[0] if window_ends_governed else None)
    latest_we_paper = (window_ends_paper[0] if window_ends_paper else None)
    try:
        age_days = int((today - date.fromisoformat(str(latest_we_governed))).days) if latest_we_governed else None
    except ValueError:
        age_days = None
    try:
        paper_age_days = int((today - date.fromisoformat(str(latest_we_paper))).days) if latest_we_paper else None
    except ValueError:
        paper_age_days = None

    diagnostics_payload["age_days"] = age_days
    diagnostics_payload["paper_age_days"] = paper_age_days
    diagnostics_payload["n_windows"] = int(len(window_ends_governed))
    diagnostics_payload["paper_n_windows"] = int(len(window_ends_paper))
    diagnostics_payload["skipped"] = dict(skipped)

    def _bucketize_and_summarize(
        *, samples: dict[str, dict[int, list[tuple[float, float]]]]
    ) -> tuple[JsonDict, int, dict[str, int]]:
        total_samples = 0
        results: JsonDict = {}
        for tr in trader_types:
            tr_key = str(tr)
            tr_out: JsonDict = {}
            for h in horizons:
                pairs = (samples.get(tr_key) or {}).get(int(h), [])
                total_samples += int(len(pairs))
                buckets: JsonRows = []
                for i in range(len(bucket_edges) - 1):
                    lo = float(bucket_edges[i])
                    hi = float(bucket_edges[i + 1])
                    is_last = i == (len(bucket_edges) - 2)
                    vals: list[float] = []
                    for sc, ret in pairs:
                        in_bucket = (lo <= sc <= hi) if is_last else (lo <= sc < hi)
                        if in_bucket:
                            vals.append(float(ret))
                    b = _summarize_bucket(vals)
                    b.update(
                        {
                            "bucket_id": _bucket_id(lo, hi, is_last=is_last),
                            "score_min": float(lo),
                            "score_max": float(hi),
                            "score_semantics": (
                                "policy_entry_score(default_plan)"
                                if str(tr_key) == "default"
                                else "score_or_selection_score(other_plans)"
                            ),
                        }
                    )
                    buckets.append(b)
                overall = _summarize_bucket([ret for _sc, ret in pairs])
                tr_out[str(int(h))] = {
                    "status": "success" if _int_or_zero(overall.get("n_samples")) > 0 else "no_samples",
                    "bucket_edges": list(bucket_edges),
                    "buckets": buckets,
                    "overall": overall,
                }
            results[str(tr_key)] = tr_out

        samples_by_horizon: dict[str, int] = {str(int(h)): 0 for h in horizons}
        try:
            dflt = _safe_dict(results.get("default"))
            for h in horizons:
                blk = dflt.get(str(int(h)))
                overall_obj = (blk.get("overall") if isinstance(blk, dict) else None) if blk else None
                n_h = int((overall_obj or {}).get("n_samples") or 0) if isinstance(overall_obj, dict) else 0
                samples_by_horizon[str(int(h))] = int(n_h)
        except (TypeError, ValueError, OverflowError):
            pass
        return dict(results), int(total_samples), dict(samples_by_horizon)

    results_governed, total_samples_governed, sbh_governed = _bucketize_and_summarize(samples=samples_governed)
    results_paper, total_samples_paper, sbh_paper = _bucketize_and_summarize(samples=samples_paper)

    # Main results = governed subset (production-safe)
    out["results"] = dict(results_governed)
    diagnostics_payload["n_samples_total"] = int(total_samples_governed)
    diagnostics_payload["samples_by_horizon"] = dict(sbh_governed)

    # Paper extension (dev/verify; may include backfill)
    out["paper"] = {
        "window_end": latest_we_paper,
        "window_start": paper_start,
        "window_ends_used": list(window_ends_paper),
        "results": dict(results_paper),
        "diagnostics": {
            "age_days": paper_age_days,
            "n_windows": int(len(window_ends_paper)),
            "n_samples_total": int(total_samples_paper),
            "samples_by_horizon": dict(sbh_paper),
        },
    }
    diagnostics_payload["paper_n_samples_total"] = int(total_samples_paper)
    diagnostics_payload["paper_samples_by_horizon"] = dict(sbh_paper)
    inputs_payload["plan_root_by_window_end"] = {
        str(k): str(v) for k, v in sorted(plan_root_by_window_end.items(), reverse=True)
    }
    diagnostics_payload["plan_root_resolution_counts"] = dict(plan_root_resolution_counts)

    # Fail-closed rules.
    #
    # 说明（贴近赚钱 + 防脑裂）：
    # - paper_ready：只关心 `数据是否足够做出稳定的校准`（样本/过期/桶稳定性），用于研发对照/纸面验证。
    # - governed_ready：只使用 real_weekly 子集（不含 backfill）计算；即使 overall evidence_mode=mixed，
    #   也不会让 backfill 驱动生产级 enforce（与 PROJECT_CONTRACTS 一致）。
    def _count_insufficient_buckets(*, results: JsonDict) -> int:
        """Count buckets with 0<n<min_samples_per_bucket (warn-only; do NOT block readiness)."""
        bad = 0
        for _tr, tr_out in (results or {}).items():
            for _h, h_out in _safe_dict(tr_out).items():
                bb = h_out.get("buckets") if isinstance(h_out, dict) else None
                if not isinstance(bb, list):
                    continue
                for b in bb:
                    if not isinstance(b, dict):
                        continue
                    n_b = int(b.get("n_samples") or 0)
                    if 0 < n_b < int(inp.min_samples_per_bucket):
                        bad += 1
        return int(bad)

    def _compute_ready(
        *,
        samples_by_horizon: dict[str, int],
        age_days: int | None,
        results: JsonDict,
        min_total_samples: int,
    ) -> tuple[bool, str, list[int]]:
        ready_horizons = _ready_horizons_from_samples(
            samples_by_horizon=dict(samples_by_horizon),
            min_total_samples=int(min_total_samples),
        )
        if not ready_horizons:
            return False, "too_few_total_samples", []
        if age_days is not None and int(age_days) > int(inp.max_age_days):
            return False, "stale_by_window_end_age", list(ready_horizons)
        # Important: bucket insufficiency is WARN-ONLY.
        # Rationale (贴近赚钱): consumer modules (exit_policy / gates) already do per-bucket min-sample checks and will default to keep/shadow.
        # Blocking readiness here would often deadlock when score distribution does not populate all buckets.
        _ = results
        return True, "ok", list(ready_horizons)

    governed_ready, governed_reason, governed_ready_horizons = _compute_ready(
        samples_by_horizon=dict(sbh_governed),
        age_days=age_days,
        results=dict(results_governed),
        min_total_samples=int(inp.min_total_samples),
    )
    if not window_ends_governed:
        governed_ready = False
        governed_reason = "no_real_weekly_windows"
        governed_ready_horizons = []

    paper_ready, paper_reason, paper_ready_horizons = _compute_ready(
        samples_by_horizon=dict(sbh_paper),
        age_days=paper_age_days,
        results=dict(results_paper),
        min_total_samples=int(
            inp.paper_min_total_samples
            if inp.paper_min_total_samples is not None
            else inp.min_total_samples
        ),
    )

    # Warn-only bucket sufficiency counts (helps explain why some symbols remain "keep" due to low bucket samples).
    diagnostics_payload["insufficient_buckets_count"] = _count_insufficient_buckets(results=dict(results_governed))
    try:
        out_p = out.get("paper") if isinstance(out.get("paper"), dict) else None
        if isinstance(out_p, dict) and isinstance(out_p.get("diagnostics"), dict):
            _json_bucket(cast(JsonDict, out_p), "diagnostics")["insufficient_buckets_count"] = (
                _count_insufficient_buckets(results=dict(results_paper))
            )
    except (AttributeError, TypeError, ValueError):
        pass

    # Backward-compatible fields: status/reason/ready_for_governed_enforce reflect "production governed readiness".
    diagnostics_payload["status"] = "success" if governed_ready else "insufficient_calibration_data"
    diagnostics_payload["reason"] = str(governed_reason)
    diagnostics_payload["ready_for_governed_enforce"] = bool(governed_ready)
    diagnostics_payload["ready_horizons"] = [int(x) for x in governed_ready_horizons]

    # Added fields (safe extension): explicitly surface paper readiness so dev/verify can still proceed.
    diagnostics_payload["paper_status"] = "success" if paper_ready else "insufficient_calibration_data"
    diagnostics_payload["paper_reason"] = str(paper_reason)
    diagnostics_payload["ready_for_paper_enforce"] = bool(paper_ready)
    diagnostics_payload["paper_ready_horizons"] = [int(x) for x in paper_ready_horizons]

    if write:
        write_score_return_calibration_ssot(payload=out)
    return out


def write_score_return_calibration_ssot(*, payload: JsonDict) -> None:
    """Write last + history SSOT (facts-only)."""
    run_id = str(payload.get("run_id") or "").strip() or uuid.uuid4().hex[:8]
    window_end = str(payload.get("window_end") or "").strip() or "unknown"
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_score_return_calibration.json"

    tmp = OUT_LAST.with_suffix(OUT_LAST.suffix + ".tmp")
    _safe_write_json(tmp, payload)
    tmp.replace(OUT_LAST)
    _safe_write_json(out_hist, payload)


__all__ = [
    "ScoreReturnCalibrationInputs",
    "generate_score_return_calibration_report",
    "write_score_return_calibration_ssot",
    "OUT_LAST",
    "OUT_HIST_DIR",
]
