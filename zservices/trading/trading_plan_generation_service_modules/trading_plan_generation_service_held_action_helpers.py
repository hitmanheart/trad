# 文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py
# 文件名：trading_plan_generation_service_held_action_helpers.py
# 文件职责：承接 trading_plan_generation_service_generate 中 held-add 研究实验的只读辅助逻辑，供主生成流程复用。

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, cast

from zservices.trading.trading_plan_generation_shared import (
    AttachContractValidation,
    JsonDict,
    build_plan_metadata,
)

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_shared import _CostModelConfigLike

JsonRows = list[JsonDict]
SignalsBySymbol = dict[str, JsonDict]
__all__ = [
    'build_held_add_experiment_compare_preview',
    'resolve_held_add_experiment_context',
    'should_build_held_add_experiment',
    'build_held_add_experiment_plan_inputs',
    'build_held_add_experiment_diagnostics',
    'attach_held_add_experiment_runtime_diagnostics',
    'build_held_add_experiment_full_plan',
]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def build_held_add_experiment_compare_preview(
    *,
    baseline_signals_list: Sequence[Mapping[str, object]],
    experiment_signals_list: Sequence[Mapping[str, object]],
) -> JsonRows:
    baseline_signal_by_symbol = {
        str((row or {}).get("symbol") or ""): dict(row or {})
        for row in baseline_signals_list
        if isinstance(row, dict) and str((row or {}).get("symbol") or "")
    }
    experiment_signal_by_symbol = {
        str((row or {}).get("symbol") or ""): dict(row or {})
        for row in experiment_signals_list
        if isinstance(row, dict) and str((row or {}).get("symbol") or "")
    }
    compare_preview: JsonRows = []
    preview_symbols: list[str] = []
    for symbol in list(experiment_signal_by_symbol.keys()) + list(baseline_signal_by_symbol.keys()):
        if not symbol or symbol in preview_symbols:
            continue
        preview_symbols.append(symbol)
        baseline_row = baseline_signal_by_symbol.get(symbol) or {}
        experiment_row = experiment_signal_by_symbol.get(symbol) or {}
        try:
            baseline_target = float(baseline_row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            baseline_target = 0.0
        try:
            experiment_target = float(experiment_row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            experiment_target = 0.0
        baseline_mode = str(baseline_row.get("seat_action_mode") or "").strip()
        experiment_mode = str(experiment_row.get("seat_action_mode") or "").strip()
        baseline_action = str(baseline_row.get("action") or "").strip()
        experiment_action = str(experiment_row.get("action") or "").strip()
        if not baseline_action:
            if baseline_mode in {"active_buy", "limited_buy"}:
                baseline_action = "buy"
            elif baseline_mode in {"held_reduce", "held_exit"}:
                baseline_action = "sell"
            else:
                baseline_action = "hold"
        if not experiment_action:
            if experiment_mode in {"active_buy", "limited_buy"}:
                experiment_action = "buy"
            elif experiment_mode in {"held_reduce", "held_exit"}:
                experiment_action = "sell"
            else:
                experiment_action = "hold"
        compare_preview.append(
            {
                "symbol": str(symbol),
                "baseline_action": str(baseline_action),
                "experiment_action": str(experiment_action),
                "baseline_target_position": float(baseline_target),
                "experiment_target_position": float(experiment_target),
                "delta_target_position": float(experiment_target - baseline_target),
            }
        )
        if len(compare_preview) >= 5:
            break
    return compare_preview


def should_build_held_add_experiment(
    *,
    trader_type_label: str,
    experiment_flags: Mapping[str, object],
    held_add_experiment_flag: str,
) -> bool:
    return bool(
        trader_type_label
        and (
            trader_type_label == "explorer"
            or bool(experiment_flags.get(held_add_experiment_flag))
        )
    )


def resolve_held_add_experiment_context(
    *,
    plan_inputs: Mapping[str, object] | None,
    trader_type: object,
) -> JsonDict:
    tr_type_label = str(trader_type or "").strip()
    default_payload = _dict_or_empty(plan_inputs.get("default")) if isinstance(plan_inputs, dict) else {}
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    experiment_flags = _dict_or_empty(portfolio_context.get("experiment_flags"))
    held_add_experiment_flag = f"{tr_type_label}_held_add" if tr_type_label else ""
    return {
        "trader_type_label": tr_type_label,
        "experiment_flags": dict(experiment_flags),
        "held_add_experiment_flag": held_add_experiment_flag,
        "should_build": should_build_held_add_experiment(
            trader_type_label=tr_type_label,
            experiment_flags=dict(experiment_flags),
            held_add_experiment_flag=held_add_experiment_flag,
        ),
    }


def build_held_add_experiment_plan_inputs(
    *,
    canonical_plan_inputs: Mapping[str, object] | None,
    held_add_experiment_flag: str,
) -> JsonDict:
    exp_plan_inputs = dict(canonical_plan_inputs) if isinstance(canonical_plan_inputs, dict) else {}
    exp_default = dict(exp_plan_inputs.get("default") or {}) if isinstance(exp_plan_inputs.get("default"), dict) else {}
    exp_portfolio_context = (
        dict(exp_default.get("portfolio_context") or {})
        if isinstance(exp_default.get("portfolio_context"), dict)
        else {}
    )
    exp_flags = (
        dict(exp_portfolio_context.get("experiment_flags") or {})
        if isinstance(exp_portfolio_context.get("experiment_flags"), dict)
        else {}
    )
    if held_add_experiment_flag:
        exp_flags[held_add_experiment_flag] = True
    exp_portfolio_context["experiment_flags"] = exp_flags
    exp_default["portfolio_context"] = exp_portfolio_context
    exp_plan_inputs["default"] = exp_default
    return exp_plan_inputs


def build_held_add_experiment_diagnostics(
    *,
    trader_type_label: str,
    exp_trader_diag: object,
    excluded_info: object | None,
    snapshot_universe_exclusions: object | None,
    canonical_path: str | Path,
) -> JsonDict:
    diagnostics: JsonDict = {"data_manager": {"reason": "ok"}, "trader": exp_trader_diag}
    if isinstance(excluded_info, dict) and excluded_info:
        diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
    if isinstance(snapshot_universe_exclusions, dict) and snapshot_universe_exclusions:
        diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
    diagnostics["fail_fast"] = True
    diagnostics["held_add_experiment"] = {
        "enabled": True,
        "scope": f"{trader_type_label}_minimal_held_add",
        "baseline_plan_path": str(canonical_path).replace("\\", "/"),
        "purpose": "offline_eval_and_promotion_evidence_only",
        "production_execution_allowed": False,
    }
    return diagnostics


def attach_held_add_experiment_runtime_diagnostics(
    *,
    exp_plan_diagnostics: JsonDict,
    baseline_signals_list: Sequence[Mapping[str, object]],
    experiment_signals_list: Sequence[Mapping[str, object]],
    exp_exec_diag: Mapping[str, object] | None,
) -> JsonDict:
    compare_preview = build_held_add_experiment_compare_preview(
        baseline_signals_list=list(baseline_signals_list),
        experiment_signals_list=list(experiment_signals_list),
    )
    held_add_diag = _dict_or_empty(exp_plan_diagnostics.get("held_add_experiment"))
    held_add_diag["target_position_compare_preview"] = list(compare_preview)
    exp_plan_diagnostics["held_add_experiment"] = held_add_diag
    try:
        exp_plan_diagnostics["executable_orders"] = dict(exp_exec_diag or {})
    except (AttributeError, ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        pass
    return exp_plan_diagnostics


def build_held_add_experiment_full_plan(
    *,
    as_of_date: str,
    trader_type_label: str,
    cfg: object,
    generated_at: str,
    market_env_metadata: Mapping[str, object],
    stock_selection_metadata: Mapping[str, object],
    rl_runtime_metadata: Mapping[str, object],
    exp_trading_plan: JsonDict,
    exp_signals: SignalsBySymbol,
    exp_signals_list: JsonRows,
    exp_plan_diagnostics: JsonDict,
    exp_plan_inputs: JsonDict,
    governance: JsonDict | None,
    build_trader_evidence_snapshot: Callable[..., object],
    build_trade_gate_fact: Callable[..., object],
    build_signals_summary_func: Callable[..., object],
    build_plan_summary_func: Callable[..., object],
    to_jsonable_func: Callable[[object], object],
    attach_contract_validation_func: AttachContractValidation,
) -> JsonDict:
    held_add_experiment_full_plan: JsonDict = {
        "plan_metadata": build_plan_metadata(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            generator_id=(
                "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:"
                f"{trader_type_label}_held_add_experiment_v1"
            ),
            cfg=cast("_CostModelConfigLike", cfg),
            plan_type="held_add_experiment",
            generated_at=str(generated_at),
            market_env_metadata=market_env_metadata,
            stock_selection_metadata=stock_selection_metadata,
            rl_runtime_metadata=rl_runtime_metadata,
            held_add_experiment=True,
        ),
        "trading_plan": exp_trading_plan,
        "signals": exp_signals_list,
        "trader_evidence": build_trader_evidence_snapshot(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            plan_inputs=exp_plan_inputs if isinstance(exp_plan_inputs, dict) else None,
            diagnostics=exp_plan_diagnostics if isinstance(exp_plan_diagnostics, dict) else None,
            signals_list=list(exp_signals_list),
            trading_plan=exp_trading_plan if isinstance(exp_trading_plan, dict) else None,
            governance=governance if isinstance(governance, dict) else None,
        ),
        "trade_gate": build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            selected_symbols=list((exp_signals or {}).keys()),
            signals_summary=build_signals_summary_func(exp_signals),
            plan_summary=build_plan_summary_func(exp_trading_plan),
        ),
        "diagnostics": exp_plan_diagnostics,
        "plan_inputs": exp_plan_inputs,
    }
    jsonable_plan = to_jsonable_func(held_add_experiment_full_plan)
    if isinstance(jsonable_plan, dict):
        held_add_experiment_full_plan = dict(jsonable_plan)
    attach_contract_validation_func(held_add_experiment_full_plan)
    return held_add_experiment_full_plan



