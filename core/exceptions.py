import logging

from typing import Any, Dict, Optional


class TradingSystemError(Exception):
    """交易系统基础异常类"""

    def __init__(self, message: str, error_code: int = 500, details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(f"[{error_code}] {message}")

    def to_dict(self) -> Dict[str, Any]:
        """将异常转换为字典格式"""
        return {"error_code": self.error_code, "message": self.message, "details": self.details}


class ConfigError(TradingSystemError):
    """配置相关异常"""

    def __init__(self, message: str, error_code: int = 400, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class DataError(TradingSystemError):
    """数据相关异常"""

    def __init__(self, message: str, error_code: int = 404, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class StrategyError(TradingSystemError):
    """策略相关异常"""

    def __init__(self, message: str, error_code: int = 501, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class TraderError(StrategyError):
    """交易员相关错误的基类"""


class DataValidationError(TraderError):
    """当输入数据验证失败时引发"""


class TraderStatusError(TraderError):
    """当交易员状态转换无效时引发"""


class TraderConfigError(TraderError):
    """当交易员配置无效时引发"""


class TraderInitializationError(TraderError):
    """当交易员初始化失败时引发"""


class DecisionLogicError(TraderError):
    """当交易决策逻辑失败时引发"""


class InsufficientFundsError(TraderError):
    """当账户资金不足时引发"""

    def __init__(
        self, message: str = "Insufficient funds.", error_code: int = 400, details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, error_code, details)


class InsufficientPositionError(TraderError):
    """当持仓不足时引发"""

    def __init__(
        self, message: str = "Insufficient position.", error_code: int = 400, details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, error_code, details)


class BacktestError(TradingSystemError):
    """回测相关异常"""

    def __init__(self, message: str, error_code: int = 502, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class ModelError(TradingSystemError):
    """模型相关异常"""

    def __init__(self, message: str, error_code: int = 503, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class APIError(TradingSystemError):
    """API调用相关异常"""

    def __init__(self, message: str, error_code: int = 504, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


class RiskError(TradingSystemError):
    """风险控制相关异常"""

    def __init__(self, message: str, error_code: int = 403, details: Optional[Dict[str, Any]] = None):
        super().__init__(message, error_code, details)


def handle_exception(
    e: Exception, logger: Optional[logging.Logger] = None, additional_context: Optional[Dict[str, Any]] = None
) -> None:
    """
    统一异常处理函数
    :param e: 异常对象
    :param logger: 日志记录器
    :param additional_context: 额外上下文信息
    """
    if logger is None:
        logger = logging.getLogger("exception")

    # 确保additional_context是字典
    additional_context = additional_context or {}

    # 根据异常类型记录不同级别的日志
    if isinstance(e, TradingSystemError):
        # 增强异常信息
        error_info = e.to_dict()
        error_info.update(additional_context)

        if e.error_code >= 500:
            logger.error(f"系统异常: {e}", exc_info=True, extra={"error_info": error_info})
        else:
            logger.warning(f"业务异常: {e}", exc_info=True, extra={"error_info": error_info})
    else:
        # 非自定义异常
        logger.error(f"未处理的异常: {e!s}", exc_info=True, extra={"additional_context": additional_context})


def convert_exception(
    e: Exception, error_code: int = 500, additional_details: Optional[Dict[str, Any]] = None
) -> TradingSystemError:
    """
    将普通异常转换为交易系统异常
    :param e: 原始异常
    :param error_code: 错误码
    :param additional_details: 额外详情
    :return: 交易系统异常
    """
    if isinstance(e, TradingSystemError):
        return e

    additional_details = additional_details or {}
    additional_details["original_exception"] = str(e)

    return TradingSystemError(message=f"{type(e).__name__}: {e!s}", error_code=error_code, details=additional_details)
