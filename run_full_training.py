import logging
import os
import sys

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("full_training")

# 导入必要的模块
import json

from config.env_loader import config
from data.data_loader import DataLoader
from data.stock_pool_manager import StockPoolManager
from services.service_health import wait_for_services
from strategies.training_manager import TrainingManager

if __name__ == "__main__":
    logger.info("===== 开始全流程训练 =====")
    logger.info("训练数据范围: 近3年")

    # 在严格模式下，允许通过环境变量或简单开关触发服务检查
    require_services = os.getenv("REQUIRE_SERVICES", "0") == "1"
    if require_services:
        config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
        try:
            with open(config_path, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            logger.error(f"读取配置文件失败: {e}")
            sys.exit(1)
        mongodb_host = cfg.get("mongodb", {}).get("host", "localhost")
        mongodb_port = cfg.get("mongodb", {}).get("port", 27017)
        mongodb_database = cfg.get("mongodb", {}).get("database", "trading_system")
        mongodb_uri = f"mongodb://{mongodb_host}:{mongodb_port}/{mongodb_database}"
        redis_host = cfg.get("redis", {}).get("host", "localhost")
        redis_port = cfg.get("redis", {}).get("port", 6379)
        wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

    try:
        # 初始化数据加载器
        logger.info("初始化数据加载器...")
        data_loader = DataLoader(config)

        # 初始化股票池管理器
        logger.info("初始化股票池管理器...")
        stock_pool_manager = StockPoolManager(config)

        # 筛选非垃圾股票池
        logger.info("筛选非垃圾股票池...")
        stock_pool = stock_pool_manager.get_stock_pool()
        logger.info(f"股票池大小: {len(stock_pool)}只股票")

        # 初始化训练管理器
        logger.info("初始化训练管理器...")
        training_manager = TrainingManager(data_loader, stock_pool_manager)

        # 设置训练日期范围 (近3年)
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
        logger.info(f"训练日期范围: {start_date} 至 {end_date}")

        # 执行完整训练流程
        logger.info("开始一阶段训练...")
        training_manager.stage_one_training(start_date, end_date)

        logger.info("开始二阶段训练...")
        training_manager.stage_two_training(training_rounds=3)

        logger.info("===== 全流程训练完成 =====")
    except Exception as e:
        logger.error(f"训练过程中发生错误: {e!s}", exc_info=True)
        print(f"训练失败: {e!s}")
        sys.exit(1)
