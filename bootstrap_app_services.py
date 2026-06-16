# File: bootstrap_app_services.py
# Purpose: Cross-layer composition root helpers (register zcore/zservices into primary DI container) without violating import-linter layer rules.
# NOTE: Keep this module outside layer packages (zui/zservices/zcore/zinfra) to avoid reverse-dependency contracts.

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

RECOVERABLE_TECHNICAL_INDICATOR_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def register_zoned_evolution_runner(container: object) -> None:
    """Register the zoned evolution runner into the zinfra DI container.

    This must NOT live in zinfra because it needs to import zservices.
    """

    # Local imports to keep startup light and avoid circular import risks.
    from zinfra.di.container import LifecycleScope
    try:
        from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner
    except ModuleNotFoundError:
        logger.warning("跳过 zoned_evolution_runner 注册：旧 autogen 运行器已不在当前正式恢复基线中。")
        return

    def _create_runner():
        return ZonedEvolutionRunner()

    container.register(
        "zoned_evolution_runner",
        _create_runner,
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )


def register_technical_indicators(container: object) -> None:
    """Register `technical_indicators_service` into the primary DI container (SSOT).

    NOTE:
    - 历史上该能力曾通过 share.di 提供（已退役并删除，禁止回流）。
    - 这里使用轻量 adapter，把 zcore.indicators 的计算能力注册为可被 zinfra 解析的服务，
      避免 zinfra -> zcore 的反向依赖。
    """

    from zcore.indicators import TechnicalIndicatorCalculator

    class _TechnicalIndicatorsServiceAdapter:
        def __init__(self) -> None:
            self._calculator = TechnicalIndicatorCalculator()

        def get_technical_indicators(self, data: Any, indicator_configs: Any) -> Any:  # noqa: ANN401
            try:
                return self._calculator.calculate_indicators(data, indicator_configs)
            except RECOVERABLE_TECHNICAL_INDICATOR_EXCEPTIONS:
                return data

        def get_available_indicators(self) -> list[str]:
            # Minimal, stable list used by fallback callers.
            return ["sma", "ema", "rsi", "macd", "bollinger_bands"]

    svc = _TechnicalIndicatorsServiceAdapter()
    container.register_instance("technical_indicators_service", svc, allow_override=True)


def register_market_env_judge(container: object) -> None:
    """Register MarketEnvJudge into the primary DI container (zinfra.di.container).

    约束：主 DI（SSOT）= zinfra.di.container.Container。
    """

    from share.interfaces import IMarketEnvJudge
    from zinfra.di.container import LifecycleScope

    # 1) container: register canonical interface + a legacy string key.
    def _create_service():
        from zservices.market_env.market_env_judge_service import (
            MarketEnvJudgeService,
            ServiceConfig,
        )

        return MarketEnvJudgeService(config=ServiceConfig())

    def _factory(_c: object):  # noqa: ARG001
        return _create_service()

    # Interface registration (preferred).
    container.register_factory(
        IMarketEnvJudge,
        _factory,
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )


def register_indicator_calculator(container: object, config: dict[str, Any] | None = None) -> None:
    """Register `IIndicatorCalculator` factory into zinfra DI container.

    This preserves the legacy behavior of zinfra.app_config without letting zinfra import zcore.
    """

    # Canonical indicator calculators live under zcore.indicators.
    from zcore.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
    from zinfra.di.container import LifecycleScope

    indicator_config = config or {}
    cache_enabled = bool(indicator_config.get("cache_enabled", True))
    cache_ttl = int(indicator_config.get("cache_ttl", 3600))
    cache_dir = str(indicator_config.get("cache_dir", "cache/indicators"))

    def _factory(c: object):
        base_calc = TechnicalIndicatorCalculator(
            data_manager=c.resolve("IDataManager"),
            cache_dir=cache_dir,
            enable_cache=cache_enabled,
        )
        if cache_enabled:
            return CachedIndicatorCalculator(
                base_calc,
                cache_manager=c.resolve("ICacheManager"),
                cache_ttl=cache_ttl,
                enable_cache=cache_enabled,
            )
        return base_calc

    from share.interfaces import IIndicatorCalculator

    # Canonical registration by interface type (preferred).
    container.register_factory(
        IIndicatorCalculator,
        _factory,
        allow_override=True,
    )

    # String key registration (compat for legacy call sites).
    container.register(
        "IIndicatorCalculator",
        lambda: container.resolve(IIndicatorCalculator),
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )


def register_zservices_adapters(container: object) -> None:
    """Register zservices adapter implementations into zinfra DI container."""

    from zservices.bootstrap.service_registration import ZServicesRegistration

    ZServicesRegistration(container).register_zservices_adapters()


def register_all_cross_layer_services(container: object, *, indicator_config: dict[str, Any] | None = None) -> None:
    """One-shot helper used by bootstraps/tests."""

    register_zservices_adapters(container)
    register_zoned_evolution_runner(container)
    register_technical_indicators(container)
    register_market_env_judge(container)
    register_indicator_calculator(container, indicator_config)
