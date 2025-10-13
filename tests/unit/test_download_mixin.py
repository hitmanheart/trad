#!/usr/bin/env python3
"""
DownloadMixin单元测试

测试下载功能混入类的各项功能�?
"""

import unittest
from unittest.mock import MagicMock, patch

from zui.mixins import DownloadMixin


class TestDownloadMixin(unittest.TestCase):
    """DownloadMixin测试�?""

    def setUp(self):
        """测试前准�?""
        self.mixin = DownloadMixin()

    def test_validate_download_adapter_success(self):
        """测试适配器校验成功情�?""
        # 设置有效的适配�?
        self.mixin.data_adapter = MagicMock()
        
        result = self.mixin._validate_download_adapter()
        
        self.assertTrue(result.success)
        self.assertTrue(result.can_proceed)
        self.assertEqual(result.message, "适配器校验通过")

    def test_validate_download_adapter_no_adapter(self):
        """测试适配器不存在的情�?""
        # 不设置适配�?
        result = self.mixin._validate_download_adapter()
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "数据下载适配器未初始�?)

    def test_validate_download_adapter_none_adapter(self):
        """测试适配器为None的情�?""
        # 设置适配器为None
        self.mixin.data_adapter = None
        
        result = self.mixin._validate_download_adapter()
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "数据下载适配器未初始�?)

    def test_validate_download_adapter_exception(self):
        """测试适配器校验异常情�?""
        # 设置会抛出异常的适配�?
        self.mixin.data_adapter = MagicMock()
        self.mixin.data_adapter.is_ready.side_effect = Exception("测试异常")
        
        result = self.mixin._validate_download_adapter()
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertIn("适配器校验异�?, result.message)

    def test_is_any_download_running_true(self):
        """测试有下载任务运行的情况"""
        with patch('zui.mixins.download_mixin.unified_status_query_service') as mock_service:
            mock_result = MagicMock()
            mock_result.success = True
            mock_result.data = {'has_running_downloads': True}
            mock_service.query_system_status.return_value = mock_result
            
            result = self.mixin._is_any_download_running()
            
            self.assertTrue(result)

    def test_is_any_download_running_false(self):
        """测试没有下载任务运行的情�?""
        with patch('zui.mixins.download_mixin.unified_status_query_service') as mock_service:
            mock_result = MagicMock()
            mock_result.success = True
            mock_result.data = {'has_running_downloads': False}
            mock_service.query_system_status.return_value = mock_result
            
            result = self.mixin._is_any_download_running()
            
            self.assertFalse(result)

    def test_is_any_download_running_exception(self):
        """测试检查下载状态异常情�?""
        with patch('zui.mixins.download_mixin.unified_status_query_service') as mock_service:
            mock_service.query_system_status.side_effect = Exception("测试异常")
            
            result = self.mixin._is_any_download_running()
            
            self.assertFalse(result)

    def test_refresh_download_caches_success(self):
        """测试刷新下载缓存成功情况"""
        with patch('zui.mixins.download_mixin.unified_data_status_service') as mock_data_service, \
             patch('zui.mixins.download_mixin.unified_status_query_service') as mock_query_service:
            
            # 模拟成功的缓存刷�?
            mock_data_service.invalidate_all_caches.return_value = None
            mock_query_service.invalidate_cache.return_value = None
            
            results = self.mixin._refresh_download_caches()
            
            self.assertEqual(len(results), 2)
            self.assertTrue(all(results))

    def test_refresh_download_caches_partial_failure(self):
        """测试刷新下载缓存部分失败情况"""
        with patch('zui.mixins.download_mixin.unified_data_status_service') as mock_data_service, \
             patch('zui.mixins.download_mixin.unified_status_query_service') as mock_query_service:
            
            # 模拟第一个服务失败，第二个成�?
            mock_data_service.invalidate_all_caches.side_effect = Exception("数据服务异常")
            mock_query_service.invalidate_cache.return_value = None
            
            results = self.mixin._refresh_download_caches()
            
            self.assertEqual(len(results), 2)
            self.assertFalse(results[0])  # 第一个失�?
            self.assertTrue(results[1])   # 第二个成�?

    def test_prepare_download_success(self):
        """测试下载准备成功情况"""
        # 设置有效的适配�?
        self.mixin.data_adapter = MagicMock()
        
        with patch.object(self.mixin, '_is_any_download_running', return_value=False):
            result = self.mixin._prepare_download("测试下载")
            
            self.assertTrue(result.success)
            self.assertTrue(result.can_proceed)
            self.assertEqual(result.message, "测试下载准备就绪")

    def test_prepare_download_adapter_failure(self):
        """测试下载准备适配器校验失败情�?""
        # 不设置适配�?
        result = self.mixin._prepare_download("测试下载")
        
        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)

    def test_prepare_download_task_running(self):
        """测试下载准备时有任务运行情况"""
        # 设置有效的适配�?
        self.mixin.data_adapter = MagicMock()
        
        with patch.object(self.mixin, '_is_any_download_running', return_value=True):
            result = self.mixin._prepare_download("测试下载")
            
            self.assertFalse(result.success)
            self.assertFalse(result.can_proceed)
            self.assertIn("已有测试下载任务正在运行", result.message)


if __name__ == '__main__':
    unittest.main()
