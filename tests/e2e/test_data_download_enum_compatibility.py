#!/usr/bin/env python3
"""
E2E测试：数据下载枚举兼容�?
测试从UI组件到下载适配器的完整数据类型枚举转换流程
"""

from unittest.mock import Mock, patch

import pytest

from share.types.data_types import DataType
from zinfra.base.audit import generate_trace_id
from zinfra.interfaces.i_data_download_service import DataTypeEnum
from zservices.data.data_download_adapter import DataDownloadAdapter


@pytest.mark.e2e
class TestDataDownloadEnumCompatibilityE2E:
    """E2E测试：数据下载枚举兼容�?""

    def setup_method(self):
        """测试前准�?""
        self.trace_id = generate_trace_id()
        
    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_stock(self, mock_unified_service):
        """测试使用 DataTypeEnum.STOCK 触发统一下载"""
        # 模拟统一下载服务
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance
        
        # 创建适配�?        adapter = DataDownloadAdapter()
        
        # 模拟成功的dry-run结果
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 5,
            "success": True,
            "task_id": "test_task_123"
        }
        
        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result
            
            # 使用 DataTypeEnum.STOCK 调用
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )
            
            # 验证结果
            assert result is not None
            assert isinstance(result, dict)
            
    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_fund(self, mock_unified_service):
        """测试使用 DataTypeEnum.FUND 触发统一下载"""
        # 模拟统一下载服务
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance
        
        # 创建适配�?        adapter = DataDownloadAdapter()
        
        # 模拟成功的dry-run结果
        mock_dry_run_result = {
            "status": "completed", 
            "total_gaps": 3,
            "success": True,
            "task_id": "test_task_456"
        }
        
        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result
            
            # 使用 DataTypeEnum.FUND 调用
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.FUND,
                trace_id=self.trace_id
            )
            
            # 验证结果
            assert result is not None
            assert isinstance(result, dict)
            
    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_trigger_unified_download_with_data_type_enum_index(self, mock_unified_service):
        """测试使用 DataTypeEnum.INDEX 触发统一下载"""
        # 模拟统一下载服务
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance
        
        # 创建适配�?        adapter = DataDownloadAdapter()
        
        # 模拟成功的dry-run结果
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 2,
            "success": True,
            "task_id": "test_task_789"
        }
        
        with patch.object(adapter, '_analyze_download_requirements') as mock_dry_run:
            mock_dry_run.return_value = mock_dry_run_result
            
            # 使用 DataTypeEnum.INDEX 调用
            result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.INDEX,
                trace_id=self.trace_id
            )
            
            # 验证结果
            assert result is not None
            assert isinstance(result, dict)
            
    def test_data_operations_component_enum_usage_simulation(self):
        """模拟数据操作组件的枚举使用场�?""
        # 模拟UI组件中的枚举使用
        data_types = [DataTypeEnum.STOCK, DataTypeEnum.FUND, DataTypeEnum.INDEX]
        
        # 验证每个枚举都能被正确处�?        from zinfra.config.unified_data_type_manager import unified_data_type_manager
        
        for data_type in data_types:
            normalized = unified_data_type_manager.normalize_type(data_type)
            assert normalized is not None
            assert isinstance(normalized, DataType)
            
        # 验证具体映射关系
        assert unified_data_type_manager.normalize_type(DataTypeEnum.STOCK) == DataType.STOCK
        assert unified_data_type_manager.normalize_type(DataTypeEnum.FUND) == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type(DataTypeEnum.INDEX) == DataType.INDEX_DAILY
        
    @patch('services.data_download_adapter.UnifiedDataDownloadService')
    def test_full_pipeline_dry_run_to_actual_download(self, mock_unified_service):
        """测试完整流程：从dry-run到实际下�?""
        # 模拟统一下载服务
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance
        
        # 创建适配�?        adapter = DataDownloadAdapter()
        
        # 第一步：dry-run分析
        mock_dry_run_result = {
            "status": "completed",
            "total_gaps": 10,
            "success": True,
            "task_id": "dry_run_task"
        }
        
        # 第二步：实际下载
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
            
            # 执行dry-run
            dry_result = adapter.trigger_unified_download(
                dry_run=True,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )
            
            # 验证dry-run结果
            assert dry_result is not None
            
            # 执行实际下载
            download_result = adapter.trigger_unified_download(
                dry_run=False,
                use_full_market=True,
                data_type=DataTypeEnum.STOCK,
                trace_id=self.trace_id
            )
            
            # 验证下载结果
            assert download_result is not None
            
    def test_error_handling_for_unsupported_enum(self):
        """测试不支持的枚举类型的错误处�?""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager
        
        # 模拟不支持的枚举
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'UNSUPPORTED_TYPE'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        # 应该返回None而不是抛出异�?        assert result is None
