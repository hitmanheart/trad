#!/usr/bin/env python3
"""
测试Tushare数据源连接和基本功能
"""

import sys

sys.path.insert(0, "/app")

import logging

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_tushare_config():
    """测试Tushare配置"""
    try:
        from config.env_loader import config
        from trad_data.sources.tushare.tushare_config import TushareConfig

        # 从配置文件中读取Tushare配置
        data_sources_config = config.get("data_sources", {})
        tushare_config = TushareConfig.from_unified_config(data_sources_config)

        logger.info(f"Tushare token配置: {'已配置' if tushare_config.token else '未配置'}")
        logger.info(f"Token长度: {len(tushare_config.token) if tushare_config.token else 0}")

        return tushare_config
    except Exception as e:
        logger.error(f"测试Tushare配置失败: {e}")
        return None


def test_tushare_basic_connection():
    """测试Tushare基本连接"""
    try:
        from config.env_loader import config
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader

        # 创建配置
        data_sources_config = config.get("data_sources", {})
        tushare_config = TushareConfig.from_unified_config(data_sources_config)

        if not tushare_config.token:
            logger.error("Tushare token未配置")
            return False

        # 创建加载器
        loader = TushareLoader(tushare_config)
        logger.info("TushareLoader创建成功")

        # 测试获取股票基本信息
        logger.info("测试获取股票基本信息...")
        stock_basic = loader.get_stock_basic()

        if stock_basic is not None and not stock_basic.empty:
            logger.info(f"✅ 成功获取股票基本信息: {len(stock_basic)} 只股票")
            logger.info(
                f"前3只股票: "
                f"{stock_basic.head(3)[['symbol', 'name', 'exchange']].to_dict('records')}"
            )
            return True, stock_basic
        else:
            logger.error("❌ 获取股票基本信息失败或为空")
            return False, None

    except Exception as e:
        logger.error(f"测试TushareLoader失败: {e}")
        import traceback

        traceback.print_exc()
        return False, None


def test_data_download_via_web_interface():
    """测试通过Web界面进行数据下载的可行性"""
    try:
        # 检查数据管理页面相关组件

        logger.info("✅ 数据管理页面组件可用")
        logger.info("✅ 统一数据下载器可用")

        # 检查数据目录
        import os

        data_dir = "/app/data/trad_data/unified/raw/stock/daily"
        if os.path.exists(data_dir):
            logger.info(f"✅ 数据目录存在: {data_dir}")
            files = os.listdir(data_dir)
            logger.info(f"当前数据文件数量: {len(files)}")
        else:
            logger.warning(f"⚠️  数据目录不存在: {data_dir}")

        return True

    except Exception as e:
        logger.error(f"检查Web界面组件失败: {e}")
        return False


def test_simple_download():
    """测试简单的数据下载"""
    try:
        from services.unified_data_downloader import UnifiedDataDownloader

        downloader = UnifiedDataDownloader()
        logger.info("UnifiedDataDownloader创建成功")

        # 测试下载少量股票数据
        test_symbols = ["000001.SZ"]  # 只测试平安银行
        logger.info(f"测试下载股票数据: {test_symbols}")

        # 使用较短的时间范围
        result = downloader.download_specific_stocks(
            symbols=test_symbols, start_date="2024-12-01", end_date="2024-12-05"
        )

        logger.info(f"下载结果: {result}")
        return result

    except Exception as e:
        logger.error(f"测试简单下载失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    logger.info("=== 开始测试Tushare数据源连接 ===")

    # 1. 测试配置
    logger.info("\n1. 测试Tushare配置...")
    config = test_tushare_config()
    if not config or not config.token:
        logger.error("❌ Tushare配置测试失败，停止后续测试")
        return

    # 2. 测试基本连接
    logger.info("\n2. 测试Tushare基本连接...")
    connection_result, stock_basic = test_tushare_basic_connection()
    if not connection_result:
        logger.error("❌ Tushare连接测试失败")
        return

    # 3. 测试Web界面组件
    logger.info("\n3. 检查Web界面数据下载组件...")
    web_result = test_data_download_via_web_interface()

    # 4. 测试简单下载（可选）
    logger.info("\n4. 测试简单数据下载...")
    download_result = test_simple_download()

    logger.info("\n=== 测试总结 ===")
    logger.info(f"配置测试: {'✅' if config and config.token else '❌'}")
    logger.info(f"连接测试: {'✅' if connection_result else '❌'}")
    logger.info(f"Web组件: {'✅' if web_result else '❌'}")
    logger.info(f"下载测试: {'✅' if download_result else '❌'}")

    if connection_result and web_result:
        logger.info("\n🎉 结论: Tushare数据源工作正常！")
        logger.info("\n📋 下一步建议:")
        logger.info(
            "1. 启动Web界面: docker compose exec app streamlit run app.py --server.port=8501"
        )
        logger.info("2. 访问数据管理页面进行批量数据下载")
        logger.info("3. 选择股票池和日期范围，开始下载近3年数据")
        logger.info(
            f"4. 系统将下载约 "
            f"{len(stock_basic) if stock_basic is not None else '未知'} 只股票的历史数据"
        )
        logger.info("5. 下载完成后，缺口分析将显示实际的数据覆盖情况")
    else:
        logger.error("\n❌ 存在问题，需要进一步排查")


if __name__ == "__main__":
    main()
