#!/usr/bin/env python3
"""
数据源集成测试脚本
用于测试从4个数据源实际拉取新闻数据的功能
"""

import logging
import os
import sys

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径
project_path = "/app" if os.path.exists("/app") else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_path)

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def mock_logger(name):
    """创建一个简单的mock logger"""
    return logger


def setup_mock_loggers():
    """设置mock loggers"""
    import core.logging.log_config

    core.logging.log_config.get_logger = mock_logger


def test_akshare_news():
    """测试AkShare新闻数据加载"""
    logger.info("=== 测试AkShare新闻数据加载 ===")
    try:
        from trad_data.sources.akshare.news_loader import AkShareNewsLoader

        loader = AkShareNewsLoader()
        logger.info("AkShareNewsLoader 实例化成功")

        # 获取市场级新闻
        news_list = loader.fetch_news_data(symbol="all", limit=3)
        logger.info(f"AkShare市场级新闻数量: {len(news_list)}")

        if news_list:
            for i, news in enumerate(news_list):
                logger.info(f"  新闻 {i + 1}: {news.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {news.get('date', '未知日期')}")
                logger.info(f"    来源: {news.get('source', '未知来源')}")
        else:
            logger.info("  未获取到AkShare新闻数据")

        return news_list
    except Exception as e:
        logger.error(f"测试AkShare新闻数据加载失败: {e}")
        import traceback

        traceback.print_exc()
        return []


def test_nbs_news():
    """测试国家统计局新闻数据加载"""
    logger.info("=== 测试国家统计局新闻数据加载 ===")
    try:
        from news.loaders.nbs_news_loader import NBSNewsLoader

        loader = NBSNewsLoader()
        logger.info("NBSNewsLoader 实例化成功")

        # 获取最近30天的新闻
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        # 获取要闻
        news_list = loader.fetch_news(start_date=start_date, end_date=end_date, limit=3)
        logger.info(f"国家统计局要闻数量: {len(news_list)}")

        if news_list:
            for i, news in enumerate(news_list):
                logger.info(f"  要闻 {i + 1}: {news.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {news.get('date', '未知日期')}")
                logger.info(f"    来源: {news.get('source', '未知来源')}")
        else:
            logger.info("  未获取到国家统计局要闻数据")

        # 获取公告
        announcement_list = loader.fetch_announcements(start_date=start_date, end_date=end_date, limit=3)
        logger.info(f"国家统计局公告数量: {len(announcement_list)}")

        if announcement_list:
            for i, announcement in enumerate(announcement_list):
                logger.info(f"  公告 {i + 1}: {announcement.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {announcement.get('date', '未知日期')}")
                logger.info(f"    来源: {announcement.get('source', '未知来源')}")

        return news_list, announcement_list
    except Exception as e:
        logger.error(f"测试国家统计局新闻数据加载失败: {e}")
        import traceback

        traceback.print_exc()
        return [], []


def test_nda_policy():
    """测试国家数据局政策解读数据加载"""
    logger.info("=== 测试国家数据局政策解读数据加载 ===")
    try:
        from news.loaders.nda_policy_loader import NDAPolicyLoader

        loader = NDAPolicyLoader()
        logger.info("NDAPolicyLoader 实例化成功")

        # 获取最近30天的政策解读
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        policy_list = loader.fetch_policy_interpretations(start_date=start_date, end_date=end_date, limit=3)
        logger.info(f"国家数据局政策解读数量: {len(policy_list)}")

        if policy_list:
            for i, policy in enumerate(policy_list):
                logger.info(f"  政策 {i + 1}: {policy.get('title', '无标题')[:50]}...")
                logger.info(f"    日期: {policy.get('date', '未知日期')}")
                logger.info(f"    来源: {policy.get('source', '未知来源')}")
        else:
            logger.info("  未获取到国家数据局政策解读数据")

        return policy_list
    except Exception as e:
        logger.error(f"测试国家数据局政策解读数据加载失败: {e}")
        import traceback

        traceback.print_exc()
        return []


def test_tushare_config():
    """测试Tushare配置"""
    logger.info("=== 测试Tushare配置 ===")
    try:
        from trad_data.sources.tushare.tushare_config import TushareConfig

        config = TushareConfig()
        logger.info("TushareConfig 实例化成功")
        logger.info(f"Tushare token 设置: {'是' if config.token else '否'}")
        return config
    except Exception as e:
        logger.error(f"测试Tushare配置失败: {e}")
        import traceback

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
