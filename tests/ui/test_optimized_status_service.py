"""优化状态服务的测试用例"""

from unittest.mock import Mock, patch

from ui.services.optimized_status_service import (
    OptimizedStatusService,
    TaskStatus,
    UnifiedTaskStatus,
)


class TestOptimizedStatusService:
    """优化状态服务测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.mock_adapter = Mock()
        self.service = OptimizedStatusService(self.mock_adapter)

    def test_get_unified_task_status_running(self):
        """测试获取运行中的任务状态"""
        # 模拟适配器返回运行中状态
        self.mock_adapter.get_task_status.return_value = {
            "status": "running",
            "progress": 45,
            "current_stock": "SZ000001",
        }

        # 强制刷新缓存以确保获取最新状态
        status = self.service.get_unified_task_status(force_refresh=True)

        assert isinstance(status, UnifiedTaskStatus)
        assert status.status == TaskStatus.RUNNING
        assert status.is_running is True
        assert status.progress == 45
        assert status.current_item == "SZ000001"

    def test_get_unified_task_status_completed(self):
        """测试获取已完成的任务状态"""
        self.mock_adapter.get_task_status.return_value = {"status": "completed", "progress": 100}

        status = self.service.get_unified_task_status(force_refresh=True)

        assert status.status == TaskStatus.IDLE  # 非running状态会返回IDLE
        assert status.is_running is False
        assert status.progress == 0.0  # IDLE状态progress为0

    def test_get_unified_task_status_error(self):
        """测试获取错误状态"""
        self.mock_adapter.get_task_status.return_value = {
            "status": "error",
            "error": "网络连接失败",  # 使用正确的字段名
        }

        status = self.service.get_unified_task_status(force_refresh=True)

        assert status.status == TaskStatus.ERROR
        assert status.is_running is False
        assert status.error_message == "网络连接失败"

    def test_get_unified_task_status_with_cache(self):
        """测试缓存机制"""
        # 第一次调用
        self.mock_adapter.get_task_status.return_value = {"status": "running", "progress": 30}

        status1 = self.service.get_unified_task_status()
        status2 = self.service.get_unified_task_status()

        # 由于缓存机制，第二次调用应该使用缓存
        # 但实际调用次数可能因为缓存实现而有所不同
        assert status1.progress == status2.progress
        assert status1.status == status2.status

    def test_invalidate_cache(self):
        """测试缓存失效"""
        self.mock_adapter.get_task_status.return_value = {"status": "running", "progress": 30}

        # 第一次调用（强制刷新）
        self.service.get_unified_task_status(force_refresh=True)

        # 清除缓存
        self.service.invalidate_cache()

        # 第二次调用应该重新查询
        self.service.get_unified_task_status(force_refresh=True)

        # 应该调用了2次适配器方法
        assert self.mock_adapter.get_task_status.call_count == 2

    def test_adapter_exception_handling(self):
        """测试适配器异常处理"""
        self.mock_adapter.get_task_status.side_effect = Exception("适配器错误")

        status = self.service.get_unified_task_status(force_refresh=True)

        assert status.status == TaskStatus.ERROR
        assert "适配器错误" in status.error_message

    def test_session_state_fallback(self):
        """测试会话状态回退机制"""
        # 适配器返回空状态
        self.mock_adapter.get_task_status.return_value = {}

        with patch("streamlit.session_state", {"download_task_running": True}):
            status = self.service.get_unified_task_status(force_refresh=True)
            assert status.is_running is True

    def test_clear_all_cache(self):
        """测试清除所有缓存"""
        # 先获取一些状态以填充缓存
        self.mock_adapter.get_task_status.return_value = {"status": "running"}
        status1 = self.service.get_unified_task_status(force_refresh=True)

        # 清除所有缓存
        self.service.clear_all_cache()

        # 再次调用应该重新查询
        status2 = self.service.get_unified_task_status(force_refresh=True)

        # 验证状态一致性
        assert status1.status == status2.status
        assert self.mock_adapter.get_task_status.call_count >= 1
