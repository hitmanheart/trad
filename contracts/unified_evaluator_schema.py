"""统一评估器接口Schema

定义UnifiedTrainingEvaluator的完整接口契约，确保向后兼容性。
注意：EvaluationMode和MetricType已迁移到contracts/evaluation_contracts.py统一管理
"""

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import pandas as pd

# 从统一的evaluation_contracts导入枚举
from contracts.evaluation_contracts import EvaluationMode


@dataclass
class EvaluationConfig:
    """评估配置Schema"""
    mode: EvaluationMode = EvaluationMode.BACKTEST
    start_date: datetime.datetime | None = None
    end_date: datetime.datetime | None = None
    n_episodes: int = 10
    n_folds: int = 5
    n_simulations: int = 1000
    confidence_level: float = 0.95
    benchmark_symbol: str = "SPY"
    risk_free_rate: float = 0.02
    enable_detailed_analysis: bool = True
    save_results: bool = True
    results_dir: str = "data_cache/evaluation_results"


@dataclass
class PerformanceMetrics:
    """35字段完整性能指标Schema - 支持AI进化框架和新颖性评估
    
    作为系统唯一性能指标契约，涵盖传统量化指标与AI进化框架核心指标。
    所有评估模块必须基于此Schema输出标准化指标，确保跨模块兼容性。
    """
    
    # 收益指标组 (3字段) - 衡量策略盈利能力的核心指标
    total_return: float = 0.0        # 总收益率
    annualized_return: float = 0.0   # 年化收益率
    cumulative_return: float = 0.0   # 累计收益率
    
    # 风险指标组 (5字段) - 衡量策略风险暴露与下行保护能力
    volatility: float = 0.0          # 收益率波动率
    max_drawdown: float = 0.0        # 最大回撤
    var_95: float = 0.0              # 95%置信度风险价值
    cvar_95: float = 0.0             # 95%置信度条件风险价值
    downside_deviation: float = 0.0  # 下行偏差 - 衡量负收益波动
    
    # 效率指标组 (4字段) - 衡量风险调整后收益效率
    sharpe_ratio: float = 0.0        # 夏普比率 - 超额收益/总风险
    sortino_ratio: float = 0.0       # 索提诺比率 - 超额收益/下行风险
    calmar_ratio: float = 0.0        # 卡玛比率 - 年化收益/最大回撤
    information_ratio: float = 0.0   # 信息比率 - 超额收益/跟踪误差
    
    # 稳定性指标组 (6字段) - 衡量策略表现的一致性与稳定性
    win_rate: float = 0.0            # 胜率 - 盈利交易占比
    profit_factor: float = 0.0       # 盈亏比 - 总盈利/总亏损
    recovery_factor: float = 0.0     # 恢复因子 - 净利润/最大回撤
    stability_ratio: float = 0.0     # 稳定性比率
    consistency_score: float = 0.0   # 一致性评分 - 收益分布一致性
    stability_score: float = 0.0     # 稳定性评分 - 整体表现稳定性
    
    # 行为指标组 (3字段) - 衡量策略交易行为特征
    trade_frequency: float = 0.0     # 交易频率 - 单位时间交易次数
    avg_holding_period: float = 0.0  # 平均持仓周期
    turnover_rate: float = 0.0       # 换手率 - 资产周转速度
    
    # 相对指标组 (3字段) - 衡量相对基准的表现
    alpha: float = 0.0               # 阿尔法 - 相对基准超额收益
    beta: float = 0.0                # 贝塔 - 相对基准敏感度
    tracking_error: float = 0.0      # 跟踪误差 - 相对基准偏离度
    
    # 交易统计指标组 (5字段) - 详细交易执行统计
    total_trades: int = 0            # 总交易次数
    winning_trades: int = 0          # 盈利交易次数
    losing_trades: int = 0           # 亏损交易次数
    avg_trade_duration: float = 0.0  # 平均交易持续时间
    
    # 适应性指标组 (4字段) - AI进化框架核心：衡量策略环境适应能力
    volatility_adaptation: float = 0.0  # 波动率适应性 - 不同波动环境表现
    trend_adaptation: float = 0.0       # 趋势适应性 - 趋势/震荡环境表现
    trade_efficiency: float = 0.0       # 交易效率 - 交易执行质量
    position_efficiency: float = 0.0    # 仓位效率 - 资金利用效率
    
    # 新颖性指标组 (3字段) - AI进化框架核心：衡量策略创新性与多样性
    novelty_score: float = 0.0       # 新颖性评分 - 策略独特性程度
    diversity_score: float = 0.0     # 多样性评分 - 策略行为多样性
    innovation_index: float = 0.0    # 创新指数 - 综合创新能力评估

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            # 收益指标
            "total_return": self.total_return,
            "annualized_return": self.annualized_return,
            "cumulative_return": self.cumulative_return,
            
            # 风险指标
            "volatility": self.volatility,
            "max_drawdown": self.max_drawdown,
            "var_95": self.var_95,
            "cvar_95": self.cvar_95,
            "downside_deviation": self.downside_deviation,
            
            # 效率指标
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "calmar_ratio": self.calmar_ratio,
            "information_ratio": self.information_ratio,
            
            # 稳定性指标
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "recovery_factor": self.recovery_factor,
            "stability_ratio": self.stability_ratio,
            "consistency_score": self.consistency_score,
            "stability_score": self.stability_score,
            
            # 行为指标
            "trade_frequency": self.trade_frequency,
            "avg_holding_period": self.avg_holding_period,
            "turnover_rate": self.turnover_rate,
            
            # 相对指标
            "alpha": self.alpha,
            "beta": self.beta,
            "tracking_error": self.tracking_error,
            
            # 交易统计指标
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "avg_trade_duration": self.avg_trade_duration,
            
            # 适应性指标
            "volatility_adaptation": self.volatility_adaptation,
            "trend_adaptation": self.trend_adaptation,
            "trade_efficiency": self.trade_efficiency,
            "position_efficiency": self.position_efficiency,
            
            # 新颖性指标
            "novelty_score": self.novelty_score,
            "diversity_score": self.diversity_score,
            "innovation_index": self.innovation_index,
        }


