"""文件路径: tests/unit/test_service_bootstrap_injection_debt_governance.py
文件名: test_service_bootstrap_injection_debt_governance.py
文件职责: 保护 ServiceBootstrap 组合根/占位符注册边界，避免真实实现被 None 占位符覆盖。
"""

import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from typing import Any, Protocol, cast
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from share.interfaces import IIndicatorCalculator, IMarketEnvJudge
from zinfra.di.container import Container
from zinfra.di.service_bootstrap import ServiceBootstrap


class _IndicatorCalculatorWithLegacyBatch(Protocol):
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        configs: dict[str, object],
    ) -> pd.DataFrame: ...


class _IndicatorCalculatorWithCacheStats(Protocol):
    def get_cache_stats(self) -> dict[str, object]: ...


class _FakeMarketEnvJudge:
    def judge_market_state(self, **_kwargs: Any) -> None:
        return None


class _FakeCacheManager:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key: str) -> object | None:
        return self.values.get(key)

    def set(self, key: str, value: object, ttl: int | None = None) -> None:
        _ = ttl
        self.values[key] = value

    def get_stats(self) -> dict[str, object]:
        return {"entries": len(self.values)}


def test_market_env_placeholder_does_not_override_existing_real_registration() -> None:
    """如果组合根已注册真实市场环境判断服务，ServiceBootstrap 占位符不得覆盖它。"""
    container = cast(Any, Container)()
    service = _FakeMarketEnvJudge()
    container.register_instance(IMarketEnvJudge, service, allow_override=True)

    ServiceBootstrap(container)._register_market_env_services()

    assert cast(Any, container.resolve(IMarketEnvJudge)) is service


def test_register_all_services_invokes_market_env_composition_root() -> None:
    """完整 ServiceBootstrap 路径必须调用类型 key 组合根，避免组合根路径分裂。"""
    container = Mock()
    bootstrap = ServiceBootstrap(container)

    with (
        patch.object(bootstrap, "_register_config_services"),
        patch.object(bootstrap, "_register_cache_services"),
        patch.object(bootstrap, "_register_data_services"),
        patch.object(bootstrap, "_register_business_services"),
        patch.object(bootstrap, "_register_system_services"),
        patch.object(bootstrap, "_register_ui_services"),
        patch.object(bootstrap, "_register_migrated_services"),
        patch.object(bootstrap, "_register_enhanced_training_services"),
        patch.object(bootstrap, "_register_evolution_visualization_services"),
        patch.object(bootstrap, "_register_visualization_services"),
        patch.object(bootstrap, "_register_market_env_services"),
        patch("bootstrap_app_services.register_zservices_adapters") as register_adapters,
        patch("bootstrap_app_services.register_indicator_calculator") as register_calculator,
        patch("bootstrap_app_services.register_market_env_judge") as register_market_env,
    ):
        bootstrap.register_all_services()

    register_adapters.assert_called_once_with(container)
    register_calculator.assert_called_once_with(container, None)
    register_market_env.assert_called_once_with(container)


def test_register_all_services_propagates_composition_root_failure() -> None:
    """组合根失败不能遗留 None 占位并伪装为成功初始化。"""
    container = Mock()
    bootstrap = ServiceBootstrap(container)

    with (
        patch.object(bootstrap, "_register_config_services"),
        patch.object(bootstrap, "_register_cache_services"),
        patch.object(bootstrap, "_register_data_services"),
        patch.object(bootstrap, "_register_business_services"),
        patch.object(bootstrap, "_register_system_services"),
        patch.object(bootstrap, "_register_ui_services"),
        patch.object(bootstrap, "_register_migrated_services"),
        patch.object(bootstrap, "_register_enhanced_training_services"),
        patch.object(bootstrap, "_register_evolution_visualization_services"),
        patch.object(bootstrap, "_register_visualization_services"),
        patch.object(bootstrap, "_register_market_env_services"),
        patch("bootstrap_app_services.register_di_lifecycle_services"),
        patch(
            "bootstrap_app_services.register_zservices_adapters",
            side_effect=RuntimeError("composition-root-probe"),
        ),
        patch("bootstrap_app_services.register_indicator_calculator"),
        patch("bootstrap_app_services.register_market_env_judge"),
    ):
        with pytest.raises(RuntimeError, match="composition-root-probe"):
            bootstrap.register_all_services()


def test_catalog_resolves_when_validation_cache_adapter_import_fails(tmp_path: Path) -> None:
    script = dedent("""
        import sys
        from importlib.abc import MetaPathFinder
        from pathlib import Path
        from unittest.mock import patch

        from bootstrap_app_services import register_zservices_adapters
        from share.interfaces import CatalogSnapshot, ICatalogService
        from zinfra.di.container import Container

        class MissingValidationCacheAdapter(MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname == "zservices.adapters.validation_cache_manager_impl":
                    raise ImportError("validation cache adapter unavailable")
                return None

        sys.meta_path.insert(0, MissingValidationCacheAdapter())
        root = Path(sys.argv[1])
        data = root / "data"
        data.mkdir()
        (data / "example.txt").write_bytes(b"snapshot")
        container = Container()
        register_zservices_adapters(container)

        with patch.object(Path, "home", return_value=root):
            catalog = container.resolve(ICatalogService)
        assert isinstance(catalog, ICatalogService)
        snapshot = catalog.create_snapshot(data)
        assert isinstance(snapshot, CatalogSnapshot)
        assert snapshot.total_files == 1 and snapshot.total_size == 8
        assert container.resolve("IValidationCacheManager") is None
        assert container.resolve(ICatalogService) is catalog
    """)
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_business_services_no_longer_repeat_data_placeholder_registrations() -> None:
    """数据相关 IData* 占位注册只允许在 _register_data_services 中出现一次。"""
    container = Mock()
    bootstrap = ServiceBootstrap(container)

    bootstrap._register_business_services()

    container.register.assert_not_called()


