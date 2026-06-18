"""
文件路径：zservices/preflight/readout/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/readout 子域的 canonical 入口；
- 统一收口 review / cloud_review / held_action_score / rl_attribution / rl_step_c 的 import surface；
- 不改变任何读板语义、输出路径或事实字段。
"""

from __future__ import annotations

from typing import Any

from zservices.preflight.cloud_review_payload_service import (
    DEFAULT_INPUT_ROOT as CLOUD_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as CLOUD_DEFAULT_OUTPUT_ROOT,
    DEFAULT_PROMPT_PATH as CLOUD_DEFAULT_PROMPT_PATH,
    describe_cloud_review_scene,
    generate_cloud_review_payload,
)
from zservices.preflight.held_action_score_report_service import (
    DEFAULT_HISTORY_KEEP as HELD_SCORE_DEFAULT_HISTORY_KEEP,
    DEFAULT_OUTPUT_ROOT as HELD_SCORE_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPORTS_ROOT as HELD_SCORE_DEFAULT_REPORTS_ROOT,
    generate_held_action_score_report,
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


def generate_review_readout_artifact(*, artifact_kind: str, **kwargs: Any) -> Any:
    kind = str(artifact_kind or "").strip().lower()
    if kind == "review_case_pack":
        return generate_review_case_pack_report(**kwargs)
    if kind == "review_memory":
        return generate_review_memory_report(**kwargs)
    if kind == "strategy_quality":
        return generate_strategy_quality_report(**kwargs)
    if kind == "cloud_review_payload":
        return generate_cloud_review_payload(**kwargs)
    if kind == "held_action_score_report":
        return generate_held_action_score_report(**kwargs)
    if kind == "rl_attribution":
        return generate_rl_attribution(**kwargs)
    if kind == "rl_step_c_system_review":
        return generate_rl_step_c_system_review(**kwargs)
    raise ValueError(f"unsupported_review_readout_artifact_kind:{artifact_kind}")


__all__ = [
    "CLOUD_DEFAULT_INPUT_ROOT",
    "CLOUD_DEFAULT_OUTPUT_ROOT",
    "CLOUD_DEFAULT_PROMPT_PATH",
    "HELD_SCORE_DEFAULT_HISTORY_KEEP",
    "HELD_SCORE_DEFAULT_OUTPUT_ROOT",
    "HELD_SCORE_DEFAULT_REPORTS_ROOT",
    "RL_ATTRIBUTION_DEFAULT_INPUT_ROOT",
    "RL_ATTRIBUTION_DEFAULT_OUTPUT_ROOT",
    "RL_STEP_C_ALLOWED_FIELDS",
    "describe_cloud_review_scene",
    "generate_review_readout_artifact",
]
