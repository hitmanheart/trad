# 文件路径：zservices/data/metadata_manager.py
# 文件名：metadata_manager.py
# 功能：为文档/外部引用提供稳定入口，转发 zservices.data.core.metadata_manager 的元数据管理器。

from __future__ import annotations

from zservices.data.core.metadata_manager import MetadataManager

__all__ = [
    'MetadataManager',
]
