import re

from datetime import datetime

from core.logging.log_config import get_logger



def validate_symbol(symbol):
"""验证股票代码格式
    pass

Args:
symbol (str): 股票代码

Returns:
bool: 是否有效
"""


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
                            except Exception as e:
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
                                                symbol_cleaned += ".SH"
                                            elif symbol_cleaned.startswith(("0", "3")):
                                                symbol_cleaned += ".SZ"

return symbol_cleaned.upper()
