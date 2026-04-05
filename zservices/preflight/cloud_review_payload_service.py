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
_SCENE_CATALOG: tuple[dict[str, str], ...] = (
    {
        "scene": "governance_case",
        "label": "治理案卷复盘",
        "description": "看这次正式案卷为什么赚钱/没赚钱、卡在哪。",
        "default_producer_task_type": "review_case_pack",
        "trigger_mode": "auto_and_manual",
    },
    {
        "scene": "live_plan_case",
        "label": "正式计划/执行案卷",
        "description": "看正式计划已经有了以后，是不是执行层把赚钱机会漏掉了。",
        "default_producer_task_type": "live_plan_case",
        "trigger_mode": "manual",
    },
    {
        "scene": "training_post_eval",
        "label": "训练后复盘",
        "description": "看这轮 RL 训练值不值得继续投入。",
        "default_producer_task_type": "training_post_eval",
        "trigger_mode": "manual",
    },
    {
        "scene": "paper_trading_window",
        "label": "纸面交易窗口复盘",
        "description": "看最近一段模拟交易是否真的开始稳定有效。",
        "default_producer_task_type": "paper_trading_window",
        "trigger_mode": "manual",
    },
    {
        "scene": "live_trading_window",
        "label": "真实交易窗口复盘",
        "description": "看最近一段真钱交易整体为什么赚/亏。",
        "default_producer_task_type": "live_trading_window",
        "trigger_mode": "manual",
    },
)
_SUPPORTED_REVIEW_SCENES = {str(item["scene"]) for item in _SCENE_CATALOG}
_SCENE_DEFAULTS: dict[str, dict[str, str]] = {
    "governance_case": {
        "evidence_level": "mixed",
        "window_type": "single_case",
        "scene_label": "治理案卷复盘",
    },
    "live_plan_case": {
        "evidence_level": "real",
        "window_type": "single_case",
        "scene_label": "正式计划/执行案卷",
    },
    "training_post_eval": {
        "evidence_level": "offline_eval",
        "window_type": "post_training_eval",
        "scene_label": "训练后复盘",
    },
    "paper_trading_window": {
        "evidence_level": "paper",
        "window_type": "rolling_window",
        "scene_label": "纸面交易窗口复盘",
    },
    "live_trading_window": {
        "evidence_level": "real",
        "window_type": "rolling_window",
        "scene_label": "真实交易窗口复盘",
    },
}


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
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "stock_selection_quality_weekly_rollup": input_root / "stock_selection_quality_weekly_rollup_last.json",
        "stock_selection_quality_regime_slice": input_root / "stock_selection_quality_regime_slice_last.json",
        "stock_selection_factor_governance": input_root / "stock_selection_factor_governance_last.json",
        "trading_plan_brief": input_root / "trading_plan_brief_last.json",
        "market_env_regime_similarity": input_root / "market_env_regime_similarity_last.json",
    }


