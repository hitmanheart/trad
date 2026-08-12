"""
文件路径：zservices/trading/contracts/trading_plan_contracts.py
文件名：trading_plan_contracts.py
主要功能/职责：TradingPlan/Signals/Diagnostics 的最小稳定契约（Contract-First）。

设计约束（来自 DESIGN.md）：
- 这里只定义“稳定的 I/O 结构”和“dict<->dataclass 的映射/校验”。
- 禁止在此处引入任何业务规则、门禁规则、或网络取数。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _try_parse_non_negative_float(value: object) -> tuple[float | None, bool]:
    """best-effort 解析非负数，失败时返回 (None, False)。"""
    if not isinstance(value, str | bytes | int | float):
        return None, False
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None, False
    if parsed < 0.0:
        return None, False
    return float(parsed), True


def _learning_intent_successor_outputs_from_signal(row: object) -> JsonDict:
    if not isinstance(row, Mapping):
        return {}
    sample = row.get("learning_intent_independent_producer_shadow_sample")
    if not isinstance(sample, Mapping):
        sample = row.get("learning_intent_successor_candidate_readonly_sample")
    if not isinstance(sample, Mapping):
        return {}
    outputs = sample.get("candidate_outputs")
    return dict(outputs) if isinstance(outputs, Mapping) else {}


def _has_learning_intent_successor_target(row: object) -> bool:
    if not isinstance(row, Mapping):
        return False
    if "local_intended_target_position_before_position_sizing" in row:
        return True
    outputs = _learning_intent_successor_outputs_from_signal(row)
    return "local_intended_target_position_before_position_sizing" in outputs


def _has_learning_intent_successor_urgency(row: object) -> bool:
    if not isinstance(row, Mapping):
        return False
    if "local_urgency_before_rebalance_scheduler" in row:
        return True
    outputs = _learning_intent_successor_outputs_from_signal(row)
    return "local_urgency_before_rebalance_scheduler" in outputs


def _validate_signal_learning_fields_minimal(signals: Sequence[object] | None) -> list[str]:
    """校验 signals 中可选学习字段的最小稳定口径。"""
    issues: list[str] = []
    if not isinstance(signals, list):
        return issues

    for i, row in enumerate(signals[:10]):
        if not isinstance(row, Mapping):
            continue
        has_learning_fields = any(
            key in row
            for key in (
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
                "training_run_id",
                "training_manifest_path",
                "training_evidence",
            )
        )
        if not has_learning_fields:
            continue

        if (
            "local_intended_target_position_before_position_sizing" in row
            or "local_urgency_before_rebalance_scheduler" in row
        ) and not (str(row.get("training_run_id") or "").strip() or str(row.get("training_manifest_path") or "").strip()):
            issues.append(f"signals_learning_fields_missing_training_reference:{i}")

        evidence = row.get("training_evidence")
        if evidence is None:
            continue
        if not isinstance(evidence, Mapping):
            issues.append(f"signals_training_evidence_not_dict:{i}")
            continue
        for key in ("ready_for_learned_fields", "blocked_reasons"):
            if key not in evidence:
                issues.append(f"signals_training_evidence_missing:{key}:{i}")

    return issues


def _validate_signal_seat_action_mode_minimal(signals: Sequence[object] | None) -> list[str]:
    """校验 signals 中 seat_action_mode 的最小稳定口径。"""
    issues: list[str] = []
    if not isinstance(signals, list):
        return issues

    buy_modes = {"blocked", "limited_buy", "active_buy"}
    held_add_modes = {"held_add"}
    held_modes = {"held_keep", "held_reduce", "held_exit"} | held_add_modes
    allowed_modes = buy_modes | held_modes
    for i, row in enumerate(signals[:10]):
        if not isinstance(row, Mapping):
            continue
        seat_state_applied = bool(row.get("seat_state_applied"))
        seat_action_mode = row.get("seat_action_mode")
        if seat_action_mode is None and not seat_state_applied:
            continue
        mode = str(seat_action_mode or "").strip()
        if not mode:
            issues.append(f"signals_missing:seat_action_mode:{i}")
            continue
        if mode not in allowed_modes:
            issues.append(f"signals_invalid:seat_action_mode:{i}:{mode}")
            continue

        if mode in buy_modes | held_add_modes:
            if "approved_buying_power" not in row:
                issues.append(f"signals_missing:approved_buying_power:{i}")
            if "cash_reserve_ratio_hint" not in row:
                issues.append(f"signals_missing:cash_reserve_ratio_hint:{i}")
            if mode in buy_modes:
                continue

        current_symbol_position = row.get("current_symbol_position")
        if current_symbol_position is None:
            issues.append(f"signals_missing:current_symbol_position:{i}")
        elif not isinstance(current_symbol_position, dict):
            issues.append(f"signals_invalid:current_symbol_position:{i}")
        else:
            for key in (
                "symbol",
                "owner_trader",
                "seat_id",
                "shares_total",
                "sellable_shares",
                "locked_shares_today",
                "avg_cost",
                "has_position",
            ):
                if key not in current_symbol_position:
                    issues.append(f"signals_current_symbol_position_missing:{key}:{i}")
            signal_symbol = str(row.get("symbol") or "").strip()
            signal_owner = str(row.get("owner_trader") or "").strip()
            signal_seat = str(row.get("seat_id") or "").strip()
            position_symbol = str(current_symbol_position.get("symbol") or "").strip()
            position_owner = str(current_symbol_position.get("owner_trader") or "").strip()
            position_seat = str(current_symbol_position.get("seat_id") or "").strip()
            if signal_symbol and position_symbol and signal_symbol != position_symbol:
                issues.append(f"signals_current_symbol_position_symbol_mismatch:{i}")
            if signal_owner and position_owner and signal_owner != position_owner:
                issues.append(f"signals_current_symbol_position_owner_mismatch:{i}")
            if signal_seat and position_seat and signal_seat != position_seat:
                issues.append(f"signals_current_symbol_position_seat_mismatch:{i}")
            shares_total, shares_total_ok = _try_parse_non_negative_float(current_symbol_position.get("shares_total"))
            sellable_shares, sellable_shares_ok = _try_parse_non_negative_float(current_symbol_position.get("sellable_shares"))
            locked_shares_today, locked_shares_today_ok = _try_parse_non_negative_float(current_symbol_position.get("locked_shares_today"))
            avg_cost, avg_cost_ok = _try_parse_non_negative_float(current_symbol_position.get("avg_cost"))
            has_position_raw = current_symbol_position.get("has_position")
            has_position_ok = isinstance(has_position_raw, bool)
            has_position = bool(has_position_raw) if has_position_ok else False
            if not shares_total_ok:
                issues.append(f"signals_current_symbol_position_invalid:shares_total:{i}")
            if not sellable_shares_ok:
                issues.append(f"signals_current_symbol_position_invalid:sellable_shares:{i}")
            if not locked_shares_today_ok:
                issues.append(f"signals_current_symbol_position_invalid:locked_shares_today:{i}")
            if not avg_cost_ok:
                issues.append(f"signals_current_symbol_position_invalid:avg_cost:{i}")
            if not has_position_ok:
                issues.append(f"signals_current_symbol_position_invalid:has_position:{i}")
            if not (shares_total_ok and sellable_shares_ok and locked_shares_today_ok and has_position_ok):
                pass
            else:
                if shares_total is None or sellable_shares is None or locked_shares_today is None:
                    issues.append(f"signals_current_symbol_position_invalid:numeric_parse_none:{i}")
                    continue
                if has_position and shares_total <= 0.0:
                    issues.append(f"signals_current_symbol_position_invalid:has_position_without_shares:{i}")
                if (not has_position) and (shares_total > 0.0 or sellable_shares > 0.0 or locked_shares_today > 0.0):
                    issues.append(f"signals_current_symbol_position_invalid:no_position_with_shares:{i}")
                if sellable_shares + locked_shares_today > shares_total + 1e-9:
                    issues.append(f"signals_current_symbol_position_invalid:share_breakdown_exceeds_total:{i}")

        if not str(row.get("reasoning") or "").strip():
            issues.append(f"signals_missing:reasoning:{i}")
        if not _has_learning_intent_successor_target(row):
            issues.append(f"signals_missing:local_intended_target_position_before_position_sizing:{i}")

    return issues


def _validate_signal_seat_fields_minimal(signals: Sequence[object] | None) -> list[str]:
    """校验 signals 中 seat/owner 相关字段的最小稳定口径。"""
    issues: list[str] = []
    if not isinstance(signals, list):
        return issues

    for i, row in enumerate(signals[:10]):
        if not isinstance(row, Mapping):
            continue
        has_seat_fields = any(key in row for key in ("owner_trader", "seat_id", "supporting_traders"))
        if not has_seat_fields:
            continue

        owner_trader = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        if not owner_trader:
            issues.append(f"signals_missing:owner_trader:{i}")
        if not seat_id:
            issues.append(f"signals_missing:seat_id:{i}")

        supporting = row.get("supporting_traders")
        if supporting is not None and not isinstance(supporting, list):
            issues.append(f"signals_invalid:supporting_traders:{i}")

    return issues


def _signal_is_rl_mainline_minimal(row: object) -> bool:
    """判断 signal 是否已进入 RL incumbent 主链最小契约范围。"""
    if not isinstance(row, Mapping):
        return False
    decision_source = str(row.get("decision_source") or "").strip()
    if decision_source == "trader_rl_incumbent_serving":
        return True
    if str(row.get("rl_manifest_path") or "").strip():
        return True
    if str(row.get("rl_artifact_id") or "").strip():
        return True
    return isinstance(row.get("rl_signature_summary"), Mapping)


def _validate_rl_signal_contract_minimal(signals: Sequence[object] | None) -> list[str]:
    """校验 RL incumbent 主链 signal 的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(signals, list):
        return issues

    for i, row in enumerate(signals[:10]):
        if not isinstance(row, Mapping) or not _signal_is_rl_mainline_minimal(row):
            continue

        for key in ("seat_budget_ok", "current_position", "delta_target_position"):
            if key not in row:
                issues.append(f"signals_missing:{key}:{i}")
        if not _has_learning_intent_successor_urgency(row):
            issues.append(f"signals_missing:local_urgency_before_rebalance_scheduler:{i}")

        if not str(row.get("policy_entry_score_source") or "").strip():
            issues.append(f"signals_missing:policy_entry_score_source:{i}")
        if not (
            str(row.get("local_urgency_source") or "").strip()
            or str(row.get("learning_intent_behavior_source") or "").strip()
        ):
            issues.append(f"signals_missing:local_urgency_source:{i}")
        if not str(row.get("rl_manifest_path") or "").strip():
            issues.append(f"signals_missing:rl_manifest_path:{i}")
        if not str(row.get("rl_artifact_id") or "").strip():
            issues.append(f"signals_missing:rl_artifact_id:{i}")

        rl_signature_summary = row.get("rl_signature_summary")
        if rl_signature_summary is None:
            issues.append(f"signals_missing:rl_signature_summary:{i}")
        elif not isinstance(rl_signature_summary, Mapping):
            issues.append(f"signals_invalid:rl_signature_summary:{i}")

        try:
            delta_target = float(row.get("delta_target_position") or 0.0)
        except (TypeError, ValueError):
            delta_target = 0.0
        if row.get("seat_budget_ok") is False and delta_target > 0.0 and not str(row.get("budget_block_reason") or "").strip():
            issues.append(f"signals_missing:budget_block_reason:{i}")

    return issues


