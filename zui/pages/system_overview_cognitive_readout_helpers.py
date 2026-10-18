"""
文件路径：zui/pages/system_overview_cognitive_readout_helpers.py
文件名：system_overview_cognitive_readout_helpers.py
文件职责：承接系统概览页 cognitive readout 的纯汇总与纯展示拼装逻辑，避免主页面文件继续膨胀。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

JsonDict = dict[str, object]


def _dict_value(source: Mapping[str, object] | None, key: str) -> JsonDict:
    if not isinstance(source, Mapping):
        return {}
    value = source.get(key)
    if isinstance(value, Mapping):
        return {str(item_key): item for item_key, item in value.items()}
    return {}


def _list_value(source: Mapping[str, object] | None, key: str) -> list[object]:
    if not isinstance(source, Mapping):
        return []
    value = source.get(key)
    if isinstance(value, list):
        return list(value)
    return []


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        try:
            return int(value)
        except (ValueError, OverflowError):
            return 0
    if isinstance(value, str):
        try:
            return int(value.strip() or "0")
        except (TypeError, ValueError, OverflowError):
            return 0
    return 0


def build_cognitive_readout_summary(
    *,
    review_memory: Mapping[str, object] | None,
    strategy_quality: Mapping[str, object] | None,
    rl_attribution: Mapping[str, object] | None = None,
) -> JsonDict:
    warnings = _list_value(review_memory, "active_experience_warnings")[:3]
    quality_summary = _dict_value(strategy_quality, "summary")
    memory_summary = _dict_value(review_memory, "summary")
    rl_global_summary = _dict_value(rl_attribution, "global_summary")
    memory_lane_priority_order = _list_value(
        memory_summary,
        "source_lane_priority_order",
    )
    has_memory_lane_priority_order = isinstance(
        memory_summary.get("source_lane_priority_order"),
        list,
    )
    quality_lane_priority_order = _list_value(
        quality_summary,
        "source_lane_priority_order",
    )
    rl_root_cause_priority = [
        item
        for item in _list_value(rl_attribution, "root_cause_priority")[:3]
        if isinstance(item, Mapping)
    ]
    rl_by_trader = _dict_value(rl_attribution, "by_trader")
    return {
        "warning_count": int(len(warnings)),
        "review_memory_as_of_date": str(review_memory.get("as_of_date") or "") if review_memory else "",
        "strategy_quality_as_of_date": str(strategy_quality.get("as_of_date") or "") if strategy_quality else "",
        "warnings": warnings,
        "case_count": _int_or_zero(quality_summary.get("case_count")),
        "issue_type_count": _int_or_zero(quality_summary.get("issue_type_count")),
        "primary_focus_code": str(quality_summary.get("primary_focus_code") or ""),
        "primary_focus_summary": str(
            quality_summary.get("primary_focus_summary") or ""
        ),
        "source_lane_priority_order": (
            memory_lane_priority_order
            if has_memory_lane_priority_order
            else quality_lane_priority_order
        ),
        "rl_attribution_status": (
            str(rl_attribution.get("status") or "")
            if isinstance(rl_attribution, Mapping)
            else ""
        ),
        "rl_attribution_headline": str(rl_global_summary.get("headline") or ""),
        "rl_attribution_claim_boundary": str(
            rl_global_summary.get("claim_boundary") or ""
        ),
        "rl_attribution_next_focus": str(rl_global_summary.get("next_focus") or ""),
        "rl_attribution_root_cause_priority": rl_root_cause_priority,
        "rl_attribution_by_trader": rl_by_trader,
        "review_memory_path": (
            str(review_memory.get("_snapshot_path") or "")
            if isinstance(review_memory, Mapping)
            else ""
        ),
        "strategy_quality_path": (
            str(strategy_quality.get("_snapshot_path") or "")
            if isinstance(strategy_quality, Mapping)
            else ""
        ),
        "rl_attribution_path": (
            str(rl_attribution.get("_snapshot_path") or "")
            if isinstance(rl_attribution, Mapping)
            else ""
        ),
        "rl_attribution_as_of_date": (
            str(rl_attribution.get("as_of_date") or "")
            if isinstance(rl_attribution, Mapping)
            else ""
        ),
        "rl_attribution_window_end": (
            str(rl_attribution.get("window_end") or "")
            if isinstance(rl_attribution, Mapping)
            else ""
        ),
        "rl_attribution_generated_at": (
            str(rl_attribution.get("generated_at") or "")
            if isinstance(rl_attribution, Mapping)
            else ""
        ),
    }


def format_cognitive_warning_line(item: Mapping[str, object]) -> str:
    source_lane = str(item.get("source_lane") or "unknown")
    research_candidate = bool(item.get("research_candidate"))
    return (
        f"  - {str(item.get('summary') or '暂无摘要')}｜范围={str(item.get('scope') or 'scope=unknown')}"
        f"｜来源={humanize_cognitive_source_lane(source_lane)}｜性质={'研究候选' if research_candidate else '正式优先'}｜命中={_int_or_zero(item.get('hit_count'))}"
        + (
            f"｜最近={str(item.get('last_hit_date') or '')}"
            if str(item.get("last_hit_date") or "").strip()
            else ""
        )
    )


def humanize_cognitive_source_lane(source_lane: str) -> str:
    lane = str(source_lane or "").strip().lower()
    if lane == "real":
        return "正式真实(real)"
    if lane == "paper":
        return "纸面验证(paper)"
    if lane == "backfill":
        return "历史回放(backfill)"
    if lane == "replay":
        return "历史回放(replay)"
    return f"未知({lane or 'unknown'})"


def build_cognitive_lane_priority_line(priority_order: Sequence[str]) -> str:
    normalized = [
        str(item or "").strip().lower()
        for item in priority_order
        if str(item or "").strip()
    ]
    if not normalized:
        return ""
    return "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"


def humanize_rl_root_cause_code(code: str) -> str:
    mapping = {
        "selection_quality_weak": "上游选股质量偏弱",
        "execution_constraint_drag": "执行/现金约束拖累",
        "governance_or_risk_drag": "治理/风控门禁拖累",
        "market_regime_mismatch": "市场环境失配",
        "evidence_still_incomplete": "证据仍不完整",
    }
    return mapping.get(str(code or ""), str(code or "unknown"))


def build_rl_attribution_trader_lines(
    *,
    priority_items: Sequence[Mapping[str, object]],
    by_trader: Mapping[str, object],
) -> list[str]:
    ordered: list[str] = []
    for item in priority_items[:2]:
        refs = _list_value(item, "evidence_refs")
        for ref in refs:
            trader_type = str(ref).split(".")[-1].strip().lower()
            if trader_type and trader_type in by_trader and trader_type not in ordered:
                ordered.append(trader_type)
            if len(ordered) >= 2:
                break
        if len(ordered) >= 2:
            break
    if not ordered:
        ordered = [str(x) for x in list(by_trader.keys())[:2] if str(x).strip()]

    lines: list[str] = []
    for trader_type in ordered[:2]:
        row = _dict_value(by_trader, trader_type)
        if not row:
            continue
        root_cause_code = str(row.get("root_cause_code") or "")
        next_focus = str(row.get("recommended_next_focus") or "").strip()
        execution = _dict_value(row, "execution_quality_summary")
        evidence_source = str(execution.get("evidence_source") or "").strip()
        label = humanize_rl_root_cause_code(root_cause_code)
        line = f"  - {trader_type}：{label}"
        if evidence_source == "research_policy_raw_seat_local":
            line += "｜执行事实来源=research-only policy RAW 回放"
        elif evidence_source in {"formal_current_offline_eval", "formal_current_promotion_evidence"}:
            line += "｜执行事实来源=formal-current"
        if next_focus:
            line += f"｜下一步={next_focus}"
        lines.append(line)
    return lines


def build_cognitive_readout_display_blocks(
    cognitive: Mapping[str, object],
) -> JsonDict:
    primary_focus_summary = str(cognitive.get("primary_focus_summary") or "").strip()
    warnings = _list_value(cognitive, "warnings")
    rl_headline = str(cognitive.get("rl_attribution_headline") or "").strip()
    rl_claim_boundary = str(
        cognitive.get("rl_attribution_claim_boundary") or ""
    ).strip()
    rl_next_focus = str(cognitive.get("rl_attribution_next_focus") or "").strip()
    rl_root_cause_priority = _list_value(cognitive, "rl_attribution_root_cause_priority")
    rl_by_trader = _dict_value(cognitive, "rl_attribution_by_trader")
    rl_priority_lines: list[str] = []
    for item in rl_root_cause_priority[:3]:
        if not isinstance(item, Mapping):
            continue
        summary = str(item.get("summary") or "").strip()
        code = str(item.get("code") or "").strip()
        weight = item.get("weight")
        weight_label = f"{float(weight) * 100:.0f}%" if isinstance(weight, (int, float)) else "-"
        humanized = humanize_rl_root_cause_code(code)
        if summary or humanized:
            rl_priority_lines.append(
                f"  - {humanized}｜权重={weight_label}｜{summary or code}"
            )
    rl_trader_lines = build_rl_attribution_trader_lines(
        priority_items=[item for item in rl_root_cause_priority if isinstance(item, Mapping)],
        by_trader=rl_by_trader,
    )
    source_lane_priority_order = [
        str(item)
        for item in _list_value(cognitive, "source_lane_priority_order")
    ]

    blocks: JsonDict = {
        "lane_priority_line": build_cognitive_lane_priority_line(
            source_lane_priority_order
        ),
        "primary_focus_line": (
            f"- 快照首要修复点（日期={str(cognitive.get('strategy_quality_as_of_date') or 'unavailable')}）： {primary_focus_summary}"
            if primary_focus_summary
            else ""
        ),
        "warning_header": f"- 快照经验提醒（日期={str(cognitive.get('review_memory_as_of_date') or 'unavailable')}）：" if warnings else "",
        "warning_lines": [
            format_cognitive_warning_line(item)
            for item in warnings[:3]
            if isinstance(item, Mapping)
        ],
        "rl_attribution_header": "- RL 归因摘要（只读）："
        if rl_headline
        or rl_claim_boundary
        or rl_next_focus
        or rl_priority_lines
        or rl_trader_lines
        else "",
        "rl_attribution_headline_line": f"  - 快照判断：{rl_headline}" if rl_headline else "",
        "rl_attribution_claim_boundary_line": (
            f"  - 结论边界：{rl_claim_boundary}" if rl_claim_boundary else ""
        ),
        "rl_attribution_next_focus_line": f"  - 下一步：{rl_next_focus}" if rl_next_focus else "",
        "rl_attribution_priority_header": "- RL 根因优先级：" if rl_priority_lines else "",
        "rl_attribution_priority_lines": rl_priority_lines,
        "rl_attribution_trader_header": "- RL 按 Trader 提示：" if rl_trader_lines else "",
        "rl_attribution_trader_lines": rl_trader_lines,
        "source_caption": "",
    }

    path_bits = []
    if str(cognitive.get("review_memory_path") or "").strip():
        path_bits.append(f"memory=`{str(cognitive.get('review_memory_path') or '')}`（日期={str(cognitive.get('review_memory_as_of_date') or 'unavailable')}）")
    if str(cognitive.get("strategy_quality_path") or "").strip():
        path_bits.append(
            f"quality=`{str(cognitive.get('strategy_quality_path') or '')}`（日期={str(cognitive.get('strategy_quality_as_of_date') or 'unavailable')}）"
        )
    if str(cognitive.get("rl_attribution_path") or "").strip():
        path_bits.append(
            f"rl=`{str(cognitive.get('rl_attribution_path') or '')}`"
        )
        rl_window_end = str(cognitive.get("rl_attribution_window_end") or "").strip()
        rl_generated_at = str(cognitive.get("rl_attribution_generated_at") or "").strip()
        if rl_window_end or rl_generated_at:
            path_bits.append(
                "RL归因窗口终点="
                f"{rl_window_end or '-'}；生成时间={rl_generated_at or '-'}"
            )
    if path_bits:
        blocks["source_caption"] = "来源：" + "；".join(path_bits)

    return blocks


__all__ = [
    "build_cognitive_lane_priority_line",
    "build_cognitive_readout_display_blocks",
    "build_cognitive_readout_summary",
    "build_rl_attribution_trader_lines",
    "format_cognitive_warning_line",
    "humanize_cognitive_source_lane",
    "humanize_rl_root_cause_code",
]
