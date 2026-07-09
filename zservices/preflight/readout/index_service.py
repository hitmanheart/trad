"""
文件路径：zservices/preflight/readout/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/readout 子域的 canonical 入口；
- 统一收口 review / cloud_review / held_action_score / rl_attribution / rl_step_c / trading_plan_brief / weekly evidence progress 的 import surface；
- 不改变任何读板语义、输出路径或事实字段。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from zservices.preflight.cloud_review_payload_service import (
    DEFAULT_INPUT_ROOT as CLOUD_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as CLOUD_DEFAULT_OUTPUT_ROOT,
    DEFAULT_PROMPT_PATH as CLOUD_DEFAULT_PROMPT_PATH,
    describe_cloud_review_scene,
    generate_cloud_review_payload,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)
from zservices.preflight.d1d2_evidence_chain_service import (
    OUT_LAST as D1D2_EVIDENCE_CHAIN_OUT_LAST,
    generate_d1d2_evidence_chain_report,
    summarize_d1d2_evidence_chain_issues,
)
from zservices.preflight.evidence_chain_freshness_service import (
    DEFAULT_INPUT_ROOT as EVIDENCE_CHAIN_FRESHNESS_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as EVIDENCE_CHAIN_FRESHNESS_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPORTS_ROOT as EVIDENCE_CHAIN_FRESHNESS_DEFAULT_REPORTS_ROOT,
    generate_evidence_chain_freshness_report,
)
from zservices.preflight.fix_jiaqiang_stage1_rootcause_service import (
    DEFAULT_HISTORY_KEEP as FIX_JIAQIANG_STAGE1_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as FIX_JIAQIANG_STAGE1_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as FIX_JIAQIANG_STAGE1_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPORTS_ROOT as FIX_JIAQIANG_STAGE1_DEFAULT_REPORTS_ROOT,
    generate_fix_jiaqiang_stage1_rootcause_report,
)
from zservices.preflight.held_action_score_report_service import (
    DEFAULT_HISTORY_KEEP as HELD_SCORE_DEFAULT_HISTORY_KEEP,
    DEFAULT_OUTPUT_ROOT as HELD_SCORE_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPORTS_ROOT as HELD_SCORE_DEFAULT_REPORTS_ROOT,
    generate_held_action_score_report,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    DEFAULT_HISTORY_KEEP as HELD_QUALITY_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as HELD_QUALITY_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as HELD_QUALITY_DEFAULT_OUTPUT_ROOT,
    generate_held_quality_for_team_gate_shadow,
)
from zservices.preflight.redis_readout_cache_service import (
    CATALOG_UI_MODEL_KEY_PREFIX,
    CONTEXT_HUB_INDEX_READOUT_KEY,
    DEFAULT_READOUT_CACHE_TTL_SECONDS,
    TRAD_DATA_ASSET_INDEX_READOUT_KEY,
    catalog_ui_model_key_pattern,
    probe_readout_cache_keys,
    readout_cache_delete,
    readout_cache_get_json,
    readout_cache_set_json,
)
from zservices.preflight.review_case_pack_service import (
    generate_review_case_pack_report,
)
from zservices.preflight.review_memory_service import (
    generate_review_memory_report,
)
from zservices.preflight.rl_attribution_service import (
    DEFAULT_INPUT_ROOT as RL_ATTRIBUTION_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as RL_ATTRIBUTION_DEFAULT_OUTPUT_ROOT,
    generate_rl_attribution,
)
from zservices.preflight.rl_step_c_system_review_service import (
    ALLOWED_FIELDS as RL_STEP_C_ALLOWED_FIELDS,
    generate_rl_step_c_system_review,
)
from zservices.preflight.strategy_quality_service import (
    generate_strategy_quality_report,
)
from zservices.preflight.style_fit_shadow_report_service import (
    DEFAULT_HISTORY_KEEP as STYLE_FIT_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as STYLE_FIT_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as STYLE_FIT_DEFAULT_OUTPUT_ROOT,
    DEFAULT_SCAN_LIMIT as STYLE_FIT_DEFAULT_SCAN_LIMIT,
    generate_style_fit_shadow_report,
)
from zservices.preflight.trading_plan_briefing_service import (
    generate_trading_plan_briefing_report,
)
from zservices.preflight.weekly_evidence_progress_service import (
    OUT_HIST_DIR as WEEKLY_EVIDENCE_PROGRESS_OUT_HIST_DIR,
    OUT_LAST as WEEKLY_EVIDENCE_PROGRESS_OUT_LAST,
    generate_weekly_evidence_progress_report,
)
from zservices.preflight.weekly_s1_s3_readonly_probe_service import (
    generate_weekly_s1_s3_readonly_probe_report,
)

JsonObject = Mapping[str, object]


def generate_review_readout_artifact(*, artifact_kind: str, **kwargs: object) -> JsonObject:
    kind = str(artifact_kind or "").strip().lower()
    if kind == "review_case_pack":
        return cast(Callable[..., JsonObject], generate_review_case_pack_report)(**kwargs)
    if kind == "review_memory":
        return cast(Callable[..., JsonObject], generate_review_memory_report)(**kwargs)
    if kind == "strategy_quality":
        return cast(Callable[..., JsonObject], generate_strategy_quality_report)(**kwargs)
    if kind == "cloud_review_payload":
        return cast(Callable[..., JsonObject], generate_cloud_review_payload)(**kwargs)
    if kind == "held_action_score_report":
        return cast(Callable[..., JsonObject], generate_held_action_score_report)(**kwargs)
    if kind == "rl_attribution":
        return cast(Callable[..., JsonObject], generate_rl_attribution)(**kwargs)
    if kind == "rl_step_c_system_review":
        return cast(Callable[..., JsonObject], generate_rl_step_c_system_review)(**kwargs)
    if kind in {"trading_plan_brief", "trading_plan_briefing"}:
        return cast(Callable[..., JsonObject], generate_trading_plan_briefing_report)(**kwargs)
    raise ValueError(f"unsupported_review_readout_artifact_kind:{artifact_kind}")


__all__ = [
    "CLOUD_DEFAULT_INPUT_ROOT",
    "CLOUD_DEFAULT_OUTPUT_ROOT",
    "CLOUD_DEFAULT_PROMPT_PATH",
    "CATALOG_UI_MODEL_KEY_PREFIX",
    "CONTEXT_HUB_INDEX_READOUT_KEY",
    "D1D2_EVIDENCE_CHAIN_OUT_LAST",
    "DEFAULT_READOUT_CACHE_TTL_SECONDS",
    "EVIDENCE_CHAIN_FRESHNESS_DEFAULT_INPUT_ROOT",
    "EVIDENCE_CHAIN_FRESHNESS_DEFAULT_OUTPUT_ROOT",
    "EVIDENCE_CHAIN_FRESHNESS_DEFAULT_REPORTS_ROOT",
    "FIX_JIAQIANG_STAGE1_DEFAULT_HISTORY_KEEP",
    "FIX_JIAQIANG_STAGE1_DEFAULT_INPUT_ROOT",
    "FIX_JIAQIANG_STAGE1_DEFAULT_OUTPUT_ROOT",
    "FIX_JIAQIANG_STAGE1_DEFAULT_REPORTS_ROOT",
    "HELD_SCORE_DEFAULT_HISTORY_KEEP",
    "HELD_SCORE_DEFAULT_OUTPUT_ROOT",
    "HELD_SCORE_DEFAULT_REPORTS_ROOT",
    "HELD_QUALITY_DEFAULT_HISTORY_KEEP",
    "HELD_QUALITY_DEFAULT_INPUT_ROOT",
    "HELD_QUALITY_DEFAULT_OUTPUT_ROOT",
    "RL_ATTRIBUTION_DEFAULT_INPUT_ROOT",
    "RL_ATTRIBUTION_DEFAULT_OUTPUT_ROOT",
    "RL_STEP_C_ALLOWED_FIELDS",
    "STYLE_FIT_DEFAULT_HISTORY_KEEP",
    "STYLE_FIT_DEFAULT_INPUT_ROOT",
    "STYLE_FIT_DEFAULT_OUTPUT_ROOT",
    "STYLE_FIT_DEFAULT_SCAN_LIMIT",
    "TRAD_DATA_ASSET_INDEX_READOUT_KEY",
    "WEEKLY_EVIDENCE_PROGRESS_OUT_HIST_DIR",
    "WEEKLY_EVIDENCE_PROGRESS_OUT_LAST",
    "catalog_ui_model_key_pattern",
    "describe_cloud_review_scene",
    "generate_d1d2_evidence_chain_report",
    "generate_evidence_chain_freshness_report",
    "generate_fix_jiaqiang_stage1_rootcause_report",
    "generate_held_quality_for_team_gate_shadow",
    "generate_review_case_pack_report",
    "generate_review_memory_report",
    "generate_rl_step_c_system_review",
    "generate_review_readout_artifact",
    "generate_strategy_quality_report",
    "generate_style_fit_shadow_report",
    "generate_trading_plan_briefing_report",
    "generate_weekly_evidence_progress_report",
    "generate_weekly_s1_s3_readonly_probe_report",
    "get_cloud_review_scene_catalog",
    "humanize_cloud_review_scene",
    "probe_readout_cache_keys",
    "readout_cache_delete",
    "readout_cache_get_json",
    "readout_cache_set_json",
    "resolve_cloud_review_producer_task_type",
    "summarize_d1d2_evidence_chain_issues",
]
