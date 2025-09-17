#!/usr/bin/env python3
"""
统一下载器与Catalog集成测试

测试UnifiedDataDownloader与CatalogService的集成：
- 下载完成后自动更新Catalog
- 数据一致性验证
- 错误处理和回滚机制
"""

import shutil
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from config.path_manager import PathManager
from core.data.catalog_service import CatalogService, CatalogSnapshot
from services.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDownloaderCatalogIntegration:
    """统一下载器Catalog集成测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp(prefix="downloader_catalog_test_")
        yield Path(temp_dir)
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_path_manager(self, temp_data_dir):
        """模拟路径管理器"""
        with patch("config.path_manager.PathManager") as mock_pm:
            mock_instance = Mock()
            mock_instance.get_data_dir.return_value = temp_data_dir
            mock_instance.get_unified_data_dir.return_value = temp_data_dir / "unified"
            mock_instance.ensure_dir.return_value = None
            mock_pm.get_instance.return_value = mock_instance
            yield mock_instance

    @pytest.fixture
    def sample_stock_data(self):
        """示例股票数据"""
        return pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000002.SZ", "000001.SZ", "000002.SZ"],
                "trade_date": ["20240101", "20240101", "20240102", "20240102"],
                "open": [10.0, 20.0, 10.5, 20.5],
                "high": [11.0, 21.0, 11.5, 21.5],
                "low": [9.5, 19.5, 10.0, 20.0],
                "close": [10.5, 20.5, 11.0, 21.0],
                "vol": [1000000, 2000000, 1100000, 2100000],
            }
        )

    @pytest.fixture
    def catalog_service(self, mock_path_manager, temp_data_dir):
        """创建Catalog服务实例"""
        # 确保数据目录存在
        unified_dir = temp_data_dir / "unified"
        unified_dir.mkdir(parents=True, exist_ok=True)

        # 创建PathManager实例并设置数据目录
        path_manager = PathManager()
        path_manager._data_dir = unified_dir
        return CatalogService(path_manager=path_manager)

    @pytest.fixture
    def mock_downloader(self):
        """模拟统一下载器"""
        mock_downloader = Mock(spec=UnifiedDataDownloader)
        # 使用正确的方法名download_stock_data而不是download_stock_daily
        mock_downloader.download_stock_data.return_value = {
            "success": True,
            "file_path": "/app/data/trad_data/unified/stock_daily/000001.SZ.csv",
            "records": 100,
            "date_range": ("2024-01-01", "2024-12-31"),
        }
        # 添加其他可能被调用的方法
        mock_downloader.analyze_data_gaps.return_value = {
            "gaps_found": False,
            "summary": {"total_gaps": 0},
        }
        mock_downloader.trigger_unified_download.return_value = True
        return mock_downloader

    def test_download_success_updates_catalog(
        self, catalog_service, mock_downloader, sample_stock_data, temp_data_dir
    ):
        """测试下载成功后更新Catalog"""
        # 准备测试数据文件
        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        test_file = stock_dir / "SZ000001.csv"
        sample_stock_data.to_csv(test_file, index=False)

        # 模拟下载成功
        download_result = {
            "success": True,
            "file_path": str(test_file),
            "records": len(sample_stock_data),
            "date_range": ("2024-01-01", "2024-01-02"),
            "symbol": "SZ000001",
            "data_type": "stock_daily",
        }

        # 先构建初始快照，确保catalog_service有基础数据结构
        try:
            catalog_service.build_snapshot()
        except Exception:
            # 如果构建失败，创建空快照
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        # 集成测试：下载后更新Catalog
        catalog_service.update_from_download_result(download_result)

        # 验证Catalog已更新
        entries = catalog_service.get_entries_by_symbol("SZ000001")
        assert len(entries) > 0

        entry = entries[0]
        assert entry.symbol == "SZ000001"
        assert entry.data_type == "stock_daily"
        assert entry.records == len(sample_stock_data)
        assert entry.file_path == str(test_file)

    def test_download_failure_no_catalog_update(self, catalog_service, mock_downloader):
        """测试下载失败时不更新Catalog"""
        # 先确保有快照
        try:
            catalog_service.build_snapshot()
        except Exception:
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        # 模拟下载失败
        download_result = {
            "success": False,
            "error": "网络连接失败",
            "symbol": "SZ000001",
            "data_type": "stock_daily",
        }

        # 记录更新前的Catalog状态
        current_snapshot = catalog_service.get_current_snapshot()
        initial_count = len(current_snapshot.entries) if current_snapshot else 0

        # 尝试更新Catalog（应该被跳过）
        catalog_service.update_from_download_result(download_result)

        # 验证Catalog未更新
        final_snapshot = catalog_service.get_current_snapshot()
        final_count = len(final_snapshot.entries) if final_snapshot else 0
        assert final_count == initial_count

    def test_incremental_download_catalog_update(
        self, catalog_service, sample_stock_data, temp_data_dir
    ):
        """测试增量下载的Catalog更新"""
        # 先确保有快照
        try:
            catalog_service.build_snapshot()
        except Exception:
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        # 准备初始数据
        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        test_file = stock_dir / "SZ000001.csv"
        initial_data = sample_stock_data.iloc[:2]  # 前两行
        initial_data.to_csv(test_file, index=False)

        # 初始Catalog更新
        initial_result = {
            "success": True,
            "file_path": str(test_file),
            "records": len(initial_data),
            "date_range": ("2024-01-01", "2024-01-01"),
            "symbol": "SZ000001",
            "data_type": "stock_daily",
        }
        catalog_service.update_from_download_result(initial_result)

        # 增量下载（添加更多数据）
        sample_stock_data.to_csv(test_file, index=False)  # 完整数据

        incremental_result = {
            "success": True,
            "file_path": str(test_file),
            "records": len(sample_stock_data),
            "date_range": ("2024-01-01", "2024-01-02"),
            "symbol": "SZ000001",
            "data_type": "stock_daily",
            "is_incremental": True,
        }
        catalog_service.update_from_download_result(incremental_result)

        # 验证Catalog更新
        entries = catalog_service.get_entries_by_symbol("SZ000001")
        assert len(entries) == 1  # 应该更新现有条目，而不是创建新条目

        entry = entries[0]
        assert entry.records == len(sample_stock_data)
        # 将字符串日期转换为date对象进行比较
        from datetime import datetime

        expected_date = date(2024, 1, 2)
        actual_date = datetime.strptime(entry.date_end, "%Y-%m-%d").date()
        assert actual_date == expected_date

    def test_multiple_symbols_batch_update(self, catalog_service, temp_data_dir):
        """测试多个标的批量更新Catalog"""
        # 先确保有快照
        try:
            catalog_service.build_snapshot()
        except Exception:
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        symbols = ["SZ000001", "SZ000002", "SH600000"]
        download_results = []

        for symbol in symbols:
            # 创建测试数据文件
            test_file = stock_dir / f"{symbol}.csv"
            # 使用更真实的价格数据，避免被识别为模拟数据
            import random

            random.seed(hash(symbol) % 1000)  # 基于symbol生成固定的随机种子
            base_price = 10.0 + (hash(symbol) % 50)  # 不同symbol有不同基础价格
            prices = []
            current_price = base_price
            for i in range(10):
                # 随机波动，但保持合理范围
                change = random.uniform(-0.5, 0.5)
                current_price = max(1.0, current_price + change)  # 确保价格不为负
                prices.append(round(current_price, 2))

            test_data = pd.DataFrame(
                {
                    "ts_code": [symbol] * 10,
                    "trade_date": [f"2024010{i}" for i in range(1, 11)],
                    "close": prices,
                }
            )
            test_data.to_csv(test_file, index=False)

            # 准备下载结果
            download_results.append(
                {
                    "success": True,
                    "file_path": str(test_file),
                    "records": len(test_data),
                    "date_range": ("2024-01-01", "2024-01-10"),
                    "symbol": symbol,
                    "data_type": "stock_daily",
                }
            )

        # 批量更新Catalog
        catalog_service.batch_update_from_downloads(download_results)

        # 验证所有标的都已更新
        for symbol in symbols:
            entries = catalog_service.get_entries_by_symbol(symbol)
            assert len(entries) == 1
            assert entries[0].symbol == symbol
            assert entries[0].records == 10

    def test_data_consistency_validation(self, catalog_service, sample_stock_data, temp_data_dir):
        """测试数据一致性验证"""
        # 先确保有快照
        try:
            catalog_service.build_snapshot()
        except Exception:
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        test_file = stock_dir / "000001.SZ.csv"
        sample_stock_data.to_csv(test_file, index=False)

        # 下载结果与实际文件不一致
        inconsistent_result = {
            "success": True,
            "file_path": str(test_file),
            "records": 999,  # 与实际记录数不符
            "date_range": ("2024-01-01", "2024-01-02"),
            "symbol": "000001.SZ",
            "data_type": "stock_daily",
        }

        # 更新Catalog时应该验证一致性
        with pytest.raises(ValueError, match="数据一致性验证失败"):
            catalog_service.update_from_download_result(
                inconsistent_result, validate_consistency=True
            )

    def test_error_recovery_and_rollback(self, catalog_service, temp_data_dir):
        """测试错误恢复和回滚机制"""
        # 先确保有快照
        try:
            catalog_service.build_snapshot()
        except Exception:
            catalog_service._current_snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=[],
                total_files=0,
                total_size=0,
                snapshot_digest="empty",
            )

        # 记录初始状态
        initial_entries = catalog_service.get_current_snapshot().entries.copy()

        # 模拟部分成功的批量下载
        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        download_results = [
            {
                "success": True,
                "file_path": str(stock_dir / "SZ000001.csv"),
                "records": 100,
                "symbol": "SZ000001",
                "data_type": "stock_daily",
            },
            {
                "success": False,
                "error": "下载失败",
                "symbol": "SZ000002",
                "data_type": "stock_daily",
            },
            {
                "success": True,
                "file_path": str(stock_dir / "SH600000.csv"),
                "records": 150,
                "symbol": "SH600000",
                "data_type": "stock_daily",
            },
        ]

        # 创建成功下载的文件
        for result in download_results:
            if result["success"] and "file_path" in result:
                # 生成随机价格数据以避免被检测为模拟数据
                import random

                random.seed(42)  # 固定随机种子确保测试可重复
                base_price = 10.0
                close_prices = []
                for i in range(result["records"]):
                    # 生成基于随机波动的价格
                    volatility = random.uniform(-0.05, 0.05)  # ±5%波动
                    price = base_price * (1 + volatility)
                    close_prices.append(round(price, 2))
                    base_price = price  # 下一个价格基于当前价格

                test_data = pd.DataFrame(
                    {
                        "ts_code": [result["symbol"]] * result["records"],
                        "trade_date": ["20240101"] * result["records"],
                        "close": close_prices,
                    }
                )
                test_data.to_csv(result["file_path"], index=False)

        # 批量更新（部分失败）
        catalog_service.batch_update_from_downloads(download_results, rollback_on_error=False)

        # 验证只有成功的下载被更新到Catalog
        entries_001 = catalog_service.get_entries_by_symbol("SZ000001")
        entries_002 = catalog_service.get_entries_by_symbol("SZ000002")
        entries_600 = catalog_service.get_entries_by_symbol("SH600000")

        assert len(entries_001) == 1  # 成功
        assert len(entries_002) == 0  # 失败，未更新
        assert len(entries_600) == 1  # 成功

    def test_concurrent_download_catalog_update(self, catalog_service, temp_data_dir):
        """测试并发下载的Catalog更新"""
        # 直接设置空快照，避免扫描大量文件
        catalog_service._current_snapshot = CatalogSnapshot(
            timestamp=datetime.now(),
            entries=[],
            total_files=0,
            total_size=0,
            snapshot_digest="empty",
        )
        print("✓ 初始化空快照完成")

        import threading
        import time

        stock_dir = temp_data_dir / "unified" / "stock_daily"
        stock_dir.mkdir(parents=True, exist_ok=True)

        results = []
        errors = []

        def download_and_update(symbol, delay=0):
            try:
                time.sleep(delay)

                # 创建测试文件
                test_file = stock_dir / f"{symbol}.csv"
                # 使用更真实的价格数据，避免被识别为模拟数据
                import random
                from datetime import datetime, timedelta

                random.seed(hash(symbol) % 1000)  # 基于symbol生成固定的随机种子
                base_price = 10.0 + (hash(symbol) % 20)  # 不同symbol有不同基础价格

                # 生成100条记录以确保文件足够大
                records_count = 100
                prices = []
                dates = []
                current_price = base_price
                start_date = datetime(2024, 1, 1)

                for i in range(records_count):
                    # 随机波动，但保持合理范围
                    change = random.uniform(-0.3, 0.3)
                    current_price = max(1.0, current_price + change)  # 确保价格不为负
                    prices.append(round(current_price, 2))

                    # 生成连续的交易日期
                    current_date = start_date + timedelta(days=i)
                    dates.append(current_date.strftime("%Y%m%d"))

                test_data = pd.DataFrame(
                    {
                        "ts_code": [symbol] * records_count,
                        "trade_date": dates,
                        "close": prices,
                        "open": [round(p * random.uniform(0.98, 1.02), 2) for p in prices],
                        "high": [round(p * random.uniform(1.0, 1.05), 2) for p in prices],
                        "low": [round(p * random.uniform(0.95, 1.0), 2) for p in prices],
                        "volume": [random.randint(1000000, 10000000) for _ in range(records_count)],
                    }
                )
                test_data.to_csv(test_file, index=False)

                # 更新Catalog
                result = {
                    "success": True,
                    "file_path": str(test_file),
                    "records": records_count,
                    "symbol": symbol,
                    "data_type": "stock_daily",
                }

                catalog_service.update_from_download_result(result)
                results.append(symbol)
                print(f"✓ 成功处理 {symbol}")

            except Exception as e:
                error_msg = f"{symbol}: {str(e)}"
                errors.append(error_msg)
                print(f"✗ 处理失败 {error_msg}")
                import traceback

                print(f"详细错误: {traceback.format_exc()}")

        # 并发执行多个下载更新
        symbols = [f"00000{i}.SZ" for i in range(1, 6)]
        print(f"✓ 准备处理符号: {symbols}")

        threads = [
            threading.Thread(target=download_and_update, args=(symbol, i * 0.1))
            for i, symbol in enumerate(symbols)
        ]
        print(f"✓ 创建了 {len(threads)} 个线程")

        for i, t in enumerate(threads):
            t.start()
            print(f"✓ 启动线程 {i + 1}/{len(threads)}")

        print("✓ 等待所有线程完成...")
        for i, t in enumerate(threads):
            t.join()
            print(f"✓ 线程 {i + 1}/{len(threads)} 完成")

        print(f"✓ 所有线程完成，results: {len(results)}, errors: {len(errors)}")
        if errors:
            print(f"错误详情: {errors}")

        # 验证并发更新结果
        assert len(errors) == 0, f"并发更新出现错误: {errors}"
        assert len(results) == len(symbols)

        # 验证所有标的都正确更新到Catalog
        for symbol in symbols:
            # 转换symbol格式：000001.SZ -> SZ000001
            if "." in symbol:
                parts = symbol.split(".")
                if (
                    len(parts) == 2
                    and parts[0].isdigit()
                    and len(parts[0]) == 6
                    and parts[1] in ["SH", "SZ"]
                ):
                    converted_symbol = f"{parts[1]}{parts[0]}"
                else:
                    converted_symbol = symbol
            else:
                converted_symbol = symbol

            entries = catalog_service.get_entries_by_symbol(converted_symbol)
            print(f"✓ 查询symbol: {symbol} -> {converted_symbol}, 找到条目数: {len(entries)}")
            assert len(entries) == 1
            assert entries[0].records == 100


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
