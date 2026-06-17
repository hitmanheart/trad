"""
文件路径：zui/pages/system_overview_cognitive_readout_helpers.py
文件名：system_overview_cognitive_readout_helpers.py
文件职责：承接系统概览页 cognitive readout 的纯汇总与纯展示拼装逻辑，避免主页面文件继续膨胀。
"""

from __future__ import annotations

from typing import Any

from zservices.preflight.cloud_review_payload_service import describe_cloud_review_scene


def build_cognitive_readout_summary(
    *,
    review_memory: dict[str, Any] | None,
    strategy_quality: dict[str, Any] | None,
    cloud_review: dict[str, Any] | None = None,
    rl_attribution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    warnings = (
        list(review_memory.get("active_experience_warnings") or [])[:3]
        if isinstance(review_memory, dict)
        else []
    )
    quality_summary = (
        strategy_quality.get("summary")
        if isinstance(strategy_quality, dict)
        and isinstance(strategy_quality.get("summary"), dict)
        else {}
    )
    memory_summary = (
        review_memory.get("summary")
        if isinstance(review_memory, dict)
        and isinstance(review_memory.get("summary"), dict)
        else {}
    )
    primary_cause = (
        cloud_review.get("primary_cause")
        if isinstance(cloud_review, dict)
        and isinstance(cloud_review.get("primary_cause"), dict)
        else {}
    )
    rl_global_summary = (
        rl_attribution.get("global_summary")
        if isinstance(rl_attribution, dict)
        and isinstance(rl_attribution.get("global_summary"), dict)
        else {}
    )
    return {
        "warning_count": int(len(warnings)),
        "warnings": warnings,
        "case_count": int(quality_summary.get("case_count") or 0),
        "issue_type_count": int(quality_summary.get("issue_type_count") or 0),
        "primary_focus_code": str(quality_summary.get("primary_focus_code") or ""),
        "primary_focus_summary": str(
            quality_summary.get("primary_focus_summary") or ""
        ),
        "source_lane_priority_order": (
            list(memory_summary.get("source_lane_priority_order") or [])
            if isinstance(memory_summary.get("source_lane_priority_order"), list)
            else list(quality_summary.get("source_lane_priority_order") or [])
        ),
        "cloud_guard_grade": (
            str(cloud_review.get("guard_grade") or "")
            if isinstance(cloud_review, dict)
            else ""
        ),
        "cloud_review_scene": (
            str(cloud_review.get("review_scene") or "")
            if isinstance(cloud_review, dict)
            else ""
        ),
        "cloud_evidence_level": (
            str(cloud_review.get("evidence_level") or "")
            if isinstance(cloud_review, dict)
            else ""
        ),
        "cloud_window_end": (
            str(cloud_review.get("window_end") or "")
            if isinstance(cloud_review, dict)
            else ""
        ),
        "cloud_primary_cause_code": str(primary_cause.get("code") or ""),
        "cloud_primary_cause_summary": str(primary_cause.get("summary") or ""),
        "cloud_attribution_breakdown": (
            list(cloud_review.get("attribution_breakdown") or [])[:3]
            if isinstance(cloud_review, dict)
            and isinstance(cloud_review.get("attribution_breakdown"), list)
            else []
        ),
        "cloud_recommendations": (
            [str(x) for x in (cloud_review.get("recommendations") or []) if str(x)][:3]
            if isinstance(cloud_review, dict)
            else []
        ),
        "rl_attribution_status": (
            str(rl_attribution.get("status") or "")
            if isinstance(rl_attribution, dict)
            else ""
        ),
        "rl_attribution_headline": str(rl_global_summary.get("headline") or ""),
        "rl_attribution_claim_boundary": str(
            rl_global_summary.get("claim_boundary") or ""
        ),
        "rl_attribution_next_focus": str(rl_global_summary.get("next_focus") or ""),
        "rl_attribution_root_cause_priority": (
            [
                item
                for item in list(rl_attribution.get("root_cause_priority") or [])[:3]
                if isinstance(item, dict)
            ]
            if isinstance(rl_attribution, dict)
            else []
        ),
        "rl_attribution_by_trader": (
            rl_attribution.get("by_trader")
            if isinstance(rl_attribution, dict)
            and isinstance(rl_attribution.get("by_trader"), dict)
            else {}
        ),
        "review_memory_path": (
            str(review_memory.get("_snapshot_path") or "")
            if isinstance(review_memory, dict)
            else ""
        ),
        "strategy_quality_path": (
            str(strategy_quality.get("_snapshot_path") or "")
            if isinstance(strategy_quality, dict)
            else ""
        ),
        "cloud_review_path": (
            str(cloud_review.get("_snapshot_path") or "")
            if isinstance(cloud_review, dict)
            else ""
        ),
        "rl_attribution_path": (
            str(rl_attribution.get("_snapshot_path") or "")
            if isinstance(rl_attribution, dict)
            else ""
        ),
    }


def format_cognitive_warning_line(item: dict[str, Any]) -> str:
    source_lane = str(item.get("source_lane") or "unknown")
    research_candidate = bool(item.get("research_candidate"))
    return (
        f"  - {str(item.get('summary') or '暂无摘要')}｜范围={str(item.get('scope') or 'scope=unknown')}"
        f"｜来源={humanize_cognitive_source_lane(source_lane)}｜性质={'研究候选' if research_candidate else '正式优先'}｜命中={int(item.get('hit_count') or 0)}"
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


def humanize_cloud_review_scene(scene: str) -> str:
    mapping = {
        "governance_case": "治理案卷复盘",
        "live_plan_case": "正式计划/执行案卷",
        "training_post_eval": "训练后复盘",
        "paper_trading_window": "纸面交易窗口复盘",
        "live_trading_window": "真实交易窗口复盘",
    }
    return mapping.get(str(scene or ""), str(scene or "unknown"))


def describe_cloud_review_scene_text(scene: str) -> str:
    return str(describe_cloud_review_scene(scene) or "").strip()


def build_cognitive_lane_priority_line(priority_order: list[str]) -> str:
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
    priority_items: list[dict[str, Any]],
    by_trader: dict[str, Any],
) -> list[str]:
    ordered: list[str] = []
    for item in priority_items[:2]:
        refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), list) else []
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
        row = by_trader.get(trader_type) if isinstance(by_trader.get(trader_type), dict) else {}
        if not row:
            continue
        root_cause_code = str(row.get("root_cause_code") or "")
        next_focus = str(row.get("recommended_next_focus") or "").strip()
        label = humanize_rl_root_cause_code(root_cause_code)
        line = f"  - {trader_type}：{label}"
        if next_focus:
            line += f"｜下一步={next_focus}"
        lines.append(line)
    return lines


