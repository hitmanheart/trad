"""
文件路径：zservices/preflight/research_replay_sandbox/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/research_replay_sandbox 子域 readout-only 子集的 canonical 入口；
- 统一收口 structure/theme research readout 与 theme forward validation 的 import surface；
- 不改变任何输出路径、schema、写入语义、训练产物、formal candidate 或正式消费者接线。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from zservices.preflight.structure_intent_phase1a_probe_service import (
    DEFAULT_OUTPUT_ROOT as STRUCTURE_INTENT_PHASE1A_DEFAULT_OUTPUT_ROOT,
    SYMBOL_SCOPE_SNAPSHOT_CANDIDATES as STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_SNAPSHOT_CANDIDATES,
    SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS as STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
    generate_structure_intent_phase1a_probe_report,
)
from zservices.preflight.structure_intent_research_readout_service import (
    DEFAULT_HISTORY_KEEP as STRUCTURE_INTENT_READOUT_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as STRUCTURE_INTENT_READOUT_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as STRUCTURE_INTENT_READOUT_DEFAULT_OUTPUT_ROOT,
    OUT_HISTORY_DIR_RELATIVE_PATH as STRUCTURE_INTENT_READOUT_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as STRUCTURE_INTENT_READOUT_LAST_RELATIVE_PATH,
    generate_structure_intent_research_readout,
)
from zservices.preflight.theme_structure_forward_validation_service import (
    DEFAULT_HISTORY_KEEP as THEME_FORWARD_VALIDATION_DEFAULT_HISTORY_KEEP,
    DEFAULT_HORIZONS as THEME_FORWARD_VALIDATION_DEFAULT_HORIZONS,
    DEFAULT_INDEX_DAILY_PATH as THEME_FORWARD_VALIDATION_DEFAULT_INDEX_DAILY_PATH,
    DEFAULT_INPUT_ROOT as THEME_FORWARD_VALIDATION_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as THEME_FORWARD_VALIDATION_DEFAULT_OUTPUT_ROOT,
    DEFAULT_RAW_ROOT as THEME_FORWARD_VALIDATION_DEFAULT_RAW_ROOT,
    OUT_HISTORY_DIR_RELATIVE_PATH as THEME_FORWARD_VALIDATION_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as THEME_FORWARD_VALIDATION_LAST_RELATIVE_PATH,
    generate_theme_structure_forward_validation,
)
from zservices.preflight.theme_structure_research_readout_service import (
    DEFAULT_HISTORY_KEEP as THEME_STRUCTURE_READOUT_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as THEME_STRUCTURE_READOUT_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as THEME_STRUCTURE_READOUT_DEFAULT_OUTPUT_ROOT,
    DEFAULT_RAW_ROOT as THEME_STRUCTURE_READOUT_DEFAULT_RAW_ROOT,
    OUT_HISTORY_DIR_RELATIVE_PATH as THEME_STRUCTURE_READOUT_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as THEME_STRUCTURE_READOUT_LAST_RELATIVE_PATH,
    generate_theme_structure_research_readout,
)

JsonObject = Mapping[str, object]


def generate_research_replay_readout_artifact(*, artifact_kind: str, **kwargs: object) -> JsonObject:
    kind = str(artifact_kind or "").strip().lower()
    if kind == "structure_intent_phase1a_probe":
        return cast(Callable[..., JsonObject], generate_structure_intent_phase1a_probe_report)(**kwargs)
    if kind == "structure_intent_research_readout":
        return cast(Callable[..., JsonObject], generate_structure_intent_research_readout)(**kwargs)
    if kind == "theme_structure_research_readout":
        return cast(Callable[..., JsonObject], generate_theme_structure_research_readout)(**kwargs)
    if kind == "theme_structure_forward_validation":
        return cast(Callable[..., JsonObject], generate_theme_structure_forward_validation)(**kwargs)
    raise ValueError(f"unsupported_research_replay_readout_artifact_kind:{artifact_kind}")


__all__ = [
    "STRUCTURE_INTENT_PHASE1A_DEFAULT_OUTPUT_ROOT",
    "STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_SNAPSHOT_CANDIDATES",
    "STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS",
    "STRUCTURE_INTENT_READOUT_DEFAULT_HISTORY_KEEP",
    "STRUCTURE_INTENT_READOUT_DEFAULT_INPUT_ROOT",
    "STRUCTURE_INTENT_READOUT_DEFAULT_OUTPUT_ROOT",
    "STRUCTURE_INTENT_READOUT_HISTORY_DIR_RELATIVE_PATH",
    "STRUCTURE_INTENT_READOUT_LAST_RELATIVE_PATH",
    "THEME_FORWARD_VALIDATION_DEFAULT_HISTORY_KEEP",
    "THEME_FORWARD_VALIDATION_DEFAULT_HORIZONS",
    "THEME_FORWARD_VALIDATION_DEFAULT_INDEX_DAILY_PATH",
    "THEME_FORWARD_VALIDATION_DEFAULT_INPUT_ROOT",
    "THEME_FORWARD_VALIDATION_DEFAULT_OUTPUT_ROOT",
    "THEME_FORWARD_VALIDATION_DEFAULT_RAW_ROOT",
    "THEME_FORWARD_VALIDATION_HISTORY_DIR_RELATIVE_PATH",
    "THEME_FORWARD_VALIDATION_LAST_RELATIVE_PATH",
    "THEME_STRUCTURE_READOUT_DEFAULT_HISTORY_KEEP",
    "THEME_STRUCTURE_READOUT_DEFAULT_INPUT_ROOT",
    "THEME_STRUCTURE_READOUT_DEFAULT_OUTPUT_ROOT",
    "THEME_STRUCTURE_READOUT_DEFAULT_RAW_ROOT",
    "THEME_STRUCTURE_READOUT_HISTORY_DIR_RELATIVE_PATH",
    "THEME_STRUCTURE_READOUT_LAST_RELATIVE_PATH",
    "generate_research_replay_readout_artifact",
    "generate_structure_intent_phase1a_probe_report",
    "generate_structure_intent_research_readout",
    "generate_theme_structure_forward_validation",
    "generate_theme_structure_research_readout",
]
