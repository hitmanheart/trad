#!/usr/bin/env python3
"""
文件路径：tools/run_rl_training_from_schedule.py
文件名：run_rl_training_from_schedule.py
文件职责：
- 读取 `config/training_schedule.json`，按其中的训练配置顺序执行 trader RL 训练（facts-only）。
- 目标：减少手工复制粘贴导致的参数漂移/脑裂，并为长跑提供统一的 trace_id / 证据落盘路径。

设计约束：
- facts-only：只写 runtime_data/ 下训练产物与 runtime_data/tmp/ 下进度/回执；不改变生产交易语义。
- 不触网：只读本地 SSOT（OHLCV + 日历等）。
"""

from __future__ import annotations

# Phase 1 diagnostics (facts-only):
# - per-trader: each `runtime_data/training_runs/<run_id>/manifest.json` contains
#   `metadata.reward_decomposition_report` (computed in rl_training_runtime)
# - cross-trader: `runtime_data/tmp/rl_training_homogeneity/<batch_id>.json` and
#   `runtime_data/tmp/rl_training_homogeneity_last.json`; each manifest includes
#   `metadata.homogeneity_report` pointing back to the batch file.
import argparse
import hashlib
import json
import os
import signal
import sys
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    get_formal_rl_observation_schema_version,
    get_rl_observation_schema_lifecycle_for_trader,
)
from tools import rl_training_schedule_batch_helpers as _rl_training_schedule_batch_helpers
from tools.rl_formal_batch_runner import ResidualTrainingProcessesError, run_trader_batches
from tools.rl_training_schedule_audit_helpers import (
    _build_active_task_payload_from_parallel_event,
    _build_compare_score_weight_audit as _build_compare_score_weight_audit_audit,
    _build_curriculum_window_design_preflight,
    _build_index_daily_preflight,
    _build_selection_reuse_summary_line,
    _build_stock_selection_quality_quickcheck,
    _build_style_divergence_report as _build_style_divergence_report_audit,
    _build_training_preflight_bundle,
    _build_training_preflight_summary,
    _build_training_schedule_profile_audit as _build_training_schedule_profile_audit_audit,
    _collect_local_index_daily_coverage,
    _collect_market_env_cache_targets,
    _latest_snapshot_trade_date_ymd_from_receipts as _latest_snapshot_trade_date_ymd_from_receipts_audit,
    _normalized_trader_list,
    _parse_reuse_selection_mapping as _parse_reuse_selection_mapping_audit,
    _parse_run_id_mapping as _parse_run_id_mapping_audit,
    _resolve_regression_baseline_path,
    _schedule_requires_explicit_allow as _schedule_requires_explicit_allow_audit,
    _split_csv as _split_csv_audit,
    _ymd_to_iso as _ymd_to_iso_audit,
)
from tools.rl_training_schedule_batch_helpers import (
    _build_already_running_payload,
    _build_batch_started_active_event_detail,
    _build_parallel_execution_record,
    _build_planned_repeat_view,
    _build_regression_console_lines,
    _build_regression_finish_receipt_payload,
    _build_regression_mode_artifacts,
    _build_regression_start_receipt_payload,
    _build_regression_success_payload,
    _build_residual_training_execution_record,
    _build_selected_schedule_validation_payload,
    _extract_regression_metrics_from_result,
    _extract_regression_summary_by_trader,
    _finalize_failed_parallel_child_batch,
    _finalize_successful_training_batch,
    _fmt_pct,
    _fmt_ratio,
    _load_regression_baseline_summary,
    _mark_batch_terminal,
    _merge_parallel_child_batch_results,
    _print_json_payload,
    _publish_active_training_task_update,
    _start_training_batch_runtime,
    _write_batch_results,
    _write_finish_receipt_for_batch,
)
from zinfra.utils.process_lock import try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
from zservices.training.rl_training_runtime import (
    run_scheduled_trader_rl_training_job as run_scheduled_trader_rl_training_job_runtime,
)
from zservices.training.rl_training_runtime_data import (
    _filter_symbols_for_local_d1_features,
    _is_rl_training_prepared_cache_on_slow_filesystem,
    _load_candidate_pool,
    _load_ohlcv_df,
    _load_universe_symbols_from_local_daily_dir,
    _load_universe_symbols_from_stock_pool,
    _resolve_symbol_daily_dir,
    _restrict_symbols_to_formal_universe,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _execute_policy_raw_compare_sidecar,
    _resolve_formal_reference_current_selector_snapshot_root,
    _resolve_formal_reference_replay_trading_days,
    _resolve_formal_reference_trading_days,
    build_policy_raw_oos_recheck_request,
)
from zservices.training.rl_training_runtime_observation import (
    _resolve_observation_profile,
)
from zservices.training.rl_training_runtime_schedule import (
    build_continue_overrides_from_candidate_reports as build_continue_overrides_from_candidate_reports_runtime,
    build_repeat_candidate_report_from_training_result as build_repeat_candidate_report_from_training_result_runtime,
    build_repeat_search_reuse_diagnostics as build_repeat_search_reuse_diagnostics_runtime,
    build_repeat_search_signature as build_repeat_search_signature_runtime,
    build_repeat_selection_reuse_overrides_from_candidate_reports as build_repeat_selection_reuse_overrides_from_candidate_reports_runtime,
    build_training_repeat_plan as _build_training_repeat_plan,
    merge_best_repeat_candidate_reports as merge_best_repeat_candidate_reports_runtime,
    summarize_training_repeat_results as _summarize_training_repeat_results_runtime,
)
from zservices.training.training_activity_runtime import (
    remove_active_training_task,
    upsert_active_training_task as _upsert_active_training_task,
)

JsonDict = dict[str, Any]
NumericLike = str | int | float


def _write_cli_line(value: object) -> None:
    """Write one CLI line without using production ``print`` calls."""
    sys.stdout.write(f"{value}\n")


def _build_training_signal_interrupt_message(signum: int) -> str:
    try:
        signal_name = signal.Signals(int(signum)).name
    except (TypeError, ValueError):
        signal_name = f"signal_{int(signum)}"
    return f"received_{signal_name}"


def _install_training_signal_handlers() -> list[tuple[int, Any]]:
    def _raise_interrupt(signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt(_build_training_signal_interrupt_message(signum))

    previous: list[tuple[int, Any]] = []
    for signum in (signal.SIGINT, signal.SIGTERM):
        previous.append((int(signum), signal.getsignal(signum)))
        signal.signal(signum, _raise_interrupt)
    return previous


def _restore_training_signal_handlers(previous: list[tuple[int, Any]]) -> None:
    for signum, handler in reversed(previous):
        signal.signal(signum, handler)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_OPTIMIZATION_LANES = {"baseline", "algo_tune", "reward_candidate"}

upsert_active_training_task = _upsert_active_training_task

RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)

RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
)

RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)
_RL_TRAINING_BATCH_DIR = Path("runtime_data/tmp/rl_training_batch")
_RL_TRAINING_BATCH_LAST_PATH = Path("runtime_data/tmp/rl_training_batch_last.json")
_RL_TRAINING_HOMOGENEITY_DIR = Path("runtime_data/tmp/rl_training_homogeneity")
_RL_TRAINING_HOMOGENEITY_LAST_PATH = Path("runtime_data/tmp/rl_training_homogeneity_last.json")
_STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH = Path("runtime_data/stock_selection_quality_weekly_rollup_last.json")
_STYLE_DIVERGENCE_SUMMARY_KEYS: tuple[str, ...] = (
    "action_rates_cosine",
    "symbols_traded_jaccard",
    "fine_symbols_jaccard",
    "fine_top20_jaccard",
    "fine_top50_jaccard",
    "fine_top100_jaccard",
    "profitability_diff",
    "max_drawdown_diff",
    "turnover_cost_ratio_diff",
    "trade_win_rate_diff",
    "avg_target_position_ratio_diff",
    "stop_loss_de_risk_rate_diff",
    "stop_loss_adding_risk_rate_diff",
    "take_profit_de_risk_rate_diff",
    "take_profit_adding_risk_rate_diff",
)
_ROLE_CONTRACT_SOURCE_DOC = "docs/architecture/RL_TRAINING_GOVERNANCE.md"
_NEW_STANDARD_PRECHECK_DOC = "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck"
_ROLE_PROFIT_STYLE_CARDS: dict[str, dict[str, Any]] = {
    "stable": {
        "profit_source": "质量更稳、回撤更小、拿几天也不容易崩的中短周期稳健收益",
        "forbidden_pattern": "高频乱切、追短噪声、拿大回撤换一点表面收益",
        "holding_rhythm": "慢一点出手，拿住更稳的票，确认坏掉再收",
        "failure_pattern": "票质变坏还硬扛、为了看起来有动作频繁换手",
        "summary_line": "赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿",
    },
    "trend": {
        "profit_source": "趋势已经形成并继续延续的一段顺势收益",
        "forbidden_pattern": "逆趋势抢反弹、趋势还没坏就过早下车",
        "holding_rhythm": "趋势确认后继续拿，趋势失效就更快降风险",
        "failure_pattern": "假突破追高、盈利单拿不住、该止损时不够果断",
        "summary_line": "赚趋势延续的钱｜禁逆势抢反弹和过早卖飞｜节奏=顺势拿住失效快撤",
    },
    "opportunistic": {
        "profit_source": "高赔率、高确定性窗口里的弹性机会收益",
        "forbidden_pattern": "为了刷存在感到处轻仓乱试、收益没更好却把回撤放大",
        "holding_rhythm": "宁可少出手，也尽量挑更像样的前排机会；顺风敢拿，逆风更快收手",
        "failure_pattern": "后排回填过多、止损区继续加风险、把活跃误当有效进攻",
        "summary_line": "赚高赔率机会窗口的钱｜禁后排乱试和失控回撤｜节奏=少出手看准再打",
    },
    "explorer": {
        "profit_source": "错杀修复、结构修复、反转确认逐步成立的收益",
        "forbidden_pattern": "回到超宽池乱探索、复制 trend 去追已经走远的票",
        "holding_rhythm": "先等修复信号更清楚，再逐步参与；修复失败就尽快放弃",
        "failure_pattern": "把修复探索做成盲目抄底、在假修复里反复试错",
        "summary_line": "赚结构修复确认的钱｜禁宽撒网乱试和追远端趋势｜节奏=等修复确认再做",
    },
}

_ROLE_CONTRACT_FIELDS: dict[str, dict[str, Any]] = {
    "stable": {
        "role_contract_version": "stable_incumbent_v1",
        "role_identity": "基于历史冠军续训的稳健主线 trader",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": dict(_ROLE_PROFIT_STYLE_CARDS["stable"]),
        "role_profit_style_summary_line": str(_ROLE_PROFIT_STYLE_CARDS["stable"]["summary_line"]),
    },
    "trend": {
        "role_contract_version": "trend_continuation_v1",
        "role_identity": "追求趋势延续与持续盈利提升的主赚钱 trader",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": dict(_ROLE_PROFIT_STYLE_CARDS["trend"]),
        "role_profit_style_summary_line": str(_ROLE_PROFIT_STYLE_CARDS["trend"]["summary_line"]),
    },
    "opportunistic": {
        "role_contract_version": "controlled_offensive_v2",
        "role_identity": "优先高赔率弹性前排候选，顺风敢拿、逆风更快收手的受控进攻型 trader",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": dict(_ROLE_PROFIT_STYLE_CARDS["opportunistic"]),
        "role_profit_style_summary_line": str(_ROLE_PROFIT_STYLE_CARDS["opportunistic"]["summary_line"]),
    },
    "explorer": {
        "role_contract_version": "explorer_repair_v1",
        "role_identity": "修复探索型 trader：优先寻找结构修复、错杀修复与反转确认，不复制 trend，也不回到宽池乱探索",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": dict(_ROLE_PROFIT_STYLE_CARDS["explorer"]),
        "role_profit_style_summary_line": str(_ROLE_PROFIT_STYLE_CARDS["explorer"]["summary_line"]),
    },
}

_ROLE_OBSERVATION_FIT_RULES: dict[str, dict[str, Any]] = {
    "stable": {
        "status": "fit",
        "positioning": "稳健质量持有腿",
        "supported_edges": [
            "价量节奏",
            "market_env 市场状态（人话：当前大盘冷热与风格环境）",
            "sector 板块相对强弱",
            "stock_behavior 股性约束（人话：票平时波动和换手习性）",
        ],
        "missing_edges": [],
        "next_step": "当前更应优先修 reward 与执行约束，不应先把锅推给 observation 缺口。",
        "summary_line": "当前输入已覆盖稳健质量持有腿的主要维度；更大的短板不在 observation。",
    },
    "trend": {
        "status": "fit",
        "positioning": "趋势延续腿",
        "supported_edges": [
            "价量趋势延续",
            "板块共振",
            "market_env 趋势阶段",
            "stock_behavior 趋势惯性",
        ],
        "missing_edges": [],
        "next_step": "当前更应先看止损去风险是否足够果断，而不是先换 observation。",
        "summary_line": "当前输入已基本覆盖趋势延续腿；近期更应先修止损果断性而不是 observation。",
    },
    "opportunistic": {
        "status": "fit_with_limits",
        "positioning": "受控进攻型价格/量能机会腿",
        "supported_edges": [
            "短中期价量弹性",
            "板块热度切换",
            "market_env 风险开关",
            "stock_behavior 活跃度/波动偏好",
        ],
        "missing_edges": [
            "成熟催化/事件语义",
            "公告驱动机会强弱",
            "跨日事件持续性",
        ],
        "next_step": "在未补事件/催化特征前，只能把它定义成受控进攻型价格/量能机会腿，不宜宣称已覆盖成熟事件驱动机会腿。",
        "summary_line": "当前输入更适合受控进攻型价格/量能机会腿；仍缺成熟催化/事件语义，不宜宣称已覆盖成熟事件驱动。",
    },
    "explorer": {
        "status": "fit_with_limits",
        "positioning": "结构修复确认腿",
        "supported_edges": [
            "超跌后价量修复",
            "板块内部轮动修复",
            "market_env 风险恢复",
            "stock_behavior 修复节奏",
        ],
        "missing_edges": [
            "更强的基本面错杀语义",
            "事件后修复催化确认",
        ],
        "next_step": "当前先守住结构修复/反转确认腿定位；若后续要做更强错杀修复腿，再单列 observation_candidate。",
        "summary_line": "当前输入可支撑结构修复确认腿；若要更强错杀修复语义，后续仍需 observation 候选。",
    },
}



