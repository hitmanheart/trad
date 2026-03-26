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


def _seat_safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        return float(value)
    except Exception:
        return float(default)


def extract_named_seat_state(portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    payload = portfolio_context if isinstance(portfolio_context, dict) else {}
    snapshot = payload.get("seat_state_snapshot") if isinstance(payload.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    row = seats.get(str(seat_id)) if isinstance(seats.get(str(seat_id)), dict) else {}
    return dict(row) if isinstance(row, dict) else {}


def build_seat_state_feature_snapshot(seat_state: dict[str, Any] | None) -> dict[str, Any]:
    payload = seat_state if isinstance(seat_state, dict) else {}
    if not payload:
        return {}
    positions_summary = payload.get("positions_summary") if isinstance(payload.get("positions_summary"), dict) else {}
    deployable_cash = float(max(0.0, _seat_safe_float(payload.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _seat_safe_float(payload.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _seat_safe_float(payload.get("committed_capital"), 0.0)))
    approved_buying_power = float(max(0.0, _seat_safe_float(payload.get("approved_buying_power"), 0.0)))
    total_capital_estimate = float(max(1.0, deployable_cash + reserved_cash + committed_capital, approved_buying_power))
    return {
        "status": str(payload.get("status") or "missing"),
        "total_capital_estimate": float(total_capital_estimate),
        "deployable_cash_ratio": float(min(1.0, max(0.0, deployable_cash / total_capital_estimate))),
        "reserved_cash_ratio": float(min(1.0, max(0.0, reserved_cash / total_capital_estimate))),
        "committed_capital_ratio": float(min(1.0, max(0.0, committed_capital / total_capital_estimate))),
        "approved_buying_power_ratio": float(min(1.0, max(0.0, approved_buying_power / total_capital_estimate))),
        "symbol_count": int(_seat_safe_float(positions_summary.get("symbol_count"), 0.0)),
        "sellable_symbol_count": int(_seat_safe_float(positions_summary.get("sellable_symbol_count"), 0.0)),
        "locked_symbol_count": int(_seat_safe_float(positions_summary.get("locked_symbol_count"), 0.0)),
    }


def extract_named_seat_feature_snapshot(portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    seat_state = extract_named_seat_state(portfolio_context, seat_id)
    if not seat_state:
        return {}
    row = seat_state.get("feature_snapshot") if isinstance(seat_state.get("feature_snapshot"), dict) else {}
    if isinstance(row, dict) and row:
        return dict(row)
    return build_seat_state_feature_snapshot(seat_state)


def compute_named_seat_current_position_ratio(*, current_symbol_position: dict[str, Any] | None, seat_state: dict[str, Any] | None, last_price: float) -> float:
    def _safe_float(value: Any, default: float = 0.0) -> float:
        try:
            if value in {None, ""}:
                return float(default)
            return float(value)
        except Exception:
            return float(default)

    pos = current_symbol_position if isinstance(current_symbol_position, dict) else {}
    seat = seat_state if isinstance(seat_state, dict) else {}
    shares_total = float(max(0.0, _safe_float(pos.get("shares_total"), 0.0)))
    deployable_cash = float(max(0.0, _safe_float(seat.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _safe_float(seat.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _safe_float(seat.get("committed_capital"), 0.0)))
    approved_buying_power = float(max(0.0, _safe_float(seat.get("approved_buying_power"), 0.0)))
    current_market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
    total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
    return float(min(1.0, max(0.0, current_market_value / total_seat_capital)))


def attach_named_seat_state_features(signal: dict[str, Any], *, portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    out = dict(signal or {}) if isinstance(signal, dict) else {}
    if not out:
        return signal if isinstance(signal, dict) else {}
    features = extract_named_seat_feature_snapshot(portfolio_context, seat_id)
    if features:
        out["seat_state_features"] = dict(features)
    return out


def apply_buy_side_seat_state(signal: dict[str, Any], *, portfolio_context: dict[str, Any] | None, seat_id: str) -> dict[str, Any]:
    seat_state = extract_named_seat_state(portfolio_context, seat_id)
    if not isinstance(signal, dict) or not isinstance(seat_state, dict) or not seat_state:
        return signal

    action = str(signal.get("action") or "hold").lower()
    if action != "buy":
        return signal

    status = str(seat_state.get("status") or "").strip().lower()
    constraints = [str(x) for x in (seat_state.get("constraints_applied") or []) if str(x)]
    approved_buying_power = float(max(0.0, _seat_safe_float(seat_state.get("approved_buying_power"), 0.0)))
    deployable_cash = float(max(0.0, _seat_safe_float(seat_state.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _seat_safe_float(seat_state.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _seat_safe_float(seat_state.get("committed_capital"), 0.0)))
    total_seat_capital = max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power)
    buy_power_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital)))

    out = dict(signal)
    features = extract_named_seat_feature_snapshot(portfolio_context, seat_id)
    if features:
        out["seat_state_features"] = dict(features)
    reason_prefix = str(out.get("reasoning") or out.get("reason") or "").strip()
    positions_summary = seat_state.get("positions_summary") if isinstance(seat_state.get("positions_summary"), dict) else {}
    sellable_symbol_count = int(_seat_safe_float(positions_summary.get("sellable_symbol_count"), 0.0))
    locked_symbol_count = int(_seat_safe_float(positions_summary.get("locked_symbol_count"), 0.0))
    cash_reserve_ratio = float(min(1.0, max(0.0, reserved_cash / total_seat_capital)))

    if status == "frozen" or approved_buying_power <= 0.0:
        out["action"] = "hold"
        out["position"] = 0.0
        out["confidence"] = 0.0
        out["reason"] = "seat_blocked"
        out["reasoning"] = (
            f"seat_blocked(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
            f"sellable={sellable_symbol_count},locked={locked_symbol_count},constraints={','.join(constraints) or 'none'})"
        )
        out["seat_state_applied"] = True
        out["seat_action_mode"] = "blocked"
        out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
        out["approved_buying_power"] = float(approved_buying_power)
        out["sellable_symbol_count"] = int(sellable_symbol_count)
        out["locked_symbol_count"] = int(locked_symbol_count)
        return out

    current_symbol_position = out.get("current_symbol_position") if isinstance(out.get("current_symbol_position"), dict) else {}
    current_position_ratio = 0.0
    current_last_price = float(max(0.0, _seat_safe_float(out.get("last_price"), 0.0)))
    if current_symbol_position and current_last_price > 0.0:
        current_position_ratio = compute_named_seat_current_position_ratio(
            current_symbol_position=dict(current_symbol_position),
            seat_state=dict(seat_state),
            last_price=float(current_last_price),
        )

    base_position = float(max(0.0, _seat_safe_float(out.get("position"), 0.0)))
    max_affordable_target = float(buy_power_ratio)
    if current_symbol_position and current_last_price > 0.0:
        max_affordable_target = float(min(1.0, max(0.0, current_position_ratio + buy_power_ratio)))
    adjusted_position = float(min(base_position, max_affordable_target))
    if current_symbol_position and current_last_price > 0.0:
        adjusted_position = float(max(current_position_ratio, adjusted_position))
    if adjusted_position <= 0.0:
        out["action"] = "hold"
        out["position"] = 0.0
        out["confidence"] = 0.0
        out["reason"] = "seat_blocked"
        out["reasoning"] = (
            f"seat_blocked(ratio_zero,status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
            f"constraints={','.join(constraints) or 'none'})"
        )
        out["seat_state_applied"] = True
        out["seat_action_mode"] = "blocked"
        out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
        out["approved_buying_power"] = float(approved_buying_power)
        out["sellable_symbol_count"] = int(sellable_symbol_count)
        out["locked_symbol_count"] = int(locked_symbol_count)
        return out

    base_confidence = float(max(0.0, min(1.0, _seat_safe_float(out.get("confidence"), 0.0))))
    confidence_scale = 1.0 if status == "active" else float(0.65 + 0.35 * buy_power_ratio)
    out["position"] = float(adjusted_position)
    out["confidence"] = float(max(0.0, min(1.0, base_confidence * confidence_scale)))
    out["reasoning"] = (
        f"{reason_prefix};seat_state(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},"
        f"ratio={buy_power_ratio:.4f},sellable={sellable_symbol_count},locked={locked_symbol_count},"
        f"constraints={','.join(constraints) or 'none'})"
    ) if reason_prefix else (
        f"seat_state(status={status or 'missing'},approved_buying_power={approved_buying_power:.2f},ratio={buy_power_ratio:.4f},"
        f"sellable={sellable_symbol_count},locked={locked_symbol_count},constraints={','.join(constraints) or 'none'})"
    )
    out["seat_state_applied"] = True
    out["seat_action_mode"] = "limited_buy" if status != "active" or adjusted_position + 1e-12 < base_position else "active_buy"
    out["cash_reserve_ratio_hint"] = float(cash_reserve_ratio)
    out["approved_buying_power"] = float(approved_buying_power)
    out["sellable_symbol_count"] = int(sellable_symbol_count)
    out["locked_symbol_count"] = int(locked_symbol_count)
    out.pop("last_price", None)
    return out


def _safe_last_scalar(series: pd.Series | None, default: float = 0.0) -> float:
    if series is None:
        return float(default)
    try:
        cleaned = pd.to_numeric(series, errors="coerce").replace([float("inf"), float("-inf")], pd.NA).dropna()
        if cleaned.empty:
            return float(default)
        return float(cleaned.iloc[-1])
    except Exception:
        return float(default)


def _safe_ratio(numerator: float, denominator: float, default: float = 0.0) -> float:
    try:
        if abs(float(denominator)) <= 1e-12:
            return float(default)
        return float(numerator) / float(denominator)
    except Exception:
        return float(default)


def build_technical_feature_snapshot(
    ohlcv: pd.DataFrame | None,
    *,
    portfolio_context: dict[str, Any] | None = None,
    trader_id: str | None = None,
) -> dict[str, Any]:
    payload = ohlcv if isinstance(ohlcv, pd.DataFrame) else None
    if payload is None or payload.empty or "close" not in payload.columns:
        return {}

    df = payload.copy()
    close = pd.to_numeric(df.get("close"), errors="coerce")
    if close.dropna().empty:
        return {}
    volume = pd.to_numeric(df.get("volume"), errors="coerce") if "volume" in df.columns else pd.Series([0.0] * len(df), index=df.index, dtype=float)
    volume = volume.fillna(0.0)

    ma5 = close.rolling(window=5, min_periods=1).mean()
    ma10 = close.rolling(window=10, min_periods=1).mean()
    ma20 = close.rolling(window=20, min_periods=1).mean()
    ma60 = close.rolling(window=60, min_periods=1).mean()
    volume_ma5 = volume.rolling(window=5, min_periods=1).mean()
    volume_ma10 = volume.rolling(window=10, min_periods=1).mean()

    ema12 = close.ewm(span=12, adjust=False, min_periods=1).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=1).mean()
    macd = ema12 - ema26
    macdsignal = macd.ewm(span=9, adjust=False, min_periods=1).mean()
    macdhist = macd - macdsignal

    delta = close.diff().fillna(0.0)
    gain = delta.clip(lower=0.0)
    loss = (-delta.clip(upper=0.0))
    avg_gain = gain.rolling(window=14, min_periods=1).mean()
    avg_loss = loss.rolling(window=14, min_periods=1).mean()
    safe_avg_loss = avg_loss.where(avg_loss.abs() > 1e-12, other=float("nan"))
    rs = avg_gain / safe_avg_loss
    rsi14 = 100.0 - (100.0 / (1.0 + rs))
    rsi14 = rsi14.fillna(100.0).astype(float).clip(lower=0.0, upper=100.0)

    last_close = _safe_last_scalar(close)
    last_volume = _safe_last_scalar(volume)
    last_ma5 = _safe_last_scalar(ma5)
    last_ma10 = _safe_last_scalar(ma10)
    last_ma20 = _safe_last_scalar(ma20)
    last_ma60 = _safe_last_scalar(ma60)
    last_volume_ma5 = _safe_last_scalar(volume_ma5)
    last_volume_ma10 = _safe_last_scalar(volume_ma10)

    out = {
        "feature_version": "technical_feature_snapshot_v1",
        "bar_count": int(len(df)),
        "close": float(last_close),
        "ma5": float(last_ma5),
        "ma10": float(last_ma10),
        "ma20": float(last_ma20),
        "ma60": float(last_ma60),
        "close_vs_ma5_ratio": float(_safe_ratio(last_close, last_ma5, 0.0) - 1.0),
        "close_vs_ma20_ratio": float(_safe_ratio(last_close, last_ma20, 0.0) - 1.0),
        "close_vs_ma60_ratio": float(_safe_ratio(last_close, last_ma60, 0.0) - 1.0),
        "ma5_vs_ma20_ratio": float(_safe_ratio(last_ma5, last_ma20, 0.0) - 1.0),
        "ma20_vs_ma60_ratio": float(_safe_ratio(last_ma20, last_ma60, 0.0) - 1.0),
        "macd": float(_safe_last_scalar(macd)),
        "macdsignal": float(_safe_last_scalar(macdsignal)),
        "macdhist": float(_safe_last_scalar(macdhist)),
        "rsi14": float(_safe_last_scalar(rsi14, 50.0)),
        "volume_ma5": float(last_volume_ma5),
        "volume_ma10": float(last_volume_ma10),
        "volume_vs_ma5_ratio": float(_safe_ratio(last_volume, last_volume_ma5, 0.0) - 1.0),
        "volume_vs_ma10_ratio": float(_safe_ratio(last_volume, last_volume_ma10, 0.0) - 1.0),
    }

    last_row = df.iloc[-1] if len(df.index) > 0 else None
    if last_row is not None:
        if "sector_pct_change" in df.columns:
            out["sector_pct_change"] = float(_seat_safe_float(last_row.get("sector_pct_change"), 0.0))
        if "sector_turnover_rate" in df.columns:
            out["sector_turnover_rate"] = float(_seat_safe_float(last_row.get("sector_turnover_rate"), 0.0))
        if "sector_count" in df.columns:
            out["sector_count"] = int(_seat_safe_float(last_row.get("sector_count"), 0.0))
        if "industry_net_amount" in df.columns:
            out["industry_net_amount"] = float(_seat_safe_float(last_row.get("industry_net_amount"), 0.0))
        if "industry_net_amount_rate" in df.columns:
            out["industry_net_amount_rate"] = float(_seat_safe_float(last_row.get("industry_net_amount_rate"), 0.0))
        if "concept_net_amount" in df.columns:
            out["concept_net_amount"] = float(_seat_safe_float(last_row.get("concept_net_amount"), 0.0))
        if "concept_net_amount_rate" in df.columns:
            out["concept_net_amount_rate"] = float(_seat_safe_float(last_row.get("concept_net_amount_rate"), 0.0))
        if "cyq_winner_rate" in df.columns:
            out["cyq_winner_rate"] = float(_seat_safe_float(last_row.get("cyq_winner_rate"), 0.0))
        if "cyq_cost_50pct" in df.columns:
            out["cyq_cost_50pct"] = float(_seat_safe_float(last_row.get("cyq_cost_50pct"), 0.0))
        if "cyq_cost_band_width" in df.columns:
            out["cyq_cost_band_width"] = float(_seat_safe_float(last_row.get("cyq_cost_band_width"), 0.0))
        if "cyq_price_to_cost50" in df.columns:
            out["cyq_price_to_cost50"] = float(_seat_safe_float(last_row.get("cyq_price_to_cost50"), 0.0))

    ctx = portfolio_context if isinstance(portfolio_context, dict) else {}
    market_env_snapshot = ctx.get("market_env_snapshot") if isinstance(ctx.get("market_env_snapshot"), dict) else {}
    if market_env_snapshot:
        out["market_env_status"] = str(market_env_snapshot.get("status") or "missing")
        out["market_environment"] = str(market_env_snapshot.get("environment") or "")
        out["market_risk_level"] = str(market_env_snapshot.get("risk_level") or "")
        out["market_trend_direction"] = str(market_env_snapshot.get("trend_direction") or "")
        out["market_volatility_state"] = str(market_env_snapshot.get("volatility_state") or "")
        out["market_env_confidence"] = float(_seat_safe_float(market_env_snapshot.get("confidence"), 0.0))
        out["market_trend_strength"] = float(_seat_safe_float(market_env_snapshot.get("trend_strength"), 0.0))

    return out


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

        # 缓存模型ID
        self._model_id = f"{self.trader_id}_{self.version}"

        # 基本面分析开关，可复用，异常安全
        self.enable_fundamental = config.get("enable_fundamental", False)
        self.fundamental_analyzer = None
        self._fundamental_cache: dict[str, Any] = {}  # 基本面数据缓存
        if self.enable_fundamental:
            try:
                # 初始化基本面分析器
                fundamental_config = config.get("fundamental_config", {})
                from strategies.fundamental_analyzer import FundamentalAnalyzer

                self.fundamental_analyzer = FundamentalAnalyzer(fundamental_config)
                logger.info(f"交易器 {self.trader_id} 已启用基本面分析功能")
            except Exception as e:
                logger.warning(
                    f"交易器 {self.trader_id} 基本面分析器初始化失败: {e}，将禁用基本面分析",
                )
                self.enable_fundamental = False
                self.fundamental_analyzer = None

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
            # 调用现有的交易信号生成逻辑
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
        """准备训练或预测所需的数据。
        子类必须实现此方法以加载、预处理各种数据。
        """

    @abstractmethod
    def create_environment(self, data: pd.DataFrame, **kwargs):
        """根据准备好的数据创建交易环境。
        子类必须实现此方法以定义特定交易环境。
        """

    @abstractmethod
    def train_model(self, data: pd.DataFrame, **kwargs) -> BaseAlgorithm | None:
        """训练交易模型。
        子类必须实现此方法以定义模型的训练流程。
        Returns:
            Union[BaseAlgorithm, None]: 训练好的强化学习模型，如果训练失败则返回None
        """

    # ==================== 新增训练协调和评估方法 ====================

    def coordinate_training(self, training_config: TrainingConfig) -> TrainingResult:
        """协调训练流程 - 统一入口，使用标准化参数结构

        这是新增的训练协调方法，提供统一的训练入口点。
        支持参数渐进统一，兼容现有训练流程。

        Args:
            training_config: 统一的训练配置结构

        Returns:
            TrainingResult: 标准化的训练结果

        """
        logger.info(f"开始协调训练流程: {self.trader_id}, trace_id: {training_config.trace_id}")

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
                    },
                )

                logger.info(f"训练协调完成: {self.trader_id}, 成功: {result.success}")
                return result
            error_msg = f"训练失败: {self.trader_id} - train_model返回None"
            logger.error(error_msg)
            return TrainingResult(
                success=False,
                error_message=error_msg,
                metadata={
                    "trader_id": self.trader_id,
                    "trace_id": training_config.trace_id,
                },
            )

        except Exception as e:
            error_msg = f"训练协调异常: {self.trader_id} - {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(
                success=False,
                error_message=error_msg,
                metadata={
                    "trader_id": self.trader_id,
                    "trace_id": training_config.trace_id,
                    "exception": str(e),
                },
            )

    def evaluate_training_result(self, model, validation_data) -> EvaluationMetrics:
        """评估训练结果 - 统一评估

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
        logger.info(f"开始评估训练结果: {self.trader_id}")

        metrics = EvaluationMetrics()
        sample_len = len(validation_data) if hasattr(validation_data, "__len__") else 0
        metrics.sample_count = int(sample_len) if sample_len is not None else 0
        metrics.metadata = {
            "status": "no_data",
            "trader_id": self.trader_id,
            "reason": "default_evaluation_not_wired",
        }
        logger.warning("训练评估未接入真实评估管线: %s (status=no_data)", self.trader_id)
        return metrics

    def select_best_model(self, models: list[Any]) -> tuple[Any, dict[str, Any]]:
        """模型选择 - 智能选择最优模型

        从多个模型中选择最优模型，基于评估指标进行智能选择。

        Args:
            models: 候选模型列表

        Returns:
            Tuple[Any, Dict[str, Any]]: (最优模型, 选择详情)

        """
        logger.info(f"开始模型选择: {self.trader_id}, 候选模型数量: {len(models)}")

        if not models:
            logger.warning(f"没有候选模型可供选择: {self.trader_id}")
            return None, {"error": "没有候选模型", "selection_method": "none"}

        if len(models) == 1:
            logger.info(f"只有一个候选模型，直接选择: {self.trader_id}")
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

                    logger.debug(f"模型 {i} 评估完成: 综合评分 {composite_score:.3f}")

                except Exception as eval_e:
                    logger.warning(f"模型 {i} 评估失败: {eval_e}")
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
            # 若全部 no_data/error，则显式降级到 legacy composite_score（避免假装“已基于证据选择”）。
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
                f"模型选择完成: {self.trader_id}, 选择模型 {best_evaluation['index']}, "
                f"method={selection_method}, score={best_score:.3f}"
            )

            return best_model, selection_details

        except Exception as e:
            logger.error(f"模型选择异常: {self.trader_id} - {e!s}", exc_info=True)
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
        }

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
        }
