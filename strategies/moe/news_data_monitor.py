#!/usr/bin/env python3
"""新闻数据质量监控模块
评估新闻数据的完整性、时效性和相关性，为MoE系统提供数据质量保障
"""

import logging
import re
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class NewsDataQualityMonitor:
    """新闻数据质量监控器

    评估新闻数据质量，包括完整性、时效性和相关性检查
    """

    def __init__(self, config: dict[str, Any]):
        """初始化质量监控器

        Args:
            config: 配置字典，包含质量阈值等参数

        """
        self.config = config
        self.quality_threshold = config.get("quality_threshold", 0.7)
        self.timeliness_hours = config.get("timeliness_hours", 24)
        self.min_content_length = config.get("min_content_length", 50)
        self.required_fields = config.get("required_fields", ["title", "content", "published_at"])

        # 相关性关键词（可从配置文件加载）
        self.relevance_keywords = config.get(
            "relevance_keywords",
            [
                "股票",
                "交易",
                "投资",
                "市场",
                "金融",
                "证券",
                "基金",
                "期货",
                "涨跌",
                "收益",
                "风险",
                "政策",
                "监管",
                "上市",
                "财报",
                "业绩",
            ],
        )

        logger.info(f"新闻数据质量监控器初始化完成，质量阈值: {self.quality_threshold}")

    def assess_news_quality(self, news_data: dict[str, Any]) -> float:
        """评估新闻数据质量

        Args:
            news_data: 新闻数据字典

        Returns:
            质量评分 (0.0-1.0)

        """
        if not news_data:
            return 0.0

        try:
            # 检查数据完整性
            completeness = self._check_completeness(news_data)

            # 检查数据时效性
            timeliness = self._check_timeliness(news_data)

            # 检查数据相关性
            relevance = self._check_relevance(news_data)

            # 综合评分（可调整权重）
            quality_score = completeness * 0.4 + timeliness * 0.3 + relevance * 0.3

            logger.debug(
                f"新闻质量评估: 完整性={completeness:.2f}, "
                f"时效性={timeliness:.2f}, 相关性={relevance:.2f}, "
                f"综合评分={quality_score:.2f}"
            )

            return quality_score

        except Exception as e:
            logger.error(f"评估新闻数据质量时发生错误: {e}")
            return 0.0

    def should_use_news_data(self, news_data: dict[str, Any]) -> bool:
        """判断是否应该使用新闻数据

        Args:
            news_data: 新闻数据字典

        Returns:
            是否使用该新闻数据

        """
        if "quality_score" in news_data:
            try:
                quality_score = float(news_data["quality_score"])
            except Exception:
                quality_score = 0.0
        else:
            quality_score = self.assess_news_quality(news_data)
        should_use = quality_score >= self.quality_threshold

        if not should_use:
            logger.warning(
                f"新闻数据质量不足 (评分: {quality_score:.2f}, "
                f"阈值: {self.quality_threshold}), 将被过滤",
            )

        return should_use

    def batch_assess_quality(self, news_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """批量评估新闻数据质量

        Args:
            news_list: 新闻数据列表

        Returns:
            包含质量评分的新闻数据列表

        """
        assessed_news = []

        for news_item in news_list:
            quality_score = self.assess_news_quality(news_item)
            news_with_quality = news_item.copy()
            news_with_quality["quality_score"] = quality_score
            news_with_quality["quality_passed"] = quality_score >= self.quality_threshold
            assessed_news.append(news_with_quality)

        passed_count = sum(1 for item in assessed_news if item["quality_passed"])
        logger.info(f"批量质量评估完成: {passed_count}/{len(news_list)} 条新闻通过质量检查")

        return assessed_news

    def _check_completeness(self, news_data: dict[str, Any]) -> float:
        """检查数据完整性

        Args:
            news_data: 新闻数据字典

        Returns:
            完整性评分 (0.0-1.0)

        """
        if not news_data:
            return 0.0

        # 检查必需字段
        missing_fields = []
        for field in self.required_fields:
            if field not in news_data or not news_data[field]:
                missing_fields.append(field)

        # 基础完整性评分
        field_completeness = (len(self.required_fields) - len(missing_fields)) / len(
            self.required_fields
        )

        # 检查内容长度
        content = news_data.get("content", "")
        content_completeness = (
            1.0
            if len(content) >= self.min_content_length
            else len(content) / self.min_content_length
        )

        # 检查标题质量
        title = news_data.get("title", "")
        title_completeness = 1.0 if len(title) >= 10 else len(title) / 10

        # 综合完整性评分
        completeness = (
            field_completeness * 0.5 + content_completeness * 0.3 + title_completeness * 0.2
        )

        return min(completeness, 1.0)

    def _check_timeliness(self, news_data: dict[str, Any]) -> float:
        """检查数据时效性

        Args:
            news_data: 新闻数据字典

        Returns:
            时效性评分 (0.0-1.0)

        """
        published_at = news_data.get("published_at")
        if not published_at:
            return 0.0

        try:
            # 尝试解析发布时间
            if isinstance(published_at, str):
                # 支持多种时间格式
                for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"]:
                    try:
                        publish_time = datetime.strptime(published_at, fmt)
                        break
                    except ValueError:
                        continue
                else:
                    logger.warning(f"无法解析发布时间格式: {published_at}")
                    return 0.5  # 给予中等评分
            elif isinstance(published_at, datetime):
                publish_time = published_at
            else:
                return 0.0

            # 计算时间差
            now = datetime.now()
            time_diff = now - publish_time
            hours_old = time_diff.total_seconds() / 3600

            # 时效性评分：越新越好，超过设定小时数后线性衰减
            if hours_old <= 0:
                return 1.0
            if hours_old <= self.timeliness_hours:
                return 1.0 - (hours_old / self.timeliness_hours) * 0.5  # 最多扣50%
            # 超过时效性要求，但仍给予基础分
            return max(
                0.1,
                0.5 - (hours_old - self.timeliness_hours) / (self.timeliness_hours * 2),
            )

        except Exception as e:
            logger.error(f"检查时效性时发生错误: {e}")
            return 0.5

    def _check_relevance(self, news_data: dict[str, Any]) -> float:
        """检查数据相关性

        Args:
            news_data: 新闻数据字典

        Returns:
            相关性评分 (0.0-1.0)

        """
        title = news_data.get("title", "")
        content = news_data.get("content", "")

        if not title and not content:
            return 0.0

        # 合并标题和内容进行关键词匹配
        text = f"{title} {content}".lower()

        # 计算关键词匹配度
        matched_keywords = 0
        for keyword in self.relevance_keywords:
            if keyword.lower() in text:
                matched_keywords += 1

        # 基础相关性评分
        keyword_relevance = min(matched_keywords / max(len(self.relevance_keywords) * 0.1, 1), 1.0)

        # 检查是否包含股票代码或公司名称
        stock_code_pattern = r"\b\d{6}\b|\b[A-Z]{2,4}\b"  # 简单的股票代码模式
        has_stock_info = bool(re.search(stock_code_pattern, text))
        stock_relevance = 0.3 if has_stock_info else 0.0

        # 检查财经相关词汇密度
        financial_words = ["财经", "经济", "金融", "投资", "股市", "基金", "债券", "期货", "外汇"]
        financial_count = sum(1 for word in financial_words if word in text)
        financial_density = min(financial_count / 20, 0.3)  # 最多贡献30%

        # 综合相关性评分
        relevance = keyword_relevance * 0.5 + stock_relevance + financial_density

        return min(relevance, 1.0)

    def get_quality_report(self, news_list: list[dict[str, Any]]) -> dict[str, Any]:
        """生成质量报告

        Args:
            news_list: 新闻数据列表

        Returns:
            质量报告字典

        """
        if not news_list:
            return {
                "total_count": 0,
                "passed_count": 0,
                "pass_rate": 0.0,
                "avg_quality_score": 0.0,
                "quality_distribution": {},
            }

        assessed_news = self.batch_assess_quality(news_list)

        total_count = len(assessed_news)
        passed_count = sum(1 for item in assessed_news if item["quality_passed"])
        pass_rate = passed_count / total_count if total_count > 0 else 0.0

        quality_scores = [item["quality_score"] for item in assessed_news]
        avg_quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0

        # 质量分布统计
        quality_distribution = {
            "excellent": sum(1 for score in quality_scores if score >= 0.9),
            "good": sum(1 for score in quality_scores if 0.7 <= score < 0.9),
            "fair": sum(1 for score in quality_scores if 0.5 <= score < 0.7),
            "poor": sum(1 for score in quality_scores if score < 0.5),
        }

        report = {
            "total_count": total_count,
            "passed_count": passed_count,
            "pass_rate": pass_rate,
            "avg_quality_score": avg_quality_score,
            "quality_distribution": quality_distribution,
            "timestamp": datetime.now().isoformat(),
        }

        logger.info(f"质量报告生成完成: 通过率={pass_rate:.2%}, 平均评分={avg_quality_score:.2f}")

        return report
