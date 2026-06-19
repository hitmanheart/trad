#!/usr/bin/env python3
"""
文件路径：tools/run_rl_manual_compat_training.py
文件名：run_rl_manual_compat_training.py
文件职责：
- 统一执行“手工正式训练兼容外壳”工具，服务 observation 升级后补强、长期未晋升后的人工加练与专项强化训练。
- 基于正式 `config/training_schedule.json` 动态生成手工训练 schedule，避免手工复制训练配置造成脑裂。
- 把开跑前检查、执行命令、训练结果与固定验收清单写成稳定报告，方便夜跑/长跑复用。

设计约束：
- 正式执行仍复用 `tools/run_rl_training_from_schedule.py`，不另造训练主链。
- facts-only：只写 `runtime_data/tmp/` 下的临时 schedule / 报告 / 回执，不改业务 SSOT。
- 兼容约束：旧入口 `tools/run_rl_high_budget_training.py` 只保留为薄兼容壳；实现以本文件为准。
"""

from __future__ import annotations

import argparse
import json
import signal
import subprocess
import time
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any

from tools import rl_manual_compat_registry_helpers as _registry_helpers, rl_manual_compat_runtime_helpers as _runtime_helpers
from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag
from tools.rl_manual_compat_runtime_helpers import (
    _MANUAL_COMPAT_REPORT_LAST_PATH,
    _REPORT_LAST_PATH,
    _REPORT_ROOT,
    _build_high_budget_child_progress_update,
    _build_high_budget_pass_failure_report,
    _build_high_budget_pass_report_entry,
    _build_high_budget_preflight_block_report,
    _build_high_budget_profile_from_args,
    _build_high_budget_report_profile_from_args,
    _build_high_budget_success_report,
    _build_legacy_release_gate_summary,  # noqa: F401 - kept for legacy high-budget import surface.
    _build_per_trader_min_profile_summary,
    _build_registry_write_gate_summary_line,  # noqa: F401 - kept for legacy high-budget import surface.
    _build_screening_failure_report,
    _build_screening_profile_from_args,
    _coerce_float,
    _estimate_high_budget_eta_from_child_task,  # noqa: F401 - kept for legacy high-budget import surface.
    _exit_pass_failure,
    _exit_preflight_block,
    _extract_child_batch_payload,
    _extract_profitability_after_fee,  # noqa: F401 - kept for legacy high-budget import surface.
    _extract_turnover_cost_ratio,  # noqa: F401 - kept for legacy high-budget import surface.
    _load_monthly_return_summary_for_trader,
    _parse_batch_stdout,  # noqa: F401 - kept for legacy high-budget import surface.
    _persist_high_budget_report,
    _print_terminal_summary,
    _read_json,
    _utc_now,
    _utc_now_iso,
    _write_high_budget_receipt,
    _write_json,
    _write_json_with_aliases,
)
from tools.rl_training_schedule_audit_helpers import (
    _selected_reward_candidate_traders_requiring_regression,
)
from tools.run_rl_training_from_schedule import (
    _build_stock_selection_quality_quickcheck,
    _ensure_latest_trading_plan_input_consistency,
)
from zinfra.utils import run_receipts as _run_receipts
from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
from zservices.training.rl_training_runtime_schedule import (
    build_repeat_candidate_report_from_training_result as _shared_build_repeat_candidate_report_from_training_result,
)
from zservices.training.training_activity_runtime import (
    remove_active_training_task,
    upsert_active_training_task,
)

best_effort_write_run_receipt = _run_receipts.best_effort_write_run_receipt
_build_progress_payload = _runtime_helpers._build_progress_payload
_find_matching_active_formal_batch_task = _runtime_helpers._find_matching_active_formal_batch_task
_split_csv = _runtime_helpers._split_csv
_normalize_traders = _runtime_helpers._normalize_default_traders
_build_initial_screening_summary = _runtime_helpers._build_initial_screening_summary
_build_initial_paired_same_pool_diagnostic_summary = _runtime_helpers._build_initial_paired_same_pool_diagnostic_summary
_build_pass_search_signature = _runtime_helpers._build_pass_search_signature  # noqa: F401 - legacy import surface.
_build_high_budget_final_execution_summary = _runtime_helpers._build_high_budget_final_execution_summary  # noqa: F401 - legacy import surface.
_build_search_reuse_diagnostics = _runtime_helpers._build_search_reuse_diagnostics  # noqa: F401 - legacy import surface.
_build_training_vs_live_metric_summary = _runtime_helpers._build_training_vs_live_metric_summary  # noqa: F401 - legacy import surface.
_build_acceptance_summary = _runtime_helpers._build_acceptance_summary  # noqa: F401 - legacy import surface.
_merge_best_trader_reports = _runtime_helpers._merge_best_trader_reports  # noqa: F401 - legacy import surface.
_collect_local_index_daily_coverage = _runtime_helpers._collect_local_index_daily_coverage
_build_index_daily_preflight = _runtime_helpers._build_index_daily_preflight
_collect_market_env_cache_targets = _runtime_helpers._collect_market_env_cache_targets
_load_registry_snapshot = _registry_helpers._load_registry_snapshot
_load_bootstrap_registry_snapshot = _registry_helpers._load_bootstrap_registry_snapshot
_load_manifest_metadata = _registry_helpers._load_manifest_metadata
_build_continue_source_snapshot = _registry_helpers._build_continue_source_snapshot
_build_continue_overrides_from_trader_reports = _registry_helpers._build_continue_overrides_from_trader_reports
_build_continue_overrides_from_continue_source_snapshot = (
    _registry_helpers._build_continue_overrides_from_continue_source_snapshot
)
_extract_registry_incumbent_artifact_id = _registry_helpers._extract_registry_incumbent_artifact_id
_extract_bootstrap_incumbent_artifact_id = _registry_helpers._extract_bootstrap_incumbent_artifact_id

_DEFAULT_TRADERS = _runtime_helpers._DEFAULT_TRADERS
_GENERATED_SCHEDULE_DIR = _REPORT_ROOT / "generated_schedules"

RECOVERABLE_HIGH_BUDGET_JSON_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
)

RECOVERABLE_HIGH_BUDGET_RUNTIME_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)
HIGH_BUDGET_PROCESS_BEST_EFFORT_EXCEPTIONS = (
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    AttributeError,
    subprocess.SubprocessError,
)
HIGH_BUDGET_SIGNAL_NAME_EXCEPTIONS = (
    TypeError,
    ValueError,
    AttributeError,
)
HIGH_BUDGET_TOPLEVEL_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
    json.JSONDecodeError,
    subprocess.SubprocessError,
)


