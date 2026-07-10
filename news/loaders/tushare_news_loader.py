from datetime import datetime
from typing import Protocol

import pandas as pd
import tushare as ts  # type: ignore[import-untyped]  # Upstream has no py.typed marker.

from news.analyzers.news_policy_baseloader import BaseNewsLoader, NewsItem, NewsRows
from zinfra.config.secret_provider import get_secret_provider
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class _TushareProApi(Protocol):
    def news(self, **kwargs: object) -> pd.DataFrame | None: ...


TUSHARE_NEWS_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _resolve_tushare_token() -> str:
    return get_secret_provider().get_optional("TUSHARE_TOKEN", default="")


def _int_or_default(value: object, default: int) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


class TushareNewsLoader(BaseNewsLoader):
    """Tushare Pro新闻数据爬虫，继承自BaseNewsLoader
    注意：此爬虫需要购买Tushare Pro新闻数据服务，
    2000年起，如未购买服务，代码将作为演示用途，
    每次获取少量新闻数据，仅供参考使用。
    必须拥有Tushare Pro API token。
    """

    def __init__(self, token: str | None = None) -> None:
        """初始化Tushare新闻爬虫
        :param token: Tushare Pro API token，如果为None则尝试从统一 Secret Provider 获取
        """
        if token:
            self.token = token
        else:
            self.token = _resolve_tushare_token()
            if not self.token:
                raise ValueError("未找到 tushare token（请设置环境变量 TUSHARE_TOKEN）")

        self.pro: _TushareProApi | None = None
        self._initialize_api()

    def _initialize_api(self) -> None:
        """初始化Tushare Pro API客户端"""
        try:
            if self.token:
                ts.set_token(self.token)
            self.pro = ts.pro_api()
            logger.info("Tushare Pro API客户端初始化成功")
        except TUSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Tushare Pro API客户端初始化失败 %s", e)
            self.pro = None

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """从Tushare Pro获取新闻数据
        :param start_date: 开始时间，格式 YYYY-MM-DD HH:MM:SS
        :param end_date: 结束时间，格式 YYYY-MM-DD HH:MM:SS
        :param kwargs: 其他参数，如'src' (来源，默认sina'), 'limit' (限制，默认00)
        :return: 新闻数据
        """
        if self.pro is None:
            logger.error("Tushare Pro API客户端未初始化，无法获取新闻数据")
            return []

        src = str(kwargs.get("src", "sina"))  # 默认来源为sina
        limit = _int_or_default(kwargs.get("limit", 100), 100)
        news_list: NewsRows = []

        try:
            # 构建查询参数
            query_params: NewsItem = {
                "src": src,
            }

            # 添加时间范围参数
            if start_date:
                query_params["start_date"] = start_date
            if end_date:
                query_params["end_date"] = end_date

            logger.info("正在从Tushare Pro获取新闻数据，参数: %s", query_params)

            # 获取Tushare Pro新闻数据
            df = self.pro.news(**query_params)

            if df is None or df.empty:
                logger.warning("Tushare Pro新闻数据为空，来源: %s", src)
                return []

            logger.info("获取到%s条新闻数据", len(df))

            # 限制新闻数量
            df = df.head(limit)

            # 格式化新闻数据
            for _, row in df.iterrows():
                # 格式化日期
                date_val = self._format_date(row.get("datetime", row.get("pub_time", "")))

                news_item: NewsItem = {
                    "date": date_val,
                    "title": str(row.get("title", "无标题")).strip(),
                    "content": str(row.get("content", row.get("summary", "无内容"))).strip(),
                    "source": f"Tushare-{src}",
                    "url": str(row.get("url", "")).strip() if row.get("url") else None,
                    "category": str(row.get("category", "")).strip()
                    if row.get("category")
                    else None,
                }
                news_list.append(news_item)

            return news_list

        except TUSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("从Tushare Pro获取新闻数据失败? %s", e, exc_info=True)
            return []

    def _format_date(self, date_str: object) -> str:
        """格式化日期字符串

        :param date_str: 日期字符串
        :return: 格式化后的日期字符串 YYYY-MM-DD HH:MM:SS
        """
        if date_str is None:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(date_str, str) and not date_str:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            # 尝试解析日期字符串
            if isinstance(date_str, str):
                # 如果已经格式化，直接返回
                if len(date_str) == 19 and " " in date_str:
                    return date_str
                # 解析日期格式
                parsed_date = pd.to_datetime(date_str)
                return parsed_date.strftime("%Y-%m-%d %H:%M:%S")
            # 如果是datetime对象
            return pd.to_datetime(str(date_str)).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError) as e:
            logger.warning("日期格式化失败 %s, 原因: %s", date_str, e)
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def get_available_sources(self) -> list[str]:
        """获取可用的新闻来源

        :return: 新闻来源列表
        """
        # Tushare Pro支持的来源
        return ["sina", "10jqka", "eastmoney", "yuncaijing"]

    def test_connection(self) -> bool:
        """测试Tushare Pro API客户端

        :return: 测试结果
        """
        if self.pro is None:
            return False

        try:
            # 尝试获取少量新闻数据测试连接
            test_df = self.pro.news(
                src="sina",
                start_date="2024-01-01 00:00:00",
                end_date="2024-01-01 23:59:59",
            )
            return test_df is not None
        except TUSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Tushare Pro客户端测试失败: %s", e)
            return False
