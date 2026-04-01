import logging
from abc import abstractmethod
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

# stable_baselines3 是可选依赖：
# - 生产/训练环境通常会安装；
# - 但在部分“只跑计划生成/治理/CI 单测”的环境里可能缺失。
# 缺失时允许导入通过（让不依赖 RL 的链路可运行），真正用到 RL 算法时再在调用点失败并显式报错。
try:  # pragma: no cover - depends on optional external dependency
    from stable_baselines3.common.base_class import BaseAlgorithm
except Exception:  # pragma: no cover
    BaseAlgorithm = Any  # type: ignore[assignment]

from share.interfaces import IModelArtifactStore
from share.utils.trace_utils import generate_trace_id
from strategies.ai_traders.trader_runtime_support import (
    apply_buy_side_seat_state,
    attach_named_seat_state_features,
    build_runtime_status_summary,
    build_seat_state_feature_snapshot,
    build_technical_feature_snapshot,
    compute_named_seat_current_position_ratio,
    extract_named_seat_feature_snapshot,
    extract_named_seat_state,
)
from strategies.ai_traders.unified_training_engine import TrainingResult
from strategies.moe.interfaces import (
    ActionType,
    ExpertPrediction,
    ExpertType,
    IExpertModel,
    ModelInfo,
    PerformanceFeedback,
    create_expert_prediction,
)

logger = logging.getLogger(__name__)

FORMAL_RL_TRAINING_ENTRYPOINT = "zservices/training/rl_training_runtime.py"
LEGACY_TRAINING_BOUNDARY = "legacy_compatibility_only"


class ModelPersistenceError(RuntimeError):
    pass


class ModelNotFoundError(FileNotFoundError):
    pass


@dataclass
class TrainingConfig:
    """统一训练配置结构 - 支持参数渐进统一"""

    # 基础训练参数
    training_mode: str = "supervised"  # "supervised", "reinforcement", "hybrid"
    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001
    validation_split: float = 0.2

    # 模型参数
    model_type: str = "neural_network"
    model_params: dict[str, Any] = field(default_factory=dict)

    # 评估参数
    evaluation_metrics: list[str] = field(default_factory=lambda: ["accuracy", "loss"])
    early_stopping: bool = True
    patience: int = 10

    # 兼容性参数转换
    legacy_params: dict[str, Any] | None = field(default=None)

    # 审计字段
    trace_id: str = field(default_factory=generate_trace_id)


@dataclass
class EvaluationMetrics:
    """统一评估指标结构"""

    # 基础指标
    accuracy: float = 0.0
    loss: float = 0.0

    # 财务指标
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    total_return: float = 0.0
    win_rate: float = 0.0

    # 模型指标
    precision: float = 0.0
    recall: float = 0.0
    f1_score: float = 0.0

    # 元数据
    evaluation_time: float = 0.0
    sample_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


# 导入现有的TrainingResult类型


