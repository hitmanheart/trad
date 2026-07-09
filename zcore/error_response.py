"""统一错误响应格式和错误码管理

提供标准化的错误响应格式, 支持:
1. 统一的错误码体系
2. 标准化的错误响应结构
3. trace_id 传递机制
4. 多语言错误消息支持
"""

import json
from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import ClassVar

from zcore.utils.trace_utils import generate_trace_id

JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _int_or_default(value: object, default: int) -> int:
    try:
        return int(value) if isinstance(value, str | int | float) else default
    except (TypeError, ValueError, OverflowError):
        return default


class ErrorSeverity(Enum):
    """错误严重程度枚举"""

    CRITICAL = "critical"  # 关键错误，核心业务受影响
    HIGH = "high"  # 高级错误，功能受影响
    MEDIUM = "medium"  # 中级错误，功能受影响较小
    LOW = "low"  # 低级错误，操作影响较小
    INFO = "info"  # 信息级别，一般提示


class ErrorCategory(Enum):
    """错误分类"""

    # 原有分类（保持向后兼容）
    SYSTEM = "SYSTEM"  # 系统错误 (5xx)
    BUSINESS = "BUSINESS"  # 业务错误 (4xx)
    VALIDATION = "VALIDATION"  # 验证错误 (400)
    AUTHENTICATION = "AUTHENTICATION"  # 认证错误 (401)
    AUTHORIZATION = "AUTHORIZATION"  # 授权错误 (403)
    NOT_FOUND = "NOT_FOUND"  # 资源不存在 (404)
    CONFLICT = "CONFLICT"  # 冲突错误 (409)
    RATE_LIMIT = "RATE_LIMIT"  # 限流错误 (429)

    # 扩展分类（支持测试期望的分类）
    DATA = "DATA"  # 数据错误
    NETWORK = "NETWORK"  # 网络错误
    FILE_CORRUPTION = "FILE_CORRUPTION"  # 文件损坏
    MISSING_FILES = "MISSING_FILES"  # 文件缺失
    DATA_FORMAT_ERROR = "DATA_FORMAT_ERROR"  # 数据格式错误
    ENCODING_ERROR = "ENCODING_ERROR"  # 编码错误
    PERMISSION_ERROR = "PERMISSION_ERROR"  # 权限错误
    PARSING_ERROR = "PARSING_ERROR"  # 解析错误
    UNKNOWN = "UNKNOWN"  # 未知错误
    OTHER = "OTHER"  # 其他错误


class ErrorCode:
    """统一错误码定义

    错误码格式: CATEGORY_MODULE_SPECIFIC
    - CATEGORY: 错误分类（SYS/BIZ/VAL等）
    - MODULE: 模块名称（DATA/CACHE/API等）
    - SPECIFIC: 具体错误（001/002等）
    """

    def __init__(self, category: ErrorCategory, code: str, message: str) -> None:
        self.category = category
        self.code = code
        self.message = message

    # 系统错误 (5xx)
    SYSTEM_INTERNAL_ERROR: ClassVar["ErrorCode"]
    SYS_CONFIG_001: ClassVar["ErrorCode"]
    SYS_DB_001: ClassVar["ErrorCode"]
    SYS_CACHE_001: ClassVar["ErrorCode"]
    SYS_API_001: ClassVar["ErrorCode"]

    # 业务错误 (4xx)
    BIZ_DATA_001: ClassVar["ErrorCode"]
    BIZ_DATA_002: ClassVar["ErrorCode"]
    BIZ_STRATEGY_001: ClassVar["ErrorCode"]
    BIZ_TRADER_001: ClassVar["ErrorCode"]
    BIZ_FUNDS_001: ClassVar["ErrorCode"]

    # 验证错误 (400)
    VALIDATION_INVALID_PARAM: ClassVar["ErrorCode"]
    VAL_FORMAT_001: ClassVar["ErrorCode"]
    VAL_RANGE_001: ClassVar["ErrorCode"]

    # 数据相关错误
    DATA_FETCH_FAILED: ClassVar["ErrorCode"]
    DATA_NOT_FOUND: ClassVar["ErrorCode"]
    DATA_INVALID_FORMAT: ClassVar["ErrorCode"]
    DATA_PROCESSING_FAILED: ClassVar["ErrorCode"]


