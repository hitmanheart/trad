#!/usr/bin/env python3
"""
UI混入类包

提供可复用的UI功能混入类，避免代码重复。
"""

from .download_mixin import DownloadMixin, DownloadValidationResult

__all__ = [
    "DownloadMixin",
    "DownloadValidationResult",
]