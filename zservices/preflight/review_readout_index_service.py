"""
文件路径：zservices/preflight/review_readout_index_service.py
文件名：review_readout_index_service.py
文件职责：兼容旧导入面的薄 shim；实际 canonical 入口已迁移到 `readout_index_service.py`。
"""

from __future__ import annotations

from zservices.preflight.readout.index_service import *  # noqa: F403
