"""
适配器模�?
提供各种格式转换和兼容性适配�?"""

from .coverage_format_adapter import CoverageFormatAdapter, get_coverage_format_adapter
from .coverage_format_service_adapter import CoverageFormatAdapter as CoverageFormatServiceAdapter

__all__ = ["CoverageFormatAdapter", "get_coverage_format_adapter", "CoverageFormatServiceAdapter"]
