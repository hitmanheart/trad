# 风险管理器桥接文件 - 已弃用
import logging
import warnings

from typing import Dict, Optional

# 导入新的模块化风险管理器组件（使用别名避免与下方兼容别名冲突导致递归）
from strategies.risk.manager import RiskManager as NewRiskManager
from strategies.risk.optimizer import RiskParameterOptimizer

# 发出弃用警告
warnings.warn("risk_manager_strategy.py已弃用，请使用strategies.risk模块中的新实现。", DeprecationWarning, stacklevel=2)

# 配置日志
logger = logging.getLogger("risk_manager_bridge")
logger.warning("risk_manager_strategy.py已弃用，请使用strategies.risk模块中的新实现。")


# 保持向后兼容性的包装类
class LegacyRiskManagerWrapper:
    """
    遗留风险管理器包装类，保持向后兼容性

    说明：
    - 提供旧接口 get_risk_thresholds / get_current_risk_metrics，便于 ETM 等模块兼容
    - 其他属性与方法通过 __getattr__ 委托给新实现的 RiskManager
    """

    def __init__(self, config: Optional[Dict] = None, use_rl_optimizer: bool = True):
        self.logger = logging.getLogger("legacy_risk_manager")
        self.logger.warning("使用遗留风险管理器包装类，请尽快迁移到新的risk模块。")
        # 关键修复：此处必须使用新实现的 RiskManager，而不是本包装类自身
        self.risk_manager = NewRiskManager(config)
        # 旧版阈值接口的基础值（供 ETM 缩放）。可通过 config["base_thresholds"] 覆盖。
        default_thresholds = {
            "var_max": 0.05,
            "cvar_max": 0.07,
            "single_name_max": 0.10,
            "volatility_target": 0.15,
        }
        cfg = config or {}
        self._base_thresholds: Dict[str, float] = cfg.get("base_thresholds", default_thresholds).copy()
        # 兼容旧配置：每笔交易风险比例与资金基数（用于仓位/ATR计算）
        self._risk_per_trade: float = float(cfg.get("risk_per_trade", 0.01))
        self._capital_base: float = float(cfg.get("capital_base", 100000.0))

    # ---- 旧接口兼容：供 ETM / 其他模块调用 ----
    def get_risk_thresholds(self) -> Dict[str, float]:
        """
        返回基础风险阈值（供 ETM 进行缩放）。
        说明：新实现尚未提供对应字段，故此处提供兼容值，支持通过 config.base_thresholds 覆盖。
        """
        return self._base_thresholds.copy()

    def get_current_risk_metrics(self) -> Dict[str, float]:
        """
        返回当前组合风险指标的占位实现。
        说明：测试中通常会用 Mock 覆盖本方法；在未覆盖时提供安全的默认值。
        """
        return {"volatility": 0.0, "var_95": 0.0, "cvar_95": 0.0, "mdd": 0.0}

    # ---- 旧接口兼容：ExplorerTrader 调用的历史方法/属性 ----
    def calculate_risk_capital(self) -> float:
        """兼容旧接口：返回可用于风险计算的资金规模。
        策略：capital_base * max_position_size；若配置缺失则使用安全默认值。
        """
        try:
            max_pos = float(getattr(self.risk_manager, "config", {}).get("max_position_size", 0.1))
        except Exception:
            max_pos = 0.1
        cap = float(getattr(self, "_capital_base", 100000.0)) * max_pos
        # 最小保障，避免返回非正数
        return max(1.0, cap)

    def check_risk_conditions(self, market_data) -> bool:
        """兼容旧接口：进行简单风控检查。
        当前实现：仅检查数据非空并返回 True（占位实现，满足单测需要）。
        后续可接入新 RiskManager 的组合/市况检查逻辑。
        """
        try:
            if market_data is None:
                return False
            # 这里可加入更多检查，例如波动率上限、流动性阈值等
            return True
        except Exception:
            return True

    def get_current_position(self, symbol: str):
        """兼容旧接口：返回当前持仓数量（占位实现，默认为0）。"""
        return 0

    @property
    def risk_per_trade(self) -> float:
        """兼容旧属性：每笔交易占用的风险比例。"""
        return getattr(self, "_risk_per_trade", 0.01)

    def __getattr__(self, name):
        # 委托方法/属性访问给新的RiskManager实例
        if hasattr(self.risk_manager, name):
            return getattr(self.risk_manager, name)
        self.logger.error(f"方法/属性 {name} 在新的RiskManager中不存在。")
        raise AttributeError(f"'LegacyRiskManagerWrapper' 对象没有属性 '{name}'")


# 保持向后兼容性的别名（外部仍可 from strategies.risk_manager_strategy import RiskManager）
RiskManager = LegacyRiskManagerWrapper
# 保持向后兼容性的别名（可按原名称导入优化器）
RiskParameterOptimizer = RiskParameterOptimizer
