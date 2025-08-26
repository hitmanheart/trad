import json
import os
import threading

from datetime import datetime, timedelta
from typing import Dict, List, Optional

import pandas as pd
import torch

from torch import distributed as dist

from backtest.utils.logger import get_default_logger
from data.data_loader import DataLoader
from data.stock_pool_manager import StockPoolManager
from strategies.market_env_judge import MarketEnvJudge
from strategies.risk.risk_manager import RiskManager
from strategies.trader_opportunistic import OpportunisticTrader
from strategies.trader_stable import ConservativeTrader
from strategies.trader_trend import TrendTrader

logger = get_default_logger("TrainingManager")

# 定义常量（基于仓库根路径）
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
TRAINING_STATUS_FILE = os.path.join(REPO_ROOT, "training_status.json")


class TrainingManager:
    def __init__(self):
        # 延迟初始化，通过setup方法进行初始化
        self.data_loader = None
        self.stock_pool_manager = None
        self.market_judge = None
        self.risk_manager = None
        self.traders = {}
        self.models_path = os.path.join(REPO_ROOT, "models")
        self.use_distributed = False
        self.rank = 0
        self.world_size = 1
        self.status_lock = threading.Lock()
        self.training_status = {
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

    def setup(self, data_loader=None, stock_pool_manager=None):
        """
        设置训练管理器
        :param data_loader: 数据加载器
        :param stock_pool_manager: 股票池管理器
        """
        self.data_loader = data_loader if data_loader else DataLoader()
        self.stock_pool_manager = stock_pool_manager if stock_pool_manager else StockPoolManager(self.data_loader)
        self.market_judge = MarketEnvJudge()  # 替换
        self.risk_manager = RiskManager()
        
        from config.config_manager import get_config
        unified_config = get_config()

        self.traders = {
            "stable": ConservativeTrader(config=unified_config),
            "trend": TrendTrader(config=unified_config),
            "opportunistic": OpportunisticTrader(),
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
                logger.info(f"初始化分布式训练环境成功，进程 rank: {self.rank}, world_size: {self.world_size}")
            else:
                logger.info("未启用分布式训练")
        except Exception as e:
            logger.error(f"初始化分布式训练环境失败: {e}")
            self.use_distributed = False

    def stage_one_training(self, start_date: str, end_date: str) -> None:
        """
        一阶段训练：使用历史数据训练基础模型，支持分布式训练
        :param start_date: 开始日期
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
            stage_one_status = self.training_status["stage_one"]
            if stage_one_status["completed"]:
                if self.rank == 0:
                    logger.info("一阶段训练已经完成，跳过")
                return

        # 优化资源分配
        resource_allocation = self._optimize_resource_allocation("training", len(self.traders))

        # 加载历史数据 (仅主进程)
        stock_data = None
        market_data = None
        if self.rank == 0:
            logger.info("加载一阶段训练数据")
            try:
                # 获取股票池
                stock_pool = self.stock_pool_manager.get_stock_pool()
                if stock_pool.empty:
                    logger.error("股票池为空，无法进行一阶段训练")
                    return

                # 加载股票数据
                stock_codes = stock_pool["ts_code"].tolist()
                stock_data = self.data_loader.load_stocks_data(stock_codes, start_date, end_date, **resource_allocation)

                # 加载指数数据
                index_data = self.data_loader.load_index_data("000001.SH", start_date, end_date)

                # 加载概念板块数据
                concept_data = self.data_loader.load_concept_data(start_date, end_date)

                # 合并所有数据用于市场环境判断模型训练
                market_data = {"stock_data": stock_data, "index_data": index_data, "concept_data": concept_data}
            except Exception as e:
                logger.error(f"加载训练数据失败: {e}")
                return

        # 分布式环境下，广播股票数据和市场数据
        if self.use_distributed:
            stock_data = [stock_data] if stock_data is not None else [None]
            market_data = [market_data] if market_data is not None else [None]
            dist.broadcast_object_list(stock_data, src=0)
            dist.broadcast_object_list(market_data, src=0)
            stock_data = stock_data[0]
            market_data = market_data[0]
            if not stock_data:
                return

        # 获取交易员列表和总数
        trader_names = list(self.traders.keys())
        total_traders = len(trader_names)

        # 确定从哪个交易员开始训练
        start_index = 0
        with self.status_lock:
            current_trader = self.training_status["stage_one"]["current_trader"]
            if current_trader and current_trader in trader_names:
                start_index = trader_names.index(current_trader) + 1  # 从上一个完成的交易员的下一个开始
                if self.rank == 0:
                    logger.info(f"从交易员 {trader_names[start_index]} 开始训练")

        # 分布式训练模式下，每个进程负责训练不同的交易员
        traders_to_train = trader_names[start_index:]
        if self.use_distributed:
            # 将交易员列表分割到不同进程
            chunk_size = (len(traders_to_train) + self.world_size - 1) // self.world_size
            process_chunk = traders_to_train[self.rank * chunk_size : (self.rank + 1) * chunk_size]
            traders_to_train = process_chunk

        # 为每个交易员模型进行训练
        for name in traders_to_train:
            trader = self.traders[name]

            if self.rank == 0:
                with self.status_lock:
                    self.training_status["stage_one"]["current_trader"] = name
                    # 计算进度
                    idx = trader_names.index(name)
                    progress = int((idx / total_traders) * 100)
                    self.training_status["stage_one"]["progress"] = progress
                    self.save_training_status()

            logger.info(f"开始训练{name}交易员基础模型")
            try:
                # 训练交易员模型
                trader.train_models(stock_data, is_improvement=False, **resource_allocation)
                # 保存基础模型 (仅主进程)
                if self.rank == 0:
                    base_model_path = os.path.join(self.models_path, f"{name}_base_model")
                    trader.save_model(base_model_path)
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
        if self.rank == 0:
            try:
                logger.info("开始训练市场环境官模型")
                # 训练模型
                self.market_judge.train(market_data["index_data"], market_data["concept_data"])
                # 保存模型
                market_model_path = os.path.join(self.models_path, "market_env_model")
                self.market_judge.save_model(market_model_path)
                logger.info(f"市场环境官模型训练完成并保存至: {market_model_path}")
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
            stage_two_status = self.training_status["stage_two"]
            if stage_two_status["completed"]:
                if self.rank == 0:
                    logger.info("二阶段训练已经完成，跳过")
                return

        # 计算日期范围
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=recent_days)).strftime("%Y-%m-%d")

        # 获取选中的股票列表 (仅主进程)
        selected_stocks = None
        if self.rank == 0:
            # 假设这是选股官分配的股票列表
            # 实际应用中，这应该从选股官模块获取
            selected_stocks = self._get_selected_stocks()
            if not selected_stocks:
                logger.warning("没有获取到选股官分配的股票，使用股票池中的前10只股票进行训练")
                stock_pool = self.stock_pool_manager.get_stock_pool()
                if not stock_pool.empty:
                    selected_stocks = stock_pool["ts_code"].head(10).tolist()
                else:
                    logger.error("股票池为空，无法进行二阶段训练")
                    return

        # 分布式环境下，广播选中的股票列表
        if self.use_distributed:
            selected_stocks = [selected_stocks] if selected_stocks is not None else [None]
            dist.broadcast_object_list(selected_stocks, src=0)
            selected_stocks = selected_stocks[0]
            if not selected_stocks:
                return

        # 优化资源分配
        resource_allocation = self._optimize_resource_allocation("training", len(self.traders) * training_rounds)

        # 加载选中股票的数据 (仅主进程)
        stock_data = None
        if self.rank == 0:
            logger.info(f"加载选中的{len(selected_stocks)}只股票数据")
            stock_data = {}
            for ts_code in selected_stocks:
                try:
                    df = self.data_loader.load_stock_data(ts_code, start_date, end_date, **resource_allocation)
                    if not df.empty:
                        stock_data[ts_code] = df
                except Exception as e:
                    logger.error(f"加载股票{ts_code}数据失败: {e}")

            if not stock_data:
                logger.error("无法加载选中股票数据，二阶段训练失败")
                return

        # 分布式环境下，广播股票数据
        if self.use_distributed:
            stock_data = [stock_data] if stock_data is not None else [None]
            dist.broadcast_object_list(stock_data, src=0)
            stock_data = stock_data[0]
            if not stock_data:
                return

        # 获取交易员列表和总数
        trader_names = list(self.traders.keys())
        total_traders = len(trader_names)

        # 确定从哪个交易员和轮次开始训练
        start_index = 0
        start_round = 1
        with self.status_lock:
            current_trader = self.training_status["stage_two"]["current_trader"]
            if current_trader and current_trader in trader_names:
                start_index = trader_names.index(current_trader)
                start_round = self.training_status["stage_two"]["round"] + 1  # 从上一轮的下一轮开始
                if self.rank == 0:
                    logger.info(f"从交易员 {current_trader} 的第 {start_round} 轮继续训练")

        # 分布式训练模式下，每个进程负责训练不同的交易员
        traders_to_train = trader_names[start_index:]
        if self.use_distributed:
            # 将交易员列表分割到不同进程
            chunk_size = (len(traders_to_train) + self.world_size - 1) // self.world_size
            process_chunk = traders_to_train[self.rank * chunk_size : (self.rank + 1) * chunk_size]
            traders_to_train = process_chunk

        # 为每个交易员模型进行训练
        for name in traders_to_train:
            trader = self.traders[name]

            if self.rank == 0:
                with self.status_lock:
                    self.training_status["stage_two"]["current_trader"] = name
                    # 计算进度
                    idx = trader_names.index(name)
                    progress = int((idx / total_traders) * 100)
                    self.training_status["stage_two"]["progress"] = progress
                    self.save_training_status()

            logger.info(f"开始训练{name}交易员模型")
            try:
                # 加载基础模型
                model_path = os.path.join(self.models_path, f"{name}_base_model")
                trader.load_model(model_path)
                # 创建训练环境
                trader.create_environment(stock_data)
                # 进行多轮训练
                rounds_to_train = training_rounds
                if name == trader_names[start_index] and start_round > 1:
                    rounds_to_train = training_rounds - start_round + 1
                    if self.rank == 0:
                        logger.info(f"交易员 {name} 需要训练 {rounds_to_train} 轮")

                for round_num in range(start_round, training_rounds + 1):
                    if self.rank == 0:
                        with self.status_lock:
                            self.training_status["stage_two"]["round"] = round_num
                            self.save_training_status()

                    logger.info(f"{name}交易员模型训练轮次 {round_num}/{training_rounds}")
                    trader.train_models(stock_data, is_improvement=True, **resource_allocation)
                # 保存改进后的模型 (仅主进程)
                if self.rank == 0:
                    improved_model_path = os.path.join(self.models_path, f"{name}_improved_model")
                    trader.save_model(improved_model_path)
                    logger.info(f"{name}交易员模型改进完成并保存至: {improved_model_path}")
                # 重置起始轮次为1，以便下一个交易员从第一轮开始
                start_round = 1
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
            if os.path.exists(TRAINING_STATUS_FILE):
                with open(TRAINING_STATUS_FILE) as f:
                    loaded_status = json.load(f)

                with self.status_lock:
                    self.training_status.update(loaded_status)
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

    def _optimize_resource_allocation(self, task_type: str, num_tasks: int) -> Dict:
        """
        优化资源分配

        :param task_type: 任务类型 (training, evaluation, etc.)
        :param num_tasks: 任务数量
        :return: 优化后的资源分配方案
        """
        # 基础资源分配
        allocation = {
            "num_workers": min(num_tasks, os.cpu_count() or 4),
            "use_gpu": torch.cuda.is_available(),
            "batch_size": 32,
            "pin_memory": True,
            "shuffle": True,
        }

        # 如果启用分布式训练，根据进程数量调整
        if self.use_distributed:
            # 每个进程的批次大小
            allocation["batch_size"] = max(1, allocation["batch_size"] // self.world_size)
            logger.info(f"分布式训练模式下，每个进程批次大小调整为: {allocation['batch_size']}")

        return allocation

    def _get_selected_stocks(self) -> List[str]:
        """
        获取选股官分配的股票列表
        实际应用中，这应该从选股官模块获取
        :return: 股票代码列表
        """
        # 这里只是模拟实现，实际应用中需要替换为真实的选股官接口
        return []

    def run_full_training(self, start_date: str, end_date: str) -> None:
        """
        运行完整的训练流程（一阶段+二阶段+评估选择）
        :param start_date: 一阶段训练开始日期
        :param end_date: 一阶段训练结束日期
        :return: 最佳模型字典
        """
        logger.info("开始完整训练流程")
        # 一阶段训练
        self.stage_one_training(start_date, end_date)
        # 二阶段训练
        self.stage_two_training()

        # 训练完成后进行自动化评估和模型选择
        from strategies.training_evaluator_selector import TrainingEvaluatorSelector

        evaluator_selector = TrainingEvaluatorSelector(self)

        # 使用最近30天的数据作为测试集
        from datetime import datetime, timedelta

        test_end_date = datetime.now().strftime("%Y-%m-%d")
        test_start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        best_models = evaluator_selector.automated_evaluation_selection(test_start_date, test_end_date)
        logger.info(f"完整训练流程完成，最佳模型已选定: {best_models.get('overall', '无')}")
        return best_models

    def train_model(
        self, model_type: str = "all", start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> Dict:
        """
        训练指定类型的模型
        :param model_type: 模型类型 ('all', 'stable', 'trend', 'opportunistic', 'market')
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 训练结果
        """
        if not self.data_loader or not self.stock_pool_manager:
            logger.error("训练管理器未初始化，请先调用setup方法")
            return {"status": "error", "message": "训练管理器未初始化"}

        if model_type == "all":
            logger.info("训练所有模型")
            # 使用默认日期（过去3年）
            if not start_date or not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
                start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
            return self.run_full_training(start_date, end_date)
        elif model_type == "market":
            logger.info("仅训练市场环境官模型")
            try:
                # 使用默认日期（过去3年）
                if not start_date or not end_date:
                    end_date = datetime.now().strftime("%Y-%m-%d")
                    start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

                # 加载数据
                index_data = self.data_loader.load_index_data("000001.SH", start_date, end_date)
                concept_data = self.data_loader.load_concept_data(start_date, end_date)

                # 训练模型
                self.market_judge.train(index_data, concept_data)

                # 保存模型
                market_model_path = os.path.join(self.models_path, "market_env_model")
                self.market_judge.save_model(market_model_path)

                logger.info(f"市场环境官模型训练完成并保存至: {market_model_path}")
                return {"status": "success", "model_path": market_model_path}
            except Exception as e:
                logger.error(f"市场环境官模型训练失败: {e}")
                return {"status": "error", "message": str(e)}
        elif model_type in self.traders:
            logger.info(f"仅训练{model_type}交易员模型")
            try:
                # 使用默认日期（过去3年）
                if not start_date or not end_date:
                    end_date = datetime.now().strftime("%Y-%m-%d")
                    start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

                # 加载数据
                stock_pool = self.stock_pool_manager.get_stock_pool()
                if stock_pool.empty:
                    logger.error("股票池为空，无法训练交易员模型")
                    return {"status": "error", "message": "股票池为空"}

                stock_codes = stock_pool["ts_code"].tolist()
                stock_data = self.data_loader.load_stocks_data(stock_codes, start_date, end_date)

                # 训练模型
                trader = self.traders[model_type]
                trader.train_models(stock_data, is_improvement=False)

                # 保存模型
                model_path = os.path.join(self.models_path, f"{model_type}_base_model")
                trader.save_model(model_path)

                logger.info(f"{model_type}交易员模型训练完成并保存至: {model_path}")
                return {"status": "success", "model_path": model_path}
            except Exception as e:
                logger.error(f"{model_type}交易员模型训练失败: {e}")
                return {"status": "error", "message": str(e)}
        else:
            logger.error(f"未知的模型类型: {model_type}")
            return {"status": "error", "message": f"未知的模型类型: {model_type}"}


# 示例用法
if __name__ == "__main__":
    # 初始化训练管理器
    training_manager = TrainingManager()
    training_manager.setup()

    # 运行完整训练流程
    # 一阶段使用过去3年的数据
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
    training_manager.run_full_training(start_date, end_date)
