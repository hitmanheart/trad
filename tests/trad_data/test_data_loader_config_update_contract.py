"""
文件路径: tests/trad_data/test_data_loader_config_update_contract.py
文件名: test_data_loader_config_update_contract.py
主要功能/职责: 回归保护：DataLoader.update_config 必须能同步更新内部 default_source（避免伪能力/静默漂移）。
"""

from trad_data.loader.data_loader import DataLoader


def test_data_loader_update_config_updates_default_source() -> None:
    dl = DataLoader()
    dl.initialize(default_source="tushare")
    assert dl._default_source == "tushare"

    dl.update_config({"default_source": "local"})
    assert dl._default_source == "local"


def test_data_loader_update_config_accepts_legacy_source_alias() -> None:
    dl = DataLoader()
    dl.initialize(default_source="tushare")
    assert dl._default_source == "tushare"

    # legacy alias kept for migration only (canonical is default_source)
    dl.update_config({"source": "akshare"})
    assert dl._default_source == "akshare"
