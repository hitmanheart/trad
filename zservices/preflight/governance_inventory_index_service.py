"""
文件路径：zservices/preflight/governance_inventory_index_service.py
文件名：governance_inventory_index_service.py
文件职责：兼容顶层旧 canonical 导入面；实际实现已下沉到 `preflight/governance_inventory/index_service.py`。
"""

from zservices.preflight.governance_inventory.index_service import *  # noqa: F403
