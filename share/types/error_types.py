"""错误类型定义模块

统一管理错误严重程度、错误分类等相关的枚举类型。
"""

from enum import Enum


class ErrorSeverity(Enum):
    """错误严重程度枚举

    定义系统中错误的严重程度级别。
    """

    CRITICAL = "critical"  # 关键错误，核心业务受影响
    HIGH = "high"          # 高级错误，功能受影响
    MEDIUM = "medium"      # 中级错误，功能受影响较小
    LOW = "low"            # 低级错误，操作影响较小
    INFO = "info"          # 信息级别，一般提示


class ErrorCategory(Enum):
    """错误分类枚举

    定义系统中错误的分类类型。
    """

    # 原有分类（保持向后兼容）
    SYSTEM = "SYSTEM"                    # 系统错误 (5xx)
    BUSINESS = "BUSINESS"                # 业务错误 (4xx)
    VALIDATION = "VALIDATION"            # 验证错误 (400)
    AUTHENTICATION = "AUTHENTICATION"    # 认证错误 (401)
    AUTHORIZATION = "AUTHORIZATION"      # 授权错误 (403)
    NOT_FOUND = "NOT_FOUND"             # 资源不存在 (404)
    CONFLICT = "CONFLICT"               # 冲突错误 (409)
    RATE_LIMIT = "RATE_LIMIT"           # 限流错误 (429)

    # 扩展分类（支持测试期望的分类）
    DATA = "DATA"                       # 数据错误
    NETWORK = "NETWORK"                 # 网络错误
    MISSING_FILES = "MISSING_FILES"     # 文件缺失
    FILE_CORRUPTION = "FILE_CORRUPTION" # 文件损坏
    ENCODING_ERROR = "ENCODING_ERROR"   # 编码错误
    PERMISSION_ERROR = "PERMISSION_ERROR" # 权限错误
    SYSTEM_ERROR = "SYSTEM_ERROR"       # 系统级错误
    OTHER = "OTHER"                     # 其他错误
    UNKNOWN = "UNKNOWN"                 # 未知错误


# 错误类型到分类的映射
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

# 错误类型到严重程度的映射
ERROR_SEVERITY_MAPPING: dict[str, ErrorSeverity] = {
    # 关键错误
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
        error: 异常实例

    Returns:
        ErrorCategory: 错误分类
    """
    error_type = type(error).__name__
    return ERROR_CATEGORY_MAPPING.get(error_type, ErrorCategory.UNKNOWN)


def get_error_severity(error: Exception) -> ErrorSeverity:
    """根据异常类型获取错误严重程度

    Args:
        error: 异常实例

    Returns:
        ErrorSeverity: 错误严重程度
    """
    error_type = type(error).__name__
    return ERROR_SEVERITY_MAPPING.get(error_type, ErrorSeverity.MEDIUM)


# 导出列表
__all__ = [
    "ErrorSeverity",
    "ErrorCategory",
    "ERROR_CATEGORY_MAPPING",
    "ERROR_SEVERITY_MAPPING",
    "get_error_category",
    "get_error_severity",
]
