"""API模型测试模块

测试api/models/evolution_models.py中定义的Pydantic模型，包括：
- Strategy模型验证和序列化
- Generation模型验证和序列化
- EvolutionRun模型验证和序列化
- 模型字段验证和错误处理
"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from api.models.evolution_models import EvolutionRun, Generation, Strategy


class TestStrategyModel:
    """测试Strategy模型"""

    def test_strategy_creation_valid(self):
        """测试有效数据创建Strategy"""
        strategy_data = {
            "strategy_id": "strat_001",
            "code": "def strategy(): return 'buy'",
            "fitness": 0.85,
            "metrics": {"return": 0.15, "sharpe_ratio": 1.2, "max_drawdown": 0.05},
        }

        strategy = Strategy(**strategy_data)

        assert strategy.strategy_id == "strat_001"
        assert strategy.code == "def strategy(): return 'buy'"
        assert strategy.fitness == 0.85
        assert strategy.metrics["return"] == 0.15
        assert strategy.metrics["sharpe_ratio"] == 1.2
        assert strategy.metrics["max_drawdown"] == 0.05

    def test_strategy_serialization(self):
        """测试Strategy序列化"""
        strategy = Strategy(
            strategy_id="strat_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics={"return": 0.15},
        )

        # 测试转换为字典
        strategy_dict = strategy.dict()
        assert isinstance(strategy_dict, dict)
        assert strategy_dict["strategy_id"] == "strat_001"
        assert strategy_dict["fitness"] == 0.85

        # 测试JSON序列化
        strategy_json = strategy.json()
        assert isinstance(strategy_json, str)
        assert "strat_001" in strategy_json

    def test_strategy_missing_required_fields(self):
        """测试缺少必需字段时的验证错误"""
        # 缺少strategy_id
        with pytest.raises(ValidationError) as exc_info:
            Strategy(code="def strategy(): return 'buy'", fitness=0.85, metrics={"return": 0.15})

        errors = exc_info.value.errors()
        assert any(error["loc"] == ("strategy_id",) for error in errors)
        assert any(error["type"] == "missing" for error in errors)

    def test_strategy_invalid_fitness_type(self):
        """测试无效的fitness类型"""
        with pytest.raises(ValidationError) as exc_info:
            Strategy(
                strategy_id="strat_001",
                code="def strategy(): return 'buy'",
                fitness="invalid",  # 应该是float
                metrics={"return": 0.15},
            )

        errors = exc_info.value.errors()
        assert any(error["loc"] == ("fitness",) for error in errors)

    def test_strategy_empty_metrics(self):
        """测试空的metrics字典"""
        strategy = Strategy(
            strategy_id="strat_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics={},  # 空字典应该是有效的
        )

        assert strategy.metrics == {}

    def test_strategy_complex_metrics(self):
        """测试复杂的metrics数据"""
        complex_metrics = {
            "return": 0.15,
            "sharpe_ratio": 1.2,
            "max_drawdown": 0.05,
            "trades": {"total": 100, "winning": 60, "losing": 40},
            "monthly_returns": [0.01, 0.02, -0.01, 0.03],
        }

        strategy = Strategy(
            strategy_id="strat_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics=complex_metrics,
        )

        assert strategy.metrics["trades"]["total"] == 100
        assert len(strategy.metrics["monthly_returns"]) == 4


class TestGenerationModel:
    """测试Generation模型"""

    def test_generation_creation_valid(self):
        """测试有效数据创建Generation"""
        strategies = [
            Strategy(
                strategy_id="strat_001",
                code="def strategy(): return 'buy'",
                fitness=0.85,
                metrics={"return": 0.15},
            ),
            Strategy(
                strategy_id="strat_002",
                code="def strategy(): return 'sell'",
                fitness=0.75,
                metrics={"return": 0.10},
            ),
        ]

        generation = Generation(
            generation_id="gen_001", run_id="run_001", generation_number=1, strategies=strategies
        )

        assert generation.generation_id == "gen_001"
        assert generation.run_id == "run_001"
        assert generation.generation_number == 1
        assert len(generation.strategies) == 2
        assert generation.strategies[0].strategy_id == "strat_001"

    def test_generation_empty_strategies(self):
        """测试空的策略列表"""
        generation = Generation(
            generation_id="gen_001",
            run_id="run_001",
            generation_number=1,
            strategies=[],  # 空列表应该是有效的
        )

        assert len(generation.strategies) == 0

    def test_generation_invalid_generation_number(self):
        """测试无效的代号"""
        with pytest.raises(ValidationError) as exc_info:
            Generation(
                generation_id="gen_001",
                run_id="run_001",
                generation_number="invalid",  # 应该是int
                strategies=[],
            )

        errors = exc_info.value.errors()
        assert any(error["loc"] == ("generation_number",) for error in errors)

    def test_generation_serialization(self):
        """测试Generation序列化"""
        strategy = Strategy(
            strategy_id="strat_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics={"return": 0.15},
        )

        generation = Generation(
            generation_id="gen_001", run_id="run_001", generation_number=1, strategies=[strategy]
        )

        # 测试转换为字典
        gen_dict = generation.dict()
        assert isinstance(gen_dict, dict)
        assert gen_dict["generation_id"] == "gen_001"
        assert len(gen_dict["strategies"]) == 1
        assert gen_dict["strategies"][0]["strategy_id"] == "strat_001"

    def test_generation_nested_validation(self):
        """测试嵌套的Strategy验证"""
        # 无效的Strategy数据
        with pytest.raises(ValidationError) as exc_info:
            Generation(
                generation_id="gen_001",
                run_id="run_001",
                generation_number=1,
                strategies=[
                    {
                        "strategy_id": "strat_001",
                        "code": "def strategy(): return 'buy'",
                        # 缺少fitness和metrics
                    }
                ],
            )

        errors = exc_info.value.errors()
        # 应该有关于strategies字段的错误
        assert any("strategies" in str(error["loc"]) for error in errors)


class TestEvolutionRunModel:
    """测试EvolutionRun模型"""

    def test_evolution_run_creation_valid(self):
        """测试有效数据创建EvolutionRun"""
        start_time = datetime(2024, 1, 1, 10, 0, 0)
        end_time = datetime(2024, 1, 1, 12, 0, 0)

        run = EvolutionRun(
            run_id="run_001",
            start_time=start_time,
            end_time=end_time,
            status="completed",
            generations=[],
        )

        assert run.run_id == "run_001"
        assert run.start_time == start_time
        assert run.end_time == end_time
        assert run.status == "completed"
        assert len(run.generations) == 0

    def test_evolution_run_optional_end_time(self):
        """测试可选的结束时间"""
        start_time = datetime(2024, 1, 1, 10, 0, 0)

        run = EvolutionRun(
            run_id="run_001",
            start_time=start_time,
            end_time=None,  # 可选字段
            status="running",
        )

        assert run.end_time is None
        assert run.status == "running"

    def test_evolution_run_default_values(self):
        """测试默认值"""
        start_time = datetime(2024, 1, 1, 10, 0, 0)

        run = EvolutionRun(
            run_id="run_001",
            start_time=start_time,
            # 不提供end_time, status, generations
        )

        assert run.end_time is None
        assert run.status == "completed"  # 默认值
        assert run.generations == []  # 默认空列表

    def test_evolution_run_with_generations(self):
        """测试包含代的进化运行"""
        strategy = Strategy(
            strategy_id="strat_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics={"return": 0.15},
        )

        generation = Generation(
            generation_id="gen_001", run_id="run_001", generation_number=1, strategies=[strategy]
        )

        run = EvolutionRun(
            run_id="run_001", start_time=datetime(2024, 1, 1, 10, 0, 0), generations=[generation]
        )

        assert len(run.generations) == 1
        assert run.generations[0].generation_id == "gen_001"
        assert len(run.generations[0].strategies) == 1

    def test_evolution_run_invalid_datetime(self):
        """测试无效的日期时间"""
        with pytest.raises(ValidationError) as exc_info:
            EvolutionRun(
                run_id="run_001",
                start_time="invalid_datetime",  # 应该是datetime对象
                status="completed",
            )

        errors = exc_info.value.errors()
        assert any(error["loc"] == ("start_time",) for error in errors)

    def test_evolution_run_serialization(self):
        """测试EvolutionRun序列化"""
        start_time = datetime(2024, 1, 1, 10, 0, 0)

        run = EvolutionRun(run_id="run_001", start_time=start_time, status="completed")

        # 测试转换为字典
        run_dict = run.dict()
        assert isinstance(run_dict, dict)
        assert run_dict["run_id"] == "run_001"
        assert isinstance(run_dict["start_time"], datetime)

        # 测试JSON序列化
        run_json = run.json()
        assert isinstance(run_json, str)
        assert "run_001" in run_json


class TestModelInteractions:
    """测试模型间的交互"""

    def test_complete_model_hierarchy(self):
        """测试完整的模型层次结构"""
        # 创建策略
        strategies = [
            Strategy(
                strategy_id=f"strat_{i:03d}",
                code=f"def strategy_{i}(): return 'action_{i}'",
                fitness=0.8 + i * 0.01,
                metrics={"return": 0.1 + i * 0.01},
            )
            for i in range(3)
        ]

        # 创建代
        generations = [
            Generation(
                generation_id=f"gen_{i:03d}",
                run_id="run_001",
                generation_number=i + 1,
                strategies=strategies[: i + 1],  # 每代包含不同数量的策略
            )
            for i in range(2)
        ]

        # 创建进化运行
        run = EvolutionRun(
            run_id="run_001",
            start_time=datetime(2024, 1, 1, 10, 0, 0),
            end_time=datetime(2024, 1, 1, 12, 0, 0),
            status="completed",
            generations=generations,
        )

        # 验证完整结构
        assert len(run.generations) == 2
        assert len(run.generations[0].strategies) == 1
        assert len(run.generations[1].strategies) == 2
        assert run.generations[0].strategies[0].fitness == 0.8
        assert run.generations[1].strategies[1].fitness == 0.81

    def test_model_validation_cascade(self):
        """测试模型验证级联"""
        # 在EvolutionRun中包含无效的Generation
        with pytest.raises(ValidationError) as exc_info:
            EvolutionRun(
                run_id="run_001",
                start_time=datetime(2024, 1, 1, 10, 0, 0),
                generations=[
                    {
                        "generation_id": "gen_001",
                        "run_id": "run_001",
                        # 缺少generation_number
                        "strategies": [],
                    }
                ],
            )

        errors = exc_info.value.errors()
        # 应该有关于generations字段的错误
        assert any("generations" in str(error["loc"]) for error in errors)

    def test_model_field_descriptions(self):
        """测试模型字段描述"""
        # 获取模型schema
        strategy_schema = Strategy.schema()
        generation_schema = Generation.schema()
        run_schema = EvolutionRun.schema()

        # 验证字段描述存在
        assert "description" in strategy_schema["properties"]["strategy_id"]
        assert "description" in generation_schema["properties"]["generation_id"]
        assert "description" in run_schema["properties"]["run_id"]

        # 验证描述内容
        assert "唯一标识符" in strategy_schema["properties"]["strategy_id"]["description"]
        assert "唯一标识符" in generation_schema["properties"]["generation_id"]["description"]
        assert "唯一标识符" in run_schema["properties"]["run_id"]["description"]
