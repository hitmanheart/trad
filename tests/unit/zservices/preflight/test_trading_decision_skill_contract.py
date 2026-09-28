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
SCHEMA_PATH = PROJECT_ROOT / "config" / "schemas" / "trading_decision_v2.schema.json"
SKILLS_ROOT = PROJECT_ROOT / "ai_trading" / "skills"
STOCK_DISCOVERY_ROOT = SKILLS_ROOT / "stock-discovery"
MARKET_RESEARCH_ROOT = SKILLS_ROOT / "market-research"
TRADING_DECISION_ROOT = SKILLS_ROOT / "trading-decision"
PERFORMANCE_RETRO_ROOT = SKILLS_ROOT / "performance-retro"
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


def _const_or_enum_nodes(value: object) -> list[dict[str, object]]:
    if isinstance(value, dict):
        nodes = [value] if "const" in value or "enum" in value else []
        for child in value.values():
            nodes.extend(_const_or_enum_nodes(child))
        return nodes
    if isinstance(value, list):
        nodes: list[dict[str, object]] = []
        for child in value:
            nodes.extend(_const_or_enum_nodes(child))
        return nodes
    return []


def test_trading_decision_schema_has_one_research_track_and_four_seats() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert schema["additionalProperties"] is False
    assert schema["properties"]["schema_version"]["const"] == "trading_decision_v2"
    assert schema["properties"]["external_evidence"]["maxItems"] == 20
    decisions = schema["properties"]["decisions_by_trader"]
    assert set(decisions["required"]) == TRADERS
    assert set(decisions["properties"]) == TRADERS
    assert schema["$defs"]["target"]["additionalProperties"] is False
    portfolio_target = schema["$defs"]["portfolioTarget"]
    assert portfolio_target["additionalProperties"] is False
    assert set(portfolio_target["properties"]) == set(portfolio_target["required"])


def test_trading_decision_schema_types_every_const_and_enum_for_responses() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    nodes = _const_or_enum_nodes(schema)
    assert nodes
    assert all(node.get("type") == "string" for node in nodes)


