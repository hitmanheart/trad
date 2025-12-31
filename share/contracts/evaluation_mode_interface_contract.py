"""EvaluationMode 接口契约与 I/O 对齐矩阵

本文件定义了 EvaluationMode 枚举在整个系统中的统一使用规范，
确保所有模块对评估模式的理解和处理保持一致。

设计原则：
1. 类型安全 - 统一使用 EvaluationMode 枚举，避免字符串常量
2. 接口一致 - 所有评估器必须实现相同的模式支持接口
3. 向后兼容 - 提供字符串兼容性辅助方法
4. 扩展性 - 支持新增评估模式的标准化流程

契约版本：v1.0
最后更新：2025-01-25
"""

from dataclasses import dataclass
from typing import Any, Protocol

from share.contracts.evaluation_contracts import EvaluationMode


class EvaluationModeSupport(Protocol):
    """评估模式支持接口协议

    所有评估器必须实现此协议，确保模式支持的一致性。
    """

    def get_supported_modes(self) -> list[EvaluationMode]:
        """获取支持的评估模式列表

        Returns:
            list[EvaluationMode]: 支持的评估模式枚举列表

        """
        ...

    def get_supported_mode_values(self) -> list[str]:
        """获取支持的评估模式值列表（字符串兼容性）

        Returns:
            list[str]: 支持的评估模式值列表

        """
        ...

    def validate_mode(self, mode: EvaluationMode | str) -> bool:
        """验证评估模式是否支持

        Args:
            mode: 评估模式（枚举或字符串）

        Returns:
            bool: 是否支持该模式

        """
        ...


@dataclass
class EvaluationModeContract:
    """评估模式契约定义

    定义每个评估模式的标准行为、输入输出要求和处理逻辑。
    """

    mode: EvaluationMode
    description: str
    required_config_fields: list[str]
    optional_config_fields: list[str]
    expected_output_fields: list[str]
    processing_requirements: dict[str, Any]
    compatibility_notes: str = ""


# ============================================================================
# I/O 对齐矩阵 - 定义各评估模式的输入输出规范
# ============================================================================

