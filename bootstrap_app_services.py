# File: bootstrap_app_services.py
# Purpose: Cross-layer composition root helpers (register zcore/zservices into DI + share.di) without violating import-linter layer rules.
# NOTE: Keep this module outside layer packages (zui/zservices/zcore/zinfra) to avoid reverse-dependency contracts.

from __future__ import annotations

from typing import Any


def register_zoned_evolution_runner(container: Any) -> None:
    """Register the zoned evolution runner into the zinfra DI container.

    This must NOT live in zinfra because it needs to import zservices.
    """

    # Local imports to keep startup light and avoid circular import risks.
    from zinfra.di.container import LifecycleScope
    from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

    def _create_runner():
        return ZonedEvolutionRunner()

    container.register(
        "zoned_evolution_runner",
        _create_runner,
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )


def register_technical_indicators_service() -> None:
    """Register `technical_indicators_service` into share.di global registry.

    The registry contract is consumed by zinfra.persistence.unified_data_manager.
    """

    from zservices.indicators.technical_indicators_service import (
        TechnicalIndicatorsService,
    )

    from share.di import get_global_registry

    registry = get_global_registry()

    # Register as singleton service instance (safe & simple).
    registry.register_service(
        "technical_indicators_service",
        TechnicalIndicatorsService(),
        singleton=True,
    )


def register_market_env_judge_service() -> None:
    """Register `market_env_judge_service` into share.di global registry.

    Consumers:
    - zcore.domain.environment_data_partitioner
    - zcore.market_state.* providers

    NOTE:
    - This must live in the composition root (outside layer packages) because it
      needs to import zservices while registering into share.di.
    """

    from share.di import get_global_registry

    registry = get_global_registry()

    # Register as a lazy singleton factory to keep startup light.
    def _factory():
        from zservices.market_env.market_env_judge_service import (
            MarketEnvJudgeService,
            ServiceConfig,
        )

        return MarketEnvJudgeService(config=ServiceConfig())

    registry.register_factory("market_env_judge_service", _factory, singleton=True)


def register_indicator_calculator(container: Any, config: dict[str, Any] | None = None) -> None:
    """Register `IIndicatorCalculator` factory into zinfra DI container.

    This preserves the legacy behavior of zinfra.app_config without letting zinfra import zcore.
    """

    # Canonical indicator calculators live under zcore.indicators.
    from zcore.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator

    indicator_config = config or {}
    cache_enabled = bool(indicator_config.get("cache_enabled", True))
    cache_ttl = int(indicator_config.get("cache_ttl", 3600))
    cache_dir = str(indicator_config.get("cache_dir", "cache/indicators"))

    def _factory(c: Any):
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

    # Container supports string interface keys.
    container.register_factory(
        "IIndicatorCalculator",
        _factory,
        allow_override=True,
    )


def register_zservices_adapters(container: Any) -> None:
    """Register zservices adapter implementations into zinfra DI container."""

    from zservices.bootstrap.service_registration import ZServicesRegistration

    ZServicesRegistration(container).register_zservices_adapters()


def register_all_cross_layer_services(container: Any, *, indicator_config: dict[str, Any] | None = None) -> None:
    """One-shot helper used by bootstraps/tests."""

    register_zservices_adapters(container)
    register_zoned_evolution_runner(container)
    register_technical_indicators_service()
    register_market_env_judge_service()
    register_indicator_calculator(container, indicator_config)
