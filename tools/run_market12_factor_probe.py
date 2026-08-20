#!/usr/bin/env python3
"""
文件路径：tools/run_market12_factor_probe.py
文件名：run_market12_factor_probe.py
文件职责：
- 复用 `market_env_daily_facts` 正式缓存，快速评估 market12 候选因子的增量价值；
- 输出机器可读 JSON 与面向人/AI 的 Markdown 报告；
- 只做离线研究，不改正式训练主链、不改冠军 registry。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from trad_data.data_validation_utils import sanitize_index_daily_ohlcv_frame
from zservices.market_env.model_feature_contract import get_market_env_probe_feature_names

_BJT = timezone(timedelta(hours=8))
_DEFAULT_POINTER_PATH = Path("runtime_data") / "market_env_daily_facts_last.json"
_JSON_LAST_PATH = Path("runtime_data") / "market12_probe" / "market12_factor_probe_last.json"
_JSON_HISTORY_DIR = Path("runtime_data") / "market12_probe" / "history"
_MD_LAST_PATH = Path("docs") / "research" / "market12_probe" / "market12_factor_probe_last.md"
_MD_HISTORY_DIR = Path("docs") / "research" / "market12_probe" / "history"
_DEFAULT_HORIZONS = (5, 10, 20)
_DEFAULT_CANDIDATES = tuple(dict.fromkeys([*get_market_env_probe_feature_names(), "price_volume_correlation"]))


def _now_bjt() -> datetime:
    return datetime.now(tz=_BJT).replace(microsecond=0)


def _now_bjt_iso() -> str:
    return _now_bjt().isoformat()


def _now_bjt_compact() -> str:
    return _now_bjt().strftime("%Y%m%dT%H%M%S%z")


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"json_object_expected:{path}")
    return obj


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _pick_index_symbol(pointer: dict[str, Any], preferred: str | None) -> str:
    files_by_symbol = _as_dict(pointer.get("files_by_index_symbol"))
    if preferred and preferred in files_by_symbol:
        return str(preferred)
    for symbol in ("000001.SH", "000300.SH", "000905.SH", "000852.SH"):
        if symbol in files_by_symbol:
            return str(symbol)
    for symbol in files_by_symbol:
        return str(symbol)
    raise RuntimeError("market_env_daily_facts_no_available_symbol")


def _load_facts_frame(*, pointer_path: Path, index_symbol: str, as_of_date: str | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    pointer = _read_json(pointer_path)
    files_by_symbol = _as_dict(pointer.get("files_by_index_symbol"))
    symbol_payload = files_by_symbol.get(str(index_symbol))
    if not isinstance(symbol_payload, dict):
        raise FileNotFoundError(f"market_env_daily_facts_symbol_missing:{index_symbol}")
    csv_path = Path(str(symbol_payload.get("path") or ""))
    if not csv_path.exists():
        raise FileNotFoundError(f"market_env_daily_facts_csv_missing:{csv_path}")
    frame = pd.read_csv(csv_path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_daily_facts_missing_trade_date:{csv_path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
    if as_of_date:
        frame = frame[frame["trade_date"] <= pd.Timestamp(str(as_of_date)).normalize()].copy()
    if frame.empty:
        raise RuntimeError("market_env_daily_facts_frame_empty")
    return frame.reset_index(drop=True), {
        "pointer_path": str(pointer_path.as_posix()),
        "facts_csv_path": str(csv_path.as_posix()),
        "model_version_id": str(pointer.get("model_version_id") or ""),
        "feature_profile": str(pointer.get("model_feature_profile") or ""),
        "feature_count": int(pointer.get("model_feature_count") or 0),
        "lookback_days": int(pointer.get("lookback_days") or 0),
    }


def _load_index_daily_frame(*, index_symbol: str, as_of_date: str | None = None) -> pd.DataFrame:
    path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{index_symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index_daily_csv_missing:{path}")
    frame = pd.read_csv(path)
    frame = sanitize_index_daily_ohlcv_frame(frame, date_column="date")
    if "date" not in frame.columns or "close" not in frame.columns:
        raise ValueError(f"index_daily_missing_required_columns:{path}")
    frame["trade_date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    frame = frame.dropna(subset=["trade_date", "close"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
    if as_of_date:
        frame = frame[frame["trade_date"] <= pd.Timestamp(str(as_of_date)).normalize()].copy()
    if frame.empty:
        raise RuntimeError("index_daily_frame_empty")
    return frame.reset_index(drop=True)


def _safe_corr(lhs: pd.Series, rhs: pd.Series) -> float:
    work = pd.concat([lhs, rhs], axis=1).dropna()
    if len(work) < 8:
        return 0.0
    try:
        lhs_std = float(pd.to_numeric(work.iloc[:, 0], errors="coerce").std())
        rhs_std = float(pd.to_numeric(work.iloc[:, 1], errors="coerce").std())
        if not np.isfinite(lhs_std) or not np.isfinite(rhs_std) or lhs_std <= 0.0 or rhs_std <= 0.0:
            return 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0
    try:
        out = float(work.iloc[:, 0].corr(work.iloc[:, 1]))
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not np.isfinite(out):
        return 0.0
    return float(out)


def _numeric_column(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series([np.nan] * len(frame), index=frame.index, dtype=float)
    return pd.to_numeric(frame[column], errors="coerce")


def _build_feature_row(
    *,
    feature_name: str,
    merged: pd.DataFrame,
    horizons: tuple[int, ...],
    quantile_bucket_count: int,
) -> dict[str, Any]:
    feature = _numeric_column(merged, feature_name)
    work = pd.DataFrame({"feature": feature})
    work["market_env_probability_top1"] = _numeric_column(merged, "market_env_probability_top1")
    work["market_env_probability_top2_margin"] = _numeric_column(merged, "market_env_probability_top2_margin")
    work["market_env_prob_high_volatility"] = _numeric_column(merged, "market_env_prob_high_volatility")
    work = work.replace([np.inf, -np.inf], np.nan)
    corr_top1 = _safe_corr(work["feature"], work["market_env_probability_top1"])
    corr_top2_margin = _safe_corr(work["feature"], work["market_env_probability_top2_margin"])
    corr_high_volatility = _safe_corr(work["feature"], work["market_env_prob_high_volatility"])
    base: dict[str, Any] = {
        "feature_name": str(feature_name),
        "sample_count": int(work["feature"].notna().sum()),
        "mean": float(np.nanmean(work["feature"])) if work["feature"].notna().any() else 0.0,
        "std": float(np.nanstd(work["feature"])) if work["feature"].notna().any() else 0.0,
        "nonnull_ratio": float(work["feature"].notna().mean()) if len(work) else 0.0,
        "corr_to_market_env_probability_top1": corr_top1,
        "corr_to_market_env_probability_top2_margin": corr_top2_margin,
        "corr_to_market_env_prob_high_volatility": corr_high_volatility,
        "horizons": {},
    }
    horizon_score_terms: list[float] = []
    for horizon in horizons:
        ret_col = f"forward_return_{int(horizon)}d"
        if ret_col not in merged.columns:
            continue
        horizon_df = pd.DataFrame(
            {
                "feature": pd.to_numeric(merged[feature_name], errors="coerce"),
                "target": pd.to_numeric(merged[ret_col], errors="coerce"),
            }
        ).replace([np.inf, -np.inf], np.nan).dropna()
        if horizon_df.empty:
            base["horizons"][ret_col] = {
                "sample_count": 0,
                "corr": 0.0,
                "top_bottom_spread": 0.0,
                "top_mean": 0.0,
                "bottom_mean": 0.0,
            }
            continue
        corr = _safe_corr(horizon_df["feature"], horizon_df["target"])
        try:
            buckets = pd.qcut(
                horizon_df["feature"],
                q=min(int(quantile_bucket_count), horizon_df["feature"].nunique()),
                labels=False,
                duplicates="drop",
            )
        except (TypeError, ValueError, OverflowError):
            buckets = None
        top_mean = 0.0
        bottom_mean = 0.0
        spread = 0.0
        if buckets is not None and len(pd.Series(buckets).dropna()) > 0:
            bucket_series = pd.Series(buckets, index=horizon_df.index)
            max_bucket = int(bucket_series.max())
            min_bucket = int(bucket_series.min())
            top_mean = float(horizon_df.loc[bucket_series == max_bucket, "target"].mean())
            bottom_mean = float(horizon_df.loc[bucket_series == min_bucket, "target"].mean())
            spread = float(top_mean - bottom_mean)
        base["horizons"][ret_col] = {
            "sample_count": int(len(horizon_df)),
            "corr": float(corr),
            "top_bottom_spread": float(spread),
            "top_mean": float(top_mean),
            "bottom_mean": float(bottom_mean),
        }
        horizon_score_terms.append(abs(float(spread)))
    redundancy_penalty = float(
        np.mean(
            [
                abs(float(corr_top1)),
                abs(float(corr_top2_margin)),
                abs(float(corr_high_volatility)),
            ]
        )
    )
    base["redundancy_penalty"] = float(redundancy_penalty)
    base["score"] = float(np.mean(horizon_score_terms) if horizon_score_terms else 0.0) * (1.0 - min(redundancy_penalty, 0.85))
    return base


def build_market12_factor_probe_report(
    *,
    facts_frame: pd.DataFrame,
    index_frame: pd.DataFrame,
    candidate_features: list[str] | tuple[str, ...],
    feature_profile: str,
    index_symbol: str,
    probe_scope: str,
    horizons: tuple[int, ...] = _DEFAULT_HORIZONS,
    quantile_bucket_count: int = 5,
) -> dict[str, Any]:
    facts = facts_frame.copy()
    facts["trade_date"] = pd.to_datetime(facts["trade_date"], errors="coerce").dt.normalize()
    facts = facts.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
    index_df = index_frame.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="coerce").dt.normalize()
    index_df = index_df.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
    for horizon in horizons:
        index_df[f"forward_return_{int(horizon)}d"] = index_df["close"].shift(-int(horizon)) / index_df["close"] - 1.0
    merged = facts.merge(
        index_df[["trade_date", *[f"forward_return_{int(h)}d" for h in horizons]]],
        on="trade_date",
        how="left",
    )
    feature_rows: list[dict[str, Any]] = []
    for feature_name in list(candidate_features):
        if str(feature_name) not in merged.columns:
            feature_rows.append(
                {
                    "feature_name": str(feature_name),
                    "status": "missing_column",
                    "score": 0.0,
                    "horizons": {},
                }
            )
            continue
        feature_rows.append(
            _build_feature_row(
                feature_name=str(feature_name),
                merged=merged,
                horizons=tuple(int(x) for x in horizons),
                quantile_bucket_count=int(quantile_bucket_count),
            )
        )
    ranked = sorted(feature_rows, key=lambda row: float(row.get("score") or 0.0), reverse=True)
    recommended = [str(row.get("feature_name") or "") for row in ranked if float(row.get("score") or 0.0) > 0][:4]
    return {
        "schema_version": "market12_factor_probe_v1",
        "generated_at_bjt": _now_bjt_iso(),
        "probe_scope": str(probe_scope),
        "feature_profile": str(feature_profile),
        "index_symbol": str(index_symbol),
        "trade_date_range": {
            "start": str(pd.Timestamp(merged["trade_date"].min()).date()),
            "end": str(pd.Timestamp(merged["trade_date"].max()).date()),
        },
        "candidate_features": [str(x) for x in list(candidate_features)],
        "recommended_probe_features": list(recommended),
        "horizons_days": [int(x) for x in horizons],
        "quantile_bucket_count": int(quantile_bucket_count),
        "feature_rankings": ranked,
    }


def _render_markdown(report: dict[str, Any]) -> str:
    trade_date_range = _as_dict(report.get("trade_date_range"))
    lines = [
        "# market12 因子研究报告",
        "",
        f"- 生成时间（北京时间）：`{report.get('generated_at_bjt')}`",
        f"- 研究范围：`{report.get('probe_scope')}`",
        f"- 特征口径：`{report.get('feature_profile')}`",
        f"- 指数：`{report.get('index_symbol')}`",
        f"- 日期范围：`{trade_date_range.get('start') or ''} -> {trade_date_range.get('end') or ''}`",
        f"- 推荐候选：`{', '.join(str(x) for x in _as_list(report.get('recommended_probe_features')))}`",
        "",
        "## 排名",
        "",
    ]
    for idx, row_obj in enumerate(_as_list(report.get("feature_rankings")), start=1):
        row = _as_dict(row_obj)
        lines.append(
            f"- `{idx}. {row.get('feature_name')}`：score=`{float(row.get('score') or 0.0):.6f}`，"
            f"冗余惩罚=`{float(row.get('redundancy_penalty') or 0.0):.4f}`，"
            f"样本数=`{int(row.get('sample_count') or 0)}`"
        )
        horizons = _as_dict(row.get("horizons"))
        for horizon_name, horizon_payload in horizons.items():
            if not isinstance(horizon_payload, dict):
                continue
            lines.append(
                f"  - `{horizon_name}`：spread=`{float(horizon_payload.get('top_bottom_spread') or 0.0):.6f}`，"
                f"corr=`{float(horizon_payload.get('corr') or 0.0):.4f}`，"
                f"top=`{float(horizon_payload.get('top_mean') or 0.0):.6f}`，"
                f"bottom=`{float(horizon_payload.get('bottom_mean') or 0.0):.6f}`"
            )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="market12 因子研究工具（facts-only）")
    parser.add_argument("--pointer-path", default=str(_DEFAULT_POINTER_PATH))
    parser.add_argument("--index-symbol", default="")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--candidate-features", default=",".join(_DEFAULT_CANDIDATES))
    parser.add_argument("--probe-scope", default="market12_factor_probe")
    parser.add_argument("--horizons", default="5,10,20")
    parser.add_argument("--quantile-bucket-count", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    pointer_path = Path(str(args.pointer_path))
    pointer = _read_json(pointer_path)
    index_symbol = _pick_index_symbol(pointer, str(args.index_symbol or "").strip() or None)
    facts_frame, facts_diag = _load_facts_frame(
        pointer_path=pointer_path,
        index_symbol=index_symbol,
        as_of_date=str(args.as_of_date or "").strip() or None,
    )
    index_frame = _load_index_daily_frame(
        index_symbol=index_symbol,
        as_of_date=str(args.as_of_date or "").strip() or None,
    )
    candidate_features = [str(x).strip() for x in str(args.candidate_features or "").split(",") if str(x).strip()]
    horizons = tuple(int(x) for x in str(args.horizons or "").split(",") if str(x).strip())
    report = build_market12_factor_probe_report(
        facts_frame=facts_frame,
        index_frame=index_frame,
        candidate_features=candidate_features,
        feature_profile=str(facts_diag.get("feature_profile") or ""),
        index_symbol=str(index_symbol),
        probe_scope=str(args.probe_scope or "market12_factor_probe"),
        horizons=horizons if horizons else _DEFAULT_HORIZONS,
        quantile_bucket_count=max(2, int(args.quantile_bucket_count or 5)),
    )
    report["inputs"] = dict(facts_diag)
    report["output_paths"] = {
        "json_last": str(_JSON_LAST_PATH.as_posix()),
        "markdown_last": str(_MD_LAST_PATH.as_posix()),
    }
    if bool(args.dry_run):
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    trade_date_range = _as_dict(report.get("trade_date_range"))
    history_name = f"{trade_date_range.get('end') or 'unknown'}__{index_symbol}__{_now_bjt_compact()}"
    markdown = _render_markdown(report)
    _write_json(_JSON_LAST_PATH, report)
    _write_json(_JSON_HISTORY_DIR / f"{history_name}.json", report)
    _write_text(_MD_LAST_PATH, markdown)
    _write_text(_MD_HISTORY_DIR / f"{history_name}.md", markdown)
    print(
        json.dumps(
            {
                "status": "ok",
                "json_last": str(_JSON_LAST_PATH.as_posix()),
                "markdown_last": str(_MD_LAST_PATH.as_posix()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
