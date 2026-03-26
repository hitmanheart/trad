#!/usr/bin/env python3
"""
文件路径：strategies/ai_traders/trader_explorer.py
文件名：trader_explorer.py
主要功能/职责：ExplorerTrader（探索型交易员）的生产化最小实现：
- 严格本地化：只消费传入的本地 OHLCV（DataFrame），不触网取数；
- 严格确定性：同输入必须产出同输出；
- A 股 long-only：空仓时只返回 buy/hold；已持仓时允许给出 hold/sell（减仓/清仓）语义。

说明（重要）：
- RL/MoE 的训练/晋升属于独立阶段；在 Phase B3-2 里 ExplorerTrader 先提供一个可回放的
  确定性“异常/机会”信号生成器，用于让团队式主链路端到端可运行、可评估、可演进；
- 若未来要引入 RL，必须先完成“纯本地数据闭环 + shadow 对照证据”，再考虑生产消费。
"""

from __future__ import annotations

import logging
import json
from pathlib import Path
from typing import Any

import pandas as pd

from strategies.ai_traders.ai_base_trader import BaseEnvTrader, apply_buy_side_seat_state, attach_named_seat_state_features, build_technical_feature_snapshot, compute_named_seat_current_position_ratio, extract_named_seat_state

logger = logging.getLogger(__name__)


_LEARNING_FIELDS_SHADOW_FILENAME = "learning_fields_shadow.json"


def _try_load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_iso_sort_key(manifest: dict[str, Any]) -> str:
    as_of = ""
    finished = ""
    try:
        as_of = str(manifest.get("as_of_date") or "").strip()
    except Exception:
        as_of = ""
    try:
        finished = str(manifest.get("finished_at_utc") or "").strip()
    except Exception:
        finished = ""
    if as_of or finished:
        return f"{as_of}|{finished}"
    return ""


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
        if x != x:  # NaN
            return float(default)
        return x
    except Exception:
        return float(default)


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame | None:
    if df is None or getattr(df, "empty", True):
        return None
    if "close" not in df.columns:
        return None
    out = df.copy()
    try:
        out = out.sort_index()
    except Exception:
        pass
    try:
        out["close"] = pd.to_numeric(out["close"], errors="coerce")
    except Exception:
        return None
    out = out.dropna(subset=["close"])
    if out.empty:
        return None
    return out


