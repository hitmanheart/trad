from __future__ import annotations

import json
import os
import threading

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
import pandas as pd

from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader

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
status: str  # "success" 或 "error"
message: str


import torch

from torch import distributed as dist

from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader
from strategies.market_env_judge import MarketEnvJudge
from strategies.risk.risk_manager import RiskManager
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager


                    # 定义常量（基于仓库根路径）


                    class TrainingManager:
                        # 类型注解，帮助pyright识别属性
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
                            # 延迟初始化，通过setup方法进行初始化
                            self.data_loader: DataLoader | None = None
                            self.stock_pool_manager: StockPoolManager | None = None
                            self.market_judge: MarketEnvJudge | None = None
                            self.risk_manager: RiskManager | None = None
                            self.traders: dict[str, StableTrader | TrendTrader | OpportunisticTrader] = {}
                            self.use_distributed: bool = False
                            self.rank: int = 0
                            self.world_size: int = 1
                            self.status_lock: threading.Lock = threading.Lock()
                            self.training_status: TrainingStatus = {
"stage_one": {"completed": False, "progress": 0, "current_trader": None},
"stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 1},
"last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
}
                            # 创建模型保存目录
                            os.makedirs(self.models_path, exist_ok=True)
                            # 初始化分布式环境
self._init_distributed()
                            # 加载训练状态
self.load_training_status()

                            def setup(
                                self, data_loader: DataLoader | None = None, stock_pool_manager: StockPoolManager | None = None
) -> TrainingManager:
"""
设置训练管理器
:param data_loader: 数据加载器
:param stock_pool_manager: 股票池管理器
"""
                                    self.data_loader = data_loader if data_loader else DataLoader()
                                    self.stock_pool_manager = (
stock_pool_manager if stock_pool_manager else StockPoolManager(ConfigManager.get_instance())
)
                                    # 为StockPoolManager设置DataLoader实例
self.stock_pool_manager.set_data_loader(self.data_loader)
                                    self.market_judge = MarketEnvJudge()  # 替换
                                    self.risk_manager = RiskManager()

from config.config_manager import get_config


                                    self.traders = {
"trend": TrendTrader(unified_config),
"opportunistic": OpportunisticTrader(unified_config),
}
return self

                                    def _init_distributed(self) -> None:
"""
初始化分布式训练环境
"""
                                        try:
                                            if torch.distributed.is_available() and os.environ.get("WORLD_SIZE", "1") != "1":
                                                torch.distributed.init_process_group(backend="nccl")
                                                self.use_distributed = True
                                                self.rank = torch.distributed.get_rank()
                                                self.world_size = torch.distributed.get_world_size()
                                            else:
logger.info("未启用分布式训练")
                                                except Exception as e:
logger.error(f"初始化分布式训练环境失败: {e}")
                                                    self.use_distributed = False

"""
一阶段训练：使用历史数据训练基础模型，支持分布式训练
:param end_date: 结束日期
"""
                                                        # 确保已初始化
                                                        if not self.data_loader or not self.stock_pool_manager:
logger.error("训练管理器未初始化，请先调用setup方法")
return

                                                            # 只有主进程记录日志和更新状态
                                                            if self.rank == 0:
logger.info(f"开始一阶段训练，使用{start_date}至{end_date}的数据")

                                                                # 检查是否有未完成的训练
                                                                with self.status_lock:
logger.info("一阶段训练已经完成，跳过")
return

                                                                        # 优化资源分配
logger.info("加载一阶段训练数据")
                                                                            try:
                                                                                # 获取股票池
logger.error("股票池为空，无法进行一阶段训练")
return

                                                                                    # 加载股票数据
                                                                                        try:
                                                                                                except Exception as e:
logger.error(f"加载股票{ts_code}数据失败: {e}")

                                                                                                    if not stock_data:
logger.error("加载股票数据失败或数据为空，无法进行一阶段训练")
return

                                                                                                        # 加载指数数据
logger.error(f"加载训练数据失败: {e}")
return

                                                                                                            # 分布式环境下，广播股票数据和市场数据
                                                                                                            if self.use_distributed:
                                                                                                                stock_data, market_data = data_to_broadcast
                                                                                                                if stock_data is None or stock_data.empty:
return

                                                                                                                    # 获取交易员列表和总数
