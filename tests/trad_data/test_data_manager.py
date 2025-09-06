import json

from pathlib import Path
from unittest.mock import patch

import pytest

from core.unified_data_manager import EnhancedDataManager as UnifiedDataManager, get_enhanced_data_manager


@pytest.fixture
def data_manager(tmp_path: Path) -> UnifiedDataManager:
    """提供一个使用临时目录的 UnifiedDataManager 实例。"""
    # 使用 patch 确保 get_enhanced_data_manager 返回的是我们测试专用的实例
    with patch("core.unified_data_manager._enhanced_data_manager", new=None):
        dm = UnifiedDataManager(base_path=str(tmp_path))
        yield dm


def test_get_data_summary(data_manager: UnifiedDataManager):
    """
    测试 get_data_summary 是否能正确返回数据摘要。
    """
    # 准备：创建一些虚拟目录和文件
    from pathlib import Path

    base_path = Path(data_manager.base_path)
    (base_path / "raw" / "stock" / "daily").mkdir(parents=True, exist_ok=True)
    (base_path / "processed" / "features").mkdir(parents=True, exist_ok=True)

    # 创建一个虚拟文件
    dummy_file = base_path / "raw" / "stock" / "daily" / "dummy.csv"
    dummy_file.write_text("col1,col2\n1,2")

    # 执行
    summary = data_manager.get_data_summary()

    # 打印摘要用于调试
    print("数据摘要:", json.dumps(summary, indent=2, ensure_ascii=False))

    # 断言
    assert isinstance(summary, dict)
    assert "raw" in summary
    assert "stock" in summary["raw"]
    assert "files" in summary["raw"]["stock"]
    assert summary["raw"]["stock"]["files"] == 1

    # 验证 processed 目录虽然存在但因为没有文件，所以不应出现在摘要的顶层键中
    # 注意：根据 get_data_summary 的实现，空的 category 不会被添加到结果中
    # 我们需要确认 'features' 是否在 'processed' 下
    assert "processed" in summary
    assert "features" in summary["processed"]
    # 检查 'features' 字典是否为空，因为里面没有文件
    assert summary["processed"]["features"] == {}


def test_get_enhanced_data_manager_singleton():
    """
    测试 get_enhanced_data_manager 是否返回单例。
    """
    # 重置全局实例以确保测试隔离
    with patch("core.unified_data_manager._enhanced_data_manager", new=None):
        dm1 = get_enhanced_data_manager()
        dm2 = get_enhanced_data_manager()
        assert dm1 is dm2
