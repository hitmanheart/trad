"""
文件路径：zservices/market_env/daily_facts_runtime.py
文件名：daily_facts_runtime.py
文件职责：
- 统一生成/读取 MarketEnv 日级事实缓存（按交易日落盘的市场环境事实表）；
- 供 market_env 训练后刷新正式缓存、供 RL 训练优先复用，避免重复逐日重算。

正式产物路径（后续若要消费 market_env 日级事实，优先看这里）：
- 最新指针：`runtime_data/market_env_daily_facts_last.json`
- 数据文件目录：`runtime_data/market_env_daily_facts/`
- 单文件命名：`market_env_daily_facts__{index_symbol}__{model_version_id}.csv`
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, cast

import numpy as np
import pandas as pd

from share.types.market_environment_types import (
    MarketEnvironment,
    MarketStateFeatures,
    TrendDirection,
    VolatilityState,
)
from share.validation import append_pandera_readonly_alert, validate_dataframe_contract
from trad_data.data_validation_utils import sanitize_index_daily_ohlcv_frame
from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.market_env.market_env_judge_service_heavy_mixin import _MarketEnvPredictionResult
from zservices.market_env.model_feature_contract import MARKET_ENV_ACTIVE_FEATURE_PROFILE, get_market_env_model_feature_names

MARKET_ENV_DAILY_FACTS_SCHEMA_VERSION = "market_env_daily_facts_v2"
MARKET_ENV_DAILY_FACTS_DIR = Path("runtime_data") / "market_env_daily_facts"
MARKET_ENV_DAILY_FACTS_LAST_PATH = Path("runtime_data") / "market_env_daily_facts_last.json"
MARKET_ENV_DAILY_FACTS_PROVENANCE_COLUMNS = (
    "market_env_confidence_semantics",
    "market_env_legacy_cross_axis_confidence",
    "market_env_axis_combined_confidence",
    "market_env_axis_combined_margin",
    "market_env_prediction_source",
    "market_env_probability_distribution_json",
)
TRADING_CALENDAR_PATH = Path("trad_data") / "unified" / "trading_calendar.csv"

logger = get_logger(__name__)

_BOUND_FACTS_FRAMES: ContextVar[Mapping[Path, pd.DataFrame] | None] = ContextVar("bound_market_env_facts_frames", default=None)


def _resolve_trading_calendar_path() -> Path:
    if TRADING_CALENDAR_PATH.exists():
        return TRADING_CALENDAR_PATH
    return Path(__file__).resolve().parents[2] / TRADING_CALENDAR_PATH


def _validate_market_env_trade_date_coverage(
    dates: Iterable[object],
    *,
    required_start_date: str | None = None,
    required_end_date: str | None = None,
) -> dict[str, object]:
    """Require one unique facts row for every open day in the requested range."""
    values = pd.to_datetime(pd.Series(list(dates), dtype="object"), errors="coerce")
    values = values.dropna().dt.normalize()
    if values.empty:
        return {"status": "trade_date_coverage_empty"}
    start_ts = pd.Timestamp(str(required_start_date)).normalize() if required_start_date else values.min()
    end_ts = pd.Timestamp(str(required_end_date)).normalize() if required_end_date else values.max()
    if start_ts > end_ts:
        return {"status": "trade_date_coverage_invalid_range"}
    try:
        calendar = pd.read_csv(_resolve_trading_calendar_path(), dtype={"cal_date": str, "is_open": str})
    except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError) as exc:
        return {"status": "trade_date_calendar_unavailable", "reason": str(exc)}
    if not {"cal_date", "is_open"}.issubset(calendar.columns):
        return {"status": "trade_date_calendar_invalid"}
    calendar_dates = pd.to_datetime(calendar["cal_date"], format="%Y%m%d", errors="coerce").dt.normalize()
    expected = set(
        calendar_dates.loc[
            (calendar["is_open"].astype(str) == "1")
            & (calendar_dates >= start_ts)
            & (calendar_dates <= end_ts)
        ].dropna()
    )
    actual_series = values.loc[(values >= start_ts) & (values <= end_ts)]
    actual = set(actual_series)
    duplicate_count = int(len(actual_series) - len(actual))
    missing = sorted(str(value.date()) for value in expected - actual)
    unexpected = sorted(str(value.date()) for value in actual - expected)
    return {
        "status": "ready" if not missing and not unexpected and duplicate_count == 0 else "trade_date_coverage_invalid",
        "required_start_date": str(start_ts.date()),
        "required_end_date": str(end_ts.date()),
        "expected_open_days": int(len(expected)),
        "actual_unique_days": int(len(actual)),
        "duplicate_days": duplicate_count,
        "missing_days": missing,
        "unexpected_days": unexpected,
    }


def is_bound_market_env_coverage_missing_tail(diagnostics: Mapping[str, object]) -> bool:
    """Recognize a nonempty missing suffix of an otherwise valid bound facts read."""
    missing_days = diagnostics.get("missing_days")
    actual_end_date = diagnostics.get("actual_end_date")
    return (
        diagnostics.get("status") == "bound_trade_date_coverage_invalid"
        and diagnostics.get("duplicate_days") == 0
        and diagnostics.get("unexpected_days") == []
        and isinstance(actual_end_date, str)
        and isinstance(missing_days, list)
        and bool(missing_days)
        and all(isinstance(day, str) and day > actual_end_date for day in missing_days)
    )


def _index_daily_prefix_sha256(*, path: Path, as_of_date: str) -> str:
    """Hash the exact index CSV bytes through the requested trading date."""
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    header = next(reader, None)
    if not header:
        raise ValueError("shadow_index_input_header_missing")
    date_column = next(
        (index for index, name in enumerate(header) if str(name).strip().lower() in {"date", "trade_date"}),
        None,
    )
    if date_column is None:
        raise ValueError("shadow_index_input_date_column_missing")
    end_line = 0
    for row in reader:
        if date_column >= len(row):
            continue
        row_date = pd.to_datetime(row[date_column], errors="coerce")
        if pd.isna(row_date):
            continue
        if row_date.date().isoformat() > str(as_of_date):
            break
        end_line = reader.line_num
    else:
        end_line = reader.line_num
    if end_line == 0:
        raise ValueError(f"shadow_index_input_cutoff_missing:{as_of_date}")
    prefix = b"".join(lines[:end_line])
    if not prefix:
        raise ValueError("shadow_index_input_prefix_empty")
    return hashlib.sha256(prefix).hexdigest()


@contextmanager
def use_bound_market_env_daily_facts_frames(
    *, frames: Mapping[tuple[str, str], pd.DataFrame],
) -> Iterator[None]:
    """Use explicit run-local bound frames; other bindings retain their disk path."""
    scoped_frames = dict(_BOUND_FACTS_FRAMES.get() or {})
    for (index_symbol, version_id), frame in frames.items():
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.name != "trade_date":
            raise ValueError("bound_market_env_snapshot_trade_date_index_required")
        version_id = str(version_id).strip()
        path = MARKET_ENV_DAILY_FACTS_DIR / f"market_env_daily_facts__{index_symbol}__{version_id}.csv"
        scoped_frames[path.resolve()] = frame.copy(deep=True)
    token = _BOUND_FACTS_FRAMES.set(scoped_frames)
    try:
        yield
    finally:
        _BOUND_FACTS_FRAMES.reset(token)


class _MarketEnvDailyFactsServiceProtocol(Protocol):
    _is_model_loaded: bool

    def load_model(self, model_path: str, version: str | None = None) -> bool: ...

    @property
    def config(self) -> object: ...

    def extract_market_features(
        self,
        *,
        index_data: pd.DataFrame,
        timestamp: datetime,
    ) -> MarketStateFeatures: ...

    def is_model_trained(self) -> bool: ...

    def _predict_with_model(self, features: MarketStateFeatures) -> _MarketEnvPredictionResult: ...

    def _normalize_probability_distribution(
        self,
        probability_distribution: Mapping[MarketEnvironment, object] | None,
        *,
        preferred_env: object | None = None,
    ) -> dict[MarketEnvironment, float]: ...


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _coerce_int(value: object, default: int = 0) -> int:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _coerce_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _required_prediction_float(value: object, field_name: str) -> float:
    if isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise RuntimeError(f"market_env_prediction_invalid_{field_name}") from exc
    raise RuntimeError(f"market_env_prediction_invalid_{field_name}")


def _resolve_pointer_path(pointer_path: str | Path | None = None) -> Path:
    return Path(pointer_path) if pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH


def _load_pointer_payload(pointer_path: str | Path | None = None) -> dict[str, object]:
    resolved = _resolve_pointer_path(pointer_path)
    if not resolved.exists():
        return {}
    try:
        payload = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _build_active_context_from_pointer_payload(pointer_payload: dict[str, object]) -> dict[str, object]:
    from zservices.market_env.model_management import ModelRegistry

    payload = pointer_payload if isinstance(pointer_payload, dict) else {}
    if str(payload.get("status") or "").strip().lower() not in {"ready", "attention"}:
        return {}
    version_id = str(payload.get("model_version_id") or "").strip()
    if not version_id:
        return {}

    registry = ModelRegistry("models/registry")
    version = registry.get_version(version_id)
    if version is None:
        return {}
    tags = [str(x) for x in (version.tags or []) if str(x)]
    if "market_env" not in tags:
        return {}

    perf = version.performance_metrics if isinstance(version.performance_metrics, dict) else {}
    raw_feature_names = perf.get("feature_names")
    feature_names = raw_feature_names if isinstance(raw_feature_names, list) else []
    raw_sample_dates = perf.get("sample_dates")
    sample_dates = raw_sample_dates if isinstance(raw_sample_dates, dict) else {}
    feature_profile = (
        str(payload.get("model_feature_profile") or "").strip()
        or str(perf.get("model_feature_profile") or "").strip()
        or str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    )
    feature_count = _coerce_int(
        payload.get("model_feature_count"),
        len(feature_names) or len(get_market_env_model_feature_names(profile=feature_profile)),
    )
    model_path = Path("models/registry") / "models" / f"{version_id}.pkl"
    if not model_path.exists():
        return {}

    return {
        "status": "ready",
        "model_version_id": str(version.version_id or version_id),
        "model_path": str(model_path).replace("\\", "/"),
        "model_feature_profile": str(feature_profile),
        "model_feature_count": int(feature_count),
        "model_training_sample_start_date": str(sample_dates.get("start") or ""),
        "model_training_sample_end_date": str(sample_dates.get("end") or ""),
        "model_training_sample_dates_source": "registry.performance_metrics.sample_dates",
        "tags": list(tags),
        "source": "formal_pointer",
        "pointer_generated_at": str(payload.get("generated_at_utc") or "").strip() or None,
        "pointer_path": str(_resolve_pointer_path()).replace("\\", "/"),
    }


def resolve_market_env_model_context(model_version_id: str) -> dict[str, object]:
    """Resolve one immutable MarketEnv model version without consulting active state."""

    from zservices.market_env.model_management import ModelRegistry

    version_id = str(model_version_id or "").strip()
    if not version_id:
        return {"status": "model_version_id_missing"}
    version = ModelRegistry("models/registry").get_version(version_id)
    if version is None:
        return {"status": "model_version_missing", "model_version_id": version_id}
    tags = [str(item) for item in (version.tags or []) if str(item)]
    if "market_env" not in tags:
        return {
            "status": "model_version_not_market_env",
            "model_version_id": version_id,
            "tags": tags,
        }
    performance = version.performance_metrics if isinstance(version.performance_metrics, dict) else {}
    raw_feature_names = performance.get("feature_names")
    feature_names = raw_feature_names if isinstance(raw_feature_names, list) else []
    raw_sample_dates = performance.get("sample_dates")
    sample_dates = raw_sample_dates if isinstance(raw_sample_dates, dict) else {}
    feature_profile = str(
        performance.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE
    )
    model_path = Path("models/registry") / "models" / f"{version_id}.pkl"
    if not model_path.exists():
        return {
            "status": "model_file_missing",
            "model_version_id": version_id,
            "model_path": str(model_path).replace("\\", "/"),
        }
    try:
        model_content_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    except OSError:
        return {
            "status": "model_file_missing",
            "model_version_id": version_id,
            "model_path": str(model_path).replace("\\", "/"),
        }
    return {
        "status": "ready",
        "model_version_id": version_id,
        "model_path": str(model_path).replace("\\", "/"),
        "model_created_at": version.created_at.isoformat(),
        "model_content_sha256": model_content_sha256,
        "model_feature_profile": feature_profile,
        "model_feature_count": int(
            len(feature_names)
            or len(get_market_env_model_feature_names(profile=feature_profile))
        ),
        "model_training_sample_start_date": str(sample_dates.get("start") or ""),
        "model_training_sample_end_date": str(sample_dates.get("end") or ""),
        "model_training_sample_dates_source": "registry.performance_metrics.sample_dates",
        "tags": tags,
        "source": "registry_bound_version",
    }


def resolve_market_env_model_context_for_as_of(
    as_of_date: str,
) -> dict[str, object]:
    """Resolve the newest usable MarketEnv model whose fit window ends by ``as_of_date``.

    This is a read-only PIT resolver for training/research input binding.  It never
    consults or changes the active pointer.  Versions without a valid
    ``performance_metrics.sample_dates.end`` or without a local model file are
    ineligible; when no eligible version exists the result is explicitly blocked.
    """

    cutoff = str(as_of_date or "").strip()
    try:
        cutoff_day = date.fromisoformat(cutoff)
    except (TypeError, ValueError):
        return {
            "status": "market_env_pit_as_of_date_invalid",
            "as_of_date": cutoff,
            "source": "registry_pit_resolver",
        }

    from zservices.market_env.model_management import ModelRegistry

    registry = ModelRegistry("models/registry")
    eligible: list[tuple[date, datetime, str]] = []
    for version in registry.list_versions(model_type="KMeansTransformer", tags=["market_env"], limit=max(len(registry.versions), 1)):
        performance = version.performance_metrics if isinstance(version.performance_metrics, dict) else {}
        raw_sample_dates = performance.get("sample_dates")
        sample_dates = raw_sample_dates if isinstance(raw_sample_dates, dict) else {}
        fit_end = str(sample_dates.get("end") or "").strip()
        try:
            fit_end_day = date.fromisoformat(fit_end)
        except (TypeError, ValueError):
            continue
        model_path = Path("models/registry") / "models" / f"{version.version_id}.pkl"
        if fit_end_day > cutoff_day or not model_path.exists():
            continue
        eligible.append((fit_end_day, version.created_at, str(version.version_id)))

    if not eligible:
        return {
            "status": "market_env_pit_model_unavailable",
            "as_of_date": cutoff,
            "source": "registry_pit_resolver",
            "selection_rule": "sample_dates.end<=as_of_date",
        }

    _, _, selected_version_id = max(eligible, key=lambda item: (item[0], item[1], item[2]))
    selected_context = resolve_market_env_model_context(selected_version_id)
    if str(selected_context.get("status") or "") != "ready":
        return {
            "status": "market_env_pit_model_unavailable",
            "as_of_date": cutoff,
            "source": "registry_pit_resolver",
            "selection_rule": "sample_dates.end<=as_of_date",
            "reason": str(selected_context.get("status") or "selected_model_not_ready"),
        }
    selected_context.update(
        {
            "source": "registry_pit_resolver",
            "source_semantics": "latest_fit_end_not_after_as_of",
            "as_of_date": cutoff,
            "selection_rule": "sample_dates.end<=as_of_date",
        }
    )
    return selected_context


def _log_index_ohlcv_pandera_validation_result(
    data: pd.DataFrame,
    *,
    enabled: bool | None = None,
) -> None:
    report = validate_dataframe_contract(
        data,
        "stock_ohlcv",
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return
    report_path = append_pandera_readonly_alert(
        source="zservices.market_env.daily_facts_runtime",
        data_type="stock_ohlcv",
        contract_name="stock_ohlcv",
        report=report,
        extra={"module": "market_env_daily_facts"},
    )
    messages = [str(getattr(issue, "message", "")).strip() for issue in report.issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    logger.warning(
        "market_env index daily OHLCV Pandera 契约校验发现问题，但当前保持只读告警 [errors=%s, preview=%s, report_path=%s]",
        int(report.error_files),
        preview,
        str(report_path or ""),
    )


def _log_market_env_daily_facts_pandera_validation_result(
    data: pd.DataFrame,
    *,
    enabled: bool | None = None,
) -> None:
    report = validate_dataframe_contract(
        data,
        "market_env_daily_facts",
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return
    report_path = append_pandera_readonly_alert(
        source="zservices.market_env.daily_facts_runtime",
        data_type="market_env_daily_facts",
        contract_name="market_env_daily_facts",
        report=report,
        extra={"module": "market_env_daily_facts_output"},
    )
    messages = [str(getattr(issue, "message", "")).strip() for issue in report.issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    logger.warning(
        "market_env daily facts Pandera 契约校验发现问题，但当前保持只读告警 [errors=%s, preview=%s, report_path=%s]",
        int(report.error_files),
        preview,
        str(report_path or ""),
    )


def _sanitize_index_daily_ohlcv_frame(
    frame: pd.DataFrame,
    *,
    date_column: str = "date",
    pandera_enabled: bool | None = None,
) -> pd.DataFrame:
    work = sanitize_index_daily_ohlcv_frame(frame, date_column=date_column)
    _log_index_ohlcv_pandera_validation_result(work, enabled=pandera_enabled)
    return work


def _load_index_daily_csv(
    symbol: str,
    *,
    as_of_date: str | None = None,
    pandera_enabled: bool | None = None,
) -> pd.DataFrame:
    path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index daily csv not found: {path}")
    df = pd.read_csv(path)
    df = _sanitize_index_daily_ohlcv_frame(
        df,
        date_column="date",
        pandera_enabled=pandera_enabled,
    )
    if as_of_date:
        df = df[df["date"] <= pd.Timestamp(str(as_of_date))].reset_index(drop=True)
    return df


def _build_market_env_default_feature_row() -> dict[str, float]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        build_market_env_probability_observation_features,
    )

    values = build_market_env_probability_observation_features(
        probability_distribution=None,
        market_env_confidence=0.0,
        market_trend_direction="sideways",
        market_volatility_state="medium",
    )
    return {
        str(name): float(values[idx])
        for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    }


def _build_market_env_default_model_feature_row() -> dict[str, float]:
    return {
        str(name): 0.0
        for name in get_market_env_model_feature_names(profile=MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    }


def _build_market_env_default_semantic_row() -> dict[str, object]:
    return {
        "market_env_confidence": 0.0,
        "market_env_confidence_semantics": "direction_volatility_axis_combined",
        "market_env_legacy_cross_axis_confidence": 0.0,
        "market_env_direction_confidence": 0.0,
        "market_env_direction_top2_margin": 0.0,
        "market_env_volatility_confidence": 0.0,
        "market_env_volatility_top2_margin": 0.0,
        "market_env_axis_combined_state": "probability_distribution_missing",
        "market_env_axis_combined_confidence": 0.0,
        "market_env_axis_combined_margin": 0.0,
        "market_env_axis_uncertain_flag": 1.0,
        "market_env_prediction_source": "insufficient_lookback_no_prediction",
        "market_env_probability_distribution_json": "{}",
        "market_trend_direction": "sideways",
        "market_trend_strength": 0.0,
        "market_volatility_state": "medium",
    }


def _serialize_market_env_probability_distribution(probability_distribution: object) -> str:
    if not isinstance(probability_distribution, dict):
        return "{}"
    normalized: dict[str, float] = {}
    for env, value in probability_distribution.items():
        key = str(getattr(env, "value", env))
        try:
            parsed = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if not np.isfinite(parsed):
            continue
        normalized[key] = float(parsed)
    return json.dumps(normalized, ensure_ascii=True, sort_keys=True)


def _predict_market_env_daily_fact_row(
    *,
    market_env_service: _MarketEnvDailyFactsServiceProtocol,
    index_window: pd.DataFrame,
    timestamp: datetime,
) -> dict[str, object]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        MarketEnvJudgeOutputContract,
        build_market_env_axis_probability_read,
        build_market_env_probability_observation_features,
    )

    features = market_env_service.extract_market_features(
        index_data=index_window,
        timestamp=timestamp,
    )
    model_feature_names = get_market_env_model_feature_names(
        profile=getattr(getattr(market_env_service, "config", None), "model_feature_profile", None)
        or MARKET_ENV_ACTIVE_FEATURE_PROFILE
    )
    model_feature_row = {
        str(name): float(getattr(features, str(name), 0.0) or 0.0)
        for name in model_feature_names
    }
    model_prediction_ready = bool(getattr(market_env_service, "_is_model_loaded", False)) and bool(
        market_env_service.is_model_trained()
    )
    if not model_prediction_ready:
        raise RuntimeError("market_env_model_not_ready_for_daily_facts")
    prediction_result = market_env_service._predict_with_model(features)  # noqa: SLF001
    raw_environment = prediction_result.get("environment")
    if not isinstance(raw_environment, MarketEnvironment):
        raise RuntimeError("market_env_prediction_invalid_environment")
    raw_volatility_state = prediction_result.get("volatility_state")
    if not isinstance(raw_volatility_state, VolatilityState):
        raise RuntimeError("market_env_prediction_invalid_volatility_state")
    raw_trend_direction = prediction_result.get("trend_direction")
    if not isinstance(raw_trend_direction, TrendDirection):
        raise RuntimeError("market_env_prediction_invalid_trend_direction")
    raw_probability_distribution = prediction_result.get("probability_distribution")
    probability_distribution = market_env_service._normalize_probability_distribution(  # noqa: SLF001
        raw_probability_distribution if isinstance(raw_probability_distribution, dict) else None,
        preferred_env=raw_environment,
    )
    probability_distribution_payload = {
        str(getattr(env, "value", env)): float(prob)
        for env, prob in dict(probability_distribution or {}).items()
    }
    axis_read = build_market_env_axis_probability_read(probability_distribution_payload)
    axis_confidence = _coerce_float(axis_read.get("probability_combined_confidence"), 0.0)
    state = MarketEnvJudgeOutputContract(
        environment=raw_environment,
        confidence=axis_confidence,
        probability_distribution=probability_distribution,
        volatility_state=raw_volatility_state,
        trend_direction=raw_trend_direction,
        trend_strength=_required_prediction_float(prediction_result.get("trend_strength"), "trend_strength"),
        timestamp=timestamp,
        processing_time_ms=_coerce_float(prediction_result.get("processing_time_ms"), 0.0),
        model_version=getattr(getattr(market_env_service, "config", None), "model_version", None),
    )
    values = build_market_env_probability_observation_features(
        probability_distribution=probability_distribution_payload,
        market_env_confidence=float(state.confidence),
        market_trend_direction=getattr(state.trend_direction, "value", str(state.trend_direction)),
        market_volatility_state=getattr(state.volatility_state, "value", str(state.volatility_state)),
    )
    feature_row = {
        str(name): float(values[idx])
        for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    }
    return {
        "market_env_confidence": float(state.confidence),
        "market_env_confidence_semantics": "direction_volatility_axis_combined",
        "market_env_legacy_cross_axis_confidence": float(
            _coerce_float(
                prediction_result.get("legacy_cross_axis_confidence", prediction_result.get("confidence")),
                0.0,
            )
        ),
        "market_env_direction_confidence": _coerce_float(axis_read.get("probability_direction_confidence"), 0.0),
        "market_env_direction_top2_margin": _coerce_float(axis_read.get("probability_direction_top2_margin"), 0.0),
        "market_env_volatility_confidence": _coerce_float(axis_read.get("probability_volatility_confidence"), 0.0),
        "market_env_volatility_top2_margin": _coerce_float(axis_read.get("probability_volatility_top2_margin"), 0.0),
        "market_env_axis_combined_state": str(
            axis_read.get("probability_combined_state")
            or "probability_distribution_missing"
        ),
        "market_env_axis_combined_confidence": _coerce_float(axis_read.get("probability_combined_confidence"), 0.0),
        "market_env_axis_combined_margin": _coerce_float(axis_read.get("probability_combined_margin"), 0.0),
        "market_env_axis_uncertain_flag": 1.0 if bool(axis_read.get("probability_axis_uncertain")) else 0.0,
        "market_env_prediction_source": "model_predict_proba",
        "market_env_probability_distribution_json": _serialize_market_env_probability_distribution(
            probability_distribution
        ),
        "market_trend_direction": getattr(state.trend_direction, "value", str(state.trend_direction)),
        "market_trend_strength": float(state.trend_strength),
        "market_volatility_state": getattr(state.volatility_state, "value", str(state.volatility_state)),
        **feature_row,
        **model_feature_row,
    }


def build_market_env_daily_facts_frame(
    *,
    index_df: pd.DataFrame,
    market_env_service: _MarketEnvDailyFactsServiceProtocol,
    lookback_days: int,
    model_version_id: str,
) -> pd.DataFrame:
    work = index_df.copy()
    if "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    elif "date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["date"], errors="coerce").dt.normalize()
    else:
        raise ValueError("index_df missing trade_date/date column")
    work = work.dropna(subset=["trade_date"]).sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")
    if work.empty:
        return pd.DataFrame()

    rows: list[dict[str, object]] = []
    lookback = max(20, int(lookback_days))
    default_row = _build_market_env_default_feature_row()
    for idx in range(len(work)):
        end_ts = pd.Timestamp(work["trade_date"].iloc[idx]).to_pydatetime()
        start_idx = max(0, int(idx) - int(lookback) + 1)
        window = work.iloc[start_idx : idx + 1].copy()
        window["trade_date"] = pd.to_datetime(window["trade_date"]).dt.strftime("%Y%m%d")
        fact_row = (
            _predict_market_env_daily_fact_row(
                market_env_service=market_env_service,
                index_window=window,
                timestamp=end_ts,
            )
            if len(window) >= 20
            else {
                **_build_market_env_default_semantic_row(),
                **dict(default_row),
            }
        )
        rows.append(
            {
                "trade_date": pd.Timestamp(work["trade_date"].iloc[idx]).date().isoformat(),
                "market_env_model_version_id": str(model_version_id or ""),
                **fact_row,
            }
        )
    return pd.DataFrame(rows)


def build_market_env_daily_facts_frame_for_model_version(
    *,
    model_version_id: str,
    index_symbol: str,
    as_of_date: str,
    lookback_days: int,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Build an immutable, in-memory facts frame for one research run.

    This reuses the canonical facts producer but deliberately does not write a
    CSV or update the formal pointer.  The caller must bind the returned frame
    to the run-local facts context and persist its content digest in the replay
    identity.  A model-version mismatch or missing source data remains a hard
    failure; another model version is never used as a fallback.
    """

    version_id = str(model_version_id or "").strip()
    symbol = str(index_symbol or "").strip()
    cutoff = str(as_of_date or "").strip()
    if not version_id:
        return pd.DataFrame(), {"status": "model_version_id_missing"}
    if not symbol:
        return pd.DataFrame(), {"status": "index_symbol_missing", "model_version_id": version_id}
    if not cutoff:
        return pd.DataFrame(), {"status": "as_of_date_missing", "model_version_id": version_id}

    context = resolve_market_env_model_context(version_id)
    if str(context.get("status") or "") != "ready":
        return pd.DataFrame(), {**dict(context), "source": "research_run_local_facts"}

    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory

    service = cast(
        _MarketEnvDailyFactsServiceProtocol,
        MarketEnvJudgeFactory().create_market_env_judge(config={"model_version": version_id}),
    )
    if not service.load_model(str(context.get("model_path") or ""), version=version_id):
        raise RuntimeError(f"market_env_daily_facts_load_model_failed:{version_id}")
    index_df = _load_index_daily_csv(symbol, as_of_date=cutoff)
    frame = build_market_env_daily_facts_frame(
        index_df=index_df,
        market_env_service=service,
        lookback_days=int(lookback_days),
        model_version_id=version_id,
    )
    if frame.empty:
        return pd.DataFrame(), {
            "status": "research_bound_facts_empty",
            "source": "research_run_local_facts",
            "model_version_id": version_id,
            "index_symbol": symbol,
            "as_of_date": cutoff,
        }
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(
        subset=["trade_date"], keep="last"
    ).set_index("trade_date").sort_index()
    actual_end = str(pd.Timestamp(frame.index.max()).date())
    if actual_end < cutoff:
        return pd.DataFrame(), {
            "status": "bound_range_not_covered_end",
            "source": "research_run_local_facts",
            "model_version_id": version_id,
            "index_symbol": symbol,
            "required_end_date": cutoff,
            "actual_end_date": actual_end,
        }
    return frame, {
        "status": "ready",
        "source": "research_run_local_facts",
        "binding_semantics": "immutable_run_local_model_version",
        "model_version_id": version_id,
        "index_symbol": symbol,
        "required_end_date": cutoff,
        "actual_end_date": actual_end,
        "rows": int(len(frame)),
        "pointer_updated": False,
        "formal_global_facts_unchanged": True,
    }


