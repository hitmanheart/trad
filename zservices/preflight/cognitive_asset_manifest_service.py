"""
文件路径：zservices/preflight/cognitive_asset_manifest_service.py
文件名：cognitive_asset_manifest_service.py
文件职责：
- 只读复用正式 `runtime_data/*` 认知资产，生成给人和 AI 使用的固定资产清单；
- 帮助新窗口快速知道"先读哪些正式财富、哪些只是测试态、当前缺哪份资产"；
- 默认只写到 `runtime_data/test/*`，不污染正式 latest。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

SCHEMA_VERSION = "cognitive_asset_manifest_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"

JsonObject = dict[str, object]


class CognitiveAssetSpec(TypedDict):
    key: str
    snapshot_path: Path
    history_dir: Path
    required: bool
    category: str
    summary: str


class CognitiveAssetRow(TypedDict):
    key: str
    read_order: int
    category: str
    required: bool
    exists: bool
    snapshot_path: str
    history_dir: str
    summary: str
    as_of_date: str


_ASSET_SPECS: tuple[CognitiveAssetSpec, ...] = (
    {
        "key": "review_case_pack",
        "snapshot_path": Path("review") / "review_case_pack_last.json",
        "history_dir": Path("review") / "review_case_pack_history",
        "required": True,
        "category": "formal_review",
        "summary": "统一复盘案卷；先看这次到底发生了什么。",
    },
    {
        "key": "review_memory",
        "snapshot_path": Path("review") / "review_memory_last.json",
        "history_dir": Path("review") / "review_memory_history",
        "required": True,
        "category": "formal_review",
        "summary": "长期记忆摘要；看最近是否反复犯同一种错。",
    },
    {
        "key": "strategy_quality",
        "snapshot_path": Path("review") / "strategy_quality_last.json",
        "history_dir": Path("review") / "strategy_quality_history",
        "required": True,
        "category": "formal_review",
        "summary": "最近窗口质量趋势；看最该优先修的错误类型。",
    },
    {
        "key": "cloud_review",
        "snapshot_path": Path("review") / "cloud_review_last.json",
        "history_dir": Path("review") / "cloud_review_history",
        "required": False,
        "category": "formal_review_optional",
        "summary": "云端只读归因；只作候选分析，不是正式裁决。",
    },
    {
        "key": "trading_plan_brief",
        "snapshot_path": Path("trading_plan_brief_last.json"),
        "history_dir": Path("trading_plan_brief_history"),
        "required": False,
        "category": "daily_context",
        "summary": "结构化简报；看第二天怎么打。",
    },
    {
        "key": "market_env_regime_similarity",
        "snapshot_path": Path("market_env_regime_similarity_last.json"),
        "history_dir": Path("market_env_regime_similarity_history"),
        "required": False,
        "category": "daily_context",
        "summary": "相似环境；看今天像历史哪种盘面。",
    },
)

_READ_ORDER = (
    "review_case_pack",
    "review_memory",
    "strategy_quality",
    "cloud_review",
    "trading_plan_brief",
    "market_env_regime_similarity",
)

_REDLINES = (
    "runtime_data/test/* 只能做临时验证或新窗口分析，不能冒充正式财富。",
    "review_case_pack -> review_memory / strategy_quality 是唯一上游，禁止平行经验链。",
    "P4 的正式定位是决策支持，不是自动调参。",
    "云端或 LLM 不可用时不影响主链；cloud_review 只能做只读建议。",
)

_RECOMMENDED_COMMANDS: tuple[dict[str, str], ...] = (
    {
        "name": "build_cognitive_asset_manifest",
        "purpose": "生成一份给人和 AI 都能快速读取的认知资产清单。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cognitive_asset_manifest.py"',
    },
    {
        "name": "cognitive_review_smoke",
        "purpose": "安全生成测试态认知层产物，不污染正式 latest。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/cognitive_review_smoke.py --skip-regime"',
    },
    {
        "name": "build_cloud_review_payload",
        "purpose": "把正式事实打包给云端 AI / 新窗口，不触网。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cloud_review_payload.py --input-root runtime_data/test"',
    },
)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _extract_as_of_date(payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    case_meta = payload.get("case_meta")
    if isinstance(case_meta, dict) and case_meta.get("as_of_date"):
        return str(case_meta.get("as_of_date") or "")
    return str(payload.get("as_of_date") or "")


def generate_cognitive_asset_manifest(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> JsonObject:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "review" / "cognitive_asset_manifest_last.json"
    out_hist_dir = output_root_path / "review" / "cognitive_asset_manifest_history"

    assets: list[CognitiveAssetRow] = []
    input_sources: dict[str, str | None] = {}
    missing_required_assets: list[str] = []
    resolved_as_of_date = ""

    for order, spec in enumerate(_ASSET_SPECS, start=1):
        snapshot_path = input_root_path / spec["snapshot_path"]
        history_dir = input_root_path / spec["history_dir"]
        asset_payload = _try_read_json(snapshot_path)
        exists = isinstance(asset_payload, dict)
        as_of_date = _extract_as_of_date(asset_payload)
        if not resolved_as_of_date and as_of_date:
            resolved_as_of_date = as_of_date
        descriptor: CognitiveAssetRow = {
            "key": spec["key"],
            "read_order": order,
            "category": spec["category"],
            "required": bool(spec["required"]),
            "exists": exists,
            "snapshot_path": snapshot_path.as_posix(),
            "history_dir": history_dir.as_posix(),
            "summary": spec["summary"],
            "as_of_date": as_of_date,
        }
        assets.append(descriptor)
        input_sources[str(spec["key"])] = snapshot_path.as_posix() if exists else None
        if bool(spec["required"]) and not exists:
            missing_required_assets.append(str(spec["key"]))

    payload: JsonObject = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_required_assets else "missing_required_assets",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "output_root": output_root_path.as_posix(),
        "as_of_date": resolved_as_of_date,
        "recommended_read_order": list(_READ_ORDER),
        "missing_required_assets": missing_required_assets,
        "input_sources": input_sources,
        "assets": assets,
        "recommended_commands": list(_RECOMMENDED_COMMANDS),
        "redlines": list(_REDLINES),
        "note": "该清单本身不是正式交易事实，只是帮助人和 AI 快速定位正式财富入口。",
    }

    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_cognitive_asset_manifest"]
