"""旧通用下载接口，已弃用并保留以兼容现有调用。

正式行情下载与缺口修复使用 zservices.data.download_facade.DataDownloadFacade。
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime

from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
DownloadParams = Mapping[str, object]


def _string_value(params: Mapping[str, object], key: str, default: str = "") -> str:
    value = params.get(key)
    if value is None:
        return default
    return str(value)


def _int_value(params: Mapping[str, object], key: str, default: int) -> int:
    value = params.get(key)
    if isinstance(value, int):
        return int(value)
    if not isinstance(value, str | bytes | bytearray):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _rows_from_payload(payload: object, key: str) -> JsonRows:
    if not isinstance(payload, dict):
        return []
    rows = payload.get(key)
    if not isinstance(rows, list):
        return []
    return [_dict_value(row) for row in rows if isinstance(row, dict)]


class DataSource(ABC):
    """数据源抽象基类"""

    @abstractmethod
    async def download_data(self, params: DownloadParams) -> JsonRows:
        """下载数据

        Args:
            params: 下载参数

        Returns:
            数据列表

        """

    @abstractmethod
    def process_data(self, raw_data: JsonRows) -> JsonRows:
        """处理原始数据

        Args:
            raw_data: 原始数据

        Returns:
            处理后的数据

        """


class NewsDataSource(DataSource):
    """新闻数据源"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化新闻数据源

        Args:
            config: 配置字典

        """
        self.config = config or {}
        self.base_url = _string_value(self.config, "base_url", "https://newsapi.org/v2")
        self.api_key = _string_value(self.config, "api_key")

    async def download_data(self, params: DownloadParams) -> JsonRows:
        """下载新闻数据

        Args:
            params: 下载参数

        Returns:
            新闻数据列表

        """
        import httpx

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/everything",
                    params={
                        "q": _string_value(params, "query"),
                        "language": _string_value(params, "language", "zh"),
                        "from": _string_value(params, "from_date"),
                        "to": _string_value(params, "to_date"),
                        "pageSize": _int_value(params, "page_size", 100),
                        "apiKey": self.api_key,
                    },
                )

                if response.status_code == 200:
                    return _rows_from_payload(response.json(), "articles")
                logger.error("新闻数据下载失败: %s", response.status_code)
                return []

        except (httpx.HTTPError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("下载新闻数据时出错: %s", e)
            return []

    def process_data(self, raw_data: JsonRows) -> JsonRows:
        """处理新闻数据

        Args:
            raw_data: 原始新闻数据

        Returns:
            处理后的新闻数据

        """
        processed_data: JsonRows = []

        for article in raw_data:
            source = _dict_value(article.get("source"))
            processed_article = {
                "source_type": "news",
                "title": article.get("title", ""),
                "content": article.get("content", ""),
                "url": article.get("url", ""),
                "published_at": article.get("publishedAt", ""),
                "source_name": source.get("name", ""),
                "processed_at": datetime.now().isoformat(),
            }
            processed_data.append(processed_article)

        return processed_data


class FinancialDataSource(DataSource):
    """金融数据源"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化金融数据源

        Args:
            config: 配置字典

        """
        self.config = config or {}
        self.base_url = _string_value(
            self.config,
            "base_url",
            "https://api.example.com/finance",
        )
        self.api_key = _string_value(self.config, "api_key")

    async def download_data(self, params: DownloadParams) -> JsonRows:
        """下载金融数据

        Args:
            params: 下载参数

        Returns:
            金融数据列表

        """
        import httpx

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/stocks",
                    params={
                        "symbol": _string_value(params, "symbol"),
                        "interval": _string_value(params, "interval", "1d"),
                        "period": _string_value(params, "period", "1mo"),
                        "apiKey": self.api_key,
                    },
                )

                if response.status_code == 200:
                    return _rows_from_payload(response.json(), "data")
                logger.error("金融数据下载失败: %s", response.status_code)
                return []

        except (httpx.HTTPError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("下载金融数据时出错: %s", e)
            return []

    def process_data(self, raw_data: JsonRows) -> JsonRows:
        """处理金融数据

        Args:
            raw_data: 原始金融数据

        Returns:
            处理后的金融数据

        """
        processed_data: JsonRows = []

        for item in raw_data:
            processed_item = {
                "source_type": "finance",
                "symbol": item.get("symbol", ""),
                "price": item.get("price", 0),
                "volume": item.get("volume", 0),
                "timestamp": item.get("timestamp", ""),
                "processed_at": datetime.now().isoformat(),
            }
            processed_data.append(processed_item)

        return processed_data


class UnifiedDataDownloader:
    """统一数据下载器"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化统一数据下载器

        Args:
            config: 配置字典

        """
        self.config = config or {}
        self.data_sources: dict[str, DataSource] = {}
        self._setup_data_sources()

    def _setup_data_sources(self) -> None:
        """设置数据源"""
        # 初始化默认数据源
        self.data_sources["news"] = NewsDataSource(_dict_value(self.config.get("news")))
        self.data_sources["finance"] = FinancialDataSource(_dict_value(self.config.get("finance")))

    async def download(self, source_type: str, params: DownloadParams) -> JsonRows:
        """下载数据

        Args:
            source_type: 数据源类型
            params: 下载参数

        Returns:
            处理后的数据列表

        """
        if source_type not in self.data_sources:
            logger.error("不支持的数据源类型: %s", source_type)
            return []

        try:
            # 下载原始数据
            raw_data = await self.data_sources[source_type].download_data(params)

            # 处理数据
            processed_data = self.data_sources[source_type].process_data(raw_data)

            logger.info("成功下载并处理 %s 条 %s 数据", len(processed_data), source_type)
            return processed_data

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("下载 %s 数据时出错: %s", source_type, e)
            return []

    def add_data_source(self, source_type: str, data_source: DataSource) -> None:
        """添加数据源

        Args:
            source_type: 数据源类型
            data_source: 数据源实例

        """
        self.data_sources[source_type] = data_source
        logger.info("已添加数据源: %s", source_type)

    def remove_data_source(self, source_type: str) -> bool:
        """移除数据源

        Args:
            source_type: 数据源类型

        Returns:
            bool: 移除是否成功

        """
        if source_type in self.data_sources:
            del self.data_sources[source_type]
            logger.info("已移除数据源: %s", source_type)
            return True
        return False

    async def download_multiple(
        self, download_tasks: list[tuple[str, DownloadParams]]
    ) -> dict[str, JsonRows]:
        """并发下载多种数据

        Args:
            download_tasks: 下载任务列表，每个元素为 (source_type, params) 的元组

        Returns:
            dict: 按数据源类型分组的处理后数据

        """
        results: dict[str, JsonRows] = {}

        # 创建下载任务
        tasks = []
        for source_type, params in download_tasks:
            if source_type in self.data_sources:
                task = self.download(source_type, params)
                tasks.append((source_type, task))
            else:
                logger.warning("跳过不支持的数据源类型: %s", source_type)

        # 并发执行下载任务
        for source_type, task in tasks:
            try:
                results[source_type] = await task
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("下载 %s 数据时出错: %s", source_type, e)
                results[source_type] = []

        return results


# 工厂函数
def create_unified_data_downloader(
    config: Mapping[str, object] | None = None,
) -> UnifiedDataDownloader:
    """创建统一数据下载器实例

    Args:
        config: 配置字典

    Returns:
        UnifiedDataDownloader: 统一数据下载器实例

    """
    return UnifiedDataDownloader(config)
