"""
文件路径：tests/unit/test_di_lifecycle_composition_root.py
文件名：test_di_lifecycle_composition_root.py
文件职责：验证 DI 生命周期服务只由跨层组合根注册，兼容 facade 不再访问容器。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from bootstrap_app_services import register_di_lifecycle_services
from share.contracts.symbol_service_contracts import IUnifiedSymbolService
from zinfra.di.container import Container
from zinfra.interfaces.i_data_operation_service import IDataOperationService
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    get_account_snapshot_service,
)
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
from zservices.data.data_baseline_service import (
    DataBaselineService,
    clear_configured_data_baseline_service_for_tests,
    get_data_baseline_service,
)
from zservices.data.data_download_web_service import (
    DataDownloadWebService,
    clear_configured_web_service_for_tests,
    get_web_service,
)
from zservices.data.data_operation_service import (
    DataOperationService as DataOperationServiceImpl,
    get_data_operation_service,
)
from zservices.data.download_facade import (
    DataDownloadFacade,
    clear_configured_unified_data_download_service_for_tests,
)
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler
from zservices.data.gap_analysis_service import (
    GapAnalysisService,
    clear_configured_gap_analysis_service_for_tests,
    get_gap_analysis_service,
)
from zservices.data.unified_data_status_service import (
    UnifiedDataStatusService,
    clear_configured_unified_data_status_service_for_tests,
    get_unified_data_status_service,
)
from zservices.data.unified_download_service import UnifiedDataDownloadService
from zservices.data.unified_symbol_service import get_unified_symbol_service
from zservices.events.unified_queue_processor import (
    UnifiedQueueProcessor,
    clear_configured_unified_queue_processor_for_tests,
    resolve_unified_queue_processor,
)
from zservices.governance.service_factory import (
    SERVICE_GOVERNANCE_FACTORY_KEY,
    get_service_factory,
)
from zservices.notification_service import (
    NotificationService,
    clear_configured_notification_service_for_tests,
    get_notification_service,
)
from zservices.services.background_service_manager import (
    BackgroundServiceManager,
    clear_configured_background_service_manager_for_tests,
    resolve_background_service_manager,
)
from zservices.settings import SETTINGS_DI_KEY, get_settings
from zservices.trading.calendar_service import (
    TradingCalendarService,
    get_calendar_service,
)
from zservices.trading.trade_gate_service import TradeGateServiceFactory
from zservices.visualization.visualization_manager_factory import (
    VISUALIZATION_MANAGER_FACTORY_KEY,
    get_visualization_manager_factory,
)
from zservices.visualization.visualization_service_factory import (
    VISUALIZATION_SERVICE_FACTORY_KEY,
    get_visualization_service_factory,
)
from zui.services.data_management_operations import (
    DataOperationService,
    get_data_operation_service as get_ui_data_operation_service,
)


def test_composition_root_owns_lifecycle_service_registration() -> None:
    container = Container()

    register_di_lifecycle_services(container)

    assert get_settings() is container.resolve(SETTINGS_DI_KEY)
    assert get_data_operation_service() is container.resolve(IDataOperationService)
    assert get_account_snapshot_service() is container.resolve(AccountSnapshotService)
    assert get_calendar_service() is container.resolve(TradingCalendarService)
    assert get_unified_symbol_service() is container.resolve(IUnifiedSymbolService)
    assert get_data_baseline_service() is container.resolve(DataBaselineService)
    assert get_gap_analysis_service() is container.resolve(GapAnalysisService)
    assert get_unified_data_status_service() is container.resolve(UnifiedDataStatusService)
    with patch.object(TushareDownloadHandler, "initialize_tushare_loader", return_value=None):
        assert DataDownloadFacade().get_service() is container.resolve(UnifiedDataDownloadService)
    assert get_web_service() is container.resolve(DataDownloadWebService)
    assert get_ui_data_operation_service() is container.resolve(IDataOperationService)
    assert DataOperationService(manager_name="legacy_ui") is container.resolve(IDataOperationService)
    assert get_notification_service() is container.resolve(NotificationService)
    assert get_service_factory() is container.resolve(SERVICE_GOVERNANCE_FACTORY_KEY)
    assert get_visualization_service_factory() is container.resolve(VISUALIZATION_SERVICE_FACTORY_KEY)
    assert get_visualization_manager_factory() is container.resolve(VISUALIZATION_MANAGER_FACTORY_KEY)
    trade_gate_factory: TradeGateServiceFactory = container.resolve(
        "zservices.trading.TradeGateServiceFactory"
    )
    assert isinstance(trade_gate_factory, TradeGateServiceFactory)
    assert trade_gate_factory.create(gate_version_id="gate_v1_preview") is not trade_gate_factory.create(
        gate_version_id="gate_v1_preview"
    )


def test_composition_root_owns_background_runtime_providers() -> None:
    container = Container()
    register_di_lifecycle_services(container)

    assert container.is_registered(BackgroundServiceManager)
    assert container.is_registered(UnifiedQueueProcessor)

    manager = resolve_background_service_manager()
    processor = resolve_unified_queue_processor()
    try:
        assert manager is container.resolve(BackgroundServiceManager)
        assert processor is container.resolve(UnifiedQueueProcessor)
        assert processor is not None
        assert processor.is_running() is False
    finally:
        manager.shutdown()
        clear_configured_background_service_manager_for_tests()
        clear_configured_unified_queue_processor_for_tests()


def test_notification_compatibility_facade_requires_composition_root() -> None:
    clear_configured_notification_service_for_tests()
    try:
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            get_notification_service()
    finally:
        register_di_lifecycle_services(Container())


def test_data_analysis_compatibility_facades_require_composition_root() -> None:
    clear_configured_gap_analysis_service_for_tests()
    clear_configured_unified_data_status_service_for_tests()
    try:
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            get_gap_analysis_service()
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            get_unified_data_status_service()
    finally:
        register_di_lifecycle_services(Container())


def test_data_download_web_compatibility_facade_requires_composition_root() -> None:
    clear_configured_web_service_for_tests()
    try:
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            get_web_service()
    finally:
        register_di_lifecycle_services(Container())


def test_data_download_facade_requires_composition_root() -> None:
    clear_configured_unified_data_download_service_for_tests()
    try:
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            DataDownloadFacade()
    finally:
        register_di_lifecycle_services(Container())


def test_data_baseline_compatibility_facade_requires_composition_root() -> None:
    clear_configured_data_baseline_service_for_tests()
    try:
        with pytest.raises(RuntimeError, match="尚未由组合根配置"):
            get_data_baseline_service()
    finally:
        register_di_lifecycle_services(Container())


def test_lifecycle_compatibility_facades_do_not_access_the_container() -> None:
    root = Path(__file__).resolve().parents[2]
    facade_paths = (
        "zservices/settings.py",
        "zservices/governance/service_factory.py",
        "zservices/notification_service.py",
        "zservices/data/unified_symbol_service.py",
        "zservices/data/gap_analysis_service.py",
        "zservices/data/unified_data_status_service.py",
        "zservices/data/data_download_web_service.py",
        "zservices/data/data_baseline_service.py",
        "zservices/data/download_facade.py",
        "zservices/visualization/visualization_service_factory.py",
        "zservices/visualization/visualization_manager_factory.py",
    )

    for relative_path in facade_paths:
        source = (root / relative_path).read_text(encoding="utf-8")
        assert "get_container" not in source, relative_path


def test_data_operation_symbol_lookup_uses_configured_facade() -> None:
    service = DataOperationServiceImpl.__new__(DataOperationServiceImpl)
    service.config_manager = None
    symbol_service = Mock()
    symbol_service.get_stock_symbols.return_value = SimpleNamespace(
        total_count=2,
        symbols=["000001.SZ", "000002.SZ"],
    )

    with patch(
        "zservices.data.unified_symbol_service.get_unified_symbol_service",
        return_value=symbol_service,
    ):
        assert service.get_stock_symbols() == ["000001.SZ", "000002.SZ"]

    symbol_service.get_stock_symbols.assert_called_once()


def test_download_core_receives_the_composition_root_gap_singleton() -> None:
    container = Container()
    register_di_lifecycle_services(container)
    gap_service = container.resolve(GapAnalysisService)

    with patch.object(UnifiedDataDownloadCore, "_initialize_impl"):
        core = UnifiedDataDownloadCore(gap_analysis_service=gap_service)

    assert core.gap_analysis_service is gap_service
