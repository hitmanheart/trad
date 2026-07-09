"""统一状态查询服务

设计原则：
1. 统一状态查询接口
2. 缓存优化策略
3. 多数据源聚合
4. 实时状态更新
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

# 向后兼容导入
from share.types import DataSource
from zinfra.logging import get_logger

logger = get_logger(__name__)


JsonDict = dict[str, object]
MetricsDict = dict[str, int | float]
QueryHandler = Callable[["QueryRequest"], object]
DataSourceAdapter = Callable[..., object]


class QueryType(Enum):
    """查询类型枚举"""

    TASK_STATUS = "task_status"
    DOWNLOAD_PROGRESS = "download_progress"
    SERVICE_STATUS = "service_status"
    SYSTEM_STATUS = "system_status"
    CUSTOM = "custom"


@dataclass
class QueryRequest:
    """查询请求"""

    query_type: QueryType
    query_id: str
    parameters: JsonDict
    data_sources: list[DataSource]
    cache_enabled: bool = True
    cache_ttl: int = 30
    force_refresh: bool = False


@dataclass
class QueryResult:
    """查询结果"""

    query_id: str
    success: bool
    data: object
    error_message: str | None = None
    data_source: DataSource | None = None
    cached: bool = False
    timestamp: float | None = None

    def __post_init__(self) -> None:
        if self.timestamp is None:
            self.timestamp = time.time()


class UnifiedStatusQueryService:
    """统一状态查询服务"""

    def __init__(
        self,
        default_cache_ttl: int = 30,
        max_cache_size: int = 1000,
        enable_metrics: bool = True,
    ) -> None:
        """初始化统一状态查询服务

        Args:
            default_cache_ttl: 默认缓存TTL（秒）
            max_cache_size: 最大缓存大小
            enable_metrics: 是否启用指标收集

        """
        self.logger = logger
        self.default_cache_ttl = default_cache_ttl
        self.max_cache_size = max_cache_size
        self.enable_metrics = enable_metrics

        # 缓存存储
        self._query_cache: dict[str, QueryResult] = {}
        self._cache_timestamps: dict[str, float] = {}

        # 数据源适配器
        self._data_source_adapters: dict[DataSource, DataSourceAdapter] = {}

        # 查询处理器
        self._query_handlers: dict[QueryType, QueryHandler] = {}

        # 指标统计
        self._metrics = {
            "total_queries": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "successful_queries": 0,
            "failed_queries": 0,
            "average_response_time": 0.0,
        }

        # 初始化默认处理器
        self._init_default_handlers()

    def query(self, request: QueryRequest) -> QueryResult:
        """执行查询

        Args:
            request: 查询请求

        Returns:
            查询结果

        """
        start_time = time.time()
        self._metrics["total_queries"] += 1

        try:
            # 检查缓存
            if request.cache_enabled and not request.force_refresh:
                cached_result = self._get_cached_result(request)
                if cached_result:
                    self._metrics["cache_hits"] += 1
                    return cached_result

            # 执行查询
            result = self._execute_query(request)

            # 缓存结果
            if request.cache_enabled and result.success:
                self._cache_result(request, result)

            # 更新指标
            if result.success:
                self._metrics["successful_queries"] += 1
            else:
                self._metrics["failed_queries"] += 1

            self._metrics["cache_misses"] += 1

            return result

        except (KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("查询执行失败: %s", e, extra={"query_id": request.query_id})
            self._metrics["failed_queries"] += 1
            return QueryResult(
                query_id=request.query_id,
                success=False,
                data=None,
                error_message=str(e),
            )

        finally:
            # 更新平均响应时间
            response_time = time.time() - start_time
            self._update_average_response_time(response_time)

    def query_task_status(
        self,
        task_id: str,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> QueryResult:
        """查询任务状态

        Args:
            task_id: 任务ID
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            查询结果

        """
        request = QueryRequest(
            query_type=QueryType.TASK_STATUS,
            query_id=f"task_status_{task_id}",
            parameters={"task_id": task_id},
            data_sources=[DataSource.SESSION_STATE, DataSource.DATA_ADAPTER],
            cache_enabled=use_cache,
            force_refresh=force_refresh,
        )

        return self.query(request)

    def query_download_progress(
        self,
        data_type: str,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> QueryResult:
        """查询下载进度

        Args:
            data_type: 数据类型
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            查询结果

        """
        request = QueryRequest(
            query_type=QueryType.DOWNLOAD_PROGRESS,
            query_id=f"download_progress_{data_type}",
            parameters={"data_type": data_type},
            data_sources=[DataSource.SESSION_STATE, DataSource.CACHE_MANAGER],
            cache_enabled=use_cache,
            force_refresh=force_refresh,
        )

        return self.query(request)

    def query_service_status(
        self,
        service_name: str,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> QueryResult:
        """查询服务状态

        Args:
            service_name: 服务名称
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            查询结果

        """
        request = QueryRequest(
            query_type=QueryType.SERVICE_STATUS,
            query_id=f"service_status_{service_name}",
            parameters={"service_name": service_name},
            data_sources=[DataSource.SERVICE_REGISTRY, DataSource.CACHE_MANAGER],
            cache_enabled=use_cache,
            force_refresh=force_refresh,
        )

        return self.query(request)

    def query_system_status(
        self,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> QueryResult:
        """查询系统状态

        Args:
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            查询结果

        """
        request = QueryRequest(
            query_type=QueryType.SYSTEM_STATUS,
            query_id="system_status",
            parameters={},
            data_sources=[DataSource.SERVICE_REGISTRY, DataSource.CACHE_MANAGER],
            cache_enabled=use_cache,
            force_refresh=force_refresh,
        )

        return self.query(request)

    def batch_query(self, requests: list[QueryRequest]) -> list[QueryResult]:
        """批量查询

        Args:
            requests: 查询请求列表

        Returns:
            查询结果列表

        """
        results = []
        for request in requests:
            result = self.query(request)
            results.append(result)

        return results

    def register_data_source_adapter(
        self,
        data_source: DataSource,
        adapter: DataSourceAdapter,
    ) -> None:
        """注册数据源适配器

        Args:
            data_source: 数据源类型
            adapter: 适配器函数

        """
        self._data_source_adapters[data_source] = adapter
        self.logger.info("数据源适配器已注册: %s", data_source.value)

    def register_query_handler(
        self,
        query_type: QueryType,
        handler: QueryHandler,
    ) -> None:
        """注册查询处理器

        Args:
            query_type: 查询类型
            handler: 处理器函数

        """
        self._query_handlers[query_type] = handler
        self.logger.info("查询处理器已注册: %s", query_type.value)

    def invalidate_cache(
        self,
        query_id: str | None = None,
        query_type: QueryType | None = None,
    ) -> int:
        """失效缓存

        Args:
            query_id: 特定查询ID（可选）
            query_type: 特定查询类型（可选）

        Returns:
            失效的缓存条目数

        """
        if query_id:
            if query_id in self._query_cache:
                del self._query_cache[query_id]
                del self._cache_timestamps[query_id]
                return 1
            return 0

        if query_type:
            removed_count = 0
            keys_to_remove = [
                key for key, result in self._query_cache.items() if key.startswith(query_type.value)
            ]
            for key in keys_to_remove:
                del self._query_cache[key]
                del self._cache_timestamps[key]
                removed_count += 1
            return removed_count

        # 清空所有缓存
        cache_size = len(self._query_cache)
        self._query_cache.clear()
        self._cache_timestamps.clear()
        return cache_size

    def cleanup_expired_cache(self) -> int:
        """清理过期缓存

        Returns:
            清理的缓存条目数

        """
        current_time = time.time()
        expired_keys = []

        for key, timestamp in self._cache_timestamps.items():
            if current_time - timestamp > self.default_cache_ttl:
                expired_keys.append(key)

        for key in expired_keys:
            del self._query_cache[key]
            del self._cache_timestamps[key]

        return len(expired_keys)

    def get_metrics(self) -> MetricsDict:
        """获取服务指标"""
        return {
            **self._metrics,
            "cache_size": len(self._query_cache),
            "registered_adapters": len(self._data_source_adapters),
            "registered_handlers": len(self._query_handlers),
        }

    def _execute_query(self, request: QueryRequest) -> QueryResult:
        """执行查询"""
        # 获取查询处理器
        handler = self._query_handlers.get(request.query_type)
        if not handler:
            return QueryResult(
                query_id=request.query_id,
                success=False,
                data=None,
                error_message=f"未找到查询处理器: {request.query_type.value}",
            )

        # 执行查询
        try:
            data = handler(request)
            return QueryResult(
                query_id=request.query_id,
                success=True,
                data=data,
            )
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            return QueryResult(
                query_id=request.query_id,
                success=False,
                data=None,
                error_message=str(e),
            )

    def _get_cached_result(self, request: QueryRequest) -> QueryResult | None:
        """获取缓存结果"""
        cache_key = self._get_cache_key(request)

        if cache_key not in self._query_cache:
            return None

        # 检查是否过期
        timestamp = self._cache_timestamps.get(cache_key, 0)
        if time.time() - timestamp > request.cache_ttl:
            # 清理过期缓存
            del self._query_cache[cache_key]
            del self._cache_timestamps[cache_key]
            return None

        result = self._query_cache[cache_key]
        result.cached = True
        return result

    def _cache_result(self, request: QueryRequest, result: QueryResult) -> None:
        """缓存结果"""
        cache_key = self._get_cache_key(request)

        # 检查缓存大小限制
        if len(self._query_cache) >= self.max_cache_size:
            self._evict_oldest_cache()

        self._query_cache[cache_key] = result
        self._cache_timestamps[cache_key] = time.time()

    def _get_cache_key(self, request: QueryRequest) -> str:
        """生成缓存键"""
        return f"{request.query_type.value}_{request.query_id}"

    def _evict_oldest_cache(self) -> None:
        """驱逐最旧的缓存"""
        if not self._cache_timestamps:
            return

        oldest_key = min(self._cache_timestamps.keys(), key=lambda k: self._cache_timestamps[k])

        del self._query_cache[oldest_key]
        del self._cache_timestamps[oldest_key]

    def _update_average_response_time(self, response_time: float) -> None:
        """更新平均响应时间"""
        current_avg = self._metrics["average_response_time"]
        total_queries = self._metrics["total_queries"]

        if total_queries == 1:
            self._metrics["average_response_time"] = response_time
        else:
            # 计算移动平均
            self._metrics["average_response_time"] = (
                current_avg * (total_queries - 1) + response_time
            ) / total_queries

    def _init_default_handlers(self) -> None:
        """初始化默认查询处理器"""

        def handle_task_status(request: QueryRequest) -> JsonDict:
            """处理任务状态查询"""
            task_id = request.parameters.get("task_id")
            # 这里应该实现具体的任务状态查询逻辑
            return {
                "task_id": task_id,
                "status": "running",
                "progress": 50.0,
                "message": "任务正在执行中",
            }

        def handle_download_progress(request: QueryRequest) -> JsonDict:
            """处理下载进度查询"""
            data_type = request.parameters.get("data_type")
            # 这里应该实现具体的下载进度查询逻辑
            return {
                "data_type": data_type,
                "status": "downloading",
                "progress": 75.0,
                "downloaded": 750,
                "total": 1000,
            }

        def handle_service_status(request: QueryRequest) -> JsonDict:
            """处理服务状态查询"""
            service_name = request.parameters.get("service_name")
            # 这里应该实现具体的服务状态查询逻辑
            return {
                "service_name": service_name,
                "status": "running",
                "health": "healthy",
                "uptime": 3600,
            }

        def handle_system_status(request: QueryRequest) -> JsonDict:
            """处理系统状态查询"""
            # 这里应该实现具体的系统状态查询逻辑
            return {
                "cpu_usage": 45.2,
                "memory_usage": 68.5,
                "disk_usage": 32.1,
                "network_status": "connected",
            }

        # 注册默认处理器
        self._query_handlers[QueryType.TASK_STATUS] = handle_task_status
        self._query_handlers[QueryType.DOWNLOAD_PROGRESS] = handle_download_progress
        self._query_handlers[QueryType.SERVICE_STATUS] = handle_service_status
        self._query_handlers[QueryType.SYSTEM_STATUS] = handle_system_status


# 全局统一状态查询服务实例
unified_status_query_service = UnifiedStatusQueryService()


# 便捷函数
def query_task_status(task_id: str, use_cache: bool = True) -> QueryResult:
    """便捷的任务状态查询函数"""
    return unified_status_query_service.query_task_status(task_id, use_cache)


def query_download_progress(data_type: str, use_cache: bool = True) -> QueryResult:
    """便捷的下载进度查询函数"""
    return unified_status_query_service.query_download_progress(data_type, use_cache)


def query_service_status(service_name: str, use_cache: bool = True) -> QueryResult:
    """便捷的服务状态查询函数"""
    return unified_status_query_service.query_service_status(service_name, use_cache)


def get_status_query_service() -> UnifiedStatusQueryService:
    """获取统一状态查询服务实例"""
    return unified_status_query_service


__all__ = [
    "DataSource",
    "QueryRequest",
    "QueryResult",
    "QueryType",
    "UnifiedStatusQueryService",
    "get_status_query_service",
    "query_download_progress",
    "query_service_status",
    "query_task_status",
    "unified_status_query_service",
]
