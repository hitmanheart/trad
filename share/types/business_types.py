"""Business Types Module

业务高层枚举定义。

当前正式口径（2026-04-10）：
- 本文件只保留仍被正式代码直接消费的高层业务枚举；
- 其余历史泛枚举已退役，避免与更明确的领域类型文件继续脑裂；
- 后续新增类型不要继续堆到本文件，应优先进入更细分的正式子模块。
"""

from enum import Enum

# 导出列表
__all__ = [
    # 策略相关
    "StrategyStatus",
    "StrategyType",
    # 交易相关
    "TraderType",
]


# ===== 策略相关枚举 =====
class StrategyStatus(Enum):
    """策略状态枚举 - 统一版本，合并所有状态"""

    PENDING = "pending"  # 待审核
    REGISTERED = "registered"  # 已注册
    READY = "ready"  # 准备就绪
    RUNNING = "running"  # 运行中
    ACTIVE = "active"  # 活跃中
    PAUSED = "paused"  # 暂停
    SUSPENDED = "suspended"  # 暂停使用
    RETIRED = "retired"  # 已退役
    FAILED = "failed"  # 错误失败
    UNKNOWN = "unknown"  # 未知状态


class StrategyType(Enum):
    """策略类型枚举 - 统一版本"""

    MANUAL = "manual"  # 人工策略
    GENERATED = "generated"  # 自动生成
    HYBRID = "hybrid"  # 混合策略
    EXPERIMENTAL = "experimental"  # 实验性策略


# ===== 交易相关枚举 =====
class TraderType(Enum):
    """交易员类型枚举"""

    STABLE = "stable"  # 稳健型交易员
    TREND = "trend"  # 趋势型交易员
    OPPORTUNISTIC = "opportunistic"  # 机会型交易员
    EXPLORER = "explorer"  # 探索型交易员
    RL = "rl"  # 强化学习型（性能/演示用）

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_string(cls, value: str) -> "TraderType":
        """从字符串创建TraderType实例"""
        for trader_type in cls:
            if trader_type.value == value.lower():
                return trader_type
        raise ValueError(f"Unknown trader type: {value}")
