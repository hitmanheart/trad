"""API模型测试

测试Pydantic模型的验证和序列化功能
"""

from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from zapi.models.evolution_models import EvolutionRun, Generation, Strategy


class TestStrategyModel:
    """测试Strategy模型"""

    def test_strategy_creation_valid(self) -> None:
        """测试有效策略创建"""
        strategy = Strategy(
            strategy_id="strategy_001",
            code="def my_strategy(): return True",
            fitness=0.85,
            metrics={"return": 0.12, "sharpe": 1.5},
        )

        assert strategy.strategy_id == "strategy_001"
        assert strategy.code == "def my_strategy(): return True"
        assert strategy.fitness == 0.85
        assert strategy.metrics == {"return": 0.12, "sharpe": 1.5}

    def test_strategy_required_fields(self) -> None:
        """测试策略必需字段验证"""
        # 缺少必需字段应该抛出ValidationError
        with pytest.raises(ValidationError) as exc_info:
            Strategy.model_validate({})

        errors = exc_info.value.errors()
        required_fields = {"strategy_id", "code", "fitness", "metrics"}
        error_fields = {error["loc"][0] for error in errors}

        assert required_fields.issubset(error_fields)

    def test_strategy_fitness_type_validation(self) -> None:
        """测试fitness字段类型验证"""
        strategy_data = {
            "strategy_id": "strategy_001",
            "code": "def my_strategy(): return True",
            "fitness": "invalid_fitness",  # 应该是float
            "metrics": {},
        }

        with pytest.raises(ValidationError) as exc_info:
            Strategy.model_validate(strategy_data)

        errors = exc_info.value.errors()
        fitness_error = next((e for e in errors if e["loc"][0] == "fitness"), None)
        assert fitness_error is not None

    def test_strategy_serialization(self) -> None:
        """测试策略序列化"""
        strategy = Strategy(
            strategy_id="strategy_001",
            code="def strategy(): pass",
            fitness=0.9,
            metrics={"return": 0.15},
        )

        serialized = strategy.model_dump()

        assert isinstance(serialized, dict)
        assert serialized["strategy_id"] == "strategy_001"
        assert serialized["fitness"] == 0.9


class TestGenerationModel:
    """测试Generation模型"""

    def test_generation_creation_valid(self) -> None:
        """测试有效代数创建"""
        strategies = [
            Strategy(strategy_id="s1", code="def s1(): pass", fitness=0.8, metrics={}),
            Strategy(strategy_id="s2", code="def s2(): pass", fitness=0.9, metrics={}),
        ]

        generation = Generation(
            generation_id="gen_001",
            run_id="run_001",
            generation_number=1,
            strategies=strategies,
        )

        assert generation.generation_id == "gen_001"
        assert generation.run_id == "run_001"
        assert generation.generation_number == 1
        assert len(generation.strategies) == 2

    def test_generation_required_fields(self) -> None:
        """测试代数必需字段验证"""
        with pytest.raises(ValidationError) as exc_info:
            Generation.model_validate({})

        errors = exc_info.value.errors()
        required_fields = {"generation_id", "run_id", "generation_number", "strategies"}
        error_fields = {error["loc"][0] for error in errors}

        assert required_fields.issubset(error_fields)

    def test_generation_number_type_validation(self) -> None:
        """测试generation_number字段类型验证"""
        generation_data = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": "invalid_number",  # 应该是int
            "strategies": [],
        }

        with pytest.raises(ValidationError) as exc_info:
            Generation.model_validate(generation_data)

        errors = exc_info.value.errors()
        number_error = next((e for e in errors if e["loc"][0] == "generation_number"), None)
        assert number_error is not None

    def test_generation_strategies_validation(self) -> None:
        """测试strategies字段验证"""
        # 无效的策略数据
        invalid_strategy = {
            "strategy_id": "s1",
            # 缺少必需字段
        }

        generation_data = {
            "generation_id": "gen_001",
            "run_id": "run_001",
            "generation_number": 1,
            "strategies": [invalid_strategy],
        }

        with pytest.raises(ValidationError):
            Generation.model_validate(generation_data)


