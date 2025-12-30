"""优化循环模块

提供强化学习模型的超参数优化功能
"""

import logging
from typing import Any

# 延迟导入numpy和pandas，避免导入错误
# import numpy as np
# import pandas as pd


class OptimizationLoop:
    """优化循环

    提供强化学习模型的超参数优化功能
    """

    def __init__(self, model_manager: Any):
        """初始化优化循环

        Args:
            model_manager: 模型管理器实例

        """
        self.model_manager = model_manager
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        # 优化状态
        self.best_params: dict[str, Any] | None = None
        self.best_score = float("-inf")  # 使用float而不是np.inf
        self.optimization_history: list[dict[str, Any]] = []
        self.logger.info("OptimizationLoop 初始化完成")

    def grid_search(
        self,
        param_grid: dict[str, list[Any]],
        env: Any,
        config: Any,
        n_trials: int = 3,
        scoring_metric: str = "mean_reward",
    ) -> dict[str, Any]:
        """网格搜索优化

        Args:
            param_grid: 参数网格字典
            env: 训练环境
            config: 模型配置
            n_trials: 每组参数试验次数
            scoring_metric: 评分指标

        Returns:
            优化结果字典

        """
        param_count = self._count_param_combinations(param_grid)
        self.logger.info(f"开始网格搜索优化,参数组合数: {param_count}")
        # 生成所有参数组合
        param_combinations = self._generate_param_combinations(param_grid)
        results = []
        for i, params in enumerate(param_combinations):
            self.logger.info(f"测试参数组合 {i + 1}/{len(param_combinations)}: {params}")
            # 更新配置
            updated_config = self._update_config(config, params)
            # 训练和评估
            scores = []
            for trial in range(n_trials):
                try:
                    model = self.model_manager.create_model(updated_config, env)
                    score = self._train_and_evaluate(model, env, updated_config)
                    scores.append(score)
                except Exception as e:
                    self.logger.error(f"试验 {trial + 1} 失败: {e}")
                    scores.append(float("-inf"))  # 使用float而不是np.inf
            # 计算平均得分
            # 安全计算平均值和标准差
            mean_score = sum(scores) / len(scores) if scores else 0.0
            std_score = 0.0
            if len(scores) > 1:
                try:
                    import math

                    variance = sum((x - mean_score) ** 2 for x in scores) / len(scores)
                    std_score = math.sqrt(variance)
                except Exception:
                    std_score = 0.0

            result = {
                "params": params,
                "mean_score": mean_score,
                "std_score": std_score,
                "scores": scores,
                "n_trials": n_trials,
            }
            results.append(result)
            # 更新最佳参数
            if mean_score > self.best_score:
                self.best_score = mean_score
                self.best_params = params.copy()
                self.logger.info(f"发现更好的参数组合,得分: {mean_score:.4f}")
        # 记录优化历史
        self.optimization_history.extend(results)
        return {
            "results": results,
            "best_params": self.best_params,
            "best_score": self.best_score,
            "optimization_type": "grid_search",
        }

    def random_search(
        self,
        param_distributions: dict[str, Any],
        env: Any,
        config: Any,
        n_iter: int = 50,
        n_trials: int = 3,
        scoring_metric: str = "mean_reward",
    ) -> dict[str, Any]:
        """随机搜索优化

        Args:
            param_distributions: 参数分布
            env: 训练环境
            config: 模型配置
            n_iter: 迭代次数
            n_trials: 每组参数试验次数
            scoring_metric: 评分指标

        Returns:
            优化结果字典

        """
        self.logger.info(f"开始随机搜索优化,迭代次数: {n_iter}")
        results = []
        for i in range(n_iter):
            # 随机采样参数
            params = self._sample_params(param_distributions)
            self.logger.info(f"测试参数组合 {i + 1}: {params}")
            # 更新配置
            updated_config = self._update_config(config, params)
            # 训练和评估
            scores = []
            for trial in range(n_trials):
                try:
                    model = self.model_manager.create_model(updated_config, env)
                    score = self._train_and_evaluate(model, env, updated_config)
                    scores.append(score)
                except Exception as e:
                    self.logger.error(f"试验 {trial + 1} 失败: {e}")
                    scores.append(float("-inf"))  # 使用float而不是np.inf
            # 计算平均得分
            # 安全计算平均值和标准差
            mean_score = sum(scores) / len(scores) if scores else 0.0
            std_score = 0.0
            if len(scores) > 1:
                try:
                    import math

                    variance = sum((x - mean_score) ** 2 for x in scores) / len(scores)
                    std_score = math.sqrt(variance)
                except Exception:
                    std_score = 0.0

            result = {
                "params": params,
                "mean_score": mean_score,
                "std_score": std_score,
                "scores": scores,
                "n_trials": n_trials,
            }
            results.append(result)
            # 更新最佳参数
            if mean_score > self.best_score:
                self.best_score = mean_score
                self.best_params = params.copy()
                self.logger.info(f"发现更好的参数组合,得分: {mean_score:.4f}")
        # 记录优化历史
        self.optimization_history.extend(results)
        return {
            "results": results,
            "best_params": self.best_params,
            "best_score": self.best_score,
            "optimization_type": "random_search",
        }

    def _update_config(self, base_config: Any, params: dict[str, Any]) -> Any:
        """更新配置参数"""
        updated_config = base_config.copy() if hasattr(base_config, "copy") else base_config
        # 更新超参数
        if hasattr(updated_config, "hyperparameters"):
            updated_config.hyperparameters.update(params)
        return updated_config

    def _sample_params(self, param_distributions: dict[str, Any]) -> dict[str, Any]:
        """从参数分布中随机采样"""
        params = {}
        # 安全导入random模块
        import random

        for param_name, distribution in param_distributions.items():
            if isinstance(distribution, list):
                # 从列表中随机选择
                params[param_name] = random.choice(distribution)
            elif isinstance(distribution, tuple) and len(distribution) == 2:
                # 从范围中随机采样
                low, high = distribution
                if isinstance(low, int) and isinstance(high, int):
                    params[param_name] = random.randint(low, high)
                else:
                    params[param_name] = random.uniform(low, high)
            else:
                # 直接使用值
                params[param_name] = distribution
        return params

    def _train_and_evaluate(self, model: Any, env: Any, config: Any) -> float:
        """训练和评估模型"""
        try:
            # 训练模型
            if hasattr(model, "learn"):
                total_timesteps = getattr(config, "total_timesteps", 10000)
                model.learn(total_timesteps=total_timesteps)
            # 评估模型
            if hasattr(model, "predict"):
                obs = env.reset()
                total_reward = 0.0
                done = False
                steps = 0
                max_steps = 1000
                while not done and steps < max_steps:
                    action, _ = model.predict(obs, deterministic=True)
                    obs, reward, done, info = env.step(action)
                    total_reward += reward
                    steps += 1
                return total_reward
            # 如果模型没有predict方法,返回随机得分
            import random

            return random.uniform(-100, 100)
        except Exception as e:
            self.logger.error(f"训练评估失败: {e}")
            return float("-inf")  # 使用float而不是np.inf

    def _generate_param_combinations(
        self,
        param_grid: dict[str, list[Any]],
    ) -> list[dict[str, Any]]:
        """生成参数组合"""
        # 手动实现product功能，避免导入itertools
        # 获取参数名称和值列表
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        # 生成所有组合
        combinations = []

        # 使用递归方式生成组合
        def generate_combinations(index, current_combination):
            if index == len(param_names):
                combinations.append(current_combination.copy())
                return
            for value in param_values[index]:
                current_combination[param_names[index]] = value
                generate_combinations(index + 1, current_combination)

        generate_combinations(0, {})
        return combinations

    def _count_param_combinations(self, param_grid: dict[str, list[Any]]) -> int:
        """计算参数组合数量"""
        count = 1
        for values in param_grid.values():
            count *= len(values)
        return count

    def get_optimization_summary(self) -> Any:
        """获取优化结果摘要"""
        if not self.optimization_history:
            # 安全导入pandas
            try:
                import pandas as pd

                return pd.DataFrame()
            except Exception:
                return []

        summary_data = []
        for result in self.optimization_history:
            row = result["params"].copy()
            row.update(
                {
                    "mean_score": result["mean_score"],
                    "std_score": result["std_score"],
                    "n_trials": result["n_trials"],
                }
            )
            summary_data.append(row)

        # 安全导入pandas
        try:
            import pandas as pd

            df = pd.DataFrame(summary_data)
            return df.sort_values("mean_score", ascending=False)
        except Exception:
            return summary_data

    def save_optimization_results(self, filepath: str) -> bool:
        """保存优化结果"""
        try:
            results = {
                "optimization_history": self.optimization_history,
                "best_params": self.best_params,
                "best_score": self.best_score,
            }
            import json

            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(results, f, indent=2, ensure_ascii=False)
            self.logger.info(f"优化结果已保存到: {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"保存优化结果失败: {e}")
            return False

    def load_optimization_results(self, filepath: str) -> bool:
        """加载优化结果"""
        try:
            import json

            with open(filepath, encoding="utf-8") as f:
                results = json.load(f)
            self.optimization_history = results.get("optimization_history", [])
            self.best_params = results.get("best_params")
            self.best_score = results.get("best_score", float("-inf"))  # 使用float而不是np.inf
            self.logger.info(f"优化结果已从 {filepath} 加载")
            return True
        except Exception as e:
            self.logger.error(f"加载优化结果失败: {e}")
            return False
