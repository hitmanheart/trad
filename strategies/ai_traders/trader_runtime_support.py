"""
文件路径：strategies/ai_traders/trader_runtime_support.py
文件名：trader_runtime_support.py
文件职责：集中承载 4 个 trader 共用的运行时 helper，包括 seat-state 特征、技术快照与 learning-fields shadow 读取。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pandas as pd

from .trader_runtime_contracts import (
    TraderLearningFieldsPayload,
    TraderRuntimeStatusPayload,
    TraderSignalPayload,
    TraderTechnicalFeatureSnapshot,
)

LEARNING_FIELDS_SHADOW_FILENAME = "learning_fields_shadow.json"


def _resolve_learning_fields_artifact_path(*, manifest_path: Path, artifact_hint: str) -> Path:
    if artifact_hint:
        artifact_path = Path(artifact_hint)
        if artifact_path.is_absolute():
            try:
                rel = artifact_path.relative_to("/app")
            except ValueError:
                return artifact_path
            return Path.cwd() / rel
        return Path.cwd() / artifact_path
    return manifest_path.parent / LEARNING_FIELDS_SHADOW_FILENAME
TRADER_RUNTIME_NUMERIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)
TRADER_RUNTIME_JSON_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
TRADER_RUNTIME_READONLY_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    OverflowError,
)


def _seat_safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        return float(value)
    except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
        return float(default)


def _seat_parse_probability_distribution(value: object) -> dict[str, float]:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except TRADER_RUNTIME_JSON_EXCEPTIONS:
            raw = None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in raw.items():
        try:
            val = float(item)
        except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
            continue
        out[str(key)] = float(max(0.0, min(1.0, val)))
    return out


def extract_named_seat_state(portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    payload = portfolio_context if isinstance(portfolio_context, dict) else {}
    snapshot = payload.get("seat_state_snapshot") if isinstance(payload.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    row = seats.get(str(seat_id)) if isinstance(seats.get(str(seat_id)), dict) else {}
    return dict(row) if isinstance(row, dict) else {}


def build_seat_state_feature_snapshot(seat_state: dict[str, Any] | None) -> dict[str, Any]:
    payload = seat_state if isinstance(seat_state, dict) else {}
    if not payload:
        return {}
    positions_summary = payload.get("positions_summary") if isinstance(payload.get("positions_summary"), dict) else {}
    deployable_cash = float(max(0.0, _seat_safe_float(payload.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _seat_safe_float(payload.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _seat_safe_float(payload.get("committed_capital"), 0.0)))
    approved_buying_power = float(max(0.0, _seat_safe_float(payload.get("approved_buying_power"), 0.0)))
    total_capital_estimate = float(max(1.0, deployable_cash + reserved_cash + committed_capital, approved_buying_power))
    return {
        "status": str(payload.get("status") or "missing"),
        "total_capital_estimate": float(total_capital_estimate),
        "deployable_cash_ratio": float(min(1.0, max(0.0, deployable_cash / total_capital_estimate))),
        "reserved_cash_ratio": float(min(1.0, max(0.0, reserved_cash / total_capital_estimate))),
        "committed_capital_ratio": float(min(1.0, max(0.0, committed_capital / total_capital_estimate))),
        "approved_buying_power_ratio": float(min(1.0, max(0.0, approved_buying_power / total_capital_estimate))),
        "symbol_count": int(_seat_safe_float(positions_summary.get("symbol_count"), 0.0)),
        "sellable_symbol_count": int(_seat_safe_float(positions_summary.get("sellable_symbol_count"), 0.0)),
        "locked_symbol_count": int(_seat_safe_float(positions_summary.get("locked_symbol_count"), 0.0)),
    }


def extract_named_seat_feature_snapshot(portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    seat_state = extract_named_seat_state(portfolio_context, seat_id)
    if not seat_state:
        return {}
    row = seat_state.get("feature_snapshot") if isinstance(seat_state.get("feature_snapshot"), dict) else {}
    if isinstance(row, dict) and row:
        return dict(row)
    return build_seat_state_feature_snapshot(seat_state)


def compute_named_seat_current_position_ratio(*, current_symbol_position: dict[str, Any] | None, seat_state: dict[str, Any] | None, last_price: float) -> float:
    def _safe_float(value: object, default: float = 0.0) -> float:
        try:
            if value in {None, ""}:
                return float(default)
            return float(value)
        except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
            return float(default)

    pos = current_symbol_position if isinstance(current_symbol_position, dict) else {}
    seat = seat_state if isinstance(seat_state, dict) else {}
    shares_total = float(max(0.0, _safe_float(pos.get("shares_total"), 0.0)))
    deployable_cash = float(max(0.0, _safe_float(seat.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _safe_float(seat.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _safe_float(seat.get("committed_capital"), 0.0)))
    approved_buying_power = float(max(0.0, _safe_float(seat.get("approved_buying_power"), 0.0)))
    current_market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
    total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
    return float(min(1.0, max(0.0, current_market_value / total_seat_capital)))


def attach_named_seat_state_features(signal: dict[str, Any], *, portfolio_context: dict[str, Any] | None, seat_id: str) -> TraderSignalPayload:
    out = dict(signal or {}) if isinstance(signal, dict) else {}
    if not out:
        return cast(TraderSignalPayload, signal if isinstance(signal, dict) else {})
    features = extract_named_seat_feature_snapshot(portfolio_context, seat_id)
    if features:
        out["seat_state_features"] = dict(features)
    return cast(TraderSignalPayload, out)


def apply_buy_side_seat_state(signal: dict[str, Any], *, portfolio_context: dict[str, Any] | None, seat_id: str) -> TraderSignalPayload:
    seat_state = extract_named_seat_state(portfolio_context, seat_id)
    if not isinstance(signal, dict) or not isinstance(seat_state, dict) or not seat_state:
        return cast(TraderSignalPayload, signal)

    action = str(signal.get("action") or "hold").lower()
    if action != "buy":
        return cast(TraderSignalPayload, signal)

    status = str(seat_state.get("status") or "").strip().lower()
    constraints = [str(x) for x in (seat_state.get("constraints_applied") or []) if str(x)]
    approved_buying_power = float(max(0.0, _seat_safe_float(seat_state.get("approved_buying_power"), 0.0)))
    deployable_cash = float(max(0.0, _seat_safe_float(seat_state.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _seat_safe_float(seat_state.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _seat_safe_float(seat_state.get("committed_capital"), 0.0)))
    total_seat_capital = max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power)
    buy_power_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital)))

    out = dict(signal)
    features = extract_named_seat_feature_snapshot(portfolio_context, seat_id)
    if features:
        out["seat_state_features"] = dict(features)
    reason_prefix = str(out.get("reasoning") or out.get("reason") or "").strip()
    positions_summary = seat_state.get("positions_summary") if isinstance(seat_state.get("positions_summary"), dict) else {}
    sellable_symbol_count = int(_seat_safe_float(positions_summary.get("sellable_symbol_count"), 0.0))
    locked_symbol_count = int(_seat_safe_float(positions_summary.get("locked_symbol_count"), 0.0))
    cash_reserve_ratio = float(min(1.0, max(0.0, reserved_cash / total_seat_capital)))

    if status == "frozen" or approved_buying_power <= 0.0:
        out["action"] = "hold"
        out["position"] = 0.0
        out["confidence"] = 0.0
        out["reason"] = "seat_blocked"
        out["reasoning"] = (
            f"seat_blocked(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
            f"sellable={sellable_symbol_count},locked={locked_symbol_count},constraints={','.join(constraints) or 'none'})"
        )
        out["seat_state_applied"] = True
        out["seat_action_mode"] = "blocked"
        out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
        out["approved_buying_power"] = float(approved_buying_power)
        out["sellable_symbol_count"] = int(sellable_symbol_count)
        out["locked_symbol_count"] = int(locked_symbol_count)
        return cast(TraderSignalPayload, out)

    current_symbol_position = out.get("current_symbol_position") if isinstance(out.get("current_symbol_position"), dict) else {}
    current_position_ratio = 0.0
    current_last_price = float(max(0.0, _seat_safe_float(out.get("last_price"), 0.0)))
    if current_symbol_position and current_last_price > 0.0:
        current_position_ratio = compute_named_seat_current_position_ratio(
            current_symbol_position=dict(current_symbol_position),
            seat_state=dict(seat_state),
            last_price=float(current_last_price),
        )

    base_position = float(max(0.0, _seat_safe_float(out.get("position"), 0.0)))
    max_affordable_target = float(buy_power_ratio)
    if current_symbol_position and current_last_price > 0.0:
        max_affordable_target = float(min(1.0, max(0.0, current_position_ratio + buy_power_ratio)))
    adjusted_position = float(min(base_position, max_affordable_target))
    if current_symbol_position and current_last_price > 0.0:
        adjusted_position = float(max(current_position_ratio, adjusted_position))
    if adjusted_position <= 0.0:
        out["action"] = "hold"
        out["position"] = 0.0
        out["confidence"] = 0.0
        out["reason"] = "seat_blocked"
        out["reasoning"] = (
            f"seat_blocked(ratio_zero,status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
            f"constraints={','.join(constraints) or 'none'})"
        )
        out["seat_state_applied"] = True
        out["seat_action_mode"] = "blocked"
        out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
        out["approved_buying_power"] = float(approved_buying_power)
        out["sellable_symbol_count"] = int(sellable_symbol_count)
        out["locked_symbol_count"] = int(locked_symbol_count)
        return cast(TraderSignalPayload, out)

    base_confidence = float(max(0.0, min(1.0, _seat_safe_float(out.get("confidence"), 0.0))))
    confidence_scale = 1.0 if status == "active" else float(0.65 + 0.35 * buy_power_ratio)
    out["position"] = float(adjusted_position)
    out["confidence"] = float(max(0.0, min(1.0, base_confidence * confidence_scale)))
    out["reasoning"] = (
        f"{reason_prefix};seat_state(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
        f"ratio={buy_power_ratio:.4f},sellable={sellable_symbol_count},locked={locked_symbol_count},"
        f"constraints={','.join(constraints) or 'none'})"
    ) if reason_prefix else (
        f"seat_state(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},ratio={buy_power_ratio:.4f},"
        f"sellable={sellable_symbol_count},locked={locked_symbol_count},constraints={','.join(constraints) or 'none'})"
    )
    out["seat_state_applied"] = True
    out["seat_action_mode"] = "limited_buy" if status != "active" or adjusted_position + 1e-12 < base_position else "active_buy"
    out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
    out["approved_buying_power"] = float(approved_buying_power)
    out["sellable_symbol_count"] = int(sellable_symbol_count)
    out["locked_symbol_count"] = int(locked_symbol_count)
    out.pop("last_price", None)
    return cast(TraderSignalPayload, out)


def _safe_last_scalar(series: pd.Series | None, default: float = 0.0) -> float:
    if series is None:
        return float(default)
    try:
        cleaned = pd.to_numeric(series, errors="coerce").replace([float("inf"), float("-inf")], pd.NA).dropna()
        if cleaned.empty:
            return float(default)
        return float(cleaned.iloc[-1])
    except TRADER_RUNTIME_READONLY_EXCEPTIONS:
        return float(default)


def _safe_ratio(numerator: float, denominator: float, default: float = 0.0) -> float:
    try:
        if abs(float(denominator)) <= 1e-12:
            return float(default)
        return float(numerator) / float(denominator)
    except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
        return float(default)


def build_technical_feature_snapshot(
    ohlcv: pd.DataFrame | None,
    *,
    portfolio_context: dict[str, Any] | None = None,
    trader_id: str | None = None,
) -> TraderTechnicalFeatureSnapshot:
    _ = trader_id
    payload = ohlcv if isinstance(ohlcv, pd.DataFrame) else None
    if payload is None or payload.empty or "close" not in payload.columns:
        return {}

    df = payload.copy()
    close = pd.to_numeric(df.get("close"), errors="coerce")
    if close.dropna().empty:
        return {}
    volume = pd.to_numeric(df.get("volume"), errors="coerce") if "volume" in df.columns else pd.Series([0.0] * len(df), index=df.index, dtype=float)
    volume = volume.fillna(0.0)

    ma5 = close.rolling(window=5, min_periods=1).mean()
    ma10 = close.rolling(window=10, min_periods=1).mean()
    ma20 = close.rolling(window=20, min_periods=1).mean()
    ma60 = close.rolling(window=60, min_periods=1).mean()
    volume_ma5 = volume.rolling(window=5, min_periods=1).mean()
    volume_ma10 = volume.rolling(window=10, min_periods=1).mean()

    ema12 = close.ewm(span=12, adjust=False, min_periods=1).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=1).mean()
    macd = ema12 - ema26
    macdsignal = macd.ewm(span=9, adjust=False, min_periods=1).mean()
    macdhist = macd - macdsignal

    delta = close.diff().fillna(0.0)
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(window=14, min_periods=1).mean()
    avg_loss = loss.rolling(window=14, min_periods=1).mean()
    safe_avg_loss = avg_loss.where(avg_loss.abs() > 1e-12, other=float("nan"))
    rs = avg_gain / safe_avg_loss
    rsi14 = 100.0 - (100.0 / (1.0 + rs))
    rsi14 = rsi14.fillna(100.0).astype(float).clip(lower=0.0, upper=100.0)

    last_close = _safe_last_scalar(close)
    last_volume = _safe_last_scalar(volume)
    last_ma5 = _safe_last_scalar(ma5)
    last_ma10 = _safe_last_scalar(ma10)
    last_ma20 = _safe_last_scalar(ma20)
    last_ma60 = _safe_last_scalar(ma60)
    last_volume_ma5 = _safe_last_scalar(volume_ma5)
    last_volume_ma10 = _safe_last_scalar(volume_ma10)

    out: dict[str, Any] = {
        "feature_version": "technical_feature_snapshot_v1",
        "bar_count": int(len(df)),
        "close": float(last_close),
        "ma5": float(last_ma5),
        "ma10": float(last_ma10),
        "ma20": float(last_ma20),
        "ma60": float(last_ma60),
        "close_vs_ma5_ratio": float(_safe_ratio(last_close, last_ma5, 0.0) - 1.0),
        "close_vs_ma20_ratio": float(_safe_ratio(last_close, last_ma20, 0.0) - 1.0),
        "close_vs_ma60_ratio": float(_safe_ratio(last_close, last_ma60, 0.0) - 1.0),
        "ma5_vs_ma20_ratio": float(_safe_ratio(last_ma5, last_ma20, 0.0) - 1.0),
        "ma20_vs_ma60_ratio": float(_safe_ratio(last_ma20, last_ma60, 0.0) - 1.0),
        "macd": float(_safe_last_scalar(macd)),
        "macdsignal": float(_safe_last_scalar(macdsignal)),
        "macdhist": float(_safe_last_scalar(macdhist)),
        "rsi14": float(_safe_last_scalar(rsi14, 50.0)),
        "volume_ma5": float(last_volume_ma5),
        "volume_ma10": float(last_volume_ma10),
        "volume_vs_ma5_ratio": float(_safe_ratio(last_volume, last_volume_ma5, 0.0) - 1.0),
        "volume_vs_ma10_ratio": float(_safe_ratio(last_volume, last_volume_ma10, 0.0) - 1.0),
    }

    last_row = df.iloc[-1] if len(df.index) > 0 else None
    if last_row is not None:
        if "sector_pct_change" in df.columns:
            out["sector_pct_change"] = float(_seat_safe_float(last_row.get("sector_pct_change"), 0.0))
        if "sector_turnover_rate" in df.columns:
            out["sector_turnover_rate"] = float(_seat_safe_float(last_row.get("sector_turnover_rate"), 0.0))
        if "sector_count" in df.columns:
            out["sector_count"] = int(_seat_safe_float(last_row.get("sector_count"), 0.0))
        if "industry_net_amount" in df.columns:
            out["industry_net_amount"] = float(_seat_safe_float(last_row.get("industry_net_amount"), 0.0))
        if "industry_net_amount_rate" in df.columns:
            out["industry_net_amount_rate"] = float(_seat_safe_float(last_row.get("industry_net_amount_rate"), 0.0))
        if "industry_flow_balance_ratio" in df.columns:
            out["industry_flow_balance_ratio"] = float(
                _seat_safe_float(last_row.get("industry_flow_balance_ratio"), 0.0)
            )
        if "industry_net_amount_per_company" in df.columns:
            out["industry_net_amount_per_company"] = float(
                _seat_safe_float(last_row.get("industry_net_amount_per_company"), 0.0)
            )
        if "concept_net_amount" in df.columns:
            out["concept_net_amount"] = float(_seat_safe_float(last_row.get("concept_net_amount"), 0.0))
        if "concept_net_amount_rate" in df.columns:
            out["concept_net_amount_rate"] = float(_seat_safe_float(last_row.get("concept_net_amount_rate"), 0.0))
        if "concept_flow_balance_ratio" in df.columns:
            out["concept_flow_balance_ratio"] = float(
                _seat_safe_float(last_row.get("concept_flow_balance_ratio"), 0.0)
            )
        if "cyq_winner_rate" in df.columns:
            out["cyq_winner_rate"] = float(_seat_safe_float(last_row.get("cyq_winner_rate"), 0.0))
        if "cyq_cost_50pct" in df.columns:
            out["cyq_cost_50pct"] = float(_seat_safe_float(last_row.get("cyq_cost_50pct"), 0.0))
        if "cyq_cost_band_width" in df.columns:
            out["cyq_cost_band_width"] = float(_seat_safe_float(last_row.get("cyq_cost_band_width"), 0.0))
        if "cyq_price_to_cost50" in df.columns:
            out["cyq_price_to_cost50"] = float(_seat_safe_float(last_row.get("cyq_price_to_cost50"), 0.0))

    ctx = portfolio_context if isinstance(portfolio_context, dict) else {}
    market_env_snapshot = ctx.get("market_env_snapshot") if isinstance(ctx.get("market_env_snapshot"), dict) else {}
    if market_env_snapshot:
        out["market_env_status"] = str(market_env_snapshot.get("status") or "missing")
        probability_distribution = _seat_parse_probability_distribution(
            market_env_snapshot.get("probability_distribution")
            or market_env_snapshot.get("market_env_probability_distribution")
            or market_env_snapshot.get("market_env_probability_distribution_json")
        )
        ordered_probability = sorted(probability_distribution.items(), key=lambda item: item[1], reverse=True)
        top1 = ordered_probability[0][0] if ordered_probability else "probability_distribution_missing"
        top1_value = float(ordered_probability[0][1]) if ordered_probability else 0.0
        top2_value = float(ordered_probability[1][1]) if len(ordered_probability) > 1 else 0.0
        out["market_env_probability_top1"] = str(top1)
        out["market_env_probability_top1_probability"] = float(top1_value)
        out["market_env_probability_top2_margin"] = float(max(0.0, top1_value - top2_value))
        out["market_env_probability_missing_flag"] = 0 if probability_distribution else 1
        out["market_env_probability_distribution"] = probability_distribution
        out["market_env_confidence"] = float(_seat_safe_float(market_env_snapshot.get("confidence"), 0.0))
        out["market_trend_strength"] = float(_seat_safe_float(market_env_snapshot.get("trend_strength"), 0.0))

    return cast(TraderTechnicalFeatureSnapshot, out)


def try_load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except TRADER_RUNTIME_JSON_EXCEPTIONS:
        return None


def safe_iso_sort_key(manifest: dict[str, Any]) -> str:
    as_of = ""
    finished = ""
    try:
        as_of = str(manifest.get("as_of_date") or "").strip()
    except TRADER_RUNTIME_READONLY_EXCEPTIONS:
        as_of = ""
    try:
        finished = str(manifest.get("finished_at_utc") or "").strip()
    except TRADER_RUNTIME_READONLY_EXCEPTIONS:
        finished = ""
    if as_of or finished:
        return f"{as_of}|{finished}"
    return ""


def extract_symbol_from_ohlcv(ohlcv: pd.DataFrame | None) -> str | None:
    try:
        if isinstance(ohlcv, pd.DataFrame) and "symbol" in ohlcv.columns:
            symbols = ohlcv["symbol"].dropna()
            if not symbols.empty:
                symbol = str(symbols.iloc[-1]).strip()
                return symbol or None
    except TRADER_RUNTIME_READONLY_EXCEPTIONS:
        return None
    return None


def resolve_learning_fields_candidate(*, trader_type: str, required_algo: str | None = None) -> dict[str, Any] | None:
    runtime_dir = Path.cwd() / "runtime_data"
    runs_dir = runtime_dir / "training_runs"
    if not runs_dir.exists():
        return None

    required_trader = str(trader_type or "").strip().lower()
    required_algo_upper = str(required_algo or "").strip().upper()
    best: dict[str, Any] | None = None
    best_key = ""
    for manifest_path in runs_dir.glob("*/manifest.json"):
        manifest = try_load_json_dict(manifest_path)
        if not isinstance(manifest, dict):
            continue
        if str(manifest.get("status") or "") != "completed":
            continue
        if str(manifest.get("trader_type") or "").strip().lower() != required_trader:
            continue

        if required_algo_upper:
            metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
            signature = metadata.get("model_compatibility_signature") if isinstance(metadata.get("model_compatibility_signature"), dict) else {}
            algo = str(signature.get("algo") or "").strip().upper()
            if algo != required_algo_upper:
                continue

        metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
        quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
        evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
        if not bool(quality_gate.get("passed")):
            continue
        if not bool(evidence_gate.get("passed")):
            continue

        metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
        artifact_hint = str(metadata.get("learned_fields_artifact_path") or "").strip()
        artifact_path = _resolve_learning_fields_artifact_path(
            manifest_path=manifest_path,
            artifact_hint=artifact_hint,
        )
        if not artifact_path.exists():
            continue

        sort_key = safe_iso_sort_key(manifest)
        if best is None or sort_key > best_key:
            best = {
                "run_id": str(manifest.get("run_id") or "").strip(),
                "manifest_path": str(manifest_path.as_posix()),
                "artifact_path": str(artifact_path.as_posix()),
            }
            best_key = sort_key
    return dict(best) if isinstance(best, dict) else None


def resolve_learning_fields_candidate_cached(
    owner: object,
    *,
    trader_type: str,
    required_algo: str | None = None,
    cache_attr: str = "_learning_fields_candidate_cache",
) -> dict[str, Any] | None:
    cached = getattr(owner, cache_attr, None)
    if isinstance(cached, dict):
        return dict(cached) if cached else None
    best = resolve_learning_fields_candidate(trader_type=trader_type, required_algo=required_algo)
    setattr(owner, cache_attr, dict(best or {}))
    return dict(best) if isinstance(best, dict) else None


def build_learning_fields_output(
    *,
    trader_type: str,
    ohlcv: pd.DataFrame,
    portfolio_context: dict[str, Any] | None = None,
    candidate: dict[str, Any] | None = None,
) -> TraderLearningFieldsPayload:
    out: dict[str, Any] = {}
    tech_snapshot = build_technical_feature_snapshot(ohlcv, portfolio_context=portfolio_context, trader_id=trader_type)
    if tech_snapshot:
        out["technical_feature_snapshot"] = dict(tech_snapshot)

    symbol = extract_symbol_from_ohlcv(ohlcv)
    if not symbol:
        return cast(TraderLearningFieldsPayload, out)
    if not isinstance(candidate, dict) or not candidate:
        return cast(TraderLearningFieldsPayload, out)

    artifact_path = Path(str(candidate.get("artifact_path") or ""))
    artifact = try_load_json_dict(artifact_path)
    if not isinstance(artifact, dict):
        return cast(TraderLearningFieldsPayload, out)
    if str(artifact.get("mode") or "") != "shadow":
        return cast(TraderLearningFieldsPayload, out)
    if str(artifact.get("trader_type") or "").strip().lower() not in {"", str(trader_type or "").strip().lower()}:
        return cast(TraderLearningFieldsPayload, out)

    by_symbol = artifact.get("symbols") if isinstance(artifact.get("symbols"), dict) else {}
    row = by_symbol.get(str(symbol)) if isinstance(by_symbol, dict) else None
    if not isinstance(row, dict):
        return cast(TraderLearningFieldsPayload, out)

    try:
        intended = row.get("local_intended_target_position_before_position_sizing")
        if intended is not None:
            out["local_intended_target_position_before_position_sizing"] = float(max(0.0, float(intended)))
    except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
        pass
    try:
        urgency = row.get("local_urgency_before_rebalance_scheduler")
        if urgency is not None:
            out["local_urgency_before_rebalance_scheduler"] = float(min(1.0, max(0.0, float(urgency))))
    except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
        pass

    run_id = str(candidate.get("run_id") or "").strip()
    manifest_path = str(candidate.get("manifest_path") or "").strip()
    if run_id:
        out["training_run_id"] = run_id
    if manifest_path:
        out["training_manifest_path"] = manifest_path
    return cast(TraderLearningFieldsPayload, out)


def build_runtime_status_summary(
    *,
    strategy_name: str,
    training_entry_boundary: str,
    formal_training_entrypoint: str,
    trader_id: str | None = None,
    version: str | None = None,
    is_trained: bool | None = None,
    enable_fundamental: bool | None = None,
    extras: dict[str, Any] | None = None,
) -> TraderRuntimeStatusPayload:
    out: dict[str, Any] = {
        "strategy_name": str(strategy_name or ""),
        "training_entry_boundary": str(training_entry_boundary or ""),
        "formal_training_entrypoint": str(formal_training_entrypoint or ""),
    }
    if trader_id is not None:
        out["trader_id"] = str(trader_id)
    if version is not None:
        out["version"] = str(version)
    if is_trained is not None:
        out["is_trained"] = bool(is_trained)
    if enable_fundamental is not None:
        out["enable_fundamental"] = bool(enable_fundamental)
    if isinstance(extras, dict):
        out.update(extras)
    return cast(TraderRuntimeStatusPayload, out)
