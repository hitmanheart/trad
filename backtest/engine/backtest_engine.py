"""
文件路径: backtest/engine/backtest_engine.py
文件名: backtest_engine.py
主要功能/职责: BacktestEngine 兼容入口（唯一真实回测实现委托给 RealDailyBacktestEngine，T+1 开盘成交，强防 lookahead）。

说明:
- 本模块保留 `BacktestEngine` 这个历史类名以避免大面积断链；但不再维护旧的事件驱动回测实现。
- 若调用方缺少必要参数（symbol/start_date/end_date 等），会 fail-fast 报错，禁止返回“看起来像真的”模拟结果。
"""

from __future__ import annotations

from typing import Any

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType


def _coerce_eval_config(obj: Any) -> EvaluationConfig:
    """尽力把 legacy dict/config 适配成 EvaluationConfig。

    约束：不做任何“默认填充假数据”。缺关键字段会在引擎侧 fail-fast。
    """
    if isinstance(obj, EvaluationConfig):
        return obj

    if isinstance(obj, EvaluationRequest):
        return obj.config

    if not isinstance(obj, dict):
        raise TypeError("BacktestEngine expects EvaluationRequest/EvaluationConfig/dict")

    raw: dict[str, Any] = dict(obj)
    backtest_cfg = raw.get("backtest") if isinstance(raw.get("backtest"), dict) else {}

    def pick(key: str, default: Any = None) -> Any:
        if key in raw:
            return raw.get(key)
        if isinstance(backtest_cfg, dict) and key in backtest_cfg:
            return backtest_cfg.get(key)
        return default

    # 若 legacy dict 未提供成本/初始资金，使用契约默认值（避免“成本=0”的静默漂移）。
    default_initial = float(EvaluationConfig.__dataclass_fields__["initial_capital"].default)  # type: ignore[attr-defined]
    default_commission = float(EvaluationConfig.__dataclass_fields__["commission"].default)  # type: ignore[attr-defined]
    default_slippage = float(EvaluationConfig.__dataclass_fields__["slippage"].default)  # type: ignore[attr-defined]

    raw_initial = pick("initial_capital", None)
    # 清零：仅支持 canonical 键（commission/slippage）。旧键已移除，避免长期向后兼容债务。
    raw_commission = pick("commission", None)
    raw_slippage = pick("slippage", None)

    try:
        initial_capital = float(raw_initial) if raw_initial is not None else default_initial
    except Exception:
        initial_capital = default_initial

    try:
        commission = float(raw_commission) if raw_commission is not None else default_commission
    except Exception:
        commission = default_commission

    try:
        slippage = float(raw_slippage) if raw_slippage is not None else default_slippage
    except Exception:
        slippage = default_slippage

    return EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=pick("symbol", None),
        start_date=pick("start_date", None),
        end_date=pick("end_date", None),
        initial_capital=initial_capital,
        commission=commission,
        slippage=slippage,
        strategy_config=dict(pick("strategy_config", {}) or {}),
        evaluator_specific_config=dict(pick("evaluator_specific_config", {}) or {}),
        metadata=dict(pick("metadata", {}) or {}),
    )


class BacktestEngine:
    """兼容入口：统一委托给 RealDailyBacktestEngine。"""

    def __init__(self, config_manager: Any | None = None, config: Any | None = None):
        if config_manager is not None and callable(getattr(config_manager, "get_config", None)):
            self._legacy_config = config_manager.get_config()
        else:
            self._legacy_config = config if config is not None else {}

        # 兼容旧调用方：部分代码会读取 backtest_engine.config
        self.config = self._legacy_config

        self._engine = RealDailyBacktestEngine()

    def run_backtest(
        self,
        request_or_config: EvaluationRequest | EvaluationConfig | dict[str, Any],
        *,
        strategy_instance: Any | None = None,
        market_data: Any | None = None,
    ) -> dict[str, Any]:
        cfg_obj: Any = request_or_config if request_or_config is not None else self._legacy_config
        cfg = _coerce_eval_config(cfg_obj)
        return self._engine.run_backtest(cfg, strategy_instance=strategy_instance, market_data=market_data)


__all__ = ["BacktestEngine"]
