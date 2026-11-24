"""
文件路径：zservices/sector/sector_feature_provider.py
文件名：sector_feature_provider.py
文件职责：
- 从本地 SSOT（ths_member + ths_daily）为"股票在某日"的选股/训练构建板块特征；
- 只读 unified/raw，不触发隐式下载，避免口径漂移；
- 提供轻量缓存，避免每只股票重复扫描 DataFrame。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Protocol, TypedDict

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import RL_SECTOR_CALIBRATION_BINDING_VERSION
from zinfra.logging import get_logger

logger = get_logger(__name__)

_SECTOR_FEATURE_PROVIDER_CACHE_SCHEMA_VERSION = 2
SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV = "SECTOR_FEATURE_PROVIDER_CACHE_ROOT"
JsonDict = dict[str, object]
_CALIBRATION_SNAPSHOT: ContextVar[Mapping[Path, JsonDict] | None] = ContextVar("sector_calibration_snapshot", default=None)
SECTOR_CALIBRATION_FRAME_ATTR = "sector_heat_calibration_source"


def _resolve_sector_feature_provider_cache_root() -> Path:
    override_root = str(os.getenv(SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV, "") or "").strip()
    if override_root:
        root = Path(override_root)
    else:
        try:
            root = get_path_manager().get_cache_dir("sector_feature_provider")
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            root = Path("cache") / "sector_feature_provider"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _get_sector_feature_provider_cache_dir(kind: str) -> Path:
    root = _resolve_sector_feature_provider_cache_root()
    out = root / str(kind or "default").strip().replace("\\", "/").strip("/")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _build_sector_feature_provider_cache_path(
    *,
    kind: str,
    payload: JsonDict,
    cache_root: Path | None = None,
) -> Path:
    root = Path(cache_root) if cache_root is not None else _get_sector_feature_provider_cache_dir(kind)
    root.mkdir(parents=True, exist_ok=True)
    key = hashlib.md5(
        json.dumps(
            {
                "schema_version": int(_SECTOR_FEATURE_PROVIDER_CACHE_SCHEMA_VERSION),
                **dict(payload or {}),
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return root / f"{key}.pkl"


def _try_read_cached_frame(path: Path | None) -> pd.DataFrame | None:
    if path is None or not path.exists():
        return None
    try:
        obj = pd.read_pickle(path)
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return obj if isinstance(obj, pd.DataFrame) and not obj.empty else None


def _best_effort_write_cached_frame(path: Path | None, df: pd.DataFrame | None) -> None:
    if path is None or not isinstance(df, pd.DataFrame) or df.empty:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        df.to_pickle(tmp)
        tmp.replace(path)
    except (OSError, ValueError, TypeError, AttributeError):
        return


def _dict_value(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def load_sector_env_calibration_snapshot(*, last_path: Path | None = None) -> JsonDict:
    """读取 sector_env latest 校准快照（facts-only）。"""

    path = last_path or (Path("runtime_data") / "sector_env_model_last.json")
    frozen = _CALIBRATION_SNAPSHOT.get()
    if frozen is not None and path.resolve() in frozen:
        return deepcopy(frozen[path.resolve()])
    default_payload: JsonDict = {
        "ready": False,
        "status": "default",
        "reason": "sector_env_model_last_missing",
        "model_version_id": "",
        "artifact_path": "",
        "calibration": {},
        "source": str(path).replace("\\", "/"),
    }
    if not path.exists():
        return dict(default_payload)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return {
            **default_payload,
            "status": "error",
            "reason": f"sector_env_model_last_read_failed:{exc}",
        }
    if not isinstance(payload, dict):
        return {
            **default_payload,
            "status": "error",
            "reason": "sector_env_model_last_invalid_payload",
        }
    raw_calibration = payload.get("calibration")
    calibration = _dict_value(raw_calibration)
    ready = bool(calibration)
    return {
        "ready": bool(ready),
        "status": "ready" if ready else "default",
        "reason": "" if ready else "sector_env_calibration_missing",
        "model_version_id": str(payload.get("model_version_id") or ""),
        "artifact_path": str(payload.get("artifact_path") or ""),
        "calibration": calibration,
        "source": str(path).replace("\\", "/"),
    }


@contextmanager
def freeze_sector_env_calibration_snapshot(
    *, last_path: Path | None = None, bound_snapshot: Mapping[str, object] | None = None,
) -> Iterator[JsonDict]:
    """Reuse the frozen loader, or scope a verified replay input to one plan."""
    path = last_path or (Path("runtime_data") / "sector_env_model_last.json")
    snapshot = load_sector_env_calibration_snapshot(last_path=path) if bound_snapshot is None else dict(bound_snapshot)
    token = _CALIBRATION_SNAPSHOT.set({**(_CALIBRATION_SNAPSHOT.get() or {}), path.resolve(): deepcopy(snapshot)})
    try:
        yield deepcopy(snapshot)
    finally:
        _CALIBRATION_SNAPSHOT.reset(token)


def resolve_sector_heat_thresholds(calibration: Mapping[str, object]) -> tuple[float, float]:
    """Share the effective thresholds between feature calculation and replay identity."""
    high = calibration.get("heat_strength_high", 0.2) or 0.2
    low = calibration.get("heat_strength_low", -0.2) or -0.2
    if not isinstance(high, (str, int, float)) or not isinstance(low, (str, int, float)):
        raise TypeError("sector_heat_threshold_requires_json_number_or_numeric_string")
    return float(high), float(low)


class RlSectorCalibrationBinding(TypedDict):
    binding_version: str
    heat_strength_high: float
    heat_strength_low: float


def resolve_rl_sector_calibration_binding(metadata: Mapping[str, object]) -> RlSectorCalibrationBinding:
    """Read actual frozen RL parameters; legacy models keep their external input."""
    raw_features = metadata.get("sector_features")
    features = dict(raw_features) if isinstance(raw_features, Mapping) else {}
    raw_node = features.get("calibration")
    node = dict(raw_node) if isinstance(raw_node, Mapping) else {}
    if "binding_version" not in node:
        snapshot = load_sector_env_calibration_snapshot()
        high, low = resolve_sector_heat_thresholds(_dict_value(snapshot.get("calibration")))
        return {"binding_version": "legacy_runtime_snapshot", "heat_strength_high": high, "heat_strength_low": low}
    version = node.get("binding_version")
    if not isinstance(version, str) or not version:
        raise ValueError("rl_sector_calibration_binding_version_invalid")
    if version != RL_SECTOR_CALIBRATION_BINDING_VERSION:
        raise ValueError(f"rl_sector_calibration_binding_version_unsupported:{version}")
    raw_values = node.get("calibration")
    if not isinstance(raw_values, Mapping):
        raise ValueError("rl_sector_calibration_values_missing")
    values: dict[str, float] = {}
    for key in ("heat_strength_high", "heat_strength_low"):
        value = raw_values.get(key)
        if isinstance(value, bool) or not isinstance(value, (float, int, str)):
            raise ValueError(f"rl_sector_calibration_value_invalid:{key}")
        number = float(value)
        if not np.isfinite(number):
            raise ValueError(f"rl_sector_calibration_value_nonfinite:{key}")
        values[key] = number
    return {"binding_version": version, "heat_strength_high": values["heat_strength_high"], "heat_strength_low": values["heat_strength_low"]}


def resolve_training_sector_calibration_snapshot(
    *, snapshot: Mapping[str, object], training_as_of_date: str, frozen: bool = False,
) -> JsonDict:
    """Choose a fit on <=T data without changing an already bound run."""
    cutoff = date.fromisoformat(training_as_of_date)
    original = deepcopy(dict(snapshot))
    version = str(original.get("model_version_id") or "")
    artifact_text = str(original.get("artifact_path") or "")
    if not version and not artifact_text and not original.get("ready"):
        values = _dict_value(original.get("calibration"))
        pair = ((values.get("heat_strength_high"), values.get("heat_strength_low")) if frozen
                else resolve_sector_heat_thresholds(values))
        if pair != (0.2, -0.2):
            raise ValueError("rl_sector_calibration_default_values_unproven")
        return original
    if not version or not artifact_text:
        raise ValueError("rl_sector_calibration_source_identity_missing")
    now = datetime.now(timezone.utc)

    def read_artifact(path: Path) -> tuple[date, datetime, JsonDict]:
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict) or row.get("status") != "completed":
            raise ValueError("rl_sector_calibration_source_not_completed")
        if not isinstance(row.get("job_id"), str) or row["job_id"] != path.parent.name:
            raise ValueError("rl_sector_calibration_source_job_identity_invalid")
        start = date.fromisoformat(str(row.get("data_start_date") or ""))
        end = date.fromisoformat(str(row.get("data_end_date") or ""))
        published = datetime.fromisoformat(str(row.get("created_at_utc") or ""))
        if end < start or published.tzinfo is None or published > now:
            raise ValueError("rl_sector_calibration_source_dates_invalid")
        source_values = _dict_value(row.get("calibration"))
        if any(key not in source_values for key in ("heat_strength_high", "heat_strength_low")):
            raise ValueError("rl_sector_calibration_source_values_missing")
        high, low = resolve_sector_heat_thresholds(source_values)
        # The shared binding resolver also rejects nonfinite fitted values.
        resolve_rl_sector_calibration_binding({"sector_features": {"calibration": {
            "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
            "calibration": {"heat_strength_high": high, "heat_strength_low": low},
        }}})
        selected: JsonDict = {
            "ready": True, "status": "ready", "reason": "",
            "model_version_id": str(row["job_id"]), "artifact_path": path.as_posix(),
            "source": path.as_posix(), "calibration": _dict_value(row.get("calibration")),
            "data_start_date": start.isoformat(), "data_end_date": end.isoformat(),
            "created_at_utc": published.isoformat(),
        }
        return end, published, selected

    path = Path(artifact_text)
    try:
        fitted_end, _, selected = read_artifact(path)
    except (OSError, TypeError, ValueError) as exc:
        raise ValueError(f"rl_sector_calibration_source_unavailable:{exc}") from exc
    if selected["model_version_id"] != version:
        raise ValueError("rl_sector_calibration_source_version_mismatch")
    original_values = _dict_value(original.get("calibration"))
    original_pair = (
        (original_values.get("heat_strength_high"), original_values.get("heat_strength_low"))
        if frozen else resolve_sector_heat_thresholds(original_values)
    )
    if original_pair != resolve_sector_heat_thresholds(_dict_value(selected.get("calibration"))):
        raise ValueError("rl_sector_calibration_source_values_mismatch")
    if fitted_end <= cutoff:
        return {**original, **{key: selected[key] for key in ("data_start_date", "data_end_date", "created_at_utc")}}
    if frozen:
        raise ValueError("rl_sector_calibration_fit_after_training_cutoff")
    candidates: list[tuple[date, datetime, str, JsonDict]] = []
    for historical_path in Path("runtime_data/sector_env_training_runs").glob("*/manifest.json"):
        try:
            end, published, historical = read_artifact(historical_path)
        except (OSError, TypeError, ValueError):
            continue
        if end <= cutoff:
            candidates.append((end, published, str(historical["model_version_id"]), historical))
    if not candidates:
        raise ValueError("rl_sector_calibration_no_fit_before_training_cutoff")
    return max(candidates, key=lambda item: item[:3])[3]


def encode_sector_heat_level(strength: float, *, high_thr: float, low_thr: float) -> float:
    """Preserve the summary's high-first formula and missing-input semantics."""
    if not np.isfinite(strength):
        return float("nan")
    return 1.0 if strength >= high_thr else (-1.0 if strength <= low_thr else 0.0)


