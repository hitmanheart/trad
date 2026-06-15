"""
文件路径：zservices/market_env/validation_report_utils.py
文件名：validation_report_utils.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 utils 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any

_SOURCE = r'''\
\
\
def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
        if not math.isfinite(out):
            return None
        return out
    except (TypeError, ValueError, OverflowError):
        return None


def _normalize_env_label(value: object) -> str:
    raw = str(value or "").strip().lower()
    if raw in _UP_ENVS:
        return "trend_up"
    if raw in _DOWN_ENVS:
        return "trend_down"
    if raw in _HIGH_VOL_ENVS:
        return "high_volatility"
    if raw in _LOW_VOL_ENVS:
        return "low_volatility"
    if raw in _NEUTRAL_ENVS:
        return "neutral"
    return raw or "unknown"


def _parse_probability_distribution_for_label(value: object) -> dict[str, float]:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return {}
        try:
            raw = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number >= 0.0:
            parsed[str(label)] = float(number)
    return parsed


def _normalize_trend_sign(env_label: str, trend_direction: object) -> int:
    if str(trend_direction or "").strip().lower() == "upward":
        return 1
    if str(trend_direction or "").strip().lower() == "downward":
        return -1
    if env_label == "trend_up":
        return 1
    if env_label == "trend_down":
        return -1
    return 0


def _load_pointer_payload(pointer_path: Path = MARKET_ENV_DAILY_FACTS_LAST_PATH) -> dict[str, Any]:
    payload = _load_json(pointer_path)
    return payload if isinstance(payload, dict) else {}


def _load_market_breadth_daily_snapshot(*, as_of_date: str) -> tuple[dict[str, Any] | None, str | None]:
    day = str(as_of_date or "").strip()
    if day and MARKET_BREADTH_DAILY_HISTORY_DIR.exists():
        history_files: list[Path] = []
        for pattern in (f"{day}__*.json", f"{day}_*.json"):
            history_files.extend(sorted(MARKET_BREADTH_DAILY_HISTORY_DIR.glob(pattern)))
        if history_files:
            chosen = sorted(history_files)[-1]
            payload = _load_json(chosen)
            if isinstance(payload, dict):
                return payload, str(chosen).replace("\\", "/")

    payload = _load_json(MARKET_BREADTH_DAILY_LAST_PATH)
    if isinstance(payload, dict):
        return payload, str(MARKET_BREADTH_DAILY_LAST_PATH).replace("\\", "/")
    return None, None


def _load_sector_env_validation_snapshot() -> tuple[dict[str, Any] | None, str | None]:
    payload = _load_json(SECTOR_ENV_VALIDATION_LAST_PATH)
    if isinstance(payload, dict):
        return payload, str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
    return None, None


def _load_facts_frame(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_validation_missing_trade_date:{path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last")
    frame = frame.sort_values("trade_date").reset_index(drop=True)
    probability_column = next(
        (
            column
            for column in (
                "market_env_probability_distribution_json",
                "market_env_probability_distribution",
                "probability_distribution",
            )
            if column in frame.columns
        ),
        None,
    )
    if probability_column is not None:
        probability_top1 = frame[probability_column].map(_probability_top1_label)
    else:
        probability_top1 = pd.Series(["unknown"] * len(frame), index=frame.index)
    probability_top1_label = probability_top1.where(
        probability_top1.ne("unknown"),
        "probability_distribution_missing",
    )
    frame["probability_top1_label"] = probability_top1_label
    frame["probability_top1_label_validation_source"] = np.where(
        probability_top1.ne("unknown"),
        "probability_distribution_top1",
        "probability_distribution_missing",
    )
    if "market_environment" in frame.columns:
        frame = frame.drop(columns=["market_environment"])
    if "market_trend_direction" not in frame.columns:
        frame["market_trend_direction"] = "sideways"
    if "market_env_confidence" in frame.columns:
        frame["market_env_confidence"] = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    else:
        frame["market_env_confidence"] = np.nan
    return frame


def _load_index_daily_frame(symbol: str) -> pd.DataFrame:
    path = INDEX_DAILY_DIR / f"{symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index_daily_not_found:{path}")
    frame = pd.read_csv(path)
    frame = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")
    frame["trade_date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    return frame


def _normalize_candidate_semantic_label(value: object) -> str:
    raw = str(value or "").strip().lower()
    if raw == "calm_neutral":
        return "neutral"
    if raw == "low_volatility_trend_up":
        return "trend_up"
    if raw == "low_volatility_trend_down":
        return "trend_down"
    if raw == "low_volatility_range":
        return "low_volatility"
    return _normalize_env_label(raw)


def _mean_if_present(frame: pd.DataFrame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.mean()) if not values.empty else None


def _mean_probability_distribution(frame: pd.DataFrame) -> dict[str, float] | None:
    column = _probability_distribution_column(frame)
    if column is None or frame.empty:
        return None
    sums: dict[str, float] = {}
    count = 0
    for value in frame[column].tolist():
        distribution = _parse_probability_distribution_for_label(value)
        if not distribution:
            continue
        count += 1
        for label, probability in distribution.items():
            normalized_label = _normalize_env_label(label)
            sums[normalized_label] = float(sums.get(normalized_label, 0.0) + float(probability))
    if count <= 0:
        return None
    return {label: float(value / count) for label, value in sums.items()}


def _parse_probability_distribution(value: object) -> dict[str, float] | None:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return None
        try:
            raw = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    if not isinstance(raw, dict):
        return None
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number) or number < 0.0:
            continue
        parsed[str(label)] = float(number)
    return parsed or None


def _mean_metric(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [_safe_float(row.get(key)) for row in rows]
    values = [float(value) for value in values if value is not None]
    return float(np.mean(values)) if values else None


def _normalize_boundary_pair_text(value: object) -> str:
    return str(value or "").replace(" ", "").replace("->", "->")


def _shadow_candidate_rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["trade_date"] = pd.to_datetime(frame.get("trade_date"), errors="coerce")
    for column in (
        "future_5d_return_validation_only",
        "future_20d_return_validation_only",
        "future_20d_max_drawdown_validation_only",
        "market_env_confidence",
    ):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if "turn_overlap" in frame.columns:
        frame["turn_overlap"] = frame["turn_overlap"].fillna(False).astype(bool)
    else:
        frame["turn_overlap"] = False
    return frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)
'''


def install_validation_report_utils(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)
