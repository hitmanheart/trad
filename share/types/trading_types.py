"""交易操作类型定义模块

提供统一的交易操作类型枚举,用于描述不同的交易动作。
这些操作类型被用于交易计划生成、持仓管理等场景。

@author: Claude Code
@date: 2025-10-18
"""

from __future__ import annotations

from enum import Enum


class TradingActionType(Enum):
    """交易操作类型枚举

    定义了系统支持的所有交易操作类型,从简单的买卖到复杂的仓位管理操作。

    使用场景:
    - Planner生成交易计划时指定操作类型
    - WEB界面显示操作建议
    - OpponentAnalyzer的仓位管理建议

    示例:
        >>> action = TradingActionType.from_position_change(current=0.1, target=0.2)
        >>> print(action)  # TradingActionType.ADD

        >>> action = TradingActionType.from_position_change(current=0.2, target=0.0)
        >>> print(action)  # TradingActionType.CLEAR
    """

    # 卖出类操作
    CLEAR = "clear"
    """清仓: 全部卖出当前持仓

    使用场景:
    - 主力出货中后期,风险极高
    - 触发止损条件
    - 策略信号转为强烈看空

    示例: target_position = 0, current_position > 0
    """

    REDUCE = "reduce"
    """减仓: 部分卖出,降低持仓比例

    使用场景:
    - 拉升后期,获利了结
    - 风险提升,降低暴露
    - 再平衡需要降低权重

    示例: target_position < current_position, target_position > 0
    """

    # 买入类操作
    NEW = "new"
    """新建仓: 建立新的持仓

    使用场景:
    - 发现新的投资机会
    - 主力吸筹后期,即将拉升
    - 股票池新增优质标的

    示例: current_position = 0, target_position > 0
    """

    ADD = "add"
    """增仓: 增加现有持仓

    使用场景:
    - 信号增强,加大投入
    - 主力洗盘结束,准备拉升
    - 突破关键阻力位

    示例: target_position > current_position, current_position > 0
    """

    # 特殊操作
    SWAP = "swap"
    """换仓: 卖出A股票同时买入B股票

    使用场景:
    - 板块轮动
    - 风险收益比优化
    - 策略切换

    注意: 此操作需要同时指定卖出和买入标的
    """

    # 持有类操作
    HOLD = "hold"
    """持有: 维持当前仓位不变

    使用场景:
    - 无明确信号
    - 当前仓位合理
    - 等待下一步信号确认

    示例: target_position = current_position
    """

    WATCH = "watch"
    """观望: 关注但不操作

    使用场景:
    - 信号模糊,需要观察
    - 市场环境不明朗
    - 标的在候选池但暂不买入

    区别于HOLD: WATCH是没有持仓但关注,HOLD是有持仓且维持
    """

    @classmethod
    def from_position_change(
        cls, current: float, target: float, threshold: float = 1e-6
    ) -> TradingActionType:
        """根据仓位变化推断操作类型

        通过比较当前仓位和目标仓位,自动推断应该执行的操作类型。

        参数:
            current: 当前仓位比例 [0, 1]
            target: 目标仓位比例 [0, 1]
            threshold: 判断相等的阈值,默认1e-6

        返回:
            TradingActionType: 推断的操作类型

        推断规则:
            - target ≈ 0 and current > 0 -> CLEAR (清仓)
            - target < current and current > 0 -> REDUCE (减仓)
            - target > current and current > 0 -> ADD (增仓)
            - target > 0 and current ≈ 0 -> NEW (新建仓)
            - target ≈ current -> HOLD (持有)

        示例:
            >>> TradingActionType.from_position_change(0.2, 0.0)
            TradingActionType.CLEAR

            >>> TradingActionType.from_position_change(0.2, 0.1)
            TradingActionType.REDUCE

            >>> TradingActionType.from_position_change(0.1, 0.2)
            TradingActionType.ADD

            >>> TradingActionType.from_position_change(0.0, 0.1)
            TradingActionType.NEW

            >>> TradingActionType.from_position_change(0.1, 0.1)
            TradingActionType.HOLD
        """
        # 归一化输入,确保在[0, 1]范围
        current = max(0.0, min(1.0, current))
        target = max(0.0, min(1.0, target))

        # 辅助函数: 判断是否接近零
        def is_zero(value: float) -> bool:
            return abs(value) < threshold

        # 辅助函数: 判断是否相等
        def is_equal(a: float, b: float) -> bool:
            return abs(a - b) < threshold

        # 规则1: 清仓 - 目标仓位为0且当前有持仓
        if is_zero(target) and current > threshold:
            return cls.CLEAR

        # 规则2: 减仓 - 目标仓位 < 当前仓位,且都大于0
        if target < current - threshold and current > threshold:
            return cls.REDUCE

        # 规则3: 增仓 - 目标仓位 > 当前仓位,且都大于0
        if target > current + threshold and current > threshold:
            return cls.ADD

        # 规则4: 新建仓 - 当前无持仓,目标有持仓
        if is_zero(current) and target > threshold:
            return cls.NEW

        # 规则5: 持有 - 目标仓位 ≈ 当前仓位
        if is_equal(current, target):
            return cls.HOLD

        # 默认: 持有 (理论上不应该到达这里,除非输入异常)
        return cls.HOLD

    def get_description(self) -> str:
        """获取操作类型的中文描述

        返回:
            str: 操作类型的详细中文描述

        示例:
            >>> TradingActionType.CLEAR.get_description()
            "清仓 - 全部卖出当前持仓"
        """
        descriptions = {
            self.CLEAR: "清仓 - 全部卖出当前持仓",
            self.REDUCE: "减仓 - 部分卖出,降低持仓比例",
            self.NEW: "新建仓 - 建立新的持仓",
            self.ADD: "增仓 - 增加现有持仓",
            self.SWAP: "换仓 - 卖出A股票同时买入B股票",
            self.HOLD: "持有 - 维持当前仓位不变",
            self.WATCH: "观望 - 关注但不操作",
        }
        return descriptions.get(self, "未知操作")

    def is_buy_action(self) -> bool:
        """判断是否为买入类操作

        返回:
            bool: True表示买入类操作(NEW, ADD)
        """
        return self in (self.NEW, self.ADD)

    def is_sell_action(self) -> bool:
        """判断是否为卖出类操作

        返回:
            bool: True表示卖出类操作(CLEAR, REDUCE)
        """
        return self in (self.CLEAR, self.REDUCE)

    def is_no_action(self) -> bool:
        """判断是否为无操作类型

        返回:
            bool: True表示无操作(HOLD, WATCH)
        """
        return self in (self.HOLD, self.WATCH)


# 导出
__all__ = ["TradingActionType"]
