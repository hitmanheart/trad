from typing import Dict, Tuple

import numpy as np
import pandas as pd

from sklearn.exceptions import NotFittedError
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from core.evaluation.ssot_evaluator import SSOTEvaluator
from core.logging.log_config import get_logger
from strategies.market_env_judge import MarketEnvJudge
from strategies.risk.risk_manager import RiskManager


class EnvironmentThresholdMapper:
    """
    环境-阈值映射(ETM)层：根据市场状态动态调整风险阈值
    """

    def __init__(
        self,
        risk_manager: RiskManager,
        market_env_judge: MarketEnvJudge,
        evaluator: SSOTEvaluator,
        var_scaler_bounds: Tuple[float, float] = (0.70, 1.15),
        single_name_scaler_bounds: Tuple[float, float] = (0.80, 1.20),
        strong_sector_boost: float = 0.20,
        smoothing_window: int = 5,
    ):
        """
        初始化环境-阈值映射器

        Args:
            risk_manager: 风险管理器实例
            market_env_judge: 市场环境判断器实例
            evaluator: 评估器实例
            var_scaler_bounds: VaR缩放系数的上下界
            single_name_scaler_bounds: 单票集中度缩放系数的上下界
            strong_sector_boost: 强板块个股的单票集中度提升比例
            smoothing_window: 平滑窗口大小
        """
        self.logger = get_logger(self.__class__.__name__)
        self.risk_manager = risk_manager
        self.market_env_judge = market_env_judge
        self.evaluator = evaluator
        self.var_scaler_bounds = var_scaler_bounds
        self.single_name_scaler_bounds = single_name_scaler_bounds
        self.strong_sector_boost = strong_sector_boost
        self.smoothing_window = smoothing_window

        # 初始化缩放系数模型
        self.var_scaler_model = Ridge(alpha=1.0)
        self.single_name_scaler_model = Ridge(alpha=1.0)
        self.scaler = StandardScaler()

        # 历史缩放系数，用于平滑
        self.history_var_scalers = []
        self.history_single_name_scalers = []

        # 开关控制
        self.enabled = True

        self.logger.info("EnvironmentThresholdMapper initialized")

    def _get_market_features(self) -> Dict[str, float]:
        """
        获取市场环境特征

        Returns:
            包含市场特征的字典
        """
        # 从MarketEnvJudge获取市场状态
        market_regime = self.market_env_judge.get_current_regime()
        regime_features = {
            "regime_bull": 1.0 if market_regime == "bull" else 0.0,
            "regime_bear": 1.0 if market_regime == "bear" else 0.0,
            "regime_volatile": 1.0 if market_regime == "volatile" else 0.0,
        }

        # 获取市场指标
        market_features = self.evaluator.get_market_metrics()

        # 合并特征
        market_features.update(regime_features)

        return market_features

    def _get_portfolio_features(self) -> Dict[str, float]:
        """
        获取组合当前风险状态特征

        Returns:
            包含组合风险特征的字典
        """
        # get_current_risk_metrics 已被重构, 使用 get_risk_report 替代
        portfolio_risk_report = self.risk_manager.get_risk_report()

        # 从报告中提取所需指标，如果不存在则使用默认值
        # 注意：这里的 'trader_performance' 可能需要根据实际场景选择正确的交易员
        # 此处简化处理，直接获取，或从 risk_parameters 中获取
        trader_performance = portfolio_risk_report.get("trader_performance", {})
        # Assuming single trader for now or aggregated performance
        perf_values = next(iter(trader_performance.values())) if trader_performance else {}

        risk_params = portfolio_risk_report.get("risk_parameters", {})

        return {
            "portfolio_vol": risk_params.get("volatility_target", 0.0),
            "portfolio_var": risk_params.get("var_max", 0.0),
            "portfolio_cvar": risk_params.get("cvar_max", 0.0),
            "portfolio_mdd": perf_values.get("max_drawdown", 0.0),
        }

    def _get_sector_features(self) -> Dict[str, Dict[str, float]]:
        """
        获取板块特征

        Returns:
            板块特征字典
        """
        # 获取板块相对强弱和趋势
        sector_data = self.evaluator.get_sector_metrics()

        return {
            sector: {
                "relative_strength": data.get("relative_strength", 0.0),
                "trend_persistence": data.get("trend_persistence", 0.0),
                "breadth": data.get("breadth", 0.0),
            }
            for sector, data in sector_data.items()
        }

    def _generate_scaling_factors(self) -> Tuple[float, float]:
        """
        生成缩放系数

        Returns:
            (VaR缩放系数, 单票集中度缩放系数)
        """
        if not self.enabled:
            return 1.0, 1.0

        # 获取特征
        market_features = self._get_market_features()
        portfolio_features = self._get_portfolio_features()

        # 合并特征
        all_features = {**market_features, **portfolio_features}

        # 特征向量化
        feature_vector = np.array(list(all_features.values())).reshape(1, -1)

        # 特征标准化
        try:
            scaled_features = self.scaler.transform(feature_vector)
        except ValueError:
            # 如果是首次运行，使用fit_transform
            scaled_features = self.scaler.fit_transform(feature_vector)

        # 预测缩放系数（未训练时回退为1.0，避免 NotFittedError）
        try:
            var_scaler = self.var_scaler_model.predict(scaled_features)[0]
            single_name_scaler = self.single_name_scaler_model.predict(scaled_features)[0]
        except NotFittedError:
            var_scaler = 1.0
            single_name_scaler = 1.0

        # 应用上下界
        var_scaler = np.clip(var_scaler, self.var_scaler_bounds[0], self.var_scaler_bounds[1])
        single_name_scaler = np.clip(
            single_name_scaler, self.single_name_scaler_bounds[0], self.single_name_scaler_bounds[1]
        )

        # 添加到历史记录并应用平滑
        self.history_var_scalers.append(var_scaler)
        self.history_single_name_scalers.append(single_name_scaler)

        # 保持历史记录长度
        if len(self.history_var_scalers) > self.smoothing_window:
            self.history_var_scalers.pop(0)
            self.history_single_name_scalers.pop(0)

        # 计算平滑后的缩放系数
        smoothed_var_scaler = np.mean(self.history_var_scalers)
        smoothed_single_name_scaler = np.mean(self.history_single_name_scalers)

        self.logger.info(
            f"Generated scaling factors: VaR={smoothed_var_scaler:.2f}, SingleName={smoothed_single_name_scaler:.2f}"
        )

        return smoothed_var_scaler, smoothed_single_name_scaler

    def get_adjusted_thresholds(self) -> Dict[str, float]:
        """
        获取调整后的风险阈值

        Returns:
            调整后的风险阈值字典
        """
        # 获取基础阈值
        base_thresholds = self.risk_manager.config

        # 生成缩放系数
        var_scaler, single_name_scaler = self._generate_scaling_factors()

        # 调整阈值
        adjusted_thresholds = {
            "var_max": base_thresholds["var_max"] * var_scaler,
            "cvar_max": base_thresholds["cvar_max"] * var_scaler,
            "single_name_max": base_thresholds["single_name_max"] * single_name_scaler,
            "volatility_target": base_thresholds["volatility_target"] * var_scaler,
        }

        return adjusted_thresholds

    def get_sector_boosts(self) -> Dict[str, float]:
        """
        获取板块加成系数

        Returns:
            板块加成系数字典
        """
        if not self.enabled:
            return {}

        sector_features = self._get_sector_features()

        # 判断强板块并应用加成
        sector_boosts = {}
        for sector, features in sector_features.items():
            # 简单规则：相对强弱>0.7且趋势持续性>0.5视为强板块
            if features["relative_strength"] > 0.7 and features["trend_persistence"] > 0.5:
                sector_boosts[sector] = 1.0 + self.strong_sector_boost
                self.logger.info(
                    f"Sector {sector} identified as strong, applying boost of {self.strong_sector_boost:.0%}"
                )
            else:
                sector_boosts[sector] = 1.0

        return sector_boosts

    def update_models(self, x: pd.DataFrame, y_var: pd.Series, y_single: pd.Series) -> None:
        """
        更新缩放系数模型

        Args:
            X: 特征数据
            y_var: VaR缩放系数标签
            y_single: 单票集中度缩放系数标签
        """
        # 标准化特征
        x_scaled = self.scaler.fit_transform(x)

        # 更新模型
        self.var_scaler_model.fit(x_scaled, y_var)
        self.single_name_scaler_model.fit(x_scaled, y_single)

        self.logger.info("Updated EnvironmentThresholdMapper models")

    def toggle_enabled(self, enabled: bool) -> None:
        """
        开关环境-阈值映射功能

        Args:
            enabled: 是否启用
        """
        self.enabled = enabled
        status = "enabled" if enabled else "disabled"
        self.logger.info(f"EnvironmentThresholdMapper {status}")


# 示例用法
if __name__ == "__main__":
    # 假设已有以下实例
    # risk_manager = RiskManager(...)
    # market_env_judge = MarketEnvJudge(...)
    # evaluator = SSOTEvaluator(...)

    # etm = EnvironmentThresholdMapper(risk_manager, market_env_judge, evaluator)
    # adjusted_thresholds = etm.get_adjusted_thresholds()
    # sector_boosts = etm.get_sector_boosts()
    pass
