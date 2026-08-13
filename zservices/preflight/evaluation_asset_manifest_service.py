"""
文件路径：zservices/preflight/evaluation_asset_manifest_service.py
文件名：evaluation_asset_manifest_service.py
文件职责：
- 只读复用正式 `runtime_data/*` 的统一评价主链、训练解释资产、认知层资产；
- 生成一份给人和 AI 使用的"评价资产入口地图"；
- 默认只写到 `runtime_data/test/*`，不污染正式 latest。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH

SCHEMA_VERSION = "evaluation_asset_manifest_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"

JsonObject = dict[str, object]


class EvaluationAssetSpec(TypedDict):
    key: str
    snapshot_path: Path
    required: bool
    category: str
    summary: str


class EvaluationAssetRow(TypedDict):
    key: str
    read_order: int
    category: str
    required: bool
    exists: bool
    snapshot_path: str
    summary: str
    as_of_date: str


_ASSET_SPECS: tuple[EvaluationAssetSpec, ...] = (
    {
        "key": "trading_plan_offline_eval",
        # Non-default roots may provide this isolated schema file. The default
        # runtime root is always resolved through current fair25d evidence.
        "snapshot_path": Path("trading_plan_offline_eval_last.json"),
        "required": True,
        "category": "formal_evaluation",
        "summary": "当前 formal-current fair25d 赚钱证据；默认根只通过指纹化 resolver 获取。",
    },
    {
        "key": "promotion_evidence",
        "snapshot_path": Path("promotion_evidence_last.json"),
        "required": True,
        "category": "formal_evaluation",
        "summary": "正式晋级证据；看为什么建议晋级、延后或继续观察。",
    },
    {
        "key": "weekly_governance_review",
        "snapshot_path": Path("weekly_governance_review_last.json"),
        "required": False,
        "category": "formal_evaluation_optional",
        "summary": "周度治理聚合；看最近是否值得继续投入或调整优先级。",
    },
    {
        "key": "walk_forward_governance_report",
        "snapshot_path": Path("governance") / "walk_forward_governance_report_last.json",
        "required": False,
        "category": "formal_evaluation_optional",
        "summary": "walk-forward 治理摘要；看跨窗口稳定性是否足够。",
    },
    {
        "key": "rl_training_homogeneity",
        "snapshot_path": Path("tmp") / "rl_training_homogeneity_last.json",
        "required": False,
        "category": "training_explainer",
        "summary": "训练同质化摘要；看 4 个 trader 是否越练越像。",
    },
    {
        "key": "rl_learning_fields_shadow_report",
        "snapshot_path": Path("tmp") / "rl_learning_fields_shadow_report_last.json",
        "required": False,
        "category": "training_explainer",
        "summary": "训练解释报告；看动作、风险响应、学习字段是否真的有用。",
    },
    {
        "key": "stock_selection_quality",
        "snapshot_path": Path("stock_selection_quality_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "ICIR 选股质量快照；先看上游候选排序是否还有真实信息含量。",
    },
    {
        "key": "style_fit_shadow_report",
        "snapshot_path": STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        "required": False,
        "category": "training_explainer",
        "summary": "候选风格适配影子读板；先看股票有没有开始按 trader 风格分人。",
    },
    {
        "key": "held_action_score_report",
        "snapshot_path": HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        "required": False,
        "category": "training_explainer",
        "summary": "已持仓动作影子读板；看老仓更像继续拿、减仓、退出还是候选加仓。",
    },
    {
        "key": "rl_attribution",
        "snapshot_path": Path("rl_attribution_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "RL 归因摘要；优先回答更像上游选股、执行、治理还是市场环境在拖累结果。",
    },
    {
        "key": "profit_path_diagnostics",
        "snapshot_path": Path("profit_path_diagnostics_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "赚钱链条诊断；优先回答 team 是否真增益、哪一层在吃利润、seat 是否挤占 trader 机会。",
    },
    {
        "key": "stock_selection_quality_weekly_rollup",
        "snapshot_path": Path("stock_selection_quality_weekly_rollup_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "ICIR 周度汇总；看最近真实周度与回放周度是否同向稳定。",
    },
    {
        "key": "stock_selection_quality_regime_slice",
        "snapshot_path": Path("stock_selection_quality_regime_slice_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "ICIR 市场环境切片；看哪些市场环境下上游候选排序更有信息含量。",
    },
    {
        "key": "stock_selection_factor_governance",
        "snapshot_path": Path("stock_selection_factor_governance_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "ICIR 特征组治理只读层；看哪些特征组最近更值得继续保留观察。",
    },
    {
        "key": "paper_trading_last",
        "snapshot_path": Path("paper_trading_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "纸面交易回放事实；看计划到执行是否接近真实链路。",
    },
    {
        "key": "paper_trading_feedback",
        "snapshot_path": Path("paper_trading_feedback_last.json"),
        "required": False,
        "category": "training_explainer",
        "summary": "纸面交易反馈摘要；看 paper 样本是否支持继续验证某类经验。",
    },
    {
        "key": "review_case_pack",
        "snapshot_path": Path("review") / "review_case_pack_last.json",
        "required": True,
        "category": "cognitive_review",
        "summary": "统一复盘案卷；看这次到底发生了什么。",
    },
    {
        "key": "review_memory",
        "snapshot_path": Path("review") / "review_memory_last.json",
        "required": True,
        "category": "cognitive_review",
        "summary": "长期记忆摘要；看最近是否反复犯同一种错。",
    },
    {
        "key": "strategy_quality",
        "snapshot_path": Path("review") / "strategy_quality_last.json",
        "required": True,
        "category": "cognitive_review",
        "summary": "最近窗口质量趋势；看最该优先修的错误类型。",
    },
    {
        "key": "cloud_review",
        "snapshot_path": Path("review") / "cloud_review_last.json",
        "required": False,
        "category": "cognitive_review_optional",
        "summary": "云端只读归因；只作候选分析，不是正式裁决。",
    },
)

_READ_ORDER = (
    "trading_plan_offline_eval",
    "promotion_evidence",
    "weekly_governance_review",
    "walk_forward_governance_report",
    "review_case_pack",
    "review_memory",
    "strategy_quality",
    "rl_attribution",
    "profit_path_diagnostics",
    "rl_training_homogeneity",
    "rl_learning_fields_shadow_report",
    "paper_trading_feedback",
    "paper_trading_last",
    "stock_selection_quality",
    "style_fit_shadow_report",
    "held_action_score_report",
    "stock_selection_quality_weekly_rollup",
    "stock_selection_quality_regime_slice",
    "stock_selection_factor_governance",
    "cloud_review",
)

_QUESTION_GUIDES: tuple[JsonObject, ...] = (
    {
        "question": "当前计划相对基线是否更赚钱？",
        "rootcause_layers": ["formal_evaluation", "cognitive_review"],
        "read_first": ["trading_plan_offline_eval", "promotion_evidence"],
        "then_read": ["weekly_governance_review", "review_case_pack"],
        "appendix_keys": [],
        "why_this_order": "先确认正式赚钱证据，再补看周度治理与统一案卷，避免把解释性材料误当放行结论。",
        "explain_order": [
            {
                "stage": "formal_evaluation",
                "label": "先看正式赚钱结论",
                "asset_keys": ["trading_plan_offline_eval", "promotion_evidence"],
                "reason": "先确认候选计划相对基线是否真的更赚钱，这是最直接关系真钱去留的结论。",
            },
            {
                "stage": "formal_context",
                "label": "再看治理与案卷上下文",
                "asset_keys": ["weekly_governance_review", "review_case_pack"],
                "reason": "再确认最近治理判断和本次案卷事实，避免只凭单一指标下结论。",
            },
        ],
    },
    {
        "question": "为什么这轮训练看起来没进步或越来越像？",
        "rootcause_layers": ["upstream_selection", "training_behavior", "posterior_sizing", "cognitive_review"],
        "read_first": ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report", "rl_training_homogeneity", "rl_learning_fields_shadow_report"],
        "then_read": ["review_case_pack", "paper_trading_feedback"],
        "appendix_keys": [
            "rl_attribution",
            "stock_selection_quality",
            "style_fit_shadow_report",
            "held_action_score_report",
            "stock_selection_quality_weekly_rollup",
            "stock_selection_quality_regime_slice",
            "stock_selection_factor_governance",
            "rl_training_homogeneity",
            "rl_learning_fields_shadow_report",
            "paper_trading_last",
        ],
        "why_this_order": "先看训练侧直接证据，再回到统一案卷核对是否已影响正式业务，最后把附录当补充研究线索。",
        "explain_order": [
            {
                "stage": "training_signal",
                "label": "先看训练侧直接信号",
                "asset_keys": ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report", "rl_training_homogeneity", "rl_learning_fields_shadow_report"],
                "reason": "先看 RL 归因摘要给出的最短排查顺序，再确认上游候选排序是否还有信息含量、股票有没有开始按 trader 风格分人，以及是不是 trader 同质化、动作学习空转或风险响应退化。",
            },
            {
                "stage": "case_pack_cross_check",
                "label": "再看案卷与纸面反馈",
                "asset_keys": ["review_case_pack", "paper_trading_feedback"],
                "reason": "再核对这些训练迹象是否已经反映到计划、执行或纸面交易反馈里，避免把纯研究噪音当成真实业务问题。",
            },
            {
                "stage": "appendix_research",
                "label": "最后看训练解释附录",
                "asset_keys": [
                    "rl_attribution",
                    "stock_selection_quality",
                    "style_fit_shadow_report",
                    "held_action_score_report",
                    "stock_selection_quality_weekly_rollup",
                    "stock_selection_quality_regime_slice",
                    "stock_selection_factor_governance",
                    "rl_training_homogeneity",
                    "rl_learning_fields_shadow_report",
                    "paper_trading_last",
                ],
                "reason": "这些附录用于补细节和找线索，不直接决定是否放行或晋级。",
            },
        ],
    },
    {
        "question": "最近到底是谁在赚钱、谁在吃利润？",
        "rootcause_layers": ["formal_evaluation", "upstream_selection", "posterior_sizing", "team_gate", "execution_constraints", "cognitive_review"],
        "read_first": ["trading_plan_offline_eval", "promotion_evidence", "profit_path_diagnostics"],
        "then_read": ["review_case_pack"],
        "appendix_keys": ["profit_path_diagnostics", "rl_attribution", "paper_trading_feedback"],
        "why_this_order": "先确认正式赚钱结论，再看赚钱链条诊断定位 team/仓位/执行/seat 哪层在吃利润，最后再补案卷与训练解释。",
        "explain_order": [
            {
                "stage": "formal_money",
                "label": "先看正式赚钱结论",
                "asset_keys": ["trading_plan_offline_eval", "promotion_evidence"],
                "reason": "先确认当前计划相对基线到底赚没赚钱，避免把解释层错当成正式放行结论。",
            },
            {
                "stage": "profit_path",
                "label": "再看赚钱链条诊断",
                "asset_keys": ["profit_path_diagnostics"],
                "reason": "这一步专门回答 team 是否真增益、哪一层在吃利润、seat 是否把机会挤没了。",
            },
            {
                "stage": "case_pack",
                "label": "最后回看案卷与训练解释",
                "asset_keys": ["review_case_pack", "rl_attribution", "paper_trading_feedback"],
                "reason": "最后再补本次案卷和训练解释，避免在正式赚钱事实未确认前先陷入细节。",
            },
        ],
    },
    {
        "question": "最近到底在重复犯什么错？",
        "rootcause_layers": ["cognitive_review", "formal_evaluation", "training_behavior"],
        "read_first": ["review_case_pack", "review_memory", "strategy_quality"],
        "then_read": ["promotion_evidence", "paper_trading_feedback"],
        "appendix_keys": [
            "paper_trading_last",
            "rl_training_homogeneity",
            "rl_learning_fields_shadow_report",
        ],
        "why_this_order": "先看统一案卷和长期记忆，再回头核对正式晋级证据与纸面反馈，最后才把训练附录当旁证。",
        "explain_order": [
            {
                "stage": "cognitive_review",
                "label": "先看案卷与长期记忆",
                "asset_keys": ["review_case_pack", "review_memory", "strategy_quality"],
                "reason": "要判断是不是重复犯错，最先要看统一案卷、长期记忆和最近窗口质量趋势。",
            },
            {
                "stage": "formal_cross_check",
                "label": "再看正式证据与纸面反馈",
                "asset_keys": ["promotion_evidence", "paper_trading_feedback"],
                "reason": "再确认这些错误是否已经影响正式晋级判断，或在更贴近真实执行的纸面链路里复现。",
            },
            {
                "stage": "appendix_research",
                "label": "最后看训练解释附录",
                "asset_keys": ["paper_trading_last", "rl_training_homogeneity", "rl_learning_fields_shadow_report"],
                "reason": "训练附录只作为补充旁证，帮助继续调研，不直接替代长期记忆结论。",
            },
        ],
    },
)

_REDLINES = (
    "该清单只是入口地图，不是正式交易事实，也不是第二套评估系统。",
    "正式赚钱结论优先只认 offline_eval / promotion_evidence / weekly_governance_review。",
    "训练解释资产只能帮助开发调参与研究，不得直接替代正式放行结论。",
    "长期记忆主链固定为 facts -> review_case_pack -> review_memory / strategy_quality。",
)

_RECOMMENDED_COMMANDS: tuple[dict[str, str], ...] = (
    {
        "name": "build_evaluation_asset_manifest",
        "purpose": "生成统一评价 / 解释 / 长期记忆入口地图。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"',
    },
    {
        "name": "show_rl_training_batch_summary",
        "purpose": "快速查看训练批量结论与同质化摘要。",
        "command": 'docker compose exec -T scheduler_iofast sh -lc "python tools/show_rl_training_batch_summary.py --auto-mode formal"',
    },
    {
        "name": "build_cognitive_asset_manifest",
        "purpose": "快速查看认知层正式财富入口。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cognitive_asset_manifest.py"',
    },
    {
        "name": "build_rl_attribution",
        "purpose": "生成 RL 归因只读摘要。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_rl_attribution.py"',
    },
    {
        "name": "build_profit_path_diagnostics",
        "purpose": "生成赚钱链条诊断只读快照。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"',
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


def _resolve_asset_snapshot_path(
    *,
    input_root: Path,
    spec: EvaluationAssetSpec,
) -> Path:
    if spec["key"] != "trading_plan_offline_eval" or input_root != DEFAULT_INPUT_ROOT:
        return input_root / spec["snapshot_path"]
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        source = resolve_current_research_fair25d_evidence(
            as_of_date="9999-12-31",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            evaluation_target_source="formal_current",
            horizon=25,
            primary_reason="evaluation_asset_manifest",
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return input_root / "current_fair25d_unavailable.json"
    path = Path(str(source.get("offline_eval_report_path") or ""))
    return (
        path
        if str(source.get("status") or "") == "ok" and path.is_file()
        else input_root / "current_fair25d_unavailable.json"
    )


def _extract_as_of_date(payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    case_meta = payload.get("case_meta")
    if isinstance(case_meta, dict) and case_meta.get("as_of_date"):
        return str(case_meta.get("as_of_date") or "")
    review_request = payload.get("review_request")
    if isinstance(review_request, dict) and review_request.get("as_of_date"):
        return str(review_request.get("as_of_date") or "")
    paper = payload.get("paper")
    if isinstance(paper, dict) and paper.get("window_end"):
        return str(paper.get("window_end") or "")
    return str(
        payload.get("as_of_date")
        or payload.get("window_end")
        or payload.get("batch_as_of_date")
        or ""
    )


def _extract_case_pack_appendix_refs(review_case_pack: Mapping[str, object] | None) -> list[dict[str, str]]:
    if not isinstance(review_case_pack, dict):
        return []
    governance_summary_raw = review_case_pack.get("governance_summary")
    governance_summary = dict(governance_summary_raw) if isinstance(governance_summary_raw, dict) else {}
    refs_raw = governance_summary.get("analysis_appendix_references")
    refs = list(refs_raw) if isinstance(refs_raw, list) else []
    out: list[dict[str, str]] = []
    for item in refs:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "key": str(item.get("key") or ""),
                "category": str(item.get("category") or ""),
                "snapshot_path": str(item.get("snapshot_path") or ""),
                "as_of_date": str(item.get("as_of_date") or ""),
                "summary": str(item.get("summary") or ""),
                "usage_boundary": str(item.get("usage_boundary") or ""),
            }
        )
    return [item for item in out if item["key"]]


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _object_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _resolved_asset_entry(key: str, assets_by_key: Mapping[str, EvaluationAssetRow]) -> dict[str, str]:
    item = assets_by_key.get(key)
    if item is None:
        return {"key": key, "snapshot_path": "", "category": "", "summary": ""}
    return {
        "key": key,
        "snapshot_path": item["snapshot_path"],
        "category": item["category"],
        "summary": item["summary"],
    }


def _build_question_guides(
    *,
    assets: list[EvaluationAssetRow],
    review_case_pack_payload: Mapping[str, object] | None,
) -> list[JsonObject]:
    assets_by_key = {
        str(item.get("key") or ""): item
        for item in assets
        if isinstance(item, dict) and str(item.get("key") or "")
    }
    existing_assets_by_key = {
        key: item
        for key, item in assets_by_key.items()
        if bool(item.get("exists"))
    }
    appendix_refs = _extract_case_pack_appendix_refs(review_case_pack_payload)
    appendix_by_key = {str(item["key"]): item for item in appendix_refs}

    guides: list[JsonObject] = []
    for spec in _QUESTION_GUIDES:
        read_first = [key for key in _string_list(spec.get("read_first")) if key in assets_by_key]
        then_read = [key for key in _string_list(spec.get("then_read")) if key in assets_by_key]
        appendix_keys = [key for key in _string_list(spec.get("appendix_keys")) if key in appendix_by_key]
        explain_order: list[JsonObject] = []
        for order_index, order_spec_raw in enumerate(_object_list(spec.get("explain_order")), start=1):
            order_spec = _as_dict(order_spec_raw)
            if not order_spec:
                continue
            asset_keys = [
                key
                for key in _string_list(order_spec.get("asset_keys"))
                if key in existing_assets_by_key or key in appendix_by_key
            ]
            if not asset_keys:
                continue
            explain_order.append(
                {
                    "step": order_index,
                    "stage": str(order_spec.get("stage") or ""),
                    "label": str(order_spec.get("label") or ""),
                    "asset_keys": asset_keys,
                    "reason": str(order_spec.get("reason") or ""),
                }
            )
        guides.append(
            {
                "question": str(spec.get("question") or ""),
                "read_first": read_first,
                "then_read": then_read,
                "why_this_order": str(spec.get("why_this_order") or ""),
                "rootcause_layers": _string_list(spec.get("rootcause_layers")),
                "explain_order": explain_order,
                "resolved_assets": [
                    _resolved_asset_entry(key, assets_by_key)
                    for key in read_first + [key for key in then_read if key not in read_first]
                ],
                "case_pack_appendix_references": [appendix_by_key[key] for key in appendix_keys],
            }
        )
    return guides


def generate_evaluation_asset_manifest(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> JsonObject:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "evaluation" / "evaluation_asset_manifest_last.json"
    out_hist_dir = output_root_path / "evaluation" / "evaluation_asset_manifest_history"

    assets: list[EvaluationAssetRow] = []
    input_sources: dict[str, str | None] = {}
    missing_required_assets: list[str] = []
    resolved_as_of_date = ""
    review_case_pack_payload: JsonObject | None = None

    for order, spec in enumerate(_ASSET_SPECS, start=1):
        snapshot_path = _resolve_asset_snapshot_path(
            input_root=input_root_path,
            spec=spec,
        )
        asset_payload = _try_read_json(snapshot_path)
        exists = isinstance(asset_payload, dict)
        if str(spec["key"]) == "review_case_pack" and isinstance(asset_payload, dict):
            review_case_pack_payload = asset_payload
        as_of_date = _extract_as_of_date(asset_payload)
        if not resolved_as_of_date and as_of_date:
            resolved_as_of_date = as_of_date
        assets.append(
            {
                "key": spec["key"],
                "read_order": order,
                "category": spec["category"],
                "required": bool(spec["required"]),
                "exists": exists,
                "snapshot_path": snapshot_path.as_posix(),
                "summary": spec["summary"],
                "as_of_date": as_of_date,
            }
        )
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
        "question_guides": _build_question_guides(
            assets=assets,
            review_case_pack_payload=review_case_pack_payload,
        ),
        "recommended_commands": list(_RECOMMENDED_COMMANDS),
        "redlines": list(_REDLINES),
        "note": "该清单本身不是正式评估结论，只是帮助人和 AI 快速定位统一评价、训练解释与长期记忆入口。",
    }

    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_evaluation_asset_manifest"]
