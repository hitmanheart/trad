#!/usr/bin/env python3
"""
核心枚举定义模块
定义项目中使用的各种枚举类型
"""

from enum import Enum


class TraderType(Enum):
    """交易员类型枚举"""
    STABLE = "stable"  # 稳健型交易员
    TREND = "trend"    # 趋势型交易员
    OPPORTUNISTIC = "opportunistic"  # 机会型交易员
    EXPLORER = "explorer"  # 探索型交易员

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_string(cls, value: str) -> 'TraderType':
        """从字符串创建TraderType实例"""
        for trader_type in cls:
            if trader_type.value == value.lower():
                return trader_type
        raise ValueError(f"Unknown trader type: {value}")