class _RunOneBatchFn(Protocol):
    def __call__(self, *, mode: str, bid: str) -> dict[str, Any]: ...

def _build_trader_lock_paths(traders: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tt in _normalized_trader_list(traders):
        out[str(tt)] = f"runtime_data/tmp/locks/rl_training_batch__{tt}.lock"
    return out


def _acquire_trader_locks(*, traders: list[str]) -> tuple[list[Any], dict[str, str], str | None]:
    acquired: list[Any] = []
    lock_paths = _build_trader_lock_paths(traders)
    busy_trader: str | None = None
    try:
        for tt in sorted(lock_paths):
            path = str(lock_paths.get(tt) or "").strip()
            if not path:
                continue
            lock = try_acquire_process_lock(path=path)
            if lock is None:
                busy_trader = str(tt)
                break
            acquired.append(lock)
        if busy_trader:
            for lock in reversed(acquired):
                try:
                    lock.release()
                except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
                    pass
            return [], lock_paths, busy_trader
        return acquired, lock_paths, None
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        for lock in reversed(acquired):
            try:
                lock.release()
            except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
                pass
        raise


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _resolve_repo_path(path_text: str) -> Path:
    text = str(path_text or "").strip()
    if text.startswith("/app/"):
        text = text[len("/app/") :]
    path = Path(text)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _as_app_repo_path(path: Path) -> str:
    try:
        relative = path.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return ""
    return f"/app/{relative.as_posix()}"


_FROZEN_OPTUNA_EFFECTIVE_CONFIG_KEYS = (
    "optimization_lane",
    "optimization_pack_id",
    "env_family",
    "action_space_family",
    "action_space_projection_mode",
    "buy_execution_projection_mode",
    "active_symbol_permutation_policy",
    "training_symbol_holdout_scope",
    "policy_arch",
    "training_mode",
    "observation_schema_version",
    "observation_profile",
    "seat_symbol_count",
    "seat_target_position_buckets",
    "disable_dynamic_risk_scaling",
    "enable_fundamental",
    "enable_sector_features",
    "enable_sector_weak_moneyflow_features",
    "enable_sector_raw_facts",
    "enable_cyq_features",
    "enable_market_env_features",
    "enable_market_env_probe_features",
    "enable_market_env_raw_facts",
    "enable_market_env_raw_breadth",
    "enable_market_env_global_once",
    "enable_stock_behavior_features",
    "enable_distribution_risk_candidate_features",
    "window_days",
    "window_size",
    "min_rows_required",
    "reward_mode",
    "turnover_penalty_coef",
    "invalid_action_penalty",
    "preferred_holding_count_min",
    "preferred_holding_count_max",
    "holding_count_penalty_coef",
    "risk_pressure_reward_scale",
    "risk_pressure_semantics",
    "state_standardization_mode",
    "stage1_timesteps",
    "stage2_timesteps",
    "continue_stage1_scale",
    "continue_stage2_scale",
    "continue_lr_scale",
    "recent_adaptation_window_days",
    "current_market_window_days",
    "max_broad_symbols",
    "max_fine_symbols",
    "fine_selection_priority_mode",
    "fine_selection_priority_ratio",
    "fine_selection_min_ordered_count",
    "fine_selection_backfill_shuffle",
    "formal_repeat_runs",
    "formal_repeat_selection_mode",
    "repeat_seed_stride",
    "compare_score_weights",
    "min_improvement_threshold",
    "max_drawdown_degrade_tolerance",
    "turnover_cost_degrade_tolerance",
    "eval_episodes",
    "initial_balance",
)


def _build_frozen_optuna_effective_config(
    *,
    best_trial: JsonDict,
) -> tuple[JsonDict | None, JsonDict | None]:
    """Read the research winner's runtime-effective configuration for formal reproduction."""
    manifest_text = str(best_trial.get("training_manifest_path") or "").strip()
    if not manifest_text:
        return None, {"status": "blocked", "reason": "frozen_optuna_source_manifest_missing"}
    try:
        manifest_path = _resolve_repo_path(manifest_text)
        manifest = _read_json(manifest_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_manifest_unreadable",
            "detail": str(exc),
        }
    source_meta = _as_dict(manifest.get("metadata"))
    if not source_meta:
        return None, {"status": "blocked", "reason": "frozen_optuna_source_manifest_metadata_missing"}
    effective_config = {
        key: source_meta[key]
        for key in _FROZEN_OPTUNA_EFFECTIVE_CONFIG_KEYS
        if key in source_meta
    }
    algo_overrides = _as_dict(source_meta.get("algo_overrides_effective")) or _as_dict(
        source_meta.get("algo_overrides")
    )
    if algo_overrides:
        effective_config["algo_overrides"] = dict(algo_overrides)
    required = (
        "optimization_lane",
        "stage1_timesteps",
        "stage2_timesteps",
        "observation_schema_version",
        "initial_balance",
    )
    missing = [key for key in required if key not in effective_config]
    if missing:
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_manifest_effective_config_incomplete",
            "missing_keys": missing,
        }
    try:
        source_initial_balance = float(effective_config["initial_balance"])
    except (TypeError, ValueError, OverflowError):
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_initial_balance_invalid",
        }
    if abs(source_initial_balance - float(POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL)) > 1e-6:
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_initial_balance_contract_mismatch",
            "source_initial_balance": float(source_initial_balance),
            "expected_initial_balance": float(POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL),
        }
    source_candidate_binding = _as_dict(source_meta.get("formal_candidate_snapshot_binding"))
    selector_snapshot_root = str(source_candidate_binding.get("source_snapshot_root") or "").strip()
    if not selector_snapshot_root:
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_selector_snapshot_root_missing",
        }
    selector_snapshot_root_path = _resolve_repo_path(selector_snapshot_root)
    if not selector_snapshot_root_path.is_dir():
        return None, {
            "status": "blocked",
            "reason": "frozen_optuna_source_selector_snapshot_root_unavailable",
            "selector_snapshot_root": selector_snapshot_root,
        }
    selector_snapshot_root_text = _as_app_repo_path(selector_snapshot_root_path)
    if not selector_snapshot_root_text:
        return None, {"status": "blocked", "reason": "frozen_optuna_source_selector_snapshot_root_outside_repo"}
    source_path = _as_app_repo_path(manifest_path)
    if not source_path:
        return None, {"status": "blocked", "reason": "frozen_optuna_source_manifest_outside_repo"}
    return {
        "source_manifest_path": source_path,
        "source_manifest_sha256": _sha256_file(manifest_path),
        "selector_snapshot_root": selector_snapshot_root_text,
        "effective_config": effective_config,
    }, None


def _build_frozen_optuna_handoff_block(
    *,
    args: argparse.Namespace,
    sched: JsonDict,
    traders: list[str],
) -> JsonDict | None:
    """Apply one verified Optuna winner to the existing formal schedule in memory."""
    summary_arg = str(getattr(args, "frozen_optuna_summary_path", "") or "").strip()
    if not summary_arg:
        return None
    if str(args.mode or "").strip().lower() != "formal":
        return {
            "status": "blocked",
            "reason": "frozen_optuna_handoff_requires_formal_mode",
        }
    try:
        summary_path = _resolve_repo_path(summary_arg)
        summary = _read_json(summary_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_summary_unreadable",
            "detail": str(exc),
        }
    trader_type = str(summary.get("trader_type") or "").strip().lower()
    as_of_date = str(summary.get("as_of_date") or "").strip()
    if str(summary.get("status") or "").strip().lower() != "completed":
        return {"status": "blocked", "reason": "frozen_optuna_summary_not_completed"}
    if len(traders) != 1 or traders[0] != trader_type:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_summary_requires_exactly_its_single_trader",
            "summary_trader_type": trader_type,
            "requested_traders": list(traders),
        }
    requested_as_of_date = str(args.as_of_date or "").strip()
    if requested_as_of_date and requested_as_of_date != as_of_date:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_summary_as_of_date_mismatch",
            "summary_as_of_date": as_of_date,
            "requested_as_of_date": requested_as_of_date,
        }
    if not as_of_date:
        return {"status": "blocked", "reason": "frozen_optuna_summary_as_of_date_missing"}

    best_trial = _as_dict(summary.get("best_trial"))
    if not best_trial or not bool(best_trial.get("quality_gate_passed")) or not bool(best_trial.get("evidence_gate_passed")):
        return {"status": "blocked", "reason": "frozen_optuna_best_trial_not_quality_and_evidence_ready"}
    frozen_config, frozen_config_block = _build_frozen_optuna_effective_config(best_trial=best_trial)
    if frozen_config_block is not None:
        return frozen_config_block
    if frozen_config is None:
        return {"status": "blocked", "reason": "frozen_optuna_source_manifest_effective_config_missing"}
    selection_artifact_path = _resolve_repo_path(str(best_trial.get("selection_artifact_path") or ""))
    candidate_snapshot_path = _resolve_repo_path(str(summary.get("candidate_file") or ""))
    if not selection_artifact_path.is_file() or not candidate_snapshot_path.is_file():
        return {
            "status": "blocked",
            "reason": "frozen_optuna_selection_input_missing",
            "selection_artifact_exists": selection_artifact_path.is_file(),
            "candidate_snapshot_exists": candidate_snapshot_path.is_file(),
        }
    try:
        selection_artifact = _read_json(selection_artifact_path)
        candidate_snapshot = _read_json(candidate_snapshot_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_selection_input_unreadable",
            "detail": str(exc),
        }
    snapshot_request = _as_dict(candidate_snapshot.get("request"))
    selection_by_trader = _as_dict(candidate_snapshot.get("stock_selection_by_trader"))
    selector_version_id = str(
        candidate_snapshot.get("stock_selector_version_id") or snapshot_request.get("stock_selector_version_id") or ""
    ).strip()
    selector_snapshot = bool(selection_by_trader)
    candidate_as_of_date = str(
        candidate_snapshot.get("as_of_date")
        if selector_snapshot
        else candidate_snapshot.get("base_trade_date") or snapshot_request.get("as_of_date") or ""
    ).strip()
    if selector_snapshot:
        selected = _as_dict(selection_by_trader.get(trader_type))
        candidate_symbols = [
            str(value).strip()
            for value in list(selected.get("selected_symbols") or [])
            if str(value).strip()
        ]
    else:
        candidate_by_trader = _as_dict(candidate_snapshot.get("candidate_symbols_by_trader"))
        candidate_symbols = [str(value).strip() for value in list(candidate_by_trader.get(trader_type) or []) if str(value).strip()]
    broad_symbols = [str(value).strip() for value in list(selection_artifact.get("broad_symbols") or []) if str(value).strip()]
    fine_symbols = [str(value).strip() for value in list(selection_artifact.get("fine_symbols") or []) if str(value).strip()]
    candidate_pool_matches = (
        broad_symbols == candidate_symbols and fine_symbols == candidate_symbols
        if selector_snapshot
        else (
            candidate_symbols[: len(broad_symbols)] == broad_symbols
            and candidate_symbols[: len(fine_symbols)] == fine_symbols
        )
    )
    if (
        str(selection_artifact.get("trader_type") or "").strip().lower() != trader_type
        or not selector_version_id
        or candidate_as_of_date != as_of_date
        or not candidate_symbols
        or not broad_symbols
        or not fine_symbols
        or not candidate_pool_matches
    ):
        return {
            "status": "blocked",
            "reason": "frozen_optuna_candidate_pool_identity_mismatch",
            "summary_as_of_date": as_of_date,
            "candidate_as_of_date": candidate_as_of_date,
            "selector_version_id": selector_version_id,
        }
    allowed_keys = {str(key) for key in list(summary.get("allowed_keys") or []) if str(key).strip()}
    schedule_overrides = _as_dict(best_trial.get("schedule_overrides_effective")) or _as_dict(summary.get("best_schedule_overrides"))
    algo_overrides = _as_dict(best_trial.get("algo_overrides_effective")) or _as_dict(summary.get("best_algo_overrides"))
    unexpected_keys = sorted(key for key in schedule_overrides if key not in allowed_keys)
    if unexpected_keys:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_schedule_override_key_not_allowed",
            "unexpected_keys": unexpected_keys,
        }
    baseline_as_of_date = str(summary.get("compare_baseline_as_of_date") or "").strip()
    baseline_manifest_path = str(summary.get("compare_baseline_manifest_path") or "").strip()
    if baseline_as_of_date != as_of_date or not baseline_manifest_path:
        return {
            "status": "blocked",
            "reason": "frozen_optuna_incumbent_baseline_identity_mismatch",
            "summary_as_of_date": as_of_date,
            "baseline_as_of_date": baseline_as_of_date,
        }

    explicit_snapshot = str(getattr(args, "formal_candidate_snapshot_path", "") or "").strip()
    explicit_selector = str(getattr(args, "formal_candidate_selector_version_id", "") or "").strip()
    candidate_snapshot_text = _as_app_repo_path(candidate_snapshot_path)
    selection_artifact_text = _as_app_repo_path(selection_artifact_path)
    summary_path_text = _as_app_repo_path(summary_path)
    if not candidate_snapshot_text or not selection_artifact_text or not summary_path_text:
        return {"status": "blocked", "reason": "frozen_optuna_input_outside_repo"}
    if explicit_snapshot and _resolve_repo_path(explicit_snapshot) != candidate_snapshot_path:
        return {"status": "blocked", "reason": "frozen_optuna_explicit_candidate_snapshot_mismatch"}
    if explicit_selector and explicit_selector != selector_version_id:
        return {"status": "blocked", "reason": "frozen_optuna_explicit_selector_version_mismatch"}
    args.as_of_date = as_of_date
    args.formal_candidate_snapshot_path = candidate_snapshot_text
    args.formal_candidate_selector_version_id = selector_version_id
    args.formal_reference_selector_snapshot_root = str(frozen_config["selector_snapshot_root"])

    node = _as_dict(sched.get(trader_type))
    if not node:
        return {"status": "blocked", "reason": "frozen_optuna_trader_schedule_missing"}
    node.update(_as_dict(frozen_config.get("effective_config")))
    node.update(schedule_overrides)
    if algo_overrides:
        node["algo_overrides"] = dict(algo_overrides)
    node["selection_artifact_path"] = selection_artifact_text
    node["selection_reuse_required"] = True
    node["disable_incumbent_continue"] = True
    node["request_source"] = "tool.run_rl_training_from_schedule.frozen_optuna_handoff"
    node["request_purpose"] = "formal_challenger"
    node["training_release_lane"] = "formal_challenger"
    node["compare_baseline_manifest_path"] = baseline_manifest_path
    node["compare_baseline_as_of_date"] = baseline_as_of_date
    node["compare_baseline_source"] = str(summary.get("compare_baseline_source") or "frozen_optuna_summary")
    node["frozen_optuna_handoff"] = {
        "schema_version": "frozen_optuna_formal_handoff_v1",
        "summary_path": summary_path_text,
        "study_id": str(summary.get("study_id") or ""),
        "trial_number": int(best_trial.get("trial_number") or 0),
        "source_training_run_id": str(best_trial.get("training_run_id") or ""),
        "source_training_manifest_path": str(frozen_config["source_manifest_path"]),
        "source_training_manifest_sha256": str(frozen_config["source_manifest_sha256"]),
        "selector_snapshot_root": str(frozen_config["selector_snapshot_root"]),
        "effective_config_keys": sorted(_as_dict(frozen_config.get("effective_config"))),
        "configuration_lock": True,
        "as_of_date": as_of_date,
        "selector_version_id": selector_version_id,
        "candidate_snapshot_path": candidate_snapshot_text,
        "candidate_snapshot_sha256": _sha256_file(candidate_snapshot_path),
        "selection_artifact_path": node["selection_artifact_path"],
        "selection_artifact_sha256": _sha256_file(selection_artifact_path),
        "candidate_symbol_count": len(candidate_symbols),
        "candidate_snapshot_kind": (
            "formal_selector_snapshot_selected_symbols_v1"
            if selector_snapshot
            else "candidate_symbols_snapshot_v1"
        ),
        "broad_symbol_count": len(broad_symbols),
        "fine_symbol_count": len(fine_symbols),
        "schedule_override_keys": sorted(schedule_overrides),
        "same_pool_required": True,
    }
    sched[trader_type] = node
    schedule_meta = _as_dict(sched.get("__schedule_meta__"))
    schedule_meta["frozen_optuna_formal_handoff"] = dict(node["frozen_optuna_handoff"])
    sched["__schedule_meta__"] = schedule_meta
    return None


