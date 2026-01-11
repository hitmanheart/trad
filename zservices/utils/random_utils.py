"""
文件路径：zservices/utils/random_utils.py
文件名：random_utils.py
主要职责：迁移期 shim——统一随机工具的唯一实现来源为 zcore.utils.random_utils，并保持旧导入面可用。

注意：此文件不应包含新的业务规则；仅做薄委托/重导出。
"""

from __future__ import annotations

from zcore.utils.random_utils import generate_random_id, generate_random_string, set_global_seed

__all__ = ["generate_random_id", "generate_random_string", "set_global_seed"]