class BaseEnvTrader(IExpertModel):
    """AI交易器的抽象基类，定义了统一接口和功能。
    现在实现IExpertModel接口，可作为MoE专家模型使用。

    边界说明：
    - 当前正式 4 trader 训练入口固定为 `zservices/training/rl_training_runtime.py`；
    - 本基类保留的 `prepare_data / create_environment / train_model / coordinate_training`
      只视为历史残留训练壳/协调壳，不得误当正式 scheduler / CLI 训练入口；
    - `training_entry_boundary / formal_training_entrypoint` 这类字段名继续保留，
      仅为兼容既有 manifest、状态摘要与测试留痕，不代表这里仍是正式入口。
    """

    def __init__(self, config: dict[str, Any]):
        """初始化交易器。
        :param config: 包含交易器配置的字典。
        """
        self.config = config
        self.model: BaseAlgorithm | None = None
        self.env: Any = None
        self.is_trained = False
        self.trader_id = config.get("trader_id", self.__class__.__name__)
        self.version = config.get("version", "1.0.0")
        self._artifact_store: IModelArtifactStore | None = None
        self.training_entry_boundary = LEGACY_TRAINING_BOUNDARY
        self.formal_training_entrypoint = FORMAL_RL_TRAINING_ENTRYPOINT

        # 缓存模型ID
        self._model_id = f"{self.trader_id}_{self.version}"

        # 历史基本面兼容开关：
        # - 这里只保留“是否启用”的状态留痕，避免旧配置/诊断断裂；
        # - 正式 RL 训练主链的基本面初始化与有效开关，统一由 rl_training_runtime.py 负责。
        self.enable_fundamental = bool(config.get("enable_fundamental", False))
        self.fundamental_analyzer = None
        self._fundamental_cache: dict[str, Any] = {}  # 基本面数据缓存

    def set_model_artifact_store(self, store: IModelArtifactStore | None) -> None:
        self._artifact_store = store

    # ==================== IExpertModel接口实现 ====================

    def predict(self, features: dict[str, Any], **kwargs) -> ExpertPrediction:
        """实现专家预测接口

        Args:
            features: 输入特征字典，包含市场数据
            **kwargs: 额外参数

        Returns:
            ExpertPrediction: 标准化的专家预测结果

        """
        try:
            # 历史别名兼容：这里只消费 trader 已暴露的信号方法，不改变正式训练入口边界。
            if hasattr(self, "generate_trading_signals"):
                # 如果features包含DataFrame数据，直接使用
                if "data" in features and isinstance(features["data"], pd.DataFrame):
                    prediction_result = self.generate_trading_signals(features["data"])
                else:
                    # 否则尝试从features构建DataFrame
                    data = pd.DataFrame([features]) if features else pd.DataFrame()
                    prediction_result = self.generate_trading_signals(data)
            else:
                # 如果没有generate_trading_signals方法，使用基础预测
                prediction_result = self._basic_predict(features)

            # 转换为标准化的ExpertPrediction格式
            return self._convert_to_expert_prediction(prediction_result, features)

        except Exception as e:
            logger.error(f"专家预测失败 {self.trader_id}: {e}")
            # 返回保守的默认预测
            return create_expert_prediction(
                action=ActionType.HOLD,
                confidence=0.1,
                expected_return=0.0,
                risk_score=0.5,
                reasoning=f"预测异常，采用保守策略: {e!s}",
                expert_id=self.trader_id,
                expert_type=self._get_expert_type(),
            )

    def get_model_info(self) -> ModelInfo:
        """获取模型信息

        Returns:
            ModelInfo: 模型信息对象

        """
        return ModelInfo(
            model_id=self._model_id,
            model_name=self.trader_id,
            model_type=self._get_expert_type(),
            version=self.version,
            training_date=None,  # 可以从模型元数据中获取
            last_update=None,
            performance_metrics=self._get_performance_metrics(),
            hyperparameters=self.config,
            feature_names=self._get_feature_names(),
            is_trained=self.is_trained,
            is_active=True,
        )

    def update_weights(self, performance_feedback: PerformanceFeedback) -> bool:
        """根据性能反馈更新模型权重

        Args:
            performance_feedback: 性能反馈信息

        Returns:
            bool: 更新是否成功

        """
        try:
            logger.info(
                f"更新模型权重 {self.trader_id}: "
                f"准确率={performance_feedback.prediction_accuracy:.3f}",
            )

            # 这里可以实现具体的权重更新逻辑
            # 对于强化学习模型，可能需要重新训练或调整参数

            # 记录性能反馈用于后续分析
            if not hasattr(self, "_performance_history"):
                self._performance_history = []

            self._performance_history.append(
                {
                    "timestamp": performance_feedback.feedback_timestamp,
                    "accuracy": performance_feedback.prediction_accuracy,
                    "actual_return": performance_feedback.actual_return,
                    "risk_adjusted_return": performance_feedback.risk_adjusted_return,
                }
            )

            # 保持历史记录在合理范围内
            if len(self._performance_history) > 100:
                self._performance_history = self._performance_history[-100:]

            return True

        except Exception as e:
            logger.error(f"更新模型权重失败 {self.trader_id}: {e}")
            return False

    def get_confidence_threshold(self) -> float:
        """获取置信度阈值

        Returns:
            float: 置信度阈值 (0-1)

        """
        # 可以根据交易员类型和历史表现动态调整
        base_threshold = self.config.get("confidence_threshold", 0.6)

        # 根据历史表现调整阈值
        if hasattr(self, "_performance_history") and self._performance_history:
            recent_accuracy = sum(p["accuracy"] for p in self._performance_history[-10:]) / min(
                10, len(self._performance_history)
            )
            # 表现好的模型可以降低阈值，表现差的提高阈值
            adjustment = (recent_accuracy - 0.5) * 0.2
            return max(0.1, min(0.9, base_threshold + adjustment))

        return base_threshold

    def is_ready(self) -> bool:
        """检查模型是否准备就绪

        Returns:
            bool: 模型是否可用

        """
        return self.is_trained and self.model is not None

    # ==================== 辅助方法 ====================

    def _get_expert_type(self) -> ExpertType:
        """根据交易员类型返回对应的专家类型"""
        class_name = self.__class__.__name__.lower()

        if "stable" in class_name:
            return ExpertType.STABLE
        if "opportunistic" in class_name:
            return ExpertType.OPPORTUNISTIC
        if "trend" in class_name:
            return ExpertType.TREND
        if "explorer" in class_name:
            return ExpertType.EXPLORER
        return ExpertType.CUSTOM

    def _basic_predict(self, features: dict[str, Any]) -> dict[str, Any]:
        """基础预测方法，当没有generate_trading_signals时使用"""
        return {
            "action": "hold",
            "confidence": 0.5,
            "expected_return": 0.0,
            "risk_score": 0.5,
            "reasoning": "基础预测：保持持有",
        }

    def _convert_to_expert_prediction(
        self,
        prediction_result: dict[str, Any],
        features: dict[str, Any],
    ) -> ExpertPrediction:
        """将交易信号转换为标准化的专家预测格式"""
        # 提取或设置默认值
        action = prediction_result.get("action", "hold")
        confidence = prediction_result.get("confidence", 0.5)
        expected_return = prediction_result.get("expected_return", 0.0)
        risk_score = prediction_result.get("risk_score", 0.5)
        reasoning = prediction_result.get("reasoning", f"{self.__class__.__name__} prediction")

        # 转换动作类型
        if isinstance(action, str):
            action_mapping = {
                "buy": ActionType.BUY,
                "sell": ActionType.SELL,
                "hold": ActionType.HOLD,
                "strong_buy": ActionType.STRONG_BUY,
                "strong_sell": ActionType.STRONG_SELL,
            }
            action = action_mapping.get(action.lower(), ActionType.HOLD)

        return ExpertPrediction(
            action=action,
            confidence=float(confidence),
            expected_return=float(expected_return),
            risk_score=float(risk_score),
            reasoning=reasoning,
            expert_id=self.trader_id,
            expert_type=self._get_expert_type(),
            model_version=self.version,
            feature_importance=self._extract_feature_importance(features),
            technical_signals=prediction_result.get("technical_signals", {}),
            market_regime=prediction_result.get("market_regime"),
            volatility_forecast=prediction_result.get("volatility_forecast"),
        )

    def _extract_feature_importance(self, features: dict[str, Any]) -> dict[str, float]:
        """提取特征重要性"""
        # 这里可以实现具体的特征重要性提取逻辑
        # 对于强化学习模型，可能需要使用SHAP或其他解释性方法
        return {}

    def _get_performance_metrics(self) -> dict[str, float]:
        """获取性能指标"""
        if hasattr(self, "_performance_history") and self._performance_history:
            recent_performance = self._performance_history[-10:]
            return {
                "avg_accuracy": sum(p["accuracy"] for p in recent_performance)
                / len(recent_performance),
                "avg_return": sum(p["actual_return"] for p in recent_performance)
                / len(recent_performance),
                "avg_risk_adjusted_return": sum(
                    p["risk_adjusted_return"] for p in recent_performance
                )
                / len(recent_performance),
            }
        return {}

    def _get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        # 可以从配置或模型中提取特征名称
        return self.config.get("feature_names", [])

    # ==================== 现有抽象方法保持不变 ====================

    @abstractmethod
    def prepare_data(self, **kwargs) -> pd.DataFrame:
        """历史残留训练壳：准备训练或预测所需的数据。

        子类必须实现此方法以加载、预处理各种数据。
        约束：这只是历史残留训练骨架的一部分，不代表正式 scheduler / CLI 训练入口。
        """

    @abstractmethod
    def create_environment(self, data: pd.DataFrame, **kwargs):
        """历史残留训练壳：根据准备好的数据创建交易环境。

        子类必须实现此方法以定义特定交易环境。
        约束：正式训练环境构造仍应由 `rl_training_runtime.py` 负责。
        """

    @abstractmethod
    def train_model(self, data: pd.DataFrame, **kwargs) -> BaseAlgorithm | None:
        """历史残留训练壳：训练交易模型。

        子类必须实现此方法以定义模型的训练流程。
        约束：这不是正式冠军登记/正式 scheduler 训练入口。
        Returns:
            Union[BaseAlgorithm, None]: 训练好的强化学习模型，如果训练失败则返回None
        """

    # ==================== 新增训练协调和评估方法 ====================

    def _build_legacy_training_boundary_metadata(self) -> dict[str, Any]:
        return {
            "training_entry_boundary": str(self.training_entry_boundary),
            "formal_training_entrypoint": str(self.formal_training_entrypoint),
            "entry_boundary_note": (
                "base_env_trader_coordinate_training_is_legacy_only"
            ),
        }

    def coordinate_training(self, training_config: TrainingConfig) -> TrainingResult:
        """历史残留协调壳：协调训练流程，使用标准化参数结构。

        说明：
        - 该方法只服务历史残留训练壳的兼容协调；
        - 当前正式 scheduler / CLI 训练入口仍只有 `zservices/training/rl_training_runtime.py`；
        - 禁止把这里重新包装成正式夜跑入口。

        Args:
            training_config: 统一的训练配置结构

        Returns:
            TrainingResult: 标准化的训练结果

        """
        boundary_meta = self._build_legacy_training_boundary_metadata()
        logger.info(
            "开始历史残留训练协调流程: %s, trace_id=%s, formal_entry=%s",
            self.trader_id,
            training_config.trace_id,
            FORMAL_RL_TRAINING_ENTRYPOINT,
        )

        try:
            # 准备训练数据
            data = self.prepare_data(**training_config.model_params)

            # 创建环境
            self.create_environment(data, **training_config.model_params)

            # 执行训练 - 调用现有的train_model方法保持兼容性
            trained_model = self.train_model(data, **training_config.model_params)

            if trained_model is not None:
                self.model = trained_model
                self.is_trained = True

                # 评估训练结果
                evaluation_metrics = self.evaluate_training_result(trained_model, data)

                # 构建训练结果
                result = TrainingResult(
                    success=True,
                    model=trained_model,
                    metrics={
                        "accuracy": evaluation_metrics.accuracy,
                        "loss": evaluation_metrics.loss,
                        "sharpe_ratio": evaluation_metrics.sharpe_ratio,
                        "max_drawdown": evaluation_metrics.max_drawdown,
                        "total_return": evaluation_metrics.total_return,
                        "win_rate": evaluation_metrics.win_rate,
                    },
                    history={},  # 子类可以在train_model中填充
                    metadata={
                        "trader_id": self.trader_id,
                        "training_config": training_config.__dict__,
                        "trace_id": training_config.trace_id,
                        "evaluation_metrics": evaluation_metrics.__dict__,
                        **boundary_meta,
                    },
                )

                logger.info(f"历史残留训练协调完成: {self.trader_id}, 成功: {result.success}")
                return result
            error_msg = f"历史残留训练失败: {self.trader_id} - train_model返回None"
            logger.error(error_msg)
            return TrainingResult(
                success=False,
                error_message=error_msg,
                metadata={
                    "trader_id": self.trader_id,
                    "trace_id": training_config.trace_id,
                    **boundary_meta,
                },
            )

        except Exception as e:
            error_msg = f"历史残留训练协调异常: {self.trader_id} - {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(
                success=False,
                error_message=error_msg,
                metadata={
                    "trader_id": self.trader_id,
                    "trace_id": training_config.trace_id,
                    "exception": str(e),
                    **boundary_meta,
                },
            )

    def evaluate_training_result(self, model, validation_data) -> EvaluationMetrics:
        """历史残留评估壳：评估历史训练结果的统一评估入口。

        默认实现不允许返回任何“占位/模拟”指标。
        若未接入可回放输入 + 已验证的评估/成本口径，则返回 status=no_data 的空指标，
        由上游决定是否降级/跳过/提示。

        Args:
            model: 训练后的模型
            validation_data: 验证数据

        Returns:
            EvaluationMetrics: 标准化的评估指标

        """
        _ = model
        logger.info(f"开始历史残留训练结果评估: {self.trader_id}")

        metrics = EvaluationMetrics()
        sample_len = len(validation_data) if hasattr(validation_data, "__len__") else 0
        metrics.sample_count = int(sample_len) if sample_len is not None else 0
        metrics.metadata = {
            "status": "no_data",
            "trader_id": self.trader_id,
            "reason": "default_evaluation_not_wired",
        }
        logger.warning("历史残留训练评估未接入真实评估管线: %s (status=no_data)", self.trader_id)
        return metrics

    def select_best_model(self, models: list[Any]) -> tuple[Any, dict[str, Any]]:
        """历史残留选择壳：在历史训练候选里选择最优兼容模型。

        从多个模型中选择最优模型，基于评估指标进行智能选择。

        Args:
            models: 候选模型列表

        Returns:
            Tuple[Any, Dict[str, Any]]: (最优模型, 选择详情)

        """
        logger.info(f"开始历史残留模型选择: {self.trader_id}, 候选模型数量: {len(models)}")

        if not models:
            logger.warning(f"历史残留模型选择时没有候选模型: {self.trader_id}")
            return None, {"error": "没有候选模型", "selection_method": "none"}

        if len(models) == 1:
            logger.info(f"历史残留模型选择只有一个候选模型，直接选择: {self.trader_id}")
            return models[0], {
                "selected_index": 0,
                "selection_method": "single_candidate",
                "total_candidates": 1,
            }

        try:
            # 评估所有模型
            model_evaluations = []
            for i, model in enumerate(models):
                try:
                    # 使用当前数据进行评估（如果可用）
                    validation_data = self.prepare_data() if hasattr(self, "prepare_data") else None
                    evaluation = self.evaluate_training_result(model, validation_data)

                    eval_status = str((evaluation.metadata or {}).get("status", "ok"))
                    if eval_status != "ok":
                        # Hard constraint: do not derive scores from non-evidence data.
                        composite_score = 0.0
                        fitness_score = 0.0
                        fitness_status = "no_data"
                        fitness_policy_version = "fitness_v1"
                        fitness_missing_fields: list[str] = []
                    else:
                        # 计算综合评分（可以根据业务需求调整权重）
                        composite_score = (
                            evaluation.accuracy * 0.3
                            + evaluation.sharpe_ratio * 0.2
                            + (1.0 + evaluation.max_drawdown) * 0.2  # max_drawdown转正向指标
                            + evaluation.total_return * 0.15
                            + evaluation.win_rate * 0.15
                        )

                        # Business semantics: when evidence metrics are present (status=ok),
                        # prefer a trading-metrics-driven fitness score for model selection.
                        #
                        # Layer constraint: this layer must not import zcore/zservices (Import Linter),
                        # so we compute a minimal local score from EvaluationMetrics only.
                        dd_penalty = abs(float(evaluation.max_drawdown or 0.0))
                        fitness_score = float(
                            (float(evaluation.sharpe_ratio or 0.0) * 1.0)
                            + (float(evaluation.total_return or 0.0) * 1.0)
                            + (float(evaluation.win_rate or 0.0) * 0.5)
                            - (dd_penalty * 1.0)
                        )
                        fitness_status = "ok"
                        fitness_policy_version = "fitness_v1"
                        fitness_missing_fields = []

                    model_evaluations.append(
                        {
                            "index": i,
                            "model": model,
                            "evaluation": evaluation,
                            "composite_score": composite_score,
                            "fitness_score": float(fitness_score),
                            "fitness_status": str(fitness_status),
                            "fitness_policy_version": str(fitness_policy_version),
                            "fitness_missing_fields": list(fitness_missing_fields),
                        }
                    )

                    logger.debug(f"历史残留候选模型 {i} 评估完成: 综合评分 {composite_score:.3f}")

                except Exception as eval_e:
                    logger.warning(f"历史残留候选模型 {i} 评估失败: {eval_e}")
                    model_evaluations.append(
                        {
                            "index": i,
                            "model": model,
                            "evaluation": EvaluationMetrics(),
                            "composite_score": 0.0,
                            "fitness_score": 0.0,
                            "fitness_status": "no_data",
                            "fitness_policy_version": "fitness_v1",
                            "fitness_missing_fields": [],
                        }
                    )

            # Phase-2: 优先使用 unified FitnessPolicy 作为“最终选择依据”（ok-first）。
            # 若全部 no_data/error，则显式降级到历史残留 composite_score（避免假装“已基于证据选择”）。
            ok_evaluations = [
                e for e in model_evaluations if str(e.get("fitness_status", "")) == "ok"
            ]
            if ok_evaluations:
                best_evaluation = max(ok_evaluations, key=lambda x: x["fitness_score"])
                selection_method = "fitness_score"
                best_score = float(best_evaluation.get("fitness_score", 0.0) or 0.0)
            else:
                best_evaluation = max(
                    model_evaluations,
                    key=lambda x: x["composite_score"],
                )
                selection_method = "composite_score_fallback"
                best_score = float(best_evaluation.get("composite_score", 0.0) or 0.0)
            best_model = best_evaluation["model"]

            selection_details = {
                "selected_index": best_evaluation["index"],
                "selection_method": selection_method,
                "total_candidates": len(models),
                "best_score": best_score,
                "best_composite_score": float(
                    best_evaluation.get("composite_score", 0.0) or 0.0
                ),
                "best_metrics": best_evaluation["evaluation"].__dict__,
                "all_scores": [
                    eval_data["composite_score"] for eval_data in model_evaluations
                ],
                "best_fitness_score": float(
                    best_evaluation.get("fitness_score", 0.0) or 0.0
                ),
                "all_fitness_scores": [
                    float(eval_data.get("fitness_score", 0.0) or 0.0)
                    for eval_data in model_evaluations
                ],
            }

            logger.info(
                f"历史残留模型选择完成: {self.trader_id}, 选择模型 {best_evaluation['index']}, "
                f"method={selection_method}, score={best_score:.3f}"
            )

            return best_model, selection_details

        except Exception as e:
            logger.error(f"历史残留模型选择异常: {self.trader_id} - {e!s}", exc_info=True)
            # 异常情况下选择第一个模型
            return models[0], {
                "selected_index": 0,
                "selection_method": "fallback_first",
                "error": str(e),
                "total_candidates": len(models),
            }

    # ==================== 现有方法保持不变 ====================

    def auto_save_after_training(self, metadata: dict[str, Any] | None = None) -> None:
        """训练后自动保存（best-effort）。

        约束：不允许因为“缺少持久化依赖”而中断训练闭环；若未注入
        `IModelArtifactStore` 则直接跳过并记录日志。
        """
        if self._artifact_store is None:
            logger.info(f"交易器 {self.trader_id} 未注入 IModelArtifactStore，跳过训练后自动保存")
            return

        try:
            self.save_model(metadata=metadata or {})
        except Exception as e:
            logger.warning(f"交易器 {self.trader_id} 训练后自动保存失败: {e!s}")

    def save_model(
        self,
        model_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """保存训练好的模型到集中存储系统。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
            metadata: 额外的元数据

        Returns:
            str: 保存路径或标识符

        """
        if not self.model:
            raise ModelPersistenceError(f"交易器 {self.trader_id} 没有可保存的模型")

        if self._artifact_store is None:
            raise ModelPersistenceError(
                f"交易器 {self.trader_id} 未注入 IModelArtifactStore，无法保存模型"
            )

        # 使用提供的model_id或默认ID
        save_id = model_id or self._model_id

        try:
            result = self._artifact_store.save_model(
                model_key=save_id,
                model_obj=self.model,
                metadata=metadata or {},
            )

            logger.info(f"交易器 {self.trader_id} 模型保存成功: {save_id}")
            return result

        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型保存失败: {e}")
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: str | None = None, model_cls: Any | None = None) -> bool:
        """从集中存储系统加载预训练的模型。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
            model_cls: 模型类，可选，用于类型验证

        Returns:
            bool: 加载是否成功

        """
        # 使用提供的model_id或默认ID
        load_id = model_id or self._model_id

        if self._artifact_store is None:
            logger.warning(f"交易器 {self.trader_id} 未注入 IModelArtifactStore，跳过模型加载")
            return False

        try:
            model = self._artifact_store.load_model(artifact_id=load_id)
            if model_cls is not None and not isinstance(model, model_cls):
                logger.warning(f"模型 {load_id} 的类型与期望不一致: {type(model).__name__}")

            self.model = model
            self.is_trained = True
            logger.info(f"交易器 {self.trader_id} 模型加载成功: {load_id}")
            return True

        except ModelNotFoundError:
            logger.warning(f"交易器 {self.trader_id} 的模型 {load_id} 未找到")
            return False
        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型加载失败: {e}")
            return False

    def get_model_metadata(self, model_id: str | None = None) -> dict[str, Any] | None:
        """获取模型元数据。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
        Returns:
            Optional[Dict[str, Any]]: 模型元数据，如果不存在则返回None
        """
        load_id = model_id or self._model_id

        try:
            if self._artifact_store is None:
                logger.warning(
                    f"交易器 {self.trader_id} 未注入 IModelArtifactStore，无法获取元数据"
                )
                return None

            models = self._artifact_store.list_models(prefix=load_id)
            return models[0] if models else None
        except Exception as e:
            logger.error(f"获取模型元数据失败: {e}")
            return None

    def list_saved_models(self) -> dict[str, dict[str, Any]]:
        """列出该交易器的所有已保存模型。
        Returns:
            Dict[str, Dict[str, Any]]: 模型ID到元数据的映射
        """
        try:
            if self._artifact_store is None:
                return {}

            items = self._artifact_store.list_models(prefix=self._model_id)
            result: dict[str, dict[str, Any]] = {}
            for item in items:
                key = str(item.get("model_key") or item.get("artifact_id") or item.get("id") or "")
                if key:
                    result[key] = dict(item)
            return result

        except Exception as e:
            logger.error(f"列出已保存模型失败: {e}")
            return {}

    def delete_model(self, model_id: str | None = None) -> bool:
        """删除已保存的模型。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
        Returns:
            bool: 删除是否成功
        """
        delete_id = model_id or self._model_id

        try:
            logger.warning(
                f"delete_model 未实现（需要 IModelArtifactStore 扩展 delete 接口）: {delete_id}"
            )
            return False

        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型删除失败: {e}")
            return False

    def get_training_status(self) -> dict[str, Any]:
        """获取训练状态信息。
        Returns:
            Dict[str, Any]: 训练状态信息
        """
        return {
            "trader_id": self.trader_id,
            "is_trained": self.is_trained,
            "model_id": self._model_id if self.is_trained else None,
            "enable_fundamental": self.enable_fundamental,
            "fundamental_analyzer_available": self.fundamental_analyzer is not None,
            "training_entry_boundary": str(self.training_entry_boundary),
            "formal_training_entrypoint": str(self.formal_training_entrypoint),
        }

    def get_status(self) -> dict[str, Any]:
        """获取统一状态摘要。

        说明：
        - 这里只暴露运行时摘要与入口边界事实；
        - 不改变正式交易/训练语义，只避免不同 trader 的状态口径继续分叉。
        """
        return build_runtime_status_summary(
            strategy_name=str(self.__class__.__name__),
            trader_id=self.trader_id,
            version=self.version,
            is_trained=self.is_trained,
            enable_fundamental=self.enable_fundamental,
            training_entry_boundary=str(self.training_entry_boundary),
            formal_training_entrypoint=str(self.formal_training_entrypoint),
        )

    def get_config_summary(self) -> dict[str, Any]:
        """获取配置摘要信息。
        Returns:
            Dict[str, Any]: 配置摘要信息
        """
        return {
            "trader_id": self.trader_id,
            "version": self.version,
            "model_id": self._model_id,
            "enable_fundamental": self.enable_fundamental,
            "config_keys": list(self.config.keys()),
            "training_entry_boundary": str(self.training_entry_boundary),
            "formal_training_entrypoint": str(self.formal_training_entrypoint),
        }