def build_market_env_daily_facts_frame_for_shadow_manifest(
    *,
    evidence_id: str,
    manifest_path: str | Path,
    expected_manifest_sha256: str,
    expected_model_sha256: str,
    expected_index_sha256: str,
    pit_cutoff_date: str,
    index_symbol: str,
    as_of_date: str,
    lookback_days: int,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Build run-local facts only from a frozen, isolated shadow artifact."""
    evidence_root = (Path("runtime_data") / "stock_selector_prequential_oos" / evidence_id / "market_env_shadow").resolve()
    try:
        resolved_manifest = Path(manifest_path).resolve(strict=True)
        if not resolved_manifest.is_relative_to(evidence_root):
            return pd.DataFrame(), {"status": "shadow_manifest_outside_evidence_root"}
        manifest_bytes = resolved_manifest.read_bytes()
        manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
        if manifest_sha256 != str(expected_manifest_sha256).lower():
            return pd.DataFrame(), {"status": "shadow_manifest_digest_mismatch"}
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        if not isinstance(manifest, dict):
            return pd.DataFrame(), {"status": "shadow_manifest_invalid"}
        metadata = manifest.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        contract = metadata.get("shadow_training_contract")
        contract = contract if isinstance(contract, dict) else {}
        model_path = Path(str(manifest.get("model_path") or "")).resolve(strict=True)
        model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
        source_index_path = Path("trad_data/unified/raw/index/daily") / f"{index_symbol}_daily.csv"
        source_index_sha256 = _index_daily_prefix_sha256(
            path=source_index_path,
            as_of_date=str(as_of_date),
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        return pd.DataFrame(), {"status": "shadow_artifact_unavailable", "reason": str(exc)}

    if not model_path.is_relative_to(evidence_root):
        return pd.DataFrame(), {"status": "shadow_model_outside_evidence_root"}
    if model_sha256 != str(expected_model_sha256).lower():
        return pd.DataFrame(), {"status": "shadow_model_digest_mismatch"}
    if source_index_sha256 != str(expected_index_sha256).lower():
        return pd.DataFrame(), {"status": "shadow_index_input_digest_mismatch"}
    manifest_as_of_date = str(manifest.get("as_of_date") or "")
    manifest_data_end_date = str(manifest.get("data_end_date") or "")
    try:
        manifest_as_of_day = date.fromisoformat(manifest_as_of_date)
        manifest_data_end_day = date.fromisoformat(manifest_data_end_date)
        pit_cutoff_day = date.fromisoformat(str(pit_cutoff_date))
    except ValueError:
        return pd.DataFrame(), {"status": "shadow_manifest_date_invalid"}
    # A PIT model may have been fit earlier than the first OOS train cutoff.
    # Keep the manifest's own dates internally consistent and reject only
    # future fit data; exact date equality would reject valid stale-but-PIT input.
    if (
        manifest.get("status") != "completed"
        or manifest.get("shadow_training") is not True
        or manifest.get("model_source_scope") != "research_only_shadow"
        or manifest.get("training_executed") is not True
        or manifest.get("model_artifact_written") is not True
        or manifest.get("formal_latest_written") is not False
        or manifest.get("formal_history_written") is not False
        or manifest.get("active_pointer_updated") is not False
        or manifest.get("daily_facts_written") is not False
        or contract.get("formal_registry_updated") is not False
        or contract.get("active_pointer_updated") is not False
        or contract.get("daily_facts_written") is not False
        or str(manifest.get("primary_index") or "") != str(index_symbol)
        or manifest_as_of_day != manifest_data_end_day
        or manifest_data_end_day > pit_cutoff_day
        or not str(manifest.get("model_version_id") or "").startswith("shadow_kmeans_transformer_")
    ):
        return pd.DataFrame(), {"status": "shadow_manifest_contract_invalid"}
    feature_contract = metadata.get("model_feature_contract")
    feature_contract = feature_contract if isinstance(feature_contract, dict) else {}
    feature_profile = str(metadata.get("model_feature_profile") or feature_contract.get("profile") or "")
    if feature_profile != MARKET_ENV_ACTIVE_FEATURE_PROFILE:
        return pd.DataFrame(), {"status": "shadow_feature_profile_invalid", "feature_profile": feature_profile}

    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory

    model_version_id = str(manifest.get("model_version_id") or "").strip()
    service = cast(
        _MarketEnvDailyFactsServiceProtocol,
        MarketEnvJudgeFactory().create_market_env_judge(
            config={"model_version": model_version_id, "model_feature_profile": feature_profile}
        ),
    )
    if not service.load_model(str(model_path), version=model_version_id):
        return pd.DataFrame(), {"status": "shadow_model_load_failed", "model_version_id": model_version_id}
    index_df = _load_index_daily_csv(str(index_symbol), as_of_date=str(as_of_date))
    frame = build_market_env_daily_facts_frame(
        index_df=index_df,
        market_env_service=service,
        lookback_days=int(lookback_days),
        model_version_id=model_version_id,
    )
    if frame.empty:
        return pd.DataFrame(), {"status": "shadow_facts_empty", "model_version_id": model_version_id}
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last")
    frame = frame.set_index("trade_date").sort_index()
    canonical_csv = frame.to_csv(index=True, date_format="%Y-%m-%d", float_format="%.17g", lineterminator="\n")
    return frame, {
        "status": "ready",
        "model_source_scope": "research_only_shadow",
        "model_version_id": model_version_id,
        "model_fit_end_date": manifest_data_end_date,
        "pit_cutoff_date": str(pit_cutoff_date),
        "model_feature_profile": feature_profile,
        "shadow_manifest_sha256": manifest_sha256,
        "shadow_model_sha256": model_sha256,
        "source_index_sha256": source_index_sha256,
        "facts_content_sha256": hashlib.sha256(canonical_csv.encode("utf-8")).hexdigest(),
        "facts_range_start_date": str(pd.Timestamp(frame.index.min()).date()),
        "facts_range_end_date": str(pd.Timestamp(frame.index.max()).date()),
        "rows": int(len(frame)),
        "formal_registry_unchanged": True,
        "formal_daily_facts_unchanged": True,
    }


def resolve_active_market_env_model_context() -> dict[str, object]:
    pointer_ctx = _build_active_context_from_pointer_payload(_load_pointer_payload())
    if pointer_ctx:
        return dict(pointer_ctx)
    return {"status": "active_model_pointer_unavailable", "reason": "active_market_env_pointer_missing_or_invalid"}


def _load_daily_facts_csv(path: Path, *, deduplicate: bool = True) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_daily_facts_missing_trade_date:{path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"])
    if deduplicate:
        frame = frame.drop_duplicates(subset=["trade_date"], keep="last")
    frame = frame.sort_values("trade_date")
    if "market_env_axis_combined_state" in frame.columns:
        state = frame["market_env_axis_combined_state"].astype("string").str.strip()
        frame["market_env_axis_combined_state"] = state.mask(
            state.isna() | state.eq(""),
            "probability_distribution_missing",
        )
    return frame.reset_index(drop=True)


def _build_incremental_slice(
    *,
    index_df: pd.DataFrame,
    existing_trade_date_max: str,
    lookback_days: int,
) -> pd.DataFrame:
    work = index_df.copy()
    if "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    elif "date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["date"], errors="coerce").dt.normalize()
    else:
        raise ValueError("index_df missing trade_date/date column")
    work = work.dropna(subset=["trade_date"]).sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last").reset_index(drop=True)
    if work.empty:
        return work
    last_ts = pd.Timestamp(str(existing_trade_date_max)).normalize()
    missing_idx = work.index[work["trade_date"] > last_ts].tolist()
    if not missing_idx:
        return pd.DataFrame()
    start_idx = max(0, int(missing_idx[0]) - max(20, int(lookback_days)) + 1)
    return work.iloc[start_idx:].reset_index(drop=True)


def refresh_market_env_daily_facts_for_model(
    *,
    model_version_id: str,
    model_path: str,
    index_symbols: list[str],
    as_of_date: str | None,
    lookback_days: int,
    model_feature_profile: str,
    model_feature_count: int,
    pointer_path: str | Path | None = None,
    update_pointer: bool = True,
    pandera_enabled: bool | None = None,
    validate_trade_date_coverage: bool = False,
) -> dict[str, object]:
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory

    _ensure_dir(MARKET_ENV_DAILY_FACTS_DIR)
    resolved_pointer_path = _resolve_pointer_path(pointer_path)
    if update_pointer:
        _ensure_dir(resolved_pointer_path.parent)

    svc = cast(
        _MarketEnvDailyFactsServiceProtocol,
        MarketEnvJudgeFactory().create_market_env_judge(
            config={"model_version": str(model_version_id)}
        ),
    )
    ok = svc.load_model(str(model_path), version=str(model_version_id))
    if not ok:
        raise RuntimeError(f"market_env_daily_facts_load_model_failed:{model_version_id}")

    requested_symbols = [str(x).strip() for x in (index_symbols or []) if str(x).strip()]
    pointer_payload = _load_pointer_payload(resolved_pointer_path) if update_pointer else {
        "status": "ready",
        "model_version_id": str(model_version_id),
        "lookback_days": int(lookback_days),
        "files_by_index_symbol": {
            symbol: {
                "path": str(
                    MARKET_ENV_DAILY_FACTS_DIR
                    / f"market_env_daily_facts__{symbol}__{model_version_id}.csv"
                ).replace("\\", "/")
            }
            for symbol in requested_symbols
            if (
                MARKET_ENV_DAILY_FACTS_DIR
                / f"market_env_daily_facts__{symbol}__{model_version_id}.csv"
            ).exists()
        },
    }
    pointer_ready = str(pointer_payload.get("status") or "").lower() == "ready"
    pointer_same_model = str(pointer_payload.get("model_version_id") or "") == str(model_version_id or "")
    pointer_same_lookback = _coerce_int(pointer_payload.get("lookback_days"), 0) == int(lookback_days)
    raw_files_by_index_symbol_prev = pointer_payload.get("files_by_index_symbol")
    files_by_index_symbol_prev = (
        raw_files_by_index_symbol_prev
        if isinstance(raw_files_by_index_symbol_prev, dict)
        else {}
    )
    previous_files_by_index_symbol: dict[str, object] = {
        str(symbol): payload
        for symbol, payload in files_by_index_symbol_prev.items()
        if str(symbol).strip()
    }

    preserve_previous_symbols = bool(pointer_ready and pointer_same_model and pointer_same_lookback)
    files_by_index_symbol: dict[str, object] = (
        {
            str(symbol): dict(payload)
            for symbol, payload in previous_files_by_index_symbol.items()
            if str(symbol).strip() and isinstance(payload, dict)
        }
        if preserve_previous_symbols
        else {}
    )
    preserved_index_symbols = sorted(
        str(symbol)
        for symbol in files_by_index_symbol.keys()
        if str(symbol) not in set(requested_symbols)
    )
    refreshed_any = False
    expected_feature_names = list(
        get_market_env_model_feature_names(profile=str(model_feature_profile or MARKET_ENV_ACTIVE_FEATURE_PROFILE))
    )
    for symbol in requested_symbols:
        idx_df = _load_index_daily_csv(symbol, as_of_date=as_of_date)
        target_trade_date_max = (
            str(pd.to_datetime(idx_df["date"], errors="coerce").dropna().max().date())
            if not idx_df.empty and "date" in idx_df.columns
            else ""
        )
        symbol_prev = previous_files_by_index_symbol.get(str(symbol))
        reuse_existing = bool(pointer_ready and pointer_same_model and pointer_same_lookback and isinstance(symbol_prev, dict))
        frame: pd.DataFrame
        refresh_mode = "full_rebuild"
        existing_trade_date_max = ""
        if reuse_existing and isinstance(symbol_prev, dict):
            prev_path = Path(str(symbol_prev.get("path") or ""))
            if prev_path.exists():
                existing_frame = _load_daily_facts_csv(prev_path)
                missing_feature_columns = [
                    name for name in expected_feature_names if str(name) not in set(existing_frame.columns)
                ]
                missing_provenance_columns = [
                    name
                    for name in MARKET_ENV_DAILY_FACTS_PROVENANCE_COLUMNS
                    if str(name) not in set(existing_frame.columns)
                ]
                existing_trade_date_max = str(existing_frame["trade_date"].iloc[-1].date()) if not existing_frame.empty else ""
                if missing_feature_columns:
                    frame = build_market_env_daily_facts_frame(
                        index_df=idx_df,
                        market_env_service=svc,
                        lookback_days=int(lookback_days),
                        model_version_id=str(model_version_id),
                    )
                    refresh_mode = "full_rebuild_missing_feature_columns"
                    refreshed_any = True
                elif missing_provenance_columns:
                    frame = build_market_env_daily_facts_frame(
                        index_df=idx_df,
                        market_env_service=svc,
                        lookback_days=int(lookback_days),
                        model_version_id=str(model_version_id),
                    )
                    refresh_mode = "full_rebuild_missing_provenance_columns"
                    refreshed_any = True
                elif existing_trade_date_max and target_trade_date_max and existing_trade_date_max >= target_trade_date_max:
                    frame = existing_frame
                    refresh_mode = "up_to_date"
                else:
                    incremental_slice = _build_incremental_slice(
                        index_df=idx_df,
                        existing_trade_date_max=str(existing_trade_date_max or ""),
                        lookback_days=int(lookback_days),
                    )
                    if incremental_slice.empty:
                        frame = existing_frame
                        refresh_mode = "up_to_date"
                    else:
                        delta_frame = build_market_env_daily_facts_frame(
                            index_df=incremental_slice,
                            market_env_service=svc,
                            lookback_days=int(lookback_days),
                            model_version_id=str(model_version_id),
                        )
                        if not delta_frame.empty and existing_trade_date_max:
                            delta_frame = delta_frame[
                                pd.to_datetime(delta_frame["trade_date"], errors="coerce").dt.normalize()
                                > pd.Timestamp(str(existing_trade_date_max)).normalize()
                            ].reset_index(drop=True)
                        frame = pd.concat([existing_frame, delta_frame], ignore_index=True)
                        frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
                        frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date").reset_index(drop=True)
                        frame["trade_date"] = frame["trade_date"].dt.date.astype(str)
                        refresh_mode = "incremental_append"
                        refreshed_any = True
            else:
                frame = build_market_env_daily_facts_frame(
                    index_df=idx_df,
                    market_env_service=svc,
                    lookback_days=int(lookback_days),
                    model_version_id=str(model_version_id),
                )
                refreshed_any = True
        else:
            frame = build_market_env_daily_facts_frame(
                index_df=idx_df,
                market_env_service=svc,
                lookback_days=int(lookback_days),
                model_version_id=str(model_version_id),
            )
            refreshed_any = True

        if frame.empty:
            files_by_index_symbol[str(symbol)] = {
                "status": "empty",
                "coverage_ready": False,
                "path": "",
                "row_count": 0,
                "trade_date_min": "",
                "trade_date_max": "",
                "refresh_mode": str(refresh_mode),
                "target_trade_date_max": str(target_trade_date_max or ""),
            }
            overall_ready = False
            continue
        actual_trade_date_max = str(frame["trade_date"].iloc[-1]) if len(frame) else ""
        trade_date_coverage = (
            _validate_market_env_trade_date_coverage(
                frame["trade_date"],
                required_start_date=str(frame["trade_date"].iloc[0]),
                required_end_date=(
                    max(str(pd.Timestamp(actual_trade_date_max).date()), str(pd.Timestamp(as_of_date).date()))
                    if as_of_date else actual_trade_date_max
                ),
            )
            if validate_trade_date_coverage
            else {"status": "unchecked_by_compatibility_caller"}
        )
        coverage_ready = bool(actual_trade_date_max) and (
            not validate_trade_date_coverage
            or str(trade_date_coverage.get("status") or "") == "ready"
        ) and (
            not str(target_trade_date_max or "") or str(actual_trade_date_max) >= str(target_trade_date_max)
        )
        if not coverage_ready:
            files_by_index_symbol[str(symbol)] = {
                "status": "attention",
                "coverage_ready": False,
                "path": str(symbol_prev.get("path") or "") if isinstance(symbol_prev, dict) else "",
                "row_count": int(len(frame)),
                "trade_date_min": str(frame["trade_date"].iloc[0]) if len(frame) else "",
                "trade_date_max": str(actual_trade_date_max),
                "refresh_mode": str(refresh_mode),
                "target_trade_date_max": str(target_trade_date_max or ""),
                "trade_date_coverage": trade_date_coverage,
            }
            overall_ready = False
            continue
        _log_market_env_daily_facts_pandera_validation_result(frame, enabled=pandera_enabled)
        out_path = MARKET_ENV_DAILY_FACTS_DIR / f"market_env_daily_facts__{symbol}__{model_version_id}.csv"
        AtomicFileWriter.write_csv(frame, out_path, index=False)
        files_by_index_symbol[str(symbol)] = {
            "status": "ready" if coverage_ready else "attention",
            "coverage_ready": bool(coverage_ready),
            "path": str(out_path).replace("\\", "/"),
            "row_count": int(len(frame)),
            "trade_date_min": str(frame["trade_date"].iloc[0]) if len(frame) else "",
            "trade_date_max": str(actual_trade_date_max),
            "refresh_mode": str(refresh_mode),
            "target_trade_date_max": str(target_trade_date_max or ""),
            "trade_date_coverage": trade_date_coverage,
        }
    overall_ready = bool(files_by_index_symbol) and all(
        str(item.get("status") or "") == "ready"
        and bool(item.get("coverage_ready"))
        and str(item.get("path") or "").strip()
        for item in files_by_index_symbol.values()
        if isinstance(item, dict)
    )

    generated_at_utc = _utc_now_iso()
    last_payload = {
        "status": "ready" if overall_ready else "attention",
        "schema_version": str(MARKET_ENV_DAILY_FACTS_SCHEMA_VERSION),
        "generated_at_utc": generated_at_utc,
        "model_version_id": str(model_version_id),
        "model_feature_profile": str(model_feature_profile),
        "model_feature_count": int(model_feature_count),
        "lookback_days": int(lookback_days),
        "as_of_date": str(as_of_date or ""),
        "requested_index_symbols": list(requested_symbols),
        "preserved_index_symbols": list(preserved_index_symbols),
        "files_by_index_symbol": files_by_index_symbol,
    }
    pointer_updated = bool(update_pointer and (overall_ready or not validate_trade_date_coverage))
    if pointer_updated:
        AtomicFileWriter.write_text(
            resolved_pointer_path,
            json.dumps(last_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return {
        "status": "ready" if overall_ready else "attention",
        "success": bool(overall_ready),
        "schema_version": str(MARKET_ENV_DAILY_FACTS_SCHEMA_VERSION),
        "pointer_path": str(resolved_pointer_path).replace("\\", "/") if update_pointer else "",
        "pointer_updated": pointer_updated,
        "pointer_generated_at": generated_at_utc if pointer_updated else None,
        "model_version_id": str(model_version_id),
        "model_feature_profile": str(model_feature_profile),
        "model_feature_count": int(model_feature_count),
        "lookback_days": int(lookback_days),
        "requested_index_symbols": list(requested_symbols),
        "preserved_index_symbols": list(preserved_index_symbols),
        "files_by_index_symbol": files_by_index_symbol,
        "refreshed_any": bool(refreshed_any),
        "refresh_mode": "incremental_or_rebuild",
    }


def ensure_market_env_daily_facts_ready_for_model_version(
    *,
    model_version_id: str,
    index_symbols: list[str],
    as_of_date: str | None,
    lookback_days: int,
) -> dict[str, object]:
    """Refresh facts for a selector-bound version without changing the active pointer."""

    context = resolve_market_env_model_context(model_version_id)
    if str(context.get("status") or "") != "ready":
        return {"success": False, **context}
    refreshed = refresh_market_env_daily_facts_for_model(
        model_version_id=str(context.get("model_version_id") or ""),
        model_path=str(context.get("model_path") or ""),
        index_symbols=list(index_symbols),
        as_of_date=as_of_date,
        lookback_days=int(lookback_days),
        model_feature_profile=str(
            context.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE
        ),
        model_feature_count=_coerce_int(context.get("model_feature_count"), 0),
        update_pointer=False,
        validate_trade_date_coverage=True,
    )
    return {
        **context,
        **refreshed,
        "source": "registry_bound_version_refresh",
        "pointer_updated": False,
    }


def ensure_pit_market_env_daily_facts_ready(
    *,
    index_symbols: list[str],
    as_of_date: str,
    required_start_date: str | None = None,
    model_version_id: str = "",
) -> dict[str, object]:
    """Inspect PIT cache coverage without reading or changing the active pointer.

    Callers that omit ``required_start_date`` retain the historical end-only
    diagnostic semantics. Formal training preflight supplies both bounds so
    the bound loader can prove the complete requested range.
    """
    requested_version = str(model_version_id or "").strip()
    cutoff = str(as_of_date or "").strip()
    if requested_version:
        context = resolve_market_env_model_context(requested_version)
        if context.get("status") == "ready":
            try:
                fit_end = date.fromisoformat(str(context.get("model_training_sample_end_date") or ""))
                context_matches = context.get("model_version_id") == requested_version
                if not context_matches or fit_end > date.fromisoformat(cutoff):
                    context["status"] = "bound_market_env_model_not_point_in_time"
            except ValueError:
                context["status"] = "bound_market_env_model_not_point_in_time"
    else:
        context = resolve_market_env_model_context_for_as_of(cutoff)
    if str(context.get("status") or "") != "ready":
        return {"success": False, **context, "status": str(context.get("status") or "unavailable")}
    version_id = str(context.get("model_version_id") or "").strip()
    targets = [str(symbol).strip() for symbol in (index_symbols or []) if str(symbol).strip()]
    files_by_index_symbol: dict[str, object] = {}
    ready = True
    for symbol in targets:
        if str(required_start_date or "").strip():
            bound_frame, diag = load_bound_market_env_daily_facts_frame(
                index_symbol=symbol,
                model_version_id=version_id,
                required_start_date=str(required_start_date).strip(),
                required_end_date=str(as_of_date),
                validate_trade_date_coverage=bool(requested_version),
            )
        else:
            bound_frame, diag = load_bound_market_env_daily_facts_frame(
                index_symbol=symbol,
                model_version_id=version_id,
                required_end_date=str(as_of_date),
            )
        if (
            str(diag.get("status") or "") == "ready"
            and not requested_version
            and str(required_start_date or "").strip()
            and isinstance(bound_frame.index, pd.DatetimeIndex)
        ):
            coverage = _validate_market_env_trade_date_coverage(
                bound_frame.index if not bound_frame.empty else [],
                required_start_date=str(required_start_date).strip(),
                required_end_date=str(as_of_date),
            )
            diag = {
                **dict(diag),
                "trade_date_coverage": coverage,
                **(
                    {"status": "bound_trade_date_coverage_invalid"}
                    if str(coverage.get("status") or "") != "ready"
                    else {}
                ),
            }
        files_by_index_symbol[symbol] = dict(diag)
        if str(diag.get("status") or "") != "ready":
            ready = False
    range_checked = bool(str(required_start_date or "").strip())
    fully_ready = bool(ready and range_checked)
    return {
        **context,
        "status": (
            "ready"
            if fully_ready
            else "end_covered_start_unchecked"
            if ready
            else "attention"
        ),
        "ready": fully_ready,
        "success": ready,
        "source": (
            "pit_bound_range"
            if fully_ready
            else "pit_bound_end_coverage_only"
            if ready
            else "pit_bound_cache_not_ready"
        ),
        "pit_model_version_id": version_id,
        "index_symbols": targets,
        "as_of_date": str(as_of_date),
        "required_start_date": str(required_start_date or "").strip(),
        "files_by_index_symbol": files_by_index_symbol,
        "active_pointer_updated": False,
    }


def ensure_active_market_env_daily_facts_ready(
    *,
    index_symbols: list[str],
    as_of_date: str | None,
    lookback_days: int,
    allow_refresh: bool = True,
) -> dict[str, object]:
    ctx = resolve_active_market_env_model_context()
    if str(ctx.get("status") or "") != "ready":
        return {
            "status": str(ctx.get("status") or "missing_active_model"),
            "success": False,
            **dict(ctx),
        }
    files_by_index_symbol = {}
    ready = True
    target_symbols = [str(x).strip() for x in (index_symbols or []) if str(x).strip()]
    for symbol in target_symbols:
        frame, diag = load_market_env_daily_facts_frame(
            index_symbol=str(symbol),
            model_version_id=str(ctx.get("model_version_id") or ""),
            lookback_days=int(lookback_days),
            required_end_date=str(as_of_date) if as_of_date else None,
        )
        files_by_index_symbol[str(symbol)] = dict(diag)
        if frame.empty or str(diag.get("status") or "") != "ready":
            ready = False
    if ready:
        return {
            **dict(ctx),
            "status": "ready",
            "success": True,
            "source": "existing_cache",
            "index_symbols": list(target_symbols),
            "as_of_date": str(as_of_date or ""),
            "lookback_days": int(lookback_days),
            "files_by_index_symbol": files_by_index_symbol,
        }
    if not bool(allow_refresh):
        return {
            **dict(ctx),
            "status": "attention",
            "success": False,
            "source": "cache_not_ready_and_refresh_disabled",
            "index_symbols": list(target_symbols),
            "as_of_date": str(as_of_date or ""),
            "lookback_days": int(lookback_days),
            "files_by_index_symbol": files_by_index_symbol,
        }
    refreshed = refresh_market_env_daily_facts_for_model(
        model_version_id=str(ctx.get("model_version_id") or ""),
        model_path=str(ctx.get("model_path") or ""),
        index_symbols=list(target_symbols),
        as_of_date=as_of_date,
        lookback_days=int(lookback_days),
        model_feature_profile=str(ctx.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=_coerce_int(ctx.get("model_feature_count"), 0),
        validate_trade_date_coverage=True,
    )
    return {
        **dict(ctx),
        "status": str(refreshed.get("status") or "ready"),
        "success": bool(refreshed.get("success")),
        "source": "refreshed_cache",
        "index_symbols": list(target_symbols),
        "as_of_date": str(as_of_date or ""),
        "lookback_days": int(lookback_days),
        **dict(refreshed),
    }


def load_active_market_env_daily_fact(
    *,
    as_of_date: str,
    index_symbol: str,
    lookback_days: int,
) -> tuple[dict[str, object], dict[str, object]]:
    ctx = resolve_active_market_env_model_context()
    if str(ctx.get("status") or "") != "ready":
        return {}, {"status": str(ctx.get("status") or "missing_active_model"), **dict(ctx)}
    frame, diag = load_market_env_daily_facts_frame(
        index_symbol=str(index_symbol),
        model_version_id=str(ctx.get("model_version_id") or ""),
        lookback_days=int(lookback_days),
        required_end_date=str(as_of_date),
    )
    if frame.empty:
        return {}, dict(diag)
    as_of_ts = pd.Timestamp(str(as_of_date)).normalize()
    subset = frame.loc[frame.index <= as_of_ts]
    if subset.empty:
        return {}, {
            "status": "as_of_date_missing",
            "required_as_of_date": str(as_of_ts.date()),
            **dict(diag),
        }
    raw_row = subset.iloc[-1].to_dict()
    row: dict[str, object] = {str(key): value for key, value in raw_row.items()}
    row["trade_date"] = str(pd.Timestamp(subset.index[-1]).date())
    return row, {
        "status": "ready",
        "source": "market_env_daily_facts",
        "required_as_of_date": str(as_of_ts.date()),
        "resolved_trade_date": str(pd.Timestamp(subset.index[-1]).date()),
        **dict(ctx),
        **dict(diag),
    }


def load_market_env_daily_fact_for_model_version(
    *,
    as_of_date: str,
    index_symbol: str,
    model_version_id: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """Load one immutable MarketEnv fact row bound to a consumer model version."""

    version_id = str(model_version_id or "").strip()
    if not version_id:
        return {}, {"status": "model_version_id_missing"}
    path = MARKET_ENV_DAILY_FACTS_DIR / f"market_env_daily_facts__{index_symbol}__{version_id}.csv"
    if not path.exists():
        return {}, {
            "status": "bound_data_file_missing",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    try:
        frame = _load_daily_facts_csv(path).set_index("trade_date").sort_index()
    except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError) as exc:
        return {}, {
            "status": "bound_data_file_invalid",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
            "reason": str(exc),
        }
    if frame.empty:
        return {}, {
            "status": "bound_data_file_empty",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    if "market_env_model_version_id" not in frame.columns:
        return {}, {
            "status": "bound_data_model_version_missing",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    actual_versions = {
        str(value).strip()
        for value in frame["market_env_model_version_id"].dropna().tolist()
        if str(value).strip()
    }
    if actual_versions != {version_id}:
        return {}, {
            "status": "bound_data_model_version_mismatch",
            "model_version_id": version_id,
            "actual_model_version_ids": sorted(actual_versions),
            "path": str(path).replace("\\", "/"),
        }
    as_of_ts = pd.Timestamp(str(as_of_date)).normalize()
    if pd.Timestamp(frame.index.max()).normalize() < as_of_ts:
        return {}, {
            "status": "bound_range_not_covered_end",
            "model_version_id": version_id,
            "required_as_of_date": str(as_of_ts.date()),
            "actual_end_date": str(pd.Timestamp(frame.index.max()).date()),
            "path": str(path).replace("\\", "/"),
        }
    if as_of_ts not in frame.index:
        return {}, {
            "status": "bound_as_of_date_missing",
            "model_version_id": version_id,
            "required_as_of_date": str(as_of_ts.date()),
            "path": str(path).replace("\\", "/"),
        }
    raw_row = frame.loc[as_of_ts]
    if isinstance(raw_row, pd.DataFrame):
        raw_row = raw_row.iloc[-1]
    row = {str(key): value for key, value in raw_row.to_dict().items()}
    resolved_date = str(as_of_ts.date())
    row["trade_date"] = resolved_date
    return row, {
        "status": "ready",
        "source": "selector_bound_market_env_daily_facts",
        "binding_semantics": "immutable_consumer_model_version",
        "model_version_id": version_id,
        "required_as_of_date": str(as_of_ts.date()),
        "resolved_trade_date": resolved_date,
        "path": str(path).replace("\\", "/"),
    }


def load_bound_market_env_daily_facts_frame(
    *,
    index_symbol: str,
    model_version_id: str,
    required_start_date: str | None = None,
    required_end_date: str | None = None,
    validate_trade_date_coverage: bool = False,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Load version-bound facts, reusing explicit run-local frames when supplied."""

    version_id = str(model_version_id or "").strip()
    if not version_id:
        return pd.DataFrame(), {"status": "model_version_id_missing"}
    path = MARKET_ENV_DAILY_FACTS_DIR / f"market_env_daily_facts__{index_symbol}__{version_id}.csv"
    scoped_frames = _BOUND_FACTS_FRAMES.get()
    scoped_frame = scoped_frames.get(path.resolve()) if scoped_frames is not None else None
    check_coverage = validate_trade_date_coverage and bool(required_start_date or required_end_date)
    if scoped_frame is not None:
        frame = scoped_frame.copy(deep=True).reset_index()
    else:
        if not path.exists():
            return pd.DataFrame(), {
                "status": "bound_data_file_missing",
                "model_version_id": version_id,
                "path": str(path).replace("\\", "/"),
            }
        try:
            frame = _load_daily_facts_csv(path, deduplicate=not check_coverage)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError) as exc:
            return pd.DataFrame(), {
                "status": "bound_data_file_invalid",
                "model_version_id": version_id,
                "path": str(path).replace("\\", "/"),
                "reason": str(exc),
            }
    if frame.empty:
        return pd.DataFrame(), {
            "status": "bound_data_file_empty",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    if "market_env_model_version_id" not in frame.columns:
        return pd.DataFrame(), {
            "status": "bound_data_model_version_missing",
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    actual_versions = {
        str(value).strip()
        for value in frame["market_env_model_version_id"].dropna().tolist()
        if str(value).strip()
    }
    if actual_versions != {version_id}:
        return pd.DataFrame(), {
            "status": "bound_data_model_version_mismatch",
            "model_version_id": version_id,
            "actual_model_version_ids": sorted(actual_versions),
            "path": str(path).replace("\\", "/"),
        }
    raw_trade_dates = frame["trade_date"].copy()
    indexed = frame.set_index("trade_date").sort_index()
    start_ts = pd.Timestamp(str(required_start_date)).normalize() if required_start_date else None
    end_ts = pd.Timestamp(str(required_end_date)).normalize() if required_end_date else None
    # When coverage validation is enabled, the requested boundary may be a
    # weekend or holiday.  Let the canonical open-day coverage check decide
    # whether the first available row is valid instead of requiring a row on
    # the non-trading boundary itself.
    if (
        not validate_trade_date_coverage
        and start_ts is not None
        and pd.Timestamp(indexed.index.min()).normalize() > start_ts
    ):
        return pd.DataFrame(), {
            "status": "bound_range_not_covered_start",
            "model_version_id": version_id,
            "required_start_date": str(start_ts.date()),
            "actual_start_date": str(pd.Timestamp(indexed.index.min()).date()),
            "path": str(path).replace("\\", "/"),
        }
    if (
        not validate_trade_date_coverage
        and end_ts is not None
        and pd.Timestamp(indexed.index.max()).normalize() < end_ts
    ):
        return pd.DataFrame(), {
            "status": "bound_range_not_covered_end",
            "model_version_id": version_id,
            "required_end_date": str(end_ts.date()),
            "actual_end_date": str(pd.Timestamp(indexed.index.max()).date()),
            "path": str(path).replace("\\", "/"),
        }
    scoped = indexed
    if start_ts is not None:
        scoped = scoped.loc[scoped.index >= start_ts]
    if end_ts is not None:
        scoped = scoped.loc[scoped.index <= end_ts]
    if scoped.empty:
        return pd.DataFrame(), {
            "status": "bound_range_empty",
            "model_version_id": version_id,
            "required_start_date": str(start_ts.date()) if start_ts is not None else "",
            "required_end_date": str(end_ts.date()) if end_ts is not None else "",
            "path": str(path).replace("\\", "/"),
        }
    coverage = (
        _validate_market_env_trade_date_coverage(
            raw_trade_dates,
            required_start_date=str(start_ts.date()) if start_ts is not None else None,
            required_end_date=str(end_ts.date()) if end_ts is not None else None,
        )
        if check_coverage
        else {"status": "unchecked_without_requested_range"}
    )
    if check_coverage and str(coverage.get("status") or "") != "ready":
        return pd.DataFrame(), {
            **coverage,
            "status": "bound_trade_date_coverage_invalid",
            "actual_end_date": str(pd.Timestamp(scoped.index.max()).date()),
            "model_version_id": version_id,
            "path": str(path).replace("\\", "/"),
        }
    return scoped, {
        "status": "ready",
        "source": "bound_market_env_daily_facts",
        "binding_semantics": "immutable_consumer_model_version",
        "path": str(path).replace("\\", "/"),
        "model_version_id": version_id,
        "index_symbol": str(index_symbol),
        "row_count": int(len(scoped)),
        "trade_date_min": str(pd.Timestamp(scoped.index.min()).date()),
        "trade_date_max": str(pd.Timestamp(scoped.index.max()).date()),
        "requested_start_date": str(start_ts.date()) if start_ts is not None else "",
        "requested_end_date": str(end_ts.date()) if end_ts is not None else "",
        "trade_date_coverage": coverage,
    }


def write_market_env_daily_facts_artifacts(
    *,
    model_version_id: str,
    model_path: str,
    index_symbols: list[str],
    as_of_date: str | None,
    lookback_days: int,
    model_feature_profile: str,
    model_feature_count: int,
    pointer_path: str | Path | None = None,
    update_pointer: bool = True,
    pandera_enabled: bool | None = None,
    validate_trade_date_coverage: bool = False,
) -> dict[str, object]:
    return refresh_market_env_daily_facts_for_model(
        model_version_id=str(model_version_id),
        model_path=str(model_path),
        index_symbols=list(index_symbols or []),
        as_of_date=as_of_date,
        lookback_days=int(lookback_days),
        model_feature_profile=str(model_feature_profile),
        model_feature_count=int(model_feature_count),
        pointer_path=pointer_path,
        update_pointer=bool(update_pointer),
        pandera_enabled=pandera_enabled,
        validate_trade_date_coverage=validate_trade_date_coverage,
    )


def load_market_env_daily_facts_frame(
    *,
    index_symbol: str,
    model_version_id: str,
    lookback_days: int,
    required_start_date: str | None = None,
    required_end_date: str | None = None,
) -> tuple[pd.DataFrame, dict[str, object]]:
    if not MARKET_ENV_DAILY_FACTS_LAST_PATH.exists():
        return pd.DataFrame(), {"status": "missing_pointer"}
    try:
        raw_payload = json.loads(MARKET_ENV_DAILY_FACTS_LAST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return pd.DataFrame(), {"status": "invalid_pointer", "reason": str(exc)}
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    if str(payload.get("status") or "").lower() != "ready":
        return pd.DataFrame(), {
            "status": "pointer_not_ready",
            "status_semantics": "daily_facts_pointer_not_formally_ready",
            "status_human_read": "daily facts 最新指针还没到正式 ready，当前不能把缓存读板当成正式可用能力。",
        }
    if str(payload.get("model_version_id") or "") != str(model_version_id or ""):
        return pd.DataFrame(), {
            "status": "model_version_mismatch",
            "expected_model_version_id": str(model_version_id or ""),
            "actual_model_version_id": str(payload.get("model_version_id") or ""),
        }
    actual_lookback_days = _coerce_int(payload.get("lookback_days"), 0)
    if actual_lookback_days != int(lookback_days):
        return pd.DataFrame(), {
            "status": "lookback_days_mismatch",
            "expected_lookback_days": int(lookback_days),
            "actual_lookback_days": actual_lookback_days,
        }
    files_by_index_symbol = payload.get("files_by_index_symbol") if isinstance(payload.get("files_by_index_symbol"), dict) else {}
    symbol_payload = files_by_index_symbol.get(str(index_symbol)) if isinstance(files_by_index_symbol, dict) else None
    if not isinstance(symbol_payload, dict):
        return pd.DataFrame(), {"status": "symbol_missing", "index_symbol": str(index_symbol)}
    path = Path(str(symbol_payload.get("path") or ""))
    if not path.exists():
        return pd.DataFrame(), {"status": "data_file_missing", "path": str(path)}
    try:
        frame = pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError) as exc:
        return pd.DataFrame(), {"status": "data_file_read_error", "reason": str(exc), "path": str(path)}
    if "trade_date" not in frame.columns:
        return pd.DataFrame(), {"status": "data_file_missing_trade_date", "path": str(path)}
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").set_index("trade_date").sort_index()
    if frame.empty:
        return pd.DataFrame(), {"status": "data_file_empty", "path": str(path)}
    start_ts = pd.Timestamp(str(required_start_date)).normalize() if required_start_date else None
    end_ts = pd.Timestamp(str(required_end_date)).normalize() if required_end_date else None
    if start_ts is not None and pd.Timestamp(frame.index.min()).normalize() > start_ts:
        return pd.DataFrame(), {
            "status": "range_not_covered_start",
            "required_start_date": str(start_ts.date()),
            "actual_start_date": str(pd.Timestamp(frame.index.min()).date()),
            "path": str(path),
        }
    if end_ts is not None and pd.Timestamp(frame.index.max()).normalize() < end_ts:
        return pd.DataFrame(), {
            "status": "range_not_covered_end",
            "required_end_date": str(end_ts.date()),
            "actual_end_date": str(pd.Timestamp(frame.index.max()).date()),
            "path": str(path),
        }
    return frame, {
        "status": "ready",
        "schema_version": str(payload.get("schema_version") or ""),
        "pointer_path": str(MARKET_ENV_DAILY_FACTS_LAST_PATH).replace("\\", "/"),
        "path": str(path).replace("\\", "/"),
        "model_version_id": str(model_version_id or ""),
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
        "row_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame.index.min()).date()),
        "trade_date_max": str(pd.Timestamp(frame.index.max()).date()),
    }
