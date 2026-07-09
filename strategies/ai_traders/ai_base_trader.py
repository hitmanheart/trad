"""
文件路径：strategies/ai_traders/ai_base_trader.py
文件名：ai_base_trader.py
文件职责：定义 AI Trader 基础类、训练指标与可选依赖边界，供具体 trader runtime 复用。
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, TypedDict, cast

import pandas as pd

_OPTIONAL_SB3_IMPORT_EXCEPTIONS = (ImportError, ModuleNotFoundError)

if TYPE_CHECKING:
    from stable_baselines3.common.base_class import BaseAlgorithm
else:
    try:  # pragma: no cover - depends on optional external dependency
        from stable_baselines3.common.base_class import BaseAlgorithm
    except _OPTIONAL_SB3_IMPORT_EXCEPTIONS:  # pragma: no cover
        BaseAlgorithm = object

_PREDICT_FALLBACK_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError)
_UPDATE_WEIGHTS_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError)
_AUTO_SAVE_BEST_EFFORT_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError)
_MODEL_SAVE_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError, OSError)
_MODEL_LOAD_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError, OSError)
_MODEL_METADATA_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError, OSError)
_MODEL_LIST_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError, OSError)
_MODEL_DELETE_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError, OSError)
_MODEL_EVALUATION_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError)
_MODEL_SELECTION_EXCEPTIONS = (AttributeError, TypeError, ValueError, RuntimeError)

from share.interfaces import IModelArtifactStore, ModelArtifactMetadata
from strategies.ai_traders.expert_contracts import (
    ActionType,
    ExpertPrediction,
    ExpertType,
    IExpertModel,
    ModelInfo,
    PerformanceFeedback,
    create_expert_prediction,
)
from strategies.ai_traders.trader_runtime_contracts import TraderRuntimeStatusPayload
from strategies.ai_traders.trader_runtime_support import (
    build_runtime_status_summary,
)

logger = logging.getLogger(__name__)

FORMAL_RL_TRAINING_ENTRYPOINT = "zservices/training/rl_training_runtime.py"
LEGACY_TRAINING_BOUNDARY = "legacy_compatibility_only"
FORMAL_RUNTIME_SURFACE = "signal_and_learning_fields_only"
LEGACY_COMPATIBILITY_BASE_ROLE = "legacy_compatibility_base"
JsonDict = dict[str, object]


class PerformanceHistoryRow(TypedDict):
    timestamp: datetime
    accuracy: float
    actual_return: float
    risk_adjusted_return: float


class EvaluationMetadata(TypedDict, total=False):
    status: str
    trader_id: str
    reason: str


class BasicPredictionPayload(TypedDict):
    action: str
    confidence: float
    expected_return: float
    risk_score: float
    reasoning: str


class ModelEvaluationDetails(TypedDict, total=False):
    index: int
    model: object
    evaluation: "EvaluationMetrics"
    composite_score: float
    fitness_score: float
    fitness_status: str
    fitness_policy_version: str
    fitness_missing_fields: list[str]


class ModelSelectionDetails(TypedDict, total=False):
    selected_index: int | None
    selection_method: str
    total_candidates: int
    error: str
    fitness_policy_version: str
    all_fitness_statuses: list[str]
    all_fitness_scores: list[float]
    best_score: float
    best_composite_score: float
    best_metrics: JsonDict
    all_scores: list[float]
    best_fitness_score: float


class ModelPersistenceError(RuntimeError):
    pass


class ModelNotFoundError(FileNotFoundError):
    pass


def _float_or_zero(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _float_or_default(value: object, default: float) -> float:
    return float(value) if isinstance(value, int | float) else float(default)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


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
    metadata: EvaluationMetadata = field(default_factory=lambda: cast(EvaluationMetadata, {}))


# 导入现有的TrainingResult类型


class BaseEnvTrader(IExpertModel):
    """AI交易器的抽象基类，定义了统一接口和功能。
    现在实现统一专家预测契约，可供历史兼容预测面复用。

    边界说明：
    - 当前正式 4 trader 训练入口固定为 `zservices/training/rl_training_runtime.py`；
    - 本基类不再承载 `prepare_data / create_environment / train_model` 这类旧训练壳；
    - `training_entry_boundary / formal_training_entrypoint` 这类字段名继续保留，
      仅为兼容既有 manifest、状态摘要与测试留痕，不代表这里仍是正式入口。
    """

    def __init__(self, config: Mapping[str, object]):
        """初始化交易器。
        :param config: 包含交易器配置的字典。
        """
        self.config: JsonDict = dict(config)
        self.model: BaseAlgorithm | None = None
        self.env: object | None = None
        self.is_trained = False
        self.trader_id = str(config.get("trader_id") or self.__class__.__name__)
        self.version = str(config.get("version") or "1.0.0")
        self._artifact_store: IModelArtifactStore | None = None
        self.training_entry_boundary = LEGACY_TRAINING_BOUNDARY
        self.formal_training_entrypoint = FORMAL_RL_TRAINING_ENTRYPOINT
        self.formal_runtime_surface = FORMAL_RUNTIME_SURFACE
        self.compatibility_role = LEGACY_COMPATIBILITY_BASE_ROLE
        self.legacy_training_shell_present = False
        self.legacy_prediction_shell_present = False
        self.legacy_prediction_entrypoint = "none"
        self._performance_history: list[PerformanceHistoryRow] = []

        # 缓存模型ID
        self._model_id = f"{self.trader_id}_{self.version}"

        # 历史基本面兼容开关：
        # - 这里只保留"是否启用"的状态留痕，避免旧配置/诊断断裂；
        # - 正式 RL 训练主链的基本面初始化与有效开关，统一由 rl_training_runtime.py 负责。
        self.enable_fundamental = bool(config.get("enable_fundamental", False))
        self.fundamental_analyzer = None

    def set_model_artifact_store(self, store: IModelArtifactStore | None) -> None:
        self._artifact_store = store

    # ==================== IExpertModel接口实现 ====================

    def predict(self, features: Mapping[str, object], **kwargs: object) -> ExpertPrediction:
        """实现专家预测接口

        Args:
            features: 输入特征字典，包含市场数据
            **kwargs: 额外参数

        Returns:
            ExpertPrediction: 标准化的专家预测结果

        """
        try:
            # 正式信号方法优先，历史别名仅做兜底兼容。
            if hasattr(self, "generate_signals"):
                # 如果features包含DataFrame数据，直接使用
                if "data" in features and isinstance(features["data"], pd.DataFrame):
                    prediction_result = self.generate_signals(features["data"], **kwargs)
                else:
                    # 否则尝试从features构建DataFrame
                    data = pd.DataFrame([features]) if features else pd.DataFrame()
                    prediction_result = self.generate_signals(data, **kwargs)
            elif hasattr(self, "generate_trading_signals"):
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

        except _PREDICT_FALLBACK_EXCEPTIONS as e:
            logger.error("专家预测失败 %s: %s", self.trader_id, e)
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
                "更新模型权重 %s: 准确率=%.3f",
                self.trader_id,
                performance_feedback.prediction_accuracy,
            )

            # 这里可以实现具体的权重更新逻辑
            # 对于强化学习模型，可能需要重新训练或调整参数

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

        except _UPDATE_WEIGHTS_EXCEPTIONS as e:
            logger.error("更新模型权重失败 %s: %s", self.trader_id, e)
            return False

    def get_confidence_threshold(self) -> float:
        """获取置信度阈值

        Returns:
            float: 置信度阈值 (0-1)

        """
        # 可以根据交易员类型和历史表现动态调整
        base_threshold_raw = self.config.get("confidence_threshold", 0.6)
        base_threshold = (
            float(base_threshold_raw)
            if isinstance(base_threshold_raw, int | float)
            else 0.6
        )

        # 根据历史表现调整阈值
        if self._performance_history:
            recent_accuracy = sum(float(p["accuracy"]) for p in self._performance_history[-10:]) / min(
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

    def _basic_predict(self, features: Mapping[str, object]) -> BasicPredictionPayload:
        """基础预测方法，当正式/历史信号方法都不存在时使用"""
        _ = features
        return {
            "action": "hold",
            "confidence": 0.5,
            "expected_return": 0.0,
            "risk_score": 0.5,
            "reasoning": "基础预测：保持持有",
        }

    def _convert_to_expert_prediction(
        self,
        prediction_result: Mapping[str, object],
        features: Mapping[str, object],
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
        elif not isinstance(action, ActionType):
            action = ActionType.HOLD

        return ExpertPrediction(
            action=action,
            confidence=_float_or_default(confidence, 0.5),
            expected_return=_float_or_default(expected_return, 0.0),
            risk_score=_float_or_default(risk_score, 0.5),
            reasoning=reasoning if isinstance(reasoning, str) else f"{self.__class__.__name__} prediction",
            expert_id=self.trader_id,
            expert_type=self._get_expert_type(),
            model_version=self.version,
            feature_importance=self._extract_feature_importance(features),
            technical_signals=_dict_or_empty(prediction_result.get("technical_signals")),
            market_regime=(
                str(prediction_result.get("market_regime"))
                if prediction_result.get("market_regime") is not None
                else None
            ),
            volatility_forecast=(
                _float_or_default(prediction_result.get("volatility_forecast"), 0.0)
                if prediction_result.get("volatility_forecast") is not None
                else None
            ),
        )

    def _extract_feature_importance(self, features: Mapping[str, object]) -> dict[str, float]:
        """提取特征重要性"""
        # 这里可以实现具体的特征重要性提取逻辑
        # 对于强化学习模型，可能需要使用SHAP或其他解释性方法
        return {}

    def _get_performance_metrics(self) -> dict[str, float]:
        """获取性能指标"""
        if self._performance_history:
            recent_performance = self._performance_history[-10:]
            return {
                "avg_accuracy": sum(float(p["accuracy"]) for p in recent_performance)
                / len(recent_performance),
                "avg_return": sum(float(p["actual_return"]) for p in recent_performance)
                / len(recent_performance),
                "avg_risk_adjusted_return": sum(
                    float(p["risk_adjusted_return"]) for p in recent_performance
                )
                / len(recent_performance),
            }
        return {}

    def _get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        # 可以从配置或模型中提取特征名称
        feature_names = self.config.get("feature_names", [])
        if isinstance(feature_names, Sequence) and not isinstance(feature_names, str):
            return [str(item) for item in feature_names]
        return []

    def evaluate_training_result(
        self,
        model: object,
        validation_data: object | None,
    ) -> EvaluationMetrics:
        """历史残留评估壳：评估历史训练结果的统一评估入口。

        默认实现不允许返回任何"占位/模拟"指标。
        若未接入可回放输入 + 已验证的评估/成本口径，则返回 status=no_data 的空指标，
        由上游决定是否降级/跳过/提示。

        Args:
            model: 训练后的模型
            validation_data: 验证数据

        Returns:
            EvaluationMetrics: 标准化的评估指标

        """
        _ = model
        logger.info("开始历史残留训练结果评估: %s", self.trader_id)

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

    def select_best_model(
        self,
        models: Sequence[object],
    ) -> tuple[object | None, ModelSelectionDetails]:
        """历史残留选择壳：在历史训练候选里选择最优兼容模型。

        从多个模型中选择最优模型，基于评估指标进行智能选择。

        Args:
            models: 候选模型列表

        Returns:
            tuple[object | None, ModelSelectionDetails]: (最优模型, 选择详情)

        """
        logger.info("开始历史残留模型选择: %s, 候选模型数量: %s", self.trader_id, len(models))

        if not models:
            logger.warning("历史残留模型选择时没有候选模型: %s", self.trader_id)
            return None, {"error": "没有候选模型", "selection_method": "none"}

        if len(models) == 1:
            logger.info("历史残留模型选择只有一个候选模型，直接选择: %s", self.trader_id)
            return models[0], {
                "selected_index": 0,
                "selection_method": "single_candidate",
                "total_candidates": 1,
            }

        try:
            # 评估所有模型
            model_evaluations: list[ModelEvaluationDetails] = []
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

                    logger.debug("历史残留候选模型 %s 评估完成: 综合评分 %.3f", i, composite_score)

                except _MODEL_EVALUATION_EXCEPTIONS as eval_e:
                    logger.warning("历史残留候选模型 %s 评估失败: %s", i, eval_e)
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

            # Phase-2: unified FitnessPolicy is the only evidence-backed selection basis.
            # Missing evidence must block selection instead of falling back to legacy scores.
            ok_evaluations = [
                e for e in model_evaluations if str(e.get("fitness_status", "")) == "ok"
            ]
            if ok_evaluations:
                best_evaluation = max(
                    ok_evaluations,
                    key=lambda x: _float_or_zero(x.get("fitness_score", 0.0)),
                )
                selection_method = "fitness_score"
                best_score = _float_or_zero(best_evaluation.get("fitness_score", 0.0))
            else:
                return None, {
                    "selected_index": None,
                    "selection_method": "blocked_missing_fitness_evidence",
                    "total_candidates": len(models),
                    "fitness_policy_version": "fitness_v1",
                    "all_fitness_statuses": [
                        str(eval_data.get("fitness_status") or "")
                        for eval_data in model_evaluations
                    ],
                    "all_fitness_scores": [
                        _float_or_zero(eval_data.get("fitness_score", 0.0))
                        for eval_data in model_evaluations
                    ],
                }
            best_model = best_evaluation["model"]
            best_metrics = best_evaluation.get("evaluation")

            selection_details: ModelSelectionDetails = {
                "selected_index": best_evaluation["index"],
                "selection_method": selection_method,
                "total_candidates": len(models),
                "best_score": best_score,
                "best_composite_score": _float_or_zero(
                    best_evaluation.get("composite_score", 0.0)
                ),
                "best_metrics": (
                    dict(best_metrics.__dict__)
                    if isinstance(best_metrics, EvaluationMetrics)
                    else {}
                ),
                "all_scores": [
                    _float_or_zero(eval_data.get("composite_score", 0.0))
                    for eval_data in model_evaluations
                ],
                "best_fitness_score": _float_or_zero(
                    best_evaluation.get("fitness_score", 0.0)
                ),
                "all_fitness_scores": [
                    _float_or_zero(eval_data.get("fitness_score", 0.0))
                    for eval_data in model_evaluations
                ],
            }

            logger.info(
                "历史残留模型选择完成: %s, 选择模型 %s, method=%s, score=%.3f",
                self.trader_id,
                best_evaluation["index"],
                selection_method,
                best_score,
            )

            return best_model, selection_details

        except _MODEL_SELECTION_EXCEPTIONS as e:
            logger.error("历史残留模型选择异常: %s - %s", self.trader_id, e, exc_info=True)
            return None, {
                "selected_index": None,
                "selection_method": "failed_selection_error",
                "error": str(e),
                "total_candidates": len(models),
            }

    # ==================== 现有方法保持不变 ====================

    def auto_save_after_training(self, metadata: Mapping[str, object] | None = None) -> None:
        """训练后自动保存（best-effort）。

        约束：不允许因为"缺少持久化依赖"而中断训练闭环；若未注入
        `IModelArtifactStore` 则直接跳过并记录日志。
        """
        if self._artifact_store is None:
            logger.info("交易器 %s 未注入 IModelArtifactStore，跳过训练后自动保存", self.trader_id)
            return

        try:
            self.save_model(metadata=metadata or {})
        except _AUTO_SAVE_BEST_EFFORT_EXCEPTIONS as e:
            logger.warning("交易器 %s 训练后自动保存失败: %s", self.trader_id, e)

    def save_model(
        self,
        model_id: str | None = None,
        metadata: Mapping[str, object] | None = None,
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
                metadata=dict(metadata) if metadata else {},
            )

            logger.info("交易器 %s 模型保存成功: %s", self.trader_id, save_id)
            return result

        except _MODEL_SAVE_EXCEPTIONS as e:
            logger.error("交易器 %s 模型保存失败: %s", self.trader_id, e)
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(
        self,
        model_id: str | None = None,
        model_cls: type[object] | tuple[type[object], ...] | None = None,
    ) -> bool:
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
            logger.warning("交易器 %s 未注入 IModelArtifactStore，跳过模型加载", self.trader_id)
            return False

        try:
            model = self._artifact_store.load_model(artifact_id=load_id)
            if model_cls is not None and not isinstance(model, model_cls):
                logger.warning("模型 %s 的类型与期望不一致: %s", load_id, type(model).__name__)

            self.model = cast(BaseAlgorithm, model)
            self.is_trained = True
            logger.info("交易器 %s 模型加载成功: %s", self.trader_id, load_id)
            return True

        except ModelNotFoundError:
            logger.warning("交易器 %s 的模型 %s 未找到", self.trader_id, load_id)
            return False
        except _MODEL_LOAD_EXCEPTIONS as e:
            logger.error("交易器 %s 模型加载失败: %s", self.trader_id, e)
            return False

    def get_model_metadata(self, model_id: str | None = None) -> ModelArtifactMetadata | None:
        """获取模型元数据。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
        Returns:
            ModelArtifactMetadata | None: 模型元数据，如果不存在则返回None
        """
        load_id = model_id or self._model_id

        try:
            if self._artifact_store is None:
                logger.warning(
                    "交易器 %s 未注入 IModelArtifactStore，无法获取元数据",
                    self.trader_id,
                )
                return None

            models = self._artifact_store.list_models(prefix=load_id)
            return cast(ModelArtifactMetadata, dict(models[0])) if models else None
        except _MODEL_METADATA_EXCEPTIONS as e:
            logger.error("获取模型元数据失败: %s", e)
            return None

    def list_saved_models(self) -> dict[str, ModelArtifactMetadata]:
        """列出该交易器的所有已保存模型。
        Returns:
            dict[str, ModelArtifactMetadata]: 模型ID到元数据的映射
        """
        try:
            if self._artifact_store is None:
                return {}

            items = self._artifact_store.list_models(prefix=self._model_id)
            result: dict[str, ModelArtifactMetadata] = {}
            for item in items:
                key = str(item.get("model_key") or item.get("artifact_id") or item.get("id") or "")
                if key:
                    result[key] = cast(ModelArtifactMetadata, dict(item))
            return result

        except _MODEL_LIST_EXCEPTIONS as e:
            logger.error("列出已保存模型失败: %s", e)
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
                "delete_model 未实现（需要 IModelArtifactStore 扩展 delete 接口）: %s",
                delete_id,
            )
            return False

        except _MODEL_DELETE_EXCEPTIONS as e:
            logger.error("交易器 %s 模型删除失败: %s", self.trader_id, e)
            return False

    def get_status(self) -> TraderRuntimeStatusPayload:
        """获取统一状态摘要。

        说明：
        - 这里只暴露运行时摘要与入口边界事实；
        - 当前正式统一中心是 contract/runtime，不是 `BaseEnvTrader` 继承关系；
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
            extras={
                "formal_runtime_surface": str(self.formal_runtime_surface),
                "compatibility_role": str(self.compatibility_role),
                "legacy_training_shell_present": bool(self.legacy_training_shell_present),
                "legacy_prediction_shell_present": bool(self.legacy_prediction_shell_present),
                "legacy_prediction_entrypoint": str(self.legacy_prediction_entrypoint),
            },
        )
