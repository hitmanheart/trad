"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals_verify.py
文件名：trading_plan_generation_service_team_signals_verify.py
文件职责：
- 承载 `trading_plan_generation_service_team_signals.py` 中训练充分性 / shadow 验收 / promotion 读板相关的只读 helper；
- 保持 `team_signals.py` 作为团队融合主入口；
- 子模块只负责 facts-only 摘要，不改变团队信号融合语义。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_value(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        try:
            return int(value or 0)
        except (TypeError, ValueError, OverflowError):
            return 0
    return 0


def _float_value(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        try:
            return float(value or 0.0)
        except (TypeError, ValueError, OverflowError):
            return 0.0
    return 0.0


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return _dict_or_empty(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None



def _build_verify_business_readout_from_counts(
    *,
    report_found: bool,
    traders_total: int,
    ready_count: int,
    sell_path_count: int,
) -> JsonDict:
    if not report_found:
        return {
            "facts_only": True,
            "headline": "尚无最新 shadow 验收报告",
            "claim_boundary": "当前最多只能参考计划内技术摘要，不能宣称 RL 已具备可卖出交易能力",
            "next_focus": "先生成最新 `rl_learning_fields_shadow_report_last.json` 再做业务验收",
        }
    if traders_total <= 0:
        return {
            "facts_only": True,
            "headline": "最新报告里暂无 trader 验收数据",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称学习层已接通",
            "next_focus": "先补报告覆盖的 trader 数据",
        }
    if ready_count <= 0:
        return {
            "facts_only": True,
            "headline": "尚无 trader 达到最小 shadow 验收",
            "claim_boundary": "当前团队层最多只能作为研究观察，不能宣称 RL 学习层已具备可交易价值",
            "next_focus": "先补 formal ready run、episodes 与 symbol 覆盖证据",
        }
    if sell_path_count <= 0:
        return {
            "facts_only": True,
            "headline": "已有最小 shadow 闭环，但卖出证据整体仍不足",
            "claim_boundary": "当前团队层最多只能宣称目标仓位意图已可验证，不能宣称已具备成熟卖出能力",
            "next_focus": "优先补 shadow sell 分布与 eval 卖出执行证据",
        }
    if sell_path_count < traders_total:
        return {
            "facts_only": True,
            "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
            "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
            "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
        }
    return {
        "facts_only": True,
        "headline": "报告内 trader 均已观察到卖出路径",
        "claim_boundary": "当前也仍只是卖出路径证据，不等于成熟交易员已业务验收通过",
        "next_focus": "继续做 baseline/offline_eval 与成本后收益验收",
    }



def _build_training_sufficiency_readout(*, report_found: bool, status: str, traders_total: int, repeat_ready_count: int, cross_seed_count: int, cross_seed_changed_count: int) -> JsonDict:
    if not report_found:
        return {
            "facts_only": True,
            "headline": "尚无训练充分性摘要",
            "claim_boundary": "当前不能宣称 RL 已训练到足以做业务验收",
            "next_focus": "先生成最新 shadow 报告，再看 ready run 与稳定性证据",
        }
    if status == "no_min_training_evidence":
        return {
            "facts_only": True,
            "headline": "训练充分性证据不足",
            "claim_boundary": "当前最多只能作为研发观察，不能宣称 RL 已学够",
            "next_focus": "先补 ready run、episodes 与 symbol 覆盖",
        }
    if status == "minimum_only":
        return {
            "facts_only": True,
            "headline": "已有最小训练证据，但重复 ready run 仍偏少",
            "claim_boundary": "当前不能把单次或少次 ready run 当成训练已足够",
            "next_focus": "继续补最近 ready run 数，再看稳定性",
        }
    if status == "cross_seed_history_insufficient":
        return {
            "facts_only": True,
            "headline": "已有重复 ready run，但跨 seed 稳定性证据仍不足",
            "claim_boundary": "当前不能把训练量直接等价成稳定可用",
            "next_focus": "优先补 cross-seed 或 distinct-seed 对照证据",
        }
    if cross_seed_changed_count > 0:
        return {
            "facts_only": True,
            "headline": "训练量已上来，但跨 seed 稳定性仍有波动",
            "claim_boundary": "当前只能说训练证据在积累，不能宣称行为已稳定",
            "next_focus": "继续看更长训练、更多 ready run 与 cross-seed 收敛情况",
        }
    return {
        "facts_only": True,
        "headline": "训练充分性摘要已具备最小稳定性",
        "claim_boundary": "这仍只是最小训练充分性证据，不等于赚钱业务验收已通过",
        "next_focus": "继续结合 offline_eval 与治理建议做业务验收",
    }



def _load_team_training_sufficiency_summary(per_trader_diag: Mapping[str, object]) -> JsonDict:
    trader_types = [str(k) for k in (per_trader_diag or {}).keys() if str(k) != "data_manager"]
    report_path = Path("runtime_data") / "tmp" / "rl_learning_fields_shadow_report_last.json"
    payload = _read_json_dict(report_path)
    if not isinstance(payload, dict):
        return {
            "facts_only": True,
            "status": "report_missing",
            "report_found": False,
            "report_path": str(report_path.as_posix()),
            "traders_total": len(trader_types),
            "traders_with_min_training_evidence": 0,
            "traders_with_repeat_ready_runs": 0,
            "traders_with_cross_seed_history": 0,
            "traders_with_cross_seed_changed_actions": 0,
            "by_trader": {},
            "business_readout": _build_training_sufficiency_readout(
                report_found=False,
                status="report_missing",
                traders_total=len(trader_types),
                repeat_ready_count=0,
                cross_seed_count=0,
                cross_seed_changed_count=0,
            ),
        }

    summary_by_trader = _dict_or_empty(payload.get("summary_by_trader"))
    by_trader: JsonDict = {}
    missing: list[str] = []
    min_count = 0
    repeat_ready_count = 0
    cross_seed_count = 0
    cross_seed_changed_count = 0

    for tt in trader_types:
        node = _dict_or_empty(summary_by_trader.get(tt))
        if not isinstance(node, dict):
            missing.append(str(tt))
            continue
        latest = _dict_or_empty(node.get("latest"))
        biz = _dict_or_empty(node.get("business_acceptance_summary"))
        eval_profile = _dict_or_empty(latest.get("eval_action_profile"))
        episodes_total = _int_value(eval_profile.get("episodes_total"))
        symbol_count = _int_value(latest.get("symbol_count"))
        ready_run_count = _int_value(node.get("ready_run_count"))
        blocked_run_count = _int_value(node.get("blocked_run_count"))
        cross_seed_status = str(biz.get("cross_seed_check_status") or "")
        min_evidence = bool(biz.get("training_evidence_sufficient_for_shadow_verify"))
        by_trader[str(tt)] = {
            "ready_run_count": int(ready_run_count),
            "blocked_run_count": int(blocked_run_count),
            "latest_eval_episodes": int(episodes_total),
            "latest_shadow_symbol_count": int(symbol_count),
            "min_training_evidence": bool(min_evidence),
            "cross_seed_check_status": cross_seed_status or None,
            "stage": str(biz.get("stage") or "") or None,
        }
        if min_evidence:
            min_count += 1
        if ready_run_count >= 2:
            repeat_ready_count += 1
        if cross_seed_status and cross_seed_status != "insufficient_history":
            cross_seed_count += 1
        if cross_seed_status == "changed_actions":
            cross_seed_changed_count += 1

    status = "ok"
    if min_count <= 0:
        status = "no_min_training_evidence"
    elif repeat_ready_count < len(trader_types):
        status = "minimum_only"
    elif cross_seed_count < len(trader_types):
        status = "cross_seed_history_insufficient"
    elif cross_seed_changed_count > 0:
        status = "cross_seed_changed_actions"
    elif missing:
        status = "partial"

    return {
        "facts_only": True,
        "status": str(status),
        "report_found": True,
        "report_path": str(report_path.as_posix()),
        "traders_total": len(trader_types),
        "traders_with_min_training_evidence": int(min_count),
        "traders_with_repeat_ready_runs": int(repeat_ready_count),
        "traders_with_cross_seed_history": int(cross_seed_count),
        "traders_with_cross_seed_changed_actions": int(cross_seed_changed_count),
        "traders_missing_from_report": list(missing),
        "by_trader": by_trader,
        "business_readout": _build_training_sufficiency_readout(
            report_found=True,
            status=str(status),
            traders_total=len(trader_types),
            repeat_ready_count=int(repeat_ready_count),
            cross_seed_count=int(cross_seed_count),
            cross_seed_changed_count=int(cross_seed_changed_count),
        ),
    }



def _build_promotion_verify_readout(*, report_found: bool, decision: str, reason: str) -> JsonDict:
    if not report_found:
        return {
            "facts_only": True,
            "headline": "尚无 promotion evidence 摘要",
            "claim_boundary": "当前不能宣称治理链已接受上线或晋升方向",
            "next_focus": "先生成最新 promotion_evidence，再看治理建议",
        }
    if decision == "propose_pause_and_investigate":
        return {
            "facts_only": True,
            "headline": "治理链当前建议暂停并排查",
            "claim_boundary": "当前不能把已有证据放大为可晋升或可放行结论",
            "next_focus": "先处理 recommendation.blockers，再继续业务验收",
        }
    if decision:
        return {
            "facts_only": True,
            "headline": "治理链已有最新建议",
            "claim_boundary": f"当前治理建议为 {decision}，仍需结合 blocker 与人工复核解读",
            "next_focus": "继续结合 profitability gate 与 execution sanity 判断是否可推进",
        }
    return {
        "facts_only": True,
        "headline": "治理链摘要已存在，但仍缺明确决策",
        "claim_boundary": "当前不能宣称已具备可晋升结论",
        "next_focus": "先补齐 recommendation.decision / reason",
    }



def _load_team_promotion_verify_summary() -> JsonDict:
    report_path = Path("runtime_data") / "promotion_evidence_last.json"
    payload = _read_json_dict(report_path)
    if not isinstance(payload, dict):
        return {
            "facts_only": True,
            "status": "report_missing",
            "report_found": False,
            "report_path": str(report_path.as_posix()),
            "business_readout": _build_promotion_verify_readout(report_found=False, decision="", reason="report_missing"),
        }
    rec = _dict_or_empty(payload.get("recommendation"))
    inputs = _dict_or_empty(payload.get("inputs"))
    decision = str(rec.get("decision") or "")
    reason = str(rec.get("reason") or "")
    return {
        "facts_only": True,
        "status": str(rec.get("status") or "unknown"),
        "report_found": True,
        "report_path": str(report_path.as_posix()),
        "generated_at": payload.get("generated_at"),
        "offline_eval_window_end": inputs.get("offline_eval_window_end"),
        "decision": decision or None,
        "reason": reason or None,
        "blockers": _list_or_empty(rec.get("blockers")),
        "profitability_gate_status": rec.get("profitability_gate_status"),
        "execution_sanity_status": rec.get("execution_sanity_status"),
        "business_readout": _build_promotion_verify_readout(report_found=True, decision=decision, reason=reason),
    }



def _build_phase25_verify_business_readout(
    *,
    training_summary: Mapping[str, object],
    shadow_summary: Mapping[str, object],
    offline_summary: Mapping[str, object],
    promotion_summary: Mapping[str, object],
) -> JsonDict:
    training_readout = _dict_or_empty(training_summary.get("business_readout"))
    shadow_readout = _dict_or_empty(shadow_summary.get("business_readout"))
    offline_readout = _dict_or_empty(offline_summary.get("business_readout"))
    promotion_readout = _dict_or_empty(promotion_summary.get("business_readout"))

    training_status = str(training_summary.get("status") or "")
    shadow_stage = str(shadow_summary.get("status") or "")
    offline_status = str(offline_summary.get("status") or "")
    promotion_decision = str(promotion_summary.get("decision") or "")
    beat_eq_count = _int_value(offline_summary.get("traders_beating_equal_weight"))

    if shadow_stage == "report_missing":
        return {
            "facts_only": True,
            "headline": "P2.5 验收仍缺最新 shadow 证据",
            "claim_boundary": "当前最多只能做研究观察，不能宣称学习层已形成稳定交易证据",
            "next_focus": str((shadow_readout or {}).get("next_focus") or "先补最新 shadow 报告"),
        }
    if training_status in {"report_missing", "no_min_training_evidence", "minimum_only", "cross_seed_history_insufficient"}:
        return {
            "facts_only": True,
            "headline": "P2.5 当前先卡在训练充分性证据",
            "claim_boundary": "当前不能把少量 ready run 或不足的稳定性证据外推成 RL 已学够",
            "next_focus": str((training_readout or {}).get("next_focus") or "先补训练充分性证据"),
        }
    if offline_status == "data_blocked_empty_universe":
        return {
            "facts_only": True,
            "headline": "P2.5 验收当前先卡在本地数据覆盖",
            "claim_boundary": "当前不能根据 scheduled offline_eval 对赚钱性做正负结论",
            "next_focus": str((offline_readout or {}).get("next_focus") or "先补齐本地行情覆盖，再继续业务验收"),
        }
    if beat_eq_count <= 0:
        return {
            "facts_only": True,
            "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
            "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
            "next_focus": str((offline_readout or {}).get("next_focus") or "继续补 preferred horizon 下的收益对照"),
        }
    if promotion_decision == "propose_pause_and_investigate":
        return {
            "facts_only": True,
            "headline": "P2.5 当前已有部分业务证据，但治理链仍建议暂停排查",
            "claim_boundary": "当前不能把部分正向证据直接外推为可放行结论",
            "next_focus": str((promotion_readout or {}).get("next_focus") or "先处理治理 blocker"),
        }
    return {
        "facts_only": True,
        "headline": "P2.5 当前已具备统一验收读板",
        "claim_boundary": "这仍是 facts-only 验收摘要，不会自动改变交易行为",
        "next_focus": "继续按多窗口、多 trader、扣费后收益与换手解释做后续验收",
    }


def _append_business_note(base_note: object, extra_note: object) -> str:
    parts = [str(x).strip() for x in [base_note, extra_note] if str(x).strip()]
    return "；".join(parts)


def _extract_phase25_observation_note(*, shadow_summary: Mapping[str, object], trader_type: str | None = None) -> str:
    payload = _dict_or_empty(shadow_summary)
    if trader_type:
        by_trader = _dict_or_empty(payload.get("by_trader"))
        node = _dict_or_empty(by_trader.get(str(trader_type)))
        readout = _dict_or_empty(node.get("business_readout"))
        note = str(readout.get("note") or "").strip()
        if "输入配方=" in note:
            return note
        return ""
    readout = _dict_or_empty(payload.get("business_readout"))
    note = str(readout.get("note") or "").strip()
    if "输入配方=" in note or "不要把不同 observation 结果混读" in note:
        return note
    return ""


def _attach_phase25_observation_context(
    *,
    phase25_summary: Mapping[str, object],
    shadow_summary: Mapping[str, object],
) -> JsonDict:
    out = _dict_or_empty(phase25_summary)
    business_readout = _dict_or_empty(out.get("business_readout"))
    overall_observation_note = _extract_phase25_observation_note(shadow_summary=shadow_summary)
    if overall_observation_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_business_note(business_readout.get("note"), overall_observation_note)
        out["business_readout"] = business_readout

    offline_summary = _dict_or_empty(out.get("offline_eval_verify_summary"))
    by_trader = _dict_or_empty(offline_summary.get("by_trader"))
    if by_trader:
        patched_by_trader: JsonDict = {}
        for trader_type, node in by_trader.items():
            item = _dict_or_empty(node)
            item_readout = _dict_or_empty(item.get("business_readout"))
            trader_observation_note = _extract_phase25_observation_note(
                shadow_summary=shadow_summary,
                trader_type=str(trader_type),
            )
            if trader_observation_note:
                item_readout = dict(item_readout)
                item_readout["note"] = _append_business_note(item_readout.get("note"), trader_observation_note)
                item["business_readout"] = item_readout
            patched_by_trader[str(trader_type)] = item
        offline_summary = dict(offline_summary)
        offline_summary["by_trader"] = patched_by_trader
        out["offline_eval_verify_summary"] = offline_summary
    return out



def _pick_owner_and_supporting_traders(items: list[tuple[str, float, float]]) -> tuple[str | None, list[str]]:
    """从 symbol 贡献列表中选出主责任 trader 与辅助 trader。"""
    ranked: list[tuple[float, str]] = []
    for trader, raw_score, trader_weight in list(items or []):
        try:
            weighted = float(max(0.0, float(raw_score))) * float(trader_weight)
        except (TypeError, ValueError, OverflowError):
            weighted = 0.0
        ranked.append((float(weighted), str(trader)))
    ranked.sort(key=lambda x: (-float(x[0]), str(x[1])))
    if not ranked:
        return None, []
    owner = str(ranked[0][1])
    supporting = [str(trader) for _score, trader in ranked[1:] if str(trader) and str(trader) != owner]
    return owner, list(dict.fromkeys(supporting))


def _build_seat_ownership_summary(*, signals: Mapping[str, Mapping[str, object]]) -> JsonDict:
    """构造 team/default 计划的席位归属摘要（facts-only）。"""
    owned_symbols: list[str] = []
    shared_symbols: list[str] = []
    for sym, row in (signals or {}).items():
        if not isinstance(row, dict):
            continue
        symbol = str(sym)
        owner = str(row.get("owner_trader") or "").strip()
        supporting = row.get("supporting_traders") if isinstance(row.get("supporting_traders"), list) else []
        if owner:
            owned_symbols.append(symbol)
        if supporting:
            shared_symbols.append(symbol)
    return {
        "owned_symbols": list(dict.fromkeys(owned_symbols)),
        "shared_symbols": list(dict.fromkeys(shared_symbols)),
        "legacy_unassigned_symbols": [],
        "owner_assignment_method": "team_contribution_max_v1",
    }


def _load_team_phase25_verify_summary(*, cfg: TradingPlanGenerationConfig, per_trader_diag: Mapping[str, object]) -> JsonDict:
    training_summary = _load_team_training_sufficiency_summary(per_trader_diag)
    shadow_summary = _load_team_learned_fields_verify_summary(per_trader_diag)
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as team_signals,
    )

    offline_summary = team_signals._load_team_offline_eval_verify_summary(
        cfg=cfg,
        per_trader_diag=dict(per_trader_diag),
    )
    promotion_summary = _load_team_promotion_verify_summary()
    out = {
        "facts_only": True,
        "training_sufficiency_summary": training_summary,
        "shadow_verify_summary": shadow_summary,
        "offline_eval_verify_summary": offline_summary,
        "promotion_verify_summary": promotion_summary,
        "business_readout": _build_phase25_verify_business_readout(
            training_summary=training_summary,
            shadow_summary=shadow_summary,
            offline_summary=offline_summary,
            promotion_summary=promotion_summary,
        ),
    }
    return _attach_phase25_observation_context(
        phase25_summary=out,
        shadow_summary=shadow_summary,
    )



def _load_team_learned_fields_verify_summary(per_trader_diag: Mapping[str, object]) -> JsonDict:
    """只读接入最新 shadow 验收摘要（facts-only；不改变 team/default 语义）。"""
    trader_types = [str(k) for k in (per_trader_diag or {}).keys() if str(k) != "data_manager"]
    report_path = Path("runtime_data") / "tmp" / "rl_learning_fields_shadow_report_last.json"
    payload = _read_json_dict(report_path)
    if not isinstance(payload, dict):
        return {
            "facts_only": True,
            "status": "report_missing",
            "report_found": False,
            "report_path": str(report_path.as_posix()),
            "trader_types_requested": list(trader_types),
            "traders_total": len(trader_types),
            "by_trader": {},
            "business_readout": _build_verify_business_readout_from_counts(
                report_found=False,
                traders_total=len(trader_types),
                ready_count=0,
                sell_path_count=0,
            ),
        }

    report_summary = _dict_or_empty(payload.get("business_acceptance_summary"))
    by_trader = _dict_or_empty(report_summary.get("by_trader"))
    filtered_by_trader: JsonDict = {}
    missing_traders: list[str] = []
    ready_count = 0
    sell_path_count = 0
    risk_response_count = 0
    buy_reallocation_count = 0
    cash_reserve_count = 0
    bucket_saturation_count = 0
    training_gap: list[str] = []
    sell_gap: list[str] = []
    snapshot_sell_gap: list[str] = []
    bucket_saturation_gap: list[str] = []
    risk_response_gap: list[str] = []
    buy_reallocation_gap: list[str] = []
    cash_reserve_gap: list[str] = []
    stop_loss_adding_risk_gap: list[str] = []
    for tt in trader_types:
        item = _dict_or_empty(by_trader.get(tt))
        if not item:
            missing_traders.append(str(tt))
            continue
        filtered_by_trader[str(tt)] = dict(item)
        if bool(item.get("training_evidence_sufficient_for_shadow_verify")):
            ready_count += 1
        else:
            training_gap.append(str(tt))
        if str(item.get("stage") or "") == "shadow_sell_path_observed":
            sell_path_count += 1
        else:
            sell_gap.append(str(tt))
            if bool(item.get("shadow_snapshot_sell_missing_only")):
                snapshot_sell_gap.append(str(tt))
        if bool(item.get("risk_response_observed")):
            risk_response_count += 1
            risk_response_gap.append(str(tt))
        if bool(item.get("buy_reallocation_observed")):
            buy_reallocation_count += 1
            buy_reallocation_gap.append(str(tt))
        if bool(item.get("cash_reserve_observed")):
            cash_reserve_count += 1
            cash_reserve_gap.append(str(tt))
        if _float_value(item.get("stop_loss_adding_risk_rate")) > 0.0:
            stop_loss_adding_risk_gap.append(str(tt))
        if bool(item.get("bucket_saturation_suspected")):
            bucket_saturation_count += 1
            bucket_saturation_gap.append(str(tt))

    status = "ok" if not missing_traders else "partial"
    readout = _dict_or_empty(report_summary.get("business_readout"))
    return {
        "facts_only": True,
        "status": str(status),
        "report_found": True,
        "report_path": str(report_path.as_posix()),
        "report_generated_at_utc": payload.get("generated_at_utc"),
        "trader_types_requested": list(trader_types),
        "traders_total": len(trader_types),
        "traders_ready_for_min_shadow_verify": int(ready_count),
        "traders_with_shadow_sell_path_observed": int(sell_path_count),
        "traders_with_risk_response_observed": list(risk_response_gap),
        "traders_with_risk_response_observed_count": int(risk_response_count),
        "traders_with_buy_reallocation_observed": list(buy_reallocation_gap),
        "traders_with_buy_reallocation_observed_count": int(buy_reallocation_count),
        "traders_with_cash_reserve_observed": list(cash_reserve_gap),
        "traders_with_cash_reserve_observed_count": int(cash_reserve_count),
        "traders_with_stop_loss_adding_risk": list(stop_loss_adding_risk_gap),
        "traders_with_stop_loss_adding_risk_count": int(len(stop_loss_adding_risk_gap)),
        "traders_with_bucket_saturation_suspected": list(bucket_saturation_gap),
        "traders_with_bucket_saturation_suspected_count": int(bucket_saturation_count),
        "traders_missing_sell_side_evidence": list(sell_gap),
        "traders_with_eval_sell_but_shadow_snapshot_missing": list(snapshot_sell_gap),
        "traders_with_eval_sell_but_shadow_snapshot_missing_count": int(len(snapshot_sell_gap)),
        "traders_with_training_evidence_gap": list(training_gap),
        "traders_missing_from_report": list(missing_traders),
        "by_trader": filtered_by_trader,
        "business_readout": _dict_or_empty(readout)
        if readout
        else _build_verify_business_readout_from_counts(
            report_found=True,
            traders_total=len(trader_types),
            ready_count=int(ready_count),
            sell_path_count=int(sell_path_count),
        ),
    }