logger.info(f"从交易员 {trader_names[start_index]} 开始训练")

                                                                                                                                # 分布式训练模式下，每个进程负责训练不同的交易员
                                                                                                                                    # 将任务均分给各个进程
                                                                                                                                        if self.rank == 0:
                                                                                                                                            with self.status_lock:
                                                                                                                                                self.training_status["stage_one"]["current_trader"] = name
                                                                                                                                                # 计算进度
self.save_training_status()

logger.info(f"开始训练{name}交易员基础模型")
                                                                                                                                                try:
                                                                                                                                                    # 训练交易员模型
                                                                                                                                                    trader.train_models(stock_data, is_improvement=False, **resource_allocation)
                                                                                                                                                    # 保存基础模型 (仅主进程)
                                                                                                                                                    if self.rank == 0:
logger.info(f"{name}交易员基础模型训练完成并保存至: {base_model_path}")
                                                                                                                                                        except Exception as e:
logger.error(f"{name}交易员模型训练失败: {e}")
                                                                                                                                                            # 在分布式环境中，如果一个进程失败，所有进程都应该停止
                                                                                                                                                            if self.use_distributed:
                                                                                                                                                                # 这里可以实现一个信号机制来通知其他进程停止
pass
return  # 发生错误时停止训练

                                                                                                                                                                # 等待所有进程完成交易员训练
                                                                                                                                                                if self.use_distributed:
dist.barrier()

                                                                                                                                                                    # 训练市场环境官模型 (仅主进程)
                                                                                                                                                                    if self.rank == 0 and market_data:
                                                                                                                                                                        try:
logger.info("开始训练市场环境官模型")
                                                                                                                                                                            # 训练模型
                                                                                                                                                                            if market_data.get("index_data") is not None and market_data.get("concept_data") is not None and self.market_judge is not None:
self.market_judge.train(market_data["index_data"], market_data["concept_data"])
                                                                                                                                                                                # 保存模型
logger.info(f"市场环境官模型训练完成并保存至: {market_model_path}")
                                                                                                                                                                            else:
logger.warning("市场环境官未初始化，跳过市场环境官模型训练。")
                                                                                                                                                                            else:
logger.warning("指数或概念数据不完整，跳过市场环境官模型训练。")
                                                                                                                                                                                except Exception as e:
logger.error(f"市场环境官模型训练失败: {e}")
return  # 发生错误时停止训练

                                                                                                                                                                                    # 标记一阶段训练完成 (仅主进程)
                                                                                                                                                                                    if self.rank == 0:
                                                                                                                                                                                        with self.status_lock:
                                                                                                                                                                                            self.training_status["stage_one"]["completed"] = True
                                                                                                                                                                                            self.training_status["stage_one"]["progress"] = 100
self.save_training_status()

                                                                                                                                                                                            if self.rank == 0:
logger.info("一阶段训练完成")

                                                                                                                                                                                                def stage_two_training(self, recent_days: int = 5, training_rounds: int = 3) -> None:
"""
二阶段训练：使用选股官分配的股票进行针对性训练，支持分布式训练
:param recent_days: 最近天数
:param training_rounds: 训练轮数
"""
                                                                                                                                                                                                    # 确保已初始化
                                                                                                                                                                                                    if not self.data_loader or not self.stock_pool_manager:
logger.error("训练管理器未初始化，请先调用setup方法")
return

                                                                                                                                                                                                        # 只有主进程记录日志和更新状态
                                                                                                                                                                                                        if self.rank == 0:
logger.info(f"开始二阶段训练，使用最近{recent_days}天的数据，训练{training_rounds}轮")

                                                                                                                                                                                                            # 检查是否有未完成的训练
                                                                                                                                                                                                            with self.status_lock:
logger.info("二阶段训练已经完成，跳过")
return

                                                                                                                                                                                                                    # 计算日期范围
                                                                                                                                                                                                                    if self.rank == 0:
                                                                                                                                                                                                                        # 假设这是选股官分配的股票列表
                                                                                                                                                                                                                        # 实际应用中，这应该从选股官模块获取
