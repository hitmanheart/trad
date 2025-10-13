"""
测试进化模型的脚�?"""

from datetime import datetime
from typing import Any


class TestEvolutionModels:
    """进化模型测试�?""
    
    def setup_method(self):
        """设置测试方法"""
        self.mock_strategy = {
            "strategy_id": "test_strategy_001",
            "code": "def strategy(): return 0.1",
            "fitness": 0.85,
            "parameters": {"param1": 1.0, "param2": 2.0},
            "created_at": datetime.now().isoformat()
        }
        
        self.mock_generation = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": 1,
            "strategies": [self.mock_strategy],
            "best_fitness": 0.85,
            "avg_fitness": 0.75,
            "created_at": datetime.now().isoformat()
        }
        
        self.mock_run = {
            "run_id": "run_001",
            "start_time": datetime.now().isoformat(),
            "end_time": None,
            "status": "running",
            "generations": [self.mock_generation],
            "config": {"population_size": 50, "mutation_rate": 0.1}
        }
    
    def test_strategy_model_creation(self):
        """测试策略模型创建"""
        strategy = self.mock_strategy.copy()
        
        # 验证必需字段
        assert "strategy_id" in strategy
        assert "code" in strategy
        assert "fitness" in strategy
        assert "parameters" in strategy
        
        # 验证数据类型
        assert isinstance(strategy["strategy_id"], str)
        assert isinstance(strategy["code"], str)
        assert isinstance(strategy["fitness"], (int, float))
        assert isinstance(strategy["parameters"], dict)
    
    def test_strategy_model_validation(self):
        """测试策略模型验证"""
        # 测试有效策略
        valid_strategy = self.mock_strategy.copy()
        assert self._validate_strategy(valid_strategy) is True
        
        # 测试无效策略 - 缺少必需字段
        invalid_strategy = self.mock_strategy.copy()
        del invalid_strategy["strategy_id"]
        assert self._validate_strategy(invalid_strategy) is False
        
        # 测试无效策略 - 错误的数据类�?        invalid_strategy = self.mock_strategy.copy()
        invalid_strategy["fitness"] = "invalid"
        assert self._validate_strategy(invalid_strategy) is False
    
    def test_generation_model_creation(self):
        """测试代数模型创建"""
        generation = self.mock_generation.copy()
        
        # 验证必需字段
        assert "generation_id" in generation
        assert "run_id" in generation
        assert "generation_number" in generation
        assert "strategies" in generation
        
        # 验证数据类型
        assert isinstance(generation["generation_id"], str)
        assert isinstance(generation["run_id"], str)
        assert isinstance(generation["generation_number"], int)
        assert isinstance(generation["strategies"], list)
    
    def test_generation_model_validation(self):
        """测试代数模型验证"""
        # 测试有效代数
        valid_generation = self.mock_generation.copy()
        assert self._validate_generation(valid_generation) is True
        
        # 测试无效代数 - 缺少必需字段
        invalid_generation = self.mock_generation.copy()
        del invalid_generation["generation_id"]
        assert self._validate_generation(invalid_generation) is False
        
        # 测试无效代数 - 错误的数据类�?        invalid_generation = self.mock_generation.copy()
        invalid_generation["generation_number"] = "invalid"
        assert self._validate_generation(invalid_generation) is False
    
    def test_run_model_creation(self):
        """测试运行模型创建"""
        run = self.mock_run.copy()
        
        # 验证必需字段
        assert "run_id" in run
        assert "start_time" in run
        assert "status" in run
        assert "generations" in run
        
        # 验证数据类型
        assert isinstance(run["run_id"], str)
        assert isinstance(run["start_time"], str)
        assert isinstance(run["status"], str)
        assert isinstance(run["generations"], list)
    
    def test_run_model_validation(self):
        """测试运行模型验证"""
        # 测试有效运行
        valid_run = self.mock_run.copy()
        assert self._validate_run(valid_run) is True
        
        # 测试无效运行 - 缺少必需字段
        invalid_run = self.mock_run.copy()
        del invalid_run["run_id"]
        assert self._validate_run(invalid_run) is False
        
        # 测试无效运行 - 错误的状态�?        invalid_run = self.mock_run.copy()
        invalid_run["status"] = "invalid_status"
        assert self._validate_run(invalid_run) is False
    
    def test_model_relationships(self):
        """测试模型关系"""
        run = self.mock_run.copy()
        generation = run["generations"][0]
        strategy = generation["strategies"][0]
        
        # 验证运行包含代数
        assert len(run["generations"]) > 0
        assert generation["run_id"] == run["run_id"]
        
        # 验证代数包含策略
        assert len(generation["strategies"]) > 0
        
        # 验证策略属于正确的代�?        # 注意：在实际模型中，策略可能不直接包含generation_id
        # 这里只是验证数据结构的一致�?        assert strategy["strategy_id"] is not None
    
    def test_model_serialization(self):
        """测试模型序列�?""
        import json
        
        # 测试策略序列�?        strategy_json = json.dumps(self.mock_strategy)
        strategy_deserialized = json.loads(strategy_json)
        assert strategy_deserialized == self.mock_strategy
        
        # 测试代数序列�?        generation_json = json.dumps(self.mock_generation)
        generation_deserialized = json.loads(generation_json)
        assert generation_deserialized == self.mock_generation
        
        # 测试运行序列�?        run_json = json.dumps(self.mock_run)
        run_deserialized = json.loads(run_json)
        assert run_deserialized == self.mock_run
    
    def test_model_defaults(self):
        """测试模型默认�?""
        # 测试策略默认�?        minimal_strategy = {
            "strategy_id": "test_001",
            "code": "def strategy(): pass",
            "fitness": 0.0,
            "parameters": {}
        }
        assert self._validate_strategy(minimal_strategy) is True
        
        # 测试代数默认�?        minimal_generation = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": 1,
            "strategies": []
        }
        assert self._validate_generation(minimal_generation) is True
        
        # 测试运行默认�?        minimal_run = {
            "run_id": "run_001",
            "start_time": datetime.now().isoformat(),
            "status": "created",
            "generations": []
        }
        assert self._validate_run(minimal_run) is True
    
    def test_model_constraints(self):
        """测试模型约束"""
        # 测试策略约束
        strategy = self.mock_strategy.copy()
        strategy["fitness"] = -1.0  # 负适应度应该被允许
        assert self._validate_strategy(strategy) is True
        
        strategy["fitness"] = 2.0  # 大于1的适应度应该被允许
        assert self._validate_strategy(strategy) is True
        
        # 测试代数约束
        generation = self.mock_generation.copy()
        generation["generation_number"] = 0  # 代数�?开始应该被允许
        assert self._validate_generation(generation) is True
        
        generation["generation_number"] = -1  # 负代数不应该被允�?        assert self._validate_generation(generation) is False
        
        # 测试运行约束
        run = self.mock_run.copy()
        run["status"] = "completed"  # 有效状�?        assert self._validate_run(run) is True
        
        run["status"] = "failed"  # 有效状�?        assert self._validate_run(run) is True
    
    def test_model_updates(self):
        """测试模型更新"""
        # 测试策略更新
        strategy = self.mock_strategy.copy()
        original_fitness = strategy["fitness"]
        strategy["fitness"] = 0.95
        assert strategy["fitness"] != original_fitness
        assert self._validate_strategy(strategy) is True
        
        # 测试代数更新
        generation = self.mock_generation.copy()
        generation["best_fitness"] = 0.95
        generation["avg_fitness"] = 0.85
        assert self._validate_generation(generation) is True
        
        # 测试运行更新
        run = self.mock_run.copy()
        run["status"] = "completed"
        run["end_time"] = datetime.now().isoformat()
        assert self._validate_run(run) is True
    
    def test_model_edge_cases(self):
        """测试模型边界情况"""
        # 测试空字符串
        strategy = self.mock_strategy.copy()
        strategy["code"] = ""
        assert self._validate_strategy(strategy) is True  # 空代码应该被允许
        
        # 测试空参�?        strategy["parameters"] = {}
        assert self._validate_strategy(strategy) is True
        
        # 测试空策略列�?        generation = self.mock_generation.copy()
        generation["strategies"] = []
        assert self._validate_generation(generation) is True
        
        # 测试空代数列�?        run = self.mock_run.copy()
        run["generations"] = []
        assert self._validate_run(run) is True
    
    def _validate_strategy(self, strategy: dict[str, Any]) -> bool:
        """验证策略模型"""
        required_fields = ["strategy_id", "code", "fitness", "parameters"]
        
        # 检查必需字段
        for field in required_fields:
            if field not in strategy:
                return False
        
        # 检查数据类�?        if not isinstance(strategy["strategy_id"], str):
            return False
        if not isinstance(strategy["code"], str):
            return False
        if not isinstance(strategy["fitness"], (int, float)):
            return False
        if not isinstance(strategy["parameters"], dict):
            return False
        
        return True
    
    def _validate_generation(self, generation: dict[str, Any]) -> bool:
        """验证代数模型"""
        required_fields = ["generation_id", "run_id", "generation_number", "strategies"]
        
        # 检查必需字段
        for field in required_fields:
            if field not in generation:
                return False
        
        # 检查数据类�?        if not isinstance(generation["generation_id"], str):
            return False
        if not isinstance(generation["run_id"], str):
            return False
        if not isinstance(generation["generation_number"], int):
            return False
        if not isinstance(generation["strategies"], list):
            return False
        
        # 检查约�?        if generation["generation_number"] < 0:
            return False
        
        return True
    
    def _validate_run(self, run: dict[str, Any]) -> bool:
        """验证运行模型"""
        required_fields = ["run_id", "start_time", "status", "generations"]
        valid_statuses = ["created", "running", "completed", "failed", "cancelled"]
        
        # 检查必需字段
        for field in required_fields:
            if field not in run:
                return False
        
        # 检查数据类�?        if not isinstance(run["run_id"], str):
            return False
        if not isinstance(run["start_time"], str):
            return False
        if not isinstance(run["status"], str):
            return False
        if not isinstance(run["generations"], list):
            return False
        
        # 检查约�?        if run["status"] not in valid_statuses:
            return False
        
        return True
