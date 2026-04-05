# 文件路径：zservices/market_env/training_runtime.py
# 文件名：training_runtime.py
# 主要职责：MarketEnv 训练运行时（生产训练运行时）。
#
# 约束：
# - 只做“可回放事实落盘”（manifest/history），不产生任何假训练产物；
# - 不触网取数；不使用随机/合成行情；
# - 后续要接入真实训练时，必须以本地 SSOT 数据源为唯一输入，并把产物路径/版本写入同一份 manifest。
#
# 当前实现：真实训练（本地指数 SSOT → 版本化模型产物）
# - 输入严格限制为本地指数 OHLCV；缺失则 fail-fast；
# - 训练随机性允许存在但必须可追溯（seed 落盘到 manifest/history）；
# - 产物写入 `models/registry/models/*.pkl` 并注册版本；label_mapping 必须可解释且写入产物与 manifest。
#
# 正式 market_env 日级事实缓存说明（供 RL 训练优先复用，避免每次逐日重算）：
# - 最新指针：`runtime_data/market_env_daily_facts_last.json`
# - 数据目录：`runtime_data/market_env_daily_facts/`

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    MARKET_ENV_FEATURE_PROFILE_VERSION,
    MARKET_ENV_MANIFEST_SCHEMA_VERSION,
    MARKET_ENV_MODEL_FAMILY_VERSION,
)
from share.types.market_environment_types import MarketEnvironment
from zcore.market_env.feature_engineering import FeatureConfig, MarketFeatureEngineer
from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig
from zservices.market_env.daily_facts_runtime import write_market_env_daily_facts_artifacts
from zservices.market_env.model_feature_contract import (
    build_market_env_feature_inventory,
    get_market_env_model_feature_names,
    market_state_features_to_vector,
    normalize_market_env_feature_profile,
)
from zservices.market_env.model_management import ModelRegistry, ModelVersion

logger = logging.getLogger(__name__)


@dataclass
class MarketEnvTrainingRunManifest:
    """MarketEnv 训练运行清单（facts-only）。"""

    job_id: str
    created_at_utc: str
    status: str  # running | completed | failed
    window_days: int  # requested window_days
    actual_window_days: int | None
    primary_index: str | None
    index_universe: list[str] | None
    as_of_date: str | None
    data_start_date: str | None
    data_end_date: str | None
    sampling_strategy: str | None
    trigger_source: str
    seed: int
    training_sample_count: int | None
    model_type: str | None
    model_version_id: str | None
    model_path: str | None
    label_mapping: dict[str, str] | None
    cluster_stats: dict[str, Any] | None
    metrics: dict[str, Any] | None
    metadata: dict[str, Any]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _append_history(history_path: Path, entry: dict[str, Any], max_keep: int = 200) -> None:
    history: list[dict[str, Any]]
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []
    else:
        history = []

    # Migration cleanup:
    # - Old placeholder runs may have status=not_implemented. They are not replayable
    #   and confuse Web display, so we drop them on the next real append.
    cleaned: list[dict[str, Any]] = []
    for x in history:
        if not isinstance(x, dict):
            continue
        if str(x.get("status") or "").lower() == "not_implemented":
            continue
        cleaned.append(x)
    history = cleaned

    history.append(dict(entry))
    if len(history) > max_keep:
        history = history[-max_keep:]

    history_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _hash_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _hash_dataframe_for_training(df: pd.DataFrame) -> str:
    """用于版本/训练事实记录的轻量 data hash（确定性，避免全量序列化）。"""
    if df.empty:
        return _hash_bytes(b"empty")
    cols = [c for c in ("date", "close", "open", "high", "low", "volume") if c in df.columns]
    sample = df[cols].head(128).to_csv(index=False).encode("utf-8")
    shape = f"{df.shape[0]}x{df.shape[1]}".encode()
    return _hash_bytes(shape + b"|" + sample)