logger.warning("没有获取到选股官分配的股票，使用股票池中的前10只股票进行训练")
logger.error("股票池为空，无法进行二阶段训练")
return

                                                                                                                                                                                                                                # 分布式环境下，广播选中的股票列表
                                                                                                                                                                                                                                if self.use_distributed:
                                                                                                                                                                                                                                    if not selected_stocks:
return

                                                                                                                                                                                                                                        # 优化资源分配

                                                                                                                                                                                                                                        # 加载选中股票的数据 (仅主进程)
                                                                                                                                                                                                                                        stock_data: dict[str, pd.DataFrame] | None = None
                                                                                                                                                                                                                                        if self.rank == 0 and selected_stocks:
logger.info(f"加载选中的{len(selected_stocks)}只股票数据")
                                                                                                                                                                                                                                                try:
                                                                                                                                                                                                                                                        stock_data[ts_code] = df
                                                                                                                                                                                                                                                        except Exception as e:
logger.error(f"加载股票{ts_code}数据失败: {e}")
                                                                                                                                                                                                                                                            if not stock_data:
logger.error("无法加载选中股票数据，二阶段训练失败")
return

                                                                                                                                                                                                                                                                # 分布式环境下，广播股票数据
                                                                                                                                                                                                                                                                if self.use_distributed:
                                                                                                                                                                                                                                                                    dist.broadcast_object_list(broadcast_list, src=0)
return

                                                                                                                                                                                                                                                                        # 获取交易员列表和总数

                                                                                                                                                                                                                                                                        # 确定从哪个交易员和轮次开始训练

                                                                                                                                                                                                                                                                                    # 分布式训练模式下，每个进程负责训练不同的交易员

                                                                                                                                                                                                                                                                                        # 为每个交易员模型进行训练
                                                                                                                                                                                                                                                                                        for idx in traders_to_train_indices:
                                                                                                                                                                                                                                                                                            if self.rank == 0:
                                                                                                                                                                                                                                                                                                with self.status_lock:
                                                                                                                                                                                                                                                                                                    self.training_status["stage_two"]["current_trader"] = name
                                                                                                                                                                                                                                                                                                    # 计算进度
self.save_training_status()

logger.info(f"开始训练{name}交易员模型")
                                                                                                                                                                                                                                                                                                    try:
                                                                                                                                                                                                                                                                                                        # 检查交易员是否已初始化
                                                                                                                                                                                                                                                                                                        if trader is None:
logger.warning(f"交易员 {name} 未初始化，跳过训练")
continue

                                                                                                                                                                                                                                                                                                            # 加载基础模型
                                                                                                                                                                                                                                                                                                            # 创建训练环境
                                                                                                                                                                                                                                                                                                            if stock_data:
trader.create_environment(stock_data)
                                                                                                                                                                                                                                                                                                            else:
logger.error(f"交易员 {name} 缺少股票数据，无法创建训练环境。")
continue

                                                                                                                                                                                                                                                                                                                # 进行多轮训练
                                                                                                                                                                                                                                                                                                                    if self.rank == 0:
                                                                                                                                                                                                                                                                                                                        with self.status_lock:
                                                                                                                                                                                                                                                                                                                            self.training_status["stage_two"]["round"] = round_num
self.save_training_status()

logger.info(f"{name}交易员模型训练轮次 {round_num}/{training_rounds}")
                                                                                                                                                                                                                                                                                                                            trader.train_models(stock_data, is_improvement=True, **resource_allocation)
                                                                                                                                                                                                                                                                                                                            # 保存改进后的模型 (仅主进程)
                                                                                                                                                                                                                                                                                                                            if self.rank == 0:
logger.info(f"{name}交易员模型改进完成并保存至: {improved_model_path}")
                                                                                                                                                                                                                                                                                                                                # 重置起始轮次为1，以便下一个交易员从第一轮开始
                                                                                                                                                                                                                                                                                                                                except Exception as e:
logger.error(f"{name}交易员模型训练失败: {e}")
                                                                                                                                                                                                                                                                                                                                    # 在分布式环境中，如果一个进程失败，所有进程都应该停止
                                                                                                                                                                                                                                                                                                                                    if self.use_distributed:
                                                                                                                                                                                                                                                                                                                                        # 这里可以实现一个信号机制来通知其他进程停止
pass
return  # 发生错误时停止训练

                                                                                                                                                                                                                                                                                                                                        # 等待所有进程完成交易员训练
                                                                                                                                                                                                                                                                                                                                        if self.use_distributed:
