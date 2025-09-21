import logging
import os
import sys

# éç½®æ¥å
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# å°é¹ç®æ ¹ç®å½æ·»å å?sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)
logger.info(f"Current sys.path: {sys.path}")

try:
    logger.info("Attempting to import DataProcessor directly...")
    from data.data_processor import DataProcessor

    _ = DataProcessor  # 防止未使用导入警告

    logger.info("Successfully imported DataProcessor directly.")
except ImportError as e:
    logger.error(f"Failed to import DataProcessor directly: {e}", exc_info=True)

try:
    logger.info("Attempting to import MarketEnvJudge...")
    from strategies.market_env_judge import MarketEnvJudge

    _ = MarketEnvJudge  # 防止未使用导入警告

    logger.info("Successfully imported MarketEnvJudge.")
except ImportError as e:
    logger.error(f"Failed to import MarketEnvJudge: {e}", exc_info=True)

try:
    logger.info("Attempting to import DynamicParameterAdjuster...")
    from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster

    _ = DynamicParameterAdjuster  # 防止未使用导入警告

    logger.info("Successfully imported DynamicParameterAdjuster.")
except ImportError as e:
    logger.error(f"Failed to import DynamicParameterAdjuster: {e}", exc_info=True)

logger.info("Debug script finished.")
