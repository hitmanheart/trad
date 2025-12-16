"""蒙特卡洛模拟器模块

通过Bootstrap抽样和多次随机模拟验证策略的统计显著性。
"""

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


class MonteCarloSimulator:
    """蒙特卡洛回测模拟器.

    通过多次随机抽样验证策略的统计显著性:
    1. Bootstrap抽样: 从历史数据中随机抽样
    2. 多次模拟: 运行N次回测模拟
    3. 统计分析: 分析收益分布、置信区间、显著性
    4. 风险度量: VaR, CVaR, 最差情景等

    设计理念:
    - 统计鲁棒性: 验证策略在不同市场情景下的表现
    - 风险评估: 评估极端情况下的潜在损失
    - 过拟合检测: 判断策略是否过度拟合历史数据
    """

    def __init__(
        self,
        n_simulations: int = 1000,
        confidence_level: float = 0.95,
        random_seed: int | None = None,
        bootstrap_method: str = "block",  # "standard" or "block"
        block_size: int | None = None,
    ):
        """初始化蒙特卡洛模拟器.

        Args:
            n_simulations: 模拟次数
            confidence_level: 置信水平 (default: 0.95)
            random_seed: 随机种子 (用于可复现性)
            bootstrap_method: Bootstrap方法 ("standard"=随机抽样, "block"=块抽样)
            block_size: 块大小 (block bootstrap用), None则自动计算

        """
        self.n_simulations = n_simulations
        self.confidence_level = confidence_level
        self.bootstrap_method = bootstrap_method
        self.block_size = block_size

        if random_seed is not None:
            np.random.seed(random_seed)

        # 模拟结果
        self.simulation_results: list[dict[str, Any]] = []

    def simulate(
        self,
        strategy_function: Callable,
        historical_returns: pd.Series,
        market_data: pd.DataFrame | None = None,
        **strategy_kwargs,
    ) -> dict[str, Any]:
        """执行蒙特卡洛模拟.

        Args:
            strategy_function: 策略函数, 签名: strategy_function(returns, **kwargs) -> dict
                返回字典应包括: {
                    'total_return': float,
                    'sharpe_ratio': float,
                    'max_drawdown': float,
                    'volatility': float,
                    ...
                }
            historical_returns: 历史收益率序列
            market_data: 市场数据 (可选), 用于策略执行
            **strategy_kwargs: 传递给策略函数的额外参数

        Returns:
            模拟结果字典, 包括:
                - mean_return: 平均收益率
                - std_return: 收益率标准差
                - sharpe_ratio_dist: 夏普比率分布
                - confidence_interval: 置信区间
                - var_95: Value at Risk (95%)
                - cvar_95: Conditional VaR (95%)
                - is_significant: 是否统计显著
                - p_value: p值
                - best_case: 最佳情景
                - worst_case: 最坏情景
                - median_case: 中位数情景

        """
        print(f"开始蒙特卡洛模拟 ({self.n_simulations} 次)...")

        self.simulation_results = []

        for i in range(self.n_simulations):
            if (i + 1) % 100 == 0:
                print(f"  进度: {i + 1}/{self.n_simulations}")

            # 1. Bootstrap抽样
            sampled_returns = self._bootstrap_sample(historical_returns)

            # 2. 运行策略
            try:
                simulation_result = strategy_function(
                    sampled_returns,
                    market_data=market_data,
                    **strategy_kwargs,
                )
                self.simulation_results.append(simulation_result)
            except Exception as e:
                print(f"  警告: 第 {i+1} 次模拟失败: {e}")
                continue

        if not self.simulation_results:
            raise ValueError("所有模拟均失败, 无法生成结果")

        print(f"模拟完成, 成功 {len(self.simulation_results)}/{self.n_simulations} 次")

        # 3. 统计分析
        return self._analyze_results()

    def _bootstrap_sample(self, data: pd.Series) -> pd.Series:
        """Bootstrap抽样.

        Args:
            data: 原始数据序列

        Returns:
            抽样后的数据序列

        """
        n = len(data)

        if self.bootstrap_method == "standard":
            # 标准Bootstrap: 随机抽样 (有放回)
            indices = np.random.choice(n, size=n, replace=True)
            sampled_data = data.iloc[indices].reset_index(drop=True)

        elif self.bootstrap_method == "block":
            # 块Bootstrap: 保留时间序列相关性
            if self.block_size is None:
                # 自动计算块大小: sqrt(n)
                block_size = int(np.sqrt(n))
            else:
                block_size = self.block_size

            # 生成块索引
            n_blocks = int(np.ceil(n / block_size))
            blocks = []

            for _ in range(n_blocks):
                # 随机选择块起始位置
                start_idx = np.random.randint(0, max(1, n - block_size + 1))
                end_idx = min(start_idx + block_size, n)
                block = data.iloc[start_idx:end_idx]
                blocks.append(block)

            # 合并块
            sampled_data = pd.concat(blocks, ignore_index=True)[:n]

        else:
            raise ValueError(f"不支持的Bootstrap方法: {self.bootstrap_method}")

        return sampled_data

    def _analyze_results(self) -> dict[str, Any]:
        """分析模拟结果.

        Returns:
            统计分析结果

        """
        # 提取关键指标
        total_returns = np.array([r.get("total_return", 0) for r in self.simulation_results])
        sharpe_ratios = np.array([r.get("sharpe_ratio", 0) for r in self.simulation_results])
        max_drawdowns = np.array([r.get("max_drawdown", 0) for r in self.simulation_results])
        volatilities = np.array([r.get("volatility", 0) for r in self.simulation_results])

        # 基础统计
        mean_return = float(np.mean(total_returns))
        std_return = float(np.std(total_returns))
        median_return = float(np.median(total_returns))

        # 置信区间
        alpha = 1 - self.confidence_level
        ci_lower = float(np.percentile(total_returns, alpha / 2 * 100))
        ci_upper = float(np.percentile(total_returns, (1 - alpha / 2) * 100))

        # VaR和CVaR
        var_95 = float(np.percentile(total_returns, 5))  # 5% 分位数
        cvar_95 = float(np.mean(total_returns[total_returns <= var_95]))  # VaR以下的平均值

        # 显著性检验 (单样本t检验: H0: mean_return = 0)
        t_statistic, p_value = stats.ttest_1samp(total_returns, 0)
        is_significant = p_value < (1 - self.confidence_level)

        # 最佳/最坏/中位数情景
        best_idx = int(np.argmax(total_returns))
        worst_idx = int(np.argmin(total_returns))
        median_idx = int(np.argsort(total_returns)[len(total_returns) // 2])

        return {
            # 收益统计
            "mean_return": mean_return,
            "median_return": median_return,
            "std_return": std_return,
            "min_return": float(np.min(total_returns)),
            "max_return": float(np.max(total_returns)),

            # 夏普比率分布
            "mean_sharpe_ratio": float(np.mean(sharpe_ratios)),
            "median_sharpe_ratio": float(np.median(sharpe_ratios)),
            "sharpe_ratio_dist": sharpe_ratios.tolist(),

            # 风险指标
            "mean_max_drawdown": float(np.mean(max_drawdowns)),
            "worst_drawdown": float(np.max(max_drawdowns)),
            "mean_volatility": float(np.mean(volatilities)),

            # 置信区间
            "confidence_level": self.confidence_level,
            "confidence_interval": (ci_lower, ci_upper),

            # VaR和CVaR
            "var_95": var_95,
            "cvar_95": cvar_95,

            # 显著性检验
            "is_significant": bool(is_significant),
            "p_value": float(p_value),
            "t_statistic": float(t_statistic),

            # 情景分析
            "best_case": self.simulation_results[best_idx],
            "worst_case": self.simulation_results[worst_idx],
            "median_case": self.simulation_results[median_idx],

            # 元数据
            "n_simulations": len(self.simulation_results),
            "bootstrap_method": self.bootstrap_method,
        }

    def get_return_percentiles(self, percentiles: list[float] | None = None) -> dict[float, float]:
        """获取收益率的百分位数.

        Args:
            percentiles: 百分位列表 (default: [5, 10, 25, 50, 75, 90, 95])

        Returns:
            百分位数字典

        """
        if percentiles is None:
            percentiles = [5, 10, 25, 50, 75, 90, 95]

        if not self.simulation_results:
            raise ValueError("尚未运行模拟, 无法计算百分位数")

        total_returns = np.array([r.get("total_return", 0) for r in self.simulation_results])

        return {p: float(np.percentile(total_returns, p)) for p in percentiles}

    def get_probability_of_positive_return(self) -> float:
        """计算正收益的概率.

        Returns:
            正收益概率 (0.0-1.0)

        """
        if not self.simulation_results:
            raise ValueError("尚未运行模拟, 无法计算概率")

        total_returns = np.array([r.get("total_return", 0) for r in self.simulation_results])
        positive_count = np.sum(total_returns > 0)

        return float(positive_count / len(total_returns))

    def get_probability_of_exceeding_target(self, target_return: float) -> float:
        """计算超过目标收益的概率.

        Args:
            target_return: 目标收益率

        Returns:
            超过目标的概率 (0.0-1.0)

        """
        if not self.simulation_results:
            raise ValueError("尚未运行模拟, 无法计算概率")

        total_returns = np.array([r.get("total_return", 0) for r in self.simulation_results])
        exceeding_count = np.sum(total_returns > target_return)

        return float(exceeding_count / len(total_returns))

    def get_simulation_results(self) -> list[dict[str, Any]]:
        """获取所有模拟结果.

        Returns:
            模拟结果列表

        """
        return self.simulation_results.copy()

    def reset(self):
        """重置模拟结果."""
        self.simulation_results = []
