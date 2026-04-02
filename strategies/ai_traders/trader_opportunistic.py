"""OpportunisticTrader 轻量实现。

边界：
- 正式 runtime 职责只认 `generate_signals(...)` / `generate_learning_fields(...)`；
- 不再保留类内 `train / predict / evaluate / save_model / load_model` 历史训练壳。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from strategies.ai_traders.trader_runtime_support import (
    apply_buy_side_seat_state,
    attach_named_seat_state_features,
    build_learning_fields_output,
    build_runtime_status_summary,
    extract_named_seat_state,
    extract_symbol_from_ohlcv,
    resolve_learning_fields_candidate_cached,
)

logger = logging.getLogger(__name__)


class OpportunisticTrader:
    """轻量级机会型交易员实现，保证正式 runtime 信号契约可用。

    边界说明：
    - 当前正式职责只包括 `generate_signals(...)` 与 `generate_learning_fields(...)`；
    - 不再保留类内 `train / predict / evaluate / save_model / load_model` 历史训练壳，
      避免被误读成正式 scheduler / CLI 训练入口；
    - `training_entry_boundary / formal_training_entrypoint` 字段名保留旧命名，
      只为兼容既有状态摘要与测试留痕。
    """

    def __init__(self, config: dict[str, Any] | None = None, data_loader: Any | None = None, **kwargs: Any):
        cfg = config or {}
        self.config = cfg
        self.trader_id = cfg.get("trader_id", self.__class__.__name__)
        self.version = cfg.get("version", "1.0.0")
        self.model = None
        self.is_trained = False
        self.training_entry_boundary = "legacy_compatibility_only"
        self.formal_training_entrypoint = "zservices/training/rl_training_runtime.py"
        self.formal_runtime_surface = "signal_and_learning_fields_only"
        self.compatibility_role = "contract_runtime_only"
        self.legacy_training_shell_present = False
        self._data_loader = data_loader
        try:
            self.position_size = float(cfg.get("position_size", 0.1) or 0.1)
        except Exception:
            self.position_size = 0.1
        self.position_size = float(max(0.0, min(1.0, self.position_size)))

        # 契约期望的占位属性
        self.metadata = kwargs.get("metadata", {})
        self.model_version = kwargs.get("model_version", self.version)
        self.training_history = kwargs.get("training_history", [])
        self.risk_manager = kwargs.get("risk_manager")
        self.portfolio_manager = kwargs.get("portfolio_manager")
        self.performance_metrics: dict[str, Any] = {}

    # 数据加载器获取：训练域（strategies.ai_traders）禁止依赖 zinfra/config/trad_data 等基础设施。
    # 规则：必须通过构造参数注入 data_loader；本类不再进行“隐式回退导入”。
    @property
    def data_loader(self):
        if self._data_loader is None:
            raise ValueError(
                "OpportunisticTrader.data_loader 未注入：请在构造时传入 `data_loader=`，"
                "禁止在 trader 内部隐式回退到基础设施数据加载器。"
            )
        return self._data_loader

    def get_performance_metrics(self) -> dict[str, Any]:
        """返回当前性能指标快照（轻量级契约实现）。

        约束：不触发任何下载/持久化副作用，只返回内存中的 metrics。
        """
        try:
            return dict(self.performance_metrics)
        except Exception:
            return {}

    def log_performance(self, metrics: dict[str, Any] | None = None, **kwargs: Any) -> None:
        """记录/合并性能指标（轻量级契约实现）。

        约束：不依赖外部服务；只更新内存并输出 debug 级日志。
        """
        try:
            if isinstance(metrics, dict) and metrics:
                self.performance_metrics.update(metrics)
            if kwargs:
                self.performance_metrics.update({str(k): v for k, v in kwargs.items()})
        except Exception:
            return
        logger.debug("opportunistic_performance_updated", extra={"metrics": dict(self.performance_metrics)})

    def _infer_signal_direction(self, data: pd.DataFrame | None = None) -> int:
        df = data if data is not None else pd.DataFrame()
        if df.empty or "close" not in df.columns:
            return 0
        close_series = df["close"].astype(float)
        diff = float(close_series.diff().iloc[-1]) if len(close_series) > 1 else 0.0
        if diff > 0.0:
            return 1
        if diff < 0.0:
            return -1
        return 0

    def _extract_opportunistic_seat_state(self, portfolio_context: dict[str, Any] | None) -> dict[str, Any]:
        return extract_named_seat_state(portfolio_context, "opportunistic")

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

    # Production-facing signals (used by trading_plan_generation_service).
    # Keep it deterministic and long-only.
    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        portfolio_context = kwargs.get("portfolio_context") if isinstance(kwargs.get("portfolio_context"), dict) else {}
        a_raw = self._infer_signal_direction(ohlcv)
        try:
            a = int(a_raw)
        except Exception:
            a = 0

        try:
            pos_size = float(getattr(self, "position_size", 0.0) or 0.0)
        except Exception:
            pos_size = 0.0
        pos_size = float(max(0.0, min(1.0, pos_size)))

        current_symbol_position = portfolio_context.get("current_symbol_position") if isinstance(portfolio_context.get("current_symbol_position"), dict) else {}
        has_position = bool(float(current_symbol_position.get("shares_total") or 0.0) > 0.0) if isinstance(current_symbol_position, dict) else False
        if has_position and isinstance(ohlcv, pd.DataFrame) and not ohlcv.empty and "close" in ohlcv.columns:
            try:
                close = ohlcv["close"].astype(float)
                last_price = float(close.iloc[-1])
                prev_price = float(close.iloc[-2]) if len(close) > 1 else last_price
                short_ma = float(close.rolling(window=min(5, len(close))).mean().iloc[-1])
                lookback_price = float(close.iloc[-4]) if len(close) >= 4 else prev_price
                recent_return_3 = float((last_price - lookback_price) / lookback_price) if lookback_price > 0 else 0.0
                intraday_drop = float((last_price - prev_price) / prev_price) if prev_price > 0 else 0.0
                sellable_shares = float(current_symbol_position.get("sellable_shares") or 0.0)
                locked_shares_today = float(current_symbol_position.get("locked_shares_today") or 0.0)
                avg_cost = float(current_symbol_position.get("avg_cost") or 0.0)
                seat_state = self._extract_opportunistic_seat_state(portfolio_context)
                current_position_ratio = self._compute_current_symbol_position_ratio(
                    current_symbol_position=current_symbol_position,
                    seat_state=seat_state,
                    last_price=last_price,
                )
                weakening = bool(intraday_drop < 0.0 or last_price < short_ma)
                severe_exit = bool(recent_return_3 <= -0.06 or intraday_drop <= -0.03 or last_price < short_ma * 0.97)
                sell_conf = float(min(1.0, max(0.0, abs(min(0.0, intraday_drop)) * 8.0 + abs(min(0.0, recent_return_3)) * 4.0)))
                reduce_target = float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, pos_size)))
                if sellable_shares > 0.0 and weakening:
                    if not severe_exit and reduce_target > 0.0:
                        return attach_named_seat_state_features({
                            "action": "sell",
                            "position": float(reduce_target),
                            "confidence": float(max(0.30, sell_conf)),
                            "trader_intended_target_position": float(reduce_target),
                            "raw": a_raw,
                            "source": "opportunistic.generate_signals",
                            "current_symbol_position": dict(current_symbol_position),
                            "seat_state_applied": True,
                            "seat_action_mode": "held_reduce",
                            "reasoning": (
                                f"held_reduce_minimal(intraday_drop={intraday_drop:.4f},recent_return_3={recent_return_3:.4f},"
                                f"last_vs_ma5={(last_price - short_ma):.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f},"
                                f"current_position_ratio={current_position_ratio:.4f},reduce_target={reduce_target:.4f},avg_cost={avg_cost:.4f})"
                            ),
                        }, portfolio_context=portfolio_context, seat_id="opportunistic")
                    return attach_named_seat_state_features({
                        "action": "sell",
                        "position": 0.0,
                        "confidence": float(max(0.35, sell_conf)),
                        "trader_intended_target_position": 0.0,
                        "raw": a_raw,
                        "source": "opportunistic.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "seat_state_applied": True,
                        "seat_action_mode": "held_exit",
                        "reasoning": (
                            f"held_exit_minimal(intraday_drop={intraday_drop:.4f},recent_return_3={recent_return_3:.4f},"
                            f"last_vs_ma5={(last_price - short_ma):.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f},"
                            f"current_position_ratio={current_position_ratio:.4f},avg_cost={avg_cost:.4f})"
                        ),
                    }, portfolio_context=portfolio_context, seat_id="opportunistic")
                experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context.get("experiment_flags"), dict) else {}
                enable_held_add_experiment = bool(experiment_flags.get("opportunistic_held_add"))
                approved_buying_power = float(max(0.0, float((seat_state or {}).get("approved_buying_power") or 0.0))) if isinstance(seat_state, dict) else 0.0
                deployable_cash = float(max(0.0, float((seat_state or {}).get("deployable_cash") or 0.0))) if isinstance(seat_state, dict) else 0.0
                reserved_cash = float(max(0.0, float((seat_state or {}).get("reserved_cash") or 0.0))) if isinstance(seat_state, dict) else 0.0
                committed_capital = float(max(0.0, float((seat_state or {}).get("committed_capital") or 0.0))) if isinstance(seat_state, dict) else 0.0
                current_market_value = float(max(0.0, float(current_symbol_position.get("shares_total") or 0.0) * last_price)) if isinstance(current_symbol_position, dict) else 0.0
                total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
                max_additional_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital))) if total_seat_capital > 0.0 else 0.0
                desired_target = float(min(1.0, current_position_ratio + 0.03, current_position_ratio + max_additional_ratio))
                add_conf = float(min(1.0, max(0.0, recent_return_3 * 6.0 + max(0.0, intraday_drop) * 4.0 + 0.35)))
                if (
                    enable_held_add_experiment
                    and not weakening
                    and recent_return_3 >= 0.01
                    and intraday_drop >= -0.005
                    and last_price >= short_ma
                    and deployable_cash > 0.0
                    and approved_buying_power > 0.0
                    and desired_target > current_position_ratio + 0.005
                ):
                    return apply_buy_side_seat_state(
                        {
                            "action": "buy",
                            "position": float(desired_target),
                            "confidence": float(max(0.35, add_conf)),
                            "trader_intended_target_position": float(desired_target),
                            "raw": a_raw,
                            "source": "opportunistic.generate_signals",
                            "current_symbol_position": dict(current_symbol_position),
                            "last_price": float(last_price),
                            "reasoning": (
                                f"held_add_minimal(intraday_drop={intraday_drop:.4f},recent_return_3={recent_return_3:.4f},"
                                f"last_vs_ma5={(last_price - short_ma):.4f},current_position_ratio={current_position_ratio:.4f},"
                                f"desired_target={desired_target:.4f},approved_buying_power={approved_buying_power:.2f},"
                                f"deployable_cash={deployable_cash:.2f},experiment=opportunistic_held_add)"
                            ),
                        },
                        portfolio_context=portfolio_context,
                        seat_id="opportunistic",
                    )
                return attach_named_seat_state_features({
                    "action": "hold",
                    "position": 0.0,
                    "confidence": 0.5,
                    "trader_intended_target_position": float(current_position_ratio),
                    "raw": a_raw,
                    "source": "opportunistic.generate_signals",
                    "current_symbol_position": dict(current_symbol_position),
                    "seat_state_applied": True,
                    "seat_action_mode": "held_keep",
                    "reasoning": (
                        f"held_keep_minimal(intraday_drop={intraday_drop:.4f},recent_return_3={recent_return_3:.4f},"
                        f"last_vs_ma5={(last_price - short_ma):.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f})"
                    ),
                }, portfolio_context=portfolio_context, seat_id="opportunistic")
            except Exception:
                pass

        if a > 0:
            return apply_buy_side_seat_state(
                {
                    "action": "buy",
                    "position": float(pos_size),
                    "confidence": 0.5,
                    "raw": a_raw,
                    "source": "opportunistic.generate_signals",
                },
                portfolio_context=portfolio_context,
                seat_id="opportunistic",
            )
        # CN A-stock long-only: negative/zero -> hold (do not emit short/sell here).
        return {
            "action": "hold",
            "position": 0.0,
            "confidence": 0.5,
            "raw": a_raw,
            "source": "opportunistic.generate_signals",
        }

    def _extract_symbol_from_ohlcv(self, ohlcv: pd.DataFrame | None) -> str | None:
        return extract_symbol_from_ohlcv(ohlcv)

    def _resolve_learning_fields_candidate(self) -> dict[str, Any] | None:
        return resolve_learning_fields_candidate_cached(self, trader_type="opportunistic")

    def generate_learning_fields(self, ohlcv: pd.DataFrame, prediction: dict[str, Any] | None = None, portfolio_context: dict[str, Any] | None = None) -> dict[str, Any]:
        """读取 opportunistic 训练产物提供的 shadow 学习建议（Phase 2.5 最小读取器）。

        说明：
        - 正式 learning-fields 证据只认 `rl_training_runtime.py` 落盘的 shadow artifact；
        - 这里是生产 runtime 的只读消费口，不是训练入口。
        """
        _ = prediction
        cand = self._resolve_learning_fields_candidate()
        return build_learning_fields_output(
            trader_type="opportunistic",
            ohlcv=ohlcv,
            portfolio_context=portfolio_context,
            candidate=cand,
        )

    def get_status(self) -> dict[str, Any]:
        return build_runtime_status_summary(
            strategy_name="OpportunisticTrader",
            trader_id=self.trader_id,
            version=self.version,
            is_trained=bool(self.is_trained),
            training_entry_boundary=str(self.training_entry_boundary),
            formal_training_entrypoint=str(self.formal_training_entrypoint),
            extras={
                "position_size": float(self.position_size),
                "formal_runtime_surface": str(self.formal_runtime_surface),
                "compatibility_role": str(self.compatibility_role),
                "legacy_training_shell_present": bool(self.legacy_training_shell_present),
                "legacy_prediction_shell_present": bool(getattr(self, "legacy_prediction_shell_present", False)),
                "legacy_prediction_entrypoint": str(getattr(self, "legacy_prediction_entrypoint", "none")),
            },
        )


__all__ = ["OpportunisticTrader"]