# 初始化错误码实例
ErrorCode.SYSTEM_INTERNAL_ERROR = ErrorCode(ErrorCategory.SYSTEM, "SYSTEM_001", "系统内部错误")
ErrorCode.SYS_CONFIG_001 = ErrorCode(ErrorCategory.SYSTEM, "SYS_CONFIG_001", "配置错误")
ErrorCode.SYS_DB_001 = ErrorCode(ErrorCategory.SYSTEM, "SYS_DB_001", "数据库连接错误")
ErrorCode.SYS_CACHE_001 = ErrorCode(ErrorCategory.SYSTEM, "SYS_CACHE_001", "缓存服务错误")
ErrorCode.SYS_API_001 = ErrorCode(ErrorCategory.SYSTEM, "SYS_API_001", "外部API调用失败")

ErrorCode.BIZ_DATA_001 = ErrorCode(ErrorCategory.BUSINESS, "BIZ_DATA_001", "数据不存在")
ErrorCode.BIZ_DATA_002 = ErrorCode(ErrorCategory.BUSINESS, "BIZ_DATA_002", "数据格式错误")
ErrorCode.BIZ_STRATEGY_001 = ErrorCode(ErrorCategory.BUSINESS, "BIZ_STRATEGY_001", "策略执行失败")
ErrorCode.BIZ_TRADER_001 = ErrorCode(ErrorCategory.BUSINESS, "BIZ_TRADER_001", "交易员状态错误")
ErrorCode.BIZ_FUNDS_001 = ErrorCode(ErrorCategory.BUSINESS, "BIZ_FUNDS_001", "资金不足")

ErrorCode.VALIDATION_INVALID_PARAM = ErrorCode(
    ErrorCategory.VALIDATION,
    "VALIDATION_001",
    "参数验证失败",
)
ErrorCode.VAL_FORMAT_001 = ErrorCode(ErrorCategory.VALIDATION, "VAL_FORMAT_001", "格式验证失败")
ErrorCode.VAL_RANGE_001 = ErrorCode(ErrorCategory.VALIDATION, "VAL_RANGE_001", "范围验证失败")

ErrorCode.DATA_FETCH_FAILED = ErrorCode(ErrorCategory.SYSTEM, "DATA_001", "数据获取失败")
ErrorCode.DATA_NOT_FOUND = ErrorCode(ErrorCategory.NOT_FOUND, "DATA_002", "数据未找到")
ErrorCode.DATA_INVALID_FORMAT = ErrorCode(ErrorCategory.VALIDATION, "DATA_003", "数据格式无效")
ErrorCode.DATA_PROCESSING_FAILED = ErrorCode(ErrorCategory.BUSINESS, "DATA_004", "数据处理失败")


