"""
UI Services Module

提供UI层的服务组件，包括数据服务、缓存管理等。
"""

# 导出主要服务
from .catalog_ui_data_service import CatalogUIDataService
from .shared_resources import get_catalog_ui_service

__all__ = [
    'CatalogUIDataService',
    'get_catalog_ui_service'
]