def _validate_order_seat_fields_minimal(trading_plan: Mapping[str, object] | None) -> list[str]:
    """校验 orders 中 owner/policy_scope 相关字段的最小稳定口径。"""
    issues: list[str] = []
    if not isinstance(trading_plan, Mapping):
        return issues

    orders = trading_plan.get("orders")
    if not isinstance(orders, list):
        return issues

    for i, row in enumerate(orders[:10]):
        if not isinstance(row, Mapping):
            continue
        has_seat_fields = any(key in row for key in ("owner_trader", "seat_id", "policy_scope", "override_reason"))
        if not has_seat_fields:
            continue

        owner_trader = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        policy_scope = str(row.get("policy_scope") or "").strip()
        override_reason = str(row.get("override_reason") or "").strip()

        if not owner_trader:
            issues.append(f"orders_missing:owner_trader:{i}")
        if not seat_id:
            issues.append(f"orders_missing:seat_id:{i}")
        if not policy_scope:
            issues.append(f"orders_missing:policy_scope:{i}")
        elif policy_scope not in ("seat", "global"):
            issues.append(f"orders_invalid:policy_scope:{i}")
        if policy_scope == "global" and not override_reason:
            issues.append(f"orders_missing:override_reason:{i}")

    return issues


def _validate_seat_ownership_summary_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验 diagnostics.seat_ownership_summary 的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    summary = diagnostics.get("seat_ownership_summary")
    if not isinstance(summary, Mapping) or not summary:
        return issues

    for key in ("owned_symbols", "shared_symbols", "legacy_unassigned_symbols", "owner_assignment_method"):
        if key not in summary:
            issues.append(f"seat_ownership_summary_missing:{key}")

    for key in ("owned_symbols", "shared_symbols", "legacy_unassigned_symbols"):
        if key in summary and not isinstance(summary.get(key), list):
            issues.append(f"seat_ownership_summary_invalid:{key}")

    return issues


