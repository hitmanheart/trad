import re

from datetime import datetime

from core.logging.log_config import get_logger

logger = get_logger(__name__)


def validate_symbol(symbol):
    """验证股票代码格式

    Args:
        symbol (str): 股票代码

    Returns:
        bool: 是否有效
    """
    # A股股票代码格式: 6位数字 + .SH或.SZ
    pattern = r"^[0-9]{6}\.(SH|SZ)$"
    return bool(re.match(pattern, symbol.upper()))


def format_date(date_str, input_format="%Y-%m-%d", output_format="%Y%m%d"):
    """格式化日期

    Args:
        date_str (str): 日期字符串
        input_format (str): 输入格式
        output_format (str): 输出格式

    Returns:
        str: 格式化后的日期字符串
    """
    try:
        date = datetime.strptime(date_str, input_format)
        return date.strftime(output_format)
    except Exception as e:
        logger.error(f"日期格式化失败: {e}")
        return date_str


def normalize_symbol_format(symbol):
    """
    标准化股票代码格式，确保在不同数据源之间保持一致。
    - 移除 'sh.' 或 'sz.' 前缀（不区分大小写）。
    - 转换为 'xxxxxx.SH' 或 'xxxxxx.SZ' 的标准格式。

    :param symbol: 原始股票代码，例如 'sh.600000', '000001.SZ', '600000'。
    :return: 标准化后的股票代码，例如 '600000.SH', '000001.SZ'。
    """
    if not isinstance(symbol, str):
        return symbol

    # 移除前缀 'sh.' 或 'sz.'
    symbol_cleaned = re.sub(r"^(sh|sz)\.", "", symbol, flags=re.IGNORECASE)

    # 移除 .XSHG 和 .XSHE 后缀并替换
    if symbol_cleaned.upper().endswith(".XSHG"):
        symbol_cleaned = symbol_cleaned[:-5] + ".SH"
    elif symbol_cleaned.upper().endswith(".XSHE"):
        symbol_cleaned = symbol_cleaned[:-5] + ".SZ"

    # 如果没有交易所后缀，则根据代码前缀判断
    if "." not in symbol_cleaned:
        if symbol_cleaned.startswith("6"):
            symbol_cleaned += ".SH"
        elif symbol_cleaned.startswith("0") or symbol_cleaned.startswith("3"):
            symbol_cleaned += ".SZ"

    return symbol_cleaned.upper()