dist.barrier()

                                                                                                                                                                                                                                                                                                                                            # 标记二阶段训练完成 (仅主进程)
                                                                                                                                                                                                                                                                                                                                            if self.rank == 0:
                                                                                                                                                                                                                                                                                                                                                with self.status_lock:
                                                                                                                                                                                                                                                                                                                                                    self.training_status["stage_two"]["completed"] = True
                                                                                                                                                                                                                                                                                                                                                    self.training_status["stage_two"]["progress"] = 100
self.save_training_status()

                                                                                                                                                                                                                                                                                                                                                    if self.rank == 0:
logger.info("二阶段训练完成")

                                                                                                                                                                                                                                                                                                                                                        def load_training_status(self) -> None:
"""
加载之前保存的训练状态
"""
                                                                                                                                                                                                                                                                                                                                                            try:
                                                                                                                                                                                                                                                                                                                                                                    with open(TRAINING_STATUS_FILE) as f:

                                                                                                                                                                                                                                                                                                                                                                        with self.status_lock:
logger.info("成功加载训练状态")
                                                                                                                                                                                                                                                                                                                                                                            except Exception as e:
logger.error(f"加载训练状态失败: {e}")
                                                                                                                                                                                                                                                                                                                                                                                # 保持当前状态不变

                                                                                                                                                                                                                                                                                                                                                                                def save_training_status(self) -> None:
