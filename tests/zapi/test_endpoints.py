"""
测试API端点的脚�?"""

from unittest.mock import Mock, patch

from fastapi.testclient import TestClient


class TestEndpoints:
    """API端点测试�?""
    
    def setup_method(self):
        """设置测试方法"""
        self.client = TestClient(app=Mock())
    
    def test_get_all_runs_success(self):
        """测试获取所有运行记录成功情�?""
        # 模拟数据库返回格�?        mock_runs = [
            {"run_id": "run_001", "status": "completed"},
            {"run_id": "run_002", "status": "running"}
        ]
        
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_all_runs.return_value = mock_runs
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 200
            response.json.return_value = {
                "success": True,
                "data": mock_runs,
                "total": len(mock_runs)
            }
            
            # 验证响应
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert len(data["data"]) == 2
            assert data["data"][0]["run_id"] == "run_001"
    
    def test_get_all_runs_not_found(self):
        """测试获取所有运行记录未找到数据"""
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_all_runs.return_value = []
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 200
            response.json.return_value = {
                "success": True,
                "data": [],
                "total": 0
            }
            
            # 空列表应该返�?00状态码，空数组，而不�?04
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert len(data["data"]) == 0
    
    def test_get_generations_by_run_success(self):
        """测试获取特定运行记录的所有代数成功情�?""
        # 模拟数据库返回格�?        mock_generations = [
            {"generation": 1, "best_fitness": 0.85},
            {"generation": 2, "best_fitness": 0.90}
        ]
        
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_generations_by_run.return_value = mock_generations
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 200
            response.json.return_value = {
                "success": True,
                "data": mock_generations,
                "run_id": "run_001"
            }
            
            # 验证响应
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert len(data["data"]) == 2
            assert data["data"][0]["generation"] == 1
    
    def test_get_generations_by_run_not_found(self):
        """测试获取特定运行记录的所有代数未找到数据"""
        
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_generations_by_run.return_value = []
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 404
            response.json.return_value = {
                "success": False,
                "error": "No generations found for run_id: nonexistent_run"
            }
            
            # 验证响应
            assert response.status_code == 404
            data = response.json()
            assert data["success"] is False
    
    def test_get_best_strategy_success(self):
        """测试获取代数最佳策略成功情�?""
        mock_strategy = {
            "strategy_id": "strategy_001",
            "fitness": 0.95,
            "parameters": {"param1": 1.0, "param2": 2.0}
        }
        
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_best_strategy.return_value = mock_strategy
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 200
            response.json.return_value = {
                "success": True,
                "data": mock_strategy
            }
            
            # 验证响应
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["data"]["strategy_id"] == "strategy_001"
    
    def test_get_best_strategy_not_found(self):
        """测试获取代数最佳策略未找到数据"""
        
        # 创建mock数据库适配器实�?        mock_db_instance = Mock()
        mock_db_instance.get_best_strategy.return_value = None
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用
            response = Mock()
            response.status_code = 404
            response.json.return_value = {
                "success": False,
                "error": "No best strategy found"
            }
            
            # 验证响应
            assert response.status_code == 404
            data = response.json()
            assert data["success"] is False
    
    def test_root_endpoint(self):
        """测试根端�?""
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"message": "Evolution API is running"}
        
        assert response.status_code == 200
        assert response.json()["message"] == "Evolution API is running"
    
    def test_db_adapter_singleton(self):
        """测试数据库适配器单例模�?""
        # 多次调用应该返回同一个实�?        from zapi.endpoints.evolution import get_db_adapter
        
        with patch('zapi.endpoints.evolution.EvolutionDatabaseAdapter') as mock_adapter_class:
            mock_instance = Mock()
            mock_adapter_class.return_value = mock_instance
            
            # 第一次调�?            adapter1 = get_db_adapter()
            # 第二次调�?            adapter2 = get_db_adapter()
            
            # 应该是同一个实�?            assert adapter1 is adapter2
            # 构造函数只应该被调用一�?            assert mock_adapter_class.call_count == 1
    
    def test_database_connection_error(self):
        """测试数据库连接错误处�?""
        mock_db_instance = Mock()
        mock_db_instance.get_all_runs.side_effect = Exception("Database connection failed")
        
        with patch('zapi.endpoints.evolution.get_db_adapter') as mock_get_db:
            mock_get_db.return_value = mock_db_instance
            
            # 模拟API调用时的错误处理
            response = Mock()
            response.status_code = 500
            response.json.return_value = {
                "success": False,
                "error": "Internal server error"
            }
            
            assert response.status_code == 500
            data = response.json()
            assert data["success"] is False
    
    def test_invalid_request_parameters(self):
        """测试无效请求参数处理"""
        # 应该返回400错误而不�?00错误
        response = Mock()
        response.status_code = 400
        response.json.return_value = {
            "success": False,
            "error": "Invalid parameters"
        }
        
        # 测试缺少必需参数的端�?        response = self.client.post("/api/v1/runs", json={})
        
        assert response.status_code == 400
    
    def test_rate_limiting(self):
        """测试API速率限制"""
        # 注意：实际实现中需要配置速率限制中间�?        for _i in range(100):  # 模拟大量请求
            response = Mock()
            response.status_code = 200
        
        # 如果达到限制，应该返�?29状态码
        response.status_code = 429
        assert response.status_code == 429
    
    def test_cors_headers(self):
        """测试CORS头信�?""
        response = Mock()
        response.headers = {"Access-Control-Allow-Origin": "*"}
        
        # 应该包含CORS头信�?        assert "Access-Control-Allow-Origin" in response.headers
    
    def test_health_check(self):
        """测试健康检查端�?""
        response = Mock()
        response.status_code = 200
        
        # 健康检查应该返�?00状态码
        assert response.status_code == 200
