#!/usr/bin/env python3
"""
DownloadMixin单元测试

测试下载功能混入类的各项功能。
"""

import unittest
from unittest.mock import MagicMock, patch

from ui.mixins import DownloadMixin


class TestDownloadMixin(unittest.TestCase):
    """DownloadMixin测试类"""

    def setUp(self):
        """测试前准备"""
        self.mixin = DownloadMixin()

    def test_validate_download_adapter_success(self):
        """测试适配器校验成功情况"""
        # 设置有效的适配器
        self.mixin.data_adapter = MagicMock()
        
        result = self.mixin._validate_download_adapter()
        
        self.assertTrue(result.success)
        self.assertTrue(result.can_proceed)
        self.assertEqual(result.message, "适配器校验通过")

    def test_validate_download_adapter_no_adapter(self):
        """测试适配器不存在的情况"""
        # 不设置适配器
        result = self.mixin._validate_download_adapter()
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "数据下载适配器未初始化")

    def test_validate_download_adapter_none_adapter(self):
        """测试适配器为None的情况"""
        # 设置适配器为None
        self.mixin.data_adapter = None
        
        result = self.mixin._validate_download_adapter()
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "数据下载适配器未初始化")

    def test_validate_download_adapter_exception(self):
        """测试适配器校验异常情况"""
        # 模拟异常
        with patch.object(self.mixin, 'logger') as mock_logger:
            # 设置一个会引发异常的属性访问
            with patch('builtins.hasattr', side_effect=Exception("测试异常")):
                result = self.mixin._validate_download_adapter()
                
                self.assertFalse(result.success)
                self.assertFalse(result.can_proceed)
                self.assertIn("适配器校验异常", result.message)
                mock_logger.error.assert_called_once()

    def test_is_any_download_running_true(self):
        """测试任务运行状态检查 - 有任务运行"""
        with patch(
            'ui.services.unified_status_query_service.unified_status_service'
        ) as mock_service:
            mock_service.is_any_download_running.return_value = True
            
            result = self.mixin._is_any_download_running()
            
            self.assertTrue(result)
            mock_service.is_any_download_running.assert_called_once()

    def test_is_any_download_running_false(self):
        """测试任务运行状态检查 - 无任务运行"""
        with patch(
            'ui.services.unified_status_query_service.unified_status_service'
        ) as mock_service:
            mock_service.is_any_download_running.return_value = False
            
            result = self.mixin._is_any_download_running()
            
            self.assertFalse(result)
            mock_service.is_any_download_running.assert_called_once()

    def test_is_any_download_running_exception(self):
        """测试任务运行状态检查 - 异常情况"""
        with patch(
            'ui.services.unified_status_query_service.unified_status_service'
        ) as mock_service:
            mock_service.is_any_download_running.side_effect = Exception("服务异常")
            
            result = self.mixin._is_any_download_running()
            
            self.assertFalse(result)
            mock_service.is_any_download_running.assert_called_once()

    def test_refresh_download_caches_success(self):
        """测试缓存刷新成功"""
        with patch(
            'services.unified_data_status_service.unified_data_status_service'
        ) as mock_data_service:
            with patch(
                'ui.services.unified_status_query_service.unified_status_service'
            ) as mock_query_service:
                mock_data_service.clear_cache.return_value = None
                mock_query_service.invalidate_cache.return_value = None
                
                result = self.mixin._refresh_download_caches()
                
                self.assertEqual(result['success_count'], 2)
                self.assertEqual(result['error_count'], 0)
                self.assertEqual(result['errors'], [])
                mock_data_service.clear_cache.assert_called_once()
                mock_query_service.invalidate_cache.assert_called_once()

    def test_refresh_download_caches_partial_failure(self):
        """测试缓存刷新部分失败"""
        with patch(
            'services.unified_data_status_service.unified_data_status_service'
        ) as mock_data_service:
            with patch(
                'ui.services.unified_status_query_service.unified_status_service'
            ) as mock_query_service:
                mock_data_service.clear_cache.side_effect = Exception("数据服务异常")
                mock_query_service.invalidate_cache.return_value = None
                
                result = self.mixin._refresh_download_caches()
                
                self.assertEqual(result['success_count'], 1)
                self.assertEqual(result['error_count'], 1)
                self.assertEqual(len(result['errors']), 1)
                self.assertIn("数据服务异常", result['errors'][0])
                mock_data_service.clear_cache.assert_called_once()
                mock_query_service.invalidate_cache.assert_called_once()

    def test_prepare_download_success(self):
        """测试下载准备成功情况"""
        # 设置有效的适配器
        self.mixin.data_adapter = MagicMock()
        
        with patch.object(self.mixin, '_is_any_download_running', return_value=False):
            result = self.mixin._prepare_download("测试下载")
            
            self.assertTrue(result.success)
            self.assertTrue(result.can_proceed)
            self.assertEqual(result.message, "测试下载准备就绪")

    def test_prepare_download_adapter_failure(self):
        """测试下载准备适配器校验失败情况"""
        # 不设置适配器
        result = self.mixin._prepare_download("测试下载")
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)

    def test_prepare_download_task_running(self):
        """测试下载准备时有任务运行情况"""
        # 设置有效的适配器
        self.mixin.data_adapter = MagicMock()
        
        with patch.object(self.mixin, '_is_any_download_running', return_value=True):
            result = self.mixin._prepare_download("测试下载")
            
            self.assertFalse(result.success)
            self.assertFalse(result.can_proceed)
            self.assertIn("已有测试下载任务正在运行", result.message)


if __name__ == '__main__':
    unittest.main()