def build_cognitive_readout_display_blocks(
    cognitive: dict[str, Any],
) -> dict[str, Any]:
    primary_focus_summary = str(cognitive.get("primary_focus_summary") or "").strip()
    cloud_primary_cause_summary = str(
        cognitive.get("cloud_primary_cause_summary") or ""
    ).strip()
    cloud_scene = str(cognitive.get("cloud_review_scene") or "").strip()
    cloud_scene_desc = describe_cloud_review_scene_text(cloud_scene)
    cloud_evidence = str(cognitive.get("cloud_evidence_level") or "").strip()
    cloud_window_end = str(cognitive.get("cloud_window_end") or "").strip()
    warnings = (
        cognitive.get("warnings") if isinstance(cognitive.get("warnings"), list) else []
    )
    cloud_recommendations = (
        cognitive.get("cloud_recommendations")
        if isinstance(cognitive.get("cloud_recommendations"), list)
        else []
    )
    cloud_attribution_breakdown = (
        cognitive.get("cloud_attribution_breakdown")
        if isinstance(cognitive.get("cloud_attribution_breakdown"), list)
        else []
    )
    rl_headline = str(cognitive.get("rl_attribution_headline") or "").strip()
    rl_claim_boundary = str(
        cognitive.get("rl_attribution_claim_boundary") or ""
    ).strip()
    rl_next_focus = str(cognitive.get("rl_attribution_next_focus") or "").strip()
    rl_root_cause_priority = (
        cognitive.get("rl_attribution_root_cause_priority")
        if isinstance(cognitive.get("rl_attribution_root_cause_priority"), list)
        else []
    )
    rl_by_trader = (
        cognitive.get("rl_attribution_by_trader")
        if isinstance(cognitive.get("rl_attribution_by_trader"), dict)
        else {}
    )
    rl_priority_lines = []
    for item in rl_root_cause_priority[:3]:
        if not isinstance(item, dict):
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
        priority_items=[item for item in rl_root_cause_priority if isinstance(item, dict)],
        by_trader=rl_by_trader,
    )

    blocks: dict[str, Any] = {
        "lane_priority_line": build_cognitive_lane_priority_line(
            cognitive.get("source_lane_priority_order")
            if isinstance(cognitive.get("source_lane_priority_order"), list)
            else []
        ),
        "primary_focus_line": (
            f"- 当前最该优先修： {primary_focus_summary}"
            if primary_focus_summary
            else ""
        ),
        "cloud_scene_line": (
            "- 云端归因场景："
            + "；".join(
                [
                    f"scene={humanize_cloud_review_scene(cloud_scene)}"
                    if cloud_scene
                    else "",
                    f"evidence={cloud_evidence}" if cloud_evidence else "",
                    f"window_end={cloud_window_end}" if cloud_window_end else "",
                ]
            ).strip("；")
            if cloud_scene or cloud_evidence or cloud_window_end
            else ""
        ),
        "cloud_scene_desc_line": f"- 场景说明：{cloud_scene_desc}" if cloud_scene_desc else "",
        "cloud_primary_cause_line": (
            f"- 云端主因判断： {cloud_primary_cause_summary}"
            if cloud_primary_cause_summary
            else ""
        ),
        "cloud_attribution_header": "- 云端关键归因："
        if any(isinstance(item, dict) for item in cloud_attribution_breakdown[:3])
        else "",
        "cloud_attribution_lines": [
            f"  - {str(item.get('summary') or item.get('code') or '')}｜weight={str(item.get('weight') or '-')}"
            for item in cloud_attribution_breakdown[:3]
            if isinstance(item, dict)
            and str(item.get("summary") or item.get("code") or "").strip()
        ],
        "warning_header": "- 开盘前经验提醒：" if warnings else "",
        "warning_lines": [
            format_cognitive_warning_line(item)
            for item in warnings[:3]
            if isinstance(item, dict)
        ],
        "cloud_recommendation_header": "- 云端建议（只读）："
        if any(str(item).strip() for item in cloud_recommendations[:3])
        else "",
        "cloud_recommendation_lines": [
            f"  - {str(item)}" for item in cloud_recommendations[:3] if str(item).strip()
        ],
        "rl_attribution_header": "- RL 归因摘要（只读）："
        if rl_headline
        or rl_claim_boundary
        or rl_next_focus
        or rl_priority_lines
        or rl_trader_lines
        else "",
        "rl_attribution_headline_line": f"  - 当前判断：{rl_headline}" if rl_headline else "",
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
        path_bits.append(f"memory=`{str(cognitive.get('review_memory_path') or '')}`")
    if str(cognitive.get("strategy_quality_path") or "").strip():
        path_bits.append(
            f"quality=`{str(cognitive.get('strategy_quality_path') or '')}`"
        )
    if str(cognitive.get("cloud_review_path") or "").strip():
        path_bits.append(f"cloud=`{str(cognitive.get('cloud_review_path') or '')}`")
    if str(cognitive.get("rl_attribution_path") or "").strip():
        path_bits.append(
            f"rl=`{str(cognitive.get('rl_attribution_path') or '')}`"
        )
    if path_bits:
        blocks["source_caption"] = "来源：" + "；".join(path_bits)

    return blocks


__all__ = [
    "build_cognitive_lane_priority_line",
    "build_cognitive_readout_display_blocks",
    "build_cognitive_readout_summary",
    "build_rl_attribution_trader_lines",
    "describe_cloud_review_scene_text",
    "format_cognitive_warning_line",
    "humanize_cloud_review_scene",
    "humanize_cognitive_source_lane",
    "humanize_rl_root_cause_code",
]