def _numeric_or_none(value: object) -> NumericLike | None:
    return value if isinstance(value, (str, int, float)) else None


def _safe_float(v: object) -> float | None:
    value = _numeric_or_none(v)
    if value is None:
        return None
    try:
        return float(value)
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


def _resolve_compare_baseline_manifest_metadata_from_run_id(run_id: str) -> tuple[str, str]:
    run_id_text = str(run_id or "").strip()
    if not run_id_text:
        return "", ""
    manifest_path = Path("runtime_data") / "training_runs" / run_id_text / "manifest.json"
    if not manifest_path.exists():
        optuna_root = Path("runtime_data") / "research" / "optuna"
        matches = (
            sorted(optuna_root.glob(f"*/t*/training_runs/{run_id_text}/manifest.json"))
            if optuna_root.exists()
            else []
        )
        if len(matches) > 1:
            return "", ""
        manifest_path = matches[0] if matches else manifest_path
    if not manifest_path.exists():
        return "", ""
    try:
        manifest = _read_json(manifest_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return "", ""
    as_of_date = str(manifest.get("as_of_date") or "").strip()
    return f"/app/{manifest_path.as_posix()}", as_of_date


def _build_compare_baseline_current_window_preflight(
    *,
    compare_baseline_map: dict[str, str],
    sched: dict[str, Any],
    traders: list[str],
    as_of_date: str,
    diagnostic_only: bool,
) -> dict[str, Any] | None:
    if bool(diagnostic_only):
        return None
    current_as_of_date = str(as_of_date or "").strip()
    if not current_as_of_date:
        return None
    missing_identity: list[dict[str, str]] = []
    for trader in list(traders or []):
        trader_cfg = sched.get(str(trader)) if isinstance(sched.get(str(trader)), dict) else {}
        if str((trader_cfg or {}).get("compare_baseline_source") or "").strip().lower() == "registry":
            continue
        run_id = str((compare_baseline_map or {}).get(str(trader)) or "").strip()
        if not run_id:
            continue
        manifest_path, baseline_as_of_date = _resolve_compare_baseline_manifest_metadata_from_run_id(run_id)
        if not manifest_path or not baseline_as_of_date:
            missing_identity.append(
                {
                    "trader_type": str(trader),
                    "compare_baseline_run_id": str(run_id),
                    "compare_baseline_manifest_path": str(manifest_path or ""),
                    "compare_baseline_as_of_date": str(baseline_as_of_date or ""),
                    "current_as_of_date": str(current_as_of_date),
                }
            )
            continue
    if missing_identity:
        return {
            "status": "blocked",
            "reason": "compare_baseline_identity_missing_preflight",
            "current_as_of_date": str(current_as_of_date),
            "missing": missing_identity,
            "note": (
                "显式 compare baseline 必须能解析出 manifest 与 as_of_date；"
                "否则不允许继续沿用该 baseline 进入当前窗口训练。"
            ),
        }
    # A baseline artifact may have been trained on an earlier date.  The formal
    # sidecar replays it on the challenger's current frozen window and overwrites
    # compare_baseline_as_of_date with that replay date before registry gating.
    # Rejecting it here would incorrectly prevent valid current-window evidence.
    return None


def _resolve_registry_compare_baseline_manifest_metadata_for_trader(
    trader_type: str,
) -> tuple[str, str, str]:
    registry_path = Path("runtime_data/trader_rl_incumbent_registry.json")
    if not registry_path.exists():
        return "", "", ""
    try:
        registry = _read_json(registry_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return "", "", ""
    incumbents = _as_dict(registry.get("incumbents"))
    node = _as_dict(incumbents.get(str(trader_type)))
    manifest_path_text = str(node.get("manifest_path") or "").strip()
    as_of_date = str(node.get("as_of_date") or "").strip()
    run_id = ""
    if manifest_path_text:
        try:
            run_id = Path(manifest_path_text).parent.name
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
            run_id = ""
    if not manifest_path_text and run_id:
        manifest_path_text = f"/app/runtime_data/training_runs/{run_id}/manifest.json"
    return run_id, manifest_path_text, as_of_date


def _build_registry_compare_baseline_window_advisory(
    *,
    compare_baseline_map: dict[str, str],
    traders: list[str],
    as_of_date: str,
    diagnostic_only: bool,
) -> dict[str, Any] | None:
    if bool(diagnostic_only):
        return None
    current_as_of_date = str(as_of_date or "").strip()
    if not current_as_of_date:
        return None
    stale_traders: list[dict[str, str]] = []
    missing_identity: list[dict[str, str]] = []
    for trader in list(traders or []):
        trader_text = str(trader or "").strip()
        if not trader_text or trader_text in (compare_baseline_map or {}):
            continue
        run_id, manifest_path, baseline_as_of_date = _resolve_registry_compare_baseline_manifest_metadata_for_trader(
            trader_text
        )
        if not run_id and not manifest_path and not baseline_as_of_date:
            continue
        if not manifest_path or not baseline_as_of_date:
            missing_identity.append(
                {
                    "trader_type": trader_text,
                    "compare_baseline_run_id": str(run_id),
                    "compare_baseline_manifest_path": str(manifest_path),
                    "compare_baseline_as_of_date": str(baseline_as_of_date),
                    "current_as_of_date": str(current_as_of_date),
                }
            )
            continue
        if str(baseline_as_of_date) == str(current_as_of_date):
            continue
        stale_traders.append(
            {
                "trader_type": trader_text,
                "compare_baseline_run_id": str(run_id),
                "compare_baseline_manifest_path": str(manifest_path),
                "compare_baseline_as_of_date": str(baseline_as_of_date),
                "current_as_of_date": str(current_as_of_date),
            }
        )
    if missing_identity:
        return {
            "status": "warning",
            "reason": "implicit_registry_compare_baseline_identity_missing",
            "traders": missing_identity,
            "summary_line": (
                "当前未显式指定 compare baseline，部分 trader 将回退到 registry incumbent；"
                "但该 baseline 缺少可读 manifest/as_of_date 身份，不能把训练侧 compare 读成当前 25d formal-current 公平结论。"
            ),
        }
    if stale_traders:
        return {
            "status": "warning",
            "reason": "implicit_registry_compare_baseline_as_of_date_mismatch",
            "traders": stale_traders,
            "summary_line": (
                "当前未显式指定 compare baseline，部分 trader 将沿用旧 registry incumbent 作为训练侧对照；"
                "其 as_of_date 与当前训练窗口不同日，只能当训练内诊断 baseline，不得读成当前 25d formal-current 公平基线。"
            ),
        }
    return None


from tools import rl_training_schedule_audit_helpers as _rl_training_schedule_audit_helpers

_rl_training_schedule_audit_helpers.configure_main_module(sys.modules[__name__])
_apply_style_divergence_manifest_metadata = _rl_training_schedule_audit_helpers._apply_style_divergence_manifest_metadata
_build_behavior_profile_from_style_metrics = _rl_training_schedule_audit_helpers._build_behavior_profile_from_style_metrics
_build_behavior_profile_summary_line = _rl_training_schedule_audit_helpers._build_behavior_profile_summary_line
_apply_plan_input_consistency_refresh_outcome = (
    _rl_training_schedule_audit_helpers._apply_plan_input_consistency_refresh_outcome
)
_build_backfill_refresh_diag = _rl_training_schedule_audit_helpers._build_backfill_refresh_diag
_build_prewarm_symbol_plan = _rl_training_schedule_audit_helpers._build_prewarm_symbol_plan
_build_prewarm_trader_symbol_inputs = _rl_training_schedule_audit_helpers._build_prewarm_trader_symbol_inputs
_build_prewarm_trader_result = _rl_training_schedule_audit_helpers._build_prewarm_trader_result
_build_plan_input_consistency_diag_base = _rl_training_schedule_audit_helpers._build_plan_input_consistency_diag_base
_build_plan_input_consistency_missing_window_payload = (
    _rl_training_schedule_audit_helpers._build_plan_input_consistency_missing_window_payload
)
_validate_selected_schedule_entries_for_mode = (
    _rl_training_schedule_audit_helpers._validate_selected_schedule_entries_for_mode
)
_count_loaded_vs_missing_symbols = _rl_training_schedule_audit_helpers._count_loaded_vs_missing_symbols
_dedupe_keep_order = _rl_training_schedule_audit_helpers._dedupe_keep_order
_ensure_latest_trading_plan_input_consistency = (
    _rl_training_schedule_audit_helpers._ensure_latest_trading_plan_input_consistency
)
_load_plan_inputs_for_refresh = _rl_training_schedule_audit_helpers._load_plan_inputs_for_refresh
_normalize_refresh_trader_order = _rl_training_schedule_audit_helpers._normalize_refresh_trader_order
_refresh_training_plan_inputs_for_window_end = (
    _rl_training_schedule_audit_helpers._refresh_training_plan_inputs_for_window_end
)
_role_contract_fields_for_trader = _rl_training_schedule_audit_helpers._role_contract_fields_for_trader
_sample_symbols_for_prewarm = _rl_training_schedule_audit_helpers._sample_symbols_for_prewarm
_training_plan_path_for = _rl_training_schedule_audit_helpers._training_plan_path_for
def _diff_num(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    try:
        return float(a) - float(b)
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


def _formal_candidate_history_snapshot_path(*, as_of_date: str) -> Path:
    normalized = str(as_of_date or "").strip()
    return Path("runtime_data") / "candidate_history" / f"{normalized}_candidate_symbols_by_trader.json"


def _build_trader_plan_context(
    *,
    trader_type: str,
    cfg: dict[str, Any],
    args: argparse.Namespace,
    mode: str,
    batch_id: str,
    as_of_date: str,
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
    schedule_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    meta: dict[str, Any] = dict(cfg)
    schedule_authority = dict(schedule_meta or {})
    diagnostic_schedule = bool(schedule_authority.get("diagnostic_only"))
    research_schedule = bool(schedule_authority.get("research_only"))
    smoke_schedule = str(mode).strip().lower() == "smoke"
    if diagnostic_schedule or research_schedule or smoke_schedule:
        meta["diagnostic_only"] = bool(diagnostic_schedule)
        meta["research_only"] = True
        meta["training_release_lane"] = "research_only"
        meta["registry_write_enabled"] = False
        meta["disable_incumbent_continue"] = True
        meta["research_runtime_scope"] = "batch_isolated"
        meta["runtime_dir"] = str(
            (
                Path("runtime_data")
                / "research"
                / "rl_training_batches"
                / str(batch_id)
                / str(trader_type)
            ).as_posix()
        )
    meta.setdefault("trace_id", f"manual_rl_batch_{batch_id}")
    meta["device"] = str(args.device)
    meta["as_of_date"] = str(as_of_date)
    meta.setdefault("seed", int(args.seed))
    meta["mode"] = str(mode)
    meta["schedule_mode"] = str(mode)
    explicit_candidate_snapshot_path = str(
        getattr(args, "formal_candidate_snapshot_path", "") or ""
    ).strip()
    explicit_candidate_selector_version_id = str(
        getattr(args, "formal_candidate_selector_version_id", "") or ""
    ).strip()
    explicit_candidate_snapshot_root = str(
        getattr(args, "formal_reference_selector_snapshot_root", "") or ""
    ).strip()
    if bool(explicit_candidate_snapshot_path) != bool(explicit_candidate_selector_version_id):
        raise ValueError(
            "formal_candidate_snapshot_path_and_selector_version_must_be_provided_together"
        )
    if explicit_candidate_snapshot_root and not explicit_candidate_selector_version_id:
        raise ValueError("formal_reference_selector_snapshot_root_requires_selector_version")
    if str(mode) == "formal" or explicit_candidate_snapshot_path:
        candidate_snapshot_path = (
            Path(explicit_candidate_snapshot_path)
            if explicit_candidate_snapshot_path
            else _formal_candidate_history_snapshot_path(as_of_date=str(as_of_date))
        )
        # Canonical formal candidate history already carries selector lineage
        # in request.stock_selector_version_id. Reuse that fact for the
        # formal binding instead of leaving expected selector empty unless
        # the caller repeats it on the CLI.
        resolved_candidate_selector_version_id = explicit_candidate_selector_version_id
        if not resolved_candidate_selector_version_id and candidate_snapshot_path.is_file():
            try:
                candidate_snapshot = _read_json(candidate_snapshot_path)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                candidate_snapshot = {}
            snapshot_request = _as_dict(candidate_snapshot.get("request"))
            resolved_candidate_selector_version_id = str(
                candidate_snapshot.get("stock_selector_version_id")
                or snapshot_request.get("stock_selector_version_id")
                or ""
            ).strip()
        meta["candidate_snapshot_path"] = str(candidate_snapshot_path.as_posix())
        # Repeat identity must carry the candidate snapshot date into every
        # formal seed. Runtime selection also records it, but the promotion
        # gate evaluates the repeat metadata before using selection output.
        meta["candidate_snapshot_as_of_date"] = str(as_of_date)
        meta["formal_candidate_snapshot_binding"] = {
            "status": "required",
            "source": (
                "explicit_readonly_current_selector_snapshot"
                if explicit_candidate_snapshot_path
                else "candidate_history_canonical_by_as_of_date"
            ),
            "candidate_snapshot_path": str(candidate_snapshot_path.as_posix()),
            "expected_as_of_date": str(as_of_date),
            "expected_stock_selector_version_id": resolved_candidate_selector_version_id,
        }
        if explicit_candidate_snapshot_root:
            meta["formal_candidate_snapshot_binding"]["source_snapshot_root"] = (
                explicit_candidate_snapshot_root
            )
        if resolved_candidate_selector_version_id:
            meta["expected_candidate_stock_selector_version_id"] = (
                resolved_candidate_selector_version_id
            )
        if explicit_candidate_snapshot_path and candidate_snapshot_path.is_file():
            try:
                candidate_snapshot = _read_json(candidate_snapshot_path)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                candidate_snapshot = {}
            selected_by_trader = _as_dict(candidate_snapshot.get("stock_selection_by_trader"))
            selected = _as_dict(selected_by_trader.get(str(trader_type)))
            selected_symbols = selected.get("selected_symbols")
            if isinstance(selected_symbols, list) and any(str(symbol).strip() for symbol in selected_symbols):
                meta["selection_reuse_summary_line"] = "选股池=冻结 current selector selected_symbols"
    elif research_schedule or smoke_schedule:
        # Research/smoke runs must be reproducible when the canonical, exact-date
        # candidate history already exists.  The isolated runtime directory is
        # intentionally empty, so leaving this path unset makes the training
        # kernel look only inside the batch directory and fail with the opaque
        # ``candidate_pool_missing_or_empty`` error.  Bind the immutable
        # same-date snapshot here without promoting it to the formal selector
        # identity contract; explicit current-selector bindings keep using the
        # stricter branch above.
        candidate_snapshot_path = _formal_candidate_history_snapshot_path(
            as_of_date=str(as_of_date)
        )
        if candidate_snapshot_path.is_file():
            meta["candidate_snapshot_path"] = str(candidate_snapshot_path.as_posix())
            meta["candidate_snapshot_as_of_date"] = str(as_of_date)
            meta["research_candidate_snapshot_binding"] = {
                "status": "ready",
                "source": "candidate_history_canonical_by_as_of_date",
                "candidate_snapshot_path": str(candidate_snapshot_path.as_posix()),
                "expected_as_of_date": str(as_of_date),
            }
        else:
            meta["research_candidate_snapshot_binding"] = {
                "status": "missing",
                "source": "candidate_history_canonical_by_as_of_date",
                "candidate_snapshot_path": str(candidate_snapshot_path.as_posix()),
                "expected_as_of_date": str(as_of_date),
            }
    if bool(getattr(args, "new_standard_precheck", False)):
        meta["new_standard_precheck"] = True
        meta["new_standard_precheck_summary_line"] = (
            "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论"
        )
        meta["new_standard_precheck_source"] = _NEW_STANDARD_PRECHECK_DOC
    observation_schema_arg = str(args.observation_schema_version or "").strip()
    observation_profile_arg = str(args.observation_profile or "").strip()
    formal_observation_schema_version = get_formal_rl_observation_schema_version(str(trader_type))
    observation_schema_version = str(
        observation_schema_arg
        or meta.get("observation_schema_version")
        or observation_profile_arg
        or formal_observation_schema_version
    ).strip() or formal_observation_schema_version
    meta["observation_schema_version"] = observation_schema_version
    meta["observation_profile"] = str(
        observation_profile_arg
        if observation_profile_arg and not observation_schema_arg
        else observation_schema_version
    )
    observation_lifecycle = get_rl_observation_schema_lifecycle_for_trader(
        observation_schema_version,
        trader_type=str(trader_type),
    )
    if not bool(observation_lifecycle.get("is_formal", False)):
        # Candidate and historical schemas may train for evidence, but never inherit
        # the formal release lane before the promotion guard has a chance to run.
        meta["training_release_lane"] = "research_only"
        meta["registry_write_enabled"] = False
        meta["disable_incumbent_continue"] = True
        meta["observation_schema_release_guard"] = "non_formal_schema_research_only"
    elif str(mode) == "formal" and not (diagnostic_schedule or research_schedule):
        meta["training_release_lane"] = "formal_challenger"
    if str(mode) == "formal" and observation_schema_version == formal_observation_schema_version:
        # The formal schema includes MarketEnv facts. A missing DI dependency must not
        # silently produce a model with a different observation signature.
        meta["formal_observation_contract_required"] = True
    research_algorithm_seed = getattr(args, "research_algorithm_seed", None)
    if research_algorithm_seed is not None:
        meta["research_algorithm_seed"] = int(research_algorithm_seed)
        meta["training_release_lane"] = "research_only"
        meta["registry_write_enabled"] = False
        meta["registry_write_disabled_reason"] = "research_algorithm_seed_isolation"
        meta["disable_incumbent_continue"] = True
        meta["formal_repeat_runs"] = 1
        meta["active_symbol_permutation_policy"] = "episode_static_v1"
        meta["research_algorithm_seed_isolation"] = True
    selection_reuse_run_id = str(meta.get("selection_reuse_run_id") or "").strip()
    if str(trader_type) in reuse_selection_map:
        selection_reuse_run_id = str(reuse_selection_map[str(trader_type)]).strip()
        meta["selection_reuse_run_id"] = selection_reuse_run_id
    selection_artifact_path = str(meta.get("selection_artifact_path") or "").strip()
    if selection_reuse_run_id:
        meta["selection_reuse_required"] = True
        meta["selection_reuse_summary_line"] = _build_selection_reuse_summary_line(run_id=selection_reuse_run_id)
    elif selection_artifact_path:
        meta["selection_reuse_required"] = True
        meta["selection_reuse_summary_line"] = f"选股池=复用 artifact={selection_artifact_path}"
    else:
        meta.setdefault("selection_reuse_required", False)
        meta.setdefault("selection_reuse_summary_line", _build_selection_reuse_summary_line(run_id=""))
    if research_algorithm_seed is not None and not bool(meta.get("selection_reuse_required")):
        raise ValueError("research_algorithm_seed_requires_existing_selection_artifact")
    if str(trader_type) in compare_baseline_map:
        compare_baseline_run_id = str(compare_baseline_map[str(trader_type)])
        meta["compare_baseline_run_id"] = compare_baseline_run_id
        if not str(meta.get("compare_baseline_manifest_path") or "").strip():
            baseline_manifest_path, baseline_as_of_date = _resolve_compare_baseline_manifest_metadata_from_run_id(
                compare_baseline_run_id
            )
            if baseline_manifest_path:
                meta["compare_baseline_manifest_path"] = baseline_manifest_path
            if baseline_as_of_date and not str(meta.get("compare_baseline_as_of_date") or "").strip():
                meta["compare_baseline_as_of_date"] = baseline_as_of_date
    request_source = str(meta.get("request_source") or "").strip().lower()
    request_purpose = str(meta.get("request_purpose") or "").strip().lower()
    if (
        request_source == "goal_current_formal_baseline_align"
        or request_purpose.endswith("_same_day_current_formal_baseline_evidence")
    ):
        meta["disable_incumbent_continue"] = True
    if bool(args.force_disable_fundamental):
        meta["enable_fundamental"] = False
        meta.setdefault("fundamental_config", {})
        meta.setdefault("fundamental_note", "forced_disable_fundamental_by_cli")

    research_action_space_family = str(getattr(args, "research_action_space_family", "") or "").strip().lower()
    if research_action_space_family:
        meta["action_space_family"] = research_action_space_family
        meta["action_space_family_source"] = "cli_research_override"
        meta["training_release_lane"] = "research_only"
        meta["registry_write_enabled"] = False
        meta["disable_incumbent_continue"] = True
    buy_execution_projection_mode = str(
        getattr(args, "buy_execution_projection_mode", "") or ""
    ).strip().lower()
    if buy_execution_projection_mode:
        if buy_execution_projection_mode != "training_cash_only_v1" and not (
            smoke_schedule or diagnostic_schedule or research_schedule
        ):
            raise ValueError(
                "buy_execution_projection_mode_requires_research_only_schedule"
            )
        meta["buy_execution_projection_mode"] = buy_execution_projection_mode
        meta["buy_execution_projection_mode_source"] = "cli_research_override"
        if buy_execution_projection_mode != "training_cash_only_v1":
            meta["training_release_lane"] = "research_only"
            meta["registry_write_enabled"] = False
            meta["disable_incumbent_continue"] = True
    research_continuous_action_mean_init = getattr(
        args,
        "research_continuous_action_mean_init",
        None,
    )
    if research_continuous_action_mean_init is not None:
        requested_mean = float(research_continuous_action_mean_init)
        if str(trader_type) != "explorer":
            raise ValueError("research_continuous_action_mean_init_explorer_only")
        if str(meta.get("action_space_family") or "") != "continuous_target_position":
            raise ValueError(
                "research_continuous_action_mean_init_requires_continuous_action"
            )
        if not 0.0 <= requested_mean <= 1.0:
            raise ValueError("research_continuous_action_mean_init_out_of_range")
        meta["research_continuous_action_mean_init"] = float(requested_mean)
        meta["training_release_lane"] = "research_only"
        meta["registry_write_enabled"] = False
        meta["disable_incumbent_continue"] = True
    research_continuous_action_log_std_init = getattr(
        args,
        "research_continuous_action_log_std_init",
        None,
    )
    if research_continuous_action_log_std_init is not None:
        if research_continuous_action_mean_init is None:
            raise ValueError("research_continuous_action_log_std_init_requires_mean")
        requested_log_std = float(research_continuous_action_log_std_init)
        if not -5.0 <= requested_log_std <= 1.0:
            raise ValueError("research_continuous_action_log_std_init_out_of_range")
        meta["research_continuous_action_log_std_init"] = float(requested_log_std)

    # Keep narrow formal confirms on the main entry while preserving the
    # schedule as the default source of truth for every unprovided setting.
    for field in ("max_broad_symbols", "max_fine_symbols"):
        requested = getattr(args, field, None)
        if requested is None:
            continue
        try:
            resolved = int(requested)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            continue
        if resolved > 0:
            meta[field] = resolved
            meta[f"{field}_source"] = "cli_explicit_override"

    if str(mode) == "smoke":
        meta["registry_write_enabled"] = False
        meta["registry_write_disabled_reason"] = "smoke_mode_no_registry_write"
        try:
            s1 = int(args.smoke_stage1_timesteps)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            s1 = 512
        try:
            s2 = int(args.smoke_stage2_timesteps)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            s2 = 256
        meta["stage1_timesteps"] = int(max(64, min(20000, s1)))
        meta["stage2_timesteps"] = int(max(64, min(20000, s2)))
        try:
            ee = int(args.smoke_eval_episodes)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            ee = 1
        meta["eval_episodes"] = int(max(1, min(50, ee)))
        if args.smoke_invalid_action_penalty is not None:
            try:
                coef = float(args.smoke_invalid_action_penalty)
            except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
                coef = None
            if coef is not None:
                coef = float(max(0.0, min(0.05, coef)))
                meta["invalid_action_penalty"] = float(coef)
                meta.setdefault("invalid_action_penalty_note", "overridden_by_cli_smoke")
        for field in ("max_broad_symbols", "max_fine_symbols"):
            if str(meta.get(f"{field}_source") or "") == "cli_explicit_override":
                continue
            meta[field] = min(int(meta.get(field, 20)), 20)
        meta["window_size"] = 20
        meta["min_rows_required"] = 30

    repeat_plan = _build_training_repeat_plan(
        trader_type=str(trader_type),
        mode=str(mode),
        base_seed=int(meta.get("seed", args.seed)),
        metadata=meta,
        repeat_group_id=f"{batch_id}:{trader_type}:{mode}",
    )
    if str(mode) == "formal" and len(repeat_plan) < 2:
        lane = str(meta.get("optimization_lane") or "").strip().lower()
        reason = (
            "reward_candidate_requires_cross_seed_confirmation"
            if lane == "reward_candidate"
            else "formal_requires_cross_seed_confirmation"
        )
        meta["registry_write_enabled"] = False
        meta["registry_write_disabled_reason"] = reason
        for repeat_item in repeat_plan:
            repeat_meta_raw = repeat_item.get("extra_metadata")
            repeat_meta = dict(repeat_meta_raw) if isinstance(repeat_meta_raw, dict) else {}
            repeat_meta["registry_write_enabled"] = False
            repeat_meta["registry_write_disabled_reason"] = reason
            repeat_item["extra_metadata"] = repeat_meta
    planned = {
        "trader_type": str(trader_type),
        "window_days": int(meta.get("window_days", 80)),
        "meta": meta,
        "repeat_plan": _build_planned_repeat_view(repeat_plan),
    }
    return meta, planned, repeat_plan


def resolve_formal_market_env_judge() -> object:
    """Resolve formal runtime dependencies from the CLI composition root."""
    from bootstrap_app_services import register_di_lifecycle_services, register_market_env_judge
    from share.interfaces import IMarketEnvJudge
    from zinfra.di.bootstrap import get_container

    container = get_container()
    register_di_lifecycle_services(container)
    if not container.has(IMarketEnvJudge):
        register_market_env_judge(container)
    market_env_judge = container.resolve(IMarketEnvJudge)
    if market_env_judge is None:
        raise RuntimeError("formal_market_env_judge_resolution_failed")
    return market_env_judge


def _build_parallel_child_command(
    *,
    args: argparse.Namespace,
    sched_path: Path,
    as_of_date: str,
    mode: str,
) -> list[str]:
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        str(mode),
        "--device",
        str(args.device),
        "--schedule-path",
        str(sched_path.as_posix()),
        "--seed",
        str(int(args.seed)),
        "--max-parallel-traders",
        "1",
        "--inner-child-run",
    ]
    if str(as_of_date or "").strip():
        command.extend(["--as-of-date", str(as_of_date).strip()])
    if str(args.trader_types or "").strip():
        command.extend(["--trader-types", str(args.trader_types).strip()])
    if str(args.reuse_selection_from_run_id or "").strip():
        command.extend(["--reuse-selection-from-run-id", str(args.reuse_selection_from_run_id).strip()])
    if str(getattr(args, "resume_formal_repeat_run_id", "") or "").strip():
        command.extend(
            [
                "--resume-formal-repeat-run-id",
                str(getattr(args, "resume_formal_repeat_run_id", "") or "").strip(),
            ]
        )
    if str(getattr(args, "resume_formal_repeat_policy_raw_result_path", "") or "").strip():
        command.extend(
            [
                "--resume-formal-repeat-policy-raw-result-path",
                str(
                    getattr(args, "resume_formal_repeat_policy_raw_result_path", "") or ""
                ).strip(),
            ]
        )
    if str(args.compare_baseline_run_id or "").strip():
        command.extend(["--compare-baseline-run-id", str(args.compare_baseline_run_id).strip()])
    if str(getattr(args, "frozen_optuna_summary_path", "") or "").strip():
        command.extend(
            [
                "--frozen-optuna-summary-path",
                str(args.frozen_optuna_summary_path).strip(),
            ]
        )
    explicit_candidate_snapshot_path = str(
        getattr(args, "formal_candidate_snapshot_path", "") or ""
    ).strip()
    explicit_candidate_selector_version_id = str(
        getattr(args, "formal_candidate_selector_version_id", "") or ""
    ).strip()
    if explicit_candidate_snapshot_path:
        command.extend(["--formal-candidate-snapshot-path", explicit_candidate_snapshot_path])
        command.extend(
            [
                "--formal-candidate-selector-version-id",
                explicit_candidate_selector_version_id,
            ]
        )
    explicit_candidate_snapshot_root = str(
        getattr(args, "formal_reference_selector_snapshot_root", "") or ""
    ).strip()
    if explicit_candidate_snapshot_root:
        command.extend(["--formal-reference-selector-snapshot-root", explicit_candidate_snapshot_root])
    if str(getattr(args, "research_action_space_family", "") or "").strip():
        command.extend(["--research-action-space-family", str(args.research_action_space_family).strip()])
    if str(getattr(args, "buy_execution_projection_mode", "") or "").strip():
        command.extend(
            [
                "--buy-execution-projection-mode",
                str(args.buy_execution_projection_mode).strip(),
            ]
        )
    research_continuous_action_mean_init = getattr(
        args,
        "research_continuous_action_mean_init",
        None,
    )
    if research_continuous_action_mean_init is not None:
        command.extend(
            [
                "--research-continuous-action-mean-init",
                str(float(research_continuous_action_mean_init)),
            ]
        )
    research_continuous_action_log_std_init = getattr(
        args,
        "research_continuous_action_log_std_init",
        None,
    )
    if research_continuous_action_log_std_init is not None:
        command.extend(
            [
                "--research-continuous-action-log-std-init",
                str(float(research_continuous_action_log_std_init)),
            ]
        )
    research_algorithm_seed = getattr(args, "research_algorithm_seed", None)
    if research_algorithm_seed is not None:
        command.extend(
            ["--research-algorithm-seed", str(int(research_algorithm_seed))]
        )
    if bool(args.force_disable_fundamental):
        command.append("--force-disable-fundamental")
    if str(args.observation_profile or "").strip():
        command.extend(["--observation-profile", str(args.observation_profile).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    for option, field in (
        ("--max-broad-symbols", "max_broad_symbols"),
        ("--max-fine-symbols", "max_fine_symbols"),
    ):
        requested = getattr(args, field, None)
        try:
            resolved = int(requested) if requested is not None else 0
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            resolved = 0
        if resolved > 0:
            command.extend([option, str(resolved)])
    command.extend(
        [
            "--smoke-eval-episodes",
            str(int(args.smoke_eval_episodes)),
            "--smoke-stage1-timesteps",
            str(int(args.smoke_stage1_timesteps)),
            "--smoke-stage2-timesteps",
            str(int(args.smoke_stage2_timesteps)),
        ]
    )
    if args.smoke_invalid_action_penalty is not None:
        command.extend(["--smoke-invalid-action-penalty", str(float(args.smoke_invalid_action_penalty))])
    if bool(getattr(args, "allow_diagnostic_schedule", False)):
        command.append("--allow-diagnostic-schedule")
    if bool(getattr(args, "new_standard_precheck", False)):
        command.append("--new-standard-precheck")
    return command


def _derive_training_job_key(*, mode: str) -> str:
    current = str(mode or "").strip().lower()
    if current == "formal":
        return "rl_formal_training"
    if current == "smoke":
        return "rl_smoke_training"
    if current == "regression":
        return "rl_regression_training"
    return "rl_training"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


_latest_snapshot_trade_date_ymd_from_receipts = _latest_snapshot_trade_date_ymd_from_receipts_audit
_parse_reuse_selection_mapping = _parse_reuse_selection_mapping_audit
_parse_run_id_mapping = _parse_run_id_mapping_audit
_schedule_requires_explicit_allow = _schedule_requires_explicit_allow_audit
_split_csv = _split_csv_audit
_ymd_to_iso = _ymd_to_iso_audit
_build_compare_score_weight_audit = _build_compare_score_weight_audit_audit
_build_training_schedule_profile_audit = _build_training_schedule_profile_audit_audit
_build_style_divergence_report = _build_style_divergence_report_audit
_summarize_training_repeat_results = _summarize_training_repeat_results_runtime
run_scheduled_trader_rl_training_job = run_scheduled_trader_rl_training_job_runtime
build_continue_overrides_from_candidate_reports = build_continue_overrides_from_candidate_reports_runtime
build_repeat_candidate_report_from_training_result = build_repeat_candidate_report_from_training_result_runtime
build_repeat_selection_reuse_overrides_from_candidate_reports = build_repeat_selection_reuse_overrides_from_candidate_reports_runtime
build_repeat_search_reuse_diagnostics = build_repeat_search_reuse_diagnostics_runtime
build_repeat_search_signature = build_repeat_search_signature_runtime
merge_best_repeat_candidate_reports = merge_best_repeat_candidate_reports_runtime
_rl_training_schedule_batch_helpers.configure_main_module(sys.modules[__name__])
_resolve_batch_input_context = _rl_training_schedule_batch_helpers._resolve_batch_input_context
_load_schedule_and_selected_traders = _rl_training_schedule_batch_helpers._load_schedule_and_selected_traders
_acquire_outer_trader_locks = _rl_training_schedule_batch_helpers._acquire_outer_trader_locks
_prepare_trader_plan_contexts = _rl_training_schedule_batch_helpers._prepare_trader_plan_contexts
_release_locks = _rl_training_schedule_batch_helpers._release_locks
_should_use_parallel_batch_runner = _rl_training_schedule_batch_helpers._should_use_parallel_batch_runner
_build_batch_success_payload = _rl_training_schedule_batch_helpers._build_batch_success_payload
_write_style_divergence_for_batch = _rl_training_schedule_batch_helpers._write_style_divergence_for_batch
_run_serial_trader_training_batches = _rl_training_schedule_batch_helpers._run_serial_trader_training_batches
_extract_child_batch_payload = _rl_training_schedule_batch_helpers._extract_child_batch_payload
_parse_batch_stdout = _rl_training_schedule_batch_helpers._parse_batch_stdout


def _prewarm_ohlcv_cache_for_batch(
    *,
    sched: dict[str, Any],
    traders: list[str],
    args: argparse.Namespace,
    batch_id: str,
    as_of_date: str,
    mode: str,
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
    dry_run: bool,
    inner_child_run: bool,
) -> dict[str, Any]:
    started = time.perf_counter()
    if bool(dry_run):
        return {
            "status": "skipped",
            "reason": "dry_run",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        }
    if bool(inner_child_run):
        return {
            "status": "skipped",
            "reason": "inner_child_run",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        }
    slow_fs, fs_type = _is_rl_training_prepared_cache_on_slow_filesystem()
    if slow_fs:
        return {
            "status": "skipped",
            "reason": f"prepared_cache_on_slow_fs:{fs_type or 'unknown'}",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": round(max(time.perf_counter() - started, 0.0), 3),
            "per_trader": {},
            "note": "当前 prepared cache 落在 9p/慢文件系统，批量预热会把大量小文件写入慢盘并拖穿整轮训练；本轮自动跳过，保留正式训练语义优先。",
        }

    pm = get_path_manager()
    raw_root = pm.get_data_dir("raw")
    default_symbol_dir = raw_root / "stock" / "stock_daily" / "symbol"
    stock_pool_symbols = _load_universe_symbols_from_stock_pool()
    per_trader: dict[str, Any] = {}
    total_requested = 0
    total_loaded = 0
    total_missing = 0
    errors: list[str] = []

    for trader in list(traders or []):
        cfg = sched.get(str(trader), {})
        cfg = cfg if isinstance(cfg, dict) else {}
        meta, _planned, _repeat_plan = _build_trader_plan_context(
            trader_type=str(trader),
            cfg=cfg,
            args=args,
            mode=str(mode),
            batch_id=str(batch_id),
            as_of_date=str(as_of_date),
            reuse_selection_map=reuse_selection_map,
            compare_baseline_map=compare_baseline_map,
            schedule_meta=_as_dict(sched.get("__schedule_meta__")),
        )
        symbol_inputs = _build_prewarm_trader_symbol_inputs(
            meta=meta,
            trader=str(trader),
            args_seed=int(args.seed),
            default_symbol_dir=default_symbol_dir,
            raw_root=raw_root,
            stock_pool_symbols=list(stock_pool_symbols),
            runtime_dir_default=pm.get_runtime_dir(),
            resolve_observation_profile=_resolve_observation_profile,
            resolve_symbol_daily_dir=_resolve_symbol_daily_dir,
            load_universe_symbols_from_local_daily_dir=lambda data_root: _load_universe_symbols_from_local_daily_dir(
                data_root=data_root
            ),
            load_candidate_pool=_load_candidate_pool,
            restrict_symbols_to_formal_universe=_restrict_symbols_to_formal_universe,
            filter_symbols_for_local_d1_features=_filter_symbols_for_local_d1_features,
        )
        enable_cyq_features = bool(symbol_inputs.get("enable_cyq_features"))
        data_root = Path(str(symbol_inputs.get("data_root") or default_symbol_dir))
        seed = int(symbol_inputs.get("seed") or args.seed)
        window_days = int(symbol_inputs.get("window_days") or 80)
        min_rows_required = int(symbol_inputs.get("min_rows_required") or 30)
        max_broad = int(symbol_inputs.get("max_broad") or 200)
        max_fine = int(symbol_inputs.get("max_fine") or 300)
        universe_symbols = list(symbol_inputs.get("universe_symbols") or [])
        candidate_symbols = list(symbol_inputs.get("candidate_symbols") or [])

        symbol_plan = _build_prewarm_symbol_plan(
            universe_symbols=universe_symbols,
            candidate_symbols=candidate_symbols,
            max_broad=int(max_broad),
            max_fine=int(max_fine),
            seed=int(seed),
        )
        broad_symbols = list(symbol_plan.get("broad_symbols") or [])
        fine_symbols = list(symbol_plan.get("fine_symbols") or [])
        requested_symbols = list(symbol_plan.get("requested_symbols") or [])
        trader_started = time.perf_counter()

        def _load_symbol_window(
            sym: str,
            *,
            data_root_for_trader: Path = data_root,
            window_days_for_trader: int = window_days,
            min_rows_required_for_trader: int = min_rows_required,
        ) -> object:
            return _load_ohlcv_df(
                data_root=data_root_for_trader,
                symbol=str(sym),
                window_days=int(window_days_for_trader),
                as_of_date=str(as_of_date),
                min_rows_required=int(min_rows_required_for_trader),
            )

        loaded_count, missing_count = _count_loaded_vs_missing_symbols(
            requested_symbols=requested_symbols,
            load_symbol_window=_load_symbol_window,
        )
        total_requested += int(len(requested_symbols))
        total_loaded += int(loaded_count)
        total_missing += int(missing_count)
        per_trader[str(trader)] = _build_prewarm_trader_result(
            window_days=int(window_days),
            min_rows_required=int(min_rows_required),
            requested_symbols=requested_symbols,
            broad_symbols=broad_symbols,
            fine_symbols=fine_symbols,
            loaded_count=int(loaded_count),
            missing_count=int(missing_count),
            enable_cyq_features=bool(enable_cyq_features),
            started_at=trader_started,
        )

    status = "ready" if not errors else ("partial" if total_loaded > 0 else "error")
    return {
        "status": str(status),
        "reason": "" if not errors else ";".join(errors[:5]),
        "requested_symbols": int(total_requested),
        "loaded_symbols": int(total_loaded),
        "missing_symbols": int(total_missing),
        "wall_seconds": round(max(time.perf_counter() - started, 0.0), 3),
        "per_trader": dict(per_trader),
        "note": "只做 OHLCV 解析/窗口缓存预热，不改训练样本语义；目标是减少外层批次启动后的重复读盘。",
    }


def _add_training_schedule_core_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--trader-types",
        type=str,
        default="",
        help="comma-separated subset like 'stable,trend'; empty=all 4 traders",
    )
    ap.add_argument("--device", type=str, default="cpu", help="cpu/cuda")
    ap.add_argument(
        "--as-of-date",
        type=str,
        default="",
        help="YYYY-MM-DD; empty=auto only when a valid local snapshot/history date can be resolved; otherwise fail-closed",
    )
    ap.add_argument(
        "--mode",
        type=str,
        default="formal",
        choices=["smoke", "formal", "regression"],
        help=(
            "smoke=小步数只验链路；formal=按 training_schedule.json 跑正式配置；"
            "regression=一次命令跑 smoke + formal，并与 baseline 做对比（facts-only）"
        ),
    )
    ap.add_argument("--seed", type=int, default=42, help="训练/评估随机种子（默认 42；用于可复现回归验收）")
    ap.add_argument(
        "--research-algorithm-seed",
        type=int,
        default=None,
        help=(
            "仅 research-only seed 拆因：只改变算法随机性；必须复用既有 selection artifact，"
            "不写 registry、不续训 incumbent、单次运行。"
        ),
    )
    ap.add_argument(
        "--formal-candidate-snapshot-path",
        type=str,
        default="",
        help=(
            "显式绑定只读 current-selector 候选快照。必须同时提供 selector 版本；"
            "formal 用于公平裁决，smoke 仅验证输入对齐，均不覆盖 canonical candidate_history。"
        ),
    )
    ap.add_argument(
        "--formal-candidate-selector-version-id",
        type=str,
        default="",
        help="显式候选快照对应的 selector 版本；与 --formal-candidate-snapshot-path 成对使用。",
    )
    ap.add_argument(
        "--formal-reference-selector-snapshot-root",
        type=str,
        default="",
        help=(
            "formal：显式绑定 sidecar 使用的逐日 selector 快照根；必须同时提供 "
            "--formal-candidate-selector-version-id。smoke 会留痕但不执行 sidecar。"
        ),
    )


def _add_training_schedule_regression_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--reuse-selection-from-run-id", type=str, default="", help="复用旧 run 的 selection_symbols.json 做固定输入对照；支持单 run_id（仅单 trader）或 stable=run1,trend=run2 形式")
    ap.add_argument(
        "--compare-baseline-run-id",
        type=str,
        default="",
        help="显式指定正式 compare 基线 run_id；支持单 run_id（仅单 trader）或 stable=run1,trend=run2 形式",
    )
    ap.add_argument(
        "--update-baseline",
        action="store_true",
        help="仅 regression 模式：用本次 formal 结果更新 baseline（人话：把当前结果作为新的对照基线）",
    )
    ap.add_argument(
        "--baseline-path",
        type=str,
        default="",
        help=(
            "仅 regression 模式：baseline 文件路径（默认按 trader_types 自动分流；"
            "若旧 baseline.json 与本次 trader_types 一致则优先复用旧文件）"
        ),
    )


def _add_training_schedule_smoke_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--smoke-eval-episodes",
        type=int,
        default=1,
        help="仅 smoke 模式生效：覆盖 eval_episodes（默认 1；用于更稳定的拦截原因/成交统计）",
    )
    ap.add_argument(
        "--smoke-stage1-timesteps",
        type=int,
        default=512,
        help="仅 smoke 模式生效：覆盖 stage1_timesteps（默认 512；用于把诊断跑得更稳定，但仍保持 smoke 轻量）",
    )
    ap.add_argument(
        "--smoke-stage2-timesteps",
        type=int,
        default=256,
        help="仅 smoke 模式生效：覆盖 stage2_timesteps（默认 256；用于把诊断跑得更稳定，但仍保持 smoke 轻量）",
    )
    ap.add_argument(
        "--smoke-invalid-action-penalty",
        type=float,
        default=None,
        help=(
            "仅 smoke 模式生效：覆盖 invalid_action_penalty（默认沿用 training_schedule.json）。"
            "人话：对“attempted 但未 executed”的无效 BUY/SELL 给更强一点的惩罚信号，减少撞墙噪声；"
            "建议 0.003~0.01，小步试验，过大可能导致 HOLD 塌缩"
        ),
    )


def _add_training_schedule_contract_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--force-disable-fundamental",
        action="store_true",
        help="强制关闭 enable_fundamental（稳妥版：避免基本面数据缺失/脏数据把训练学坏；会在 metadata 里落盘）",
    )
    ap.add_argument(
        "--observation-profile",
        type=str,
        default="",
        help=(
            f"observation 输入配方兼容别名（未指定时不覆盖 schedule；schedule 也未指定时"
            f"按 trader 解析正式版本，兼容默认 {RL_OBSERVATION_SCHEMA_VERSION_FORMAL}）。"
            "人话：先固定训练到底看哪套输入，再谈模型学得好不好。"
        ),
    )
    ap.add_argument(
        "--resume-formal-repeat-run-id",
        type=str,
        default="",
        help="仅 formal 单 trader：只读载入已完成 seed1 run，恢复执行同组 seed2。",
    )
    ap.add_argument(
        "--resume-formal-repeat-policy-raw-result-path",
        type=str,
        default="",
        help="与 --resume-formal-repeat-run-id 成对使用；必须是该 run 内独立 recheck 的严格胜出结果。",
    )
    ap.add_argument(
        "--observation-schema-version",
        type=str,
        default="",
        help=(
            "observation 内部版本号（正式推荐）。为空时兼容沿用 --observation-profile。"
            "人话：以后优先用版本号表达“模型到底看哪套输入”，不再主要靠 profile 名字记忆。"
        ),
    )


def _add_training_schedule_runtime_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--schedule-path",
        type=str,
        default="config/training_schedule.json",
        help=(
            "训练计划配置文件路径（默认 config/training_schedule.json）。"
            "当前正式课程窗口、recent/current 切片、window_size 和最小样本都继承这份 schedule，"
            "本工具不再额外硬编码旧 365/120/730 课表。"
            "人话：桶位动作实验可用 research-only CLI 覆盖，不用改正式默认配置。"
        ),
    )
    ap.add_argument(
        "--research-action-space-family",
        type=str,
        default="",
        help=(
            "仅 research-only：覆盖本轮动作空间为 continuous_target_position 或 "
            "bucketed_target_position。仅 smoke 或 diagnostic_only schedule 可用；"
            "formal 默认入口会拒绝，且覆盖值会写入 manifest。"
        ),
    )
    ap.add_argument(
        "--buy-execution-projection-mode",
        type=str,
        default="",
        choices=[
            "training_cash_only_v1",
            "risk_reserve_shared_projection_candidate_v1",
            "research_lot_floor_projection_candidate_v1",
            "research_budget_lot_priority_projection_candidate_v1",
        ],
        help=(
            "仅 research-only smoke/diagnostic：选择买入执行投影。"
            "风险留现候选按同一步风险留现后的现金对全部买入请求同比例缩放；"
            "lot-floor 候选只把现金足够的低于一手请求投影到一手；"
            "budget-lot-priority 候选只改变低于一手请求的排序并复用 lot-floor 投影；formal 入口拒绝。"
        ),
    )
    ap.add_argument(
        "--research-continuous-action-mean-init",
        type=float,
        default=None,
        help=(
            "仅 Explorer research-only：在全新 PPO 模型 learn 前把连续动作 actor "
            "输出 bias 初始化到 [0,1] 内指定值；不传则保持 SB3 默认初始化。"
        ),
    )
    ap.add_argument(
        "--research-continuous-action-log-std-init",
        type=float,
        default=None,
        help=(
            "仅与 --research-continuous-action-mean-init 同时使用：初始化 Explorer "
            "research-only PPO 的 log_std，允许范围 [-5,1]。"
        ),
    )
    ap.add_argument(
        "--allow-diagnostic-schedule",
        action="store_true",
        help=(
            "显式允许使用 runtime_data/tmp 下的临时/诊断 schedule。"
            "人话：防止把 same_pool/new_pool 诊断配置误当成正式周训练入口。"
        ),
    )
    ap.add_argument(
        "--max-parallel-traders",
        type=int,
        default=4,
        help="外层批次并行度（正式推荐 4；单 trader 或 child-run 会自动退回 1）",
    )
    ap.add_argument(
        "--frozen-optuna-summary-path",
        type=str,
        default="",
        help=(
            "仅 formal：已完成的单 trader Optuna summary.json。入口会冻结并核验其日期、"
            "selector、候选池、selection artifact、最佳参数与 incumbent 身份；不通过即拒绝启动。"
        ),
    )
    ap.add_argument(
        "--max-broad-symbols",
        type=int,
        default=None,
        help=(
            "可选：仅覆盖本次训练的 broad 候选池上限，正整数；不传则继承 schedule。"
            "覆盖值会写入 manifest，适合 current-as-of 的窄池公平确认。"
        ),
    )
    ap.add_argument(
        "--max-fine-symbols",
        type=int,
        default=None,
        help=(
            "可选：仅覆盖本次训练的 fine 候选池上限，正整数；不传则继承 schedule。"
            "覆盖值会写入 manifest，适合 current-as-of 的窄池公平确认。"
        ),
    )
    ap.add_argument(
        "--new-standard-precheck",
        action="store_true",
        help=(
            "仅用于新统一标准的小烟雾预检：继续复用 smoke 主链，但把本轮明确标记成预检，"
            "只回答角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论。"
        ),
    )
    ap.add_argument("--inner-child-run", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--dry-run", action="store_true", help="only print planned meta, do not run")


_TRAINING_SCHEDULE_ARG_BUILDERS: tuple[Callable[[argparse.ArgumentParser], None], ...] = (
    _add_training_schedule_core_args,
    _add_training_schedule_regression_args,
    _add_training_schedule_smoke_args,
    _add_training_schedule_contract_args,
    _add_training_schedule_runtime_args,
)


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    for builder in _TRAINING_SCHEDULE_ARG_BUILDERS:
        builder(ap)
    ap.add_argument("--oos-run-dir", default="", help="已完成 run 的 OOS 补评；不启动训练，默认只读预检")
    ap.add_argument("--oos-evaluation-end-date", default="", help="OOS 评价结束日 YYYY-MM-DD，须与 --oos-run-dir 成对")
    ap.add_argument("--execute-oos-recheck", action="store_true", help="显式准备并执行隔离 OOS；不晋级、不改正式账户")
    return ap


def _build_research_action_space_override_block(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
) -> dict[str, Any] | None:
    requested = str(getattr(args, "research_action_space_family", "") or "").strip().lower()
    allowed = {"continuous_target_position", "bucketed_target_position"}
    if requested and requested not in allowed:
        return {
            "status": "blocked",
            "reason": "invalid_research_action_space_family",
            "requested_action_space_family": requested,
            "allowed_action_space_families": sorted(allowed),
        }
    requested_mean = getattr(args, "research_continuous_action_mean_init", None)
    requested_log_std = getattr(
        args,
        "research_continuous_action_log_std_init",
        None,
    )
    if requested_mean is None and requested_log_std is None:
        return None
    if requested_mean is None:
        return {
            "status": "blocked",
            "reason": "research_continuous_action_log_std_init_requires_mean",
        }
    try:
        resolved_mean = float(requested_mean)
    except (TypeError, ValueError, OverflowError):
        return {
            "status": "blocked",
            "reason": "invalid_research_continuous_action_mean_init",
            "requested_value": requested_mean,
        }
    if not 0.0 <= resolved_mean <= 1.0:
        return {
            "status": "blocked",
            "reason": "research_continuous_action_mean_init_out_of_range",
            "requested_value": requested_mean,
        }
    if requested and requested != "continuous_target_position":
        return {
            "status": "blocked",
            "reason": "research_continuous_action_mean_init_requires_continuous_action",
            "requested_action_space_family": requested,
        }
    if requested_log_std is not None:
        try:
            resolved_log_std = float(requested_log_std)
        except (TypeError, ValueError, OverflowError):
            return {
                "status": "blocked",
                "reason": "invalid_research_continuous_action_log_std_init",
                "requested_value": requested_log_std,
            }
        if not -5.0 <= resolved_log_std <= 1.0:
            return {
                "status": "blocked",
                "reason": "research_continuous_action_log_std_init_out_of_range",
                "requested_value": requested_log_std,
            }
    return None


def _uses_explicit_current_selector_snapshot_binding(args: argparse.Namespace) -> bool:
    """Return whether a challenger has the full immutable selector identity."""
    return all(
        str(getattr(args, field, "") or "").strip()
        for field in (
            "formal_candidate_snapshot_path",
            "formal_candidate_selector_version_id",
            "formal_reference_selector_snapshot_root",
        )
    )


def _build_formal_reference_selector_snapshot_preflight_block(
    *,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
) -> JsonDict | None:
    """Reject incomplete formal-current selector evidence before long training."""
    if str(getattr(args, "mode", "") or "").strip().lower() != "formal":
        return None

    binding_fields = {
        "formal_candidate_snapshot_path": str(
            getattr(args, "formal_candidate_snapshot_path", "") or ""
        ).strip(),
        "formal_candidate_selector_version_id": str(
            getattr(args, "formal_candidate_selector_version_id", "") or ""
        ).strip(),
        "formal_reference_selector_snapshot_root": str(
            getattr(args, "formal_reference_selector_snapshot_root", "") or ""
        ).strip(),
    }
    if not any(binding_fields.values()):
        return None
    missing_fields = sorted(key for key, value in binding_fields.items() if not value)
    if missing_fields:
        return {
            "status": "blocked",
            "reason": "formal_current_selector_snapshot_binding_incomplete",
            "missing_fields": missing_fields,
        }

    trading_days = _resolve_formal_reference_trading_days(
        as_of_date=str(as_of_date),
        horizon_days=25,
    )
    if len(trading_days) != 25 or trading_days[-1] != str(as_of_date):
        return {
            "status": "blocked",
            "reason": "formal_reference_trading_days_unavailable",
            "as_of_date": str(as_of_date),
            "resolved_trading_day_count": len(trading_days),
        }
    replay_trading_days = _resolve_formal_reference_replay_trading_days(
        evaluation_trading_days=trading_days,
    )
    if len(replay_trading_days) != 26 or replay_trading_days[1:] != trading_days:
        return {
            "status": "blocked",
            "reason": "formal_reference_preroll_trading_day_not_ready",
            "as_of_date": str(as_of_date),
            "resolved_replay_trading_day_count": len(replay_trading_days),
        }

    binding: JsonDict = {
        "status": "required",
        "candidate_snapshot_path": binding_fields["formal_candidate_snapshot_path"],
        "expected_stock_selector_version_id": binding_fields[
            "formal_candidate_selector_version_id"
        ],
        "source_snapshot_root": binding_fields[
            "formal_reference_selector_snapshot_root"
        ],
    }
    validation_by_trader: JsonDict = {}
    for trader in traders:
        validation = _resolve_formal_reference_current_selector_snapshot_root(
            runtime_dir=Path("runtime_data"),
            formal_candidate_snapshot_binding=binding,
            trading_days=replay_trading_days,
            isolated_snapshot_root=None,
            trader_type=str(trader),
        )
        if str(validation.get("status") or "") != "ok":
            validation_by_trader[str(trader)] = dict(validation)
    if validation_by_trader:
        first_failure = next(iter(validation_by_trader.values()))
        return {
            "status": "blocked",
            "reason": str(
                first_failure.get("reason")
                or "formal_reference_selector_snapshot_preflight_failed"
            ),
            "validation_by_trader": validation_by_trader,
        }
    return None


def _build_training_preflight_or_blocked(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
    sched_path: Path,
    traders: list[str],
    batch_id: str,
    as_of_date: str,
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    frozen_repeat_resume = bool(str(getattr(args, "resume_formal_repeat_run_id", "") or "").strip())
    try:
        selector_snapshot_block = _build_formal_reference_selector_snapshot_preflight_block(
            args=args,
            traders=list(traders),
            as_of_date=str(as_of_date),
        )
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as exc:
        selector_snapshot_block = {
            "status": "blocked",
            "reason": "formal_reference_selector_snapshot_preflight_exception",
            "error": f"{type(exc).__name__}:{exc}",
        }
    if isinstance(selector_snapshot_block, dict):
        return {
            "facts_only": True,
            "status": "blocked",
            "reason": str(selector_snapshot_block.get("reason") or ""),
        }, selector_snapshot_block
    try:
        schedule_meta = _as_dict(sched.get("__schedule_meta__"))
        baseline_preflight_block = _build_compare_baseline_current_window_preflight(
            compare_baseline_map=compare_baseline_map,
            sched=sched,
            traders=list(traders),
            as_of_date=str(as_of_date),
            diagnostic_only=bool(schedule_meta.get("diagnostic_only")),
        )
        registry_baseline_advisory = _build_registry_compare_baseline_window_advisory(
            compare_baseline_map=compare_baseline_map,
            traders=list(traders),
            as_of_date=str(as_of_date),
            diagnostic_only=bool(schedule_meta.get("diagnostic_only")),
        )
        if isinstance(baseline_preflight_block, dict):
            return {
                "facts_only": True,
                "status": "blocked",
                "summary": {
                    "index_daily_status": "skipped",
                    "index_daily_gap_days": None,
                    "market_env_ready": False,
                    "market_env_status": "blocked_compare_baseline_preflight",
                    "market_env_effective_source": "",
                    "market_env_index_symbols": [],
                    "market_env_lookback_days": 0,
                    "selector_quality_quickcheck_status": "skipped",
                    "selector_quality_quickcheck_recommended_action": "blocked_compare_baseline_preflight",
                    "selector_quality_quickcheck_stop_training_recommended": False,
                    "selector_quality_quickcheck_severe_trader_count": 0,
                    "selector_quality_quickcheck_warning_trader_count": 0,
                    "selector_quality_quickcheck_summary_line": "",
                    "ohlcv_prewarm_status": "skipped",
                    "ohlcv_prewarm_requested_symbols": 0,
                    "ohlcv_prewarm_loaded_symbols": 0,
                    "ohlcv_prewarm_wall_seconds": 0.0,
                },
                "note": str(baseline_preflight_block.get("note") or ""),
            }, baseline_preflight_block
        if bool(args.inner_child_run):
            index_daily_coverage = _collect_local_index_daily_coverage(dataset_dir=Path("trad_data/unified/raw/index/daily"))
            index_daily_preflight = _build_index_daily_preflight(
                coverage=index_daily_coverage,
                as_of_date=str(as_of_date),
            )
            market_env_cache_targets = _collect_market_env_cache_targets(schedule=sched, traders=traders)
            training_preflight = {
                "facts_only": True,
                "index_daily": dict(index_daily_preflight),
                "market_env_cache_targets": dict(market_env_cache_targets),
                "market_env_daily_facts": {
                    "status": "skipped",
                    "success": False,
                    "source": "inner_child_run",
                    "summary_line": "inner-child smoke 跳过 market_env 日级事实前检，避免并行重复预热拖慢小烟雾预检。",
                },
                "compare_baseline_advisory": dict(registry_baseline_advisory or {}),
                "plan_input_consistency": {
                    "facts_only": True,
                    "status": "skipped",
                    "latest_plan_window_end": "",
                    "stale_plan_inputs": False,
                    "stale_traders": [],
                    "refresh_attempted": False,
                    "refresh_status": "skipped_inner_child_run",
                    "blocked": False,
                    "summary_line": "inner-child smoke 跳过 plan_input_consistency 前检，避免重复检查主链计划输入。",
                },
                "stock_selection_quality_quickcheck": {
                    "status": "skipped",
                    "source_path": str(_STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH.as_posix()),
                    "summary_line": "inner-child smoke 跳过 selector quickcheck，避免并行小烟雾重复读取周度质量总表。",
                    "stop_training_recommended": False,
                    "recommended_action": "continue_inner_child_smoke",
                    "by_trader": {},
                    "severe_traders": [],
                    "warning_traders": [],
                },
                "curriculum_window_design": {
                    "facts_only": True,
                    "status": "skipped",
                    "blocked": False,
                    "reason": "",
                    "summary_line": "inner-child smoke 跳过课程窗口设计体检；外层 formal/research 入口已负责统一前检。",
                    "blocked_traders": [],
                    "warning_traders": [],
                    "by_trader": {},
                },
                "ohlcv_prewarm": {
                    "status": "skipped",
                    "reason": "inner_child_run",
                    "requested_symbols": 0,
                    "loaded_symbols": 0,
                    "missing_symbols": 0,
                    "wall_seconds": 0.0,
                    "per_trader": {},
                },
            }
            training_preflight["summary"] = _build_training_preflight_summary(training_preflight)
            training_preflight["note"] = (
                "inner-child smoke 只保留最轻量前检；外层 regression/formal 已负责完整前检，"
                "这里避免并行子进程重复做重准备。"
            )
            return training_preflight, None

        index_daily_coverage = _collect_local_index_daily_coverage(dataset_dir=Path("trad_data/unified/raw/index/daily"))
        index_daily_preflight = _build_index_daily_preflight(
            coverage=index_daily_coverage,
            as_of_date=str(as_of_date),
        )
        market_env_cache_targets = _collect_market_env_cache_targets(schedule=sched, traders=traders)
        market_env_daily_facts_preflight = ensure_active_market_env_daily_facts_ready(
            index_symbols=list(market_env_cache_targets.get("index_symbols") or ["000001.SH"]),
            as_of_date=str(as_of_date or "").strip() or None,
            lookback_days=int(market_env_cache_targets.get("lookback_days") or 120),
            allow_refresh=not bool(args.dry_run) and not frozen_repeat_resume,
        )
        curriculum_window_design_preflight = _build_curriculum_window_design_preflight(
            sched=sched,
            traders=list(traders),
        )
        explicit_current_selector_snapshot = _uses_explicit_current_selector_snapshot_binding(args)
        plan_input_consistency_preflight = _ensure_latest_trading_plan_input_consistency(
            trader_types=list(traders),
            # A frozen current-selector snapshot is the declared source of truth for
            # this challenger. Rewriting scheduler-owned historical plans cannot make
            # that evidence more comparable and is intentionally forbidden.
            allow_refresh=not bool(args.dry_run) and not explicit_current_selector_snapshot and not frozen_repeat_resume,
            as_of_date=str(as_of_date),
        )
        if (explicit_current_selector_snapshot or frozen_repeat_resume) and bool(
            plan_input_consistency_preflight.get("stale_plan_inputs")
        ):
            plan_input_consistency_preflight["status"] = "attention"
            plan_input_consistency_preflight["refresh_status"] = (
                "skipped_frozen_repeat_resume" if frozen_repeat_resume else "skipped_explicit_current_selector_snapshot"
            )
            plan_input_consistency_preflight["blocked"] = False
            plan_input_consistency_preflight["reason"] = ""
            plan_input_consistency_preflight["summary_line"] = (
                "本轮已绑定冻结 selector 或原 repeat 训练身份；正式计划日期差异仅作审计提示，不刷新或覆盖正式计划。"
            )
        stock_selection_quality_quickcheck = _build_stock_selection_quality_quickcheck(
            trader_types=list(traders),
            as_of_date=str(as_of_date),
        )
        ohlcv_prewarm = _prewarm_ohlcv_cache_for_batch(
            sched=sched,
            traders=traders,
            args=args,
            batch_id=batch_id,
            as_of_date=str(as_of_date),
            mode=str(args.mode),
            reuse_selection_map=reuse_selection_map,
            compare_baseline_map=compare_baseline_map,
            dry_run=bool(args.dry_run),
            inner_child_run=bool(args.inner_child_run),
        )
        return _build_training_preflight_bundle(
            index_daily_preflight=index_daily_preflight,
            market_env_cache_targets=market_env_cache_targets,
            market_env_daily_facts_preflight=market_env_daily_facts_preflight,
            curriculum_window_design_preflight=curriculum_window_design_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            stock_selection_quality_quickcheck=stock_selection_quality_quickcheck,
            ohlcv_prewarm=ohlcv_prewarm,
            compare_baseline_advisory=registry_baseline_advisory,
            sched_path=sched_path,
            traders=traders,
        )
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as exc:
        return {
            "facts_only": True,
            "status": "attention",
            "error": str(exc),
            "summary": {
                "index_daily_status": "attention",
                "index_daily_gap_days": None,
                "market_env_ready": False,
                "market_env_status": "preflight_exception",
                "market_env_effective_source": "",
                "market_env_index_symbols": [],
                "market_env_lookback_days": 0,
                "selector_quality_quickcheck_status": "error",
                "selector_quality_quickcheck_recommended_action": "continue_without_selector_quickcheck",
                "selector_quality_quickcheck_stop_training_recommended": False,
                "selector_quality_quickcheck_severe_trader_count": 0,
                "selector_quality_quickcheck_warning_trader_count": 0,
                "selector_quality_quickcheck_summary_line": "",
                "ohlcv_prewarm_status": "error",
                "ohlcv_prewarm_requested_symbols": 0,
                "ohlcv_prewarm_loaded_symbols": 0,
                "ohlcv_prewarm_wall_seconds": 0.0,
            },
            "note": "训练前前检失败时不阻断训练，但会把异常留痕，方便后续定位真正耗时和数据准备缺口。",
        }, None


def _run_regression_mode(
    *,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    run_one_batch: _RunOneBatchFn,
) -> int:
    reg_id = uuid.uuid4().hex[:12]
    reg_dir = Path("runtime_data/tmp/rl_reward_regression")
    if bool(args.dry_run):
        smoke_id = uuid.uuid4().hex[:12]
        formal_id = uuid.uuid4().hex[:12]
        run_one_batch(mode="smoke", bid=smoke_id)
        run_one_batch(mode="formal", bid=formal_id)
        _write_cli_line(
            json.dumps(
                {
                    "status": "success",
                    "reason": "",
                    "regression_id": reg_id,
                    "dry_run": True,
                    "planned_smoke_batch_id": smoke_id,
                    "planned_formal_batch_id": formal_id,
                    "planned_output_dir": str(reg_dir.as_posix()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    reg_dir.mkdir(parents=True, exist_ok=True)
    base_path = _resolve_regression_baseline_path(
        requested_path=str(args.baseline_path or ""),
        reg_dir=reg_dir,
        traders=traders,
    )
    base_path.parent.mkdir(parents=True, exist_ok=True)
    reg_out = reg_dir / f"{reg_id}.json"

    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_reward_regression",
        stage="start",
        receipt_id=reg_id,
        payload=_build_regression_start_receipt_payload(
            reg_id=reg_id,
            as_of_date=str(as_of_date),
            args=args,
            traders=traders,
            base_path=base_path,
        ),
    )

    smoke_id = uuid.uuid4().hex[:12]
    formal_id = uuid.uuid4().hex[:12]
    smoke_res = run_one_batch(mode="smoke", bid=smoke_id)
    formal_res = run_one_batch(mode="formal", bid=formal_id)

    new_sum = _extract_regression_summary_by_trader(
        traders=traders,
        formal_res=formal_res,
        extract_regression_metrics_from_result=_extract_regression_metrics_from_result,
    )

    baseline_sum, baseline_ok, baseline_notes = _load_regression_baseline_summary(
        base_path=base_path,
        as_of_date=str(as_of_date),
        seed=int(args.seed),
        traders=traders,
    )

    deltas, report = _build_regression_mode_artifacts(
        reg_id=reg_id,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        base_path=base_path,
        smoke_id=smoke_id,
        smoke_res=smoke_res,
        formal_id=formal_id,
        formal_res=formal_res,
        new_sum=new_sum,
        baseline_sum=_as_dict(baseline_sum),
        baseline_ok=bool(baseline_ok),
        baseline_notes=baseline_notes,
        reg_out=reg_out,
    )

    for line in _build_regression_console_lines(
        as_of_date=str(as_of_date),
        seed=int(args.seed),
        baseline_ok=bool(baseline_ok),
        baseline_updated=bool(report.get("baseline_updated")),
        traders=traders,
        new_sum=new_sum,
        deltas=deltas,
        fmt_pct=lambda value: _fmt_pct(_safe_float(value)),
        fmt_ratio=lambda value: _fmt_ratio(_safe_float(value)),
    ):
        _write_cli_line(line)

    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_reward_regression",
        stage="finish",
        receipt_id=reg_id,
        payload=_build_regression_finish_receipt_payload(
            reg_id=reg_id,
            as_of_date=str(as_of_date),
            args=args,
            traders=traders,
            base_path=base_path,
            baseline_ok=bool(baseline_ok),
            reg_out=reg_out,
            smoke_id=smoke_id,
            formal_id=formal_id,
        ),
    )
    _write_cli_line(
        json.dumps(
            _build_regression_success_payload(reg_id=reg_id, reg_out=reg_out),
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _run_completed_run_oos_recheck(args: argparse.Namespace) -> int:
    if not args.oos_run_dir or not args.oos_evaluation_end_date or (args.execute_oos_recheck and args.dry_run):
        _print_json_payload({"status": "blocked", "reason": "oos_requires_run_and_end_date_without_execute_dry_run_conflict"})
        return 2
    run_dir = Path(str(args.oos_run_dir)).resolve()
    preflight = build_policy_raw_oos_recheck_request(
        run_dir=run_dir, evaluation_end_date=str(args.oos_evaluation_end_date), dry_run=True,
    )
    if str(preflight.get("status") or "") not in {"preflight_ready", "existing"} or not args.execute_oos_recheck:
        _print_json_payload(preflight)
        return 0 if str(preflight.get("status") or "") in {"preflight_ready", "existing"} else 2
    request_path = Path(str(preflight["request_path"]))
    lock = try_acquire_process_lock(path=str(request_path.parent / ".oos_recheck.lock"))
    if lock is None:
        _print_json_payload({"status": "blocked", "reason": "policy_raw_oos_recheck_already_running"})
        return 2
    try:
        prepared = build_policy_raw_oos_recheck_request(
            run_dir=run_dir, evaluation_end_date=str(args.oos_evaluation_end_date), dry_run=False,
        )
        if str(prepared.get("status") or "") not in {"planned", "existing"}:
            _print_json_payload(prepared)
            return 2
        outcome = _execute_policy_raw_compare_sidecar(
            runtime_dir=run_dir.parent.parent, request_path=Path(str(prepared["request_path"])),
            trader_type=str(prepared["trader_type"]), artifact_id=str(prepared["artifact_id"]),
        )
        _print_json_payload(outcome)
        return 0 if str(outcome.get("status") or "") == "ready" else 2
    finally:
        lock.release()


def main() -> int:
    args = _build_parser().parse_args()
    if args.oos_run_dir or args.oos_evaluation_end_date or args.execute_oos_recheck:
        return _run_completed_run_oos_recheck(args)

    sched_path, sched, traders, diagnostic_schedule_block = _load_schedule_and_selected_traders(args)
    if isinstance(diagnostic_schedule_block, dict):
        _print_json_payload(diagnostic_schedule_block)
        return 2
    frozen_optuna_handoff_block = _build_frozen_optuna_handoff_block(
        args=args,
        sched=sched,
        traders=traders,
    )
    if isinstance(frozen_optuna_handoff_block, dict):
        _print_json_payload(frozen_optuna_handoff_block)
        return 2
    research_action_space_override_block = _build_research_action_space_override_block(args=args, sched=sched)
    if isinstance(research_action_space_override_block, dict):
        _print_json_payload(research_action_space_override_block)
        return 2
    locks, lock_paths, busy_trader = _acquire_outer_trader_locks(args=args, traders=traders)
    if busy_trader:
        _print_json_payload(
            _build_already_running_payload(
                busy_trader=str(busy_trader),
                lock_paths=lock_paths,
            )
        )
        return 0

    # Note: keep trader-scoped locks for the entire run (regression mode will run 2 batches).
    batch_id = uuid.uuid4().hex[:12]
    previous_signal_handlers: list[tuple[int, Any]] = []
    try:
        previous_signal_handlers = _install_training_signal_handlers()
        schedule_validation_block = _build_selected_schedule_validation_payload(
            args=args,
            sched=sched,
            sched_path=sched_path,
            traders=traders,
        )
        if isinstance(schedule_validation_block, dict):
            _print_json_payload(schedule_validation_block)
            return 2

        batch_context = _resolve_batch_input_context(
            args=args,
            sched=sched,
            sched_path=sched_path,
            traders=traders,
            batch_id=batch_id,
        )
        auto_ymd = str(batch_context.get("auto_ymd") or "")
        as_of_date = str(batch_context.get("as_of_date") or "")
        reuse_selection_map = dict(batch_context.get("reuse_selection_map") or {})
        compare_baseline_map = dict(batch_context.get("compare_baseline_map") or {})
        training_preflight = dict(batch_context.get("training_preflight") or {})
        schedule_meta = _as_dict(sched.get("__schedule_meta__"))
        manual_compat_meta = _as_dict(sched.get("__manual_compat_training__"))
        request_purposes = {
            str(((sched.get(str(tt)) or {}) if isinstance(sched.get(str(tt)), dict) else {}).get("request_purpose") or "").strip().lower()
            for tt in traders
        }
        request_purposes.discard("")
        evidence_only_formal_batch = bool(request_purposes) and all(
            purpose == "same_pool_paired_control"
            or purpose.endswith("_same_day_current_formal_baseline_evidence")
            for purpose in request_purposes
        )
        manual_compat_child_formal_batch = bool(manual_compat_meta.get("enabled"))
        publish_last = (
            not bool(args.inner_child_run)
            and not bool(args.dry_run)
            and not bool(schedule_meta.get("diagnostic_only"))
            and not bool(evidence_only_formal_batch)
            and not bool(manual_compat_child_formal_batch)
        )
        blocked_preflight_payload = batch_context.get("blocked_preflight_payload")
        if isinstance(blocked_preflight_payload, dict):
            _write_cli_line(json.dumps(blocked_preflight_payload, ensure_ascii=False, indent=2))
            return 2

        def _run_one_batch(*, mode: str, bid: str) -> dict[str, Any]:
            batch_is_research = (
                str(mode).strip().lower() == "smoke"
                or bool(schedule_meta.get("diagnostic_only"))
                or bool(schedule_meta.get("research_only"))
            )
            batch_publish_last = bool(publish_last) and not batch_is_research
            batch_output_dir = (
                Path("runtime_data") / "research" / "rl_training_batches" / str(bid) / "batch"
                if batch_is_research
                else None
            )
            batch_runtime = _start_training_batch_runtime(
                mode=str(mode),
                bid=bid,
                args=args,
                traders=traders,
                as_of_date=str(as_of_date),
                sched_path=sched_path,
                auto_ymd=str(auto_ymd or ""),
                training_preflight=training_preflight,
                publish_last=batch_publish_last,
                output_dir=batch_output_dir,
            )
            job_key = str(batch_runtime["job_key"])
            batch_started_at = float(batch_runtime["batch_started_at"])
            out_path = batch_runtime["out_path"]
            results: dict[str, Any] = batch_runtime["results"]
            should_publish_active_training_task = bool(batch_runtime["should_publish_active_training_task"])

            def _publish_active_training_task(
                *,
                status: str,
                completed_units: int,
                active_traders: list[str],
                last_event: str,
                last_event_detail: dict[str, Any] | None = None,
                effective_max_parallel_traders_override: int | None = None,
            ) -> None:
                _publish_active_training_task_update(
                    should_publish=should_publish_active_training_task,
                    job_key=job_key,
                    task_id=str(bid),
                    status=status,
                    mode=str(mode),
                    bid=bid,
                    traders=traders,
                    active_traders=active_traders,
                    completed_units=completed_units,
                    batch_started_at=batch_started_at,
                    args=args,
                    results=results,
                    as_of_date=str(as_of_date),
                    sched_path=sched_path,
                    out_path=out_path,
                    last_event=last_event,
                    last_event_detail=last_event_detail,
                    effective_max_parallel_traders_override=effective_max_parallel_traders_override,
                )

            def _write_results() -> None:
                if bool(args.dry_run):
                    return
                _write_batch_results(
                    results=results,
                    out_path=out_path,
                    publish_last=batch_publish_last,
                )

            def _mark_interrupted(exc: KeyboardInterrupt) -> None:
                message = str(exc or "keyboard_interrupt")
                _mark_batch_terminal(
                    results=results,
                    status="interrupted",
                    reason="interrupted_by_signal_or_keyboard_interrupt",
                )
                results["interruption"] = {"message": message}
                _write_results()
                _publish_active_training_task(
                    status="interrupted",
                    completed_units=0,
                    active_traders=[],
                    last_event="batch_interrupted",
                    last_event_detail={"message": message},
                )
                if not bool(args.dry_run):
                    best_effort_write_run_receipt(
                        tool="run_rl_training_from_schedule",
                        kind="rl_training_batch",
                        stage="exception",
                        receipt_id=str(bid),
                        payload={
                            "batch_id": str(bid),
                            "reason": "interrupted_by_signal_or_keyboard_interrupt",
                            "message": message,
                        },
                    )

            def _mark_failed_from_exception(exc: Exception) -> None:
                if str(results.get("status") or "").strip().lower() != "running":
                    return
                message = str(exc) or type(exc).__name__
                _mark_batch_terminal(
                    results=results,
                    status="failed",
                    reason=message,
                )
                _write_results()
                _publish_active_training_task(
                    status="failed",
                    completed_units=0,
                    active_traders=[],
                    last_event="batch_failed",
                    last_event_detail={"message": message},
                )
                if not bool(args.dry_run):
                    best_effort_write_run_receipt(
                        tool="run_rl_training_from_schedule",
                        kind="rl_training_batch",
                        stage="exception",
                        receipt_id=str(bid),
                        payload={
                            "batch_id": str(bid),
                            "reason": message,
                            "message": message,
                        },
                    )

            try:
                _write_results()
                _publish_active_training_task(
                    status="running",
                    completed_units=0,
                    active_traders=[],
                    last_event="batch_started",
                    last_event_detail=_build_batch_started_active_event_detail(
                        mode=str(mode),
                        training_preflight=training_preflight,
                    ),
                )
            except KeyboardInterrupt as exc:
                _mark_interrupted(exc)
                raise

            try:
                trader_plan_contexts = _prepare_trader_plan_contexts(
                    sched=sched,
                    args=args,
                    mode=str(mode),
                    bid=bid,
                    as_of_date=str(as_of_date),
                    traders=traders,
                    reuse_selection_map=reuse_selection_map,
                    compare_baseline_map=compare_baseline_map,
                    results=results,
                )
                _write_results()

                use_parallel_batch_runner = _should_use_parallel_batch_runner(args=args, traders=traders)

                if use_parallel_batch_runner:
                    child_command = _build_parallel_child_command(
                        args=args,
                        sched_path=sched_path,
                        as_of_date=str(as_of_date),
                        mode=str(mode),
                    )

                    def _handle_parallel_progress(event: dict[str, Any]) -> None:
                        payload = _build_active_task_payload_from_parallel_event(
                            event=event,
                            total_traders=traders,
                        )
                        _publish_active_training_task(
                            status="running",
                            completed_units=int(payload.get("completed_units") or 0),
                            active_traders=list(payload.get("active_traders") or []),
                            last_event=str(payload.get("last_event") or ""),
                            last_event_detail=dict(payload.get("last_event_detail") or {}),
                            effective_max_parallel_traders_override=int(payload.get("effective_max_parallel_traders") or 1),
                        )

                    try:
                        execution = run_trader_batches(
                            traders=traders,
                            base_command=child_command,
                            max_parallel_traders=int(args.max_parallel_traders),
                            progress_callback=_handle_parallel_progress,
                            ignore_pids={int(os.getpid())},
                        )
                    except ResidualTrainingProcessesError as exc:
                        _mark_batch_terminal(
                            results=results,
                            status="blocked",
                            reason="residual_training_process_detected",
                        )
                        results["execution"] = _build_residual_training_execution_record(
                            args=args,
                            residuals=list(exc.residuals),
                        )
                        _write_results()
                        raise

                    results["execution"] = _build_parallel_execution_record(execution=execution, args=args)
                    failed_children = _merge_parallel_child_batch_results(
                        traders=traders,
                        execution=execution,
                        results=results,
                        write_results=_write_results,
                    )
                    if failed_children:
                        return _finalize_failed_parallel_child_batch(
                            results=results,
                            write_results=_write_results,
                        )
                else:
                    _run_serial_trader_training_batches(
                        traders=traders,
                        trader_plan_contexts=trader_plan_contexts,
                        args=args,
                        results=results,
                        write_results=_write_results,
                        publish_active_training_task_update=_publish_active_training_task,
                    )

                # ── Cross-trader style divergence report (facts-only) ─────────────────
                if not bool(args.dry_run):
                    try:
                        _write_style_divergence_for_batch(
                            sched=sched,
                            traders=traders,
                            batch_id=str(bid),
                            mode=str(mode),
                            as_of_date=str(as_of_date),
                            results=results,
                            write_results=_write_results,
                            publish_last=batch_publish_last,
                            output_dir=(
                                batch_output_dir.parent / "homogeneity"
                                if batch_output_dir is not None
                                else None
                            ),
                        )
                    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
                        # best-effort only; never break training batch.
                        pass

                _finalize_successful_training_batch(
                    results=results,
                    write_results=_write_results,
                )

                # Keep finish receipt payload thin but actionable for handoff (avoid "必须再去翻 batch.json 才知道 run_id" brain-split).
                if not bool(args.dry_run):
                    _write_finish_receipt_for_batch(
                        args=args,
                        bid=bid,
                        as_of_date=str(as_of_date),
                        out_path=out_path,
                        results=results,
                        traders=traders,
                        publish_last=batch_publish_last,
                    )
                return results
            except KeyboardInterrupt as exc:
                _mark_interrupted(exc)
                raise
            except Exception as exc:
                _mark_failed_from_exception(exc)
                raise
            finally:
                if should_publish_active_training_task:
                    remove_active_training_task(job_key=job_key, task_id=str(bid))

        if str(args.mode) != "regression":
            results = _run_one_batch(mode=str(args.mode), bid=batch_id)
            _write_cli_line(
                json.dumps(
                    _build_batch_success_payload(batch_id=batch_id, results=results),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        return _run_regression_mode(
            args=args,
            traders=traders,
            as_of_date=str(as_of_date),
            run_one_batch=_run_one_batch,
        )
    except ResidualTrainingProcessesError as exc:
        _write_cli_line(
            json.dumps(
                {
                    "status": "blocked",
                    "reason": "residual_training_process_detected",
                    "residual_training_processes": list(exc.residuals),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    except KeyboardInterrupt as exc:
        _write_cli_line(
            json.dumps(
                {
                    "status": "interrupted",
                    "reason": "interrupted_by_signal_or_keyboard_interrupt",
                    "message": str(exc or "keyboard_interrupt"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 130
    finally:
        _restore_training_signal_handlers(previous_signal_handlers)
        _release_locks(locks)


if __name__ == "__main__":
    raise SystemExit(main())
