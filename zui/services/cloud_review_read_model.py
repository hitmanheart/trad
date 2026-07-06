"""
文件路径：zui/services/cloud_review_read_model.py
文件名：cloud_review_read_model.py
文件职责：为 Web UI 页面提供云端复盘场景的只读展示读模型入口，避免页面直接依赖 preflight readout 服务。
"""

from __future__ import annotations

from zservices.preflight.readout.index_service import (
    describe_cloud_review_scene,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)

__all__ = [
    "describe_cloud_review_scene",
    "get_cloud_review_scene_catalog",
    "humanize_cloud_review_scene",
    "resolve_cloud_review_producer_task_type",
]
