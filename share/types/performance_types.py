#!/usr/bin/env python3
"""性能监控类型定义

定义性能监控、健康检查、服务状态、错误处理等相关的枚举类型
"""

from enum import Enum


class HealthCheckStrategy(Enum):
    """健康检查策略"""

    BASIC = "basic"  # 基础检查：服务可用性
    DETAILED = "detailed"  # 详细检查：包含指标
    COMPREHENSIVE = "comprehensive"  # 全面检查：包含依赖关系


class RecoveryAction(Enum):
    """恢复动作类型"""

    NONE = "none"  # 不执行恢复动作
    RESTART = "restart"  # 重启服务
    RESET = "reset"  # 重置服务状态
    CUSTOM = "custom"  # 自定义恢复动作


class ServiceState(Enum):
    """服务状态"""

    STOPPED = "stopped"      # 已停止
    STARTING = "starting"    # 启动中
    RUNNING = "running"      # 运行中
    STOPPING = "stopping"    # 停止中
    FAILED = "failed"        # 失败
    UNKNOWN = "unknown"      # 未知状态


class EvaluationMetric(Enum):
    """评估指标枚举"""

    ACCURACY = "accuracy"
    PRECISION = "precision"
    RECALL = "recall"
    F1_SCORE = "f1_score"
    ROC_AUC = "roc_auc"
    SHARPE_RATIO = "sharpe_ratio"
    MAX_DRAWDOWN = "max_drawdown"
    TOTAL_RETURN = "total_return"
    WIN_RATE = "win_rate"
    PROFIT_FACTOR = "profit_factor"


class ErrorSeverity(Enum):
    """错误严重程度"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ErrorCategory(Enum):
    """错误分类"""

    SYSTEM = "SYSTEM"
    BUSINESS = "BUSINESS"
    VALIDATION = "VALIDATION"
    AUTHENTICATION = "AUTHENTICATION"
    AUTHORIZATION = "AUTHORIZATION"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMIT = "RATE_LIMIT"
    NETWORK = "NETWORK"
    DATA = "DATA"
    MISSING_FILES = "MISSING_FILES"
    FILE_CORRUPTION = "FILE_CORRUPTION"
    PERMISSION_ERROR = "PERMISSION_ERROR"
    ENCODING_ERROR = "ENCODING_ERROR"
    UNKNOWN = "UNKNOWN"


# 错误分类映射
ERROR_CATEGORY_MAPPING: dict[str, ErrorCategory] = {
    "SystemError": ErrorCategory.SYSTEM,
    "RuntimeError": ErrorCategory.SYSTEM,
    "MemoryError": ErrorCategory.SYSTEM,
    "OSError": ErrorCategory.SYSTEM,

    # 数据相关错误
    "ValueError": ErrorCategory.DATA,
    "TypeError": ErrorCategory.DATA,
    "KeyError": ErrorCategory.DATA,
    "IndexError": ErrorCategory.DATA,

    # 网络相关错误
    "ConnectionError": ErrorCategory.NETWORK,
    "TimeoutError": ErrorCategory.NETWORK,
    "URLError": ErrorCategory.NETWORK,

    # 文件相关错误
    "FileNotFoundError": ErrorCategory.MISSING_FILES,
    "PermissionError": ErrorCategory.PERMISSION_ERROR,
    "IsADirectoryError": ErrorCategory.FILE_CORRUPTION,

    # 业务逻辑错误
    "ValidationError": ErrorCategory.VALIDATION,
    "BusinessError": ErrorCategory.BUSINESS,
}

# 错误严重程度映射
ERROR_SEVERITY_MAPPING: dict[str, ErrorSeverity] = {
    # 严重错误
    "SystemError": ErrorSeverity.CRITICAL,
    "MemoryError": ErrorSeverity.CRITICAL,
    "KeyboardInterrupt": ErrorSeverity.CRITICAL,

    # 高级错误
    "ConnectionError": ErrorSeverity.HIGH,
    "TimeoutError": ErrorSeverity.HIGH,
    "PermissionError": ErrorSeverity.HIGH,

    # 中级错误
    "ValueError": ErrorSeverity.MEDIUM,
    "TypeError": ErrorSeverity.MEDIUM,
    "FileNotFoundError": ErrorSeverity.MEDIUM,

    # 低级错误
    "KeyError": ErrorSeverity.LOW,
    "IndexError": ErrorSeverity.LOW,
    "AttributeError": ErrorSeverity.LOW,
}


def get_error_category(error: Exception) -> ErrorCategory:
    """根据异常类型获取错误分类

    Args:
        error: 异常对象

    Returns:
        ErrorCategory: 错误分类
    """
    error_type = type(error).__name__
    return ERROR_CATEGORY_MAPPING.get(error_type, ErrorCategory.UNKNOWN)


def get_error_severity(error: Exception) -> ErrorSeverity:
    """根据异常类型获取错误严重程度

    Args:
        error: 异常对象

    Returns:
        ErrorSeverity: 错误严重程度
    """
    error_type = type(error).__name__
    return ERROR_SEVERITY_MAPPING.get(error_type, ErrorSeverity.MEDIUM)


__all__ = [
    "HealthCheckStrategy",
    "RecoveryAction",
    "ServiceState",
    "EvaluationMetric",
    "ErrorSeverity",
    "ErrorCategory",
    "ERROR_CATEGORY_MAPPING",
    "ERROR_SEVERITY_MAPPING",
    "get_error_category",
    "get_error_severity",
]
