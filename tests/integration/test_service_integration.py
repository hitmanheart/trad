from __future__ import annotations

from pathlib import Path
from typing import Any, cast


def test_gap_analysis_service() -> None:
    """Test gap analysis service stable import surface."""
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.container import Container
    from zservices.data.gap_analysis_service import GapAnalysisService, get_gap_analysis_service

    register_di_lifecycle_services(Container())
    assert GapAnalysisService.__name__ == "GapAnalysisService"
    assert isinstance(get_gap_analysis_service(), GapAnalysisService)


def test_unified_data_status_service() -> None:
    """Test current status query service import surface."""
    from zui.services.unified_status_query_service import get_status_query_service

    service = get_status_query_service()
    assert service is not None
    assert service.__class__.__name__


def test_data_service_adapter() -> None:
    """Test current data operation service import surface."""
    from zservices.data.data_operation_service import DataOperationService

    service = DataOperationService(manager_name="integration_smoke")
    assert service.__class__.__name__ == "DataOperationService"


def test_service_integration() -> None:
    """Test service integration"""
    # Test basic imports - avoid circular import issues
    from zservices.data.gap_analysis_service import GapAnalysisService
    from zservices.services.stock_basic_info_service import StockBasicInfoService

    # Test service instantiation
    stock_service = cast(Any, StockBasicInfoService)()
    gap_service = GapAnalysisService()

    assert type(stock_service).__name__ == "StockBasicInfoService"
    assert type(gap_service).__name__ == "GapAnalysisService"


def test_import_paths() -> None:
    """Test import path fixes"""
    # Check import statements in some key files
    test_files = [
        "zservices/services/stock_basic_info_service.py",
        "zservices/data/gap_analysis_service.py",
        "zservices/data/data_operation_service.py",
        "zui/services/unified_status_query_service.py",
    ]

    existing_paths: list[Path] = []
    for file_path in test_files:
        path = Path(file_path)
        assert path.exists(), f"{file_path} should be a current stable import-path file"
        existing_paths.append(path)

    assert len(existing_paths) == len(test_files)