def test_complete_bootstrap_does_not_register_none_placeholder_services() -> None:
    """无真实 owner 的历史 key 必须未注册，而不是解析为 None。"""
    container = Container()

    ServiceBootstrap(container).register_all_services()

    for key in (
        "IDataDownloadAdapter",
        "IDataStatusChecker",
        "IBacktestService",
        "IEnhancedTrainingService",
        "IEvolutionVisualizationService",
        "IVisualizationService",
    ):
        assert not container.is_registered(key)


def test_indicator_calculator_factory_resolves_without_optional_data_dependencies() -> None:
    """指标计算器类型 key 不应因缺少历史字符串数据依赖而不可解析。"""
    from bootstrap_app_services import register_indicator_calculator

    container = Container()

    register_indicator_calculator(container, {"cache_enabled": False})

    calculator = cast(_IndicatorCalculatorWithCacheStats, container.resolve(IIndicatorCalculator))

    assert calculator is not None
    assert hasattr(calculator, "calculate_indicators")


def test_cached_indicator_calculator_generates_columns_from_legacy_configs() -> None:
    """缓存包装路径也必须识别 UDM 历史默认指标配置。"""
    from bootstrap_app_services import register_indicator_calculator

    container = Container()
    container.register_instance("ICacheManager", _FakeCacheManager(), allow_override=True)
    register_indicator_calculator(container, {"cache_enabled": True})
    data = pd.DataFrame(
        {
            "open": [10.0, 10.5, 10.8, 11.0],
            "high": [10.3, 10.8, 11.0, 11.3],
            "low": [9.8, 10.2, 10.5, 10.7],
            "close": [10.1, 10.6, 10.7, 11.2],
            "volume": [1000, 1100, 1050, 1200],
        },
    )

    calculator = cast(_IndicatorCalculatorWithLegacyBatch, container.resolve(IIndicatorCalculator))
    out = calculator.calculate_indicators(
        data,
        {"ma": {"periods": [3]}, "macd": {"fast": 3, "slow": 5, "signal": 2}},
    )

    for col in ("sma_3", "dif_3_5", "dea_3_5_2", "macd_3_5_2"):
        assert col in out.columns
    assert not out.columns.duplicated().any()


def test_cached_indicator_calculator_stats_include_cache_manager_payload() -> None:
    """缓存统计应保留内部 hit/miss/error rate 和外部 cache manager 统计。"""
    from bootstrap_app_services import register_indicator_calculator

    container = Container()
    container.register_instance("ICacheManager", _FakeCacheManager(), allow_override=True)
    register_indicator_calculator(container, {"cache_enabled": True})

    calculator = cast(_IndicatorCalculatorWithCacheStats, container.resolve(IIndicatorCalculator))
    stats = calculator.get_cache_stats()

    assert stats["hits"] == 0
    assert stats["misses"] == 0
    assert stats["errors"] == 0
    assert stats["hit_rate"] == 0.0
    assert stats["miss_rate"] == 0.0
    assert stats["error_rate"] == 0.0
    assert stats["cache_manager_stats"] == {"entries": 0}


def test_service_bootstrap_resolves_indicator_calculator_type_key() -> None:
    """完整 ServiceBootstrap 路径必须能解析 IIndicatorCalculator 类型 key。"""
    container = Container()

    ServiceBootstrap(container).register_all_services()
    calculator = container.resolve(IIndicatorCalculator)

    assert calculator is not None
    assert hasattr(calculator, "calculate_indicators")


def test_indicator_calculator_no_longer_registers_legacy_string_service() -> None:
    """技术指标组合根只注册类型 key，不再注册 technical_indicators_service。"""
    from bootstrap_app_services import register_indicator_calculator

    container = Container()
    register_indicator_calculator(container, {"cache_enabled": False})
    data = pd.DataFrame(
        {
            "open": [10.0, 10.5, 10.8, 11.0],
            "high": [10.3, 10.8, 11.0, 11.3],
            "low": [9.8, 10.2, 10.5, 10.7],
            "close": [10.1, 10.6, 10.7, 11.2],
            "volume": [1000, 1100, 1050, 1200],
        },
    )
    configs = {
        "ma": {"periods": [3]},
        "rsi": {"period": 3},
        "macd": {"fast": 3, "slow": 5, "signal": 2},
    }

    calculator = cast(_IndicatorCalculatorWithLegacyBatch, container.resolve(IIndicatorCalculator))
    typed_out = calculator.calculate_indicators(data, configs)

    for col in ("sma_3", "rsi_3", "dif_3_5", "dea_3_5_2", "macd_3_5_2"):
        assert col in typed_out.columns
    assert not typed_out.columns.duplicated().any()
    assert container.try_resolve("technical_indicators_service") is None
