"""
测试end_time字段从str改为datetime|None的兼容性测试
"""

import json

from datetime import datetime

import pytest

from pydantic import ValidationError

from api.models.evolution_models import EvolutionRun


class TestEndTimeDatetimeFix:
    """测试end_time字段类型修改的兼容性"""

    def test_datetime_type_assignment(self):
        """测试datetime对象直接赋值"""
        end_dt = datetime(2024, 1, 1, 12, 0, 0)
        run = EvolutionRun(
            run_id="test-001", start_time=datetime(2024, 1, 1, 10, 0, 0), end_time=end_dt, status="completed"
        )
        assert run.end_time == end_dt
        assert isinstance(run.end_time, datetime)

    def test_none_value_assignment(self):
        """测试None值赋值"""
        run = EvolutionRun(
            run_id="test-002", start_time=datetime(2024, 1, 1, 10, 0, 0), end_time=None, status="running"
        )
        assert run.end_time is None

    def test_json_serialization_iso_format(self):
        """测试JSON序列化使用ISO格式"""
        end_dt = datetime(2024, 1, 1, 12, 30, 45)
        run = EvolutionRun(
            run_id="test-003", start_time=datetime(2024, 1, 1, 10, 0, 0), end_time=end_dt, status="completed"
        )

        json_str = run.model_dump_json()
        data = json.loads(json_str)

        # 验证ISO格式
        assert data["end_time"] == "2024-01-01T12:30:45"

        # 验证可反序列化
        parsed_run = EvolutionRun(**data)
        assert parsed_run.end_time == end_dt

    def test_json_serialization_none(self):
        """测试None值的JSON序列化"""
        run = EvolutionRun(
            run_id="test-004", start_time=datetime(2024, 1, 1, 10, 0, 0), end_time=None, status="running"
        )

        json_str = run.model_dump_json()
        data = json.loads(json_str)

        assert data["end_time"] is None

    def test_schema_validation_datetime_or_none(self):
        """测试模式验证datetime或None"""
        schema = EvolutionRun.model_json_schema()
        end_time_schema = schema["properties"]["end_time"]

        # 验证允许datetime或null
        assert "anyOf" in end_time_schema
        types = [item["type"] for item in end_time_schema["anyOf"]]
        assert "string" in types  # ISO datetime string
        assert "null" in types

    def test_backward_compatibility_str_input(self):
        """测试向后兼容字符串输入"""
        # 测试从字符串ISO格式解析
        run = EvolutionRun(
            run_id="test-005",
            start_time=datetime(2024, 1, 1, 10, 0, 0),
            end_time="2024-01-01T12:30:45",
            status="completed",
        )

        expected_dt = datetime(2024, 1, 1, 12, 30, 45)
        assert run.end_time == expected_dt
        assert isinstance(run.end_time, datetime)

    def test_invalid_datetime_format_raises_error(self):
        """测试无效日期格式应抛出错误"""
        with pytest.raises(ValidationError):
            EvolutionRun(
                run_id="test-006",
                start_time=datetime(2024, 1, 1, 10, 0, 0),
                end_time="invalid-datetime-string",
                status="completed",
            )

    def test_mongodb_compatibility(self):
        """测试MongoDB兼容性"""
        # 模拟从MongoDB返回的数据
        mongo_data = {
            "run_id": "mongo-test-001",
            "start_time": datetime(2024, 1, 1, 9, 0, 0),
            "end_time": datetime(2024, 1, 1, 11, 30, 0),
            "status": "completed",
        }

        # 直接使用datetime对象
        run = EvolutionRun(**mongo_data)
        assert run.end_time == mongo_data["end_time"]
        assert isinstance(run.end_time, datetime)