def _load_index_daily_csv(symbol: str) -> pd.DataFrame:
    path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index daily csv not found: {path}")
    df = pd.read_csv(path)
    if "date" not in df.columns:
        raise ValueError(f"index daily csv missing date column: {path}")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    df = df.sort_values("date").reset_index(drop=True)
    return df


def _select_primary_index(index_universe: list[str] | None) -> str:
    if not index_universe:
        return "000300.SH"
    if "000300.SH" in index_universe:
        return "000300.SH"
    return str(index_universe[0])


def _slice_by_window(df: pd.DataFrame, *, window_days: int, as_of_date: str | None) -> pd.DataFrame:
    if df.empty:
        return df
    if as_of_date is not None:
        as_of = pd.to_datetime(as_of_date)
        df = df[df["date"] <= as_of]
    if df.empty:
        return df
    end = df["date"].max()
    start = end - pd.Timedelta(days=int(window_days))
    return df[df["date"] >= start].reset_index(drop=True)


def _build_feature_matrix(
    df: pd.DataFrame,
    *,
    feature_engineer: MarketFeatureEngineer,
    feature_profile: str | None = None,
    trailing_rows: int = 80,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """将指数日线转成训练矩阵 + mapping 所需的 return/vol 统计。"""
    if df.empty:
        raise ValueError("empty index data for training")

    close = df["close"].astype(float)
    ret_20d = close.pct_change(20, fill_method=None)
    vol_20d = close.pct_change(fill_method=None).rolling(20).std()

    feature_cfg = FeatureConfig()
    normalized_profile = normalize_market_env_feature_profile(feature_profile)
    min_required = max(
        feature_cfg.ma_long_period,
        feature_cfg.rsi_period,
        feature_cfg.macd_slow,
        feature_cfg.volatility_window,
        feature_cfg.parkinson_window,
        feature_cfg.volume_ma_period,
    )
    if str(normalized_profile) != "index_core_v2":
        min_required = max(
            min_required,
            feature_cfg.trend_long_period + feature_cfg.trend_slope_lookback,
        )

    xs: list[list[float]] = []
    rets: list[float] = []
    vols: list[float] = []
    dates: list[str] = []

    for i in range(len(df)):
        start = max(0, i - int(trailing_rows) + 1)
        window_df = df.iloc[start : i + 1]
        if len(window_df) < min_required:
            continue

        fs = feature_engineer.extract_all_features(index_data=window_df)
        xs.append(list(market_state_features_to_vector(fs, profile=feature_profile).reshape(-1)))

        r = ret_20d.iloc[i]
        v = vol_20d.iloc[i]
        rets.append(float(r) if np.isfinite(r) else 0.0)
        vols.append(float(v) if np.isfinite(v) else 0.0)
        dates.append(df["date"].iloc[i].date().isoformat())

    if not xs:
        raise ValueError(f"insufficient index data for features (min_required={min_required})")

    return np.asarray(xs, dtype=float), np.asarray(rets, dtype=float), np.asarray(vols, dtype=float), dates


def _sanitize_feature_matrix(X: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    """清洗训练矩阵里的 NaN/inf，避免自动训练因脏数据中断。"""
    arr = np.asarray(X, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"feature matrix must be 2d, got ndim={arr.ndim}")
    finite_mask = np.isfinite(arr)
    diag = {
        "strategy": "column_median_then_zero_fallback",
        "rows": int(arr.shape[0]),
        "cols": int(arr.shape[1]),
        "nonfinite_total_before": int(arr.size - int(finite_mask.sum())),
        "rows_with_nonfinite": int((~finite_mask.all(axis=1)).sum()) if arr.size else 0,
        "cols_with_nonfinite": int((~finite_mask.all(axis=0)).sum()) if arr.size else 0,
        "fully_nonfinite_columns": 0,
        "nonfinite_total_after": 0,
    }
    if bool(finite_mask.all()):
        return arr, diag
    if not bool(finite_mask.any()):
        raise ValueError("feature_matrix_all_nonfinite")

    out = np.array(arr, copy=True)
    fully_nonfinite_columns = 0
    for idx in range(int(out.shape[1])):
        col = out[:, idx]
        valid = col[np.isfinite(col)]
        if valid.size <= 0:
            fill_value = 0.0
            fully_nonfinite_columns += 1
        else:
            fill_value = float(np.median(valid))
        bad_mask = ~np.isfinite(col)
        if bool(bad_mask.any()):
            out[bad_mask, idx] = float(fill_value)
    residual_bad_mask = ~np.isfinite(out)
    if bool(residual_bad_mask.any()):
        out[residual_bad_mask] = 0.0
    diag["fully_nonfinite_columns"] = int(fully_nonfinite_columns)
    diag["nonfinite_total_after"] = int(out.size - int(np.isfinite(out).sum()))
    return out, diag


def _derive_label_mapping(
    *,
    cluster_labels: np.ndarray,
    ret_20d: np.ndarray,
    vol_20d: np.ndarray,
) -> tuple[dict[int, MarketEnvironment], dict[str, Any]]:
    """把聚类标签映射为可解释 MarketEnvironment（确定性，一对一）。"""
    unique = sorted({int(x) for x in np.unique(cluster_labels)})
    if len(unique) != 5:
        raise ValueError(f"expected 5 clusters for stable MarketEnv mapping, got {len(unique)}")

    stats: dict[int, dict[str, float]] = {}
    for c in unique:
        mask = cluster_labels == c
        vols = vol_20d[mask]
        rets = ret_20d[mask]
        stats[c] = {
            "count": float(np.sum(mask)),
            "ret_20d_median": float(np.median(rets)) if len(rets) else 0.0,
            "vol_20d_median": float(np.median(vols)) if len(vols) else 0.0,
        }

    by_vol = sorted(unique, key=lambda c: (stats[c]["vol_20d_median"], c))
    low_vol = by_vol[0]
    high_vol = by_vol[-1]

    remaining = [c for c in unique if c not in {low_vol, high_vol}]
    by_ret = sorted(remaining, key=lambda c: (stats[c]["ret_20d_median"], c))
    trend_down = by_ret[0]
    trend_up = by_ret[-1]
    neutral = [c for c in remaining if c not in {trend_down, trend_up}][0]

    mapping: dict[int, MarketEnvironment] = {
        int(high_vol): MarketEnvironment.HIGH_VOLATILITY,
        int(low_vol): MarketEnvironment.LOW_VOLATILITY,
        int(trend_up): MarketEnvironment.TREND_UP,
        int(trend_down): MarketEnvironment.TREND_DOWN,
        int(neutral): MarketEnvironment.NEUTRAL,
    }

    stats_out: dict[str, Any] = {
        "by_cluster": {str(k): v for k, v in stats.items()},
        "assigned": {str(k): v.value for k, v in mapping.items()},
    }
    return mapping, stats_out


def run_scheduled_market_env_training_job(
    *,
    window_days: int = 730,
    index_universe: list[str] | None = None,
    as_of_date: str | None = None,
    sampling_strategy: str | None = None,
    trigger_source: str = "manual",
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """触发一次 MarketEnv 离线训练任务（真实训练：本地指数 SSOT → 版本化模型产物）。"""

    meta = dict(extra_metadata or {})
    meta.setdefault("model_family_version", MARKET_ENV_MODEL_FAMILY_VERSION)
    meta.setdefault("feature_profile_version", MARKET_ENV_FEATURE_PROFILE_VERSION)
    meta.setdefault("manifest_schema_version", MARKET_ENV_MANIFEST_SCHEMA_VERSION)
    seed = int(meta.get("seed", 42))

    job_id = f"market_env_{datetime.utcnow().strftime('%Y%m%d_%H%M%S_%f')}_{os.getpid()}"
    base_dir = Path("runtime_data") / "market_env_training_runs" / job_id
    _ensure_dir(base_dir)

    history_path = Path("runtime_data") / "market_env_training_history.json"
    _ensure_dir(history_path.parent)

    primary_index = _select_primary_index(index_universe)

    manifest = MarketEnvTrainingRunManifest(
        job_id=job_id,
        created_at_utc=_utc_now_iso(),
        status="running",
        window_days=int(window_days),
        actual_window_days=None,
        primary_index=primary_index,
        index_universe=index_universe,
        as_of_date=as_of_date,
        data_start_date=None,
        data_end_date=None,
        sampling_strategy=sampling_strategy,
        trigger_source=str(trigger_source),
        seed=seed,
        training_sample_count=None,
        model_type=None,
        model_version_id=None,
        model_path=None,
        label_mapping=None,
        cluster_stats=None,
        metrics=None,
        metadata=meta,
    )

    manifest_path = base_dir / "manifest.json"

    def _flush_manifest() -> None:
        manifest_path.write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    try:
        _flush_manifest()

        # 可复现：训练链路允许随机，但必须可追溯（seed 落盘）
        try:
            import torch

            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
        except Exception:  # pragma: no cover
            pass

        df_raw = _load_index_daily_csv(primary_index)
        df = _slice_by_window(df_raw, window_days=int(window_days), as_of_date=as_of_date)
        if df.empty:
            raise ValueError("no index rows after window slicing")

        manifest.data_start_date = df["date"].min().date().isoformat()
        manifest.data_end_date = df["date"].max().date().isoformat()
        manifest.actual_window_days = int((df["date"].max() - df["date"].min()).days)

        feature_engineer = MarketFeatureEngineer(FeatureConfig())
        feature_profile = normalize_market_env_feature_profile(meta.get("model_feature_profile"))
        X_raw, ret20, vol20, sample_dates = _build_feature_matrix(
            df,
            feature_engineer=feature_engineer,
            feature_profile=feature_profile,
        )
        X, matrix_sanitization = _sanitize_feature_matrix(X_raw)
        manifest.training_sample_count = int(X.shape[0])
        meta.setdefault("model_feature_contract", {})
        meta["model_feature_contract"].update(
            {
                "profile": str(feature_profile),
                "feature_names": list(get_market_env_model_feature_names(profile=feature_profile)),
                "feature_count": int(len(get_market_env_model_feature_names(profile=feature_profile))),
                "feature_inventory": build_market_env_feature_inventory(),
            }
        )
        meta["training_matrix_sanitization"] = dict(matrix_sanitization)

        model_config = ModelConfig(
            n_clusters=5,
            kmeans_random_state=seed,
            num_epochs=int(meta.get("num_epochs", 30)),
            early_stopping_patience=int(meta.get("early_stopping_patience", 5)),
        )
        model = KMeansTransformerModel(model_config)
        model.feature_names = list(get_market_env_model_feature_names(profile=feature_profile))

        started = time.time()
        metrics = model.train(X)
        metrics.training_time = float(time.time() - started)

        scaler = model.scaler
        kmeans = model.kmeans
        if scaler is None or kmeans is None:
            raise RuntimeError("trained model missing scaler/kmeans")
        processed = np.clip(scaler.transform(X), -5, 5)
        labels = kmeans.predict(processed)

        mapping, cluster_stats = _derive_label_mapping(cluster_labels=labels, ret_20d=ret20, vol_20d=vol20)
        model.label_mapping = dict(mapping)

        cols_for_hash = [c for c in ("date", "close", "open", "high", "low", "volume") if c in df.columns]
        data_hash = _hash_dataframe_for_training(df[cols_for_hash])
        config_hash = _hash_bytes(
            json.dumps(asdict(model_config), sort_keys=True, ensure_ascii=False).encode("utf-8")
        )[:8]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        version_id = f"kmeans_transformer_{timestamp}_{config_hash}_{data_hash[:8]}"

        registry = ModelRegistry("models/registry")
        model_dir = Path("models/registry") / "models"
        _ensure_dir(model_dir)
        model_path = model_dir / f"{version_id}.pkl"

        model.save_model(str(model_path))
        size_mb = float(model_path.stat().st_size) / (1024 * 1024)

        version = ModelVersion(
            version_id=version_id,
            model_type="KMeansTransformer",
            config_hash=config_hash,
            created_at=datetime.now(),
            training_data_hash=data_hash,
            performance_metrics={
                "metrics": asdict(metrics),
                "label_mapping": {str(k): v.value for k, v in mapping.items()},
                "cluster_stats": cluster_stats,
                "primary_index": primary_index,
                "sample_dates": {"start": sample_dates[0], "end": sample_dates[-1]},
                "model_feature_profile": str(feature_profile),
                "feature_names": list(get_market_env_model_feature_names(profile=feature_profile)),
            },
            model_size_mb=size_mb,
            description="MarketEnv index-only training (local SSOT)",
            tags=["market_env", "index_only", "local_ssot"],
            metadata={
                "trigger_source": str(trigger_source),
                "model_family_version": MARKET_ENV_MODEL_FAMILY_VERSION,
                "feature_profile_version": MARKET_ENV_FEATURE_PROFILE_VERSION,
                "manifest_schema_version": MARKET_ENV_MANIFEST_SCHEMA_VERSION,
            },
        )
        registry.register_version(version)

        manifest.status = "completed"
        manifest.model_type = version.model_type
        manifest.model_version_id = version_id
        manifest.model_path = str(model_path).replace("\\", "/")
        manifest.label_mapping = {str(k): v.value for k, v in mapping.items()}
        manifest.cluster_stats = cluster_stats
        manifest.metrics = asdict(metrics)
        manifest.metadata["model_version_registration"] = {
            "model_version_id": str(version_id),
            "mode": "single_active_model",
        }
        daily_facts_lookback_days = max(20, int(meta.get("market_env_lookback_days", 120) or 120))
        daily_facts_cache = write_market_env_daily_facts_artifacts(
            model_version_id=str(version_id),
            model_path=str(model_path),
            index_symbols=list(index_universe or [primary_index]),
            as_of_date=as_of_date,
            lookback_days=int(daily_facts_lookback_days),
            model_feature_profile=str(feature_profile),
            model_feature_count=int(len(get_market_env_model_feature_names(profile=feature_profile))),
        )
        manifest.metadata["daily_facts_cache"] = dict(daily_facts_cache)
        _flush_manifest()

        _append_history(
            history_path,
            {
                "job_id": job_id,
                "created_at_utc": manifest.created_at_utc,
                "status": manifest.status,
                "window_days": manifest.window_days,
                "actual_window_days": manifest.actual_window_days,
                "primary_index": primary_index,
                "index_universe": manifest.index_universe,
                "data_start_date": manifest.data_start_date,
                "data_end_date": manifest.data_end_date,
                "model_version_id": version_id,
                "model_path": manifest.model_path,
                "seed": seed,
                "trigger_source": manifest.trigger_source,
                "run_dir": str(base_dir),
                "manifest_path": str(manifest_path),
            },
        )

        return {
            "success": True,
            "status": manifest.status,
            "job_id": job_id,
            "version_id": version_id,
            "run_dir": str(base_dir),
            "manifest_path": str(manifest_path),
            "daily_facts_cache": dict(daily_facts_cache),
        }

    except Exception as exc:
        logger.error("MarketEnv training failed: %s", exc, exc_info=True)
        manifest.status = "failed"
        manifest.metadata = dict(meta)
        manifest.metadata["error"] = str(exc)
        _flush_manifest()
        _append_history(
            history_path,
            {
                "job_id": job_id,
                "created_at_utc": manifest.created_at_utc,
                "status": manifest.status,
                "window_days": manifest.window_days,
                "primary_index": primary_index,
                "seed": seed,
                "trigger_source": manifest.trigger_source,
                "run_dir": str(base_dir),
                "manifest_path": str(manifest_path),
                "error": str(exc),
            },
        )
        return {
            "success": False,
            "status": "failed",
            "job_id": job_id,
            "version_id": None,
            "run_dir": str(base_dir),
            "manifest_path": str(manifest_path),
            "error": str(exc),
        }