def _validate_team_seat_budget_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验 diagnostics.team_seat_budget 的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    budget = diagnostics.get("team_seat_budget")
    if not isinstance(budget, Mapping) or not budget:
        return issues

    for key in (
        "budget_version",
        "mode",
        "apply_mode_effective",
        "inputs",
        "global_budget",
        "seats",
    ):
        if key not in budget:
            issues.append(f"team_seat_budget_missing:{key}")

    seats = budget.get("seats")
    if not isinstance(seats, Mapping):
        issues.append("team_seat_budget_invalid:seats")
        return issues

    for seat_id, row in list(seats.items())[:10]:
        if not isinstance(row, Mapping):
            issues.append(f"team_seat_budget_row_not_dict:{seat_id}")
            continue
        for key in (
            "status",
            "nav_target_ratio",
            "max_gross_exposure",
            "max_new_risk_this_cycle",
            "constraints_applied",
        ):
            if key not in row:
                issues.append(f"team_seat_budget_row_missing:{seat_id}:{key}")
        if "constraints_applied" in row and not isinstance(row.get("constraints_applied"), list):
            issues.append(f"team_seat_budget_row_invalid:{seat_id}:constraints_applied")

    return issues


def _validate_team_account_exposure_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验 diagnostics.team_account_exposure 的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    exposure = diagnostics.get("team_account_exposure")
    if not isinstance(exposure, Mapping) or not exposure:
        return issues

    for key in (
        "exposure_version",
        "inputs",
        "same_symbol",
        "industry_exposure",
        "theme_exposure",
        "summary",
    ):
        if key not in exposure:
            issues.append(f"team_account_exposure_missing:{key}")

    same_symbol = exposure.get("same_symbol")
    if isinstance(same_symbol, Mapping):
        for key in ("multi_seat_symbol_count", "shared_signal_symbol_count", "by_symbol"):
            if key not in same_symbol:
                issues.append(f"team_account_exposure_same_symbol_missing:{key}")

    return issues


