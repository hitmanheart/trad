"""
文件路径：zservices/training/moe_training_runtime.py
文件名：moe_training_runtime.py
主要功能/职责：调度器 MoE 训练任务的 canonical 入口（同时产出“监督学习 baseline”的真实训练工件）。

约束：
- 严禁任何模拟/假数据进入训练样本、评估与落盘事实；
- 缺数据要么丢弃样本并计数，要么 fail-fast（明确错误）；
- 落盘仅写入轻量 manifest/history（不写入大体量中间数据）。
"""

from __future__ import annotations

import json
import logging
import pickle
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager
from zinfra.persistence.unified_data_manager import get_unified_data_manager

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SelectionSample:
    as_of_date: str
    trader_type: str
    symbol: str
    used_moe: bool
    trace_id: str | None


def run_scheduled_moe_training_job(
    *,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调度器入口：每周运行一次（或手动触发）。

    返回 dict 以兼容 scheduler_training_mixin 的 metadata 落盘与日志。
    """
    meta = dict(extra_metadata or {})
    window = int(window_days) if window_days is not None else 90
    trigger = str(trigger_source or "manual")

    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    model_dir = pm.get_model_dir()

    job_id = meta.get("trace_id") or meta.get("workflow_id") or _new_job_id()
    now = datetime.now()
    as_of_date = str(meta.get("as_of_date") or date.today().isoformat())

    selection_samples, sample_stats = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=window,
    )

    # 监督学习 baseline（真实标签/真实特征）
    sl_result = _train_supervised_baseline_models(
        samples=selection_samples,
        model_dir=model_dir,
        as_of_date=as_of_date,
        job_id=str(job_id),
    )

    history_entry: dict[str, Any] = {
        "timestamp": now.isoformat(),
        "as_of_date": as_of_date,
        "job_id": str(job_id),
        "window_days": window,
        "trigger_source": trigger,
        "selection_record_count": int(sample_stats.get("selection_record_count", 0) or 0),
        "unique_symbols": int(sample_stats.get("unique_symbols", 0) or 0),
        "by_trader_counts": sample_stats.get("by_trader_counts", {}),
        "supervised": sl_result,
        "metadata": meta,
    }

    _append_history(runtime_dir=runtime_dir, entry=history_entry)

    ok = bool(sl_result.get("success"))
    error = str(sl_result.get("error") or "")
    return {
        "success": ok,
        "error": error if not ok else "",
        "window_days": window,
        "selection_record_count": history_entry["selection_record_count"],
        "sample_count": int(sl_result.get("total_samples", 0) or 0),
        "job_id": str(job_id),
        "as_of_date": as_of_date,
        "trigger_source": trigger,
        "history_path": str((_history_path(runtime_dir)).as_posix()),
        "supervised_models": sl_result.get("models", []),
    }


def _history_path(runtime_dir: Path) -> Path:
    return runtime_dir / "moe_training_history.json"


def _append_history(*, runtime_dir: Path, entry: dict[str, Any]) -> None:
    path = _history_path(runtime_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    history: list[dict[str, Any]] = []
    if path.exists():
        try:
            history_raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(history_raw, list):
                history = [x for x in history_raw if isinstance(x, dict)]
        except Exception:
            history = []

    history.append(entry)
    # 控制体积：保留最近 100 条
    if len(history) > 100:
        history = history[-100:]

    path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _new_job_id() -> str:
    return datetime.now().strftime("moe_train_%Y%m%d_%H%M%S")


def _iter_selection_snapshot_paths(runtime_dir: Path) -> list[Path]:
    # runtime_data/stock_selection_history + cache/runtime_data/stock_selection_history
    runtime_history = runtime_dir / "stock_selection_history"
    cache_history = runtime_dir.parent / "cache" / "runtime_data" / "stock_selection_history"

    paths: list[Path] = []
    for base in (runtime_history, cache_history):
        if base.exists() and base.is_dir():
            paths.extend(sorted(base.glob("*_stock_selection_by_trader.json")))

    # 去重（同名双写）
    seen: set[str] = set()
    uniq: list[Path] = []
    for p in paths:
        key = p.name
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def _load_selection_samples(*, runtime_dir: Path, window_days: int) -> tuple[list[_SelectionSample], dict[str, Any]]:
    """从历史快照中构造训练样本列表（仅使用真实落盘的选股结果）。"""
    cutoff = date.today() - timedelta(days=int(window_days))

    samples: list[_SelectionSample] = []
    by_trader_counts: dict[str, int] = {}
    symbols: set[str] = set()

    for path in _iter_selection_snapshot_paths(runtime_dir):
        # 文件名以 YYYY-MM-DD_ 开头
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except Exception:
            continue
        if as_of_dt < cutoff:
            continue

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue

        if not isinstance(payload, dict):
            continue
        by_trader = payload.get("stock_selection_by_trader")
        if not isinstance(by_trader, dict):
            continue

        for trader_type, item in by_trader.items():
            tt = str(trader_type).lower()
            if not isinstance(item, dict):
                continue
            selected = item.get("selected_symbols")
            if not isinstance(selected, list):
                continue
            used_moe = bool(item.get("used_moe", False))
            trace_id = item.get("trace_id")
            trace_id_str = str(trace_id) if trace_id is not None else None

            for sym in selected:
                symbol = str(sym).strip()
                if not symbol:
                    continue
                samples.append(
                    _SelectionSample(
                        as_of_date=as_of,
                        trader_type=tt,
                        symbol=symbol,
                        used_moe=used_moe,
                        trace_id=trace_id_str,
                    )
                )
                symbols.add(symbol)
                by_trader_counts[tt] = by_trader_counts.get(tt, 0) + 1

    stats = {
        "selection_record_count": len(samples),
        "unique_symbols": len(symbols),
        "by_trader_counts": by_trader_counts,
    }
    return samples, stats


def _normalise_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    work = df.copy()
    if "symbol" in work.columns:
        # 上游可能返回多标的，尽力保持单标的数据由调用方过滤；此处不强制过滤
        work["symbol"] = work["symbol"].astype(str)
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
        work = work[~work.index.isna()]
    except Exception:
        return pd.DataFrame()

    for col in ("close", "volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.dropna(subset=["close"])
    work = work.sort_index()
    return work


def _build_features_and_label(
    *,
    symbol: str,
    as_of_date: str,
    horizon_days: int,
    lookback_days: int,
    commission: float,
    slippage: float,
) -> tuple[dict[str, float], float] | None:
    """从真实行情构造 (features, label)。返回 None 表示缺数据应丢弃。"""
    mgr = get_unified_data_manager()
    base_dt = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    start = (base_dt - timedelta(days=lookback_days + 20)).isoformat()
    end = (base_dt + timedelta(days=horizon_days + 30)).isoformat()

    raw = mgr.get_stock_data(symbol=symbol, start_date=start, end_date=end)
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        return None
    df = _normalise_ohlcv_df(raw)
    if df.empty or "close" not in df.columns:
        return None

    base_ts = pd.Timestamp(as_of_date).normalize()
    try:
        pos0 = int(df.index.searchsorted(base_ts, side="left"))
    except Exception:
        return None
    if pos0 < 0 or pos0 >= len(df.index):
        return None
    pos1 = pos0 + int(horizon_days)
    if pos1 <= pos0 or pos1 >= len(df.index):
        return None

    close0 = float(df.iloc[pos0]["close"])
    close1 = float(df.iloc[pos1]["close"])
    if close0 <= 0.0:
        return None

    # label：forward return - 成本惩罚（粗略口径，近似即可）
    gross = (close1 / close0) - 1.0
    cost_penalty = 2.0 * float(commission + slippage)
    y = float(gross - cost_penalty)

    # backward features：尽量从 OHLCV 计算，缺字段则丢弃
    if "volume" not in df.columns:
        return None

    hist = df.iloc[: pos0 + 1].copy()
    hist = hist.dropna(subset=["close", "volume"])
    if hist.empty:
        return None

    amount = (hist["close"] * hist["volume"]).astype(float)
    amount_60 = amount.tail(60)
    if amount_60.empty:
        return None

    returns = hist["close"].pct_change().dropna()
    vol_20 = returns.tail(20)
    ret_20 = hist["close"].pct_change(periods=20)

    features: dict[str, float] = {
        "avg_amount_60d": float(amount_60.mean()),
        "avg_volume_60d": float(hist["volume"].tail(60).mean()),
        "volatility_20d": float(vol_20.std(ddof=0)) if not vol_20.empty else 0.0,
        "return_20d": float(ret_20.iloc[-1]) if not ret_20.empty and pd.notna(ret_20.iloc[-1]) else 0.0,
    }

    # 强制数值化：出现非有限值则丢弃（禁止填默认伪造）
    if not all(np.isfinite(v) for v in features.values()):
        return None
    if not np.isfinite(y):
        return None

    return features, y


def _train_supervised_baseline_models(
    *,
    samples: list[_SelectionSample],
    model_dir: Path,
    as_of_date: str,
    job_id: str,
) -> dict[str, Any]:
    """训练每个 trader_type 一套可解释 baseline（Ridge）。"""
    if not samples:
        return {"success": False, "error": "no_selection_samples", "models": []}

    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"sklearn_unavailable:{exc}", "models": []}

    # 成本口径：以系统统一契约默认值为准（可在后续迭代中改为 SSOT 配置读取）。
    commission = 0.00015
    slippage = 0.0002
    horizon_days = 5
    lookback_days = 90

    by_trader: dict[str, list[_SelectionSample]] = {}
    for s in samples:
        by_trader.setdefault(s.trader_type, []).append(s)

    trained: list[dict[str, Any]] = []
    total_samples = 0

    for trader_type, items in sorted(by_trader.items()):
        rows: list[dict[str, Any]] = []
        y_list: list[float] = []

        drop_reasons: dict[str, int] = {}
        for it in items:
            built = _build_features_and_label(
                symbol=it.symbol,
                as_of_date=it.as_of_date,
                horizon_days=horizon_days,
                lookback_days=lookback_days,
                commission=commission,
                slippage=slippage,
            )
            if built is None:
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue
            feats, y = built
            row = dict(feats)
            row["as_of_date"] = it.as_of_date
            row["symbol"] = it.symbol
            rows.append(row)
            y_list.append(float(y))

        if not rows:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "no_trainable_rows",
                    "drop_reasons": drop_reasons,
                }
            )
            continue

        df = pd.DataFrame(rows)
        # 时间切分：最后 20% 作为验证
        df = df.sort_values(["as_of_date", "symbol"], ascending=[True, True])
        y_arr = np.asarray(y_list, dtype=float)

        feature_cols = ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]
        X = df[feature_cols].to_numpy(dtype=float)
        if X.shape[0] != y_arr.shape[0]:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "shape_mismatch",
                    "row_count": int(X.shape[0]),
                    "label_count": int(y_arr.shape[0]),
                }
            )
            continue

        n = int(X.shape[0])
        split = max(1, int(n * 0.8))
        X_train, y_train = X[:split], y_arr[:split]
        X_val, y_val = X[split:], y_arr[split:]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train)

        # 评估（轻量）
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        r2 = float(np.corrcoef(y_val, y_pred)[0, 1] ** 2) if len(y_val) >= 2 else 0.0

        out_dir = model_dir / "stock_selection_supervised"
        out_dir.mkdir(parents=True, exist_ok=True)
        model_path = out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trained_at": datetime.now().isoformat(),
                    "trader_type": trader_type,
                    "horizon_days": horizon_days,
                    "commission": commission,
                    "slippage": slippage,
                },
                f,
            )

        trained.append(
            {
                "trader_type": trader_type,
                "success": True,
                "row_count": int(n),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "r2_proxy": float(r2),
                "feature_cols": feature_cols,
                "model_path": str(model_path.as_posix()),
                "drop_reasons": drop_reasons,
            }
        )
        total_samples += int(n)

    # 写入轻量 manifest（便于回放/审计）
    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    manifest_dir = runtime_dir / "stock_selection_supervised"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_supervised_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "total_samples": total_samples,
                "models": trained,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    any_ok = any(bool(m.get("success")) for m in trained)
    return {
        "success": any_ok,
        "error": "" if any_ok else "no_models_trained",
        "total_samples": total_samples,
        "manifest_path": str(manifest_path.as_posix()),
        "models": trained,
    }
