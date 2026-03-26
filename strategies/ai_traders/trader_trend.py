#!/usr/bin/env python3
"""趋势交易者策略模块"""

import logging
import json
from pathlib import Path
from typing import Any

import pandas as pd

from strategies.ai_traders.ai_base_trader import apply_buy_side_seat_state, attach_named_seat_state_features, build_technical_feature_snapshot, extract_named_seat_state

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


class TraderTrend:
    """趋势交易者策略类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化趋势交易者策略

        Args:
            config: 配置参数

        """
        self.config = config or {}
        self.trend_window = self.config.get("trend_window", 20)
        self.momentum_threshold = self.config.get("momentum_threshold", 0.02)
        self.position_size = self.config.get("position_size", 0.15)

        logger.info(f"趋势交易者策略初始化完成，趋势窗口: {self.trend_window}天")

    def _extract_trend_seat_state(self, portfolio_context: dict[str, Any] | None) -> dict[str, Any]:
        return extract_named_seat_state(portfolio_context, "trend")

    def _compute_current_symbol_position_ratio(
        self,
        *,
        current_symbol_position: dict[str, Any],
        seat_state: dict[str, Any],
        last_price: float,
    ) -> float:
        def _safe_float(value: Any, default: float = 0.0) -> float:
            try:
                if value in {None, ""}:
                    return float(default)
                return float(value)
            except Exception:
                return float(default)

        shares_total = float(max(0.0, _safe_float(current_symbol_position.get("shares_total"), 0.0)))
        deployable_cash = float(max(0.0, _safe_float(seat_state.get("deployable_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
        reserved_cash = float(max(0.0, _safe_float(seat_state.get("reserved_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
        committed_capital = float(max(0.0, _safe_float(seat_state.get("committed_capital"), 0.0))) if isinstance(seat_state, dict) else 0.0
        approved_buying_power = float(max(0.0, _safe_float(seat_state.get("approved_buying_power"), 0.0))) if isinstance(seat_state, dict) else 0.0
        current_market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
        total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
        return float(min(1.0, max(0.0, current_market_value / total_seat_capital)))

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        """生成交易信号

        Args:
            ohlcv: 市场 OHLCV 数据

        Returns:
            交易信号字典

        """
        portfolio_context = kwargs.get("portfolio_context") if isinstance(kwargs.get("portfolio_context"), dict) else {}
        try:
            if ohlcv.empty or len(ohlcv) < self.trend_window:
                return {"action": "hold", "position": 0.0, "confidence": 0.0}

            trend_signals = self._calculate_trend_signals(ohlcv)
            momentum_signals = self._calculate_momentum_signals(ohlcv)
            final_signal = self._combine_signals(trend_signals, momentum_signals)

            current_symbol_position = portfolio_context.get("current_symbol_position") if isinstance(portfolio_context.get("current_symbol_position"), dict) else {}
            has_position = bool(float(current_symbol_position.get("shares_total") or 0.0) > 0.0) if isinstance(current_symbol_position, dict) else False
            if not has_position:
                buy_signal = dict(final_signal)
                buy_signal["source"] = "trend.generate_signals"
                return apply_buy_side_seat_state(buy_signal, portfolio_context=portfolio_context, seat_id="trend")

            sellable_shares = float(current_symbol_position.get("sellable_shares") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            locked_shares_today = float(current_symbol_position.get("locked_shares_today") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            avg_cost = float(current_symbol_position.get("avg_cost") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
            last_price = float(ohlcv["close"].iloc[-1])
            ma_long = float(ohlcv["close"].rolling(window=self.trend_window).mean().iloc[-1])
            trend_gap = float(max(0.0, (ma_long - last_price) / ma_long)) if ma_long > 0.0 else 0.0
            seat_state = self._extract_trend_seat_state(portfolio_context)
            current_position_ratio = self._compute_current_symbol_position_ratio(
                current_symbol_position=current_symbol_position,
                seat_state=seat_state,
                last_price=last_price,
            )

            def _safe_float(value: Any, default: float = 0.0) -> float:
                try:
                    if value in {None, ""}:
                        return float(default)
                    return float(value)
                except Exception:
                    return float(default)

            approved_buying_power = float(max(0.0, _safe_float((seat_state or {}).get("approved_buying_power"), 0.0))) if isinstance(seat_state, dict) else 0.0
            deployable_cash = float(max(0.0, _safe_float((seat_state or {}).get("deployable_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
            reserved_cash = float(max(0.0, _safe_float((seat_state or {}).get("reserved_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
            committed_capital = float(max(0.0, _safe_float((seat_state or {}).get("committed_capital"), 0.0))) if isinstance(seat_state, dict) else 0.0
            current_market_value = float(max(0.0, float(current_symbol_position.get("shares_total") or 0.0) * last_price)) if isinstance(current_symbol_position, dict) else 0.0
            total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))

            combined_signal = float(final_signal.get("combined_signal") or 0.0)
            trend_strength = float(final_signal.get("trend_strength") or 0.0)
            momentum_strength = float(final_signal.get("momentum_strength") or 0.0)
            weakening = bool(combined_signal < -0.4 or trend_strength < -0.25 or momentum_strength < -0.25 or trend_gap > 0.0)
            severe_exit = bool(combined_signal <= -0.75 or (trend_strength <= -0.5 and momentum_strength <= -0.4) or trend_gap >= 0.025)
            sell_conf = float(min(1.0, max(0.0, abs(combined_signal) * 0.9 + trend_gap * 6.0)))
            reduce_target = float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, self.position_size)))

            if sellable_shares > 0.0 and weakening:
                if not severe_exit and reduce_target > 0.0:
                    out = dict(final_signal)
                    out.update(
                        {
                            "action": "sell",
                            "position": float(reduce_target),
                            "trader_intended_target_position": float(reduce_target),
                            "source": "trend.generate_signals",
                            "current_symbol_position": dict(current_symbol_position),
                            "seat_state_applied": True,
                            "seat_action_mode": "held_reduce",
                            "reasoning": (
                                f"held_reduce_minimal(combined_signal={combined_signal:.4f},trend_strength={trend_strength:.4f},"
                                f"momentum_strength={momentum_strength:.4f},trend_gap={trend_gap:.4f},sellable={sellable_shares:.0f},"
                                f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},"
                                f"reduce_target={reduce_target:.4f},avg_cost={avg_cost:.4f})"
                            ),
                        }
                    )
                    out["confidence"] = float(max(0.30, sell_conf))
                    return attach_named_seat_state_features(out, portfolio_context=portfolio_context, seat_id="trend")
                out = dict(final_signal)
                out.update(
                    {
                        "action": "sell",
                        "position": 0.0,
                        "trader_intended_target_position": 0.0,
                        "source": "trend.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "seat_state_applied": True,
                        "seat_action_mode": "held_exit",
                        "reasoning": (
                            f"held_exit_minimal(combined_signal={combined_signal:.4f},trend_strength={trend_strength:.4f},"
                            f"momentum_strength={momentum_strength:.4f},trend_gap={trend_gap:.4f},sellable={sellable_shares:.0f},"
                            f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},avg_cost={avg_cost:.4f})"
                        ),
                    }
                )
                out["confidence"] = float(max(0.35, sell_conf))
                return attach_named_seat_state_features(out, portfolio_context=portfolio_context, seat_id="trend")

            base_target = float(min(0.15, max(0.08, float(self.position_size))))
            add_step = float(min(0.025, max(0.01, base_target * 0.20)))
            max_additional_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital))) if total_seat_capital > 0.0 else 0.0
            max_affordable_target = float(min(1.0, current_position_ratio + max_additional_ratio))
            desired_add_target = float(min(base_target, current_position_ratio + add_step, max_affordable_target))
            add_conf = float(min(1.0, max(0.0, combined_signal * 0.8 + trend_strength * 0.7 + momentum_strength * 0.5)))
            if (
                trend_gap <= 0.0
                and combined_signal >= 0.35
                and trend_strength >= 0.12
                and momentum_strength >= 0.08
                and deployable_cash > 0.0
                and approved_buying_power > 0.0
                and current_position_ratio <= base_target * 0.75
                and desired_add_target > current_position_ratio + 0.01
            ):
                add_signal = {
                    "action": "buy",
                    "position": float(desired_add_target),
                    "confidence": float(max(0.35, add_conf)),
                    "trader_intended_target_position": float(desired_add_target),
                    "source": "trend.generate_signals",
                    "current_symbol_position": dict(current_symbol_position),
                    "last_price": float(last_price),
                    "reasoning": (
                        f"held_add_minimal(combined_signal={combined_signal:.4f},trend_strength={trend_strength:.4f},"
                        f"momentum_strength={momentum_strength:.4f},trend_gap={trend_gap:.4f},sellable={sellable_shares:.0f},"
                        f"locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},"
                        f"desired_target={desired_add_target:.4f},approved_buying_power={approved_buying_power:.2f},"
                        f"deployable_cash={deployable_cash:.2f},avg_cost={avg_cost:.4f})"
                    ),
                }
                return apply_buy_side_seat_state(add_signal, portfolio_context=portfolio_context, seat_id="trend")

            out = dict(final_signal)
            out.update(
                {
                    "action": "hold",
                    "position": 0.0,
                    "trader_intended_target_position": float(current_position_ratio),
                    "source": "trend.generate_signals",
                    "current_symbol_position": dict(current_symbol_position),
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "reasoning": (
                        f"held_keep_minimal(combined_signal={combined_signal:.4f},trend_strength={trend_strength:.4f},"
                        f"momentum_strength={momentum_strength:.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f})"
                    ),
                }
            )
            out["confidence"] = float(max(float(out.get("confidence") or 0.0), 0.30))
            return attach_named_seat_state_features(out, portfolio_context=portfolio_context, seat_id="trend")

        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def _calculate_trend_signals(self, data: pd.DataFrame) -> dict[str, float]:
        """计算趋势信号"""
        signals = {}

        try:
            # 移动平均线趋势
            if len(data) >= self.trend_window:
                ma_short = data["close"].rolling(window=self.trend_window // 2).mean()
                ma_long = data["close"].rolling(window=self.trend_window).mean()

                current_short = ma_short.iloc[-1]
                current_long = ma_long.iloc[-1]
                prev_short = ma_short.iloc[-2] if len(ma_short) > 1 else current_short
                prev_long = ma_long.iloc[-2] if len(ma_long) > 1 else current_long

                # 趋势方向
                if current_short > current_long and prev_short <= prev_long:
                    signals["ma_trend"] = 1.0  # 上升趋势开始
                elif current_short < current_long and prev_short >= prev_long:
                    signals["ma_trend"] = -1.0  # 下降趋势开始
                elif current_short > current_long:
                    signals["ma_trend"] = 0.5  # 持续上升趋势
                elif current_short < current_long:
                    signals["ma_trend"] = -0.5  # 持续下降趋势
                else:
                    signals["ma_trend"] = 0.0  # 无明确趋势

            # 价格趋势强度
            if len(data) >= 5:
                price_changes = data["close"].pct_change().dropna()
                recent_changes = price_changes.tail(5)

                positive_days = (recent_changes > 0).sum()
                negative_days = (recent_changes < 0).sum()

                if positive_days >= 4:
                    signals["price_trend"] = 1.0  # 强上升趋势
                elif negative_days >= 4:
                    signals["price_trend"] = -1.0  # 强下降趋势
                elif positive_days > negative_days:
                    signals["price_trend"] = 0.5  # 弱上升趋势
                elif negative_days > positive_days:
                    signals["price_trend"] = -0.5  # 弱下降趋势
                else:
                    signals["price_trend"] = 0.0  # 震荡

        except Exception as e:
            logger.error(f"计算趋势信号时发生错误: {e}")
            signals = {"ma_trend": 0.0, "price_trend": 0.0}

        return signals

    def _calculate_momentum_signals(self, data: pd.DataFrame) -> dict[str, float]:
        """计算动量信号"""
        signals = {}

        try:
            # 价格动量
            if len(data) >= 10:
                current_price = data["close"].iloc[-1]
                prev_price = data["close"].iloc[-10]
                momentum = (current_price - prev_price) / prev_price

                if momentum > self.momentum_threshold:
                    signals["price_momentum"] = 1.0  # 强正动量
                elif momentum < -self.momentum_threshold:
                    signals["price_momentum"] = -1.0  # 强负动量
                elif momentum > 0:
                    signals["price_momentum"] = 0.5  # 弱正动量
                elif momentum < 0:
                    signals["price_momentum"] = -0.5  # 弱负动量
                else:
                    signals["price_momentum"] = 0.0

            # 成交量动量
            if len(data) >= 10:
                volume_ma = data["volume"].rolling(window=10).mean()
                current_volume = data["volume"].iloc[-1]
                volume_ratio = (
                    current_volume / volume_ma.iloc[-1] if volume_ma.iloc[-1] > 0 else 1.0
                )

                if volume_ratio > 2.0:
                    signals["volume_momentum"] = 1.0  # 成交量大幅放大
                elif volume_ratio > 1.5:
                    signals["volume_momentum"] = 0.5  # 成交量适度放大
                elif volume_ratio < 0.5:
                    signals["volume_momentum"] = -0.5  # 成交量萎缩
                else:
                    signals["volume_momentum"] = 0.0

            # MACD动量
            if len(data) >= 26:
                macd_line, macd_signal = self._calculate_macd(data["close"])
                if len(macd_line) > 1 and len(macd_signal) > 1:
                    current_macd = macd_line.iloc[-1]
                    current_signal = macd_signal.iloc[-1]
                    prev_macd = macd_line.iloc[-2]
                    prev_signal = macd_signal.iloc[-2]

                    # MACD金叉死叉
                    if current_macd > current_signal and prev_macd <= prev_signal:
                        signals["macd_momentum"] = 1.0  # 金叉
                    elif current_macd < current_signal and prev_macd >= prev_signal:
                        signals["macd_momentum"] = -1.0  # 死叉
                    elif current_macd > current_signal:
                        signals["macd_momentum"] = 0.5  # MACD在信号线上方
                    elif current_macd < current_signal:
                        signals["macd_momentum"] = -0.5  # MACD在信号线下方
                    else:
                        signals["macd_momentum"] = 0.0

        except Exception as e:
            logger.error(f"计算动量信号时发生错误: {e}")
            signals = {"price_momentum": 0.0, "volume_momentum": 0.0, "macd_momentum": 0.0}

        return signals

    def _calculate_macd(
        self,
        prices: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> tuple:
        """计算MACD指标"""
        try:
            ema_fast = prices.ewm(span=fast).mean()
            ema_slow = prices.ewm(span=slow).mean()
            macd_line = ema_fast - ema_slow
            macd_signal = macd_line.ewm(span=signal).mean()

            return macd_line, macd_signal

        except Exception as e:
            logger.error(f"计算MACD时发生错误: {e}")
            return pd.Series(dtype=float), pd.Series(dtype=float)

    def _combine_signals(
        self,
        trend_signals: dict[str, float],
        momentum_signals: dict[str, float],
    ) -> dict[str, Any]:
        """组合信号生成最终决策"""
        try:
            # 计算趋势强度
            trend_strength = 0.0
            trend_count = 0

            for _, signal_value in trend_signals.items():
                trend_strength += signal_value
                trend_count += 1

            avg_trend = trend_strength / trend_count if trend_count > 0 else 0.0

            # 计算动量强度
            momentum_strength = 0.0
            momentum_count = 0

            for signal_name, signal_value in momentum_signals.items():
                if signal_name == "volume_momentum":
                    momentum_strength += signal_value * 0.3  # 成交量动量权重较低
                else:
                    momentum_strength += signal_value
                    momentum_count += 1

            avg_momentum = momentum_strength / momentum_count if momentum_count > 0 else 0.0

            # 组合信号 (趋势权重70%, 动量权重30%)
            combined_signal = avg_trend * 0.7 + avg_momentum * 0.3

            # 生成最终决策
            if combined_signal > 0.4:
                action = "buy"
                position = min(self.position_size * abs(combined_signal), self.position_size)
            elif combined_signal < -0.4:
                action = "sell"
                position = -min(self.position_size * abs(combined_signal), self.position_size)
            else:
                action = "hold"
                position = 0.0

            # 计算信心度
            confidence = min(abs(combined_signal), 1.0)

            return {
                "action": action,
                "position": position,
                "confidence": confidence,
                "trend_strength": avg_trend,
                "momentum_strength": avg_momentum,
                "combined_signal": combined_signal,
                "trend_signals": trend_signals,
                "momentum_signals": momentum_signals,
            }

        except Exception as e:
            logger.error(f"组合信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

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
            if str(manifest.get("trader_type") or "") != "trend":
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
        """读取趋势型训练产物提供的 shadow 学习建议（Phase 2.5 最小读取器）。"""
        _ = prediction
        out: dict[str, Any] = {}
        tech_snapshot = build_technical_feature_snapshot(ohlcv, portfolio_context=portfolio_context, trader_id="trend")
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
        if str(artifact.get("trader_type") or "") not in {"", "trend"}:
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

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.trend_window = self.config.get("trend_window", self.trend_window)
        self.momentum_threshold = self.config.get("momentum_threshold", self.momentum_threshold)
        self.position_size = self.config.get("position_size", self.position_size)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取策略状态"""
        return {
            "strategy_name": "TraderTrend",
            "config": self.config,
            "trend_window": self.trend_window,
            "momentum_threshold": self.momentum_threshold,
            "position_size": self.position_size,
        }


def create_trader_trend(config: dict[str, Any] | None = None) -> TraderTrend:
    """创建趋势交易者策略实例

    Args:
        config: 配置参数

    Returns:
        TraderTrend实例

    """
    return TraderTrend(config)


# 向后兼容性别名
TrendTrader = TraderTrend
