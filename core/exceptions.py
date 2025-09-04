import logging

from typing import Any, Dict, Optional


class TradingSystemError(Exception):
    """交易系统基础异常类"""

    def __init__(self, message: str, error_code: int = 500, details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.error_code = error_code
        self.details: Dict[str, Any] = details or {}
        super().__init__(f"[{self.error_code}] {self.message}")

    def to_dict(self) -> Dict[str, Any]:
        """将异常转换为字典格式，便于审计与日志输出。"""
        return {"error_code": self.error_code, "message": self.message, "details": self.details}


class ConfigError(TradingSystemError):
    """配置相关异常"""

    pass


class DataError(TradingSystemError):
    """数据相关异常"""

    pass


class StrategyError(TradingSystemError):
    """策略相关异常"""

    pass


class TraderError(StrategyError):
    """交易员相关错误的基类"""

    pass


class DataValidationError(TraderError):
    """当输入数据验证失败时引发"""

    pass


class TraderStatusError(TraderError):
    """当交易员状态转换无效时引发"""

    pass


class TraderConfigError(TraderError):
    """当交易员配置无效时引发"""

    pass


class TraderInitializationError(TraderError):
    """当交易员初始化失败时引发"""

    pass


class DecisionLogicError(TraderError):
    """当交易决策逻辑失败时引发"""

    pass


class InsufficientFundsError(TraderError):
    """当账户资金不足时引发"""

    pass


class InsufficientPositionError(TraderError):
    """当持仓不足时引发"""

    pass


class BacktestError(TradingSystemError):
    """回测相关异常"""

    pass


class ModelError(TradingSystemError):
    """模型相关异常"""

    pass


class APIError(TradingSystemError):
    """API调用相关异常"""

    pass


class RiskError(TradingSystemError):
    """风险控制相关异常"""

    pass


def handle_exception(
    e: Exception,
    logger: Optional[logging.Logger] = None,
    additional_context: Optional[Dict[str, Any]] = None,
) -> None:
    """统一异常处理函数

    - 根据异常类型与错误码选择日志级别
    - 追加上下文，方便观测与排障
    """
    if logger is None:
        logger = logging.getLogger("exception")

    ctx: Dict[str, Any] = dict(additional_context or {})

    if isinstance(e, TradingSystemError):
        error_info = e.to_dict()
        error_info.update(ctx)
        if e.error_code >= 500:
            logger.error(f"系统异常: {e}", exc_info=True, extra={"error_info": error_info})
        else:
            logger.warning(f"业务异常: {e}", exc_info=True, extra={"error_info": error_info})
    else:
        logger.error(f"未处理的异常: {e!s}", exc_info=True, extra={"additional_context": ctx})


def convert_exception(
    e: Exception,
    error_code: int = 500,
    additional_details: Optional[Dict[str, Any]] = None,
) -> TradingSystemError:
    """将普通异常转换为交易系统异常，保持统一的异常结构。"""
    if isinstance(e, TradingSystemError):
        return e

    details: Dict[str, Any] = dict(additional_details or {})
    details["original_exception"] = str(e)

    return TradingSystemError(message=f"{type(e).__name__}: {e!s}", error_code=error_code, details=details)