EVALUATION_MODE_CONTRACTS = {
    EvaluationMode.TRAINING: EvaluationModeContract(
        mode=EvaluationMode.TRAINING,
        description="训练期评估 - 用于模型训练过程中的性能评估",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "learning_rate",
            "epochs",
            "batch_size",
        ],
        expected_output_fields=[
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "sharpe_ratio",
            "training_metrics",
        ],
        processing_requirements={
            "data_split": "training_set",
            "validation": "cross_validation",
            "metrics_focus": "learning_progress",
            "save_model": True,
        },
        compatibility_notes="与所有评估器兼容，是默认支持模式",
    ),
    EvaluationMode.VALIDATION: EvaluationModeContract(
        mode=EvaluationMode.VALIDATION,
        description="验证期评估 - 用于模型验证和超参数调优",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "validation_split_ratio",
        ],
        expected_output_fields=[
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "sharpe_ratio",
            "validation_metrics",
            "overfitting_score",
        ],
        processing_requirements={
            "data_split": "validation_set",
            "validation": "holdout_validation",
            "metrics_focus": "generalization",
            "save_model": False,
        },
        compatibility_notes="与所有评估器兼容",
    ),
    EvaluationMode.TESTING: EvaluationModeContract(
        mode=EvaluationMode.TESTING,
        description="测试期评估 - 用于最终模型性能测试",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
        ],
        expected_output_fields=[
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "sharpe_ratio",
            "test_metrics",
            "final_performance",
        ],
        processing_requirements={
            "data_split": "test_set",
            "validation": "final_evaluation",
            "metrics_focus": "production_readiness",
            "save_model": False,
        },
        compatibility_notes="与所有评估器兼容，用于最终评估",
    ),
    EvaluationMode.PRODUCTION: EvaluationModeContract(
        mode=EvaluationMode.PRODUCTION,
        description="生产环境评估 - 用于实时交易环境的性能监控",
        required_config_fields=[
            "symbol",
            "initial_capital",
            "real_time_data_source",
            "realtime_data_source",
            "risk_management",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "monitoring_interval",
            "alert_thresholds",
        ],
        expected_output_fields=[
            "real_time_return",
            "current_drawdown",
            "live_sharpe_ratio",
            "position_metrics",
            "risk_metrics",
            "alert_status",
        ],
        processing_requirements={
            "data_split": "real_time_stream",
            "validation": "continuous_monitoring",
            "metrics_focus": "risk_management",
            "save_model": False,
        },
        compatibility_notes="需要实时数据支持，部分评估器可能不支持",
    ),
    EvaluationMode.BACKTEST: EvaluationModeContract(
        mode=EvaluationMode.BACKTEST,
        description="回测评估 - 基于历史数据的策略回测",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
            "market_data_source",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "rebalance_frequency",
            "lookback_window",
            "commission_rate",
        ],
        expected_output_fields=[
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "sharpe_ratio",
            "calmar_ratio",
            "trade_statistics",
        ],
        processing_requirements={
            "data_split": "historical_data",
            "validation": "walk_forward",
            "metrics_focus": "historical_performance",
            "save_model": True,
        },
        compatibility_notes="主要用于RL和量化策略评估",
    ),
    EvaluationMode.FORWARD_TEST: EvaluationModeContract(
        mode=EvaluationMode.FORWARD_TEST,
        description="前向测试 - 基于未来数据的策略验证",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "forward_period",
            "rolling_window",
        ],
        expected_output_fields=[
            "forward_return",
            "forward_volatility",
            "forward_sharpe",
            "consistency_score",
            "forward_metrics",
        ],
        processing_requirements={
            "data_split": "forward_period",
            "validation": "out_of_sample",
            "metrics_focus": "future_performance",
            "save_model": False,
        },
        compatibility_notes="需要未来数据，主要用于策略验证",
    ),
    EvaluationMode.CROSS_VALIDATION: EvaluationModeContract(
        mode=EvaluationMode.CROSS_VALIDATION,
        description="交叉验证 - 多折交叉验证评估",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
            "n_folds",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "fold_strategy",
            "shuffle_data",
        ],
        expected_output_fields=[
            "cv_mean_return",
            "cv_std_return",
            "cv_sharpe_ratio",
            "fold_results",
            "stability_metrics",
        ],
        processing_requirements={
            "data_split": "k_fold_splits",
            "validation": "cross_validation",
            "metrics_focus": "robustness",
            "save_model": False,
        },
        compatibility_notes="计算密集，主要用于模型选择",
    ),
    EvaluationMode.MONTE_CARLO: EvaluationModeContract(
        mode=EvaluationMode.MONTE_CARLO,
        description="蒙特卡洛模拟 - 基于随机模拟的风险评估",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
            "n_simulations",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "confidence_levels",
            "random_seed",
        ],
        expected_output_fields=[
            "mc_mean_return",
            "mc_var",
            "mc_cvar",
            "confidence_intervals",
            "simulation_results",
            "risk_metrics",
        ],
        processing_requirements={
            "data_split": "bootstrap_samples",
            "validation": "statistical_significance",
            "metrics_focus": "risk_assessment",
            "save_model": False,
        },
        compatibility_notes="计算密集，需要随机数生成器支持",
    ),
    # === 扩展交易模式（整合111目录） ===
    EvaluationMode.LIVE_TRADING: EvaluationModeContract(
        mode=EvaluationMode.LIVE_TRADING,
        description="实盘交易 - 真实市场环境下的策略执行",
        required_config_fields=[
            "symbol",
            "initial_capital",
            "broker_config",
            "real_time_data_source",
        ],
        optional_config_fields=[
            "risk_limits",
            "position_limits",
            "stop_loss",
            "take_profit",
            "monitoring_interval",
            "alert_settings",
        ],
        expected_output_fields=[
            "live_return",
            "live_drawdown",
            "live_sharpe",
            "position_status",
            "risk_exposure",
            "execution_quality",
            "slippage_analysis",
        ],
        processing_requirements={
            "data_split": "real_time_stream",
            "validation": "real_time_monitoring",
            "metrics_focus": "execution_performance",
            "save_model": True,
        },
        compatibility_notes="需要实盘交易接口，高风险模式",
    ),
    EvaluationMode.PAPER_TRADING: EvaluationModeContract(
        mode=EvaluationMode.PAPER_TRADING,
        description="模拟交易 - 实时数据环境下的模拟交易",
        required_config_fields=[
            "symbol",
            "initial_capital",
            "real_time_data_source",
            "realtime_data_source",
            "risk_management",
        ],
        optional_config_fields=[
            "simulated_slippage",
            "simulated_commission",
            "latency_simulation",
            "market_impact_model",
            "monitoring_interval",
        ],
        expected_output_fields=[
            "paper_return",
            "paper_drawdown",
            "paper_sharpe",
            "simulated_trades",
            "execution_simulation",
            "market_impact_analysis",
        ],
        processing_requirements={
            "data_split": "real_time_stream",
            "validation": "simulation_accuracy",
            "metrics_focus": "strategy_validation",
            "save_model": False,
        },
        compatibility_notes="安全的实时策略测试环境",
    ),
    EvaluationMode.WALK_FORWARD: EvaluationModeContract(
        mode=EvaluationMode.WALK_FORWARD,
        description="滚动窗口分析 - 时间序列上的滚动优化和测试",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
            "training_window",
            "testing_window",
            "step_size",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "reoptimization_frequency",
            "parameter_stability_check",
        ],
        expected_output_fields=[
            "wf_total_return",
            "wf_stability_score",
            "parameter_drift",
            "period_results",
            "optimization_history",
            "robustness_metrics",
        ],
        processing_requirements={
            "data_split": "rolling_windows",
            "validation": "out_of_sample_testing",
            "metrics_focus": "parameter_stability",
            "save_model": True,
        },
        compatibility_notes="计算密集，适用于参数优化验证",
    ),
    EvaluationMode.BOOTSTRAP: EvaluationModeContract(
        mode=EvaluationMode.BOOTSTRAP,
        description="自助法重采样 - 基于重采样的统计推断",
        required_config_fields=[
            "symbol",
            "start_date",
            "end_date",
            "initial_capital",
            "n_bootstrap",
        ],
        optional_config_fields=[
            "benchmark_symbol",
            "risk_free_rate",
            "commission",
            "slippage",
            "block_size",
            "confidence_levels",
            "random_seed",
        ],
        expected_output_fields=[
            "bootstrap_mean",
            "bootstrap_std",
            "confidence_intervals",
            "bootstrap_distribution",
            "statistical_significance",
        ],
        processing_requirements={
            "data_split": "bootstrap_samples",
            "validation": "statistical_inference",
            "metrics_focus": "statistical_robustness",
            "save_model": False,
        },
        compatibility_notes="统计推断工具，需要大量计算资源",
    ),
}


