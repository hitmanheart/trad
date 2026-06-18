"""
文件路径：zservices/trading/candidate_generation_config_registry.py
文件名：candidate_generation_config_registry.py
文件职责：兼容顶层旧导入面；实际实现已下沉到 `trading/candidate_generation_config/index_service.py`。
"""

from zservices.trading.candidate_generation_config.index_service import *  # noqa: F403
