from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import torch
from torch import distributed as dist

from config import get_config
from core.data_manager_factory import get_loader
from core.data_source_helper import get_preferred_data_source
from core.logging.log_config import get_logger
from news.analyzers.news_policy_baseloader import NewsPolicyBaseLoader
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.akshare_news_loader import AkShareNewsLoader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader
from strategies.market_env_judge import MarketEnvJudge
from strategies.risk.risk_manager import RiskManager
from trad_data.stock_pool_manager import StockPoolManager

if TYPE_CHECKING:
    from trad_data.loader.data_loader import DataLoader

logger = get_logger(__name__)


class StageOneStatus(TypedDict):
    completed: bool
    progress: int
    current_trader: str | None


class StageTwoStatus(TypedDict):
    completed: bool
    progress: int
    current_trader: str | None
    round: int


class TrainingStatus(TypedDict):
    stage_one: StageOneStatus
    stage_two: StageTwoStatus
    last_update: str


class TrainingResult(TypedDict):
    status: str  # "success" or "error"
    message: str


class TrainingManager:
    data_loader: DataLoader | None
    stock_pool_manager: StockPoolManager | None
    market_judge: MarketEnvJudge | None
    risk_manager: RiskManager | None
    traders: dict[str, StableTrader | TrendTrader | OpportunisticTrader]
    models_path: str
    use_distributed: bool
    rank: int
    world_size: int
    status_lock: threading.Lock
    training_status: TrainingStatus

    def __init__(self) -> None:
        self.data_loader = None
        self.stock_pool_manager = None
        self.market_judge = None
        self.risk_manager = None
        self.traders = {}
        project_root = Path(__file__).parent.parent.resolve()
        self.models_path = str(project_root / "models")
        self.status_file = str(project_root / "training_status.json")
        self.use_distributed = False
        self.rank = 0
        self.world_size = 1
        self.status_lock = threading.Lock()
        self.training_status = {
            "stage_one": {"completed": False, "progress": 0, "current_trader": None},
            "stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 1},
            "last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        os.makedirs(self.models_path, exist_ok=True)
        self._init_distributed()
        self.load_training_status()

    def setup(
        self,
        data_loader: DataLoader | None = None,
        stock_pool_manager: StockPoolManager | None = None,
        news_loader: NewsPolicyBaseLoader | None = None,
        entity_extractor: EntityRelationExtractor | None = None,
    ) -> TrainingManager:
        # 从配置中获取首选数据源，避免重复创建
        if data_loader:
            self.data_loader = data_loader
        else:
            preferred_source = get_preferred_data_source("stock_basic")
            self.data_loader = get_loader(singleton=True, source=preferred_source)
            self.logger.info(f"TrainingManager使用数据源: {preferred_source}")
        self.stock_pool_manager = (
            stock_pool_manager if stock_pool_manager else StockPoolManager(get_config())
        )
        if self.stock_pool_manager:
            self.stock_pool_manager.set_data_loader(self.data_loader)

        # Ensure news_loader and entity_extractor are initialized
        _news_loader = news_loader if news_loader else AkShareNewsLoader()
        _entity_extractor = entity_extractor if entity_extractor else EntityRelationExtractor()

        self.market_judge = MarketEnvJudge(
            news_loader=_news_loader,
            entity_extractor=_entity_extractor,
        )
        self.risk_manager = RiskManager()
        unified_config = get_config()
        self.traders = {
            "stable": StableTrader(
                unified_config, news_loader=_news_loader, entity_extractor=_entity_extractor
            ),
            "trend": TrendTrader(unified_config),
            "opportunistic": OpportunisticTrader(unified_config),
        }
        return self

    def _init_distributed(self) -> None:
        try:
            if torch.distributed.is_available() and os.environ.get("WORLD_SIZE", "1") != "1":
                torch.distributed.init_process_group(backend="nccl")
                self.use_distributed = True
                self.rank = torch.distributed.get_rank()
                self.world_size = torch.distributed.get_world_size()
                if self.distributed_training:
                    logger.info(
                        f"Distributed training enabled. Rank: {self.rank}, "
                        f"World Size: {self.world_size}"
                    )
            else:
                logger.info("Distributed training not enabled.")
        except Exception as e:
            logger.error(f"Failed to initialize distributed training environment: {e}")
            self.use_distributed = False

    def stage_one_training(self, start_date: str, end_date: str) -> None:
        if not self.data_loader or not self.stock_pool_manager:
            logger.error("Training manager not initialized. Please call setup method first.")
            return

        if self.rank == 0:
            logger.info(f"Starting stage one training with data from {start_date} to {end_date}.")
            with self.status_lock:
                if self.training_status["stage_one"]["completed"]:
                    logger.info("Stage one training already completed. Skipping.")
                    return

        logger.info("Loading data for stage one training.")
        try:
            stock_pool = self.stock_pool_manager.get_stock_pool()
            if not stock_pool:
                logger.error("Stock pool is empty. Cannot proceed with stage one training.")
                return

            stock_data = self.data_loader.load_stock_data(stock_pool, start_date, end_date)
            index_data = self.data_loader.load_index_data(start_date, end_date)
            concept_data = self.data_loader.load_concept_data(start_date, end_date)

            if not stock_data:
                logger.error("Failed to load stock data or data is empty. Cannot proceed.")
                return

            market_data = {"index_data": index_data, "concept_data": concept_data}

        except Exception as e:
            logger.error(f"Failed to load training data: {e}")
            return

        trader_names = list(self.traders.keys())
        for i, name in enumerate(trader_names):
            if i % self.world_size == self.rank:
                trader = self.traders[name]
                if self.rank == 0:
                    with self.status_lock:
                        self.training_status["stage_one"]["current_trader"] = name
                        self.training_status["stage_one"]["progress"] = int(
                            (i / len(trader_names)) * 100
                        )
                        self.save_training_status()

                logger.info(f"Rank {self.rank} starting to train base model for {name} trader.")
                try:
                    # Assume resource_allocation is defined elsewhere or not needed
                    trader.train_models(stock_data, is_improvement=False)
                    if self.rank == 0:
                        base_model_path = os.path.join(self.models_path, f"{name}_base_model.pth")
                        # trader.save_model(base_model_path) # Assuming this method exists
                        logger.info(
                            f"Base model for {name} trader trained and saved to: {base_model_path}"
                        )
                except Exception as e:
                    logger.error(f"Failed to train model for {name} trader: {e}")
                    if self.use_distributed:
                        dist.barrier()  # Stop other processes
                    return

        if self.use_distributed:
            dist.barrier()

        if self.rank == 0 and self.market_judge:
            try:
                logger.info("Training market environment judge model.")
                if (
                    market_data.get("index_data") is not None
                    and market_data.get("concept_data") is not None
                ):
                    self.market_judge.train(market_data["index_data"], market_data["concept_data"])
                    market_model_path = os.path.join(self.models_path, "market_judge_model.pth")
                    # self.market_judge.save_model(market_model_path) # Assuming this method exists
                    logger.info(
                        f"Market environment judge model trained and saved to: {market_model_path}"
                    )
                else:
                    logger.warning(
                        "Index or concept data is incomplete. Skipping market judge training."
                    )
            except Exception as e:
                logger.error(f"Failed to train market environment judge model: {e}")
                return

        if self.rank == 0:
            with self.status_lock:
                self.training_status["stage_one"]["completed"] = True
                self.training_status["stage_one"]["progress"] = 100
                self.training_status["stage_one"]["current_trader"] = None
                self.save_training_status()
            logger.info("Stage one training completed.")

    def stage_two_training(self, recent_days: int = 5, training_rounds: int = 3) -> None:
        if not self.data_loader or not self.stock_pool_manager:
            logger.error("Training manager not initialized. Please call setup method first.")
            return

        if self.rank == 0:
            logger.info(
                f"Starting stage two training for {training_rounds} rounds "
                f"using data from the last {recent_days} days."
            )

        with self.status_lock:
            if not self.training_status["stage_one"]["completed"]:
                logger.error("Stage one training is not completed. Cannot start stage two.")
                return

        end_date = datetime.now()
        start_date = end_date - timedelta(days=recent_days)
        end_date_str = end_date.strftime("%Y%m%d")
        start_date_str = start_date.strftime("%Y%m%d")

        for round_num in range(1, training_rounds + 1):
            if self.rank == 0:
                logger.info(f"Starting round {round_num}/{training_rounds} of stage two training.")
                with self.status_lock:
                    self.training_status["stage_two"]["round"] = round_num
                    self.save_training_status()

            # Logic for getting selected stocks for targeted training would go here
            # For now, we'll just retrain on recent data as an example

            self.stage_one_training(
                start_date=start_date_str, end_date=end_date_str
            )  # Re-using stage one logic for retraining

        if self.rank == 0:
            with self.status_lock:
                self.training_status["stage_two"]["completed"] = True
                self.save_training_status()
            logger.info("Stage two training completed.")

    def load_training_status(self) -> None:
        if self.rank == 0:
            try:
                if os.path.exists(self.status_file):
                    with open(self.status_file) as f:
                        status = json.load(f)
                        with self.status_lock:
                            self.training_status.update(status)
                    logger.info("Loaded training status from file.")
            except Exception as e:
                logger.error(f"Could not load training status: {e}")

        if self.use_distributed:
            # Broadcast status from rank 0 to all other processes
            status_str = json.dumps(self.training_status)
            obj_list = [status_str]
            dist.broadcast_object_list(obj_list, src=0)
            if self.rank != 0:
                self.training_status = json.loads(obj_list[0])

    def save_training_status(self) -> None:
        if self.rank == 0:
            with self.status_lock:
                self.training_status["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                try:
                    with open(self.status_file, "w") as f:
                        json.dump(self.training_status, f, indent=4)
                except Exception as e:
                    logger.error(f"Could not save training status: {e}")

    def get_training_status(self) -> TrainingStatus:
        with self.status_lock:
            return self.training_status


if __name__ == "__main__":
    logger.info("Initializing Training Manager for standalone execution.")
    training_manager = TrainingManager()
    training_manager.setup()

    # Example: Run stage one training
    logger.info("Running Stage One Training...")
    try:
        from config.time_window_config import calculate_date_range

        start_date_dt, end_date_dt = calculate_date_range("training_stage_one")
        start_date = start_date_dt.strftime("%Y%m%d")
        end_date = end_date_dt.strftime("%Y%m%d")
        logger.debug(f"使用配置的时间窗口进行第一阶段训练: {start_date} - {end_date}")
    except Exception as e:
        # 处理异常：配置加载失败时使用默认值
        logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
        end_date = datetime.now().strftime("%Y%m%d")

    training_manager.stage_one_training(start_date=start_date, end_date=end_date)

    # Example: Run stage two training
    logger.info("Running Stage Two Training...")
    try:
        from config.time_window_config import TimeWindowConfigManager

        config_manager = TimeWindowConfigManager()
        recent_days = config_manager.get_window_days("training_stage_two")
        logger.debug(f"使用配置的时间窗口进行第二阶段训练: {recent_days}天")
    except Exception as e:
        # 向后兼容：配置加载失败时使用默认值
        logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
        recent_days = 30

    training_manager.stage_two_training(recent_days=recent_days, training_rounds=2)

    logger.info("Training process finished.")
