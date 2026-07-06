"""
文件路径：zui/services/cloud_review_operations.py
文件名：cloud_review_operations.py
文件职责：为 Web UI 页面提供云端归因 provider 配置与触发操作 facade，避免页面直接依赖 zservices.review 实现。
"""

from __future__ import annotations

from zservices.review.cloud_review_auto_service import (
    run_cloud_review_auto,
    test_cloud_review_provider_connection,
)
from zservices.review.cloud_review_provider_config_service import (
    CONFIG_PATH,
    build_cloud_review_provider_config_summary,
    create_cloud_review_provider_profile,
    delete_cloud_review_provider_profile,
    load_cloud_review_provider_config,
    save_cloud_review_provider_config,
    set_active_cloud_review_provider_profile,
)

__all__ = [
    "CONFIG_PATH",
    "build_cloud_review_provider_config_summary",
    "create_cloud_review_provider_profile",
    "delete_cloud_review_provider_profile",
    "load_cloud_review_provider_config",
    "run_cloud_review_auto",
    "save_cloud_review_provider_config",
    "set_active_cloud_review_provider_profile",
    "test_cloud_review_provider_connection",
]