def _validate_plan_input_seat_state_snapshot_minimal(plan_inputs: Mapping[str, object] | None) -> list[str]:
    """校验 plan_inputs.default.portfolio_context.seat_state_snapshot 的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(plan_inputs, Mapping):
        return issues

    default_node = plan_inputs.get("default")
    if not isinstance(default_node, Mapping):
        return issues

    portfolio_context = default_node.get("portfolio_context")
    if not isinstance(portfolio_context, Mapping):
        return issues

    snapshot = portfolio_context.get("seat_state_snapshot")
    if snapshot is None:
        return issues
    if not isinstance(snapshot, Mapping) or not snapshot:
        issues.append("plan_inputs_seat_state_snapshot_invalid:root")
        return issues

    for key in ("as_of_date", "source_versions", "artifacts", "seats"):
        if key not in snapshot:
            issues.append(f"plan_inputs_seat_state_snapshot_missing:{key}")

    source_versions = snapshot.get("source_versions")
    if source_versions is not None and not isinstance(source_versions, Mapping):
        issues.append("plan_inputs_seat_state_snapshot_invalid:source_versions")
    elif isinstance(source_versions, Mapping):
        for key in ("account_snapshot_version", "exposure_version", "budget_version"):
            if key not in source_versions:
                issues.append(f"plan_inputs_seat_state_snapshot_source_versions_missing:{key}")

    artifacts = snapshot.get("artifacts")
    if artifacts is not None and not isinstance(artifacts, Mapping):
        issues.append("plan_inputs_seat_state_snapshot_invalid:artifacts")
    elif isinstance(artifacts, Mapping):
        for key in (
            "account_snapshot_last_path",
            "team_account_exposure_last_path",
            "team_seat_budget_last_path",
        ):
            if key not in artifacts:
                issues.append(f"plan_inputs_seat_state_snapshot_artifacts_missing:{key}")

    seats = snapshot.get("seats")
    if seats is not None and not isinstance(seats, Mapping):
        issues.append("plan_inputs_seat_state_snapshot_invalid:seats")
        return issues

    if isinstance(seats, Mapping):
        for seat_id, row in list(seats.items())[:10]:
            if not isinstance(row, Mapping):
                issues.append(f"plan_inputs_seat_state_snapshot_row_not_dict:{seat_id}")
                continue
            for key in (
                "owner_trader",
                "status",
                "deployable_cash",
                "reserved_cash",
                "committed_capital",
                "approved_buying_power",
                "constraints_applied",
                "override_reason",
                "performance_evidence_status",
                "evidence_source_summary",
                "positions_summary",
            ):
                if key not in row:
                    issues.append(f"plan_inputs_seat_state_snapshot_row_missing:{seat_id}:{key}")
            if "constraints_applied" in row and not isinstance(row.get("constraints_applied"), list):
                issues.append(f"plan_inputs_seat_state_snapshot_row_invalid:{seat_id}:constraints_applied")
            if "evidence_source_summary" in row and not isinstance(row.get("evidence_source_summary"), Mapping):
                issues.append(f"plan_inputs_seat_state_snapshot_row_invalid:{seat_id}:evidence_source_summary")
            positions_summary = row.get("positions_summary")
            if positions_summary is not None and not isinstance(positions_summary, Mapping):
                issues.append(f"plan_inputs_seat_state_snapshot_row_invalid:{seat_id}:positions_summary")
            elif isinstance(positions_summary, Mapping):
                for key in ("symbol_count", "sellable_symbol_count", "locked_symbol_count"):
                    if key not in positions_summary:
                        issues.append(f"plan_inputs_seat_state_snapshot_positions_summary_missing:{seat_id}:{key}")

    return issues



def _validate_rebalance_scheduler_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验分批执行器诊断的最小稳定字段。

    说明：
    - 只校验稳定 schema，不校验业务数值优劣；
    - 兼容期允许 legacy `desired_delta` 继续存在，但新契约以
      `desired_delta_position` 为首选字段。
    """
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    rs = diagnostics.get("rebalance_scheduler")
    if not isinstance(rs, Mapping) or not rs:
        return issues

    for key in ("apply_mode_requested", "apply_mode_effective", "status", "reason", "per_symbol"):
        if key not in rs:
            issues.append(f"rebalance_scheduler_missing:{key}")

    per_symbol = rs.get("per_symbol")
    if not isinstance(per_symbol, Mapping):
        issues.append("rebalance_scheduler_invalid:per_symbol")
        return issues

    for i, (sym, row) in enumerate(list(per_symbol.items())[:10]):
        if not isinstance(row, Mapping):
            issues.append(f"rebalance_scheduler_row_not_dict:{sym}:{i}")
            continue
        for key in (
            "current_position",
            "final_target_position",
            "target_position_source",
            "local_urgency_before_rebalance_scheduler",
            "local_urgency_source",
            "scheduled_delta_today",
            "scheduled_target_today",
            "blocked_reasons",
            "notes",
        ):
            if key not in row:
                issues.append(f"rebalance_scheduler_row_missing:{sym}:{key}")
        if "desired_delta_position" not in row and "desired_delta" not in row:
            issues.append(f"rebalance_scheduler_row_missing:{sym}:desired_delta_position")

    return issues


