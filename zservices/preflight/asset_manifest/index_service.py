"""
文件路径：zservices/preflight/asset_manifest/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/asset_manifest 子域的 canonical 入口；
- 统一收口 cognitive / evaluation / context_hub 三类 manifest generator 的 import surface；
- 不改变任何 manifest 的输出路径、schema 或写入语义。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.cognitive_asset_manifest_service import (
    DEFAULT_INPUT_ROOT as COGNITIVE_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as COGNITIVE_DEFAULT_OUTPUT_ROOT,
    generate_cognitive_asset_manifest,
)
from zservices.preflight.context_hub_manifest_service import (
    DEFAULT_INPUT_ROOT as CONTEXT_HUB_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as CONTEXT_HUB_DEFAULT_OUTPUT_ROOT,
    generate_context_hub_manifest,
)
from zservices.preflight.evaluation_asset_manifest_service import (
    DEFAULT_INPUT_ROOT as EVALUATION_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as EVALUATION_DEFAULT_OUTPUT_ROOT,
    generate_evaluation_asset_manifest,
)

JsonObject = Mapping[str, object]


def generate_asset_manifest(
    *,
    manifest_kind: str,
    input_root: str | Path,
    output_root: str | Path,
    write: bool,
) -> JsonObject:
    kind = str(manifest_kind or "").strip().lower()
    if kind == "cognitive":
        return generate_cognitive_asset_manifest(
            input_root=input_root,
            output_root=output_root,
            write=write,
        )
    if kind == "evaluation":
        return generate_evaluation_asset_manifest(
            input_root=input_root,
            output_root=output_root,
            write=write,
        )
    if kind == "context_hub":
        return generate_context_hub_manifest(
            input_root=input_root,
            output_root=output_root,
            write=write,
        )
    raise ValueError(f"unsupported_manifest_kind:{manifest_kind}")


__all__ = [
    "COGNITIVE_DEFAULT_INPUT_ROOT",
    "COGNITIVE_DEFAULT_OUTPUT_ROOT",
    "CONTEXT_HUB_DEFAULT_INPUT_ROOT",
    "CONTEXT_HUB_DEFAULT_OUTPUT_ROOT",
    "EVALUATION_DEFAULT_INPUT_ROOT",
    "EVALUATION_DEFAULT_OUTPUT_ROOT",
    "generate_asset_manifest",
    "generate_cognitive_asset_manifest",
    "generate_context_hub_manifest",
    "generate_evaluation_asset_manifest",
]