def _normalize_yyyymmdd(date: str | None) -> str | None:
    s = str(date or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


@dataclass(frozen=True)
class StockSectorFeatures:
    """单只股票在某交易日的板块特征（可直接喂给 build_stock_selection_features_v3/v4）。"""

    sector_count: int
    sector_pct_change: float | None
    sector_turnover_rate: float | None
    industry_net_amount: float | None = None
    industry_net_amount_rate: float | None = None
    industry_flow_balance_ratio: float | None = None
    industry_net_amount_per_company: float | None = None
    concept_net_amount: float | None = None
    concept_net_amount_rate: float | None = None
    concept_flow_balance_ratio: float | None = None
    concept_net_amount_per_company: float | None = None


SECTOR_SUMMARY_FEATURE_NAMES: tuple[str, ...] = (
    "sector_heat_level_code",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_heat_persistence_3d",
    "sector_heat_persistence_7d",
    "sector_heat_persistence_10d",
    "sector_heat_persistence_20d",
    "sector_heat_3d_signal",
    "sector_heat_5d_signal",
    "sector_heat_7d_signal",
    "sector_heat_10d_signal",
    "sector_heat_20d_signal",
    "sector_heat_resonance_score",
    "sector_heat_resonance_level_code",
    "sector_heat_trend_phase_code",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
)


def _clip_unit(value: float | None) -> float:
    try:
        v = float(value or 0.0)
    except (TypeError, ValueError, OverflowError):
        v = 0.0
    if not np.isfinite(v):
        return 0.0
    return float(max(-1.0, min(1.0, v)))


def _build_heat_signal(series: pd.Series, *, high_thr: float, low_thr: float) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").fillna(0.0)
    out = pd.Series(0.0, index=values.index, dtype=float)
    out.loc[values >= high_thr] = 1.0
    out.loc[values <= low_thr] = -1.0
    return out


def _numeric_series_or_default(df: pd.DataFrame, column: str, *, default: float = 0.0) -> pd.Series:
    raw = df[column] if column in df.columns else pd.Series(default, index=df.index, dtype=float)
    return pd.to_numeric(raw, errors="coerce").fillna(default)


def _build_heat_trend_phase_code(out: pd.DataFrame) -> pd.Series:
    """S2 shadow-only phase code; no formal trading consumer may depend on it."""

    index = out.index
    phase = pd.Series(0.0, index=index, dtype=float)
    sig3 = _numeric_series_or_default(out, "sector_heat_3d_signal")
    sig5 = _numeric_series_or_default(out, "sector_heat_5d_signal")
    sig7 = _numeric_series_or_default(out, "sector_heat_7d_signal")
    sig10 = _numeric_series_or_default(out, "sector_heat_10d_signal")
    sig20 = _numeric_series_or_default(out, "sector_heat_20d_signal")
    persist20 = _numeric_series_or_default(out, "sector_heat_persistence_20d")
    breadth = _numeric_series_or_default(out, "sector_breadth_ratio")
    breadth_ref = breadth.rolling(window=3, min_periods=1).mean()

    start = (sig3 > 0.0) & (sig5 > 0.0) & (sig10 <= 0.0)
    continuation = (sig3 > 0.0) & (sig5 > 0.0) & (sig7 > 0.0) & (sig10 > 0.0)
    climax = continuation & (sig20 > 0.0) & (persist20 > 0.4) & (breadth < breadth_ref)
    pullback = (sig3 <= 0.0) & (sig10 > 0.0)
    reversal = (sig3 <= 0.0) & (sig5 <= 0.0) & (sig7 <= 0.0)

    phase.loc[start] = 1.0
    phase.loc[continuation] = 2.0
    phase.loc[climax] = 3.0
    phase.loc[pullback] = 4.0
    phase.loc[reversal] = -1.0
    return phase


def _build_sector_summary_frame(
    *,
    daily_df: pd.DataFrame | None,
    industry_moneyflow_df: pd.DataFrame | None,
    concept_moneyflow_df: pd.DataFrame | None,
    calibration: JsonDict | None = None,
    effective_thresholds: tuple[float, float] | None = None,
) -> pd.DataFrame:
    if calibration is None:
        raw_calibration = load_sector_env_calibration_snapshot().get("calibration")
        calibration = _dict_value(raw_calibration)
    high_thr, low_thr = effective_thresholds if effective_thresholds is not None else resolve_sector_heat_thresholds(calibration)
    if not isinstance(daily_df, pd.DataFrame) or daily_df.empty:
        return pd.DataFrame()
    df = daily_df.copy()
    if "trade_date" in df.columns:
        df["date"] = pd.to_datetime(df["trade_date"], errors="coerce")
    elif "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
    else:
        return pd.DataFrame()
    pct_col = "pct_change" if "pct_change" in df.columns else ("pct_chg" if "pct_chg" in df.columns else None)
    if not pct_col:
        return pd.DataFrame()
    df[pct_col] = pd.to_numeric(df[pct_col], errors="coerce")
    df = df.dropna(subset=["date", pct_col])
    if df.empty:
        return pd.DataFrame()

    def _summarize_day(group: pd.DataFrame) -> pd.Series:
        pct = pd.to_numeric(group[pct_col], errors="coerce").dropna()
        if pct.empty:
            return pd.Series(dtype=float)
        breadth_ratio = float((pct > 0).mean())
        strength_raw = float(pct.mean() / 3.0)
        strength = _clip_unit(np.tanh(strength_raw))
        abs_pct = pct.abs()
        denom = float(abs_pct.sum())
        if denom <= 1e-12:
            concentration = 0.0
        else:
            weights = np.asarray(abs_pct / denom, dtype=float)
            concentration = float(np.sum(np.square(weights)))
        heat_level = encode_sector_heat_level(strength, high_thr=high_thr, low_thr=low_thr)
        return pd.Series(
            {
                "sector_heat_level_code": heat_level,
                "sector_heat_strength": float(strength),
                "sector_breadth_ratio": float(breadth_ratio),
                "sector_concentration_hhi": float(max(0.0, min(1.0, concentration))),
            }
        )

    out = df.groupby("date", sort=True).apply(_summarize_day).sort_index()
    if not isinstance(out, pd.DataFrame) or out.empty:
        return pd.DataFrame()
    out["sector_heat_persistence"] = (
        out["sector_heat_strength"].rolling(window=5, min_periods=1).mean().clip(-1.0, 1.0)
    )
    out["sector_heat_persistence_3d"] = (
        out["sector_heat_strength"].rolling(window=3, min_periods=1).mean().clip(-1.0, 1.0)
    )
    out["sector_heat_persistence_7d"] = (
        out["sector_heat_strength"].rolling(window=7, min_periods=3).mean().clip(-1.0, 1.0).fillna(0.0)
    )
    out["sector_heat_persistence_10d"] = (
        out["sector_heat_strength"].rolling(window=10, min_periods=5).mean().clip(-1.0, 1.0).fillna(0.0)
    )
    out["sector_heat_persistence_20d"] = (
        out["sector_heat_strength"].rolling(window=20, min_periods=10).mean().clip(-1.0, 1.0).fillna(0.0)
    )
    out["sector_heat_3d_signal"] = _build_heat_signal(out["sector_heat_persistence_3d"], high_thr=high_thr, low_thr=low_thr)
    out["sector_heat_5d_signal"] = _build_heat_signal(out["sector_heat_persistence"], high_thr=high_thr, low_thr=low_thr)
    out["sector_heat_7d_signal"] = _build_heat_signal(out["sector_heat_persistence_7d"], high_thr=high_thr, low_thr=low_thr)
    out["sector_heat_10d_signal"] = _build_heat_signal(out["sector_heat_persistence_10d"], high_thr=high_thr, low_thr=low_thr)
    out["sector_heat_20d_signal"] = _build_heat_signal(out["sector_heat_persistence_20d"], high_thr=high_thr, low_thr=low_thr)
    out["sector_heat_resonance_score"] = (
        0.10 * out["sector_heat_3d_signal"]
        + 0.20 * out["sector_heat_5d_signal"]
        + 0.20 * out["sector_heat_7d_signal"]
        + 0.25 * out["sector_heat_10d_signal"]
        + 0.25 * out["sector_heat_20d_signal"]
    ).clip(-1.0, 1.0)
    out["sector_heat_resonance_level_code"] = _build_heat_signal(
        out["sector_heat_resonance_score"],
        high_thr=0.40,
        low_thr=-0.40,
    )
    out["sector_heat_trend_phase_code"] = _build_heat_trend_phase_code(out)

    for col in SECTOR_SUMMARY_FEATURE_NAMES:
        if col not in out.columns:
            out[col] = 0.0
    return out[list(SECTOR_SUMMARY_FEATURE_NAMES)].sort_index()


def _build_sector_type_map(index_df: pd.DataFrame | None) -> dict[str, str]:
    if not isinstance(index_df, pd.DataFrame) or index_df.empty:
        return {}
    if not {"ts_code", "type"}.issubset(set(index_df.columns)):
        return {}
    try:
        rows = index_df[["ts_code", "type"]].dropna().copy()
        rows["ts_code"] = rows["ts_code"].astype(str)
        rows["type"] = rows["type"].astype(str).str.upper()
        return {
            str(row["ts_code"]).strip(): str(row["type"]).strip()
            for _, row in rows.iterrows()
            if str(row["ts_code"]).strip() and str(row["type"]).strip()
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}


def _normalize_sector_moneyflow_df(df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if "ts_code" in out.columns:
        out["ts_code"] = out["ts_code"].astype(str)
    if "trade_date" in out.columns:
        out["trade_date"] = out["trade_date"].astype(str)
    for col in ("net_amount", "net_amount_rate", "net_buy_amount", "net_sell_amount", "company_num"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def _build_moneyflow_metrics(df: pd.DataFrame | None) -> dict[str, dict[str, float]]:
    if not isinstance(df, pd.DataFrame) or df.empty or "ts_code" not in df.columns:
        return {}
    cols = [c for c in ("net_amount", "net_amount_rate", "net_buy_amount", "net_sell_amount", "company_num") if c in df.columns]
    if not cols:
        return {}
    try:
        last = df.dropna(subset=["ts_code"]).groupby("ts_code").tail(1)
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}
    out: dict[str, dict[str, float]] = {}
    for _, row in last.iterrows():
        ts_code = str(row.get("ts_code") or "").strip()
        if not ts_code:
            continue
        net_amount = float(row["net_amount"]) if "net_amount" in row and np.isfinite(row.get("net_amount", np.nan)) else float("nan")
        net_amount_rate = (
            float(row["net_amount_rate"])
            if "net_amount_rate" in row and np.isfinite(row.get("net_amount_rate", np.nan))
            else float("nan")
        )
        net_buy_amount = (
            float(row["net_buy_amount"])
            if "net_buy_amount" in row and np.isfinite(row.get("net_buy_amount", np.nan))
            else float("nan")
        )
        net_sell_amount = (
            float(row["net_sell_amount"])
            if "net_sell_amount" in row and np.isfinite(row.get("net_sell_amount", np.nan))
            else float("nan")
        )
        company_num = (
            float(row["company_num"])
            if "company_num" in row and np.isfinite(row.get("company_num", np.nan))
            else float("nan")
        )
        denom = abs(net_buy_amount) + abs(net_sell_amount)
        flow_balance_ratio = float("nan")
        if np.isfinite(net_amount) and np.isfinite(denom) and denom > 1e-12:
            flow_balance_ratio = float(net_amount / denom)
        net_amount_per_company = float("nan")
        if np.isfinite(net_amount) and np.isfinite(company_num) and company_num > 0.0:
            net_amount_per_company = float(net_amount / company_num)
        out[ts_code] = {
            "net_amount": net_amount,
            "net_amount_rate": net_amount_rate,
            "net_buy_amount": net_buy_amount,
            "net_sell_amount": net_sell_amount,
            "company_num": company_num,
            "flow_balance_ratio": flow_balance_ratio,
            "net_amount_per_company": net_amount_per_company,
        }
    return out


def _aggregate_moneyflow_frame(df: pd.DataFrame | None, *, sector_codes: list[str], prefix: str) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty or not sector_codes or "ts_code" not in df.columns:
        return pd.DataFrame()
    payload = df[df["ts_code"].isin(sector_codes)].copy()
    if payload.empty:
        return pd.DataFrame()
    if "trade_date" in payload.columns:
        payload["date"] = pd.to_datetime(payload["trade_date"], errors="coerce")
    elif "date" in payload.columns:
        payload["date"] = pd.to_datetime(payload["date"], errors="coerce")
    else:
        return pd.DataFrame()
    payload = payload.dropna(subset=["date"])
    if payload.empty:
        return pd.DataFrame()
    cols = [c for c in ("net_amount", "net_amount_rate", "net_buy_amount", "net_sell_amount", "company_num") if c in payload.columns]
    if not cols:
        return pd.DataFrame()
    agg = payload.groupby("date")[cols].mean(numeric_only=True).sort_index()
    out = pd.DataFrame(index=agg.index)
    if "net_amount" in agg.columns:
        out[f"{prefix}_net_amount"] = agg["net_amount"]
    if "net_amount_rate" in agg.columns:
        out[f"{prefix}_net_amount_rate"] = agg["net_amount_rate"]
    if {"net_amount", "net_buy_amount", "net_sell_amount"}.issubset(set(agg.columns)):
        denom = agg["net_buy_amount"].abs() + agg["net_sell_amount"].abs()
        ratio = agg["net_amount"] / denom.replace(0.0, np.nan)
        out[f"{prefix}_flow_balance_ratio"] = ratio.astype(float)
    if {"net_amount", "company_num"}.issubset(set(agg.columns)):
        per_company = agg["net_amount"] / agg["company_num"].replace(0.0, np.nan)
        out[f"{prefix}_net_amount_per_company"] = per_company.astype(float)
    return out


def _mean_metric(sector_codes: list[str], metrics: dict[str, dict[str, float]], key: str) -> float | None:
    vals: list[float] = []
    for ts_code in sector_codes:
        row = metrics.get(ts_code) or {}
        value = float(row.get(key, float("nan")))
        if np.isfinite(value):
            vals.append(value)
    return float(np.mean(vals)) if vals else None


class SectorFeatureDataManagerLike(Protocol):
    def load_sector_index(self) -> pd.DataFrame: ...

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame: ...

    def load_sector_daily(
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame: ...

class SectorFeatureProvider:
    """板块特征提供器（股票 -> 板块集合 -> 板块日行情聚合）。"""

    def __init__(self, udm: SectorFeatureDataManagerLike, cache_root: Path | None = None, *, calibration: Mapping[str, object] | None = None) -> None:
        self._udm = udm
        self._calibration_override = deepcopy(dict(calibration)) if calibration is not None else None
        self._effective_thresholds: tuple[float, float] | None = None
        if calibration is not None:
            binding = resolve_rl_sector_calibration_binding({"sector_features": {"calibration": {
                "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION, "calibration": dict(calibration),
            }}})
            self._effective_thresholds = (binding["heat_strength_high"], binding["heat_strength_low"])
        self._cache_root = Path(cache_root) if cache_root is not None else _get_sector_feature_provider_cache_dir("default")
        self._cache_root.mkdir(parents=True, exist_ok=True)
        # Per-day caches
        self._cached_day: str | None = None
        self._stock_to_sectors: dict[str, list[str]] = {}
        self._sector_metrics: dict[str, dict[str, float]] = {}
        self._sector_type_map: dict[str, str] = {}
        self._industry_moneyflow_metrics: dict[str, dict[str, float]] = {}
        self._concept_moneyflow_metrics: dict[str, dict[str, float]] = {}
        # Range caches (training/batch use)
        self._range_start: str | None = None
        self._range_end: str | None = None
        self._range_member_date: str | None = None
        self._member_df: pd.DataFrame | None = None
        self._daily_df: pd.DataFrame | None = None
        self._sector_index_df: pd.DataFrame | None = None
        self._industry_moneyflow_df: pd.DataFrame | None = None
        self._concept_moneyflow_df: pd.DataFrame | None = None
        self._range_summary_frame: pd.DataFrame | None = None
        self._range_summary_cache_path: Path | None = None
        self._range_input_digest = ""
        self._range_calibration: JsonDict = {}
        self._range_calibration_version = ""
        self._stock_feature_frame_mem_cache: dict[tuple[str, str, str, str], pd.DataFrame] = {}
        # Facts-only diagnostics (not SSOT): record member snapshot coverage gaps.
        self._member_snapshot_fallback_used: bool = False
        self._member_snapshot_earliest_anchor_used: bool = False
        self._member_snapshot_missing_reason: str = ""
        self._member_snapshot_effective_date: str | None = None
        self._member_snapshot_requested_date: str | None = None

    def _get_member_snapshot_dates(self) -> list[str]:
        getter = getattr(self._udm, "get_sector_member_snapshot_dates", None)
        if not callable(getter):
            return []
        try:
            out = getter()
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return []
        if not isinstance(out, list):
            return []
        dates = [str(x).strip() for x in out if str(x).strip()]
        return [d for d in dates if len(d) == 8 and d.isdigit()]

    def _best_effective_snapshot_date(self, requested_date: str | None) -> str | None:
        day = _normalize_yyyymmdd(requested_date)
        dates = self._get_member_snapshot_dates()
        if not dates:
            return None
        if not day:
            return str(dates[-1])
        eligible = [d for d in dates if d <= day]
        if eligible:
            return str(eligible[-1])
        return None

    def _load_member_snapshot_with_policy(self, requested_date: str | None) -> pd.DataFrame:
        day = _normalize_yyyymmdd(requested_date)
        self._member_snapshot_requested_date = day
        self._member_snapshot_effective_date = self._best_effective_snapshot_date(day)
        self._member_snapshot_fallback_used = False
        self._member_snapshot_earliest_anchor_used = False
        self._member_snapshot_missing_reason = ""

        dates = self._get_member_snapshot_dates()
        if day and dates and not self._member_snapshot_effective_date:
            self._member_snapshot_missing_reason = "sector_member_snapshot_not_covered_for_requested_date"
            return pd.DataFrame()

        load_date = self._member_snapshot_effective_date or day

        try:
            member = self._udm.load_sector_member(date=load_date)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("load_sector_member failed: %s", exc)
            member = pd.DataFrame()
        if isinstance(member, pd.DataFrame) and not member.empty:
            return member

        self._member_snapshot_missing_reason = "sector_member_snapshot_missing_for_requested_date"
        return pd.DataFrame()

    def diagnostics(self) -> JsonDict:
        """仅用于诊断/证据输出，不作为 SSOT。

        - member_snapshot_missing_reason：请求日期没有可用成员快照时的显式原因。
        """
        return {
            "member_snapshot_fallback_used": bool(self._member_snapshot_fallback_used),
            "member_snapshot_earliest_anchor_used": bool(self._member_snapshot_earliest_anchor_used),
            "member_snapshot_missing_reason": str(self._member_snapshot_missing_reason or ""),
            "member_snapshot_requested_date": str(self._member_snapshot_requested_date or ""),
            "member_snapshot_effective_date": str(self._member_snapshot_effective_date or ""),
        }

    def warmup_day(self, trade_date: str) -> None:
        """预热某日缓存（可选，但建议在批量选股/训练前调用）。"""
        day = _normalize_yyyymmdd(trade_date)
        if not day:
            return
        if self._cached_day == day:
            return

        self._cached_day = day
        self._stock_to_sectors = {}
        self._sector_metrics = {}
        self._sector_type_map = {}
        self._industry_moneyflow_metrics = {}
        self._concept_moneyflow_metrics = {}
        member = self._load_member_snapshot_with_policy(day)

        if not member.empty and {"con_code", "ts_code"}.issubset(set(member.columns)):
            try:
                m = member[["con_code", "ts_code"]].dropna().copy()
                m["con_code"] = m["con_code"].astype(str)
                m["ts_code"] = m["ts_code"].astype(str)
                grouped = m.groupby("con_code")["ts_code"].apply(list)
                self._stock_to_sectors = {str(k): [str(x) for x in v if str(x).strip()] for k, v in grouped.items()}
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                logger.debug("warmup_day build stock_to_sectors failed: %s", exc)

        try:
            sector_index = self._udm.load_sector_index()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("warmup_day load_sector_index failed: %s", exc)
            sector_index = pd.DataFrame()
        self._sector_type_map = _build_sector_type_map(sector_index)

        try:
            daily = self._udm.load_sector_daily(start_date=day, end_date=day)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("warmup_day load_sector_daily failed: %s", exc)
            daily = pd.DataFrame()

        if not daily.empty and "ts_code" in daily.columns:
            try:
                df = daily.copy()
                df["ts_code"] = df["ts_code"].astype(str)
                pct_col = "pct_change" if "pct_change" in df.columns else None
                to_col = "turnover_rate" if "turnover_rate" in df.columns else None
                if pct_col:
                    df[pct_col] = pd.to_numeric(df[pct_col], errors="coerce")
                if to_col:
                    df[to_col] = pd.to_numeric(df[to_col], errors="coerce")

                # Use last row per ts_code (should be unique per day anyway).
                last = df.dropna(subset=["ts_code"]).groupby("ts_code").tail(1)
                for _, r in last.iterrows():
                    ts = str(r.get("ts_code") or "").strip()
                    if not ts:
                        continue
                    self._sector_metrics[ts] = {
                        "pct_change": float(r[pct_col]) if pct_col and np.isfinite(r.get(pct_col, np.nan)) else float("nan"),
                        "turnover_rate": float(r[to_col]) if to_col and np.isfinite(r.get(to_col, np.nan)) else float("nan"),
                    }
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                logger.debug("warmup_day build sector_metrics failed: %s", exc)

        try:
            load_ind = getattr(self._udm, "load_sector_moneyflow_ind", None)
            ind_df = load_ind(start_date=day, end_date=day) if callable(load_ind) else pd.DataFrame()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("warmup_day load_sector_moneyflow_ind failed: %s", exc)
            ind_df = pd.DataFrame()
        self._industry_moneyflow_metrics = _build_moneyflow_metrics(_normalize_sector_moneyflow_df(ind_df))

        try:
            load_cnt = getattr(self._udm, "load_sector_moneyflow_cnt", None)
            cnt_df = load_cnt(start_date=day, end_date=day) if callable(load_cnt) else pd.DataFrame()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("warmup_day load_sector_moneyflow_cnt failed: %s", exc)
            cnt_df = pd.DataFrame()
        self._concept_moneyflow_metrics = _build_moneyflow_metrics(_normalize_sector_moneyflow_df(cnt_df))

    def prepare_range(self, *, start_date: str, end_date: str, member_date: str | None = None) -> None:
        """为批量场景（训练/批量选股）预加载一个日期范围内的 member + daily。

        语义约束：
        - 只读本地 SSOT（ths_member + ths_daily），不触发隐式下载；
        - member_date 用于选择成分股快照日期（默认用 end_date），属于"工程近似"，会写入上游 manifest。
        """
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        md = _normalize_yyyymmdd(member_date) or end
        if not start or not end or not md:
            return
        if (self._range_start, self._range_end, self._range_member_date) == (start, end, md):
            return

        self._range_start, self._range_end, self._range_member_date = None, None, None
        self._member_df = None
        self._daily_df = None
        self._sector_index_df = None
        self._industry_moneyflow_df = None
        self._concept_moneyflow_df = None
        self._range_summary_frame = None
        self._stock_feature_frame_mem_cache = {}
        self._range_summary_cache_path = None
        self._range_input_digest = ""
        self._member_df = self._load_member_snapshot_with_policy(md)

        try:
            self._daily_df = self._udm.load_sector_daily(start_date=start, end_date=end)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("prepare_range load_sector_daily failed: %s", exc)
            self._daily_df = pd.DataFrame()

        try:
            self._sector_index_df = self._udm.load_sector_index()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("prepare_range load_sector_index failed: %s", exc)
            self._sector_index_df = pd.DataFrame()

        try:
            load_ind = getattr(self._udm, "load_sector_moneyflow_ind", None)
            self._industry_moneyflow_df = load_ind(start_date=start, end_date=end) if callable(load_ind) else pd.DataFrame()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("prepare_range load_sector_moneyflow_ind failed: %s", exc)
            self._industry_moneyflow_df = pd.DataFrame()

        try:
            load_cnt = getattr(self._udm, "load_sector_moneyflow_cnt", None)
            self._concept_moneyflow_df = load_cnt(start_date=start, end_date=end) if callable(load_cnt) else pd.DataFrame()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("prepare_range load_sector_moneyflow_cnt failed: %s", exc)
            self._concept_moneyflow_df = pd.DataFrame()

        # Own the loaded frames: this prepared window stays fixed within the instance.
        self._member_df = self._member_df.copy() if isinstance(self._member_df, pd.DataFrame) else pd.DataFrame()
        self._daily_df = self._daily_df.copy() if isinstance(self._daily_df, pd.DataFrame) else pd.DataFrame()
        self._sector_index_df = self._sector_index_df.copy() if isinstance(self._sector_index_df, pd.DataFrame) else pd.DataFrame()
        # Normalize common columns (best-effort; keep raw columns otherwise).
        if isinstance(self._member_df, pd.DataFrame) and not self._member_df.empty:
            for c in ("con_code", "ts_code"):
                if c in self._member_df.columns:
                    self._member_df[c] = self._member_df[c].astype(str)

        if isinstance(self._daily_df, pd.DataFrame) and not self._daily_df.empty:
            df = self._daily_df
            if "ts_code" in df.columns:
                df["ts_code"] = df["ts_code"].astype(str)
            if "trade_date" in df.columns:
                df["trade_date"] = df["trade_date"].astype(str)
            if "pct_change" in df.columns:
                df["pct_change"] = pd.to_numeric(df["pct_change"], errors="coerce")
            if "turnover_rate" in df.columns:
                df["turnover_rate"] = pd.to_numeric(df["turnover_rate"], errors="coerce")
            self._daily_df = df
        self._sector_type_map = _build_sector_type_map(self._sector_index_df)
        self._industry_moneyflow_df = _normalize_sector_moneyflow_df(self._industry_moneyflow_df)
        self._concept_moneyflow_df = _normalize_sector_moneyflow_df(self._concept_moneyflow_df)
        self._range_calibration_version = ""
        if self._calibration_override is not None:
            self._range_calibration = deepcopy(self._calibration_override)
        else:
            snapshot = load_sector_env_calibration_snapshot()
            self._range_calibration = _dict_value(snapshot.get("calibration"))
            version = snapshot.get("model_version_id")
            if snapshot.get("ready") is True and isinstance(version, str):
                self._range_calibration_version = version
        digest = hashlib.sha256()
        digest.update(b"frozen_effective_thresholds" if self._calibration_override is not None else b"legacy_threshold_defaults")
        digest.update(json.dumps(self._range_calibration, sort_keys=True, ensure_ascii=True).encode("utf-8"))
        digest.update(pd.__version__.encode("ascii"))
        for name, frame in (
            ("member", self._member_df), ("daily", self._daily_df), ("index", self._sector_index_df),
            ("industry", self._industry_moneyflow_df), ("concept", self._concept_moneyflow_df),
        ):
            header = {
                "name": name, "shape": list(frame.shape), "columns": [repr(c) for c in frame.columns],
                "dtypes": [str(t) for t in frame.dtypes], "index_type": type(frame.index).__name__,
                "index_name": repr(frame.index.name), "index_dtype": str(frame.index.dtype),
            }
            digest.update(json.dumps(header, sort_keys=True, ensure_ascii=True).encode("utf-8"))
            values = pd.util.hash_pandas_object(frame, index=True, categorize=False).to_numpy(dtype="uint64")
            digest.update(values.astype("<u8", copy=False).tobytes())
        self._range_input_digest = digest.hexdigest()
        self._range_summary_cache_path = _build_sector_feature_provider_cache_path(
            kind="range_summary",
            payload={"start_date": start, "end_date": end, "member_date": md, "input_digest": self._range_input_digest},
            cache_root=self._cache_root / "range_summary",
        )
        self._range_start, self._range_end, self._range_member_date = start, end, md

    def _get_or_build_range_summary_frame(self) -> pd.DataFrame:
        if isinstance(self._range_summary_frame, pd.DataFrame) and not self._range_summary_frame.empty:
            return self._range_summary_frame
        cached = _try_read_cached_frame(self._range_summary_cache_path)
        if isinstance(cached, pd.DataFrame) and not cached.empty:
            self._range_summary_frame = cached
            return cached
        built = _build_sector_summary_frame(
            daily_df=self._daily_df,
            industry_moneyflow_df=self._industry_moneyflow_df,
            concept_moneyflow_df=self._concept_moneyflow_df,
            calibration=self._range_calibration,
            effective_thresholds=self._effective_thresholds,
        )
        if isinstance(built, pd.DataFrame) and not built.empty:
            self._range_summary_frame = built
            _best_effort_write_cached_frame(self._range_summary_cache_path, built)
            return built
        self._range_summary_frame = pd.DataFrame()
        return self._range_summary_frame

    def _build_stock_feature_cache_path(
        self,
        *,
        con_code: str,
        start_date: str,
        end_date: str,
        member_date: str,
    ) -> Path:
        return _build_sector_feature_provider_cache_path(
            kind="stock_feature_frame",
            payload={
                "con_code": str(con_code or "").strip(),
                "start_date": str(start_date or "").strip(),
                "end_date": str(end_date or "").strip(),
                "member_date": str(member_date or "").strip(),
                "input_digest": self._range_input_digest,
            },
            cache_root=self._cache_root / "stock_feature_frame",
        )

    def build_stock_sector_feature_frame(
        self,
        *,
        con_code: str,
        start_date: str,
        end_date: str,
        member_date: str | None = None,
    ) -> pd.DataFrame:
        """返回某股票在 [start_date, end_date] 的板块聚合特征（index=日期）。"""
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        md = _normalize_yyyymmdd(member_date) or end
        code = str(con_code or "").strip()
        if not start or not end or not md or not code:
            return pd.DataFrame()

        self.prepare_range(start_date=start, end_date=end, member_date=md)
        mem_key = (str(code), str(start), str(end), str(md))
        cached_mem = self._stock_feature_frame_mem_cache.get(mem_key)
        if isinstance(cached_mem, pd.DataFrame) and not cached_mem.empty:
            return cached_mem.copy()

        cache_path = self._build_stock_feature_cache_path(
            con_code=code,
            start_date=start,
            end_date=end,
            member_date=md,
        )
        cached_disk = _try_read_cached_frame(cache_path)
        if isinstance(cached_disk, pd.DataFrame) and not cached_disk.empty:
            self._stock_feature_frame_mem_cache[mem_key] = cached_disk
            return cached_disk.copy()

        member = self._member_df if isinstance(self._member_df, pd.DataFrame) else pd.DataFrame()
        daily = self._daily_df if isinstance(self._daily_df, pd.DataFrame) else pd.DataFrame()
        if member.empty or daily.empty:
            return pd.DataFrame()

        if not {"con_code", "ts_code"}.issubset(set(member.columns)):
            return pd.DataFrame()
        if not {"ts_code"}.issubset(set(daily.columns)):
            return pd.DataFrame()

        sectors = member.loc[member["con_code"] == code, "ts_code"].dropna().astype(str).tolist()
        sectors = [s for s in sectors if str(s).strip()]
        if not sectors:
            return pd.DataFrame()

        df = daily[daily["ts_code"].isin(sectors)].copy()
        if df.empty:
            return pd.DataFrame()

        if "trade_date" in df.columns:
            df["date"] = pd.to_datetime(df["trade_date"], errors="coerce")
        elif "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
        else:
            return pd.DataFrame()

        df = df.dropna(subset=["date"])
        if df.empty:
            return pd.DataFrame()

        cols = []
        if "pct_change" in df.columns:
            cols.append("pct_change")
        if "turnover_rate" in df.columns:
            cols.append("turnover_rate")
        if not cols:
            return pd.DataFrame()

        agg = df.groupby("date")[cols].mean(numeric_only=True).sort_index()
        out = pd.DataFrame(index=agg.index)
        out["sector_pct_change"] = agg["pct_change"] if "pct_change" in agg.columns else np.nan
        out["sector_turnover_rate"] = agg["turnover_rate"] if "turnover_rate" in agg.columns else np.nan
        out["sector_count"] = float(len(sectors))

        industry_sectors = [s for s in sectors if self._sector_type_map.get(s, "").upper() == "I"]
        if not industry_sectors and isinstance(self._industry_moneyflow_df, pd.DataFrame) and not self._industry_moneyflow_df.empty:
            available = set(self._industry_moneyflow_df["ts_code"].astype(str).tolist()) if "ts_code" in self._industry_moneyflow_df.columns else set()
            industry_sectors = [s for s in sectors if s in available]
        concept_sectors = [s for s in sectors if self._sector_type_map.get(s, "").upper() == "N"]
        if not concept_sectors and isinstance(self._concept_moneyflow_df, pd.DataFrame) and not self._concept_moneyflow_df.empty:
            available = set(self._concept_moneyflow_df["ts_code"].astype(str).tolist()) if "ts_code" in self._concept_moneyflow_df.columns else set()
            concept_sectors = [s for s in sectors if s in available]

        ind_feat = _aggregate_moneyflow_frame(self._industry_moneyflow_df, sector_codes=industry_sectors, prefix="industry")
        if not ind_feat.empty:
            out = out.join(ind_feat, how="left")
        cnt_feat = _aggregate_moneyflow_frame(self._concept_moneyflow_df, sector_codes=concept_sectors, prefix="concept")
        if not cnt_feat.empty:
            out = out.join(cnt_feat, how="left")
        summary_feat = self._get_or_build_range_summary_frame()
        if not summary_feat.empty:
            out = out.join(summary_feat, how="left")
        self._stock_feature_frame_mem_cache[mem_key] = out.copy()
        _best_effort_write_cached_frame(cache_path, out)
        return out.copy()

    def build_global_sector_summary_feature_frame(
        self,
        *,
        start_date: str,
        end_date: str,
        member_date: str | None = None,
    ) -> pd.DataFrame:
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        md = _normalize_yyyymmdd(member_date) or end
        if not start or not end or not md:
            return pd.DataFrame()
        self.prepare_range(start_date=start, end_date=end, member_date=md)
        out = self._get_or_build_range_summary_frame()
        return out.copy() if isinstance(out, pd.DataFrame) and not out.empty else pd.DataFrame()

    def attach_sector_features_to_stock_df(
        self,
        *,
        stock_df: pd.DataFrame,
        con_code: str,
        member_date: str | None = None,
    ) -> pd.DataFrame:
        """把板块特征合并进个股 OHLCV DataFrame（不改变原 index；缺失则补 NaN/0）。"""
        if stock_df is None or stock_df.empty:
            return stock_df
        if not isinstance(stock_df.index, pd.DatetimeIndex):
            # Best-effort: try convert index to datetime.
            try:
                df0 = stock_df.copy()
                converted_index = pd.DatetimeIndex(pd.to_datetime(df0.index, errors="coerce"))
                df0.index = converted_index
                valid_index_mask = [not bool(is_missing) for is_missing in converted_index.isna()]
                df0 = df0.loc[valid_index_mask]
                stock_df = df0
            except (TypeError, ValueError, AttributeError):
                return stock_df
        if not isinstance(stock_df.index, pd.DatetimeIndex):
            return stock_df

        orig_index = stock_df.index
        start = stock_df.index.min()
        end = stock_df.index.max()
        if pd.isna(start) or pd.isna(end):
            return stock_df

        start_s = pd.Timestamp(start).strftime("%Y%m%d")
        end_s = pd.Timestamp(end).strftime("%Y%m%d")
        feat = self.build_stock_sector_feature_frame(
            con_code=str(con_code),
            start_date=start_s,
            end_date=end_s,
            member_date=member_date or end_s,
        )
        df = stock_df.copy()
        df.attrs.pop(SECTOR_CALIBRATION_FRAME_ATTR, None)
        if feat is None or feat.empty:
            # Ensure columns exist to stabilize observation schema.
            for c in (
                "sector_pct_change",
                "sector_turnover_rate",
                "industry_net_amount",
                "industry_flow_balance_ratio",
                "industry_net_amount_per_company",
                "concept_net_amount",
                "concept_flow_balance_ratio",
                "concept_net_amount_per_company",
                *SECTOR_SUMMARY_FEATURE_NAMES,
            ):
                if c not in df.columns:
                    df[c] = float("nan")
            if "sector_count" not in df.columns:
                df["sector_count"] = 0.0
            return df

        # Align on date-only index to avoid time-of-day mismatch.
        df_index = df.index
        if not isinstance(df_index, pd.DatetimeIndex):
            return stock_df
        df_idx = df_index.normalize()
        df = df.copy()
        df.index = df_idx
        feat2 = feat.copy()
        feat2.index = pd.DatetimeIndex(pd.to_datetime(feat2.index, errors="coerce")).normalize()
        cols = [
            "sector_pct_change",
            "sector_turnover_rate",
            "sector_count",
            "industry_net_amount",
            "industry_flow_balance_ratio",
            "industry_net_amount_per_company",
            "concept_net_amount",
            "concept_flow_balance_ratio",
            "concept_net_amount_per_company",
            *list(SECTOR_SUMMARY_FEATURE_NAMES),
        ]
        join_cols = [c for c in cols if c in feat2.columns]
        out = df.join(feat2[join_cols], how="left")
        if "sector_heat_level_code" in join_cols and self._range_calibration_version:
            high, low = resolve_sector_heat_thresholds(self._range_calibration)
            out.attrs[SECTOR_CALIBRATION_FRAME_ATTR] = (self._range_calibration_version, high, low)
        # Restore original index values to keep caller invariants.
        try:
            if len(out.index) == len(orig_index):
                out.index = orig_index
        except (TypeError, ValueError):
            pass
        return out

    def _build_stock_sector_features_from_cached_day(self, *, con_code: str) -> StockSectorFeatures:
        code = str(con_code or "").strip()
        if not code:
            return StockSectorFeatures(sector_count=0, sector_pct_change=None, sector_turnover_rate=None)
        sectors = self._stock_to_sectors.get(code) or []
        sectors = [s for s in sectors if str(s).strip()]
        if not sectors:
            return StockSectorFeatures(sector_count=0, sector_pct_change=None, sector_turnover_rate=None)

        pct_vals: list[float] = []
        to_vals: list[float] = []
        for ts in sectors:
            m = self._sector_metrics.get(ts) or {}
            p = float(m.get("pct_change", float("nan")))
            t = float(m.get("turnover_rate", float("nan")))
            if np.isfinite(p):
                pct_vals.append(p)
            if np.isfinite(t):
                to_vals.append(t)

        pct = float(np.mean(pct_vals)) if pct_vals else None
        turnover = float(np.mean(to_vals)) if to_vals else None
        industry_sectors = [s for s in sectors if self._sector_type_map.get(s, "").upper() == "I"]
        if not industry_sectors:
            industry_sectors = [s for s in sectors if s in self._industry_moneyflow_metrics]
        concept_sectors = [s for s in sectors if self._sector_type_map.get(s, "").upper() == "N"]
        if not concept_sectors:
            concept_sectors = [s for s in sectors if s in self._concept_moneyflow_metrics]
        return StockSectorFeatures(
            sector_count=int(len(sectors)),
            sector_pct_change=pct,
            sector_turnover_rate=turnover,
            industry_net_amount=_mean_metric(industry_sectors, self._industry_moneyflow_metrics, "net_amount"),
            industry_flow_balance_ratio=_mean_metric(
                industry_sectors, self._industry_moneyflow_metrics, "flow_balance_ratio"
            ),
            industry_net_amount_per_company=_mean_metric(
                industry_sectors, self._industry_moneyflow_metrics, "net_amount_per_company"
            ),
            concept_net_amount=_mean_metric(concept_sectors, self._concept_moneyflow_metrics, "net_amount"),
            concept_flow_balance_ratio=_mean_metric(
                concept_sectors, self._concept_moneyflow_metrics, "flow_balance_ratio"
            ),
            concept_net_amount_per_company=_mean_metric(
                concept_sectors, self._concept_moneyflow_metrics, "net_amount_per_company"
            ),
        )

    def get_stock_sector_features_map(
        self,
        *,
        con_codes: list[str],
        trade_date: str,
    ) -> dict[str, StockSectorFeatures]:
        """按天批量返回多只股票的板块特征，减少训练/回测里的逐股重复调用。"""
        day = _normalize_yyyymmdd(trade_date)
        if not day:
            return {}
        if self._cached_day != day:
            self.warmup_day(day)
        out: dict[str, StockSectorFeatures] = {}
        seen: set[str] = set()
        for raw_code in list(con_codes or []):
            code = str(raw_code or "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            out[code] = self._build_stock_sector_features_from_cached_day(con_code=code)
        return out

    def get_stock_sector_features(self, *, con_code: str, trade_date: str) -> StockSectorFeatures:
        """获取某股票在某日的板块特征（best-effort，缺失则返回 None/0）。"""
        day = _normalize_yyyymmdd(trade_date)
        code = str(con_code or "").strip()
        if not day or not code:
            return StockSectorFeatures(sector_count=0, sector_pct_change=None, sector_turnover_rate=None)

        if self._cached_day != day:
            self.warmup_day(day)
        return self._build_stock_sector_features_from_cached_day(con_code=code)
