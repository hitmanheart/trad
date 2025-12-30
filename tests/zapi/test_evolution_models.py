"""
Test script for evolution models
"""

from datetime import datetime
from typing import Any


class TestEvolutionModels:
    """Evolution model test class"""

    def setup_method(self):
        """Setup test method"""
        self.mock_strategy: dict[str, Any] = {
            "strategy_id": "test_strategy_001",
            "code": "def strategy(): return 0.1",
            "fitness": 0.85,
            "parameters": {"param1": 1.0, "param2": 2.0},
            "created_at": datetime.now().isoformat(),
        }

        self.mock_generation: dict[str, Any] = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": 1,
            "strategies": [self.mock_strategy],
            "best_fitness": 0.85,
            "avg_fitness": 0.75,
            "created_at": datetime.now().isoformat(),
        }

        self.mock_run: dict[str, Any] = {
            "run_id": "run_001",
            "start_time": datetime.now().isoformat(),
            "end_time": None,
            "status": "running",
            "generations": [self.mock_generation],
            "config": {"population_size": 50, "mutation_rate": 0.1},
        }

    def test_strategy_model_creation(self):
        """Test strategy model creation"""
        strategy = self.mock_strategy.copy()

        # Verify required fields
        assert "strategy_id" in strategy
        assert "code" in strategy
        assert "fitness" in strategy
        assert "parameters" in strategy

        # Verify data types
        assert isinstance(strategy["strategy_id"], str)
        assert isinstance(strategy["code"], str)
        assert isinstance(strategy["fitness"], (int, float))
        assert isinstance(strategy["parameters"], dict)

    def test_strategy_model_validation(self):
        """Test strategy model validation"""
        # Test valid strategy
        valid_strategy = self.mock_strategy.copy()
        assert self._validate_strategy(valid_strategy) is True

        # Test invalid strategy - missing required field
        invalid_strategy = self.mock_strategy.copy()
        del invalid_strategy["strategy_id"]
        assert self._validate_strategy(invalid_strategy) is False

        # Test invalid strategy - wrong data type
        invalid_strategy = self.mock_strategy.copy()
        invalid_strategy["fitness"] = "invalid"
        assert self._validate_strategy(invalid_strategy) is False

    def test_generation_model_creation(self):
        """Test generation model creation"""
        generation = self.mock_generation.copy()

        # Verify required fields
        assert "generation_id" in generation
        assert "run_id" in generation
        assert "generation_number" in generation
        assert "strategies" in generation

        # Verify data types
        assert isinstance(generation["generation_id"], str)
        assert isinstance(generation["run_id"], str)
        assert isinstance(generation["generation_number"], int)
        assert isinstance(generation["strategies"], list)

    def test_generation_model_validation(self):
        """Test generation model validation"""
        # Test valid generation
        valid_generation = self.mock_generation.copy()
        assert self._validate_generation(valid_generation) is True

        # Test invalid generation - missing required field
        invalid_generation = self.mock_generation.copy()
        del invalid_generation["generation_id"]
        assert self._validate_generation(invalid_generation) is False

        # Test invalid generation - wrong data type
        invalid_generation = self.mock_generation.copy()
        invalid_generation["generation_number"] = "invalid"
        assert self._validate_generation(invalid_generation) is False

    def test_run_model_creation(self):
        """Test run model creation"""
        run = self.mock_run.copy()

        # Verify required fields
        assert "run_id" in run
        assert "start_time" in run
        assert "status" in run
        assert "generations" in run

        # Verify data types
        assert isinstance(run["run_id"], str)
        assert isinstance(run["start_time"], str)
        assert isinstance(run["status"], str)
        assert isinstance(run["generations"], list)

    def test_run_model_validation(self):
        """Test run model validation"""
        # Test valid run
        valid_run = self.mock_run.copy()
        assert self._validate_run(valid_run) is True

        # Test invalid run - missing required field
        invalid_run = self.mock_run.copy()
        del invalid_run["run_id"]
        assert self._validate_run(invalid_run) is False

        # Test invalid run - wrong status
        invalid_run = self.mock_run.copy()
        invalid_run["status"] = "invalid_status"
        assert self._validate_run(invalid_run) is False

    def test_model_relationships(self):
        """Test model relationships"""
        run = self.mock_run.copy()
        generation = run["generations"][0]
        strategy = generation["strategies"][0]

        # Verify run contains generations
        assert len(run["generations"]) > 0
        assert generation["run_id"] == run["run_id"]

        # Verify generation contains strategies
        assert len(generation["strategies"]) > 0

        # Verify strategy belongs to correct generation
        # Note: In actual model, strategy may not directly contain generation_id
        # This only verifies data structure consistency
        assert strategy["strategy_id"] is not None

    def test_model_serialization(self):
        """Test model serialization"""
        import json

        # Test strategy serialization
        strategy_json = json.dumps(self.mock_strategy)
        strategy_deserialized = json.loads(strategy_json)
        assert strategy_deserialized == self.mock_strategy

        # Test generation serialization
        generation_json = json.dumps(self.mock_generation)
        generation_deserialized = json.loads(generation_json)
        assert generation_deserialized == self.mock_generation

        # Test run serialization
        run_json = json.dumps(self.mock_run)
        run_deserialized = json.loads(run_json)
        assert run_deserialized == self.mock_run

    def test_model_defaults(self):
        """Test model defaults"""
        # Test strategy defaults
        minimal_strategy = {
            "strategy_id": "test_001",
            "code": "def strategy(): pass",
            "fitness": 0.0,
            "parameters": {},
        }
        assert self._validate_strategy(minimal_strategy) is True

        # Test generation defaults
        minimal_generation = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": 1,
            "strategies": [],
        }
        assert self._validate_generation(minimal_generation) is True

        # Test run defaults
        minimal_run = {
            "run_id": "run_001",
            "start_time": datetime.now().isoformat(),
            "status": "created",
            "generations": [],
        }
        assert self._validate_run(minimal_run) is True

    def test_model_constraints(self):
        """Test model constraints"""
        # Test strategy constraints
        strategy = self.mock_strategy.copy()
        strategy["fitness"] = -1.0  # Negative fitness should be allowed
        assert self._validate_strategy(strategy) is True

        strategy["fitness"] = 2.0  # Fitness greater than 1 should be allowed
        assert self._validate_strategy(strategy) is True

        # Test generation constraints
        generation = self.mock_generation.copy()
        generation["generation_number"] = 0  # Generation starting from 0 should be allowed
        assert self._validate_generation(generation) is True

        generation["generation_number"] = -1  # Negative generation should not be allowed
        assert self._validate_generation(generation) is False

        # Test run constraints
        run = self.mock_run.copy()
        run["status"] = "completed"  # Valid status
        assert self._validate_run(run) is True

        run["status"] = "failed"  # Valid status
        assert self._validate_run(run) is True

    def test_model_updates(self):
        """Test model updates"""
        # Test strategy update
        strategy = self.mock_strategy.copy()
        original_fitness = strategy["fitness"]
        strategy["fitness"] = 0.95
        assert strategy["fitness"] != original_fitness
        assert self._validate_strategy(strategy) is True

        # Test generation update
        generation = self.mock_generation.copy()
        generation["best_fitness"] = 0.95
        generation["avg_fitness"] = 0.85
        assert self._validate_generation(generation) is True

        # Test run update
        run = self.mock_run.copy()
        run["status"] = "completed"
        run["end_time"] = datetime.now().isoformat()
        assert self._validate_run(run) is True

    def test_model_edge_cases(self):
        """Test model edge cases"""
        # Test empty string
        strategy = self.mock_strategy.copy()
        strategy["code"] = ""
        assert self._validate_strategy(strategy) is True  # Empty code should be allowed

        # Test empty parameters
        strategy["parameters"] = {}
        assert self._validate_strategy(strategy) is True

        # Test empty strategy list
        generation = self.mock_generation.copy()
        generation["strategies"] = []
        assert self._validate_generation(generation) is True

        # Test empty generation list
        run = self.mock_run.copy()
        run["generations"] = []
        assert self._validate_run(run) is True

    def _validate_strategy(self, strategy: dict[str, Any]) -> bool:
        """Validate strategy model"""
        required_fields = ["strategy_id", "code", "fitness", "parameters"]

        # Check required fields
        for field in required_fields:
            if field not in strategy:
                return False

        # Check data types
        if not isinstance(strategy["strategy_id"], str):
            return False
        if not isinstance(strategy["code"], str):
            return False
        if not isinstance(strategy["fitness"], (int, float)):
            return False
        if not isinstance(strategy["parameters"], dict):
            return False

        return True

    def _validate_generation(self, generation: dict[str, Any]) -> bool:
        """Validate generation model"""
        required_fields = ["generation_id", "run_id", "generation_number", "strategies"]

        # Check required fields
        for field in required_fields:
            if field not in generation:
                return False

        # Check data types
        if not isinstance(generation["generation_id"], str):
            return False
        if not isinstance(generation["run_id"], str):
            return False
        if not isinstance(generation["generation_number"], int):
            return False
        if not isinstance(generation["strategies"], list):
            return False

        # Check constraints
        if generation["generation_number"] < 0:
            return False

        return True

    def _validate_run(self, run: dict[str, Any]) -> bool:
        """Validate run model"""
        required_fields = ["run_id", "start_time", "status", "generations"]
        valid_statuses = ["created", "running", "completed", "failed", "cancelled"]

        # Check required fields
        for field in required_fields:
            if field not in run:
                return False

        # Check data types
        if not isinstance(run["run_id"], str):
            return False
        if not isinstance(run["start_time"], str):
            return False
        if not isinstance(run["status"], str):
            return False
        if not isinstance(run["generations"], list):
            return False

        # Check constraints
        if run["status"] not in valid_statuses:
            return False

        return True
