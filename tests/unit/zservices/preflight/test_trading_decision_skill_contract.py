"""
文件路径：tests/unit/zservices/preflight/test_trading_decision_skill_contract.py
文件名：test_trading_decision_skill_contract.py
文件职责：验证 research-only trading-decision skill 与唯一机器输出 schema 的边界。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.ai_trading_decision_plan_compiler import AI_DECISION_REASON_CODES

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SCHEMA_PATH = PROJECT_ROOT / "config" / "schemas" / "trading_decision_v1.schema.json"
SKILL_ROOT = PROJECT_ROOT / ".agents" / "skills" / "trading-decision"
TRADERS = {"stable", "trend", "opportunistic", "explorer"}


def _property_names(value: object) -> set[str]:
    if isinstance(value, dict):
        properties = value.get("properties")
        names = set(properties) if isinstance(properties, dict) else set()
        for child in value.values():
            names.update(_property_names(child))
        return names
    if isinstance(value, list):
        list_names: set[str] = set()
        for child in value:
            list_names.update(_property_names(child))
        return list_names
    return set()


def test_trading_decision_schema_has_one_research_track_and_four_seats() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert schema["additionalProperties"] is False
    assert schema["properties"]["schema_version"]["const"] == "trading_decision_v1"
    decisions = schema["properties"]["decisions_by_trader"]
    assert set(decisions["required"]) == TRADERS
    assert set(decisions["properties"]) == TRADERS
    assert schema["$defs"]["target"]["additionalProperties"] is False


def test_trading_decision_schema_excludes_orders_and_confidence() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    property_names = _property_names(schema)

    assert "orders" not in property_names
    assert "order" not in property_names
    assert "confidence" not in property_names
    assert "target_position_seat_local" in property_names
    assert "abstain_reason" in property_names
    assert "policy_identity" not in property_names
    assert "upstream_identity_refs" not in property_names


def test_trading_decision_schema_reason_codes_match_compiler() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    schema_reason_codes = schema["$defs"]["target"]["properties"]["reason_codes"]["items"][
        "enum"
    ]

    assert set(schema_reason_codes) == set(AI_DECISION_REASON_CODES)
    target_properties = schema["$defs"]["target"]["properties"]
    assert target_properties["reason_codes"]["minItems"] == 1
    assert target_properties["evidence_refs"]["minItems"] == 1


def test_trading_decision_skill_has_only_two_routed_references() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    reference_files = sorted(
        path.name for path in (SKILL_ROOT / "references").glob("*.md")
    )

    assert reference_files == ["evidence-policy.md", "output-contract.md"]
    assert "references/evidence-policy.md" in skill
    assert "references/output-contract.md" in skill
    assert "config/schemas/trading_decision_v1.schema.json" in (
        SKILL_ROOT / "references" / "output-contract.md"
    ).read_text(encoding="utf-8")
    assert not (SKILL_ROOT / "scripts").exists()
    assert not (SKILL_ROOT / "assets").exists()