def _scene_artifact_paths(input_root: Path) -> dict[str, Path]:
    return {
        "rl_high_budget_training_last": input_root / "tmp" / "rl_high_budget_training_last.json",
        "paper_trading_last": input_root / "paper_trading_last.json",
        "paper_auto_evolution_last": input_root / "paper_active" / "paper_auto_evolution_last.json",
        "training_history": input_root / "training_history.json",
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
            "上游候选排序本身是否还有真实信息含量，还是问题主要发生在下游执行/训练层？",
            "最近真实周度与回放周度是否同向，还是出现了明显背离？",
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


def _normalize_review_scene(raw: Any) -> str:
    text = str(raw or "").strip()
    if text in _SUPPORTED_REVIEW_SCENES:
        return text
    return ""


def get_cloud_review_scene_catalog() -> list[dict[str, str]]:
    return [dict(item) for item in _SCENE_CATALOG]


def humanize_cloud_review_scene(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("label") or normalized)
    return normalized or "unknown"


def describe_cloud_review_scene(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("description") or "")
    return ""


def resolve_cloud_review_producer_task_type(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("default_producer_task_type") or normalized)
    return normalized


def _load_training_history_compact(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return None
        latest_by_trader: dict[str, dict[str, Any]] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            if str(item.get("trainer") or "") != "trader_rl_runtime":
                continue
            trader = str(item.get("trader_type") or "").strip()
            if not trader:
                continue
            prev = latest_by_trader.get(trader)
            if prev is None or str(item.get("timestamp") or "") >= str(prev.get("timestamp") or ""):
                latest_by_trader[trader] = item
        if not latest_by_trader:
            return None
        compact_rows = []
        for trader, item in sorted(latest_by_trader.items()):
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            compact_rows.append(
                {
                    "trader_type": trader,
                    "timestamp": str(item.get("timestamp") or ""),
                    "status": str(item.get("status") or ""),
                    "run_id": str(item.get("run_id") or ""),
                    "manifest_path": str(item.get("manifest_path") or ""),
                    "design_version": str(metadata.get("design_version") or ""),
                    "reward_mode": str(metadata.get("reward_mode") or ""),
                    "observation_schema_version": str(metadata.get("observation_schema_version") or ""),
                }
            )
        return {
            "status": "ok",
            "trader_count": len(compact_rows),
            "latest_by_trader": compact_rows,
        }
    except Exception:
        return None


def _infer_review_scene(
    *,
    requested_scene: str,
    producer_task_type: str,
    review_case_pack: dict[str, Any],
    scene_artifacts: dict[str, Any],
) -> str:
    if requested_scene:
        return requested_scene
    if producer_task_type == "paper_trading_window":
        return "paper_trading_window"
    if producer_task_type in {"rl_high_budget_training", "training_post_eval"}:
        return "training_post_eval"
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    source_lane = str(case_meta.get("source_lane") or "").strip().lower()
    if source_lane == "paper" and isinstance(scene_artifacts.get("paper_trading_last"), dict):
        return "paper_trading_window"
    if source_lane == "real":
        return "governance_case"
    return "governance_case"


def _build_scene_metadata(
    *,
    review_scene: str,
    producer_task_type: str,
    as_of_date: str,
    review_case_pack: dict[str, Any],
    scene_artifacts: dict[str, Any],
) -> dict[str, Any]:
    defaults = _SCENE_DEFAULTS.get(review_scene) or _SCENE_DEFAULTS["governance_case"]
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    source_lane = str(case_meta.get("source_lane") or "").strip().lower()
    evidence_level = str(defaults.get("evidence_level") or "mixed")
    if review_scene in {"governance_case", "live_plan_case", "live_trading_window"} and source_lane in {"real", "paper", "backfill", "replay"}:
        evidence_level = source_lane
    window_start = ""
    window_end = str(as_of_date or "")
    scene_context: dict[str, Any] = {
        "case_id": str(case_meta.get("case_id") or ""),
        "source_lane": source_lane,
    }
    model_context: dict[str, Any] = {}

    if review_scene == "training_post_eval":
        training_last = scene_artifacts.get("rl_high_budget_training_last") if isinstance(scene_artifacts.get("rl_high_budget_training_last"), dict) else {}
        training_history = scene_artifacts.get("training_history_latest") if isinstance(scene_artifacts.get("training_history_latest"), dict) else {}
        window_start = str(training_last.get("started_at_utc") or "")
        window_end = str(training_last.get("finished_at_utc") or as_of_date or "")
        scene_context.update(
            {
                "training_status": str(training_last.get("status") or ""),
                "training_tool": str(training_last.get("tool") or ""),
                "trader_types": list(training_last.get("trader_types") or []) if isinstance(training_last.get("trader_types"), list) else [],
                "training_report_path": str((scene_artifacts.get("_paths") or {}).get("rl_high_budget_training_last") or ""),
            }
        )
        model_context["latest_training_by_trader"] = training_history.get("latest_by_trader") if isinstance(training_history.get("latest_by_trader"), list) else []
    elif review_scene == "paper_trading_window":
        paper_last = scene_artifacts.get("paper_trading_last") if isinstance(scene_artifacts.get("paper_trading_last"), dict) else {}
        pae_last = scene_artifacts.get("paper_auto_evolution_last") if isinstance(scene_artifacts.get("paper_auto_evolution_last"), dict) else {}
        window_start = str(paper_last.get("window_start") or "")
        window_end = str(paper_last.get("window_end") or as_of_date or "")
        scene_context.update(
            {
                "paper_status": str(paper_last.get("status") or ""),
                "paper_auto_evolution_status": str(pae_last.get("status") or ""),
                "paper_trading_path": str((scene_artifacts.get("_paths") or {}).get("paper_trading_last") or ""),
                "paper_auto_evolution_path": str((scene_artifacts.get("_paths") or {}).get("paper_auto_evolution_last") or ""),
            }
        )
    else:
        window_start = str(as_of_date or "")
        scene_context["case_meta_path"] = str((scene_artifacts.get("_paths") or {}).get("review_case_pack") or "")

    return {
        "review_scene": review_scene,
        "scene_label": str(defaults.get("scene_label") or review_scene),
        "evidence_level": evidence_level,
        "window_type": str(defaults.get("window_type") or ""),
        "window_start": window_start,
        "window_end": window_end,
        "producer_task_type": str(producer_task_type or ""),
        "scene_context": scene_context,
        "model_context": model_context,
    }


def generate_cloud_review_payload(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    prompt_path: str | Path = DEFAULT_PROMPT_PATH,
    review_scene: str | None = None,
    producer_task_type: str | None = None,
    write: bool = False,
) -> dict[str, Any]:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    prompt_path_obj = Path(prompt_path)
    out_last = output_root_path / "review" / "cloud_review_payload_last.json"
    out_hist_dir = output_root_path / "review" / "cloud_review_payload_history"

    artifact_paths = _artifact_paths(input_root_path)
    scene_paths = _scene_artifact_paths(input_root_path)
    loaded: dict[str, dict[str, Any] | None] = {
        key: _try_read_json(path) for key, path in artifact_paths.items()
    }
    scene_artifacts: dict[str, Any] = {
        "rl_high_budget_training_last": _try_read_json(scene_paths["rl_high_budget_training_last"]),
        "paper_trading_last": _try_read_json(scene_paths["paper_trading_last"]),
        "paper_auto_evolution_last": _try_read_json(scene_paths["paper_auto_evolution_last"]),
        "training_history_latest": _load_training_history_compact(scene_paths["training_history"]),
        "_paths": {key: path.as_posix() for key, path in scene_paths.items()},
    }
    required_keys = ("review_case_pack", "review_memory", "strategy_quality")
    missing_required = [key for key in required_keys if not isinstance(loaded.get(key), dict)]
    optional_missing = [
        key
        for key in ("stock_selection_quality", "stock_selection_quality_weekly_rollup", "stock_selection_quality_regime_slice", "stock_selection_factor_governance", "trading_plan_brief", "market_env_regime_similarity")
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
    normalized_requested_scene = _normalize_review_scene(review_scene)
    normalized_producer_task_type = str(producer_task_type or "").strip()
    resolved_review_scene = _infer_review_scene(
        requested_scene=normalized_requested_scene,
        producer_task_type=normalized_producer_task_type,
        review_case_pack=review_case_pack,
        scene_artifacts=scene_artifacts,
    )
    scene_metadata = _build_scene_metadata(
        review_scene=resolved_review_scene,
        producer_task_type=normalized_producer_task_type or resolved_review_scene,
        as_of_date=as_of_date,
        review_case_pack=review_case_pack,
        scene_artifacts=scene_artifacts,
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
                    "review_scene": scene_metadata["review_scene"],
                    "evidence_level": scene_metadata["evidence_level"],
                    "window_type": scene_metadata["window_type"],
                    "window_start": scene_metadata["window_start"],
                    "window_end": scene_metadata["window_end"],
                    "producer_task_type": scene_metadata["producer_task_type"],
                    "scene_context": scene_metadata["scene_context"],
                    "model_context": scene_metadata["model_context"],
                    "review_request": _build_analysis_request(as_of_date),
                    "artifacts": {
                        key: value
                        for key, value in loaded.items()
                        if isinstance(value, dict)
                    },
                    "scene_artifacts": {
                        key: value
                        for key, value in scene_artifacts.items()
                        if key != "_paths" and isinstance(value, dict)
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
        "review_scene": scene_metadata["review_scene"],
        "scene_label": scene_metadata["scene_label"],
        "evidence_level": scene_metadata["evidence_level"],
        "window_type": scene_metadata["window_type"],
        "window_start": scene_metadata["window_start"],
        "window_end": scene_metadata["window_end"],
        "producer_task_type": scene_metadata["producer_task_type"],
        "missing_required_inputs": missing_required,
        "missing_optional_inputs": optional_missing,
        "input_sources": {
            key: path.as_posix() if isinstance(loaded.get(key), dict) else None
            for key, path in artifact_paths.items()
        },
        "scene_context": scene_metadata["scene_context"],
        "model_context": scene_metadata["model_context"],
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
        "scene_artifacts": {
            key: value
            for key, value in scene_artifacts.items()
            if key != "_paths" and isinstance(value, dict)
        },
        "scene_input_sources": {
            key: path
            for key, path in (scene_artifacts.get("_paths") or {}).items()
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

__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_PROMPT_PATH",
    "describe_cloud_review_scene",
    "generate_cloud_review_payload",
    "get_cloud_review_scene_catalog",
    "humanize_cloud_review_scene",
    "resolve_cloud_review_producer_task_type",
]
