#!/usr/bin/env python3
"""全面修复restore_and_fix_service.py中的行超长问题"""

import re


def fix_line_lengths():
    # 读取文件内容
    with open("restore_and_fix_service.py", encoding="utf-8") as f:
        content = f.read()

    # 定义需要修复的长行替换映射
    fixes = {
        # 修复方法签名中的长行 - 使用多行字符串
        "'    def get_all_stocks(self, exchange: str = \"\", list_status: str = \"L\", use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\\\n        \"\"\"\"\"':":
        "'    def get_all_stocks(self, exchange: str = \"\", list_status: str = \"L\",\\n                         use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\\\n        \"\"\"\"\"':",

        "'    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:\\\\n        \"\"\"\"\"':":
        "'    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:\\\\n        \"\"\"\"\"':",

        "'    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:\\\\n        \"\"\"\"\"':":
        "'    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:\\\\n        \"\"\"\"\"':",

        "'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':":
        "'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':",

        "'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':":
        "'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':",

        "'    def get_cache_metrics(self) -> CacheMetrics:\\\\n        \"\"\"\"\"':":
        "'    def get_cache_metrics(self) -> CacheMetrics:\\\\n        \"\"\"\"\"':",

        "'    def validate_data_consistency(self) -> dict[str, Any]:\\\\n        \"\"\"\"\"':":
        "'    def validate_data_consistency(self) -> dict[str, Any]:\\\\n        \"\"\"\"\"':",

        "'    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':":
        "'    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':",

        "'    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:\\\\n        \"\"\"\"\"':":
        "'    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:\\\\n        \"\"\"\"\"':",

        "'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':":
        "'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':",

        "'    def _update_response_time(self, start_time: float) -> None:\\\\n        \"\"\"\"\"':":
        "'    def _update_response_time(self, start_time: float) -> None:\\\\n        \"\"\"\"\"':",

        # 修复元组定义中的长行
        "method_signature_4 = ('\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')":
        "method_signature_4 = (\\n    '\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')",

        "method_signature_4_new = ('\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')":
        "method_signature_4_new = (\\n    '\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')",

        "method_signature_5 = ('\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')":
        "method_signature_5 = (\\n    '\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')",

        "method_signature_5_new = ('\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')":
        "method_signature_5_new = (\\n    '\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':')",

        "method_signature_10 = ('\\\\'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':')":
        "method_signature_10 = (\\n    '\\\\'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':')",

        # 修复其他长行
        "'\\\\'    def get_all_stocks(self, exchange: str = \"\", list_status: str = \"L\", use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def get_all_stocks(self, exchange: str = \"\", list_status: str = \"L\",\\n                         use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\\\n        \"\"\"\"\"':",

        "'\\\\'    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:\\\\n        \"\"\"\"\"':",

        "'\\\\'    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:\\\\n        \"\"\"\"\"':",

        "'\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':",

        "'\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\\\n        \"\"\"\"\"':",

        "'\\\\'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':":
        "'\\\\'    def _get_from_data_source(self, exchange: str = \"\", list_status: str = \"L\") -> pd.DataFrame | None:\\\\n        \"\"\"\"\"':",
    }

    # 应用所有修复
    for old, new in fixes.items():
        content = content.replace(old, new)

    # 处理一些特殊情况 - 使用正则表达式
    # 修复长行中的方法签名
    content = re.sub(
        r"'\\\\'    def get_all_stocks\(self, exchange: str = \"\", list_status: str = \"L\", use_cache: bool = True, force_refresh: bool = False\) -> pd\.DataFrame:\\\\n        \"\"\"\"\"':",
        "'\\\\'    def get_all_stocks(self, exchange: str = \"\", list_status: str = \"L\",\\n                         use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\\\n        \"\"\"\"\"':",
        content
    )

    # 写回文件
    with open("restore_and_fix_service.py", "w", encoding="utf-8") as f:
        f.write(content)

    print("文件中的行超长问题已全面修复完成")

if __name__ == "__main__":
    fix_line_lengths()