@dataclass
class EvaluationResult:
    """评估结果Schema"""
    model_name: str
    evaluation_mode: EvaluationMode
    start_date: datetime.datetime
    end_date: datetime.datetime
    duration_days: int
    
    # 性能指标
    metrics: PerformanceMetrics
    
    # 详细数据
    portfolio_history: pd.DataFrame | None = None
    trade_history: list[dict[str, Any]] | None = None
    daily_returns: pd.Series | None = None
    benchmark_returns: pd.Series | None = None
    
    # 统计信息
    confidence_intervals: dict[str, tuple[float, float]] | None = None
    statistical_tests: dict[str, Any] | None = None
    
    # 元数据
    evaluation_timestamp: datetime.datetime | None = None
    evaluation_config: EvaluationConfig | None = None
    
    def __post_init__(self):
        if self.evaluation_timestamp is None:
            self.evaluation_timestamp = datetime.datetime.now()


class IEvaluator(ABC):
    """统一评估器接口契约（重构后的标准接口）"""
    
    @abstractmethod
    def evaluate(
        self,
        model_or_engine: Any,
        test_data: Any,
        config: EvaluationConfig | None = None,
        model_type: str = "auto"
    ) -> EvaluationResult:
        """统一评估接口
        
        Args:
            model_or_engine: 模型或训练引擎
            test_data: 测试数据
            config: 评估配置
            model_type: 模型类型 ("rl", "supervised", "auto")
            
        Returns:
            EvaluationResult: 评估结果
        """
        pass
    
    @abstractmethod
    def get_supported_evaluators(self) -> list[EvaluatorType]:
        """获取支持的评估器类型
        
        Returns:
            List[EvaluatorType]: 支持的评估器类型列表
        """
        pass
    
    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """健康检查
        
        Returns:
            Dict[str, Any]: 健康状态信息
        """
        pass


# I/O对齐矩阵
IO_ALIGNMENT_MATRIX = {
    "evaluate": {
        "input": {
            "model_or_engine": "Any - 模型实例或训练引擎",
            "test_data": "Any - 测试数据（gym.Env或Dict）",
            "config": "Optional[EvaluationConfig] - 评估配置",
            "model_type": "str - 模型类型标识"
        },
        "output": {
            "type": "EvaluationResult",
            "fields": {
                "model_name": "str - 模型名称",
                "evaluation_mode": "EvaluationMode - 评估模式",
                "metrics": "PerformanceMetrics - 完整性能指标",
                "portfolio_history": "Optional[pd.DataFrame] - 投资组合历史",
                "trade_history": "Optional[List[Dict]] - 交易历史"
            }
        }
    },
    "get_supported_evaluators": {
        "input": {},
        "output": {
            "type": "List[EvaluatorType]",
            "description": "支持的评估器类型列表"
        }
    },
    "health_check": {
        "input": {},
        "output": {
            "type": "Dict[str, Any]",
            "description": "健康状态信息"
        }
    }
}