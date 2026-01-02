import dataclasses
import datetime
import logging
from typing import Any

import numpy as np
import pandas as pd
from deap import tools

from .base_adapter import BaseAdapter, PersistenceError
from .mongo_adapter import MongoPersistenceAdapter

logger = logging.getLogger(__name__)

_legacy_save_generation_results_calls = 0


class ResultPersistence(BaseAdapter):
    """管理进化结果的持久化，支持多种后端（当前为MongoDB）。"""

    def __init__(
        self,
        db_name="autogen_results",
        collection_name="generations",
        connection_string=None,
        database_name=None,
    ):
        """初始化持久化服务。

        Args:
            db_name: 数据库名称（向后兼容）
            collection_name: 集合名称
            connection_string: MongoDB连接字符串
            database_name: 数据库名称（新参数名）

        """
        # 参数兼容性处理
        final_db_name = database_name if database_name is not None else db_name

        # 传递参数给MongoPersistenceAdapter
        if connection_string is not None:
            self.adapter = MongoPersistenceAdapter(
                connection_string=connection_string,
                database_name=final_db_name,
                collection_name=collection_name,
            )
        else:
            self.adapter = MongoPersistenceAdapter(
                database_name=final_db_name,
                collection_name=collection_name,
            )

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """使用适配器保存一代的结果。

        Args:
            generation_data: 代际数据字典

        Returns:
            str: 保存记录的标识符

        """
        try:
            prepared_data = self._prepare_data(generation_data)
            return self.adapter.save_generation_results(prepared_data)
        except Exception as e:
            raise PersistenceError(f"Failed to save generation results: {e}", e) from e

    def save_monitoring_data(self, data: dict[str, Any]) -> str:
        """保存监控数据

        Args:
            data: 监控数据字典

        Returns:
            str: 保存记录的标识符

        """
        try:
            prepared_data = self._prepare_data(data)
            return self.adapter.save_monitoring_data(prepared_data)
        except Exception as e:
            raise PersistenceError(f"Failed to save monitoring data: {e}", e) from e

    def get_monitoring_history(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """获取监控历史数据"""
        try:
            return self.adapter.get_monitoring_history(start_time, end_time, limit)
        except Exception as e:
            raise PersistenceError(f"Failed to get monitoring history: {e}", e) from e

    def get_generation_results(
        self,
        run_id: str | None = None,
        generation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """获取代际进化结果"""
        try:
            return self.adapter.get_generation_results(run_id, generation_id)
        except Exception as e:
            raise PersistenceError(f"Failed to get generation results: {e}", e) from e

    def close(self) -> None:
        """关闭持久化连接"""
        try:
            self.adapter.close()
        except Exception as e:
            raise PersistenceError(f"Failed to close persistence connection: {e}", e) from e

    # 保留原有的便利方法用于向后兼容
    def save_generation_results_legacy(self, generation, best_strategies, population_by_trader):
        """使用适配器保存一代的结果（向后兼容方法）。

        约束：
        - 本方法仅用于迁移期兼容旧脚本/旧测试；请优先使用 `save_generation_results`。
        - 禁止使用 print；统一走 logger，避免污染生产日志与测试输出。
        """
        global _legacy_save_generation_results_calls
        _legacy_save_generation_results_calls += 1
        if _legacy_save_generation_results_calls == 1:
            logger.warning(
                "ResultPersistence.save_generation_results_legacy 为迁移期兼容方法，"
                "请迁移为 save_generation_results；calls=%s",
                _legacy_save_generation_results_calls,
            )

        generation_data = {
            "generation": generation,
            "best_strategies_by_trader": self._prepare_data(best_strategies),
            "population_by_trader": self._prepare_data(population_by_trader),
        }
        result_id = self.save_generation_results(generation_data)
        logger.info("第 %s 代的结果已通过适配器保存，ID: %s", generation, result_id)
        return result_id

    def _prepare_data(self, data):
        """准备要保存的数据，递归地将对象转换为与MongoDB兼容的字典和基本类型。
        新增了对 dataclass 和 DEAP Individual 对象的处理。
        """
        if hasattr(data, "fitness"):
            # 这是一个DEAP Individual对象，它包含策略 (data[0]) 和评估分数 (data.fitness)
            # 我们需要构建一个分析脚本期望的 (strategy, eval_results) 对
            if len(data) > 0:
                strategy_obj = data[0]
                fitness_values = data.fitness.values
                # 将评估分数的元组转换为带键的字典
                eval_metrics = ["sharpe", "sortino", "max_drawdown", "win_rate", "profit_factor"]
                eval_results_dict = dict(zip(eval_metrics, fitness_values, strict=False))
                # 创建配对并递归地准备它以便存储
                # 下面的元组处理器会将其转换为列表
                strategy_eval_pair = (strategy_obj, eval_results_dict)
                return self._prepare_data(strategy_eval_pair)
            return None  # 处理空的Individual
        if dataclasses.is_dataclass(data) and not isinstance(data, type):
            return self._prepare_data(dataclasses.asdict(data))
        # 新增：处理 HallOfFame 对象，它像列表一样，但需要特殊处理
        if isinstance(data, tools.HallOfFame):
            # HallOfFame 包含一个 Individual 列表，我们将其作为普通列表处理
            return [self._prepare_data(item) for item in data]
        if hasattr(data, "to_dict"):
            return self._prepare_data(data.to_dict())
        if isinstance(data, dict):
            return {
                (k.name if hasattr(k, "name") else k): self._prepare_data(v)
                for k, v in data.items()
            }
        if isinstance(data, (list, tuple)):
            return [self._prepare_data(item) for item in data]
        if isinstance(data, (np.integer, np.int64)):
            return int(data)
        if isinstance(data, (np.floating, np.float64)):
            return float(data)
        if isinstance(data, np.ndarray):
            return data.tolist()
        if isinstance(data, datetime.datetime):
            return data
        if isinstance(data, pd.Timestamp):
            return data.to_pydatetime()
        if pd.isna(data):
            return None
        if isinstance(data, (str, int, float, bool, type(None))):
            return data
        # Fallback for any other type
        logger.debug(
            "_prepare_data fallback: type=%s value_preview=%s",
            type(data),
            str(data)[:200],
        )
        return str(data)
