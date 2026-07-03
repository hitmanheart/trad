"""
文件路径：tests/unit/trad_data/test_data_cache_logging.py
文件名：test_data_cache_logging.py
文件职责：验证 trad_data.data_cache 在异常和统计路径使用参数化日志。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from trad_data.data_cache import DataCache


def test_data_cache_get_logs_parameterized_error(tmp_path: Path) -> None:
    cache = DataCache(cache_dir=str(tmp_path / "cache"))

    class _BrokenKV:
        def __contains__(self, key: object) -> bool:
            raise TypeError("bad kv store")

    cast(Any, cache)._kv_dict = _BrokenKV()

    with patch("trad_data.data_cache.logger.error") as mock_error:
        out = cache.get("foo", default="fallback")

    assert out == "fallback"
    assert mock_error.call_args is not None
    assert mock_error.call_args.args[0] == "Cache get operation failed for key %s: %s"
    assert mock_error.call_args.args[1] == "foo"
    assert str(mock_error.call_args.args[2]) == "bad kv store"


def test_data_cache_generate_stats_report_logs_parameterized_warning(tmp_path: Path) -> None:
    cache = DataCache(cache_dir=str(tmp_path / "cache"))
    cache._hit_count = 1
    cache._miss_count = 4
    cache._error_count = 1

    with (
        patch("trad_data.data_cache.psutil.virtual_memory") as mock_vm,
        patch("trad_data.data_cache.psutil.cpu_percent", return_value=12.0),
        patch("trad_data.data_cache.logger.warning") as mock_warning,
    ):
        mock_vm.return_value.percent = 85.0
        cache._generate_stats_report()

    assert mock_warning.call_args_list[0].args == (
        "DataCache 报警: %s",
        "缓存命中率过低: 20.00%; 内存使用率过高: 85.0%; 缓存错误率过高: 20.00%",
    )
    assert mock_warning.call_args_list[1].args[0] == "统计详情: %s"
    assert mock_warning.call_args_list[1].args[1]["total_requests"] == 5


def test_data_cache_generate_stats_report_logs_parameterized_info(tmp_path: Path) -> None:
    cache = DataCache(cache_dir=str(tmp_path / "cache"))
    cache._hit_count = 8
    cache._miss_count = 2

    with (
        patch("trad_data.data_cache.psutil.virtual_memory") as mock_vm,
        patch("trad_data.data_cache.psutil.cpu_percent", return_value=8.0),
        patch("trad_data.data_cache.logger.info") as mock_info,
    ):
        mock_vm.return_value.percent = 30.0
        cache._generate_stats_report()

    mock_info.assert_called_once_with("DataCache 统计: 命中率 %.2f%%, 总请求 %s", 80.0, 10)
