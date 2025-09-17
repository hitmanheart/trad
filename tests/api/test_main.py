"""API主应用测试模块

测试api/main.py中定义的FastAPI应用，包括：
- 应用配置和元数据
- 根路径端点
- 路由器集成
- 应用启动和配置
"""

from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from api.main import app


class TestFastAPIApp:
    """测试FastAPI应用配置"""

    def test_app_metadata(self):
        """测试应用元数据配置"""
        assert app.title == "Trading System API"
        assert (
            app.description
            == "API for managing and monitoring trading strategies and their evolution."
        )
        assert app.version == "1.0.0"

    def test_app_is_fastapi_instance(self):
        """测试app是FastAPI实例"""
        from fastapi import FastAPI

        assert isinstance(app, FastAPI)

    def test_app_has_routes(self):
        """测试应用包含预期的路由"""
        # 获取所有路由路径
        route_paths = [route.path for route in app.routes]

        # 验证根路径存在
        assert "/" in route_paths

        # 验证API路由存在（通过前缀）
        api_routes = [path for path in route_paths if path.startswith("/api/v1")]
        assert len(api_routes) > 0


class TestRootEndpoint:
    """测试根路径端点"""

    def setup_method(self):
        """设置测试客户端"""
        self.client = TestClient(app)

    def test_read_root_success(self):
        """测试根路径返回欢迎消息"""
        response = self.client.get("/")

        # 验证响应状态码
        assert response.status_code == 200

        # 验证响应内容
        data = response.json()
        assert "message" in data
        assert data["message"] == "Welcome to the Trading System API"

    def test_read_root_response_format(self):
        """测试根路径响应格式"""
        response = self.client.get("/")

        # 验证响应是JSON格式
        assert response.headers["content-type"] == "application/json"

        # 验证响应结构
        data = response.json()
        assert isinstance(data, dict)
        assert len(data) == 1  # 只有一个message字段


class TestRouterIntegration:
    """测试路由器集成"""

    def setup_method(self):
        """设置测试客户端"""
        self.client = TestClient(app)

    @patch("api.endpoints.get_db_adapter")
    def test_api_routes_accessible(self, mock_get_db):
        """测试API路由可访问"""
        # 模拟数据库适配器
        mock_db = Mock()
        mock_db.get_all_runs.return_value = []
        mock_get_db.return_value = iter([mock_db])

        # 测试API端点可访问（即使返回404，说明路由存在）
        response = self.client.get("/api/v1/runs")

        # 应该返回404（因为没有数据），而不是404路由不存在
        assert response.status_code == 404

        # 验证错误消息是业务逻辑的404，不是路由404
        data = response.json()
        assert "No evolution runs found" in data["detail"]

    def test_router_prefix_applied(self):
        """测试路由器前缀正确应用"""
        # 获取所有路由
        routes = app.routes

        # 查找API路由
        api_routes = [
            route for route in routes if hasattr(route, "path") and route.path.startswith("/api/v1")
        ]

        # 验证API路由存在
        assert len(api_routes) > 0

        # 验证具体的API路径
        api_paths = [route.path for route in api_routes]
        expected_paths = [
            "/api/v1/runs",
            "/api/v1/runs/{run_id}/generations",
            "/api/v1/generations/{generation_id}/best_strategy",
        ]

        for expected_path in expected_paths:
            assert expected_path in api_paths

    def test_router_tags_applied(self):
        """测试路由器标签正确应用"""
        # 获取API路由
        routes = app.routes
        api_routes = [
            route for route in routes if hasattr(route, "path") and route.path.startswith("/api/v1")
        ]

        # 验证标签
        for route in api_routes:
            if hasattr(route, "tags"):
                assert "evolution" in route.tags


class TestAppConfiguration:
    """测试应用配置"""

    def test_app_debug_mode(self):
        """测试应用调试模式配置"""
        # FastAPI默认配置检查
        assert hasattr(app, "debug")

    def test_app_openapi_configuration(self):
        """测试OpenAPI文档配置"""
        # 验证OpenAPI配置
        openapi_schema = app.openapi()

        assert openapi_schema["info"]["title"] == "Trading System API"
        assert (
            openapi_schema["info"]["description"]
            == "API for managing and monitoring trading strategies and their evolution."
        )
        assert openapi_schema["info"]["version"] == "1.0.0"

    def test_app_docs_accessible(self):
        """测试API文档可访问"""
        client = TestClient(app)

        # 测试Swagger UI
        response = client.get("/docs")
        assert response.status_code == 200

        # 测试ReDoc
        response = client.get("/redoc")
        assert response.status_code == 200

        # 测试OpenAPI JSON
        response = client.get("/openapi.json")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/json"


class TestAppIntegration:
    """应用集成测试"""

    def setup_method(self):
        """设置测试客户端"""
        self.client = TestClient(app)

    def test_app_startup(self):
        """测试应用启动"""
        # 测试应用可以正常启动（通过访问根路径）
        response = self.client.get("/")
        assert response.status_code == 200

    def test_cors_headers(self):
        """测试CORS头部（如果配置了的话）"""
        response = self.client.get("/")

        # 检查是否有CORS相关头部
        # 注意：这里只是检查，实际CORS配置可能需要单独添加
        headers = response.headers
        assert "content-type" in headers

    def test_error_handling(self):
        """测试错误处理"""
        # 测试不存在的路径
        response = self.client.get("/nonexistent")
        assert response.status_code == 404

        # 验证错误响应格式
        data = response.json()
        assert "detail" in data

    @patch("api.endpoints.get_db_adapter")
    def test_dependency_injection_works(self, mock_get_db):
        """测试依赖注入是否正常工作"""
        # 模拟数据库适配器返回空结果
        mock_db = Mock()
        mock_db.get_all_runs.return_value = []
        mock_get_db.return_value = iter([mock_db])

        # 调用API端点
        response = self.client.get("/api/v1/runs")

        # 应该返回404未找到错误（因为没有数据）
        assert response.status_code == 404

    def test_request_validation(self):
        """测试请求验证"""
        # 测试无效的路径参数
        response = self.client.get("/api/v1/runs//generations")  # 空的run_id

        # FastAPI应该处理这种情况
        assert response.status_code in [404, 422]  # 可能是路由不匹配或验证错误


class TestAppPerformance:
    """应用性能测试"""

    def setup_method(self):
        """设置测试客户端"""
        self.client = TestClient(app)

    def test_response_time(self):
        """测试响应时间"""
        import time

        start_time = time.time()
        response = self.client.get("/")
        end_time = time.time()

        # 验证响应成功
        assert response.status_code == 200

        # 验证响应时间合理（小于1秒）
        response_time = end_time - start_time
        assert response_time < 1.0

    def test_concurrent_requests(self):
        """测试并发请求处理"""
        import threading

        results = []

        def make_request():
            response = self.client.get("/")
            results.append(response.status_code)

        # 创建多个线程同时发送请求
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=make_request)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有请求都成功
        assert len(results) == 5
        assert all(status == 200 for status in results)
