"""适配器模块
提供各种格式转换和兼容性适配功能"""

from .coverage_format_adapter import CoverageFormatAdapter, get_coverage_format_adapter

__all__ = ["CoverageFormatAdapter", "get_coverage_format_adapter"]