class ErrorResponse:
    """统一错误响应格式"""

    def __init__(
        self,
        error_code: str,
        message: str,
        category: ErrorCategory = ErrorCategory.SYSTEM,
        details: Mapping[str, object] | None = None,
        trace_id: str | None = None,
        timestamp: str | None = None,
    ) -> None:
        self.success = False  # 错误响应总是失败的
        self.error_code = error_code
        self.message = message
        self.category = category
        self.details: JsonDict = dict(details or {})
        self.trace_id = trace_id or generate_trace_id()
        self.timestamp = timestamp or datetime.now().isoformat()

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "error": {
                "code": self.error_code,
                "message": self.message,
                "category": self.category.value,
                "details": self.details,
                "trace_id": self.trace_id,
                "timestamp": self.timestamp,
            },
        }

    def to_json(self) -> str:
        """转换为JSON字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def __str__(self) -> str:
        return f"[{self.error_code}] {self.message} (trace_id: {self.trace_id})"


class ErrorResponseBuilder:
    """错误响应构建器"""

    @staticmethod
    def system_error(
        error_code: str | None = None,
        message: str = "系统内部错误",
        details: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> ErrorResponse:
        """构建系统错误响应"""
        return ErrorResponse(
            error_code=error_code or ErrorCode.SYSTEM_INTERNAL_ERROR.code,
            message=message,
            category=ErrorCategory.SYSTEM,
            details=details,
            trace_id=trace_id,
        )

    @staticmethod
    def business_error(
        error_code: str,
        message: str,
        details: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> ErrorResponse:
        """构建业务错误响应"""
        return ErrorResponse(
            error_code=error_code,
            message=message,
            category=ErrorCategory.BUSINESS,
            details=details,
            trace_id=trace_id,
        )

    @staticmethod
    def validation_error(
        error_code: str | None = None,
        message: str = "参数验证失败",
        details: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> ErrorResponse:
        """构建验证错误响应"""
        return ErrorResponse(
            error_code=error_code or ErrorCode.VALIDATION_INVALID_PARAM.code,
            message=message,
            category=ErrorCategory.VALIDATION,
            details=details,
            trace_id=trace_id,
        )

    @staticmethod
    def from_exception(
        exception: Exception,
        error_code: str | None = None,
        trace_id: str | None = None,
        additional_details: Mapping[str, object] | None = None,
    ) -> ErrorResponse:
        """从异常对象构建错误响应"""
        from share.exceptions import TradingSystemError

        details: JsonDict = dict(additional_details or {})

        if isinstance(exception, TradingSystemError):
            # 使用异常对象的信息
            error_dict = exception.to_dict()
            details.update(_json_dict(error_dict.get("details")))

            # 根据错误码确定分类
            http_code = _int_or_default(error_dict.get("error_code"), 500)
            if http_code >= 500:
                category = ErrorCategory.SYSTEM
                default_code = ErrorCode.SYSTEM_INTERNAL_ERROR
            elif http_code == 400:
                category = ErrorCategory.VALIDATION
                default_code = ErrorCode.VALIDATION_INVALID_PARAM
            elif http_code == 404:
                category = ErrorCategory.NOT_FOUND
                default_code = ErrorCode.BIZ_DATA_001
            else:
                category = ErrorCategory.BUSINESS
                default_code = ErrorCode.BIZ_DATA_002

            return ErrorResponse(
                error_code=error_code or default_code.code,
                message=str(error_dict.get("message", str(exception))),
                category=category,
                details=details,
                trace_id=trace_id,
            )
        # 普通异常, 归类为系统错误
        details["original_exception"] = {
            "type": type(exception).__name__,
            "message": str(exception),
        }

        return ErrorResponse(
            error_code=error_code or ErrorCode.SYSTEM_INTERNAL_ERROR.code,
            message=f"系统异常: {type(exception).__name__}",
            category=ErrorCategory.SYSTEM,
            details=details,
            trace_id=trace_id,
        )


def create_error_response(
    error_code: str,
    message: str,
    category: ErrorCategory | str = ErrorCategory.SYSTEM,
    details: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> ErrorResponse:
    """便捷函数: 创建错误响应"""
    if isinstance(category, str):
        category = ErrorCategory(category)

    return ErrorResponse(
        error_code=error_code,
        message=message,
        category=category,
        details=details,
        trace_id=trace_id,
    )


def create_validation_error(
    message: str,
    details: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> ErrorResponse:
    """便捷函数: 创建验证错误响应"""
    return ErrorResponse(
        error_code=ErrorCode.VALIDATION_INVALID_PARAM.code,
        message=message,
        category=ErrorCategory.VALIDATION,
        details=details,
        trace_id=trace_id,
    )


def create_system_error(
    message: str,
    details: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> ErrorResponse:
    """便捷函数: 创建系统错误响应"""
    return ErrorResponse(
        error_code=ErrorCode.SYSTEM_INTERNAL_ERROR.code,
        message=message,
        category=ErrorCategory.SYSTEM,
        details=details,
        trace_id=trace_id,
    )


def format_api_error(
    error_response: ErrorResponse,
    include_stack_trace: bool = False,
) -> JsonDict:
    """格式化API错误响应

    Args:
        error_response: 错误响应对象
        include_stack_trace: 是否包含堆栈跟踪（仅开发环境）

    Returns:
        格式化的API错误响应

    """
    response = error_response.to_dict()

    # 添加HTTP状态码映射
    category_to_http_code = {
        ErrorCategory.VALIDATION: 400,
        ErrorCategory.AUTHENTICATION: 401,
        ErrorCategory.AUTHORIZATION: 403,
        ErrorCategory.NOT_FOUND: 404,
        ErrorCategory.CONFLICT: 409,
        ErrorCategory.RATE_LIMIT: 429,
        ErrorCategory.BUSINESS: 422,
        ErrorCategory.SYSTEM: 500,
    }

    response["http_status"] = category_to_http_code.get(error_response.category, 500)

    error_payload = response.get("error")
    if isinstance(error_payload, dict):
        details = error_payload.get("details")
        if not include_stack_trace and isinstance(details, dict) and "stack_trace" in details:
            del details["stack_trace"]

    return response
