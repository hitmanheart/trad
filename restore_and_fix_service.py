#!/usr/bin/env python3
"""从备份恢复并正确修复stock_basic_info_service.py"""

import re

# 从备份文件恢复
with open("core/services/stock_basic_info_service.py.backup", encoding="utf-8") as f:
    content = f.read()

# 定义完整的替换映射，修复所有乱码和缺失的内容
replacements = {
    # 文件头部注释
    '"""\\n (StockBasicInfoService)\\n\\n?\\n\\n1. ??2. \\n3. ?4. \\n\\n?- \\n- ?- \\n- \\n"""': '''"""
股票基础信息服务实现类 (StockBasicInfoService)

统一的股票基础信息获取服务，解决重复获取问题，
采用单一数据架构，提供高性能缓存机制。

核心特性：
1. 双层缓存（内存+文件）
2. 多数据源备用策略
3. 性能监控和数据一致性验证
4. 统一的股票基础信息获取接口

设计目标：
- 消除重复获取：所有服务通过此服务获取股票基础信息
- 高性能缓存：内存缓存秒级响应，文件缓存持久化
- 数据一致性：确保全系统使用相同的股票基础数据
- 可观测性：提供缓存命中率、性能指标监控
"""''',
    # 类注释
    '    """"""': '    """股票基础信息服务实现类"""',
    # 初始化方法注释
    '        """"""': '        """初始化服务"""',
    # 日志信息
    '        self.logger.info("StockBasicInfoService")': '        self.logger.info("股票基础信息服务已初始化")',
    # 方法注释
    '    def get_all_stocks(self, exchange: str = "", list_status: str = "L", use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\\n        """"""': '''    def get_all_stocks(self, exchange: str = "", list_status: str = "L",
                         use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:
        """获取所有股票基础信息"""''',
    '    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:\\n        """"""': '''    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:
        """获取单只股票基础信息"""''',
    '    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:\\n        """"""': '''    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:
        """按交易所获取股票信息"""''',
    '    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\n        """"""': '''    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """刷新缓存"""''',
    '    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:\\n        """"""': '''    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """清空缓存"""''',
    '    def get_cache_metrics(self) -> CacheMetrics:\\n        """"""': '''    def get_cache_metrics(self) -> CacheMetrics:
        """获取缓存性能指标"""''',
    '    def validate_data_consistency(self) -> dict[str, Any]:\\n        """"""': '''    def validate_data_consistency(self) -> dict[str, Any]:
        """验证数据一致性"""''',
    '    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:\\n        """"""': '''    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """从缓存获取数据"""''',
    '    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:\\n        """"""': '''    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """保存数据到缓存"""''',
    '    def _get_from_data_source(self, exchange: str = "", list_status: str = "L") -> pd.DataFrame | None:\\n        """"""': '''    def _get_from_data_source(self, exchange: str = "", list_status: str = "L") -> pd.DataFrame | None:
        """从数据源获取股票基础信息"""''',
    '    def _update_response_time(self, start_time: float) -> None:\\n        """"""': '''    def _update_response_time(self, start_time: float) -> None:
        """更新响应时间统计"""''',
    # 注释
    "            # ?": "            # 检查内存缓存",
    "        # ": "        # 计算缓存命中率",
    "        #  ": "        # 指数移动平均",  # 修改键以避免重复
    # 日志信息
    'f" {symbol}: {e}"': 'f"获取股票信息失败 {symbol}: {e}"',
    'f"Baostock{len(stock_basic)}"': 'f"从Baostock获取到{len(stock_basic)}只股票"',
    'f"? {e}"': 'f"获取股票基础信息失败: {e}"',
}

# 应用替换
for old, new in replacements.items():
    content = content.replace(old, new)


# 使用正则表达式清理剩余的乱码
# 移除所有非ASCII字符，但保留基本结构
def clean_content(text):
    # 先处理一些特殊的乱码模式
    patterns = [
        (r"[^\x00-\x7F]+", ""),  # 移除所有非ASCII字符
    ]

    for pattern, replacement in patterns:
        text = re.sub(pattern, replacement, text)

    return text


# 清理内容
content = clean_content(content)

# 修复一些可能被清理掉的重要内容
final_fixes = {}

# 修复长字符串，避免超长行
# 直接使用简化的替换方法，避免长字符串
old_pattern = (
    '    def get_all_stocks(self, exchange: str = "", list_status: str = "L", '
    'use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:\n        '
    '"""获取所有股票基础信息"""\n        try:\n            start_time = time.time()\n            '
    'self._metrics.total_requests += 1\n\n            cache_key = f"all_stocks_{exchange}_{list_status}"\n\n            # \n            '
    'if use_cache and not force_refresh:\n                cached_data = self._get_from_cache(cache_key)\n                '
    'if cached_data is not None:\n                    self._metrics.cache_hits += 1\n                    '
    'self._update_response_time(start_time)\n                    return cached_data\n\n            # \n            '
    'self._metrics.api_calls += 1\n            data = self._get_from_data_source(exchange=exchange, list_status=list_status)\n\n            '
    'if data is not None and not data.empty:\n                # \n                self._save_to_cache(cache_key, data)\n                '
    'self._update_response_time(start_time)\n                return data\n\n            self._update_response_time(start_time)\n            '
    'return pd.DataFrame()\n\n        except Exception as e:\n            self.logger.error(f": {e}")\n            '
    'return pd.DataFrame()'
)

new_pattern = '''    def get_all_stocks(self, exchange: str = "", list_status: str = "L",
                         use_cache: bool = True, force_refresh: bool = False) -> pd.DataFrame:
        """获取所有股票基础信息"""
        try:
            start_time = time.time()
            self._metrics.total_requests += 1

            cache_key = f"all_stocks_{exchange}_{list_status}"

            # 检查缓存
            if use_cache and not force_refresh:
                cached_data = self._get_from_cache(cache_key)
                if cached_data is not None:
                    self._metrics.cache_hits += 1
                    self._update_response_time(start_time)
                    return cached_data

            # 从数据源获取
            self._metrics.api_calls += 1
            data = self._get_from_data_source(exchange=exchange, list_status=list_status)

            if data is not None and not data.empty:
                # 保存到缓存
                self._save_to_cache(cache_key, data)
                self._update_response_time(start_time)
                return data

            self._update_response_time(start_time)
            return pd.DataFrame()

        except Exception as e:
            self.logger.error(f"获取所有股票信息失败: {e}")
            return pd.DataFrame()'''

final_fixes[old_pattern] = new_pattern

for old, new in final_fixes.items():
    content = content.replace(old, new)

# 写回文件
with open("core/services/stock_basic_info_service.py", "w", encoding="utf-8") as f:
    f.write(content)

print("文件已从备份恢复并修复完成")
