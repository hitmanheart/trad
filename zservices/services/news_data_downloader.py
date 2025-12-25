"""新闻数据下载器
提供新闻数据的下载和处理功能。
"""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class NewsDataDownloader:
    """新闻数据下载器"""

    def __init__(self, config: dict | None = None):
        """初始化新闻数据下载器

        Args:
            config: 配置字典

        """
        self.config = config or {}
        self.base_url = self.config.get("base_url", "https://newsapi.org/v2")
        self.api_key = self.config.get("api_key", "")
        self.timeout = self.config.get("timeout", 30)

        # 初始化HTTP客户端
        self._setup_http_client()

    def _setup_http_client(self) -> None:
        """设置HTTP客户端"""
        import httpx

        self.client = httpx.AsyncClient(
            timeout=self.timeout,
            headers={
                "User-Agent": "NewsDataDownloader/1.0",
                "Authorization": f"Bearer {self.api_key}" if self.api_key else "",
            },
        )

    async def download_news(
        self,
        query: str,
        from_date: str | None = None,
        to_date: str | None = None,
        language: str = "zh",
    ) -> list[dict]:
        """下载新闻数据

        Args:
            query: 搜索查询
            from_date: 开始日期(YYYY-MM-DD)
            to_date: 结束日期 (YYYY-MM-DD)
            language: 语言代码

        Returns:
            新闻数据列表

        """
        try:
            params = {
                "q": query,
                "language": language,
                "pageSize": 100,
            }

            if from_date:
                params["from"] = from_date
            if to_date:
                params["to"] = to_date

            response = await self.client.get(
                f"{self.base_url}/everything",
                params=params,
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("articles", [])
            logger.error(f"新闻API请求失败: {response.status_code}")
            return []

        except Exception as e:
            logger.error(f"下载新闻数据时出错: {e}")
            return []

    async def download_headlines(
        self, country: str = "cn", category: str | None = None
    ) -> list[dict]:
        """下载头条新闻

        Args:
            country: 国家代码
            category: 新闻分类

        Returns:
            头条新闻列表

        """
        try:
            params = {
                "country": country,
                "pageSize": 50,
            }

            if category:
                params["category"] = category

            response = await self.client.get(
                f"{self.base_url}/top-headlines",
                params=params,
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("articles", [])
            logger.error(f"头条新闻API请求失败: {response.status_code}")
            return []

        except Exception as e:
            logger.error(f"下载头条新闻时出错: {e}")
            return []

    def process_news_data(self, articles: list[dict]) -> list[dict]:
        """处理新闻数据

        Args:
            articles: 原始新闻文章列表

        Returns:
            处理后的新闻数据

        """
        processed_articles = []

        for article in articles:
            processed_article = {
                "title": article.get("title", ""),
                "description": article.get("description", ""),
                "content": article.get("content", ""),
                "url": article.get("url", ""),
                "image_url": article.get("urlToImage", ""),
                "published_at": article.get("publishedAt", ""),
                "source": article.get("source", {}).get("name", ""),
                "author": article.get("author", ""),
                "processed_at": datetime.now().isoformat(),
            }

            # 清理数据
            processed_article = self._clean_article_data(processed_article)
            processed_articles.append(processed_article)

        return processed_articles

    def _clean_article_data(self, article: dict) -> dict:
        """清理文章数据

        Args:
            article: 文章数据

        Returns:
            清理后的文章数据

        """
        # 移除HTML标签
        import re

        for field in ["title", "description", "content"]:
            if article.get(field):
                article[field] = re.sub(r"<[^>]+>", "", article[field])

        # 截取过长的内容
        if article.get("content") and len(article["content"]) > 1000:
            article["content"] = article["content"][:1000] + "..."

        return article

    async def close(self):
        """关闭HTTP客户端"""
        await self.client.aclose()

    async def __aenter__(self):
        """异步上下文管理器入口"""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        await self.close()


def create_news_data_downloader(config: dict | None = None) -> NewsDataDownloader:
    """创建新闻数据下载器实例
    Args:
        config: 配置字典

    Returns:
        新闻数据下载器实例

    """
    return NewsDataDownloader(config)