class ExplorerTrader(BaseEnvTrader):
    """探索型交易员（生产化 v0，确定性、仅本地 OHLCV）。"""

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.position_size = _safe_float(config.get("position_size", 0.15), 0.15)
        self.short_window = int(config.get("short_window", 5) or 5)
        self.mid_window = int(config.get("mid_window", 20) or 20)
        self.long_window = int(config.get("long_window", 60) or 60)
        self.volume_window = int(config.get("volume_window", 20) or 20)
        # 默认阈值偏“容易触发一点”，否则在 A 股日频下 5 日窗口过于苛刻容易长期全空，
        # 导致 explorer 永远退化为 b1_scores fallback。
        self.buy_threshold = _safe_float(config.get("buy_threshold", 0.03), 0.03)
    def _extract_explorer_seat_state(self, portfolio_context: dict[str, Any] | None) -> dict[str, Any]:
        seat_state = extract_named_seat_state(portfolio_context, "explorer")
        return dict(seat_state) if isinstance(seat_state, dict) and seat_state else {}

    # --------------------
    # BaseEnvTrader 抽象方法（生产计划生成阶段不使用，但必须提供实现以允许实例化）
    # --------------------

    def prepare_data(self, **kwargs: Any) -> pd.DataFrame:
        """训练域兼容：ExplorerTrader 的生产化 v0 不在此处拉取数据。

        约束：不得生成随机/模拟数据；若未显式提供 DataFrame，则返回空 DataFrame。
        """
        data = kwargs.get("data")
        if isinstance(data, pd.DataFrame):
            return data
        return pd.DataFrame()

    def create_environment(self, data: pd.DataFrame, **kwargs: Any) -> Any:
        """训练域占位：本阶段不提供 RL 环境。"""
        _ = (data, kwargs)
        raise NotImplementedError("ExplorerTrader v0 does not provide an RL environment")

    def train_model(self, data: pd.DataFrame, **kwargs: Any) -> Any | None:
        """训练域占位：本阶段不提供 RL 训练。"""
        _ = (data, kwargs)
        raise NotImplementedError("ExplorerTrader v0 does not provide RL training")

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        """生成单标的决策（供 team pipeline 批量评估）。"""
        portfolio_context = kwargs.get("portfolio_context") if isinstance(kwargs.get("portfolio_context"), dict) else {}
        current_symbol_position = portfolio_context.get("current_symbol_position") if isinstance(portfolio_context.get("current_symbol_position"), dict) else {}
        df = _normalize_ohlcv(ohlcv)
        if df is None:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reason": "invalid_ohlcv"}

        close = df["close"]
        if len(close) < max(self.short_window + 1, 6):
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reason": "insufficient_history",
                "n": int(len(close)),
            }

        def _ret(window: int) -> float:
            w = int(max(1, window))
            if len(close) <= w:
                return 0.0
            p0 = _safe_float(close.iloc[-(w + 1)], 0.0)
            p1 = _safe_float(close.iloc[-1], 0.0)
            if p0 <= 0.0:
                return 0.0
            return (p1 / p0) - 1.0

        r_short = _ret(self.short_window)
        r_mid = _ret(self.mid_window)
        r_long = _ret(self.long_window)

        rets = close.pct_change().dropna()
        vol = 0.0
        if not rets.empty:
            tail = rets.iloc[-min(len(rets), 20) :]
            try:
                vol = float(tail.std(ddof=0) or 0.0)
            except Exception:
                vol = 0.0

        volume_ratio = None
        if "volume" in df.columns:
            try:
                vol_series = pd.to_numeric(df["volume"], errors="coerce").dropna()
                if len(vol_series) >= 2:
                    v_last = _safe_float(vol_series.iloc[-1], 0.0)
                    base = vol_series.iloc[-min(len(vol_series), self.volume_window) :]
                    v_avg = _safe_float(base.mean(), 0.0)
                    if v_avg > 0.0:
                        volume_ratio = v_last / v_avg
            except Exception:
                volume_ratio = None

        bonus = 1.0
        if volume_ratio is not None:
            bonus = 1.0 + max(0.0, min(2.0, float(volume_ratio) - 1.0))

        penalty = 1.0
        if vol > 0.0:
            penalty = 1.0 + min(2.0, float(vol) * 10.0)

        strength = max(0.0, float(r_short)) * float(bonus) / float(penalty)
        last_price = _safe_float(close.iloc[-1], 0.0)
        short_ma = _safe_float(close.rolling(window=min(max(2, self.short_window), len(close))).mean().iloc[-1], last_price)
        last_vs_short_ma = float(last_price - short_ma)

        raw = {
            "r_short": float(r_short),
            "r_mid": float(r_mid),
            "r_long": float(r_long),
            "vol": float(vol),
            "volume_ratio": volume_ratio,
            "strength": float(strength),
            "last_vs_short_ma": float(last_vs_short_ma),
        }

        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context, dict) and isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        enable_held_add_experiment = bool(experiment_flags.get("explorer_held_add")) if isinstance(experiment_flags, dict) else False
        has_position = bool(float(current_symbol_position.get("shares_total") or 0.0) > 0.0) if isinstance(current_symbol_position, dict) else False
        if has_position:
            sellable_shares = float(current_symbol_position.get("sellable_shares") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            locked_shares_today = float(current_symbol_position.get("locked_shares_today") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            avg_cost = float(current_symbol_position.get("avg_cost") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            seat_state = self._extract_explorer_seat_state(portfolio_context)
            current_position_ratio = compute_named_seat_current_position_ratio(
                current_symbol_position=current_symbol_position,
                seat_state=seat_state,
                last_price=last_price,
            )
            anomaly_fade = bool(strength < float(self.buy_threshold) * 0.75)
            weakening = bool(r_short <= 0.0 or r_mid < 0.0 or last_vs_short_ma < 0.0 or anomaly_fade)
            severe_exit = bool(
                r_short <= -0.03
                or r_mid <= -0.04
                or last_vs_short_ma < -(max(0.01, last_price) * 0.02)
                or (anomaly_fade and r_short <= -0.01)
            )
            sell_conf = float(min(1.0, max(0.0, abs(min(0.0, r_short)) * 6.0 + abs(min(0.0, r_mid)) * 3.0 + (0.20 if anomaly_fade else 0.0))))
            reduce_target = float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, self.position_size)))
            if sellable_shares > 0.0 and weakening:
                if not severe_exit and reduce_target > 0.0:
                    return attach_named_seat_state_features(
                        {
                            "action": "sell",
                            "position": float(reduce_target),
                            "confidence": float(max(0.30, sell_conf)),
                            "trader_intended_target_position": float(reduce_target),
                            "raw": raw,
                            "reason": "anomaly_reduce",
                            "source": "explorer.generate_signals",
                            "current_symbol_position": dict(current_symbol_position),
                            "seat_state_applied": True,
                            "seat_action_mode": "held_reduce",
                            "reasoning": (
                                f"held_reduce_minimal(r_short={r_short:.4f},r_mid={r_mid:.4f},r_long={r_long:.4f},"
                                f"strength={strength:.4f},last_vs_ma_short={last_vs_short_ma:.4f},sellable={sellable_shares:.0f},"
                                f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},"
                                f"reduce_target={reduce_target:.4f},avg_cost={avg_cost:.4f})"
                            ),
                        },
                        portfolio_context=portfolio_context,
                        seat_id="explorer",
                    )
                return attach_named_seat_state_features(
                    {
                        "action": "sell",
                        "position": 0.0,
                        "confidence": float(max(0.35, sell_conf)),
                        "trader_intended_target_position": 0.0,
                        "raw": raw,
                        "reason": "anomaly_exit",
                        "source": "explorer.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "seat_state_applied": True,
                        "seat_action_mode": "held_exit",
                        "reasoning": (
                            f"held_exit_minimal(r_short={r_short:.4f},r_mid={r_mid:.4f},r_long={r_long:.4f},"
                            f"strength={strength:.4f},last_vs_ma_short={last_vs_short_ma:.4f},sellable={sellable_shares:.0f},"
                            f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},avg_cost={avg_cost:.4f})"
                        ),
                    },
                    portfolio_context=portfolio_context,
                    seat_id="explorer",
                )
            if enable_held_add_experiment and not weakening:
                desired_target = float(min(1.0, max(current_position_ratio + 0.03, current_position_ratio)))
                add_conf = float(max(0.35, min(0.85, 0.45 + max(0.0, strength - float(self.buy_threshold)) * 4.0)))
                return apply_buy_side_seat_state(
                    {
                        "action": "buy",
                        "position": float(desired_target),
                        "confidence": float(add_conf),
                        "trader_intended_target_position": float(desired_target),
                        "raw": raw,
                        "reason": "anomaly_held_add_experiment",
                        "source": "explorer.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "seat_state_applied": True,
                        "reasoning": (
                            f"held_add_minimal(r_short={r_short:.4f},r_mid={r_mid:.4f},r_long={r_long:.4f},"
                            f"strength={strength:.4f},last_vs_ma_short={last_vs_short_ma:.4f},sellable={sellable_shares:.0f},"
                            f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},"
                            f"desired_target={desired_target:.4f},experiment=explorer_held_add)"
                        ),
                    },
                    portfolio_context=portfolio_context,
                    seat_id="explorer",
                )
            return attach_named_seat_state_features(
                {
                    "action": "hold",
                    "position": 0.0,
                    "confidence": 0.5,
                    "trader_intended_target_position": float(current_position_ratio),
                    "raw": raw,
                    "reason": "anomaly_keep",
                    "source": "explorer.generate_signals",
                    "current_symbol_position": dict(current_symbol_position),
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "reasoning": (
                        f"held_keep_minimal(r_short={r_short:.4f},r_mid={r_mid:.4f},r_long={r_long:.4f},"
                        f"strength={strength:.4f},last_vs_ma_short={last_vs_short_ma:.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f})"
                    ),
                },
                portfolio_context=portfolio_context,
                seat_id="explorer",
            )

        # A 股 long-only：不做空；短线为负直接 hold
        if r_short <= 0.0:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "negative_short_return"}

        # 中线明显走弱时先不追（避免“下跌趋势中的短线反弹”噪音）
        if r_mid < -0.05:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "mid_trend_too_weak"}

        # 未达阈值：返回 hold，但给出“接近阈值”的置信度（用于排序/诊断）
        if strength < float(self.buy_threshold):
            conf = max(0.0, min(1.0, strength / float(self.buy_threshold)))
            return {"action": "hold", "position": 0.0, "confidence": float(conf), "raw": raw, "reason": "below_threshold"}

        pos = max(0.0, min(1.0, float(self.position_size)))
        conf = max(0.0, min(1.0, 0.5 + min(0.5, (strength - float(self.buy_threshold)) * 5.0)))
        return apply_buy_side_seat_state(
            {"action": "buy", "position": float(pos), "confidence": float(conf), "raw": raw, "reason": "anomaly_buy", "source": "explorer.generate_signals"},
            portfolio_context=portfolio_context,
            seat_id="explorer",
        )

    def _extract_symbol_from_ohlcv(self, ohlcv: pd.DataFrame | None) -> str | None:
        try:
            if isinstance(ohlcv, pd.DataFrame) and "symbol" in ohlcv.columns:
                s = ohlcv["symbol"].dropna()
                if not s.empty:
                    sym = str(s.iloc[-1]).strip()
                    return sym or None
        except Exception:
            return None
        return None

    def _resolve_learning_fields_candidate(self) -> dict[str, Any] | None:
        cached = getattr(self, "_learning_fields_candidate_cache", None)
        if isinstance(cached, dict):
            return dict(cached)

        runtime_dir = Path.cwd() / "runtime_data"
        runs_dir = runtime_dir / "training_runs"
        if not runs_dir.exists():
            setattr(self, "_learning_fields_candidate_cache", {})
            return None

        best: dict[str, Any] | None = None
        best_key = ""
        for manifest_path in runs_dir.glob("*/manifest.json"):
            manifest = _try_load_json_dict(manifest_path)
            if not isinstance(manifest, dict):
                continue
            if str(manifest.get("status") or "") != "completed":
                continue
            if str(manifest.get("trader_type") or "") != "explorer":
                continue
            metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
            quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
            evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
            if not bool(quality_gate.get("passed")):
                continue
            if not bool(evidence_gate.get("passed")):
                continue

            meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
            artifact_hint = str(meta.get("learned_fields_artifact_path") or "").strip() if isinstance(meta, dict) else ""
            artifact_path = Path(artifact_hint) if artifact_hint else (manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME)
            if artifact_hint.startswith("/") and not artifact_path.exists():
                fallback_path = manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME
                if fallback_path.exists():
                    artifact_path = fallback_path
            elif artifact_path.is_absolute() and not artifact_path.exists():
                fallback_path = manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME
                if fallback_path.exists():
                    artifact_path = fallback_path
            if not artifact_path.is_absolute():
                artifact_path = Path.cwd() / artifact_path
            if not artifact_path.exists():
                continue

            sort_key = _safe_iso_sort_key(manifest)
            if best is None or sort_key > best_key:
                best = {
                    "run_id": str(manifest.get("run_id") or "").strip(),
                    "manifest_path": str(manifest_path.as_posix()),
                    "artifact_path": str(artifact_path.as_posix()),
                }
                best_key = sort_key

        setattr(self, "_learning_fields_candidate_cache", dict(best or {}))
        return dict(best) if isinstance(best, dict) else None

    def generate_learning_fields(self, ohlcv: pd.DataFrame, prediction: dict[str, Any] | None = None, portfolio_context: dict[str, Any] | None = None) -> dict[str, Any]:
        """读取 explorer 训练产物提供的 shadow 学习建议（Phase 2.5 最小读取器）。"""
        _ = prediction
        out: dict[str, Any] = {}
        tech_snapshot = build_technical_feature_snapshot(ohlcv, portfolio_context=portfolio_context, trader_id="explorer")
        if tech_snapshot:
            out["technical_feature_snapshot"] = dict(tech_snapshot)

        symbol = self._extract_symbol_from_ohlcv(ohlcv)
        if not symbol:
            return out

        cand = self._resolve_learning_fields_candidate()
        if not isinstance(cand, dict) or not cand:
            return out

        artifact_path = Path(str(cand.get("artifact_path") or ""))
        artifact = _try_load_json_dict(artifact_path)
        if not isinstance(artifact, dict):
            return out
        if str(artifact.get("mode") or "") != "shadow":
            return out
        if str(artifact.get("trader_type") or "") not in {"", "explorer"}:
            return out

        by_symbol = artifact.get("symbols") if isinstance(artifact.get("symbols"), dict) else {}
        row = by_symbol.get(str(symbol)) if isinstance(by_symbol, dict) else None
        if not isinstance(row, dict):
            return out

        try:
            intended = row.get("trader_intended_target_position")
            if intended is not None:
                out["trader_intended_target_position"] = float(max(0.0, float(intended)))
        except Exception:
            pass
        try:
            urgency = row.get("urgency")
            if urgency is not None:
                out["urgency"] = float(min(1.0, max(0.0, float(urgency))))
        except Exception:
            pass

        run_id = str(cand.get("run_id") or "").strip()
        manifest_path = str(cand.get("manifest_path") or "").strip()
        if run_id:
            out["training_run_id"] = run_id
        if manifest_path:
            out["training_manifest_path"] = manifest_path
        return out

    def generate_trading_signals(self, data: pd.DataFrame) -> dict[str, Any]:
        """兼容 BaseEnvTrader.predict：传入 DataFrame 直接返回单次决策。"""
        return self.generate_signals(data)
