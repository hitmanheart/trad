from typing import TYPE_CHECKING, NoReturn

from .manager import IndicatorManager as IndicatorManager
from .training_adapter import (
    IndicatorConfig as IndicatorConfig,
    IndicatorType as IndicatorType,
    TechnicalIndicators as TechnicalIndicators,
    ensure_series as ensure_series,
    log_execution_time as log_execution_time,
    safe_divide as safe_divide,
)

if TYPE_CHECKING:
    from .training_utils_adapter import (
        DataPreprocessing as DataPreprocessing,
        FeatureEngineering as FeatureEngineering,
        ModelUtils as ModelUtils,
        RiskMetrics as RiskMetrics,
    )
else:
    # training_utils_adapter may rely on optional ML dependencies; keep base indicators importable.
    try:  # pragma: no cover
        from .training_utils_adapter import (
            DataPreprocessing as DataPreprocessing,
            FeatureEngineering as FeatureEngineering,
            ModelUtils as ModelUtils,
            RiskMetrics as RiskMetrics,
        )
    except (ImportError, ModuleNotFoundError, RuntimeError, OSError, TypeError, ValueError, AttributeError):  # noqa: BLE001
        # Expose placeholders to keep import surface stable; raise when actually used.
        def _unavailable(*_a: object, **_k: object) -> NoReturn:
            raise RuntimeError("indicators.training_utils_adapter 不可用（依赖缺失或导入失败）。")

        DataPreprocessing = _unavailable
        FeatureEngineering = _unavailable
        ModelUtils = _unavailable
        RiskMetrics = _unavailable
