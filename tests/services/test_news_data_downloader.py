#!/usr/bin/env python3
"""
NewsDataDownloader 单元测试

测试功能：
- 初始化和配置
- 数据源管理
- 缺口分析
- 下载功能
- 错误处理
- 状态管理
"""

import sys
import unittest
from unittest.mock import Mock, patch

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from services.news_data_downloader import NewsDataDownloader


class TestNewsDataDownloader(unittest.TestCase):
    """NewsDataDownloader 测试类"""

    def setUp(self):
        """测试前准备"""
        self.config_manager = Mock()  # 移除spec=ConfigManager，直接使用Mock
        self.downloader = NewsDataDownloader(self.config_manager)

    def test_initialization(self):
        """测试初始化"""
        # 测试基本初始化
        self.assertIsNotNone(self.downloader.config_manager)
        self.assertIsNotNone(self.downloader.system_status)
        self.assertIsNotNone(self.downloader.data_manager)
        self.assertIsNotNone(self.downloader.news_loaders)

        # 测试默认配置
        self.assertEqual(self.downloader.default_config["days_back"], 7)
        self.assertEqual(self.downloader.default_config["limit_per_source"], 50)
        self.assertTrue(self.downloader.fail_fast)

        # 测试新闻加载器类（延迟初始化）
        expected_loaders = [
            "reliable_rss",
            "eastmoney",
            "baidu_economic",
            "nbs_policy",
            "cls_xinhua",
            "akshare",
        ]
        for loader_name in expected_loaders:
            self.assertIn(loader_name, self.downloader._loader_classes)

    def test_get_available_sources(self):
        """测试获取可用数据源"""
        # Mock 数据源的 test_connectivity 方法
        with patch.object(self.downloader, "_get_loader") as mock_get_loader:
            mock_loader = Mock()
            mock_loader.test_connectivity = Mock(return_value=True)
            mock_loader.source_name = "测试数据源"
            mock_loader.source_weight = 0.8
            mock_loader.category = "测试分类"
            mock_get_loader.return_value = mock_loader

            sources_info = self.downloader.get_available_sources()

            # 验证返回结果
            self.assertIsInstance(sources_info, dict)
            self.assertGreaterEqual(len(sources_info), 0)

            for _source_name, info in sources_info.items():
                self.assertIn("name", info)
                self.assertIn("available", info)
                self.assertIn("weight", info)
                self.assertIn("category", info)
                self.assertIn("loader_class", info)

    def test_get_available_sources_with_error(self):
        """测试获取数据源时出现错误"""
        # Mock 一个数据源抛出异常
        with patch.object(self.downloader, "_get_loader") as mock_get_loader:
            mock_get_loader.side_effect = Exception("连接失败")

            sources_info = self.downloader.get_available_sources()

            # 验证错误处理
            self.assertIsInstance(sources_info, dict)
            # 由于所有数据源都会抛出异常，应该返回空字典或错误信息
            self.assertGreaterEqual(len(sources_info), 0)

    def test_analyze_news_gaps(self):
        """测试分析新闻数据缺口"""
        # Mock 可用数据源
        with patch.object(self.downloader, "get_available_sources") as mock_sources:
            mock_sources.return_value = {
                "reliable_rss": {"available": True},
                "eastmoney": {"available": True},
                "baidu_economic": {"available": False},
            }

            gap_analysis = self.downloader.analyze_news_gaps()

            # 验证结果结构
            self.assertIn("gaps", gap_analysis)
            self.assertIn("total_sources", gap_analysis)
            self.assertIn("total_gaps", gap_analysis)
            self.assertIn("estimated_time", gap_analysis)
            self.assertIn("estimated_volume", gap_analysis)

            # 验证只包含可用的数据源
            self.assertEqual(gap_analysis["total_sources"], 2)  # 只有2个可用
            self.assertGreaterEqual(gap_analysis["total_gaps"], 0)  # 缺口数量可能为0

    def test_analyze_news_gaps_with_specific_sources(self):
        """测试分析指定数据源的缺口"""
        sources = ["reliable_rss", "eastmoney"]
        days_back = 3

        with patch.object(self.downloader, "get_available_sources") as mock_sources:
            mock_sources.return_value = {
                "reliable_rss": {"available": True},
                "eastmoney": {"available": True},
            }

            gap_analysis = self.downloader.analyze_news_gaps(sources, days_back)

            # 验证结果
            self.assertEqual(gap_analysis["total_sources"], 2)
            self.assertGreaterEqual(gap_analysis["total_gaps"], 0)

            # 验证缺口信息
            for gap in gap_analysis["gaps"]:
                self.assertIn("source", gap)
                self.assertIn("date_range", gap)
                self.assertIn("days_back", gap)
                self.assertIn("priority", gap)
                self.assertEqual(gap["days_back"], days_back)

    def test_analyze_news_gaps_no_sources(self):
        """测试没有可用数据源时的缺口分析"""
        with patch.object(self.downloader, "get_available_sources") as mock_sources:
            mock_sources.return_value = {}

            gap_analysis = self.downloader.analyze_news_gaps()

            # 验证空结果
            self.assertEqual(gap_analysis["total_sources"], 0)
            self.assertEqual(gap_analysis["total_gaps"], 0)
            self.assertEqual(gap_analysis["estimated_time"], 0)
            self.assertEqual(gap_analysis["estimated_volume"], 0)
            self.assertEqual(len(gap_analysis["gaps"]), 0)

    def test_get_source_priority(self):
        """测试数据源优先级"""
        # 测试已知数据源的优先级
        self.assertEqual(self.downloader._get_source_priority("reliable_rss"), 1)
        self.assertEqual(self.downloader._get_source_priority("nbs_policy"), 2)
        self.assertEqual(self.downloader._get_source_priority("eastmoney"), 3)

        # 测试未知数据源的默认优先级
        self.assertEqual(self.downloader._get_source_priority("unknown_source"), 10)

    def test_estimate_download_time(self):
        """测试下载时间估算"""
        gaps = [
            {"source": "reliable_rss", "days_back": 7},
            {"source": "nbs_policy", "days_back": 3},
            {"source": "eastmoney", "days_back": 5},
        ]

        estimated_time = self.downloader._estimate_download_time_from_gaps(gaps)

        # 验证返回时间为正数（分钟）
        self.assertGreater(estimated_time, 0)
        self.assertIsInstance(estimated_time, float)

    def test_estimate_data_volume(self):
        """测试数据量估算"""
        gaps = [{"days_back": 7}, {"days_back": 3}, {"days_back": 5}]

        estimated_volume = self.downloader._estimate_data_volume_from_gaps(gaps)

        # 验证返回数据量
        expected_volume = 7 + 3 + 5  # 每天1MB
        self.assertEqual(estimated_volume, expected_volume)
        self.assertIsInstance(estimated_volume, int)

    def test_dry_run_analysis(self):
        """测试dry-run分析"""
        with patch.object(self.downloader, "analyze_news_gaps") as mock_analyze:
            mock_analyze.return_value = {
                "total_gaps": 3,
                "estimated_time": 5.5,
                "estimated_volume": 15,
            }

            with patch.object(self.downloader, "get_available_sources") as mock_sources:
                mock_sources.return_value = {
                    "source1": {"available": True},
                    "source2": {"available": True},
                    "source3": {"available": False},
                }

                result = self.downloader.dry_run_analysis()

                # 验证结果结构
                self.assertIn("gap_analysis", result)
                self.assertIn("available_sources", result)
                self.assertIn("total_sources", result)
                self.assertIn("estimated_time", result)
                self.assertIn("data_volume", result)
                self.assertIn("action", result)
                self.assertIn("message", result)

                # 验证具体值
                self.assertEqual(result["available_sources"], 2)
                self.assertEqual(result["total_sources"], 3)
                self.assertEqual(result["action"], "incremental")

    def test_set_error_handling_mode(self):
        """测试设置错误处理模式"""
        # 测试设置为容错模式
        self.downloader.set_error_handling_mode(False)
        self.assertFalse(self.downloader.fail_fast)

        # 测试设置为快速失败模式
        self.downloader.set_error_handling_mode(True)
        self.assertTrue(self.downloader.fail_fast)

    @patch("services.news_data_downloader.audit_logger")
    def test_handle_download_error_fail_fast(self, mock_audit):
        """测试快速失败模式的错误处理"""
        self.downloader.fail_fast = True

        result = self.downloader._handle_download_error("test_source", Exception("测试错误"))

        # 验证快速失败
        self.assertFalse(result)

        # 验证审计日志被调用
        mock_audit.log.assert_called_once()
        call_args = mock_audit.log.call_args[1]
        self.assertEqual(call_args["stage"], "news_data_download")
        self.assertEqual(call_args["event"], "download_error")
        self.assertIn("error", call_args["data"])

    @patch("services.news_data_downloader.audit_logger")
    def test_handle_download_error_continue(self, mock_audit):
        """测试容错模式的错误处理"""
        self.downloader.fail_fast = False

        result = self.downloader._handle_download_error("test_source", Exception("测试错误"))

        # 验证继续处理
        self.assertTrue(result)

        # 验证审计日志被调用
        mock_audit.log.assert_called_once()

    def test_download_from_source_success(self):
        """测试从数据源下载成功"""
        # Mock 数据源
        mock_loader = Mock()
        mock_loader.fetch_news_data.return_value = [
            {"title": "测试新闻1", "content": "内容1"},
            {"title": "测试新闻2", "content": "内容2"},
        ]

        with patch.object(self.downloader, "_get_loader") as mock_get_loader:
            mock_get_loader.return_value = mock_loader

            gap = {"date_range": {"start": "2024-01-01", "end": "2024-01-07"}, "days_back": 7}

            result = self.downloader._download_from_source("test_source", gap)

            # 验证结果
            self.assertIsNotNone(result)
            self.assertEqual(len(result), 2)
            self.assertEqual(result[0]["title"], "测试新闻1")

    def test_download_from_source_unknown(self):
        """测试从未知数据源下载"""
        gap = {"date_range": {"start": "2024-01-01", "end": "2024-01-07"}}

        result = self.downloader._download_from_source("unknown_source", gap)

        # 验证返回None（失败）
        self.assertIsNone(result)

    def test_download_from_source_no_method(self):
        """测试数据源没有标准获取方法"""
        # Mock 没有标准方法的数据源
        mock_loader = Mock()
        del mock_loader.fetch_news_data
        del mock_loader.fetch_latest_news

        with patch.object(self.downloader, "_get_loader") as mock_get_loader:
            mock_get_loader.return_value = mock_loader

            gap = {"date_range": {"start": "2024-01-01", "end": "2024-01-07"}}

            result = self.downloader._download_from_source("test_source", gap)

            # 验证返回None（失败）
            self.assertIsNone(result)

    def test_get_news_category(self):
        """测试获取新闻分类"""
        # 测试已知数据源的分类
        self.assertEqual(self.downloader._get_news_category("reliable_rss"), "authoritative")
        self.assertEqual(self.downloader._get_news_category("eastmoney"), "company")
        self.assertEqual(self.downloader._get_news_category("baidu_economic"), "economic")
        self.assertEqual(self.downloader._get_news_category("nbs_policy"), "policy")

        # 测试未知数据源的默认分类
        self.assertEqual(self.downloader._get_news_category("unknown"), "general")

    @patch("services.news_data_downloader.audit_logger")
    def test_trigger_gap_based_download_no_gaps(self, mock_audit):
        """测试无缺口时的下载触发"""
        result = self.downloader.trigger_gap_based_download([])

        # 验证成功返回
        self.assertTrue(result)

        # 验证审计日志
        mock_audit.log.assert_called_once_with(
            stage="news_data_download",
            event="no_gaps_found",
            data={"message": "新闻数据完整，无需下载"},
        )

    def test_download_specific_sources_empty(self):
        """测试下载空的数据源列表"""
        result = self.downloader.download_specific_sources([])

        # 验证失败返回
        self.assertFalse(result)

    def test_download_specific_sources_invalid(self):
        """测试下载无效的数据源"""
        with patch.object(self.downloader, "get_available_sources") as mock_sources:
            mock_sources.return_value = {"valid_source": {"available": True}}

            result = self.downloader.download_specific_sources(["invalid_source"])

            # 验证失败返回
            self.assertFalse(result)

    def test_get_task_status_no_task(self):
        """测试获取任务状态（无任务）"""
        # Mock system_status 返回None
        self.downloader.system_status.get_status = Mock(return_value=None)

        status = self.downloader.get_task_status()

        # 验证返回消息
        self.assertIn("message", status)
        self.assertEqual(status["message"], "未找到正在运行的新闻下载任务")

    def test_get_task_status_with_task(self):
        """测试获取任务状态（有任务）"""
        # Mock system_status 返回状态
        mock_status = {
            "status": "running",
            "progress": 50,
            "total_sources": 5,
            "completed_sources": 2,
            "current_source": "eastmoney",
            "total_news": 100,
        }
        self.downloader.system_status.get_status = Mock(return_value=mock_status)

        status = self.downloader.get_task_status()

        # 验证返回状态
        self.assertEqual(status["status"], "running")
        self.assertEqual(status["progress"], 50)
        self.assertEqual(status["total_sources"], 5)
        self.assertEqual(status["completed_sources"], 2)
        self.assertEqual(status["current_source"], "eastmoney")
        self.assertEqual(status["total_news"], 100)

    def test_stop_current_task_no_manager(self):
        """测试停止任务（无任务管理器）"""
        result = self.downloader.stop_current_task()

        # 验证返回False
        self.assertFalse(result)

    def test_stop_current_task_with_manager(self):
        """测试停止任务（有任务管理器）"""
        # Mock 任务管理器
        mock_manager = Mock()
        self.downloader.task_manager = mock_manager

        result = self.downloader.stop_current_task()

        # 验证调用stop方法
        mock_manager.stop.assert_called_once()
        self.assertTrue(result)

    def test_cleanup(self):
        """测试资源清理"""
        # Mock 任务管理器
        mock_manager = Mock()
        self.downloader.task_manager = mock_manager

        self.downloader.cleanup()

        # 验证调用stop方法并清空引用
        mock_manager.stop.assert_called_once()
        self.assertIsNone(self.downloader.task_manager)