def _publish_high_budget_progress_update(*args: Any, **kwargs: Any) -> dict[str, Any]:
    _runtime_helpers.remove_active_training_task = remove_active_training_task
    _runtime_helpers.upsert_active_training_task = upsert_active_training_task
    return _runtime_helpers._publish_high_budget_progress_update(*args, **kwargs)


def _finalize_stale_high_budget_progress(*args: Any, **kwargs: Any) -> dict[str, Any]:
    _runtime_helpers.remove_active_training_task = remove_active_training_task
    _runtime_helpers.upsert_active_training_task = upsert_active_training_task
    return _runtime_helpers._finalize_stale_high_budget_progress(*args, **kwargs)


def _build_high_budget_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    observation_schema_version: str | None,
    formal_repeat_runs: int,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    disable_shadow_reset: bool,
    disable_incumbent_continue: bool,
    base_seed: int = 42,
    pass_index: int = 1,
    pass_seed_stride: int = 0,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    continue_overrides = dict(continue_overrides_by_trader or {})
    pass_seed = int(base_seed) + max(0, int(pass_index) - 1) * int(pass_seed_stride)
    for trader in traders:
        node = out.get(trader)
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        node["formal_repeat_runs"] = int(formal_repeat_runs)
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
        node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
        node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        node["disable_incumbent_continue"] = bool(disable_incumbent_continue)
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        if bool(disable_shadow_reset):
            node["shadow_reset_enabled"] = False
        override = continue_overrides.get(str(trader)) if isinstance(continue_overrides.get(str(trader)), dict) else {}
        if override:
            for key in [
                "force_continue_artifact_id",
                "force_continue_manifest_path",
                "force_continue_source",
                "force_continue_signature",
            ]:
                if key in override:
                    node[key] = override.get(key)
    out["__high_budget_training__"] = {
        "enabled": True,
        "selected_traders": list(traders),
        "formal_repeat_runs": int(formal_repeat_runs),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "base_seed": int(base_seed),
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "pass_seed_stride": int(pass_seed_stride),
        "observation_schema_version": str(observation_schema_version or "").strip(),
        "disable_shadow_reset": bool(disable_shadow_reset),
        "disable_incumbent_continue": bool(disable_incumbent_continue),
        "continue_override_traders": sorted(str(x) for x in continue_overrides.keys()),
        "note": "高预算长跑：默认按 scratch challenger 从零训练，并统一放大正式/冷启动/shadow_reset 的训练预算；如需续训，必须显式打开。",
    }
    return out


def _build_high_budget_pass_schedule(
    *,
    args: argparse.Namespace,
    bid: str,
    base_schedule: dict[str, Any],
    traders: list[str],
    pass_index: int,
    continue_overrides: dict[str, dict[str, Any]],
) -> tuple[Path, dict[str, Any]]:
    generated_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__pass{int(pass_index)}.json"
    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.formal_repeat_runs),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=int(pass_index),
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader=continue_overrides,
    )
    _write_json(generated_schedule_path, derived_schedule)
    return generated_schedule_path, derived_schedule


def _rank_screening_candidate_report(node: dict[str, Any]) -> tuple[int, int, int, float, float, float, float]:
    metrics = node.get("metrics") if isinstance(node.get("metrics"), dict) else {}
    profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
    profitability = _coerce_float(metrics.get("profitability_mean"))
    compare_score = _coerce_float(node.get("compare_score"))
    max_drawdown = _coerce_float(metrics.get("max_drawdown_mean"))
    return (
        1 if bool(node.get("artifact_id")) and bool(node.get("manifest_path")) else 0,
        1 if node.get("quality_gate_passed") is True else 0,
        1 if node.get("evidence_gate_passed") is True else 0,
        float(profitability_after_fee if profitability_after_fee is not None else float("-inf")),
        float(profitability if profitability is not None else float("-inf")),
        float(compare_score if compare_score is not None else float("-inf")),
        float(max_drawdown if max_drawdown is not None else float("-inf")),
    )


def _select_screening_candidates_from_batch(
    *,
    traders: list[str],
    batch_obj: dict[str, Any] | None,
) -> dict[str, Any]:
    result_nodes = batch_obj.get("results_by_trader_type") if isinstance((batch_obj or {}).get("results_by_trader_type"), dict) else {}
    by_trader: dict[str, Any] = {}
    selected_reports: dict[str, dict[str, Any]] = {}
    selected_traders: list[str] = []
    for trader in traders:
        trader_node = result_nodes.get(str(trader)) if isinstance(result_nodes.get(str(trader)), dict) else {}
        repeat_results = trader_node.get("repeat_results") if isinstance(trader_node.get("repeat_results"), list) else []
        best_candidate: dict[str, Any] | None = None
        best_rank: tuple[int, int, int, float, float, float, float] | None = None
        candidates_seen = 0
        for repeat_item in repeat_results:
            if not isinstance(repeat_item, dict):
                continue
            result = repeat_item.get("result") if isinstance(repeat_item.get("result"), dict) else {}
            candidate = _shared_build_repeat_candidate_report_from_training_result(
                trader_type=str(trader),
                result=result,
                continue_source_label="screening_repeat_best_so_far",
            )
            candidate["repeat_index"] = int(repeat_item.get("repeat_index") or 0)
            candidate["repeat_total"] = int(repeat_item.get("repeat_total") or 0)
            candidate["seed"] = int(repeat_item.get("seed") or 0)
            candidate["repeat_selection_mode"] = str(repeat_item.get("repeat_selection_mode") or "")
            candidate["search_signature"] = dict(repeat_item.get("search_signature") or {})
            candidates_seen += 1
            rank = _rank_screening_candidate_report(candidate)
            if best_rank is None or rank >= best_rank:
                best_rank = rank
                best_candidate = dict(candidate)
        if isinstance(best_candidate, dict):
            selected_reports[str(trader)] = dict(best_candidate)
            selected_traders.append(str(trader))
            metrics = best_candidate.get("metrics") if isinstance(best_candidate.get("metrics"), dict) else {}
            by_trader[str(trader)] = {
                "selected": True,
                "run_id": str(best_candidate.get("run_id") or ""),
                "artifact_id": str(best_candidate.get("artifact_id") or ""),
                "manifest_path": str(best_candidate.get("manifest_path") or ""),
                "repeat_index": int(best_candidate.get("repeat_index") or 0),
                "seed": int(best_candidate.get("seed") or 0),
                "repeat_selection_mode": str(best_candidate.get("repeat_selection_mode") or ""),
                "profitability_after_fee": _coerce_float(metrics.get("profitability_after_fee")),
                "profitability_mean": _coerce_float(metrics.get("profitability_mean")),
                "compare_score": _coerce_float(best_candidate.get("compare_score")),
                "quality_gate_passed": best_candidate.get("quality_gate_passed"),
                "evidence_gate_passed": best_candidate.get("evidence_gate_passed"),
                "candidate_count": int(candidates_seen),
            }
        else:
            by_trader[str(trader)] = {
                "selected": False,
                "run_id": "",
                "artifact_id": "",
                "manifest_path": "",
                "repeat_index": 0,
                "seed": 0,
                "repeat_selection_mode": "",
                "profitability_after_fee": None,
                "profitability_mean": None,
                "compare_score": None,
                "quality_gate_passed": None,
                "evidence_gate_passed": None,
                "candidate_count": int(candidates_seen),
            }
    return {
        "selection_policy": "fee_first_v1",
        "selection_policy_summary_line": (
            "筛选口径=先看费后收益，再看平均收益，最后才看 compare_score / 回撤；"
            "人话：先挑更像真钱能留下来的 seed。"
        ),
        "selected_traders": list(selected_traders),
        "missing_traders": [str(trader) for trader in traders if str(trader) not in selected_reports],
        "by_trader": dict(by_trader),
        "selected_reports": dict(selected_reports),
    }


