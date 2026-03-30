"""
文件路径：zservices/preflight/cloud_review_payload_service.py
文件名：cloud_review_payload_service.py
文件职责：
- 只读复用认知层正式产物，构造供云端 AI / 新窗口分析使用的统一输入载荷；
- 当前仅做本地 facts-only 打包，不触网、不调用任何外部 AI 服务；
- 默认输出到 `runtime_data/test/review/cloud_review_payload_last.json`，避免污染正式 latest。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "cloud_review_payload_v1"
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_PROMPT_PATH = Path("config") / "prompts" / "cloud_review_reasoning_v1.json"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _artifact_paths(input_root: Path) -> dict[str, Path]:
    return {
        "review_case_pack": input_root / "review" / "review_case_pack_last.json",
        "review_memory": input_root / "review" / "review_memory_last.json",
        "strategy_quality": input_root / "review" / "strategy_quality_last.json",
        "trading_plan_brief": input_root / "trading_plan_brief_last.json",
        "market_env_regime_similarity": input_root / "market_env_regime_similarity_last.json",
    }


def _load_prompt_contract(prompt_path: Path) -> dict[str, Any]:
    payload = _try_read_json(prompt_path)
    if not isinstance(payload, dict):
        raise FileNotFoundError(f"cloud_review_prompt_missing:{prompt_path.as_posix()}")
    return payload


def _build_analysis_request(as_of_date: str) -> dict[str, Any]:
    return {
        "goal": "基于正式只读事实，帮助分析本轮为什么赚钱/不赚钱，以及下一步最值得优先修什么。",
        "why_it_matters": "这样能减少重复犯错，把开发和调参时间优先花在更可能提升收益/降低回撤的地方。",
        "acceptance": [
            "结论必须引用本地事实来源，不能凭空猜故事。",
            "必须区分 real / paper / backfill / replay 的证据强弱。",
            "必须给出下一步最小可执行改进项，并说明看哪些指标验证是否有效。",
        ],
        "focus_questions": [
            "这次结果最主要的 1-3 个原因是什么？",
            "哪些 lesson 在重复出现，是否已经形成长期模式？",
            "最近窗口最该优先修的错误类型是什么？",
            "如果要继续优化，最省心的下一步是什么？",
            "哪些结论还只是 backfill/replay 候选，不能直接上线？",
        ],
        "guardrails": [
            "只读分析，不得自动改正式交易计划、晋级结果或训练参数。",
            "若证据只来自 backfill/replay，只能建议进入 paper 或真实验证。",
            "不得新造第二套评估指标，统一复用现有 SSOT。",
        ],
        "evidence_priority": ["real", "paper", "backfill", "replay"],
        "as_of_date": str(as_of_date or ""),
    }


def generate_cloud_review_payload(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    prompt_path: str | Path = DEFAULT_PROMPT_PATH,
    write: bool = False,
) -> dict[str, Any]:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    prompt_path_obj = Path(prompt_path)
    out_last = output_root_path / "review" / "cloud_review_payload_last.json"
    out_hist_dir = output_root_path / "review" / "cloud_review_payload_history"

    artifact_paths = _artifact_paths(input_root_path)
    loaded: dict[str, dict[str, Any] | None] = {
        key: _try_read_json(path) for key, path in artifact_paths.items()
    }
    required_keys = ("review_case_pack", "review_memory", "strategy_quality")
    missing_required = [key for key in required_keys if not isinstance(loaded.get(key), dict)]
    optional_missing = [
        key
        for key in ("trading_plan_brief", "market_env_regime_similarity")
        if not isinstance(loaded.get(key), dict)
    ]

    review_case_pack = loaded.get("review_case_pack") if isinstance(loaded.get("review_case_pack"), dict) else {}
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    as_of_date = str(
        case_meta.get("as_of_date")
        or review_case_pack.get("as_of_date")
        or ((loaded.get("review_memory") or {}) if isinstance(loaded.get("review_memory"), dict) else {}).get("as_of_date")
        or ((loaded.get("strategy_quality") or {}) if isinstance(loaded.get("strategy_quality"), dict) else {}).get("as_of_date")
        or ""
    )
    prompt_contract = _load_prompt_contract(prompt_path_obj)
    user_prompt_template = str(prompt_contract.get("user_prompt_template") or "")
    prompt_bundle = {
        "prompt_path": prompt_path_obj.as_posix(),
        "schema_version": str(prompt_contract.get("schema_version") or ""),
        "name": str(prompt_contract.get("name") or ""),
        "system_prompt": str(prompt_contract.get("system_prompt") or ""),
        "user_prompt": user_prompt_template.format(
            payload_json=json.dumps(
                {
                    "as_of_date": as_of_date,
                    "review_request": _build_analysis_request(as_of_date),
                    "artifacts": {
                        key: value
                        for key, value in loaded.items()
                        if isinstance(value, dict)
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if user_prompt_template
        else "",
    }

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_required else "missing_required_inputs",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "as_of_date": as_of_date,
        "missing_required_inputs": missing_required,
        "missing_optional_inputs": optional_missing,
        "input_sources": {
            key: path.as_posix() if isinstance(loaded.get(key), dict) else None
            for key, path in artifact_paths.items()
        },
        "prompt_contract": {
            "prompt_path": prompt_bundle["prompt_path"],
            "schema_version": prompt_bundle["schema_version"],
            "name": prompt_bundle["name"],
        },
        "review_request": _build_analysis_request(as_of_date),
        "prompt_bundle": prompt_bundle,
        "artifacts": {
            key: value
            for key, value in loaded.items()
            if isinstance(value, dict)
        },
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(
            out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json",
            payload,
        )
    return payload

__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "DEFAULT_PROMPT_PATH", "generate_cloud_review_payload"]
