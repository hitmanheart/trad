#!/usr/bin/env python3
"""
数据源集成测试脚本
用于测试从4个数据源实际拉取新闻数据的功能
"""

import logging
import os
import sys
import traceback

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, core_path)


# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def setup_mock_loggers():
    """设置mock loggers"""
    try:
        import core.logging.log_config

        def mock_logger(name):
            return logger

        core.logging.log_config.get_logger = mock_logger
    except ImportError:
        logger.warning("core.logging.log_config not found, using basic logger")


def test_akshare_news():
    """测试AkShare新闻数据加载"""
    logger.info("=== 测试AkShare新闻数据加载 ===")
    try:
        from trad_data.sources.akshare.news_loader import AkShareNewsLoader

        loader = AkShareNewsLoader()
        news_list = loader.fetch_news()
        if news_list:
            for i, news in enumerate(news_list[:3]):  # 只显示前3条
                logger.info(f"  新闻 {i + 1}: {news.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {news.get('date', '未知日期')}")
                logger.info(f"    来源: {news.get('source', '未知来源')}")
        else:
            logger.info("  未获取到AkShare新闻数据")
        return news_list
    except Exception as e:
        logger.error(f"测试AkShare新闻数据加载失败: {e}")
        traceback.print_exc()
        return []


def test_nbs_news():
    """测试国家统计局新闻数据加载"""
    logger.info("=== 测试国家统计局新闻数据加载 ===")
    try:
        from trad_data.sources.nbs.nbs_news_loader import NBSNewsLoader

        loader = NBSNewsLoader()
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)
        news_list = loader.fetch_important_news(start_date, end_date)
        if news_list:
            for i, news in enumerate(news_list[:3]):
                logger.info(f"  要闻 {i + 1}: {news.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {news.get('date', '未知日期')}")
                logger.info(f"    来源: {news.get('source', '未知来源')}")
        else:
            logger.info("  未获取到国家统计局要闻数据")

        announcement_list = loader.fetch_announcements(start_date, end_date)
        if announcement_list:
            for i, announcement in enumerate(announcement_list[:3]):
                logger.info(f"  公告 {i + 1}: {announcement.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {announcement.get('date', '未知日期')}")
                logger.info(f"    来源: {announcement.get('source', '未知来源')}")
        else:
            logger.info("  未获取到国家统计局公告数据")
        return news_list, announcement_list
    except Exception as e:
        logger.error(f"测试国家统计局新闻数据加载失败: {e}")
        traceback.print_exc()
        return [], []


def test_nda_policy():
    """测试国家数据局政策解读数据加载"""
    logger.info("=== 测试国家数据局政策解读数据加载 ===")
    try:
        from trad_data.sources.gov.nda_policy_loader import NDAPolicyLoader

        loader = NDAPolicyLoader()
        logger.info("NDAPolicyLoader 实例化成功")
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)
        policy_list = loader.fetch_policies(start_date, end_date)
        if policy_list:
            for i, policy in enumerate(policy_list[:3]):
                logger.info(f"  政策 {i + 1}: {policy.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {policy.get('date', '未知日期')}")
                logger.info(f"    来源: {policy.get('source', '未知来源')}")
        else:
            logger.info("  未获取到国家数据局政策解读数据")
        return policy_list
    except Exception as e:
        logger.error(f"测试国家数据局政策解读数据加载失败: {e}")
        traceback.print_exc()
        return []


def test_tushare_config():
    """测试Tushare配置"""
    logger.info("=== 测试Tushare配置 ===")
    try:
        from core.data.data_source.tushare_config import TushareConfig

        config = TushareConfig()
        logger.info(f"Tushare token 设置: {'是' if config.get_token() else '否'}")
        return config
    except Exception as e:
        logger.error(f"测试Tushare配置失败: {e}")
        traceback.print_exc()
        return None


def main():
    """主函数"""
    logger.info("开始数据源集成测试")
    logger.info("=" * 50)

    # 设置mock loggers
    setup_mock_loggers()

    # 测试AkShare新闻
    akshare_news = test_akshare_news()

    # 测试国家统计局新闻
    nbs_news, nbs_announcements = test_nbs_news()

    # 测试国家数据局政策解读
    nda_policies = test_nda_policy()

    # 测试Tushare配置
    tushare_config = test_tushare_config()

    logger.info("=" * 50)
    logger.info("数据源集成测试完成!")
    logger.info("总计获取数据:")
    logger.info(f"  - AkShare新闻: {len(akshare_news)}条")
    logger.info(f"  - 国家统计局要闻: {len(nbs_news)}条")
    logger.info(f"  - 国家统计局公告: {len(nbs_announcements)}条")
    logger.info(f"  - 国家数据局政策: {len(nda_policies)}条")
    logger.info(f"  - Tushare配置: {'成功' if tushare_config else '失败'}")


if __name__ == "__main__":
    main()