def _run_screening_schedule_once(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    dry_run: bool,
) -> dict[str, Any]:
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(max_parallel_traders)),
    ]
    if str(as_of_date or "").strip():
        command.extend(["--as-of-date", str(as_of_date).strip()])
    if str(observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
    if bool(dry_run):
        command.append("--dry-run")
    proc = subprocess.run(command, capture_output=True, text=True)
    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": str(proc.stdout or "")})
    return {
        "command": list(command),
        "returncode": int(proc.returncode),
        "stdout": str(proc.stdout or ""),
        "stderr": str(proc.stderr or ""),
        "batch_obj": dict(batch_obj),
        "batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
    }


def _build_same_pool_paired_diagnostic_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    observation_schema_version: str | None,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    continue_overrides = dict(continue_overrides_by_trader or {})
    for trader in traders:
        node = out.get(str(trader))
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        node["formal_repeat_runs"] = 1
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
        node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
        node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        node["shadow_reset_enabled"] = False
        node["registry_write_enabled"] = False
        node["request_source"] = "tool.run_rl_high_budget_training"
        node["request_purpose"] = "same_pool_paired_control"
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        override = continue_overrides.get(str(trader)) if isinstance(continue_overrides.get(str(trader)), dict) else {}
        for key in [
            "force_continue_artifact_id",
            "force_continue_manifest_path",
            "force_continue_source",
            "force_continue_signature",
        ]:
            if key in override:
                node[key] = override.get(key)
    out["__schedule_meta__"] = {
        "diagnostic_only": True,
        "diagnostic_kind": "same_pool_paired_control",
        "do_not_use_for_regular_weekly_training": True,
        "tool": "run_rl_high_budget_training",
        "registry_write_enabled": False,
    }
    out["__paired_same_pool_diagnostic__"] = {
        "enabled": True,
        "traders": list(traders),
        "registry_write_enabled": False,
        "note": "facts-only：仅用于 same_pool 控制变量对照，不得写正式冠军表，也不得作为正式晋级成绩。",
    }
    return out


def _run_paired_same_pool_diagnostic_once(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    reuse_selection_run_ids_by_trader: dict[str, str],
    compare_baseline_run_ids_by_trader: dict[str, str],
    dry_run: bool,
) -> dict[str, Any]:
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(max_parallel_traders)),
        "--allow-diagnostic-schedule",
    ]
    if str(as_of_date or "").strip():
        command.extend(["--as-of-date", str(as_of_date).strip()])
    if str(observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(observation_schema_version).strip()])
    if reuse_selection_run_ids_by_trader:
        mapping = ",".join(f"{str(k)}={str(v)}" for k, v in sorted(reuse_selection_run_ids_by_trader.items()) if str(v).strip())
        if mapping:
            command.extend(["--reuse-selection-from-run-id", mapping])
    if compare_baseline_run_ids_by_trader:
        mapping = ",".join(f"{str(k)}={str(v)}" for k, v in sorted(compare_baseline_run_ids_by_trader.items()) if str(v).strip())
        if mapping:
            command.extend(["--compare-baseline-run-id", mapping])
    if bool(dry_run):
        command.append("--dry-run")
    proc = subprocess.run(command, capture_output=True, text=True)
    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": str(proc.stdout or "")})
    return {
        "command": list(command),
        "returncode": int(proc.returncode),
        "stdout": str(proc.stdout or ""),
        "stderr": str(proc.stderr or ""),
        "batch_obj": dict(batch_obj),
        "batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
    }


