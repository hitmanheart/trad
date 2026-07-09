"""
文件路径：tests/unit/zcore/test_system_introspector_type_boundaries.py
文件名：test_system_introspector_type_boundaries.py
文件职责：保护 zcore.introspection.system_introspector 的只读报告不退回开放类型边界。
"""

from __future__ import annotations

from typing import cast, get_type_hints

from zcore.introspection.system_introspector import JsonDict, SystemIntrospector
from zinfra.governance.data_governance_registry import DataGovernanceManager
from zinfra.persistence.unified_data_access_service import UnifiedDataAccessService


class _GovernanceStub:
    def get_data_governance_summary(self) -> JsonDict:
        return {
            "data_types_count": 2,
            "consumers_count": 3,
            "relationships": [{"source": "stock_daily", "consumer": "selector"}],
        }


class _DataServiceStub:
    def get_data_coverage_info(self, data_type: str) -> JsonDict:
        return {"data_type": data_type, "status": "ok"}


def test_system_introspector_public_readouts_return_json_dict() -> None:
    for method_name in (
        "get_registered_ai_roles",
        "get_data_consumption_map",
        "get_evolution_capabilities",
        "get_data_coverage_status",
        "get_system_health_report",
    ):
        hints = get_type_hints(getattr(SystemIntrospector, method_name))
        assert hints["return"] == JsonDict


def test_system_introspector_data_consumption_map_uses_stable_payload() -> None:
    introspector = SystemIntrospector.__new__(SystemIntrospector)
    introspector.governance_manager = cast(DataGovernanceManager, _GovernanceStub())
    introspector.data_service = cast(UnifiedDataAccessService, _DataServiceStub())

    payload = introspector.get_data_consumption_map()

    assert payload["data_types"] == 2
    assert payload["consumers"] == 3
    assert payload["coverage_status"] == "operational"
    assert payload["relationships"] == [{"source": "stock_daily", "consumer": "selector"}]


def test_system_health_report_uses_component_rows() -> None:
    introspector = SystemIntrospector.__new__(SystemIntrospector)
    introspector.governance_manager = cast(DataGovernanceManager, _GovernanceStub())
    introspector.data_service = cast(UnifiedDataAccessService, _DataServiceStub())

    payload = introspector.get_system_health_report()

    assert payload["overall_status"] == "healthy"
    components = payload["components"]
    assert isinstance(components, list)
    assert {str(component["name"]) for component in components} == {
        "数据服务",
        "AI角色",
        "训练系统",
        "数据治理",
    }
