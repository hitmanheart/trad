"""
UnifiedDataDownloader Catalog更新功能单元测试

测试_update_catalog_after_validation方法对资金和指数数据的处理逻辑
"""

import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from zservices.data.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloaderCatalogUpdate(unittest.TestCase):
    """UnifiedDataDownloader Catalog更新功能测试"""

    def setUp(self):
        """测试前准�?""
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = {
            "data_dir": "/app/data"
        }

        # Mock所有依赖组�?        with patch('zservices.data.unified_data_downloader.get_unified_data_manager'), \
             patch('zservices.unified_data_downloader.ServiceOrchestrator'), \
             patch('zservices.data.unified_data_downloader.GapAnalysisService'), \
             patch('zservices.data.unified_data_downloader.DataValidator'), \
             patch('zservices.data.unified_data_downloader.CatalogService') as mock_catalog_service, \
             patch('zservices.data.unified_data_downloader.DataValidationFramework'), \
             patch('zservices.data.unified_data_downloader.StockPoolManager'):

            self.downloader = UnifiedDataDownloader(
                config_manager=self.mock_config_manager
            )

            # 设置mock catalog service
            self.mock_catalog_service = mock_catalog_service.return_value
            self.downloader.catalog_service = self.mock_catalog_service

            # Mock path_manager
            self.downloader.path_manager = Mock()
            self.downloader.path_manager.get_data_dir = Mock()

    def test_update_catalog_after_validation_stock_only(self):
        """测试仅包含股票数据的Catalog更新"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Mock path_manager.get_data_dir方法
        mock_data_dir = Mock()
        mock_data_dir.__truediv__ = Mock(
            side_effect=lambda x: Path(f"/app/trad_data/unified/stock_daily/{x}")
        )
        self.downloader.path_manager.get_data_dir.return_value = mock_data_dir

        # Mock文件存在性检�?        with patch('pathlib.Path.exists', return_value=True):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        # 验证catalog_service.update_entry_after_download被调�?        expected_calls = [
            call(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/app/trad_data/unified/stock_daily/000001.SZ.csv"
            ),
            call(
                symbol="000002.SZ",
                data_type="stock_daily",
                file_path="/app/trad_data/unified/stock_daily/000002.SZ.csv"
            )
        ]
        self.mock_catalog_service.update_entry_after_download.assert_has_calls(
            expected_calls, any_order=True
        )

    def test_update_catalog_after_validation_fund_data(self):
        """测试包含资金数据的Catalog更新"""
        # Arrange
        validation_results = {
            "validated_symbols": [],
            "fund_files": [
                {
                    "symbol": "000001.SZ",
                    "file_path": "/app/data/trad_data/unified/raw/fund/000001.SZ_fund_data.csv"
                },
                {
                    "symbol": "000002.SZ",
                    "file_path": "/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
                }
            ]
        }

        # Mock文件存在性检�?        with patch('pathlib.Path.exists', return_value=True):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        expected_calls = [
            call(
                symbol="000001.SZ",
                data_type="fund_data",
                file_path="/app/data/trad_data/unified/raw/fund/000001.SZ_fund_data.csv"
            ),
            call(
                symbol="000002.SZ",
                data_type="fund_data",
                file_path="/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
            )
        ]
        self.mock_catalog_service.update_entry_after_download.assert_has_calls(
            expected_calls, any_order=True
        )

    def test_update_catalog_after_validation_index_data(self):
        """测试包含指数数据的Catalog更新"""
        # Arrange
        validation_results = {
            "validated_symbols": [],
            "index_files": [
                {
                    "symbol": "000001.SH",
                    "file_path": "/app/data/trad_data/unified/raw/index/000001.SH_index_daily.csv"
                },
                {
                    "symbol": "399001.SZ",
                    "file_path": "/app/data/trad_data/unified/raw/index/399001.SZ_index_daily.csv"
                }
            ]
        }

        # Mock文件存在性检�?        with patch('pathlib.Path.exists', return_value=True):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        expected_calls = [
            call(
                symbol="000001.SH",
                data_type="index_daily",
                file_path="/app/data/trad_data/unified/raw/index/000001.SH_index_daily.csv"
            ),
            call(
                symbol="399001.SZ",
                data_type="index_daily",
                file_path="/app/data/trad_data/unified/raw/index/399001.SZ_index_daily.csv"
            )
        ]
        self.mock_catalog_service.update_entry_after_download.assert_has_calls(
            expected_calls, any_order=True
        )

    def test_update_catalog_after_validation_all_data_types(self):
        """测试包含所有数据类型的Catalog更新"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "fund_files": [
                {
                    "symbol": "000002.SZ",
                    "file_path": "/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
                }
            ],
            "index_files": [
                {
                    "symbol": "000001.SH",
                    "file_path": "/app/data/trad_data/unified/raw/index/000001.SH_index_daily.csv"
                }
            ]
        }

        # Mock path_manager.get_data_dir方法
        mock_data_dir = Mock()
        mock_data_dir.__truediv__ = Mock(
            side_effect=lambda x: Path(f"/app/trad_data/unified/stock_daily/{x}")
        )
        self.downloader.path_manager.get_data_dir.return_value = mock_data_dir

        # Mock文件存在性检�?        with patch('pathlib.Path.exists', return_value=True):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        expected_calls = [
            # 股票数据
            call(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/app/trad_data/unified/stock_daily/000001.SZ.csv"
            ),
            # 资金数据
            call(
                symbol="000002.SZ",
                data_type="fund_data",
                file_path="/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
            ),
            # 指数数据
            call(
                symbol="000001.SH",
                data_type="index_daily",
                file_path="/app/data/trad_data/unified/raw/index/000001.SH_index_daily.csv"
            )
        ]
        self.mock_catalog_service.update_entry_after_download.assert_has_calls(
            expected_calls, any_order=True
        )

        # 验证总调用次�?        self.assertEqual(self.mock_catalog_service.update_entry_after_download.call_count, 3)

    def test_update_catalog_after_validation_file_not_exists(self):
        """测试文件不存在时的处�?""
        # Arrange
        validation_results = {
             "validated_symbols": ["000001.SZ"],
             "fund_files": [
                 {
                     "symbol": "000002.SZ",
                     "file_path": "/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
                 }
             ]
         }

        # Mock path_manager.get_data_dir方法
        mock_data_dir = Mock()
        mock_data_dir.__truediv__ = Mock(
            side_effect=lambda x: Path(f"/app/trad_data/unified/stock_daily/{x}")
        )
        self.downloader.path_manager.get_data_dir.return_value = mock_data_dir

        # Mock文件存在性检�?- 股票文件存在，资金文件不存在
        def mock_exists(self):
            path_str = str(self)
            # 股票文件存在
            if "stock_daily" in path_str and "000001.SZ.csv" in path_str:
                return True
            # 资金文件不存�?            if "fund" in path_str and "000002.SZ_fund_data.csv" in path_str:
                return False
            return False

        with patch.object(Path, 'exists', mock_exists):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        # 只有股票数据的调用，资金数据因文件不存在被跳�?        expected_calls = [
            call(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/app/trad_data/unified/stock_daily/000001.SZ.csv"
            )
        ]
        self.mock_catalog_service.update_entry_after_download.assert_has_calls(expected_calls)
        self.assertEqual(self.mock_catalog_service.update_entry_after_download.call_count, 1)

    def test_update_catalog_after_validation_catalog_service_error(self):
        """测试catalog_service调用出错时的处理"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"]
        }

        # Mock catalog_service抛出异常
        self.mock_catalog_service.update_entry_after_download.side_effect = Exception(
            "Catalog update failed"
        )

        with patch('pathlib.Path.exists', return_value=True):
            # Act & Assert - 不应该抛出异常，应该被捕获并记录
            try:
                self.downloader._update_catalog_after_validation(validation_results)
            except Exception:
                self.fail(
                    "_update_catalog_after_validation should handle "
                    "catalog service errors gracefully"
                )

    def test_update_catalog_after_validation_no_catalog_service(self):
        """测试没有catalog_service时的处理"""
        # Arrange
        self.downloader.catalog_service = None
        validation_results = {
            "validated_symbols": ["000001.SZ"]
        }

        # Act & Assert - 不应该抛出异�?        try:
            self.downloader._update_catalog_after_validation(validation_results)
        except Exception:
            self.fail(
                "_update_catalog_after_validation should handle missing catalog_service gracefully"
            )

    def test_update_catalog_after_validation_empty_results(self):
        """测试空验证结果的处理"""
        # Arrange
        validation_results = {}

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        # 没有数据时不应该调用catalog_service
        self.mock_catalog_service.update_entry_after_download.assert_not_called()

    @patch('zservices.data.unified_data_downloader.audit_logger')
    def test_update_catalog_after_validation_audit_logging(self, mock_audit_logger):
        """测试审计日志记录"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "fund_files": [
                 {
                     "symbol": "000002.SZ",
                     "file_path": "/app/data/trad_data/unified/raw/fund/000002.SZ_fund_data.csv"
                 }
             ]
        }

        with patch('pathlib.Path.exists', return_value=True):
            # Act
            self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        # 验证审计日志被调�?        mock_audit_logger.log.assert_called()

        # 检查审计日志的内容
        call_args = mock_audit_logger.log.call_args
        self.assertEqual(call_args[1]['stage'], 'catalog_metadata_update')
        self.assertEqual(call_args[1]['event'], 'post_download_catalog_update')

        # 检查数据统�?        audit_data = call_args[1]['data']
        self.assertEqual(audit_data['stock_symbols'], 1)
        self.assertEqual(audit_data['fund_files'], 1)
        self.assertEqual(audit_data['index_files'], 0)

    def test_update_stock_catalog_entries_method_exists(self):
        """测试_update_stock_catalog_entries方法存在�?""
        # Assert
        self.assertTrue(hasattr(self.downloader, '_update_stock_catalog_entries'))
        self.assertTrue(callable(self.downloader._update_stock_catalog_entries))

    def test_update_fund_catalog_entries_method_exists(self):
        """测试_update_fund_catalog_entries方法存在�?""
        # Assert
        self.assertTrue(hasattr(self.downloader, '_update_fund_catalog_entries'))
        self.assertTrue(callable(self.downloader._update_fund_catalog_entries))

    def test_update_index_catalog_entries_method_exists(self):
        """测试_update_index_catalog_entries方法存在�?""
        # Assert
        self.assertTrue(hasattr(self.downloader, '_update_index_catalog_entries'))
        self.assertTrue(callable(self.downloader._update_index_catalog_entries))


if __name__ == '__main__':
    unittest.main()
