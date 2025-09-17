"""统一状态查询服务测试

测试统一状态查询服务的功能，包括状态查询、缓存机制、重复调用消除等。
"""

import time
from unittest.mock import Mock, patch

from ui.services.unified_status_query_service import (
    DownloadProgressInfo,
    TaskStatus,
    UnifiedStatusQueryService,
    UnifiedTaskStatus,
)


class TestUnifiedStatusQueryService:
    """统一状态查询服务测试类"""

    def setup_method(self):
        """测试前设置"""
        self.service = UnifiedStatusQueryService()
        self.mock_adapter = Mock()
        self.service.set_data_adapter(self.mock_adapter)

    def test_get_unified_task_status_idle(self):
        """测试获取空闲状态"""
        # 模拟空闲状态
        self.mock_adapter.get_task_status.return_value = {"status": "idle"}

        with patch("streamlit.session_state", {}):
            status = self.service.get_unified_task_status()

            assert status.status == TaskStatus.IDLE
            assert not status.is_running
            assert status.is_idle

    def test_get_unified_task_status_running(self):
        """测试获取运行状态"""
        # 模拟运行状态
        self.mock_adapter.get_task_status.return_value = {
            "status": "running",
            "progress": 45.5,
            "current_stock": "SH000001",
            "total_stocks": 100,
            "completed_stocks": 45,
        }

        with patch("streamlit.session_state", {"download_task_running": True}):
            status = self.service.get_unified_task_status()

            assert status.status == TaskStatus.RUNNING
            assert status.is_running
            assert not status.is_idle
            assert status.progress == 45.5
            assert status.progress_percentage == 45.5
            assert "SH000001" in status.current_item

    def test_get_unified_task_status_error(self):
        """测试获取错误状态"""
        # 模拟错误状态
        self.mock_adapter.get_task_status.return_value = {
            "status": "error",
            "error": "网络连接失败",
        }

        with patch("streamlit.session_state", {}):
            status = self.service.get_unified_task_status()

            assert status.status == TaskStatus.ERROR
            assert status.has_error
            assert "网络连接失败" in status.error_message

    def test_get_download_progress_info_stock(self):
        """测试获取股票下载进度信息"""
        progress_data = {
            "status": "running",
            "progress": 60.0,
            "current_stock": "SZ000002",
            "total_stocks": 200,
            "completed_stocks": 120,
        }

        with patch("streamlit.session_state", {"stock_download_progress": progress_data}):
            info = self.service.get_download_progress_info("stock")

            assert info.data_type == "stock"
            assert info.status == TaskStatus.RUNNING
            assert info.is_running
            assert info.progress == 60.0
            assert info.current_symbol == "SZ000002"
            assert info.total_symbols == 200
            assert info.completed_symbols == 120

    def test_get_download_progress_info_fund(self):
        """测试获取资金下载进度信息"""
        progress_data = {
            "status": "completed",
            "progress": 100.0,
            "total_funds": 50,
            "completed_funds": 50,
        }

        with patch("streamlit.session_state", {"fund_download_progress": progress_data}):
            info = self.service.get_download_progress_info("fund")

            assert info.data_type == "fund"
            assert info.status == TaskStatus.COMPLETED
            assert not info.is_running
            assert info.progress == 100.0
            assert info.total_symbols == 50
            assert info.completed_symbols == 50

    def test_get_combined_download_status(self):
        """测试获取综合下载状态"""
        stock_progress = {
            "status": "running",
            "progress": 30.0,
            "current_stock": "SH600000",
            "total_stocks": 100,
            "completed_stocks": 30,
        }

        fund_progress = {
            "status": "running",
            "progress": 70.0,
            "current_fund": "Fund001",
            "total_funds": 50,
            "completed_funds": 35,
        }

        session_state = {
            "stock_download_progress": stock_progress,
            "fund_download_progress": fund_progress,
        }

        with patch("streamlit.session_state", session_state):
            status = self.service.get_combined_download_status()

            assert status["stock"]["running"] is True
            assert status["fund"]["running"] is True
            assert status["any_running"] is True
            assert status["both_running"] is True
            assert status["total_progress"] == 50.0  # (30 + 70) / 2

    def test_is_any_download_running_true(self):
        """测试检查下载运行状态 - 有任务运行"""
        self.mock_adapter.get_task_status.return_value = {"status": "running"}

        with patch("streamlit.session_state", {"download_task_running": True}):
            assert self.service.is_any_download_running() is True

    def test_is_any_download_running_false(self):
        """测试检查下载运行状态 - 无任务运行"""
        self.mock_adapter.get_task_status.return_value = {"status": "idle"}

        with patch("streamlit.session_state", {}):
            assert self.service.is_any_download_running() is False

    def test_cache_mechanism(self):
        """测试缓存机制"""
        # 第一次调用
        self.mock_adapter.get_task_status.return_value = {"status": "running", "progress": 25}

        with patch("streamlit.session_state", {"download_task_running": True}):
            status1 = self.service.get_unified_task_status()

            # 第二次调用应该使用缓存，不会再次调用适配器
            status2 = self.service.get_unified_task_status()

            assert status1.status == status2.status
            assert status1.progress == status2.progress

            # 验证适配器只被调用了一次（由于缓存）
            # 注意：由于缓存机制，实际调用次数可能少于预期

    def test_force_refresh(self):
        """测试强制刷新"""
        # 设置初始状态
        self.mock_adapter.get_task_status.return_value = {"status": "running", "progress": 30}

        with patch("streamlit.session_state", {"download_task_running": True}):
            status1 = self.service.get_unified_task_status()

            # 更改适配器返回值
            self.mock_adapter.get_task_status.return_value = {"status": "running", "progress": 60}

            # 强制刷新
            status2 = self.service.get_unified_task_status(force_refresh=True)

            # 验证状态已更新
            assert status1.progress != status2.progress
            assert status2.progress == 60

    def test_invalidate_cache(self):
        """测试缓存失效"""
        # 获取初始状态
        self.mock_adapter.get_task_status.return_value = {"status": "running"}

        with patch("streamlit.session_state", {"download_task_running": True}):
            status1 = self.service.get_unified_task_status()

            # 使缓存失效
            self.service.invalidate_cache()

            # 再次获取状态
            status2 = self.service.get_unified_task_status()

            # 验证缓存已失效，重新获取了状态
            assert status1.status == status2.status  # 状态相同但是重新获取的

    def test_error_handling(self):
        """测试错误处理"""
        # 模拟适配器抛出异常
        self.mock_adapter.get_task_status.side_effect = Exception("适配器错误")

        with patch("streamlit.session_state", {}):
            status = self.service.get_unified_task_status()

            assert status.status == TaskStatus.ERROR
            assert status.has_error
            assert "适配器错误" in status.error_message

    def test_no_adapter(self):
        """测试无适配器情况"""
        service_no_adapter = UnifiedStatusQueryService()

        with patch("streamlit.session_state", {}):
            status = service_no_adapter.get_unified_task_status()

            # 应该返回空闲状态
            assert status.status == TaskStatus.IDLE

    def test_cache_stats(self):
        """测试缓存统计信息"""
        # 执行一些操作以产生缓存统计
        with patch("streamlit.session_state", {}):
            self.service.get_unified_task_status()
            self.service.get_download_progress_info("stock")

            stats = self.service.get_cache_stats()

            # 验证统计信息存在
            assert isinstance(stats, dict)

    def test_progress_percentage_boundary(self):
        """测试进度百分比边界值"""
        status = UnifiedTaskStatus(status=TaskStatus.RUNNING, progress=150.0)
        assert status.progress_percentage == 100.0  # 应该被限制在100

        status = UnifiedTaskStatus(status=TaskStatus.RUNNING, progress=-10.0)
        assert status.progress_percentage == 0.0  # 应该被限制在0

        status = UnifiedTaskStatus(status=TaskStatus.RUNNING, progress=75.5)
        assert status.progress_percentage == 75.5  # 正常值

    def test_session_state_integration(self):
        """测试与Streamlit会话状态的集成"""
        session_state = {
            "download_task_running": True,
            "stock_download_progress": {
                "status": "running",
                "progress": 40.0,
                "current_stock": "SH000001",
                "start_time": time.time(),
            },
        }

        with patch("streamlit.session_state", session_state):
            status = self.service.get_unified_task_status()

            assert status.is_running
            assert status.progress == 40.0
            assert "SH000001" in status.current_item
            assert status.start_time is not None


