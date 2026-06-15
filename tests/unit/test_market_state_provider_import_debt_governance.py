"""文件路径: tests/unit/test_market_state_provider_import_debt_governance.py
文件名: test_market_state_provider_import_debt_governance.py
文件职责: 防止市场状态/行情 provider 治理后回流隐式跨层依赖。
"""

import inspect
from typing import Any, cast

import pandas as pd


class _DummyDataManager:
    def get_stock_pool_data(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": symbols,
                "start_date": start_date,
                "end_date": end_date,
            }
        )


def test_market_data_provider_does_not_resolve_market_env_judge_from_global_di() -> None:
    """zinfra.persistence 不应主动从全局 DI 上探解析市场环境判断服务。"""
    from zinfra.persistence.market_data_provider import MarketDataProvider

    provider = cast(Any, MarketDataProvider)(data_manager=_DummyDataManager())

    assert provider.market_env_judge is None
    assert provider.get_all_data(["000001.SZ"], "2025-01-01", "2025-01-02").shape[0] == 1
    assert not hasattr(provider, "_create_market_env_judge")


def test_market_data_provider_exposes_typed_boundary() -> None:
    """MarketDataProvider 只暴露注入对象和字符串日期契约。"""
    from zinfra.persistence.market_data_provider import MarketDataProvider

    init_sig = inspect.signature(MarketDataProvider)
    get_all_data_sig = inspect.signature(MarketDataProvider.get_all_data)

    assert init_sig.parameters["data_manager"].annotation == object | None
    assert init_sig.parameters["market_env_judge"].annotation == object | None
    assert get_all_data_sig.parameters["symbols"].annotation == list[str]
    assert get_all_data_sig.parameters["start_date"].annotation is str
    assert get_all_data_sig.parameters["end_date"].annotation is str


def test_market_state_provider_does_not_reference_zservices_implementation() -> None:
    """zcore 市场状态 provider 只能依赖接口/DI，不应直接引用 zservices 实现。"""
    import zcore.market_state.state_provider as state_provider

    source = inspect.getsource(state_provider)

    assert "zservices.market_env" not in source
    assert "MarketEnvJudgeService" not in source


def test_zcore_market_state_package_only_exports_formal_provider_surface() -> None:
    """zcore.market_state 聚合入口只保留正式 provider，不再回流旧映射重导出。"""
    import zcore.market_state as market_state

    assert hasattr(market_state, "MarketStateProvider")
    assert not hasattr(market_state, "UnifiedMapper")
    assert not hasattr(market_state, "UnifiedMarketState")