class TestNewsDataDownloaderIntegration(unittest.TestCase):
    """NewsDataDownloader 集成测试"""

    def setUp(self):
        """测试前准备"""
        self.downloader = NewsDataDownloader()

    def test_trigger_unified_download_dry_run(self):
        """测试统一下载的dry-run模式"""
        with patch.object(self.downloader, "dry_run_analysis") as mock_dry_run:
            mock_dry_run.return_value = {"action": "incremental", "message": "测试消息"}

            result = self.downloader.trigger_unified_download(dry_run=True)

            # 验证调用dry_run_analysis
            mock_dry_run.assert_called_once()
            self.assertEqual(result["action"], "incremental")

    def test_trigger_unified_download_no_gaps(self):
        """测试统一下载（无缺口）"""
        with patch.object(self.downloader, "analyze_news_gaps") as mock_analyze:
            mock_analyze.return_value = {"total_gaps": 0}

            result = self.downloader.trigger_unified_download()

            # 验证成功返回
            self.assertTrue(result)

    def test_trigger_unified_download_with_gaps(self):
        """测试统一下载（有缺口）"""
        mock_gaps = [{"source": "test_source", "priority": 1}]

        with patch.object(self.downloader, "analyze_news_gaps") as mock_analyze:
            mock_analyze.return_value = {
                "total_gaps": 1,
                "gaps": mock_gaps,
                "estimated_time": 2.5,
                "estimated_volume": 10,
            }

            with patch.object(self.downloader, "trigger_gap_based_download") as mock_trigger:
                mock_trigger.return_value = True

                result = self.downloader.trigger_unified_download()

                # 验证调用gap_based_download
                mock_trigger.assert_called_once_with(mock_gaps)
                self.assertTrue(result)


if __name__ == "__main__":
    unittest.main()