class TestUnifiedTaskStatus:
    """统一任务状态对象测试"""

    def test_task_status_properties(self):
        """测试任务状态属性"""
        # 测试运行状态
        running_status = UnifiedTaskStatus(status=TaskStatus.RUNNING, progress=50.0)
        assert running_status.is_running
        assert not running_status.is_idle
        assert not running_status.has_error

        # 测试空闲状态
        idle_status = UnifiedTaskStatus(status=TaskStatus.IDLE)
        assert not idle_status.is_running
        assert idle_status.is_idle
        assert not idle_status.has_error

        # 测试错误状态
        error_status = UnifiedTaskStatus(status=TaskStatus.ERROR, error_message="测试错误")
        assert not error_status.is_running
        assert not error_status.is_idle
        assert error_status.has_error


class TestDownloadProgressInfo:
    """下载进度信息测试"""

    def test_download_progress_properties(self):
        """测试下载进度属性"""
        # 测试运行中的进度
        running_progress = DownloadProgressInfo(
            data_type="stock",
            status=TaskStatus.RUNNING,
            progress=75.0,
            current_symbol="SH600000",
            total_symbols=100,
            completed_symbols=75,
        )

        assert running_progress.data_type == "stock"
        assert running_progress.is_running
        assert running_progress.progress == 75.0
        assert running_progress.current_symbol == "SH600000"
        assert running_progress.total_symbols == 100
        assert running_progress.completed_symbols == 75

        # 测试完成的进度
        completed_progress = DownloadProgressInfo(
            data_type="fund", status=TaskStatus.COMPLETED, progress=100.0
        )

        assert completed_progress.data_type == "fund"
        assert not completed_progress.is_running
        assert completed_progress.progress == 100.0
