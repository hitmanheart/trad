import json
import logging
from pathlib import Path

import pytest

from core.unified_data_manager import EnhancedDataManager as UnifiedDataManager
from trad_data.index_manager import IndexManager


@pytest.fixture
def temp_data_dir(tmp_path: Path) -> Path:
    """提供一个临时数据目录，包含必要的测试文件。"""
    # 创建临时目录结构
    data_dir = tmp_path / "raw" / "stock" / "daily"
    data_dir.mkdir(parents=True, exist_ok=True)

    # 创建测试数据文件
    (data_dir / "KWEICHOWMOUTAI_2023-01-01_2023-06-30.csv").touch()
    (data_dir / "KWEICHOWMOUTAI_2023-07-01_2023-12-31.csv").touch()
    (data_dir / "ANOTHER_STOCK_2023-01-01_2023-12-31.csv").touch()

    # 创建别名文件
    alias_file = tmp_path / "aliases.json"
    with alias_file.open("w") as f:
        json.dump({"SH600519": "KWEICHOWMOUTAI"}, f)

    return tmp_path


@pytest.fixture
def index_manager(temp_data_dir: Path) -> IndexManager:
    """提供一个配置好的 IndexManager 实例。"""
    # 配置 UnifiedDataManager 使用临时目录
    UnifiedDataManager.BASE_DATA_PATH = temp_data_dir

    # 创建并返回 IndexManager 实例
    index_file = temp_data_dir / "index.json"
    alias_file = temp_data_dir / "aliases.json"
    return IndexManager(index_file_path=str(index_file), alias_file_path=str(alias_file))


def test_batch_update_index(index_manager: IndexManager, caplog):
    """测试批量更新索引功能。"""
    caplog.set_level(logging.INFO)

    # 执行批量更新
    index_manager.batch_update_index(data_type="daily")

    # 验证索引文件已创建并包含正确的内容
    with open(index_manager.index_file_path) as f:
        index_data = json.load(f)

    assert "version" in index_data
    assert "last_updated" in index_data
    assert "index" in index_data

    # 验证日志输出
    assert any("Batch update complete" in record.message for record in caplog.records)


def test_symbol_coverage_map(index_manager: IndexManager):
    """测试获取符号覆盖率映射功能。"""
    # 先执行批量更新以确保有数据
    index_manager.batch_update_index(data_type="daily")

    # 获取符号覆盖率映射
    coverage = index_manager.get_symbol_coverage_map(data_type="daily")

    # 验证结果
    assert "SH600519" in coverage  # 验证别名可以访问
    assert "KWEICHOWMOUTAI" in coverage
    assert (
        "ANOTHER" in coverage
    )  # 文件名格式为 ANOTHER_STOCK_2023-01-01_2023-12-31.csv，提取的股票代码是 ANOTHER

    # 验证覆盖率数据结构
    for _symbol, cov_data in coverage.items():
        assert "earliest" in cov_data
        assert "latest" in cov_data
        assert "file_count" in cov_data
        assert "segments" in cov_data


def test_global_coverage(index_manager: IndexManager):
    """测试获取全局覆盖率统计功能。"""
    # 先执行批量更新以确保有数据
    index_manager.batch_update_index(data_type="daily")

    # 获取全局覆盖率
    global_cov = index_manager.get_global_coverage(data_type="daily")

    # 验证结果
    assert global_cov["earliest"] == "2023-01-01"
    assert global_cov["latest"] == "2023-12-31"
    assert global_cov["symbols"] == 3  # KWEICHOWMOUTAI, ANOTHER, SH600519 (别名)
    assert global_cov["total_files"] == 5  # 实际文件数量


def test_merge_segments():
    """测试日期段合并功能。"""
    manager = IndexManager()  # 使用默认参数，因为我们只测试静态方法

    # 测试用例1：重叠的日期段
    segs = [
        ("2023-01-01", "2023-06-30"),
        ("2023-06-01", "2023-12-31"),
    ]
    merged = manager._merge_segments(segs)
    assert len(merged) == 1
    assert merged[0]["start"] == "2023-01-01"
    assert merged[0]["end"] == "2023-12-31"

    # 测试用例2：相邻的日期段
    segs = [
        ("2023-01-01", "2023-06-30"),
        ("2023-07-01", "2023-12-31"),
    ]
    merged = manager._merge_segments(segs)
    assert len(merged) == 1
    assert merged[0]["start"] == "2023-01-01"
    assert merged[0]["end"] == "2023-12-31"

    # 测试用例3：有间隔的日期段
    segs = [
        ("2023-01-01", "2023-03-31"),
        ("2023-05-01", "2023-06-30"),
    ]
    merged = manager._merge_segments(segs)
    assert len(merged) == 2
    assert merged[0]["start"] == "2023-01-01"
    assert merged[0]["end"] == "2023-03-31"
    assert merged[1]["start"] == "2023-05-01"
    assert merged[1]["end"] == "2023-06-30"


def test_parse_date_range_from_filename():
    """测试从文件名解析日期范围功能。"""
    manager = IndexManager()  # 使用默认参数，因为我们只测试静态方法

    # 测试有效的文件名
    result = manager._parse_date_range_from_filename("STOCK_2023-01-01_2023-12-31.csv")
    assert result == ("2023-01-01", "2023-12-31")

    # 测试无效的文件名
    result = manager._parse_date_range_from_filename("invalid_filename.csv")
    assert result is None

    # 测试部分日期的文件名
    result = manager._parse_date_range_from_filename("STOCK_2023-01-01.csv")
    assert result is None