def _validate_learned_fields_team_summary_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验团队学习字段总览读板的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    summary = diagnostics.get("learned_fields_team_summary")
    if not isinstance(summary, Mapping) or not summary:
        return issues

    for key in (
        "facts_only",
        "traders_total",
        "traders_with_hook",
        "traders_with_learning_fields_emitted",
        "by_trader",
    ):
        if key not in summary:
            issues.append(f"learned_fields_team_summary_missing:{key}")

    by_trader = summary.get("by_trader")
    if not isinstance(by_trader, Mapping):
        issues.append("learned_fields_team_summary_invalid:by_trader")
        return issues

    for trader_type, row in list(by_trader.items())[:10]:
        if not isinstance(row, Mapping):
            issues.append(f"learned_fields_team_summary_row_not_dict:{trader_type}")
            continue
        for key in (
            "hook_present",
            "learning_fields_emitted_symbol_count",
            "local_intended_target_position_before_position_sizing_count",
            "local_urgency_before_rebalance_scheduler_count",
            "training_reference_count",
            "training_evidence_ready_count",
            "shadow_symbol_count",
            "technical_feature_snapshot_count",
            "sector_feature_snapshot_count",
            "sector_feature_snapshot_missing_count",
            "d1_sector_moneyflow_snapshot_count",
            "d1_sector_moneyflow_snapshot_missing_count",
            "d1_cyq_feature_snapshot_count",
            "d1_cyq_feature_snapshot_missing_count",
            "d1_observation_context_ready_count",
        ):
            if key not in row:
                issues.append(f"learned_fields_team_summary_row_missing:{trader_type}:{key}")

    return issues