class TestEvolutionRunModel:
    """测试EvolutionRun模型"""

    def test_evolution_run_creation_valid(self) -> None:
        """测试有效进化运行创建"""
        start_time = datetime(2024, 1, 1, 10, 0, 0)
        end_time = datetime(2024, 1, 1, 11, 0, 0)

        evolution_run = EvolutionRun(
            run_id="run_001",
            start_time=start_time,
            end_time=end_time,
            status="completed",
            generations=[],
        )

        assert evolution_run.run_id == "run_001"
        assert evolution_run.start_time == start_time
        assert evolution_run.end_time == end_time
        assert evolution_run.status == "completed"
        assert evolution_run.generations == []

    def test_evolution_run_required_fields(self) -> None:
        """测试进化运行必需字段验证"""
        with pytest.raises(ValidationError) as exc_info:
            EvolutionRun.model_validate({})

        errors = exc_info.value.errors()
        required_fields = {"run_id", "start_time"}
        error_fields = {error["loc"][0] for error in errors}

        assert required_fields.issubset(error_fields)

    def test_evolution_run_optional_fields(self) -> None:
        """测试进化运行可选字段"""
        evolution_run = EvolutionRun(
            run_id="run_001",
            start_time=datetime.now(),
            end_time=None,
            status="completed",
        )

        # 可选字段应该有默认值
        assert evolution_run.end_time is None
        assert evolution_run.status == "completed"
        assert evolution_run.generations == []

    def test_evolution_run_datetime_validation(self) -> None:
        """测试日期时间字段验证"""
        run_data = {
            "run_id": "run_001",
            "start_time": "invalid_datetime",  # 应该是datetime
        }

        with pytest.raises(ValidationError) as exc_info:
            EvolutionRun.model_validate(run_data)

        errors = exc_info.value.errors()
        datetime_error = next((e for e in errors if e["loc"][0] == "start_time"), None)
        assert datetime_error is not None

    def test_evolution_run_with_generations(self) -> None:
        """测试包含代数的进化运行"""
        strategy = Strategy(strategy_id="s1", code="def s1(): pass", fitness=0.8, metrics={})

        generation = Generation(
            generation_id="gen_001",
            run_id="run_001",
            generation_number=1,
            strategies=[strategy],
        )

        evolution_run = EvolutionRun(
            run_id="run_001",
            start_time=datetime.now(),
            end_time=None,
            status="completed",
            generations=[generation],
        )

        assert len(evolution_run.generations) == 1
        assert evolution_run.generations[0].generation_id == "gen_001"


class TestModelIntegration:
    """测试模型集成功能"""

    def test_nested_model_validation(self) -> None:
        """测试嵌套模型验证"""
        # 创建完整的嵌套结构
        strategy = Strategy(
            strategy_id="strategy_001",
            code="def my_strategy(): return True",
            fitness=0.95,
            metrics={"return": 0.15, "sharpe": 1.2},
        )

        generation = Generation(
            generation_id="gen_001",
            run_id="run_001",
            generation_number=1,
            strategies=[strategy],
        )

        evolution_run = EvolutionRun(
            run_id="run_001",
            start_time=datetime.now(),
            end_time=datetime.now(),
            status="completed",
            generations=[generation],
        )

        # 验证嵌套结构
        assert len(evolution_run.generations) == 1
        assert len(evolution_run.generations[0].strategies) == 1
        assert evolution_run.generations[0].strategies[0].strategy_id == "strategy_001"

    def test_model_json_serialization(self) -> None:
        """测试模型JSON序列化"""
        strategy = Strategy(
            strategy_id="s1",
            code="def s1(): pass",
            fitness=0.8,
            metrics={"test": 1},
        )

        # 测试JSON序列化
        json_str = strategy.model_dump_json()
        assert isinstance(json_str, str)

        # 测试反序列化
        strategy_dict = strategy.model_dump()
        new_strategy = Strategy(**strategy_dict)
        assert new_strategy.strategy_id == strategy.strategy_id

    def test_field_descriptions(self) -> None:
        """测试字段描述"""
        # 验证模型字段有适当的描述
        strategy_fields = Strategy.model_fields

        assert strategy_fields["strategy_id"].description
        assert strategy_fields["code"].description
        assert strategy_fields["fitness"].description
        assert strategy_fields["metrics"].description