# ============================================================================
# 模式兼容性矩阵 - 定义各评估器对不同模式的支持情况
# ============================================================================

EVALUATOR_MODE_COMPATIBILITY = {
    "UnifiedTrainingEvaluator": {
        "supported_modes": [
            # 基础训练模式
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING,
            EvaluationMode.PRODUCTION,
            # RL评估模式（整合111目录）
            EvaluationMode.BACKTEST,
            EvaluationMode.FORWARD_TEST,
            EvaluationMode.CROSS_VALIDATION,
            EvaluationMode.MONTE_CARLO,
            # 扩展交易模式
            EvaluationMode.LIVE_TRADING,
            EvaluationMode.PAPER_TRADING,
            EvaluationMode.WALK_FORWARD,
            EvaluationMode.BOOTSTRAP,
        ],
        "default_mode": EvaluationMode.TRAINING,
        "notes": "统一评估器，支持所有评估模式（整合111目录完整能力）",
    },
    "RLUnifiedEvaluator": {
        "supported_modes": [
            EvaluationMode.BACKTEST,
            EvaluationMode.FORWARD_TEST,
            EvaluationMode.CROSS_VALIDATION,
            EvaluationMode.MONTE_CARLO,
        ],
        "default_mode": EvaluationMode.BACKTEST,
        "notes": "RL专用评估器，支持所有RL模式",
    },
    "SSOTEvaluator": {
        "supported_modes": [
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING,
        ],
        "default_mode": EvaluationMode.TRAINING,
        "notes": "SSOT评估器，支持训练/验证/测试模式（用于决策-绩效关联分析）",
    },
    "BacktestEngine": {
        "supported_modes": [
            EvaluationMode.BACKTEST,
            EvaluationMode.FORWARD_TEST,
            EvaluationMode.WALK_FORWARD,
        ],
        "default_mode": EvaluationMode.BACKTEST,
        "notes": "回测引擎兼容入口：唯一真实实现收敛为“逐日回测（T+1开盘成交）”；此处保留名称以兼容历史导入面",
    },
}