def test_trading_decision_schema_is_strict_provider_compatible() -> None:
    """Every closed object must require each property for strict Responses schemas."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    violations: list[str] = []

    def walk(value: object, path: str = "$") -> None:
        if isinstance(value, dict):
            properties = value.get("properties")
            if isinstance(properties, dict) and value.get("additionalProperties") is False:
                required = value.get("required")
                if not isinstance(required, list) or set(required) != set(properties):
                    violations.append(path)
            for key, child in value.items():
                walk(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")

    walk(schema)
    assert violations == []
    target_price = schema["$defs"]["target"]["properties"]["comfortable_buy_price"]
    assert target_price["type"] == ["number", "null"]
    event = schema["$defs"]["externalEvidence"]["properties"]["event"]
    assert event["type"] == ["object", "null"]


def test_trading_decision_schema_excludes_orders_and_confidence() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    property_names = _property_names(schema)

    assert "orders" not in property_names
    assert "order" not in property_names
    assert "confidence" not in property_names
    assert "target_position_seat_local" in property_names
    assert "target_position_account" in property_names
    assert "portfolio_targets" in property_names
    assert "supporting_evidence_refs" in property_names
    assert "opposing_evidence_refs" in property_names
    assert "invalidation_condition" in property_names
    assert "cash_comparison_status" in property_names
    assert "abstain_reason" in property_names
    assert "policy_identity" not in property_names
    assert "upstream_identity_refs" not in property_names
    assert "external_evidence" in property_names


def test_trading_decision_schema_reason_codes_match_compiler() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    schema_reason_codes = schema["$defs"]["target"]["properties"]["reason_codes"]["items"]["enum"]

    assert set(schema_reason_codes) == set(AI_DECISION_REASON_CODES)
    target_properties = schema["$defs"]["target"]["properties"]
    assert target_properties["reason_codes"]["minItems"] == 1
    assert target_properties["evidence_refs"]["minItems"] == 1


def test_trading_decision_skill_has_only_two_routed_references() -> None:
    skill = (TRADING_DECISION_ROOT / "SKILL.md").read_text(encoding="utf-8")
    reference_files = sorted(path.name for path in (TRADING_DECISION_ROOT / "references").glob("*.md"))

    assert reference_files == ["evidence-policy.md", "output-contract.md"]
    assert "references/evidence-policy.md" in skill
    assert "references/output-contract.md" in skill
    assert "config/schemas/trading_decision_v2.schema.json" in (TRADING_DECISION_ROOT / "references" / "output-contract.md").read_text(encoding="utf-8")
    assert not (TRADING_DECISION_ROOT / "scripts").exists()
    assert not (TRADING_DECISION_ROOT / "assets").exists()


def test_trading_decision_documents_bind_evidence_gap_to_gap_pointer() -> None:
    skill = (TRADING_DECISION_ROOT / "SKILL.md").read_text(encoding="utf-8")
    output_contract = (TRADING_DECISION_ROOT / "references" / "output-contract.md").read_text(
        encoding="utf-8"
    )
    evidence_policy = (TRADING_DECISION_ROOT / "references" / "evidence-policy.md").read_text(
        encoding="utf-8"
    )

    for text in (skill, output_contract, evidence_policy):
        assert "evidence_gap" in text
        assert "/model_input/evidence_gaps/<index>" in text


def test_three_daily_skills_split_discovery_research_and_portfolio_decision() -> None:
    discovery_skill = (STOCK_DISCOVERY_ROOT / "SKILL.md").read_text(encoding="utf-8")
    market_skill = (MARKET_RESEARCH_ROOT / "SKILL.md").read_text(encoding="utf-8")
    decision_skill = (TRADING_DECISION_ROOT / "SKILL.md").read_text(encoding="utf-8")
    performance_skill = (PERFORMANCE_RETRO_ROOT / "SKILL.md").read_text(encoding="utf-8")
    evidence_policy = (TRADING_DECISION_ROOT / "references" / "evidence-policy.md").read_text(encoding="utf-8")
    output_contract = (TRADING_DECISION_ROOT / "references" / "output-contract.md").read_text(encoding="utf-8")

    assert "rank `21..28`" in discovery_skill
    assert "Do not use a fixed nomination count" in discovery_skill
    assert "Do not browse, call MCP" in discovery_skill
    assert "no more than 12 symbols" in market_skill
    assert "external_evidence" in market_skill
    assert "Do not read other local runtime files" in market_skill
    assert "common examples, not an exhaustive checklist" in market_skill
    assert "allocate the bounded research budget by expected decision impact" in market_skill
    assert "status=no_matching_events" in market_skill
    assert "first research action must therefore be one bounded allowlisted MCP or web-search scan" in market_skill
    assert "Do not produce targets" in market_skill
    assert "Do not perform additional browsing or MCP calls" in decision_skill
    assert "read-only calculations, comparisons, statistics, and counterexample checks" in decision_skill
    assert "examples, not an exhaustive checklist" in decision_skill
    assert "Use all supplied relevant evidence" in decision_skill
    assert "Do not impose a fixed count on positive discovery targets" in decision_skill
    assert "matching evidence category" in decision_skill
    assert "Do not read other local runtime files" in decision_skill
    assert "recurring decision-relevant gaps belong in `performance-retro`" in decision_skill
    assert "existing upstream compact-request producer" in performance_skill
    assert "Return only the `trading_decision_v2` structure" in decision_skill
    assert "Copy every symbol exactly as supplied" in decision_skill
    assert "build one symbol-keyed map" in decision_skill
    assert "an input occurrence is not a separate target" in decision_skill
    assert "deterministic self-check" in decision_skill
    assert "the compiler will not merge maxima or scale weights" in decision_skill.lower()
    assert "cash_comparison_status" in decision_skill
    assert "Copy each target symbol byte-for-byte" in output_contract
    assert "Build the final seat output as a symbol-keyed map" in output_contract
    assert "Top-level `portfolio_targets`" in output_contract
    assert "/external_evidence/<index>" in evidence_policy


def test_daily_skills_define_the_quality_funnel_without_a_new_score_contract() -> None:
    discovery_skill = (STOCK_DISCOVERY_ROOT / "SKILL.md").read_text(encoding="utf-8")
    market_skill = (MARKET_RESEARCH_ROOT / "SKILL.md").read_text(encoding="utf-8")
    source_policy = (MARKET_RESEARCH_ROOT / "references/source-policy.md").read_text(encoding="utf-8")
    decision_skill = (TRADING_DECISION_ROOT / "SKILL.md").read_text(encoding="utf-8")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert "cash only as opportunity-cost baselines" in discovery_skill
    assert "historical background as the sole positive catalyst" in market_skill
    assert "cannot independently justify new exposure" in source_policy
    assert "may perform one bounded native web-search pass" in source_policy
    assert "endpoint, observation or trade date, metric and window" in source_policy
    assert "https://tushare.pro/" in source_policy
    assert "event_risk.scan_due=true" in source_policy
    assert "not a fresh scan result" in source_policy
    assert "Do not impose a fixed count of exposure increases" in decision_skill
    assert "Every target that increases exposure must include it" in decision_skill
    assert "A RAW zero-to-positive change must include `raw_override`" in decision_skill
    assert "quality_score" not in _property_names(schema)
    assert "confidence" not in _property_names(schema)


def test_live_ai_policy_identity_is_documented_without_hard_coding_a_version() -> None:
    policy = json.loads((PROJECT_ROOT / "config/ai_trading_decision_policy.json").read_text(encoding="utf-8"))
    contracts = (PROJECT_ROOT / "docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")

    assert policy["policy_version"] in contracts
    assert f"`{policy['provider']} / {policy['model']} / {policy['reasoning_effort']}`" in contracts


def test_stock_discovery_is_one_file_without_code_assets() -> None:
    assert sorted(path.name for path in STOCK_DISCOVERY_ROOT.iterdir()) == ["SKILL.md"]


def test_market_research_has_one_reference_and_no_code_assets() -> None:
    skill = (MARKET_RESEARCH_ROOT / "SKILL.md").read_text(encoding="utf-8")
    reference_files = sorted(path.name for path in (MARKET_RESEARCH_ROOT / "references").glob("*.md"))

    assert reference_files == ["source-policy.md"]
    assert "references/source-policy.md" in skill
    assert not (MARKET_RESEARCH_ROOT / "scripts").exists()
    assert not (MARKET_RESEARCH_ROOT / "assets").exists()
