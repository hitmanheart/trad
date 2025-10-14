#!/usr/bin/env python3
"""
E2E test: Data download enum compatibility
Test complete data type enum conversion flow from UI components to download adapter
"""

from unittest.mock import Mock, patch

import pytest

from share.types.data_types import DataType
from zinfra.base.audit import generate_trace_id
from zinfra.interfaces.i_data_download_service import DataTypeEnum
from zservices.data.data_download_adapter import DataDownloadAdapter


@pytest.mark.e2e
class TestDataDownloadEnumCompatibilityE2E:
    """E2E test: Data download enum compatibility"""

    def setup_method(self):
        """Setup before test"""
        self.trace_id = generate_trace_id()

    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_stock(self, mock_unified_service):
        """Test triggering unified download using DataTypeEnum.STOCK"""
        # Mock unified download service
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance

        # Create adapter
        adapter = DataDownloadAdapter()

        # Mock successful dry-run result
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 5,
            "success": True,
            "task_id": "test_task_123"
        }

        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result

            # Call using DataTypeEnum.STOCK
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )

            # Verify result
            assert result is not None
            assert isinstance(result, dict)

    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_fund(self, mock_unified_service):
        """Test triggering unified download using DataTypeEnum.FUND"""
        # Mock unified download service
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance

        # Create adapter
        adapter = DataDownloadAdapter()

        # Mock successful dry-run result
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 3,
            "success": True,
            "task_id": "test_task_456"
        }

        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result

            # Call using DataTypeEnum.FUND
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.FUND,
                trace_id=self.trace_id
            )

            # Verify result
            assert result is not None
            assert isinstance(result, dict)

    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_index(self, mock_unified_service):
        """Test triggering unified download using DataTypeEnum.INDEX"""
        # Mock unified download service
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance

        # Create adapter
        adapter = DataDownloadAdapter()

        # Mock successful dry-run result
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 2,
            "success": True,
            "task_id": "test_task_789"
        }

        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result

            # Call using DataTypeEnum.INDEX
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.INDEX,
                trace_id=self.trace_id
            )

            # Verify result
            assert result is not None
            assert isinstance(result, dict)

    def test_data_operations_component_enum_usage_simulation(self):
        """Simulate enum usage scenarios in data operations component"""
        # Simulate enum usage in UI components
        data_types = [DataTypeEnum.STOCK, DataTypeEnum.FUND, DataTypeEnum.INDEX]

        # Verify each enum can be correctly processed
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        for data_type in data_types:
            normalized = unified_data_type_manager.normalize_type(data_type)
            assert normalized is not None
            assert isinstance(normalized, DataType)

        # Verify specific mapping relationships
        assert unified_data_type_manager.normalize_type(DataTypeEnum.STOCK) == DataType.STOCK
        assert unified_data_type_manager.normalize_type(DataTypeEnum.FUND) == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type(DataTypeEnum.INDEX) == DataType.INDEX_DAILY

    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_full_pipeline_dry_run_to_actual_download(self, mock_unified_service):
        """Test complete pipeline: from dry-run to actual download"""
        # Mock unified download service
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance

        # Create adapter
        adapter = DataDownloadAdapter()

        # Step 1: dry-run analysis
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 10,
            "success": True,
            "task_id": "dry_run_task"
        }

        # Step 2: actual download
        mock_download_result = {
            "status": "completed",
            "success": True,
            "downloaded_count": 10,
            "task_id": "actual_download_task"
        }

        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run, \
             patch.object(adapter, 'download_stock_data') as mock_download:

            mock_dry_run.return_value = mock_dry_run_result
            mock_download.return_value = mock_download_result

            # Execute dry-run
            dry_result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )

            # Verify dry-run result
            assert dry_result is not None

            # Execute actual download
            download_result = adapter.trigger_unified_download(
                dry_run=False,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )

            # Verify download result
            assert download_result is not None

    def test_error_handling_for_unsupported_enum(self):
        """Test error handling for unsupported enum types"""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        # Mock unsupported enum
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'UNSUPPORTED_TYPE'

        result = unified_data_type_manager.normalize_type(mock_enum)

        # Should return None instead of throwing exception
        assert result is None
