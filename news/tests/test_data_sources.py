"""
数据源测试脚本
用于测试从多个数据源拉取新闻数据的功能。
"""

import logging
import os
import sys
from datetime import datetime, timedelta

# 添加项目根目录到Python路径, 确保可以导入项目模块
sys.path.append(
    "/app"
    if os.path.exists("/app")
    else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_akshare_news():
    """测试AkShare新闻数据加载"""
    logger.info("=== 测试AkShare新闻数据加载 ===")
    try:
        from news.loaders.akshare_news_loader import AkShareNewsLoader

        loader = AkShareNewsLoader()
        news_list = loader.fetch_latest_news()
        if news_list:
            logger.info(f"成功获取 {len(news_list)} 条AkShare新闻数据")
            for i, news in enumerate(news_list[:3]):
                logger.info(f"  新闻 {i + 1}: {news.get('title', '')[:50]}...")
                logger.info(f"    日期: {news.get('date')}")
        else:
            logger.info("未获取到AkShare新闻数据")
        return news_list
    except Exception as e:
        logger.error(f"测试AkShare新闻数据加载失败: {e}", exc_info=True)
        return []


def test_tushare_news():
    """测试Tushare新闻数据加载"""
    logger.info("=== 测试Tushare新闻数据加载 ===")
    try:
        from trad_data.sources.tushare.tushare_loader import TushareLoader

        token = os.getenv("TUSHARE_TOKEN")
        if not token:
            logger.warning("未设置TUSHARE_TOKEN环境变量，跳过Tushare测试")
            return []

        loader = TushareLoader(api_token=token)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=3)
        news_df = loader.get_news(
            start_date=start_date.strftime("%Y%m%d"), end_date=end_date.strftime("%Y%m%d")
        )

        if not news_df.empty:
            logger.info(f"成功获取 {len(news_df)} 条Tushare新闻数据")
            return news_df.to_dict("records")
        else:
            logger.info("未获取到Tushare新闻数据")
            return []
    except Exception as e:
        logger.error(f"测试Tushare新闻数据加载失败: {e}", exc_info=True)
        return []


def test_nbs_news():
    """测试国家统计局新闻数据加载"""
    logger.info("=== 测试国家统计局新闻数据加载 ===")
    try:
        from news.loaders.nbs_news_loader import NBSNewsLoader

        loader = NBSNewsLoader()
        news_list, announcement_list = loader.fetch_latest_news()
        if news_list:
            logger.info(f"成功获取 {len(news_list)} 条国家统计局要闻")
        else:
            logger.info("未获取到国家统计局要闻数据")

        if announcement_list:
            logger.info(f"成功获取 {len(announcement_list)} 条国家统计局公告")
        else:
            logger.info("未获取到国家统计局公告数据")
        return news_list, announcement_list
    except Exception as e:
        logger.error(f"测试国家统计局新闻数据加载失败: {e}", exc_info=True)
        return [], []


def test_nda_policy():
    """测试国家数据局政策解读数据加载"""
    logger.info("=== 测试国家数据局政策解读数据加载 ===")
    try:
        from news.loaders.nda_policy_loader import NDAPolicyLoader

        loader = NDAPolicyLoader()
        policy_list = loader.fetch_latest_policies()
        if policy_list:
            logger.info(f"成功获取 {len(policy_list)} 条国家数据局政策解读数据")
        else:
            logger.info("未获取到国家数据局政策解读数据")
        return policy_list
    except Exception as e:
        logger.error(f"测试国家数据局政策解读数据加载失败: {e}", exc_info=True)
        return []


def main():
    """主函数，执行所有数据源测试"""
    logger.info("开始测试数据源的新闻拉取功能")
    logger.info("=" * 50)

    akshare_news = test_akshare_news()
    logger.info("-" * 50)

    tushare_news = test_tushare_news()
    logger.info("-" * 50)

    nbs_news, nbs_announcements = test_nbs_news()
    logger.info("-" * 50)

    nda_policies = test_nda_policy()
    logger.info("-" * 50)

    logger.info("=" * 50)
    logger.info("测试完成!")
    logger.info("总计获取数据:")
    logger.info(f"  - AkShare 新闻: {len(akshare_news)}条")
    logger.info(f"  - Tushare 新闻: {len(tushare_news)}条")
    logger.info(f"  - 国家统计局要闻: {len(nbs_news)}条")
    logger.info(f"  - 国家统计局公告: {len(nbs_announcements)}条")
    logger.info(f"  - 国家数据局政策: {len(nda_policies)}条")
    logger.info("=" * 50)


if __name__ == "__main__":
    main()
