from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd
import tushare as ts

from core.logging.log_config import get_logger
from news.analyzers.news_policy_baseloader import BaseNewsLoader

logger = get_logger(__name__)


class TushareNewsLoader(BaseNewsLoader):
    """
    Tushare Pro新闻数据加载器，实现了 BaseNewsLoader 接口。
    
    注意：此加载器需要购买Tushare Pro新闻数据权限（1000元/年）才能使用
    目前暂未购买权限，代码仅作为预留实现，待购买权限后启用
    
    支持获取历史新闻数据，需要Tushare Pro API token。
    """

    def __init__(self, token: Optional[str] = None):
        """
        初始化Tushare新闻加载器
        
        :param token: Tushare Pro API token，如果为None则尝试从配置文件获取
        """
        if token:
            self.token = token
        else:
            # 从配置文件获取token
            config_path = "config/config.json"
            try:
                import json
                with open(config_path, encoding='utf-8') as f:
                    config = json.load(f)
                self.token = config['data_sources']['tushare']['token']
                if not self.token:
                    raise ValueError("配置文件中未找到tushare token")
            except FileNotFoundError:
                raise ValueError(f"配置文件 {config_path} 不存在")
            except KeyError as e:
                raise ValueError(f"配置文件中缺少必要的键: {e}")
        
        self.pro = None
        self._initialize_api()

    def _initialize_api(self):
        """
        初始化Tushare Pro API连接
        """
        try:
            if self.token:
                ts.set_token(self.token)
            self.pro = ts.pro_api()
            logger.info("Tushare Pro API初始化成功")
        except Exception as e:
            logger.error(f"Tushare Pro API初始化失败: {e}")
            self.pro = None

    def fetch_latest_news(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, **kwargs
    ) -> List[Dict[str, Any]]:
        """
        从Tushare Pro获取新闻数据。
        
        :param start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
        :param end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
        :param kwargs: 可接受 'src' (新闻源, 默认为'sina'), 'limit' (数量, 默认为100)
        :return: 新闻数据列表
        """
        if self.pro is None:
            logger.error("Tushare Pro API未初始化，无法获取新闻数据")
            return []

        src = kwargs.get("src", "sina")  # 默认使用新浪新闻源
        limit = kwargs.get("limit", 100)
        news_list = []

        try:
            # 构建查询参数
            query_params = {
                "src": src,
            }
            
            # 如果提供了日期范围，添加到查询参数
            if start_date:
                query_params["start_date"] = start_date
            if end_date:
                query_params["end_date"] = end_date

            logger.info(f"正在从Tushare Pro获取新闻数据，参数: {query_params}")
            
            # 调用Tushare Pro新闻接口
            df = self.pro.news(**query_params)
            
            if df is None or df.empty:
                logger.warning(f"Tushare Pro新闻数据为空，源: {src}")
                return []

            logger.info(f"成功获取到 {len(df)} 条新闻数据")
            
            # 限制返回数量
            df = df.head(limit)
            
            # 处理数据格式
            for _, row in df.iterrows():
                # 处理日期格式
                date_val = self._format_date(row.get("datetime", row.get("pub_time", "")))
                
                news_item = {
                    "date": date_val,
                    "title": str(row.get("title", "无标题")).strip(),
                    "content": str(row.get("content", row.get("summary", "无内容"))).strip(),
                    "source": f"Tushare-{src}",
                    "url": str(row.get("url", "")).strip() if row.get("url") else None,
                    "category": str(row.get("category", "")).strip() if row.get("category") else None,
                }
                news_list.append(news_item)

            return news_list

        except Exception as e:
            logger.error(f"从Tushare Pro获取新闻数据时出错: {e}", exc_info=True)
            return []

    def _format_date(self, date_str: str) -> str:
        """
        格式化日期字符串
        
        :param date_str: 原始日期字符串
        :return: 格式化后的日期字符串 YYYY-MM-DD HH:MM:SS
        """
        if not date_str or pd.isna(date_str):
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        try:
            # 尝试解析不同的日期格式
            if isinstance(date_str, str):
                # 如果已经是标准格式，直接返回
                if len(date_str) == 19 and " " in date_str:
                    return date_str
                # 尝试解析其他格式
                parsed_date = pd.to_datetime(date_str)
                return parsed_date.strftime("%Y-%m-%d %H:%M:%S")
            else:
                # 如果是datetime对象
                return pd.to_datetime(date_str).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError) as e:
            logger.warning(f"日期格式化失败: {date_str}, 错误: {e}")
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def get_available_sources(self) -> List[str]:
        """
        获取可用的新闻源列表
        
        :return: 新闻源列表
        """
        # Tushare Pro支持的新闻源
        return ["sina", "10jqka", "eastmoney", "yuncaijing"]

    def test_connection(self) -> bool:
        """
        测试Tushare Pro API连接
        
        :return: 连接是否成功
        """
        if self.pro is None:
            return False
        
        try:
            # 尝试获取一条新闻数据来测试连接
            test_df = self.pro.news(src="sina", start_date="2024-01-01 00:00:00", end_date="2024-01-01 23:59:59")
            return test_df is not None
        except Exception as e:
            logger.error(f"Tushare Pro连接测试失败: {e}")
            return False
