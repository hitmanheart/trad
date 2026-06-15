"""
文件路径: zinfra/persistence/baseline_result_cache.py
文件名: baseline_result_cache.py
主要功能/职责: 为 DataBaselineService 提供轻量"结果级缓存"（进程内内存），避免重复计算。
约束:
- 不做落盘（不产生运行期产物）
- 不引入业务规则，仅做数据容器与最小统计
"""

import logging

logger = logging.getLogger(__name__)


class BaselineResultCache:
    """基线结果缓存"""

    def __init__(self) -> None:
        self._cache: dict[str, object] = {}
        logger.info("基线结果缓存已初始化")

    def _make_key(self, test_name: str, config_hash: str) -> str:
        return f"{test_name}:{config_hash}"

    def get_baseline_result(self, key: str) -> object | None:
        """获取基线结果"""
        return self._cache.get(key)

    def set_baseline_result(self, key: str, result: object) -> None:
        """设置基线结果"""
        self._cache[key] = result

    # --- API used by zservices.data.data_baseline_service ---

    def get_result(self, test_name: str, config_hash: str) -> object | None:
        """接口：按 (test_name, config_hash) 获取缓存结果。"""
        return self.get_baseline_result(self._make_key(test_name, config_hash))

    def set_result(self, test_name: str, config_hash: str, result: object) -> bool:
        """接口：按 (test_name, config_hash) 设置缓存结果。"""
        self.set_baseline_result(self._make_key(test_name, config_hash), result)
        return True

    def get_cache_stats(self) -> dict[str, int]:
        """获取缓存统计信息（最小实现）。"""
        return {"size": len(self._cache)}

    def cleanup_expired_caches(self) -> int:
        """清理过期缓存（当前实现不带 TTL，保持 no-op）。"""
        return 0

    def clear_all_caches(self) -> bool:
        """清空所有缓存（兼容接口）。"""
        self.clear()
        return True

    def clear(self) -> None:
        """清空缓存"""
        self._cache.clear()
