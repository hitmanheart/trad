"""
文件路径：zinfra/web_performance/contracts/i_cache_manager.py
文件名：i_cache_manager.py
主要功能/职责：迁移期薄 façade（仅 re-export），用于兼容旧 import 路径。

背景：
- ICacheManager 契约 SSOT 已收敛到 `share/interfaces/i_cache_manager.py`；
- 但仍可能存在历史 import（例如运行中 Streamlit 热重载残留、旧调用链/测试路径）。

约束：
- 仅允许 thin re-export；不得引入新业务规则；
- 后续清零窗口：当全库无引用且线上无报错后，可安全删除本文件。
"""

from __future__ import annotations

from share.interfaces.i_cache_manager import CacheStats, ICacheManager

__all__ = ["CacheStats", "ICacheManager"]