def _validate_phase25_verify_summary_minimal(diagnostics: Mapping[str, object] | None) -> list[str]:
    """校验 P2.5 统一验收读板的最小稳定字段。"""
    issues: list[str] = []
    if not isinstance(diagnostics, Mapping):
        return issues

    summary = diagnostics.get("phase25_verify_summary")
    if not isinstance(summary, Mapping) or not summary:
        return issues

    for key in (
        "facts_only",
        "training_sufficiency_summary",
        "shadow_verify_summary",
        "offline_eval_verify_summary",
        "promotion_verify_summary",
        "business_readout",
    ):
        if key not in summary:
            issues.append(f"phase25_verify_summary_missing:{key}")

    for key in (
        "training_sufficiency_summary",
        "shadow_verify_summary",
        "offline_eval_verify_summary",
        "promotion_verify_summary",
    ):
        node = summary.get(key)
        if node is not None and not isinstance(node, Mapping):
            issues.append(f"phase25_verify_summary_invalid:{key}")

    readout = summary.get("business_readout")
    if readout is not None and not isinstance(readout, Mapping):
        issues.append("phase25_verify_summary_invalid:business_readout")
    elif isinstance(readout, Mapping):
        for key in ("headline", "claim_boundary", "next_focus"):
            if key not in readout:
                issues.append(f"phase25_verify_summary_business_readout_missing:{key}")

    return issues


