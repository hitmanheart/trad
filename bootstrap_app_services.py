# File: bootstrap_app_services.py
# Purpose: Cross-layer composition root helpers (register zcore/zservices into primary DI container) without violating import-linter layer rules.
# NOTE: Keep this module outside layer packages (zui/zservices/zcore/zinfra) to avoid reverse-dependency contracts.

from __future__ import annotations

import logging
from typing import Any

from zinfra.di.container import Container

logger = logging.getLogger(__name__)


def register_zoned_evolution_runner(container: Container) -> None:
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

def register_market_env_judge(container: Container) -> None:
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


def register_indicator_calculator(container: Container, config: dict[str, Any] | None = None) -> None:
    """Register `IIndicatorCalculator` factory into zinfra DI container.

    This keeps cross-layer indicator wiring in the composition root without letting zinfra import zcore.
    """

    # Canonical indicator calculators live under zcore.indicators.
    from zcore.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
    from zinfra.di.container import LifecycleScope

    indicator_config = config or {}
    cache_enabled = bool(indicator_config.get("cache_enabled", True))
    cache_ttl = int(indicator_config.get("cache_ttl", 3600))
    cache_dir = str(indicator_config.get("cache_dir", "cache/indicators"))

    def _factory(c: object):
        if hasattr(c, "try_resolve"):
            data_manager = c.try_resolve("IDataManager")
            cache_manager = c.try_resolve("ICacheManager")
        else:
            data_manager = None
            cache_manager = None
        base_calc = TechnicalIndicatorCalculator(
            data_manager=data_manager,
            cache_dir=cache_dir,
            enable_cache=cache_enabled,
        )
        if cache_enabled and cache_manager is not None:
            return CachedIndicatorCalculator(
                base_calc,
                cache_manager=cache_manager,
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


def register_zservices_adapters(container: Container) -> None:
    """Register zservices adapter implementations into zinfra DI container."""

    from zservices.bootstrap.service_registration import ZServicesRegistration

    ZServicesRegistration(container).register_zservices_adapters()


def register_all_cross_layer_services(
    container: Container, *, indicator_config: dict[str, Any] | None = None
) -> None:
    """One-shot helper used by bootstraps/tests."""

    register_zservices_adapters(container)
    register_zoned_evolution_runner(container)
    register_market_env_judge(container)
    register_indicator_calculator(container, indicator_config)
