"""
文件路径：tests/unit/trad_data/test_data_utils_format_date.py
文件名：test_data_utils_format_date.py
文件职责：验证 trad_data.data_utils.format_date 的成功格式化与失败回退行为。
"""

from __future__ import annotations

from trad_data.data_utils import format_date, normalize_symbol_format, validate_symbol


def test_format_date_returns_formatted_date_for_valid_input() -> None:
    assert format_date("2026-06-21", input_format="%Y-%m-%d", output_format="%Y%m%d") == "20260621"


def test_format_date_returns_original_value_on_invalid_date() -> None:
    assert format_date("bad-date", input_format="%Y-%m-%d", output_format="%Y%m%d") == "bad-date"


def test_validate_symbol_accepts_current_standard_symbol_format() -> None:
    assert validate_symbol("000001.SZ") is True
    assert validate_symbol("600000.SH") is True


def test_validate_symbol_rejects_non_standard_symbol_format() -> None:
    assert validate_symbol("000001") is False
    assert validate_symbol("sh.600000") is False
    assert validate_symbol(None) is False


def test_normalize_symbol_format_removes_legacy_prefix_and_adds_suffix() -> None:
    assert normalize_symbol_format("sh.600000") == "600000.SH"
    assert normalize_symbol_format("sz.000001") == "000001.SZ"
    assert normalize_symbol_format("600000") == "600000.SH"
    assert normalize_symbol_format("000001") == "000001.SZ"


def test_normalize_symbol_format_preserves_existing_suffix() -> None:
    assert normalize_symbol_format("000001.SZ") == "000001.SZ"
    assert normalize_symbol_format("600000.sh") == "600000.SH"
