import re
from datetime import datetime

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


def validate_symbol(symbol: object) -> bool:
    """验证股票代码格式

    Args:
        symbol (str): 股票代码

    Returns:
        bool: 是否有效

    """
    if not isinstance(symbol, str):
        return False
    # 简单校验：6位数字 + .SH/.SZ 后缀
    return bool(re.match(r"^\d{6}\.(SH|SZ)$", symbol.upper()))


def format_date(
    date_str: str,
    input_format: str = "%Y-%m-%d",
    output_format: str = "%Y%m%d",
) -> str:
    """格式化日期

    Args:
        date_str (str): 日期字符串
        input_format (str): 输入格式
        output_format (str): 输出格式

    Returns:
        str: 格式化后的日期字符串

    """
    try:
        return datetime.strptime(date_str, input_format).strftime(output_format)
    except (ValueError, TypeError):
        # 如果格式化失败，返回原字符串，并记录警告
        logger.debug(
            "Date formatting failed for '%s' with format '%s'. Returning original.",
            date_str,
            input_format,
        )
        return date_str


def normalize_symbol_format(symbol: str) -> str:
    """标准化股票代码格式，确保在不同数据源之间保持一致。
    - 移除 'sh.' 或 'sz.' 前缀（不区分大小写）。
    - 转换为 'xxxxxx.SH' 或 'xxxxxx.SZ' 的标准格式。

    :param symbol: 原始股票代码，例如 'sh.600000', '000001.SZ', '600000'。
    :return: 标准化后的股票代码，例如 '600000.SH', '000001.SZ'。
    """
    if not isinstance(symbol, str):
        return symbol

    # 移除前缀 'sh.' 或 'sz.'
    symbol_cleaned = re.sub(r"^(sh|sz)\.", "", symbol, flags=re.IGNORECASE)

    # 如果没有后缀，根据代码开头数字添加
    if "." not in symbol_cleaned:
        if symbol_cleaned.startswith("6"):
            symbol_cleaned += ".SH"
        elif symbol_cleaned.startswith(("0", "3")):
            symbol_cleaned += ".SZ"

    return symbol_cleaned.upper()
