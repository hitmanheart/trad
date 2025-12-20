# 文件路径：zservices/data/gap_detector.py
# 文件名：gap_detector.py
# 功能：为文档/外部引用提供稳定入口，转发 zservices.data.core.gap_detector 中的 GapDetector 与相关函数。

from __future__ import annotations

from zservices.data.core.gap_detector import (
    GapDetector,
    build_symbol_file_path,
)

__all__ = [
    'GapDetector',
    'build_symbol_file_path',
]
