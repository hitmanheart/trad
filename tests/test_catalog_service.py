#!/usr/bin/env python3
"""
Catalog服务测试

测试CatalogService的核心功能：
- 文件指纹计算
- 目录扫描
- 快照构建
- 数据访问接口
"""

import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from config.path_manager import PathManager
from core.data.catalog_service import CatalogEntry, CatalogService, CatalogSnapshot
from core.interfaces.i_cache_manager import ICacheManager


class TestCatalogService:
    """CatalogService测试类"""

    @pytest.fixture
    def temp_dir(self):
        """创建临时目录"""
        temp_path = tempfile.mkdtemp()
        yield Path(temp_path)
        shutil.rmtree(temp_path)

    @pytest.fixture
    def mock_path_manager(self, temp_dir):
        """模拟PathManager"""
        mock_pm = Mock(spec=PathManager)
        mock_pm.get_data_dir.return_value = temp_dir / "data"
        return mock_pm

    @pytest.fixture
    def mock_cache_manager(self):
        """模拟CacheManager"""
        mock_cm = Mock(spec=ICacheManager)
        mock_cm.get.return_value = None
        mock_cm.set.return_value = True
        return mock_cm

    @pytest.fixture
    def catalog_service(self, mock_path_manager):
        """创建CatalogService实例"""
        return CatalogService(path_manager=mock_path_manager)

    def test_calculate_file_fingerprint(self, catalog_service, temp_dir):
        """测试文件指纹计算"""
        # 创建测试文件
        test_file = temp_dir / "test.csv"
        test_content = "date,symbol,close\n2024-01-01,000001,10.5\n2024-01-02,000001,10.8\n"
        test_file.write_text(test_content, encoding="utf-8")

        # 计算指纹
        fingerprint = catalog_service.calculate_file_fingerprint(str(test_file))

        # 验证指纹格式
        assert fingerprint is not None
        assert len(fingerprint) == 64  # SHA256长度
        assert all(c in "0123456789abcdef" for c in fingerprint)

        # 相同文件应该产生相同指纹
        fingerprint2 = catalog_service.calculate_file_fingerprint(str(test_file))
        assert fingerprint == fingerprint2

    def test_extract_symbol_from_filename(self, catalog_service):
        """测试从文件名提取symbol"""
        test_cases = [
            ("000001.csv", "000001"),
            ("SH600000.csv", "SH600000"),
            ("SZ000001_daily.csv", "SZ000001"),
            ("invalid_file.txt", None),
        ]

        for filename, expected in test_cases:
            result = catalog_service._extract_symbol_from_filename(filename, "stock_daily")
            assert result == expected

    def test_process_file(self, catalog_service, temp_dir):
        """测试文件处理"""
        # 创建测试文件
        test_file = temp_dir / "000001.csv"
        test_content = (
            "date,symbol,close\n2024-01-01,000001,10.5\n"
            "2024-01-02,000001,10.8\n2024-01-03,000001,11.0\n"
        )
        test_file.write_text(test_content, encoding="utf-8")

    @patch("core.data.catalog_service.audit_logger")
    @patch("core.data.catalog_service.get_data_type_config")
    def test_refresh_snapshot_no_changes(
        self, mock_get_config, mock_audit, catalog_service, temp_dir
    ):
        """测试增量刷新 - 无变更情况"""

        # 配置mock
        def mock_config_side_effect(data_type):
            if data_type == "stock_daily":
                return {"data_directory": str(temp_dir)}
            else:
                return {"data_directory": "/nonexistent"}

        mock_get_config.side_effect = mock_config_side_effect

        # 创建测试文件
        test_file = temp_dir / "000001.csv"
        test_content = "date,symbol,close\n2024-01-01,000001,10.5\n"
        test_file.write_text(test_content, encoding="utf-8")

        # 首次构建快照
        snapshot1 = catalog_service.build_snapshot(["stock_daily"])
        assert len(snapshot1.entries) == 1

        # 刷新快照（无变更）
        snapshot2 = catalog_service.refresh_snapshot()

        # 验证返回相同快照
        assert snapshot2 is snapshot1
        assert len(snapshot2.entries) == 1

    @patch("core.data.catalog_service.audit_logger")
    @patch("core.data.catalog_service.get_data_type_config")
    def test_refresh_snapshot_with_changes(
        self, mock_get_config, mock_audit, catalog_service, temp_dir
    ):
        """测试增量刷新 - 有变更情况"""
        import time

        # 配置mock
        def mock_config_side_effect(data_type):
            if data_type == "stock_daily":
                return {"data_directory": str(temp_dir)}
            else:
                return {"data_directory": "/nonexistent"}

        mock_get_config.side_effect = mock_config_side_effect

        # 创建测试文件
        test_file = temp_dir / "000001.csv"
        test_content = "date,symbol,close\n2024-01-01,000001,10.5\n"
        test_file.write_text(test_content, encoding="utf-8")

        # 首次构建快照
        snapshot1 = catalog_service.build_snapshot(["stock_daily"])
        assert len(snapshot1.entries) == 1
        original_fingerprint = snapshot1.entries[0].fingerprint

        # 等待一秒确保mtime不同
        time.sleep(1)

        # 修改文件内容
        new_content = "date,symbol,close\n2024-01-01,000001,10.5\n2024-01-02,000001,10.8\n"
        test_file.write_text(new_content, encoding="utf-8")

        # 刷新快照
        snapshot2 = catalog_service.refresh_snapshot()

        # 验证检测到变更
        assert snapshot2 is not snapshot1
        assert len(snapshot2.entries) == 1
        assert snapshot2.entries[0].fingerprint != original_fingerprint
        assert snapshot2.entries[0].records == 2  # 新增了一行数据

    @patch("core.data.catalog_service.audit_logger")
    @patch("core.data.catalog_service.get_data_type_config")
    def test_refresh_snapshot_new_file(
        self, mock_get_config, mock_audit, catalog_service, temp_dir
    ):
        """测试增量刷新 - 新文件情况"""

        # 配置mock
        def mock_config_side_effect(data_type):
            if data_type == "stock_daily":
                return {"data_directory": str(temp_dir)}
            else:
                return {"data_directory": "/nonexistent"}

        mock_get_config.side_effect = mock_config_side_effect

        # 创建第一个测试文件
        test_file1 = temp_dir / "000001.csv"
        test_content1 = "date,symbol,close\n2024-01-01,000001,10.5\n"
        test_file1.write_text(test_content1, encoding="utf-8")

        # 首次构建快照
        snapshot1 = catalog_service.build_snapshot(["stock_daily"])
        assert len(snapshot1.entries) == 1

        # 添加新文件
        test_file2 = temp_dir / "000002.csv"
        test_content2 = "date,symbol,close\n2024-01-01,000002,20.5\n"
        test_file2.write_text(test_content2, encoding="utf-8")

        # 刷新快照
        snapshot2 = catalog_service.refresh_snapshot()

        # 验证检测到新文件
        assert snapshot2 is not snapshot1
        assert len(snapshot2.entries) == 2
        symbols = {entry.symbol for entry in snapshot2.entries}
        assert symbols == {"000001", "000002"}

    @patch("core.data.catalog_service.get_data_type_config")
    def test_scan_data_directory(
        self, mock_get_config, catalog_service, temp_dir, mock_path_manager
    ):
        """测试目录扫描"""
        # 设置数据目录
        data_dir = temp_dir / "stock_daily"
        data_dir.mkdir(parents=True)
        mock_path_manager.get_data_dir.return_value = data_dir

        # Mock get_data_type_config返回临时目录配置
        def mock_config_side_effect(data_type):
            if data_type == "stock_daily":
                return {"data_directory": str(data_dir), "file_patterns": ["*.csv"]}
            else:
                # 其他数据类型返回不存在的目录
                return {
                    "data_directory": str(temp_dir / f"nonexistent_{data_type}"),
                    "file_patterns": ["*.csv"],
                }

        mock_get_config.side_effect = mock_config_side_effect

        # 创建测试文件
        files = ["000001.csv", "000002.csv", "SH600000.csv"]
        for filename in files:
            file_path = data_dir / filename
            content = f"date,symbol,close\n2024-01-01,{filename.split('.')[0]},10.5\n"
            file_path.write_text(content, encoding="utf-8")

        # 扫描目录
        entries = catalog_service.scan_data_directory("stock_daily")

        # 验证结果
        assert len(entries) == 3
        symbols = {entry.symbol for entry in entries}
        assert symbols == {"000001", "000002", "SH600000"}

        for entry in entries:
            assert entry.data_type == "stock_daily"
            assert entry.file_size > 0
            assert entry.fingerprint is not None

    @patch("core.data.catalog_service.get_data_type_config")
    @patch("core.data.catalog_service.audit_logger")
    def test_build_snapshot(
        self, mock_audit, mock_get_config, catalog_service, temp_dir, mock_path_manager
    ):
        """测试快照构建"""
        # 设置数据目录
        data_dir = temp_dir / "stock_daily"
        data_dir.mkdir(parents=True)
        mock_path_manager.get_data_dir.return_value = data_dir

        # Mock get_data_type_config返回临时目录配置
        def mock_config_side_effect(data_type):
            if data_type == "stock_daily":
                return {"data_directory": str(data_dir), "file_patterns": ["*.csv"]}
            else:
                # 其他数据类型返回不存在的目录
                return {
                    "data_directory": str(temp_dir / f"nonexistent_{data_type}"),
                    "file_patterns": ["*.csv"],
                }

        mock_get_config.side_effect = mock_config_side_effect

        # 创建测试文件
        test_file = data_dir / "000001.csv"
        test_content = "date,symbol,close\n2024-01-01,000001,10.5\n"
        test_file.write_text(test_content, encoding="utf-8")

        # 构建快照
        snapshot = catalog_service.build_snapshot(["stock_daily"])

        # 验证结果
        assert snapshot is not None
        assert len(snapshot.entries) == 1
        assert snapshot.entries[0].symbol == "000001"
        assert snapshot.total_files == 1
        assert isinstance(snapshot.timestamp, datetime)

        # 验证审计日志
        mock_audit.log.assert_called()

    def test_get_entries_by_symbol(self, catalog_service):
        """测试按symbol获取条目"""
        # 创建模拟快照
        entries = [
            CatalogEntry(
                symbol="000001",
                data_type="stock_daily",
                file_path="/test/000001.csv",
                file_size=100,
                records=10,
                date_start="2024-01-01",
                date_end="2024-01-10",
                mtime=datetime.now(),
                fingerprint="abc123",
            ),
            CatalogEntry(
                symbol="000002",
                data_type="stock_daily",
                file_path="/test/000002.csv",
                file_size=200,
                records=20,
                date_start="2024-01-01",
                date_end="2024-01-20",
                mtime=datetime.now(),
                fingerprint="def456",
            ),
        ]

        snapshot = CatalogSnapshot(
            timestamp=datetime.now(),
            entries=entries,
            total_files=len(entries),
            total_size=sum(entry.file_size for entry in entries),
            snapshot_digest="test123",
        )

        catalog_service._current_snapshot = snapshot

        # 测试查询
        result = catalog_service.get_entries_by_symbol("000001")
        assert len(result) == 1
        assert result[0].symbol == "000001"

        result = catalog_service.get_entries_by_symbol("999999")
        assert len(result) == 0

    def test_get_symbols_by_data_type(self, catalog_service):
        """测试按数据类型获取symbols"""
        # 创建模拟快照
        entries = [
            CatalogEntry(
                symbol="000001",
                data_type="stock_daily",
                file_path="/test/000001.csv",
                file_size=100,
                records=10,
                date_start="2024-01-01",
                date_end="2024-01-10",
                mtime=datetime.now(),
                fingerprint="abc123",
            ),
            CatalogEntry(
                symbol="000002",
                data_type="stock_daily",
                file_path="/test/000002.csv",
                file_size=200,
                records=20,
                date_start="2024-01-01",
                date_end="2024-01-20",
                mtime=datetime.now(),
                fingerprint="def456",
            ),
        ]

        snapshot = CatalogSnapshot(
            timestamp=datetime.now(),
            entries=entries,
            total_files=len(entries),
            total_size=sum(entry.file_size for entry in entries),
            snapshot_digest="test123",
        )

        catalog_service._current_snapshot = snapshot

        # 测试查询
        symbols = catalog_service.get_symbols_by_data_type("stock_daily")
        assert symbols == {"000001", "000002"}

        symbols = catalog_service.get_symbols_by_data_type("fund_daily")
        assert symbols == set()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
