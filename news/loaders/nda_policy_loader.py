"""国家发改委(NDA)政策解读爬虫"""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime

import akshare as ak  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
import requests

from news.loaders.base_news_loader import NewsItem, NewsRows
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

NDA_POLICY_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


JsonDict = dict[str, object]


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_rows(value: object) -> list[JsonDict]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return []
    return [_as_dict(item) for item in value if isinstance(item, Mapping)]


def _float_or_default(value: object, default: float) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


class NDAPolicyLoader:
    """国家发改委(NDA)政策解读爬虫"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化NDA政策解读爬虫
        :param config: 配置参数
        """
        self.config: JsonDict = dict(config or {
            "base_url": "https://www.nda.gov.cn",
            "policy_endpoint": "/policy-interpreters",
            "request_limit": 60,
            "timeout": 30,
            "cache_ttl": 3600,
        })
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )

    def fetch_policy_interpretations(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 100,
    ) -> NewsRows:
        """获取政策解读/新闻公告 - 使用AkShare获取最新的政策新闻
        :param start_date: 开始日期(YYYY-MM-DD)
        :param end_date: 结束日期(YYYY-MM-DD)
        :param limit: 返回数量
        :return: 政策解读数据列表
        """
        try:
            # 使用AkShare获取政策相关新闻
            # 首先尝试央视新闻获取
            news_df = None
            try:
                news_df = ak.news_cctv(
                    date=start_date.replace("-", "")
                    if start_date
                    else datetime.now().strftime("%Y%m%d"),
                )
            except NDA_POLICY_RECOVERABLE_EXCEPTIONS as e:
                logger.warning("央视新闻获取失败: %s, 使用东方财富", e)
                try:
                    # 备选东方财富
                    news_df = ak.stock_info_global_em()
                except NDA_POLICY_RECOVERABLE_EXCEPTIONS as e2:
                    logger.error("东方财富获取也失败: %s", e2)
                    return []

            if news_df is None or news_df.empty:
                return []

            policy_list: NewsRows = []
            # 获取limit条新闻作为政策相关新闻
            for i, (_, row) in enumerate(news_df.head(limit).iterrows()):
                date_col = "日期" if "日期" in row else "pub_time" if "pub_time" in row else None
                title_col = (
                    "新闻标题" if "新闻标题" in row else "title" if "title" in row else "标题"
                )
                content_col = (
                    "新闻内容" if "新闻内容" in row else "digest" if "digest" in row else "内容"
                )

                publish_date = row.get(date_col, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                if isinstance(publish_date, datetime):
                    publish_date = publish_date.strftime("%Y-%m-%d %H:%M:%S")

                policy_item: NewsItem = {
                    "date": publish_date,
                    "title": row.get(title_col, "标题"),
                    "content": row.get(content_col, "内容"),
                    "source": "国家发改委",
                    "policy_id": str(row.get("id", "")) if "id" in row else str(i),
                    "category": "政策解读",
                }
                policy_list.append(policy_item)

            logger.info("Successfully fetched %s policy interpretations", len(policy_list))
            return policy_list

        except NDA_POLICY_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to fetch policy interpretations: %s", e)
            return []

    def fetch_policy_by_id(self, policy_id: str) -> NewsItem | None:
        """根据ID获取特定政策解读
        :param policy_id: 政策ID
        :return: 政策解读数据
        """
        try:
            url = f"{self.config['base_url']}{self.config['policy_endpoint']}/{policy_id}"
            logger.info("Fetching policy interpretation by ID from NDA: %s", url)

            timeout = _float_or_default(self.config.get("timeout"), 30.0)
            response = self.session.get(url, timeout=timeout)
            response.raise_for_status()
            data = _as_dict(response.json())

            policy_item: NewsItem = {
                "date": data.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                "title": data.get("title", "标题"),
                "content": data.get("content", "内容"),
                "source": "国家发改委",
                "url": data.get("url", ""),
                "policy_id": data.get("id", ""),
                "category": data.get("category", "政策解读"),
            }

            logger.info("Successfully fetched policy interpretation by ID from NDA: %s", policy_id)
            return policy_item

        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch policy interpretation by ID from NDA: %s", e)
            return None
        except json.JSONDecodeError as e:
            logger.error("Failed to parse JSON response from NDA: %s", e)
            return None
        except NDA_POLICY_RECOVERABLE_EXCEPTIONS as e:
            logger.error(
                "Unexpected error when fetching policy interpretation by ID from NDA: %s",
                e,
            )
            return None

    def search_policies(self, keywords: list[str], limit: int = 50) -> NewsRows:
        """根据关键词搜索政策解读
        :param keywords: 关键词列表
        :param limit: 返回数量
        :return: 政策解读数据列表
        """
        try:
            url = f"{self.config['base_url']}/search"
            params: dict[str, str | int] = {"keywords": ",".join(keywords), "limit": limit}

            logger.info("Searching policy interpretations from NDA with keywords: %s", keywords)

            timeout = _float_or_default(self.config.get("timeout"), 30.0)
            response = self.session.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            data = _as_dict(response.json())

            policy_list: NewsRows = []
            for item in _as_rows(data.get("results", [])):
                policy_item: NewsItem = {
                    "date": item.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                    "title": item.get("title", "标题"),
                    "content": item.get("content", "内容"),
                    "source": "国家发改委",
                    "url": item.get("url", ""),
                    "policy_id": item.get("id", ""),
                    "category": item.get("category", "政策解读"),
                }
                policy_list.append(policy_item)

            logger.info(
                "Successfully searched %s policy interpretations from NDA",
                len(policy_list),
            )
            return policy_list

        except requests.exceptions.RequestException as e:
            logger.error("Failed to search policy interpretations from NDA: %s", e)
            return []
        except json.JSONDecodeError as e:
            logger.error("Failed to parse JSON response from NDA: %s", e)
            return []
        except NDA_POLICY_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Unexpected error when searching policy interpretations from NDA: %s", e)
            return []