"""
保存当前的训练状态
"""
                                                                                                                                                                                                                                                                                                                                                                                    with self.status_lock:
                                                                                                                                                                                                                                                                                                                                                                                        self.training_status["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                                                                                                                                                                                                                                                                                                                                                                        try:
                                                                                                                                                                                                                                                                                                                                                                                            with open(TRAINING_STATUS_FILE, "w") as f:
                                                                                                                                                                                                                                                                                                                                                                                                json.dump(self.training_status, f, ensure_ascii=False, indent=4)
logger.info("成功保存训练状态")
                                                                                                                                                                                                                                                                                                                                                                                                except Exception as e:
logger.error(f"保存训练状态失败: {e}")

                                                                                                                                                                                                                                                                                                                                                                                                    def _optimize_resource_allocation(self, task_type: str, num_tasks: int) -> dict:
"""
优化资源分配

:param task_type: 任务类型 (training, evaluation, etc.)
:param num_tasks: 任务数量
:return: 优化后的资源分配方案
"""
                                                                                                                                                                                                                                                                                                                                                                                                        # 基础资源分配
"use_gpu": torch.cuda.is_available(),
"batch_size": 32,
"pin_memory": True,
"shuffle": True,


                                                                                                                                                                                                                                                                                                                                                                                                        # 如果启用分布式训练，根据进程数量调整
                                                                                                                                                                                                                                                                                                                                                                                                        if self.use_distributed:
                                                                                                                                                                                                                                                                                                                                                                                                            # 每个进程的批次大小
                                                                                                                                                                                                                                                                                                                                                                                                            allocation["batch_size"] = max(1, allocation["batch_size"] // self.world_size)
logger.info(f"分布式训练模式下，每个进程批次大小调整为: {allocation['batch_size']}")

return allocation

                                                                                                                                                                                                                                                                                                                                                                                                            def _get_selected_stocks(self) -> list[str]:
"""
获取选股官分配的股票列表
实际应用中，这应该从选股官模块获取
:return: 股票代码列表
"""
                                                                                                                                                                                                                                                                                                                                                                                                                # 这里只是模拟实现，实际应用中需要替换为真实的选股官接口
return []

                                                                                                                                                                                                                                                                                                                                                                                                                def train_model(self, model_type: str, start_date: str, end_date: str) -> TrainingResult:
"""
训练指定类型的模型
:param model_type: 模型类型 ('stable', 'trend', 'opportunistic', 'market')
:param start_date: 开始日期
:param end_date: 结束日期
:return: 训练结果
"""
logger.info(f"开始训练{model_type}模型，日期范围: {start_date} 至 {end_date}")

                                                                                                                                                                                                                                                                                                                                                                                                                    # 确保已初始化
                                                                                                                                                                                                                                                                                                                                                                                                                    if not self.data_loader or not self.stock_pool_manager:
logger.error("训练管理器未初始化，请先调用setup方法")
return {"status": "error", "message": "训练管理器未初始化"}

                                                                                                                                                                                                                                                                                                                                                                                                                        try:
                                                                                                                                                                                                                                                                                                                                                                                                                            if model_type == "market":
                                                                                                                                                                                                                                                                                                                                                                                                                                # 训练市场环境官模型
                                                                                                                                                                                                                                                                                                                                                                                                                                if self.market_judge is None:
logger.error("市场环境官未初始化")
return {"status": "error", "message": "市场环境官未初始化"}

                                                                                                                                                                                                                                                                                                                                                                                                                                    # 加载指数和概念数据
                                                                                                                                                                                                                                                                                                                                                                                                                                    if index_data is not None:
self.market_judge.train(index_data, concept_data)
self.market_judge.save_model(market_model_path)
logger.info(f"市场环境官模型训练完成并保存至: {market_model_path}")
return {"status": "success", "message": "市场环境官模型训练完成"}
                                                                                                                                                                                                                                                                                                                                                                                                                                    else:
logger.error("无法加载指数数据")
return {"status": "error", "message": "无法加载指数数据"}

                                                                                                                                                                                                                                                                                                                                                                                                                                    elif model_type in self.traders:
                                                                                                                                                                                                                                                                                                                                                                                                                                        # 训练特定交易员模型
logger.error(f"交易员 {model_type} 未初始化")
return {"status": "error", "message": f"交易员 {model_type} 未初始化"}

                                                                                                                                                                                                                                                                                                                                                                                                                                            # 加载股票数据
logger.error("股票池为空，无法进行训练")
return {"status": "error", "message": "股票池为空"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                for ts_code in stock_codes:
                                                                                                                                                                                                                                                                                                                                                                                                                                                    try:
                                                                                                                                                                                                                                                                                                                                                                                                                                                            stock_data[ts_code] = df
                                                                                                                                                                                                                                                                                                                                                                                                                                                            except Exception as e:
logger.error(f"加载股票{ts_code}数据失败: {e}")

                                                                                                                                                                                                                                                                                                                                                                                                                                                                if not stock_data:
logger.error("无法加载股票数据")
return {"status": "error", "message": "无法加载股票数据"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 训练交易员模型
                                                                                                                                                                                                                                                                                                                                                                                                                                                                    trader.train_models(stock_data, is_improvement=False)

                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 保存模型
trader.save_model(model_path)
logger.info(f"{model_type}交易员模型训练完成并保存至: {model_path}")

return {"status": "success", "message": f"{model_type}交易员模型训练完成"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                                else:
logger.error(f"不支持的模型类型: {model_type}")
return {"status": "error", "message": f"不支持的模型类型: {model_type}"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                                    except Exception as e:
logger.error(f"训练{model_type}模型失败: {e}")
return {"status": "error", "message": f"训练失败: {e!s}"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                                        def run_full_training(self, start_date: str, end_date: str) -> TrainingResult:
"""
运行完整训练流程：一阶段训练 + 二阶段训练
:param start_date: 开始日期
:param end_date: 结束日期
:return: 训练结果
"""
logger.info(f"开始完整训练流程，日期范围: {start_date} 至 {end_date}")

                                                                                                                                                                                                                                                                                                                                                                                                                                                                            # 执行一阶段训练
self.stage_one_training(start_date, end_date)

                                                                                                                                                                                                                                                                                                                                                                                                                                                                            # 检查一阶段训练是否成功完成
                                                                                                                                                                                                                                                                                                                                                                                                                                                                            with self.status_lock:
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                if not self.training_status["stage_one"]["completed"]:
logger.error("一阶段训练未完成，无法进行二阶段训练")
return {"status": "error", "message": "一阶段训练未完成"}

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 执行二阶段训练
self.stage_two_training()

logger.info("完整训练流程完成")

return {"status": "success", "message": "完整训练流程完成"}


                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 示例用法
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    if __name__ == "__main__":
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        # 初始化训练管理器
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        training_manager: TrainingManager = TrainingManager()
training_manager.setup()

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        # 运行完整训练流程
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        # 一阶段使用过去3年的数据
training_manager.run_full_training(start_date, end_date)