@dataclass(frozen=True)
class TradingPlanArtifact:
    """落盘交易计划工件（SSOT + evidence）。"""

    plan_metadata: JsonDict
    trading_plan: JsonDict
    signals: JsonRows
    trade_gate: JsonDict | None = None
    diagnostics: JsonDict | None = None
    plan_inputs: JsonDict | None = None

    @staticmethod
    def from_dict(payload: Mapping[str, object]) -> TradingPlanArtifact:
        if not isinstance(payload, Mapping):
            raise TypeError("TradingPlanArtifact.from_dict expects a dict payload")
        pm = payload.get("plan_metadata") or {}
        tp = payload.get("trading_plan") or {}
        sigs = payload.get("signals") or []
        if not isinstance(pm, Mapping):
            pm = {}
        if not isinstance(tp, Mapping):
            tp = {}
        if not isinstance(sigs, list):
            sigs = []
        tg = payload.get("trade_gate")
        if tg is not None and not isinstance(tg, Mapping):
            tg = None
        diag = payload.get("diagnostics")
        if diag is not None and not isinstance(diag, Mapping):
            diag = None
        pi = payload.get("plan_inputs")
        if pi is not None and not isinstance(pi, Mapping):
            pi = None
        return TradingPlanArtifact(
            plan_metadata=dict(pm),
            trading_plan=dict(tp),
            signals=[dict(x) for x in sigs if isinstance(x, Mapping)],
            trade_gate=dict(tg) if isinstance(tg, Mapping) else None,
            diagnostics=dict(diag) if isinstance(diag, Mapping) else None,
            plan_inputs=dict(pi) if isinstance(pi, Mapping) else None,
        )

    def to_dict(self) -> JsonDict:
        return {
            "plan_metadata": dict(self.plan_metadata),
            "trading_plan": dict(self.trading_plan),
            "signals": [dict(x) for x in (self.signals or [])],
            "trade_gate": dict(self.trade_gate) if isinstance(self.trade_gate, Mapping) else self.trade_gate,
            "diagnostics": dict(self.diagnostics) if isinstance(self.diagnostics, Mapping) else self.diagnostics,
            "plan_inputs": dict(self.plan_inputs) if isinstance(self.plan_inputs, Mapping) else self.plan_inputs,
        }

    def validate_minimal(self) -> list[str]:
        """返回问题列表；为空表示通过最小契约检查。"""
        issues: list[str] = []
        if not self.plan_metadata:
            issues.append("missing_plan_metadata")
        else:
            for key in ("as_of_date", "trader_type", "generator_id"):
                if not self.plan_metadata.get(key):
                    issues.append(f"plan_metadata_missing:{key}")

        if not isinstance(self.trading_plan, Mapping):
            issues.append("trading_plan_not_dict")
        else:
            if "orders" not in self.trading_plan:
                issues.append("trading_plan_missing:orders")
            if "status" not in self.trading_plan:
                issues.append("trading_plan_missing:status")

        if not isinstance(self.signals, list):
            issues.append("signals_not_list")
        else:
            for i, row in enumerate(self.signals[:10]):
                if not isinstance(row, Mapping):
                    issues.append(f"signals_row_not_dict:{i}")
                    continue
                if not row.get("symbol"):
                    issues.append(f"signals_missing:symbol:{i}")
                if "target_position" not in row:
                    issues.append(f"signals_missing:target_position:{i}")

        issues.extend(_validate_signal_learning_fields_minimal(self.signals))
        issues.extend(_validate_signal_seat_fields_minimal(self.signals))
        issues.extend(_validate_signal_seat_action_mode_minimal(self.signals))
        issues.extend(_validate_rl_signal_contract_minimal(self.signals))
        issues.extend(_validate_order_seat_fields_minimal(self.trading_plan))

        issues.extend(_validate_rebalance_scheduler_minimal(self.diagnostics))
        issues.extend(_validate_seat_ownership_summary_minimal(self.diagnostics))
        issues.extend(_validate_team_account_exposure_minimal(self.diagnostics))
        issues.extend(_validate_team_seat_budget_minimal(self.diagnostics))
        issues.extend(_validate_learned_fields_team_summary_minimal(self.diagnostics))
        issues.extend(_validate_phase25_verify_summary_minimal(self.diagnostics))
        issues.extend(_validate_plan_input_seat_state_snapshot_minimal(self.plan_inputs))
        return issues


__all__ = ["TradingPlanArtifact"]