def _summarize_paired_same_pool_diagnostic_batch(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    _runtime_helpers._load_manifest_metadata = _load_manifest_metadata
    return _runtime_helpers._summarize_paired_same_pool_diagnostic_batch(*args, **kwargs)


def _build_paired_same_pool_diagnostic_run_update(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    _runtime_helpers._load_manifest_metadata = _load_manifest_metadata
    return _runtime_helpers._build_paired_same_pool_diagnostic_run_update(*args, **kwargs)


def _build_pass_trader_reports(
    *args: Any,
    **kwargs: Any,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    original_extract_child_batch_payload = _runtime_helpers._extract_child_batch_payload
    original_load_manifest_metadata = _runtime_helpers._load_manifest_metadata
    original_load_monthly_return_summary_for_trader = _runtime_helpers._load_monthly_return_summary_for_trader
    original_build_rl_evaluation_p1_facts = _runtime_helpers.build_rl_evaluation_p1_facts
    original_extract_registry_incumbent_artifact_id = _runtime_helpers._extract_registry_incumbent_artifact_id
    original_extract_bootstrap_incumbent_artifact_id = _runtime_helpers._extract_bootstrap_incumbent_artifact_id
    try:
        _runtime_helpers._extract_child_batch_payload = _extract_child_batch_payload
        _runtime_helpers._load_manifest_metadata = _load_manifest_metadata
        _runtime_helpers._load_monthly_return_summary_for_trader = _load_monthly_return_summary_for_trader
        _runtime_helpers.build_rl_evaluation_p1_facts = build_rl_evaluation_p1_facts
        _runtime_helpers._extract_registry_incumbent_artifact_id = _extract_registry_incumbent_artifact_id
        _runtime_helpers._extract_bootstrap_incumbent_artifact_id = _extract_bootstrap_incumbent_artifact_id
        return _runtime_helpers._build_pass_trader_reports(*args, **kwargs)
    finally:
        _runtime_helpers._extract_child_batch_payload = original_extract_child_batch_payload
        _runtime_helpers._load_manifest_metadata = original_load_manifest_metadata
        _runtime_helpers._load_monthly_return_summary_for_trader = original_load_monthly_return_summary_for_trader
        _runtime_helpers.build_rl_evaluation_p1_facts = original_build_rl_evaluation_p1_facts
        _runtime_helpers._extract_registry_incumbent_artifact_id = original_extract_registry_incumbent_artifact_id
        _runtime_helpers._extract_bootstrap_incumbent_artifact_id = original_extract_bootstrap_incumbent_artifact_id


def _build_trader_report(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    original_load_manifest_metadata = _runtime_helpers._load_manifest_metadata
    original_load_monthly_return_summary_for_trader = _runtime_helpers._load_monthly_return_summary_for_trader
    original_build_rl_evaluation_p1_facts = _runtime_helpers.build_rl_evaluation_p1_facts
    original_extract_registry_incumbent_artifact_id = _runtime_helpers._extract_registry_incumbent_artifact_id
    original_extract_bootstrap_incumbent_artifact_id = _runtime_helpers._extract_bootstrap_incumbent_artifact_id
    try:
        _runtime_helpers._load_manifest_metadata = _load_manifest_metadata
        _runtime_helpers._load_monthly_return_summary_for_trader = _load_monthly_return_summary_for_trader
        _runtime_helpers.build_rl_evaluation_p1_facts = build_rl_evaluation_p1_facts
        _runtime_helpers._extract_registry_incumbent_artifact_id = _extract_registry_incumbent_artifact_id
        _runtime_helpers._extract_bootstrap_incumbent_artifact_id = _extract_bootstrap_incumbent_artifact_id
        return _runtime_helpers._build_trader_report(*args, **kwargs)
    finally:
        _runtime_helpers._load_manifest_metadata = original_load_manifest_metadata
        _runtime_helpers._load_monthly_return_summary_for_trader = original_load_monthly_return_summary_for_trader
        _runtime_helpers.build_rl_evaluation_p1_facts = original_build_rl_evaluation_p1_facts
        _runtime_helpers._extract_registry_incumbent_artifact_id = original_extract_registry_incumbent_artifact_id
        _runtime_helpers._extract_bootstrap_incumbent_artifact_id = original_extract_bootstrap_incumbent_artifact_id


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="标准化执行 RL 高预算长跑训练并输出固定验收报告")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--formal-repeat-runs", type=int, default=1)
    parser.add_argument("--stage1-timesteps", type=int, default=1000000)
    parser.add_argument("--stage2-timesteps", type=int, default=400000)
    parser.add_argument("--eval-episodes", type=int, default=20)
    parser.add_argument("--max-parallel-traders", type=int, default=4)
    parser.add_argument("--sequential-passes", type=int, default=1)
    parser.add_argument("--base-seed", type=int, default=42)
    parser.add_argument("--pass-seed-stride", type=int, default=1000)
    parser.add_argument("--screening-formal-repeat-runs", type=int, default=0)
    parser.add_argument("--screening-stage1-timesteps", type=int, default=0)
    parser.add_argument("--screening-stage2-timesteps", type=int, default=0)
    parser.add_argument("--screening-eval-episodes", type=int, default=0)
    parser.add_argument("--paired-same-pool-diagnostic", action="store_true")
    parser.add_argument("--disable-shadow-reset", action="store_true", default=True)
    parser.add_argument("--enable-shadow-reset", dest="disable_shadow_reset", action="store_false")
    parser.add_argument("--disable-incumbent-continue", action="store_true", default=True)
    parser.add_argument("--allow-incumbent-continue", dest="disable_incumbent_continue", action="store_false")
    parser.add_argument("--require-continue-source", action="store_true")
    parser.add_argument("--allow-index-daily-attention", action="store_true")
    parser.add_argument("--allow-selector-quality-risk", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def _build_high_budget_inner_training_command(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
) -> list[str]:
    mode = "formal"
    if _selected_reward_candidate_traders_requiring_regression(
        sched=derived_schedule if isinstance(derived_schedule, dict) else {},
        traders=traders,
    ):
        mode = "regression"
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        mode,
        "--device",
        str(args.device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(args.max_parallel_traders)),
    ]
    if str(args.as_of_date or "").strip():
        command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
    if bool(args.dry_run):
        command.append("--dry-run")
    return command


def _run_high_budget_screening_stage(
    *,
    args: argparse.Namespace,
    bid: str,
    base_schedule: dict[str, Any],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    traders: list[str],
    screening_requested: bool,
    screening_enabled: bool,
    screening_profile: dict[str, Any],
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], int | None]:
    screening_summary: dict[str, Any] = _build_initial_screening_summary(
        screening_requested=screening_requested,
        screening_enabled=screening_enabled,
        screening_profile=screening_profile,
        dry_run=bool(args.dry_run),
        traders=traders,
    )
    initial_continue_overrides: dict[str, dict[str, Any]] = {}
    screening_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__screening.json"
    if not screening_enabled:
        return screening_summary, initial_continue_overrides, None

    screening_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.screening_formal_repeat_runs),
        stage1_timesteps=int(args.screening_stage1_timesteps),
        stage2_timesteps=int(args.screening_stage2_timesteps),
        eval_episodes=int(args.screening_eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=1,
        pass_seed_stride=0,
        continue_overrides_by_trader={},
    )
    _write_json(screening_schedule_path, screening_schedule)
    screening_summary["generated_schedule_path"] = str(screening_schedule_path.as_posix())
    if bool(args.dry_run):
        screening_summary["status"] = "dry_run_planned"
        return screening_summary, initial_continue_overrides, None

    screening_run = _run_screening_schedule_once(
        device=str(args.device),
        generated_schedule_path=screening_schedule_path,
        traders=traders,
        seed=int(args.base_seed),
        max_parallel_traders=int(args.max_parallel_traders),
        as_of_date=str(args.as_of_date or "").strip(),
        observation_schema_version=str(args.observation_schema_version or "").strip(),
        dry_run=bool(args.dry_run),
    )
    screening_summary["command"] = list(screening_run.get("command") or [])
    screening_summary["inner_batch_result_path"] = str(screening_run.get("batch_result_path") or "")
    screening_batch_obj = (
        screening_run.get("batch_obj") if isinstance(screening_run.get("batch_obj"), dict) else {}
    )
    screening_summary["inner_batch_id"] = str(screening_batch_obj.get("batch_id") or "")
    if int(screening_run.get("returncode") or 0) != 0:
        report = _build_screening_failure_report(
            bid=bid,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            status="failed",
            reason="screening_batch_command_failed",
            screening_extra={
                "status": "failed",
                "execution": {
                    "returncode": int(screening_run.get("returncode") or 0),
                    "stdout": str(screening_run.get("stdout") or ""),
                    "stderr": str(screening_run.get("stderr") or ""),
                },
            },
        )
        report_path = _persist_high_budget_report(bid=bid, report=report)
        _print_terminal_summary(
            {"status": "failed", "reason": "screening_batch_command_failed", "report_path": str(report_path.as_posix())}
        )
        return screening_summary, initial_continue_overrides, int(screening_run.get("returncode") or 1)

    screening_status = str(screening_batch_obj.get("status") or "blocked").strip().lower()
    if screening_status in {"skipped", "blocked", "failed"}:
        report = _build_screening_failure_report(
            bid=bid,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            status=screening_status,
            reason=str(screening_batch_obj.get("reason") or "screening_inner_batch_not_success"),
            screening_extra={
                "status": screening_status,
                "inner_batch": dict(screening_batch_obj),
            },
        )
        report_path = _persist_high_budget_report(bid=bid, report=report)
        _print_terminal_summary(
            {"status": screening_status, "reason": str(report.get("reason") or ""), "report_path": str(report_path.as_posix())}
        )
        return screening_summary, initial_continue_overrides, 2

    screening_selection = _select_screening_candidates_from_batch(
        traders=traders,
        batch_obj=screening_batch_obj,
    )
    initial_continue_overrides = _build_continue_overrides_from_trader_reports(
        trader_reports=dict(screening_selection.get("selected_reports") or {}),
    )
    screening_summary.update(
        {
            "status": "completed",
            "selected_traders": list(screening_selection.get("selected_traders") or []),
            "missing_traders": list(screening_selection.get("missing_traders") or []),
            "by_trader": dict(screening_selection.get("by_trader") or {}),
            "selected_count": int(len(screening_selection.get("selected_traders") or [])),
        }
    )
    return screening_summary, initial_continue_overrides, None


def main() -> int:
    args = _build_parser().parse_args()
    screening_requested, screening_enabled, screening_profile = _build_screening_profile_from_args(args)
    if screening_requested and not screening_enabled:
        report = {
            "status": "blocked",
            "facts_only": True,
            "tool": "run_rl_high_budget_training",
            "reason": "invalid_screening_profile",
            "message": (
                "启用低预算多 seed 筛选时，必须同时提供 "
                "`--screening-formal-repeat-runs(>=2)`、`--screening-stage1-timesteps`、"
                "`--screening-stage2-timesteps`、`--screening-eval-episodes`。"
            ),
            "screening": dict(screening_profile),
        }
        _write_json_with_aliases(
            _MANUAL_COMPAT_REPORT_LAST_PATH,
            report,
            _REPORT_LAST_PATH,
        )
        _print_terminal_summary(report)
        return 2

    bid = uuid.uuid4().hex[:12]
    traders = _normalize_traders(args.trader_types)
    receipt_id = f"rl_high_budget_training_{bid}"
    base_schedule_path = Path(str(args.base_schedule_path))
    base_schedule = _read_json(base_schedule_path)
    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.formal_repeat_runs),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=1,
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader={},
    )
    _GENERATED_SCHEDULE_DIR.mkdir(parents=True, exist_ok=True)
    generated_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__pass1.json"

    coverage = _collect_local_index_daily_coverage(dataset_dir=Path("trad_data/unified/raw/index/daily"))
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date=str(args.as_of_date or "").strip())
    market_env_targets = _collect_market_env_cache_targets(schedule=derived_schedule, traders=traders)
    market_env_preflight = ensure_active_market_env_daily_facts_ready(
        index_symbols=list(market_env_targets.get("index_symbols") or ["000001.SH"]),
        as_of_date=str(args.as_of_date or "").strip() or None,
        lookback_days=int(market_env_targets.get("lookback_days") or 120),
        allow_refresh=not bool(args.dry_run),
    )
    plan_input_consistency_preflight = _ensure_latest_trading_plan_input_consistency(
        trader_types=list(traders),
        allow_refresh=not bool(args.dry_run),
    )
    selector_quality_quickcheck = _build_stock_selection_quality_quickcheck(
        trader_types=list(traders),
    )
    registry_before = _load_registry_snapshot()
    bootstrap_registry_before = _load_bootstrap_registry_snapshot()
    continue_source_snapshot = _build_continue_source_snapshot(
        registry=registry_before,
        bootstrap_registry=bootstrap_registry_before,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip(),
    )
    blocked_continue_traders = sorted(
        trader
        for trader, node in continue_source_snapshot.items()
        if not bool((node or {}).get("compatible"))
    )
    _write_json(generated_schedule_path, derived_schedule)

    if str(preflight.get("status") or "") != "ready" and not bool(args.allow_index_daily_attention):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="index_daily_not_ready",
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="index_daily_not_ready",
            last_event="index_daily_not_ready",
            last_event_detail={"preflight": dict(preflight)},
            started_at_utc="",
            current_pass_index=None,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={
                "preflight": dict(preflight),
                "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
            },
            emit_receipt=True,
            emit_summary=True,
        )

    if bool(plan_input_consistency_preflight.get("blocked")):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason=str(plan_input_consistency_preflight.get("reason") or "stale_plan_inputs_after_refresh"),
            message=str(plan_input_consistency_preflight.get("summary_line") or ""),
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason=str(report.get("reason") or ""),
            last_event="blocked",
            last_event_detail={"reason": str(report.get("reason") or "")},
            started_at_utc=_utc_now_iso(),
            current_pass_index=1,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
        )

    if bool(selector_quality_quickcheck.get("stop_training_recommended")) and not bool(args.allow_selector_quality_risk):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="selector_quality_pause_recommended",
            message=str(selector_quality_quickcheck.get("summary_line") or ""),
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
            extra_fields={"override_hint": "--allow-selector-quality-risk"},
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="selector_quality_pause_recommended",
            last_event="selector_quality_pause_recommended",
            last_event_detail={"summary_line": str(selector_quality_quickcheck.get("summary_line") or "")},
            started_at_utc=_utc_now_iso(),
            current_pass_index=1,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={
                "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
            },
            emit_receipt=True,
            emit_summary=True,
        )

    if bool(args.require_continue_source) and blocked_continue_traders:
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="continue_source_not_ready",
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
            extra_fields={
                "continue_source_preflight": {
                "required": True,
                "requested_observation_schema_version": str(args.observation_schema_version or ""),
                "blocked_traders": list(blocked_continue_traders),
                "traders": dict(continue_source_snapshot),
                },
            },
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="continue_source_not_ready",
            last_event="continue_source_not_ready",
            last_event_detail={"blocked_traders": list(blocked_continue_traders)},
            started_at_utc="",
            current_pass_index=None,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={"blocked_traders": list(blocked_continue_traders)},
            emit_receipt=True,
            emit_summary=True,
        )

    paired_same_pool_diagnostic_summary: dict[str, Any] = _build_initial_paired_same_pool_diagnostic_summary(
        requested=bool(args.paired_same_pool_diagnostic),
        dry_run=bool(args.dry_run),
    )
    screening_summary, initial_continue_overrides, screening_exit_code = _run_high_budget_screening_stage(
        args=args,
        bid=bid,
        base_schedule=base_schedule,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        screening_requested=screening_requested,
        screening_enabled=screening_enabled,
        screening_profile=screening_profile,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        selector_quality_quickcheck=selector_quality_quickcheck,
    )
    if screening_exit_code is not None:
        return int(screening_exit_code)

    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.formal_repeat_runs),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=1,
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader=initial_continue_overrides,
    )
    _write_json(generated_schedule_path, derived_schedule)

    command = _build_high_budget_inner_training_command(
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=int(args.base_seed),
    )

    run_started_at = _utc_now()
    run_started_at_utc = run_started_at.isoformat().replace("+00:00", "Z")
    total_units = max(1, len(traders) * max(1, int(args.sequential_passes)))
    progress_state = {
        "completed_units": 0,
        "completed_traders": [],
        "active_traders": [],
        "current_pass_index": None,
        "last_completed_trader": "",
        "last_event": "initialized",
        "last_event_detail": {},
    }
    active_proc: subprocess.Popen[str] | None = None
    previous_signal_handlers: list[tuple[signal.Signals, Any]] = []

    def _terminate_active_proc() -> None:
        nonlocal active_proc
        proc = active_proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5.0)
        except HIGH_BUDGET_PROCESS_BEST_EFFORT_EXCEPTIONS:
            pass
        finally:
            active_proc = None

    def _raise_interrupt_from_signal(signum: int, _frame: Any) -> None:
        try:
            signal_name = signal.Signals(signum).name
        except HIGH_BUDGET_SIGNAL_NAME_EXCEPTIONS:
            signal_name = f"signal_{signum}"
        raise KeyboardInterrupt(f"received_{signal_name}")

    for signum in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if signum is None:
            continue
        try:
            previous_signal_handlers.append((signum, signal.getsignal(signum)))
            signal.signal(signum, _raise_interrupt_from_signal)
        except (OSError, RuntimeError, ValueError):
            continue

    def _update_progress(
        *,
        status: str,
        current_pass_index: int | None = None,
        active_traders: list[str] | None = None,
        last_completed_trader: str | None = None,
        last_event: str | None = None,
        last_event_detail: dict[str, Any] | None = None,
        completed_units_override: int | None = None,
        eta_seconds_override: float | None = None,
        effective_max_parallel_traders_override: int | None = None,
        report_path: str = "",
        reason: str = "",
        finished_at_utc: str = "",
    ) -> None:
        _publish_high_budget_progress_update(
            bid=bid,
            status=status,
            traders=traders,
            args=args,
            progress_state=progress_state,
            run_started_at=run_started_at,
            run_started_at_utc=run_started_at_utc,
            total_units=total_units,
            current_pass_index=current_pass_index,
            active_traders=active_traders,
            last_completed_trader=last_completed_trader,
            last_event=last_event,
            last_event_detail=last_event_detail,
            completed_units_override=completed_units_override,
            eta_seconds_override=eta_seconds_override,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            report_path=report_path,
            reason=reason,
            finished_at_utc=finished_at_utc,
        )

    _update_progress(
        status="running",
        current_pass_index=1,
        active_traders=[],
        last_event="preflight_passed",
        last_event_detail={
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "total_units": int(total_units),
        },
    )

    _write_high_budget_receipt(
        receipt_id=receipt_id,
        stage="start",
        payload={
            "batch_id": bid,
            "trader_types": list(traders),
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "base_schedule_path": str(base_schedule_path.as_posix()),
            "command": list(command),
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
            "screening": dict(screening_summary),
            "paired_same_pool_diagnostic": dict(paired_same_pool_diagnostic_summary),
            "profile": _build_high_budget_report_profile_from_args(args),
            "continue_source_preflight": {
                "required": bool(args.require_continue_source),
                "requested_observation_schema_version": str(args.observation_schema_version or ""),
                "blocked_traders": list(blocked_continue_traders),
                "traders": dict(continue_source_snapshot),
            },
        },
    )
    last_pass_trader_reports: dict[str, dict[str, Any]] = {}
    best_pass_trader_reports: dict[str, dict[str, Any]] = {}
    pass_reports: list[dict[str, Any]] = []
    final_execution: dict[str, Any] = {}
    registry_after = dict(registry_before)
    bootstrap_registry_after = dict(bootstrap_registry_before)
    pass_schedule_paths: list[str] = [str(generated_schedule_path.as_posix())]
    try:
        for pass_index in range(1, max(1, int(args.sequential_passes)) + 1):
            progress_state["current_pass_index"] = int(pass_index)
            continue_overrides = dict(initial_continue_overrides) if pass_index == 1 else {}
            pass_seed = int(args.base_seed) + max(0, int(pass_index) - 1) * int(args.pass_seed_stride)
            if pass_index > 1:
                continue_overrides = _build_continue_overrides_from_trader_reports(
                    trader_reports=best_pass_trader_reports,
                )
                generated_schedule_path, derived_schedule = _build_high_budget_pass_schedule(
                    args=args,
                    bid=bid,
                    base_schedule=base_schedule,
                    traders=traders,
                    pass_index=int(pass_index),
                    continue_overrides=continue_overrides,
                )
                pass_schedule_paths.append(str(generated_schedule_path.as_posix()))
                command = _build_high_budget_inner_training_command(
                    args=args,
                    derived_schedule=derived_schedule,
                    generated_schedule_path=generated_schedule_path,
                    traders=traders,
                    seed=int(pass_seed),
                )
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_started",
                last_event_detail={
                    "pass_index": int(pass_index),
                    "pass_seed": int(pass_seed),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "continue_override_traders": sorted(list(continue_overrides.keys())),
                    "continue_override_source": "best_so_far_pass",
                    "continue_override_artifacts": {
                        trader: str((continue_overrides.get(trader) or {}).get("force_continue_artifact_id") or "")
                        for trader in sorted(continue_overrides.keys())
                    },
                },
            )

            completed_before_pass = int(progress_state["completed_units"] or 0)
            active_proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            last_child_sync_monotonic = 0.0
            while True:
                returncode = active_proc.poll()
                now_monotonic = time.monotonic()
                if now_monotonic - last_child_sync_monotonic >= 10.0:
                    child_task = _find_matching_active_formal_batch_task(
                        schedule_path=str(generated_schedule_path.as_posix()),
                    )
                    if child_task:
                        child_progress_update = _build_high_budget_child_progress_update(
                            child_task=child_task,
                            pass_index=int(pass_index),
                            completed_before_pass=int(completed_before_pass),
                            traders_per_pass=len(traders),
                            total_units=total_units,
                            fallback_max_parallel_traders=int(args.max_parallel_traders),
                        )
                        _update_progress(
                            status="running",
                            current_pass_index=int(pass_index),
                            active_traders=list(child_progress_update.get("active_traders") or []),
                            last_event=str(child_progress_update.get("last_event") or ""),
                            last_event_detail=dict(child_progress_update.get("last_event_detail") or {}),
                            completed_units_override=int(child_progress_update.get("completed_units_override") or 0),
                            eta_seconds_override=child_progress_update.get("eta_seconds_override"),
                            effective_max_parallel_traders_override=int(
                                child_progress_update.get("effective_max_parallel_traders_override")
                                or args.max_parallel_traders
                            ),
                        )
                    last_child_sync_monotonic = now_monotonic
                if returncode is not None:
                    break
                time.sleep(1.0)
            proc = active_proc
            stdout, stderr = proc.communicate()
            active_proc = None
            if int(proc.returncode) != 0:
                report = _build_high_budget_pass_failure_report(
                    status="failed",
                    bid=bid,
                    reason="batch_command_failed",
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                    execution={
                        "returncode": int(proc.returncode),
                        "stdout": str(stdout or ""),
                        "stderr": str(stderr or ""),
                        "requested_max_parallel_traders": int(args.max_parallel_traders),
                    },
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason="batch_command_failed",
                    status="failed",
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="batch_command_failed",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "returncode": int(proc.returncode),
                    },
                    exit_code=int(proc.returncode) or 1,
                    emit_receipt=True,
                )
            batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": str(stdout or "")})
            if str(batch_obj.get("status") or "").strip().lower() in {"skipped", "blocked", "failed"}:
                report = _build_high_budget_pass_failure_report(
                    status=str(batch_obj.get("status") or "blocked"),
                    bid=bid,
                    reason=str(batch_obj.get("reason") or "inner_batch_not_success"),
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                    inner_batch_result_path=batch_result_path if isinstance(batch_result_path, Path) else None,
                    inner_batch=batch_obj,
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason=str(batch_obj.get("reason") or "inner_batch_not_success"),
                    status=str(batch_obj.get("status") or "blocked"),
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="inner_batch_not_success",
                    last_event_detail={"pass_index": int(pass_index), "reason": str(batch_obj.get("reason") or "")},
                    exit_code=2,
                    emit_summary=True,
                )
            registry_after = _load_registry_snapshot()
            bootstrap_registry_after = _load_bootstrap_registry_snapshot()
            last_pass_trader_reports, inner_batches = _build_pass_trader_reports(
                traders=traders,
                batch_obj=batch_obj,
                batch_result_path=batch_result_path,
                command=command,
                returncode=int(proc.returncode),
                registry_before=registry_before,
                registry_after=registry_after,
                bootstrap_registry_before=bootstrap_registry_before,
                bootstrap_registry_after=bootstrap_registry_after,
            )
            best_pass_trader_reports = _merge_best_trader_reports(
                current_best=best_pass_trader_reports,
                candidate_reports=last_pass_trader_reports,
            )
            non_continue_traders = sorted(
                trader
                for trader, node in last_pass_trader_reports.items()
                if str((node or {}).get("training_mode") or "") != "self_bootstrap_continue"
            )
            pass_reports.append(
                _build_high_budget_pass_report_entry(
                    pass_index=int(pass_index),
                    pass_seed=int(pass_seed),
                    continue_overrides=continue_overrides,
                    generated_schedule_path=generated_schedule_path,
                    batch_obj=batch_obj,
                    inner_batches=inner_batches,
                    trader_reports=last_pass_trader_reports,
                    non_continue_traders=non_continue_traders,
                    max_parallel_traders=int(args.max_parallel_traders),
                )
            )
            progress_state["completed_units"] = int(progress_state["completed_units"]) + int(len(traders))
            for trader_name in traders:
                if str(trader_name) not in progress_state["completed_traders"]:
                    progress_state["completed_traders"].append(str(trader_name))
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_completed",
                last_event_detail={
                    "pass_index": int(pass_index),
                    "all_self_bootstrap_continue": not bool(non_continue_traders),
                    "non_continue_traders": list(non_continue_traders),
                    "pass_seed": int(pass_seed),
                    "pass_wall_seconds": float((pass_reports[-1].get("execution") or {}).get("wall_seconds") or 0.0),
                },
            )
            final_execution = dict(batch_obj.get("execution") or {})
            registry_before = dict(registry_after)
            bootstrap_registry_before = dict(bootstrap_registry_after)
            if bool(args.require_continue_source) and not bool(args.dry_run) and non_continue_traders:
                report = _build_high_budget_pass_failure_report(
                    status="failed",
                    bid=bid,
                    reason="continue_training_not_used",
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason="continue_training_not_used",
                    status="failed",
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="continue_training_not_used",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "non_continue_traders": list(non_continue_traders),
                    },
                    exit_code=3,
                    receipt_payload_extra={"non_continue_traders": list(non_continue_traders)},
                    emit_receipt=True,
                    emit_summary=True,
                )
        trader_reports = dict(last_pass_trader_reports)
        inner_batches = list((pass_reports[-1] or {}).get("inner_batches") or []) if pass_reports else []
        if bool(args.paired_same_pool_diagnostic):
            available_compare_run_ids = {
                str(trader): str((node or {}).get("run_id") or "").strip()
                for trader, node in trader_reports.items()
                if str((node or {}).get("run_id") or "").strip()
            }
            diagnostic_traders = sorted(available_compare_run_ids.keys())
            paired_same_pool_diagnostic_summary["available_traders"] = list(diagnostic_traders)
            paired_same_pool_diagnostic_summary["missing_traders"] = [
                str(trader) for trader in traders if str(trader) not in diagnostic_traders
            ]
            if diagnostic_traders:
                diagnostic_start_overrides = (
                    dict(initial_continue_overrides)
                    if initial_continue_overrides
                    else _build_continue_overrides_from_continue_source_snapshot(
                        continue_source_snapshot=continue_source_snapshot,
                        traders=diagnostic_traders,
                    )
                )
                diagnostic_schedule = _build_same_pool_paired_diagnostic_schedule(
                    base_schedule=base_schedule,
                    traders=diagnostic_traders,
                    observation_schema_version=str(args.observation_schema_version or "").strip() or None,
                    stage1_timesteps=int(args.stage1_timesteps),
                    stage2_timesteps=int(args.stage2_timesteps),
                    eval_episodes=int(args.eval_episodes),
                    continue_overrides_by_trader=diagnostic_start_overrides,
                )
                diagnostic_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__paired_same_pool.json"
                _write_json(diagnostic_schedule_path, diagnostic_schedule)
                paired_same_pool_diagnostic_summary["generated_schedule_path"] = str(diagnostic_schedule_path.as_posix())
                paired_same_pool_diagnostic_summary["start_source"] = (
                    "screening_selected_candidate" if initial_continue_overrides else "original_continue_source"
                )
                if bool(args.dry_run):
                    paired_same_pool_diagnostic_summary["status"] = "dry_run_planned"
                else:
                    diagnostic_run = _run_paired_same_pool_diagnostic_once(
                        device=str(args.device),
                        generated_schedule_path=diagnostic_schedule_path,
                        traders=diagnostic_traders,
                        seed=int(args.base_seed),
                        max_parallel_traders=int(args.max_parallel_traders),
                        as_of_date=str(args.as_of_date or "").strip(),
                        observation_schema_version=str(args.observation_schema_version or "").strip(),
                        reuse_selection_run_ids_by_trader=dict(available_compare_run_ids),
                        compare_baseline_run_ids_by_trader=dict(available_compare_run_ids),
                        dry_run=bool(args.dry_run),
                    )
                    paired_same_pool_diagnostic_summary.update(
                        _build_paired_same_pool_diagnostic_run_update(
                            diagnostic_run=diagnostic_run,
                            diagnostic_traders=diagnostic_traders,
                            compare_baseline_run_ids_by_trader=dict(available_compare_run_ids),
                            reuse_selection_run_ids_by_trader=dict(available_compare_run_ids),
                        )
                    )
            else:
                paired_same_pool_diagnostic_summary["status"] = "skipped_no_available_formal_run"
        per_trader_min_profile, training_schedule_profile_audit = _build_per_trader_min_profile_summary(
            sched=derived_schedule if isinstance(derived_schedule, dict) else {},
            traders=traders,
            base_seed=int(args.base_seed),
            pass_seed_stride=int(args.pass_seed_stride),
        )
        report = _build_high_budget_success_report(
            bid=bid,
            args=args,
            run_started_at_utc=run_started_at_utc,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            pass_schedule_paths=pass_schedule_paths,
            inner_batches=inner_batches,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            paired_same_pool_diagnostic_summary=paired_same_pool_diagnostic_summary,
            blocked_continue_traders=blocked_continue_traders,
            continue_source_snapshot=continue_source_snapshot,
            final_execution=final_execution,
            pass_reports=pass_reports,
            training_schedule_profile_audit=training_schedule_profile_audit,
            per_trader_min_profile=per_trader_min_profile,
            trader_reports=trader_reports,
            registry_after=registry_after,
            command=command,
        )
        report_path = _persist_high_budget_report(bid=bid, report=report)
        _update_progress(
            status="success",
            current_pass_index=max(1, int(args.sequential_passes)),
            active_traders=[],
            last_event="batch_finished",
            last_event_detail={
                "acceptance_summary": dict(report.get("acceptance_summary") or {}),
            },
            report_path=str(report_path.as_posix()),
            finished_at_utc=_utc_now_iso(),
        )

        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="finish",
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "inner_batch_result_path": str(inner_batches[0].get("inner_batch_result_path") or "") if len(inner_batches) == 1 else "",
                "acceptance_summary": dict(report.get("acceptance_summary") or {}),
            },
        )
        _print_terminal_summary({"status": "success", "batch_id": bid, "report_path": str(report_path.as_posix())})
        return 0
    except KeyboardInterrupt as exc:
        _terminate_active_proc()
        _finalize_stale_high_budget_progress(
            bid=bid,
            traders=traders,
            args=args,
            progress_state=progress_state,
            run_started_at=run_started_at,
            run_started_at_utc=run_started_at_utc,
            total_units=total_units,
            status="terminated",
            last_event="termination_requested",
            reason="terminated_by_signal_or_keyboard_interrupt",
            last_event_detail={"message": str(exc or "terminated")},
        )
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "reason": "terminated_by_signal_or_keyboard_interrupt",
                "message": str(exc or "terminated"),
            },
        )
        _print_terminal_summary(
            {
                "status": "terminated",
                "batch_id": bid,
                "reason": "terminated_by_signal_or_keyboard_interrupt",
            }
        )
        return 130
    except HIGH_BUDGET_TOPLEVEL_EXCEPTIONS as exc:
        _terminate_active_proc()
        _finalize_stale_high_budget_progress(
            bid=bid,
            traders=traders,
            args=args,
            progress_state=progress_state,
            run_started_at=run_started_at,
            run_started_at_utc=run_started_at_utc,
            total_units=total_units,
            status="failed",
            last_event="runtime_exception",
            reason="runtime_exception",
            last_event_detail={
                "error_type": type(exc).__name__,
                "error_message": str(exc or ""),
            },
        )
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "reason": "runtime_exception",
                "error_type": type(exc).__name__,
                "error_message": str(exc or ""),
            },
        )
        raise
    finally:
        for signum, handler in reversed(previous_signal_handlers):
            try:
                signal.signal(signum, handler)
            except (OSError, RuntimeError, ValueError):
                continue
        try:
            remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))
        except RECOVERABLE_HIGH_BUDGET_RUNTIME_EXCEPTIONS:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
