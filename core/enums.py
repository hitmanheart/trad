#!/usr/bin/env python3
"""
核心枚举定义模块
定义项目中使用的各种枚举类型
"""

from enum import Enum


class HealthStatus:
    """健康状态类"""

    def __init__(self, healthy: bool = True, message: str = "", details: dict = None):
        """初始化健康状态

        Args:
            healthy: 是否健康
            message: 状态消息
            details: 详细信息
        """
        self.healthy = healthy
        self.message = message
        self.details = details or {}

    @property
    def is_healthy(self) -> bool:
        """是否健康"""
        return self.healthy

    def __str__(self) -> str:
        status = "健康" if self.healthy else "异常"
        if self.message:
            return f"{status}: {self.message}"
        return status

    def __repr__(self) -> str:
        # 修复行过长问题
        details = self.details
        return (
            f"HealthStatus(healthy={self.healthy}, message='{self.message}', " f"details={details})"
        )

    # 预定义的常用状态
    @classmethod
    def healthy(cls, message: str = "正常") -> "HealthStatus":
        """创建健康状态"""
        return cls(healthy=True, message=message)

    @classmethod
    def error(cls, message: str = "错误", details: dict = None) -> "HealthStatus":
        """创建错误状态"""
        return cls(healthy=False, message=message, details=details)

    # 兼容性常量
    HEALTHY = None  # 将在模块加载后设置
    ERROR = None  # 将在模块加载后设置


# 设置兼容性常量
HealthStatus.HEALTHY = HealthStatus.healthy()
HealthStatus.ERROR = HealthStatus.error()


class TraderType(Enum):
    """交易员类型枚举"""

    STABLE = "stable"  # 稳健型交易员
    TREND = "trend"  # 趋势型交易员
    OPPORTUNISTIC = "opportunistic"  # 机会型交易员
    EXPLORER = "explorer"  # 探索型交易员

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_string(cls, value: str) -> "TraderType":
        """从字符串创建TraderType实例"""
        for trader_type in cls:
            if trader_type.value == value.lower():
                return trader_type
        raise ValueError(f"Unknown trader type: {value}")
