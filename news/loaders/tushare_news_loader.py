from datetime import datetime
from typing import Any

import pandas as pd
import tushare as ts
import os

from news.analyzers.news_policy_baseloader import BaseNewsLoader
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class TushareNewsLoader(BaseNewsLoader):
    """Tushare Pro新闻数据爬虫，继承自BaseNewsLoader
    注意：此爬虫需要购买Tushare Pro新闻数据服务，
    2000年起，如未购买服务，代码将作为演示用途，
    每次获取少量新闻数据，仅供参考使用。
    必须拥有Tushare Pro API token。
    """

    def __init__(self, token: str | None = None):
        """初始化Tushare新闻爬虫
        :param token: Tushare Pro API token，如果为None则尝试从配置文件获取
        """
        if token:
            self.token = token
        else:
            # 从配置文件获取token
            config_path = "config/config.json"
            try:
                import json

                with open(config_path, encoding="utf-8") as f:
                    config = json.load(f)
                self.token = config["data_sources"]["tushare"]["token"]
                if not self.token:
                    # 允许通过环境变量注入（避免把真实 token 写入仓库）
                    self.token = os.getenv("TUSHARE_TOKEN", "")
                if not self.token:
                    raise ValueError("未找到 tushare token（请设置环境变量 TUSHARE_TOKEN）")
            except FileNotFoundError:
                raise ValueError(f"配置文件 {config_path} 不存在") from None
            except KeyError as e:
                raise ValueError(f"配置文件中缺少必要键: {e}") from e

        self.pro = None
        self._initialize_api()

    def _initialize_api(self):
        """初始化Tushare Pro API客户端"""
        try:
            if self.token:
                ts.set_token(self.token)
            self.pro = ts.pro_api()
            logger.info("Tushare Pro API客户端初始化成功")
        except Exception as e:
            logger.error(f"Tushare Pro API客户端初始化失败 {e}")
            self.pro = None

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> list[dict[str, Any]]:
        """从Tushare Pro获取新闻数据
        :param start_date: 开始时间，格式 YYYY-MM-DD HH:MM:SS
        :param end_date: 结束时间，格式 YYYY-MM-DD HH:MM:SS
        :param kwargs: 其他参数，如'src' (来源，默认sina'), 'limit' (限制，默认00)
        :return: 新闻数据
        """
        if self.pro is None:
            logger.error("Tushare Pro API客户端未初始化，无法获取新闻数据")
            return []

        src = kwargs.get("src", "sina")  # 默认来源为sina
        limit = kwargs.get("limit", 100)
        news_list = []

        try:
            # 构建查询参数
            query_params = {
                "src": src,
            }

            # 添加时间范围参数
            if start_date:
                query_params["start_date"] = start_date
            if end_date:
                query_params["end_date"] = end_date

            logger.info(f"正在从Tushare Pro获取新闻数据，参数: {query_params}")

            # 获取Tushare Pro新闻数据
            df = self.pro.news(**query_params)

            if df is None or df.empty:
                logger.warning(f"Tushare Pro新闻数据为空，来源: {src}")
                return []

            logger.info(f"获取到{len(df)}条新闻数据")

            # 限制新闻数量
            df = df.head(limit)

            # 格式化新闻数据
            for _, row in df.iterrows():
                # 格式化日期
                date_val = self._format_date(row.get("datetime", row.get("pub_time", "")))

                news_item = {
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

        except Exception as e:
            logger.error(f"从Tushare Pro获取新闻数据失败? {e}", exc_info=True)
            return []

    def _format_date(self, date_str: str) -> str:
        """格式化日期字符串

        :param date_str: 日期字符串
        :return: 格式化后的日期字符串 YYYY-MM-DD HH:MM:SS
        """
        if not date_str or pd.isna(date_str):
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
            return pd.to_datetime(date_str).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError) as e:
            logger.warning(f"日期格式化失败 {date_str}, 原因: {e}")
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
        except Exception as e:
            logger.error(f"Tushare Pro客户端测试失败: {e}")
            return False
