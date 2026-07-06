"""
文件路径：tests/zservices/visualization/test_visualization_service.py
文件名：test_visualization_service.py
文件职责：为 zservices visualization service 保留轻量入口契约测试，避免空测试文件回流。
"""

from __future__ import annotations

from zservices.visualization.visualization_service import VisualizationService


def test_visualization_service_default_status_contract() -> None:
    service = VisualizationService()

    status = service.get_service_status()

    assert status["service_name"] == "visualization_service"
    assert status["is_initialized"] is True
    assert "cache_enabled" in status
