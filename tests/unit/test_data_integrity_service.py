#!/usr/bin/env python3
"""数据完整性服务单元测�?""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.interfaces.i_data_integrity_service import (
    IntegrityLevel,
    IntegrityReport,
)
from zinfra.persistence.data_integrity_service import DataIntegrityService


class TestDataIntegrityService(unittest.TestCase):
    """DataIntegrityService 单元测试"""

    def setUp(self):
        """测试初始�?""
        self.service = DataIntegrityService(config_manager=Mock())

    def test_init_default_config(self):
        """测试默认配置初始�?""
        self.assertIsNotNone(self.service.config_manager)
        self.assertIsNotNone(self.service.validation_framework)
        self.assertIsNone(self.service.gap_analysis_service)
        self.assertEqual(self.service.default_config["small_file_threshold"], 100)
        self.assertEqual(self.service.default_config["data_quality_threshold"], 0.8)

    def test_check_data_integrity_empty_symbols(self):
        """测试空股票列�?""
        result = self.service.check_data_integrity([], "stock")
        
        self.assertIsInstance(result, IntegrityReport)
        self.assertEqual(result.symbols, [])
        self.assertEqual(result.data_type, "stock")
        self.assertEqual(len(result.issues), 0)
        self.assertEqual(result.summary["total_issues"], 0)
        self.assertEqual(result.summary["error_count"], 0)

    @patch('os.path.exists')
    @patch('pandas.read_csv')
    @patch('os.listdir')
    def test_check_data_integrity_valid_data(self, mock_listdir, mock_read_csv, mock_exists):
        """测试有效数据文件"""
        # 模拟文件存在
        mock_exists.return_value = True
        mock_listdir.return_value = ['AAPL_2023.csv']
        
        # 创建有效的测试数�?        test_data = pd.DataFrame({
            'date': ['2023-01-01', '2023-01-02'],
            'open': [100.0, 101.0],
            'high': [102.0, 103.0],
            'low': [99.0, 100.0],
            'close': [101.0, 102.0],
            'volume': [1000, 1100]
        })
        mock_read_csv.return_value = test_data
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        self.assertIsInstance(result, IntegrityReport)
        self.assertEqual(result.symbols, ['AAPL'])
        self.assertEqual(result.data_type, 'stock')
        self.assertEqual(len(result.issues), 0)
        self.assertEqual(result.summary["total_issues"], 0)

    @patch('os.path.exists')
    @patch('pandas.read_csv')
    @patch('os.listdir')
    def test_check_data_integrity_empty_data(self, mock_listdir, mock_read_csv, mock_exists):
        """测试空数据文�?""
        mock_exists.return_value = True
        mock_listdir.return_value = ['AAPL_2023.csv']
        mock_read_csv.return_value = pd.DataFrame()  # 空数据框
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].issue_type, "empty_data")
        self.assertEqual(result.issues[0].level, "error")
        self.assertEqual(result.summary["total_issues"], 1)

    @patch('os.path.exists')
    @patch('pandas.read_csv')
    @patch('os.listdir')
    def test_check_data_integrity_missing_columns(self, mock_listdir, mock_read_csv, mock_exists):
        """测试缺少必要�?""
        mock_exists.return_value = True
        mock_listdir.return_value = ['AAPL_2023.csv']
        
        # 创建缺少必要列的数据
        incomplete_data = pd.DataFrame({
            'date': ['2023-01-01'],
            'open': [100.0],
            # 缺少 high, low, close, volume �?        })
        mock_read_csv.return_value = incomplete_data
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        self.assertGreater(len(result.issues), 0)
        missing_column_issues = [issue for issue in result.issues if issue.issue_type == "missing_columns"]
        self.assertGreater(len(missing_column_issues), 0)

    @patch('os.path.exists')
    @patch('pandas.read_csv')
    @patch('os.listdir')
    def test_check_data_integrity_invalid_data_type(self, mock_listdir, mock_read_csv, mock_exists):
        """测试无效数据类型"""
        mock_exists.return_value = True
        mock_listdir.return_value = ['AAPL_2023.csv']
        
        # 创建包含无效数据类型的数�?        invalid_data = pd.DataFrame({
            'date': ['2023-01-01'],
            'open': ['not_a_number'],  # 应该是数值类�?            'high': [102.0],
            'low': [99.0],
            'close': [101.0],
            'volume': [1000]
        })
        mock_read_csv.return_value = invalid_data
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        invalid_type_issues = [issue for issue in result.issues if issue.issue_type == "invalid_data_type"]
        self.assertGreater(len(invalid_type_issues), 0)

    @patch('os.path.exists')
    def test_check_data_integrity_file_not_exists(self, mock_exists):
        """测试文件不存�?""
        mock_exists.return_value = False
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        # 文件不存在时应该跳过处理，不产生问题
        self.assertEqual(len(result.issues), 0)

    @patch('os.path.exists')
    @patch('pandas.read_csv')
    @patch('os.listdir')
    def test_check_data_integrity_file_read_error(self, mock_listdir, mock_read_csv, mock_exists):
        """测试文件读取错误"""
        mock_exists.return_value = True
        mock_listdir.return_value = ['AAPL_2023.csv']
        mock_read_csv.side_effect = Exception("File read error")
        
        result = self.service.check_data_integrity(['AAPL'], 'stock', data_dir='test_data')
        
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].issue_type, "file_read_error")
        self.assertEqual(result.issues[0].level, "error")

    def test_check_integrity_alias(self):
        """测试check_integrity方法别名"""
        # check_integrity 应该�?check_data_integrity 的别�?        with patch.object(self.service, 'check_data_integrity') as mock_check:
            mock_check.return_value = Mock(spec=IntegrityReport)
            
            result = self.service.check_integrity(['AAPL'], 'stock')
            
            mock_check.assert_called_once_with(['AAPL'], 'stock', IntegrityLevel.BASIC, None)
            self.assertIsNotNone(result)

    @patch('os.path.exists')
    def test_get_symbol_files(self, mock_exists):
        """测试获取股票代码文件列表"""
        mock_exists.return_value = True
        
        with patch('os.listdir') as mock_listdir:
            mock_listdir.return_value = ['AAPL_2023.csv', 'AAPL_2023.parquet', 'readme.txt']
            
            files = self.service._get_symbol_files('AAPL', 'test_data')
            
            expected_files = [
                'test_data/AAPL/AAPL_2023.csv',
                'test_data/AAPL/AAPL_2023.parquet'
            ]
            self.assertEqual(files, expected_files)

    def test_get_symbol_files_dir_not_exists(self):
        """测试数据目录不存�?""
        with patch('os.path.exists', return_value=False):
            files = self.service._get_symbol_files('AAPL', 'nonexistent_dir')
            self.assertEqual(files, [])

    @patch('zinfra.di.get_container')
    def test_get_data_validator_service_available(self, mock_get_container):
        """测试数据验证器服务可�?""
        mock_container = Mock()
        mock_service = Mock()
        mock_container.resolve.return_value = mock_service
        mock_get_container.return_value = mock_container
        
        # 重置服务状�?        self.service.gap_analysis_service = None
        
        result = self.service._get_data_validator()
        
        self.assertEqual(result, mock_service)
        mock_container.resolve.assert_called_once_with("IGapAnalysisService")

    @patch('zinfra.di.get_container')
    def test_get_data_validator_service_not_available(self, mock_get_container):
        """测试数据验证器服务不可用"""
        mock_container = Mock()
        mock_container.resolve.side_effect = Exception("Service not found")
        mock_get_container.return_value = mock_container
        
        # 重置服务状�?        self.service.gap_analysis_service = None
        
        result = self.service._get_data_validator()
        
        self.assertIsNone(result)


if __name__ == '__main__':
    unittest.main()
