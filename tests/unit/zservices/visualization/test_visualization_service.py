"""
可视化服务单元测�?
测试可视化服务的核心功能，包括初始化、渲染、导出、缓存等�?"""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.base.base_test_case import BaseTestCase
from zcore.rules.governance.service_base import ServiceGovernanceBase
from zservices.visualization.visualization_service import VisualizationService


class TestVisualizationService(BaseTestCase):
    """可视化服务单元测�?""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 创建测试配置
        self.test_config = {
            "theme": {
                "primary_color": "#1f77b4",
                "background_color": "#ffffff",
                "font_family": "Arial"
            },
            "charts": {
                "default_width": 800,
                "default_height": 600,
                "enable_interactivity": True
            },
            "cache": {
                "enabled": True,
                "ttl": 300,
                "max_size": 100
            },
            "export": {
                "default_format": "png",
                "quality": 95,
                "dpi": 300
            }
        }
        
        # 创建模拟配置管理�?        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config
        
    def test_service_initialization(self):
        """测试服务初始�?""
        # 测试默认初始�?        service = VisualizationService()
        
        # 验证继承关系
        self.assertIsInstance(service, ServiceGovernanceBase)
        
        # 验证基本属�?        self.assertEqual(service.service_name, "visualization_service")
        self.assertIsNotNone(service.logger)
        self.assertTrue(service.is_initialized)
        
    def test_service_initialization_with_config(self):
        """测试带配置的服务初始�?""
        service = VisualizationService(
            config_manager=self.mock_config_manager
        )
        
        # 验证配置加载
        self.mock_config_manager.get_config.assert_called()
        self.assertTrue(service.is_initialized)
        
    def test_load_config(self):
        """测试配置加载"""
        service = VisualizationService()
        
        # 测试配置加载
        config = service._load_config()
        
        # 验证默认配置结构
        self.assertIn("theme", config)
        self.assertIn("charts", config)
        self.assertIn("cache", config)
        self.assertIn("export", config)
        
        # 验证默认�?        self.assertEqual(config["theme"]["primary_color"], "#1f77b4")
        self.assertEqual(config["charts"]["default_width"], 800)
        self.assertTrue(config["cache"]["enabled"])
        
    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_initialize_components(self, mock_evolution_viz):
        """测试组件初始�?""
        # 设置模拟
        mock_evolution_viz.return_value = Mock()
        
        service = VisualizationService()
        service._initialize_components()
        
        # 验证组件初始�?        self.assertIsNotNone(service._evolution_visualization)
        
    def test_apply_theme(self):
        """测试主题应用"""
        service = VisualizationService()
        
        theme_config = {
            "primary_color": "#ff0000",
            "background_color": "#000000",
            "font_family": "Helvetica"
        }
        
        # 应用主题
        service._apply_theme(theme_config)
        
        # 验证主题设置
        self.assertEqual(service._current_theme["primary_color"], "#ff0000")
        self.assertEqual(service._current_theme["background_color"], "#000000")
        
    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_render_evolution_chart_success(self, mock_evolution_viz):
        """测试进化图表渲染成功"""
        # 设置模拟
        mock_component = Mock()
        mock_component.render_evolution_timeline.return_value = "chart_result"
        mock_evolution_viz.return_value = mock_component
        
        service = VisualizationService()
        service._initialize_components()
        
        # 测试数据
        test_data = {
            "generations": [1, 2, 3],
            "fitness": [0.5, 0.7, 0.9]
        }
        
        # 渲染图表
        result = service.render_evolution_chart(
            data=test_data,
            chart_type="timeline"
        )
        
        # 验证结果
        self.assertEqual(result, "chart_result")
        mock_component.render_evolution_timeline.assert_called_once()
        
    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_render_evolution_chart_failure(self, mock_evolution_viz):
        """测试进化图表渲染失败"""
        # 设置模拟抛出异常
        mock_component = Mock()
        mock_component.render_evolution_timeline.side_effect = Exception("渲染失败")
        mock_evolution_viz.return_value = mock_component
        
        service = VisualizationService()
        service._initialize_components()
        
        test_data = {"generations": [1, 2, 3]}
        
        # 渲染图表应该返回None
        result = service.render_evolution_chart(
            data=test_data,
            chart_type="timeline"
        )
        
        self.assertIsNone(result)
        
    def test_render_system_dashboard(self):
        """测试系统仪表板渲�?""
        service = VisualizationService()
        
        # 测试指标数据
        metrics = {
            "cpu_usage": 75.5,
            "memory_usage": 60.2,
            "disk_usage": 45.8,
            "network_io": 1024
        }
        
        # 由于没有实际的仪表板组件，这里测试基本逻辑
        result = service.render_system_dashboard(metrics=metrics)
        
        # 验证返回结果（当前实现返回None�?        self.assertIsNone(result)
        
    def test_export_chart_success(self):
        """测试图表导出成功"""
        service = VisualizationService()
        
        # 创建临时文件
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
            temp_path = temp_file.name
            
        try:
            # 模拟图表数据
            chart_data = Mock()
            chart_data.write_image = Mock()
            
            # 导出图表
            result = service.export_chart(
                chart_data=chart_data,
                export_format="png",
                output_path=temp_path
            )
            
            # 验证导出调用
            chart_data.write_image.assert_called_once_with(temp_path)
            self.assertTrue(result)
            
        finally:
            # 清理临时文件
            if os.path.exists(temp_path):
                os.unlink(temp_path)
                
    def test_export_chart_failure(self):
        """测试图表导出失败"""
        service = VisualizationService()
        
        # 模拟图表数据抛出异常
        chart_data = Mock()
        chart_data.write_image.side_effect = Exception("导出失败")
        
        # 导出图表
        result = service.export_chart(
            chart_data=chart_data,
            export_format="png",
            output_path="/invalid/path/chart.png"
        )
        
        # 验证失败结果
        self.assertFalse(result)
        
    def test_cache_management(self):
        """测试缓存管理"""
        service = VisualizationService()
        
        # 测试缓存设置
        service._set_cache("test_key", "test_value")
        
        # 测试缓存获取
        cached_value = service._get_cache("test_key")
        self.assertEqual(cached_value, "test_value")
        
        # 测试缓存清理
        result = service.clear_cache()
        self.assertTrue(result)
        
        # 验证缓存已清�?        cached_value_after_clear = service._get_cache("test_key")
        self.assertIsNone(cached_value_after_clear)
        
    def test_cache_with_ttl(self):
        """测试带TTL的缓�?""
        service = VisualizationService()
        
        # 设置短TTL的缓�?        service._set_cache("ttl_key", "ttl_value", ttl=0.1)  # 0.1�?        
        # 立即获取应该成功
        cached_value = service._get_cache("ttl_key")
        self.assertEqual(cached_value, "ttl_value")
        
        # 等待TTL过期后获取应该返回None
        import time
        time.sleep(0.2)
        expired_value = service._get_cache("ttl_key")
        self.assertIsNone(expired_value)
        
    def test_clear_cache_by_type(self):
        """测试按类型清理缓�?""
        service = VisualizationService()
        
        # 设置不同类型的缓�?        service._set_cache("chart_key1", "chart_value1")
        service._set_cache("chart_key2", "chart_value2")
        service._set_cache("dashboard_key", "dashboard_value")
        
        # 清理特定类型的缓�?        result = service.clear_cache(cache_type="chart")
        self.assertTrue(result)
        
        # 验证所有缓存都被清理（当前实现清理所有缓存）
        self.assertIsNone(service._get_cache("chart_key1"))
        self.assertIsNone(service._get_cache("dashboard_key"))
        
    def test_get_service_status(self):
        """测试获取服务状�?""
        service = VisualizationService()
        
        # 获取服务状�?        status = service.get_service_status()
        
        # 验证状态结�?        self.assertIsInstance(status, dict)
        self.assertIn("service_name", status)
        self.assertIn("is_initialized", status)
        self.assertIn("components", status)
        self.assertIn("cache_stats", status)
        self.assertIn("config", status)
        
        # 验证状态�?        self.assertEqual(status["service_name"], "visualization_service")
        self.assertTrue(status["is_initialized"])
        
    def test_service_health_check(self):
        """测试服务健康检�?""
        service = VisualizationService()
        
        # 获取健康状�?        health = service._check_health()
        
        # 验证健康状�?        self.assertIsInstance(health, dict)
        self.assertIn("healthy", health)
        self.assertIn("components", health)
        self.assertIn("last_check", health)
        
        # 验证健康状态�?        self.assertTrue(health["healthy"])
        
    def test_error_handling_in_render(self):
        """测试渲染过程中的错误处理"""
        service = VisualizationService()
        
        # 测试空数�?        result = service.render_evolution_chart(data=None)
        self.assertIsNone(result)
        
        # 测试无效数据类型
        result = service.render_evolution_chart(data="invalid_data")
        self.assertIsNone(result)
        
        # 测试空字�?        result = service.render_evolution_chart(data={})
        self.assertIsNone(result)
        
    def test_configuration_validation(self):
        """测试配置验证"""
        service = VisualizationService()
        
        # 测试有效配置
        valid_config = {
            "theme": {"primary_color": "#000000"},
            "charts": {"default_width": 800},
            "cache": {"enabled": True},
            "export": {"default_format": "png"}
        }
        
        is_valid = service._validate_config(valid_config)
        self.assertTrue(is_valid)
        
        # 测试无效配置
        invalid_config = {
            "theme": "invalid_theme",  # 应该是字�?            "charts": {"default_width": "invalid_width"}  # 应该是数�?        }
        
        is_valid = service._validate_config(invalid_config)
        self.assertFalse(is_valid)
        
    def test_concurrent_access(self):
        """测试并发访问"""
        service = VisualizationService()
        
        # 模拟并发缓存操作
        import threading
        
        def cache_operation(key_suffix):
            service._set_cache(f"concurrent_key_{key_suffix}", f"value_{key_suffix}")
            return service._get_cache(f"concurrent_key_{key_suffix}")
            
        # 创建多个线程
        threads = []
        results = {}
        
        def thread_worker(suffix):
            results[suffix] = cache_operation(suffix)
            
        for i in range(5):
            thread = threading.Thread(target=thread_worker, args=(i,))
            threads.append(thread)
            thread.start()
            
        # 等待所有线程完�?        for thread in threads:
            thread.join()
            
        # 验证结果
        for i in range(5):
            self.assertEqual(results[i], f"value_{i}")


class TestVisualizationServiceIntegration(BaseTestCase):
    """可视化服务集成测�?""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_full_workflow(self, mock_evolution_viz):
        """测试完整工作流程"""
        # 设置模拟
        mock_component = Mock()
        mock_component.render_evolution_timeline.return_value = "timeline_chart"
        mock_evolution_viz.return_value = mock_component
        
        # 创建服务
        service = VisualizationService()
        
        # 准备测试数据
        evolution_data = {
            "generations": list(range(1, 11)),
            "best_fitness": [0.1 * i for i in range(1, 11)],
            "avg_fitness": [0.05 * i for i in range(1, 11)]
        }
        
        # 执行完整流程
        # 1. 渲染图表
        chart_result = service.render_evolution_chart(
            data=evolution_data,
            chart_type="timeline"
        )
        
        # 2. 验证渲染结果
        self.assertEqual(chart_result, "timeline_chart")
        
        # 3. 获取服务状�?        status = service.get_service_status()
        self.assertTrue(status["is_initialized"])
        
        # 4. 清理缓存
        clear_result = service.clear_cache()
        self.assertTrue(clear_result)
        
    def test_service_lifecycle(self):
        """测试服务生命周期"""
        # 创建服务
        service = VisualizationService()
        
        # 验证初始状�?        self.assertTrue(service.is_initialized)
        
        # 获取初始状�?        initial_status = service.get_service_status()
        self.assertIsInstance(initial_status, dict)
        
        # 执行一些操�?        service._set_cache("lifecycle_test", "test_value")
        
        # 验证操作后状�?        cached_value = service._get_cache("lifecycle_test")
        self.assertEqual(cached_value, "test_value")
        
        # 清理资源
        service.clear_cache()
        
        # 验证清理后状�?        final_status = service.get_service_status()
        self.assertTrue(final_status["is_initialized"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
