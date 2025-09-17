import dataclasses
import datetime

import numpy as np
import pandas as pd
from deap import tools

from .mongo_adapter import MongoPersistenceAdapter


class ResultPersistence:
    """
    管理进化结果的持久化，支持多种后端（当前为MongoDB）。
    """

    def __init__(self, db_name="autogen_results", collection_name="generations"):
        """
        初始化持久化服务。
        """
        self.adapter = MongoPersistenceAdapter(db_name, collection_name)

    def save_generation_results(self, generation, best_strategies, population_by_trader):
        """
        使用适配器保存一代的结果。
        """
        generation_data = {
            "generation": generation,
            "best_strategies_by_trader": self._prepare_data(best_strategies),
            "population_by_trader": self._prepare_data(population_by_trader),
        }
        self.adapter.save_generation_results(generation_data)
        print(f"第 {generation} 代的结果已通过适配器保存。")

    def _prepare_data(self, data):
        """
        准备要保存的数据，递归地将对象转换为与MongoDB兼容的字典和基本类型。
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
            else:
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
        if isinstance(data, list | tuple):
            return [self._prepare_data(item) for item in data]
        if isinstance(data, np.integer | np.int64):
            return int(data)
        if isinstance(data, np.floating | np.float64):
            return float(data)
        if isinstance(data, np.ndarray):
            return data.tolist()
        if pd.isna(data):
            return None
        if isinstance(data, str | int | float | bool | type(None)):
            return data
        if isinstance(data, datetime.datetime):
            return data
        if isinstance(data, pd.Timestamp):
            return data.to_pydatetime()
        # 删除重复的pd.isna和isinstance检查
        # Fallback for any other type
        data_preview = str(data)[:200]
        debug_msg = (
            f"[DEBUG] _prepare_data: Fallback to str() for type {type(data)} with "
            f"value: {data_preview}"
        )
        print(debug_msg)
        return str(data)