# ============================================================================
# 迁移指南 - 从字符串到枚举的迁移路径
# ============================================================================

STRING_TO_ENUM_MAPPING = {
    # 基础模式映射
    "training": EvaluationMode.TRAINING,
    "validation": EvaluationMode.VALIDATION,
    "testing": EvaluationMode.TESTING,
    "production": EvaluationMode.PRODUCTION,
    # RL模式映射
    "backtest": EvaluationMode.BACKTEST,
    "forward_test": EvaluationMode.FORWARD_TEST,
    "cross_validation": EvaluationMode.CROSS_VALIDATION,
    "monte_carlo": EvaluationMode.MONTE_CARLO,
    # 扩展交易模式映射（整合111目录）
    "live_trading": EvaluationMode.LIVE_TRADING,
    "paper_trading": EvaluationMode.PAPER_TRADING,
    "walk_forward": EvaluationMode.WALK_FORWARD,
    "bootstrap": EvaluationMode.BOOTSTRAP,
    # 兼容性映射（历史遗留）
    "train": EvaluationMode.TRAINING,
    "val": EvaluationMode.VALIDATION,
    "test": EvaluationMode.TESTING,
    "prod": EvaluationMode.PRODUCTION,
    "bt": EvaluationMode.BACKTEST,
    "ft": EvaluationMode.FORWARD_TEST,
    "cv": EvaluationMode.CROSS_VALIDATION,
    "mc": EvaluationMode.MONTE_CARLO,
    "live": EvaluationMode.LIVE_TRADING,
    "paper": EvaluationMode.PAPER_TRADING,
    "wf": EvaluationMode.WALK_FORWARD,
    "bs": EvaluationMode.BOOTSTRAP,
}


def convert_string_to_enum(mode_str: str) -> EvaluationMode:
    """将字符串模式转换为枚举

    Args:
        mode_str: 字符串模式

    Returns:
        EvaluationMode: 对应的枚举值

    Raises:
        ValueError: 不支持的模式字符串

    """
    if mode_str in STRING_TO_ENUM_MAPPING:
        return STRING_TO_ENUM_MAPPING[mode_str]

    raise ValueError(
        f"不支持的评估模式: {mode_str}，支持的模式: {list(STRING_TO_ENUM_MAPPING.keys())}",
    )


def get_mode_contract(mode: EvaluationMode) -> EvaluationModeContract:
    """获取评估模式的契约定义

    Args:
        mode: 评估模式枚举

    Returns:
        EvaluationModeContract: 模式契约定义

    Raises:
        ValueError: 不支持的评估模式

    """
    if mode not in EVALUATION_MODE_CONTRACTS:
        raise ValueError(f"未定义的评估模式契约: {mode}")

    return EVALUATION_MODE_CONTRACTS[mode]


def validate_evaluator_mode_support(
    evaluator_name: str,
    mode: EvaluationMode,
) -> bool:
    """验证评估器是否支持指定模式

    Args:
        evaluator_name: 评估器名称
        mode: 评估模式

    Returns:
        bool: 是否支持

    """
    if evaluator_name not in EVALUATOR_MODE_COMPATIBILITY:
        return False

    supported_modes = EVALUATOR_MODE_COMPATIBILITY[evaluator_name]["supported_modes"]
    return mode in supported_modes
