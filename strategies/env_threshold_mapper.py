import numpy as np
import pandas as pd
from sklearn.exceptions import NotFittedError
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from strategies.risk.risk_manager import RiskManager
from zcore.evaluation.ssot_evaluator import SSOTEvaluator
from zinfra.logging.log_config import get_logger
from zservices.market_env.market_env_factory import MarketEnvJudge


class EnvironmentThresholdMapper:
    """环境-阈值映射器(ETM)，根据市场环境动态调整风险阈值。"""

    def __init__(
        self,
        risk_manager: RiskManager,
        market_env_judge: MarketEnvJudge,
        evaluator: SSOTEvaluator,
        var_scaler_bounds: tuple[float, float] = (0.70, 1.15),
        single_name_scaler_bounds: tuple[float, float] = (0.80, 1.20),
        strong_sector_boost: float = 0.20,
        smoothing_window: int = 5,
    ):
        """初始化环境阈值映射器

        Args:
            risk_manager: 风险管理器实例
            market_env_judge: 市场环境判断器实例
            evaluator: 评估器实例
            var_scaler_bounds: VaR缩放系数的上下限
            single_name_scaler_bounds: 单票集中度缩放系数的上下限
            strong_sector_boost: 强势行业个股集中度额外提升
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

        # 存储缩放系数历史，用于平滑
        self.history_var_scalers: list[float] = []
        self.history_single_name_scalers: list[float] = []

        # 开关状态
        self.enabled = True
        self.logger.info("EnvironmentThresholdMapper initialized")

    def _get_market_features(self) -> dict[str, float]:
        """获取市场环境特征

        Returns:
            包含市场特征的字典

        """
        market_regime = self.market_env_judge.get_market_regime()
        market_features = {
            "regime_bull": 1.0 if market_regime == "bull" else 0.0,
            "regime_bear": 1.0 if market_regime == "bear" else 0.0,
            "regime_volatile": 1.0 if market_regime == "volatile" else 0.0,
        }
        return market_features

    def _get_portfolio_features(self) -> dict[str, float]:
        """获取组合风险特征
        Returns:
            包含组合风险特征的字典
        """
        risk_report = self.risk_manager.get_risk_report()
        risk_params = risk_report.get("risk_parameters", {})

        return {
            "portfolio_var": risk_params.get("var_max", 0.0),
            "portfolio_cvar": risk_params.get("cvar_max", 0.0),
        }

    def _get_sector_features(self) -> dict[str, dict[str, float]]:
        """获取行业特征

        Returns:
            行业特征字典

        """
        sector_features: dict[str, dict[str, float]] = {}
        sector_data: dict[str, dict[str, float]] = {}  # Placeholder for where sector data would be fetched
        for sector, data in sector_data.items():
            sector_features[sector] = {
                "relative_strength": data.get("relative_strength", 0.0),
                "trend_persistence": data.get("trend_persistence", 0.0),
                "breadth": data.get("breadth", 0.0),
            }
        return sector_features

    def _generate_scaling_factors(self) -> tuple[float, float]:
        """生成缩放系数

        Returns:
            (VaR缩放系数, 单票集中度缩放系数)

        """
        if not self.enabled:
            return 1.0, 1.0

        market_features = self._get_market_features()
        portfolio_features = self._get_portfolio_features()
        features = {**market_features, **portfolio_features}
        feature_vector = pd.DataFrame([features])

        try:
            if not hasattr(self.scaler, "scale_"):
                x_scaled = self.scaler.fit_transform(feature_vector)
            else:
                x_scaled = self.scaler.transform(feature_vector)
        except Exception as e:
            self.logger.error(f"Error during feature scaling: {e}")
            return 1.0, 1.0

        try:
            var_scaler = self.var_scaler_model.predict(x_scaled)[0]
            single_name_scaler = self.single_name_scaler_model.predict(x_scaled)[0]
        except NotFittedError:
            self.logger.warning("Scaler models not fitted, returning default factors.")
            return 1.0, 1.0

        var_scaler = np.clip(var_scaler, self.var_scaler_bounds[0], self.var_scaler_bounds[1])
        single_name_scaler = np.clip(
            single_name_scaler,
            self.single_name_scaler_bounds[0],
            self.single_name_scaler_bounds[1],
        )

        self.history_var_scalers.append(var_scaler)
        self.history_single_name_scalers.append(single_name_scaler)

        if len(self.history_var_scalers) > self.smoothing_window:
            self.history_var_scalers.pop(0)
        if len(self.history_single_name_scalers) > self.smoothing_window:
            self.history_single_name_scalers.pop(0)

        smoothed_var_scaler = float(np.mean(self.history_var_scalers))
        smoothed_single_name_scaler = float(np.mean(self.history_single_name_scalers))

        self.logger.info(
            f"Generated scaling factors: VaR={smoothed_var_scaler:.2f}, "
            f"SingleName={smoothed_single_name_scaler:.2f}",
        )
        return smoothed_var_scaler, smoothed_single_name_scaler

    def get_adjusted_thresholds(self) -> dict[str, float]:
        """获取调整后的风险阈值
        Returns:
            调整后的风险阈值字典
        """
        base_thresholds = self.risk_manager.get_base_thresholds()
        var_scaler, single_name_scaler = self._generate_scaling_factors()

        adjusted_thresholds = {
            "var_max": base_thresholds.get("var_max", 0.0) * var_scaler,
            "cvar_max": base_thresholds.get("cvar_max", 0.0) * var_scaler,
            "single_name_max": base_thresholds.get("single_name_max", 0.0) * single_name_scaler,
            "volatility_target": base_thresholds.get("volatility_target", 0.0) * var_scaler,
        }
        return adjusted_thresholds

    def get_sector_boosts(self) -> dict[str, float]:
        """获取行业加成系数

        Returns:
            行业加成系数字典

        """
        if not self.enabled:
            return {}

        sector_features = self._get_sector_features()
        sector_boosts = {}

        for sector, features in sector_features.items():
            if features["relative_strength"] > 0.7 and features["trend_persistence"] > 0.5:
                sector_boosts[sector] = 1.0 + self.strong_sector_boost
                self.logger.info(f"Sector {sector} identified as strong, applying boost.")
            else:
                sector_boosts[sector] = 1.0
        return sector_boosts

    def update_models(self, x: pd.DataFrame, y_var: pd.Series, y_single: pd.Series) -> None:
        """更新缩放系数模型

        Args:
            x: 特征数据
            y_var: VaR缩放系数标签
            y_single: 单票集中度缩放系数标签

        """
        x_scaled = self.scaler.fit_transform(x)
        self.var_scaler_model.fit(x_scaled, y_var)
        self.single_name_scaler_model.fit(x_scaled, y_single)
        self.logger.info("Updated EnvironmentThresholdMapper models")

    def toggle_enabled(self, enabled: bool) -> None:
        """开关环境阈值映射器功能
        Args:
            enabled: 是否启用
        """
        self.enabled = enabled
        self.logger.info(f"EnvironmentThresholdMapper enabled status set to: {enabled}")
