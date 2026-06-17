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
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.rl_formal_batch_runner import ResidualTrainingProcessesError, run_trader_batches
from zinfra.utils.process_lock import try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
from zservices.training.rl_training_runtime import (  # type: ignore[attr-defined]
    _build_training_repeat_plan,
    _filter_symbols_for_local_d1_features,
    _is_rl_training_prepared_cache_on_slow_filesystem,
    _load_candidate_pool,
    _load_ohlcv_df,
    _load_universe_symbols_from_local_daily_dir,
    _load_universe_symbols_from_stock_pool,
    _resolve_observation_profile,
    _resolve_symbol_daily_dir,
    _restrict_symbols_to_formal_universe,
    _summarize_training_repeat_results,
    run_scheduled_trader_rl_training_job,
)
from zservices.training.rl_training_runtime_schedule import (
    build_continue_overrides_from_candidate_reports,
    build_repeat_candidate_report_from_training_result,
    build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature,
    merge_best_repeat_candidate_reports,
)
from zservices.training.training_activity_runtime import (
    remove_active_training_task,
    upsert_active_training_task as _upsert_active_training_task,
)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_OPTIMIZATION_LANES = {"baseline", "algo_tune", "reward_candidate"}
_FORMALIZED_REWARD_CANDIDATE_PACK_IDS = {
    "stable_reward_regression_v2",
    "trend_reward_regression_v1",
    "opportunistic_reward_regression_v2a1",
    "explorer_reward_regression_v1_1",
}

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

_REWARD_CANDIDATE_PACK_PRESETS: dict[str, dict[str, Any]] = {
    "trend_stop_loss_decisive_v1": {
        "target_trader": "trend",
        "goal": "让趋势腿在止损区更快去风险，不再拖着亏损单犹豫。",
        "primary_knobs": [
            "risk_pressure_reward_scale",
            "holding_count_penalty_coef",
        ],
        "acceptance_focus": [
            "stop_loss_de_risk_rate 上升",
            "stop_loss_adding_risk_rate 下降",
            "20d/60d 费后真钱不恶化",
        ],
        "summary_line": "目标=趋势腿止损更果断｜先看止损区去风险是否变快，再看20d/60d真钱是否守住",
    },
    "trend_reward_candidate_v1": {
        "target_trader": "trend",
        "goal": "趋势腿 reward 候选起步包，优先验证止损去风险是否更果断。",
        "primary_knobs": [
            "risk_pressure_reward_scale",
            "holding_count_penalty_coef",
        ],
        "acceptance_focus": [
            "stop_loss_de_risk_rate 上升",
            "stop_loss_adding_risk_rate 下降",
            "20d/60d 费后真钱不恶化",
        ],
        "summary_line": "目标=趋势腿止损更果断｜当前是 reward 候选研究，不是正式默认值",
    },
    "opportunistic_controlled_offense_v1": {
        "target_trader": "opportunistic",
        "goal": "让机会腿减少后排乱试，顺风敢拿，逆风更快收手。",
        "primary_knobs": [
            "risk_pressure_reward_scale",
            "turnover_penalty_coef",
            "holding_count_penalty_coef",
        ],
        "acceptance_focus": [
            "stop_loss_adding_risk_rate 下降",
            "trade_win_rate_mean 不恶化",
            "20d/60d 费后真钱改善",
        ],
        "summary_line": "目标=机会腿更像少出手看准再打｜先控后排乱试，再看20d/60d真钱是否改善",
    },
    "opportunistic_reward_regression_v1": {
        "target_trader": "opportunistic",
        "goal": "让机会腿在已买到前排强票后，更会拉开短中期收益、控制回吐，并只在高置信续航时少一点过早兑现。",
        "primary_knobs": [
            "multi_horizon_return",
            "retrace_penalty",
            "extension_gate",
            "early_peak_decay_guard",
            "ent_coef",
        ],
        "acceptance_focus": [
            "profitability_after_fee_estimate.net5 改善",
            "profitability_mean 改善且交易不更乱",
            "20d/60d 费后真钱证据不明显恶化",
        ],
        "summary_line": "目标=机会腿更会拿住爆发并少吃回吐｜当前是 reward 候选研究，不是正式默认值",
    },
    "opportunistic_reward_regression_v2a": {
        "target_trader": "opportunistic",
        "goal": "让机会腿减少中等机会参与和后排乱试，只在更像前排强票时少一点过早兑现。",
        "primary_knobs": [
            "multi_horizon_return",
            "retrace_penalty",
            "extension_gate",
            "early_peak_decay_guard",
            "ent_coef",
        ],
        "acceptance_focus": [
            "profitability_after_fee_estimate.net5 稳定改善",
            "buy_rate / executed_total 不再明显抬升",
            "20d/60d 费后真钱证据不明显恶化",
        ],
        "summary_line": "目标=机会腿更挑机会少乱试｜先压无效参与，再看net5稳定性和20d/60d护栏",
    },
    "explorer_repair_risk_control_v1": {
        "target_trader": "explorer",
        "goal": "让修复探索腿更早放弃假修复，保住结构修复确认节奏。",
        "primary_knobs": [
            "risk_pressure_reward_scale",
            "holding_count_penalty_coef",
            "invalid_action_penalty",
        ],
        "acceptance_focus": [
            "stop_loss_adding_risk_rate 下降",
            "假修复试错成本下降",
            "20d/60d 费后真钱改善",
        ],
        "summary_line": "目标=修复探索腿更快放弃假修复｜先控假修复乱试，再看20d/60d真钱是否改善",
    },
}


class _RunOneBatchFn(Protocol):
    def __call__(self, *, mode: str, bid: str) -> dict[str, Any]: ...

_CLOUD_REVIEW_ACCEPTED_STATUSES = {
    "ok",
    "invalid_cloud_review_response",
    "provider_request_failed",
    "provider_response_parse_failed",
    "missing_required_inputs",
    "duplicate_source_skipped",
}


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


def _safe_float(v: object) -> float | None:
    try:
        return float(v)
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


from tools import rl_training_schedule_audit_helpers as _rl_training_schedule_audit_helpers

_rl_training_schedule_audit_helpers.configure_main_module(sys.modules[__name__])
globals().update({name: getattr(_rl_training_schedule_audit_helpers, name) for name in _rl_training_schedule_audit_helpers.__all__})


def _extract_regression_metrics_from_result(res: dict[str, Any]) -> dict[str, Any]:
    """Extract a small, stable set of key metrics for reward regression (facts-only)."""
    out: dict[str, Any] = {
        "run_id": res.get("run_id"),
        "manifest_path": res.get("manifest_path"),
        "evidence_gate_passed": None,
        "profitability_mean": None,
        "profitability_after_fee_estimate": {"net0": None, "net5": None},
        "buy_rate": None,
        "sell_rate": None,
        "executed_buy": None,
        "executed_sell": None,
        "executed_total": None,
    }
    try:
        eg = res.get("evidence_gate") if isinstance(res.get("evidence_gate"), dict) else {}
        out["evidence_gate_passed"] = eg.get("passed") if isinstance(eg.get("passed"), bool) else None
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass

    m = res.get("metrics") if isinstance(res.get("metrics"), dict) else {}
    evalm = m.get("eval") if isinstance(m.get("eval"), dict) else {}

    out["profitability_mean"] = _safe_float(evalm.get("profitability_mean"))
    try:
        pae = evalm.get("profitability_after_fee_estimate") if isinstance(evalm.get("profitability_after_fee_estimate"), dict) else {}
        out["profitability_after_fee_estimate"] = {
            "net0": _safe_float(pae.get("rate_only_min0")),
            "net5": _safe_float(pae.get("realistic_with_min_commission")),
        }
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass

    ad = evalm.get("action_diagnostics") if isinstance(evalm.get("action_diagnostics"), dict) else {}
    ar = ad.get("action_rates") if isinstance(ad.get("action_rates"), dict) else {}
    out["buy_rate"] = _safe_float(ar.get("buy"))
    out["sell_rate"] = _safe_float(ar.get("sell"))

    te = ad.get("trade_execution") if isinstance(ad.get("trade_execution"), dict) else {}
    buy = te.get("buy") if isinstance(te.get("buy"), dict) else {}
    sell = te.get("sell") if isinstance(te.get("sell"), dict) else {}
    try:
        eb = int(buy.get("executed") or 0)
        es = int(sell.get("executed") or 0)
        out["executed_buy"] = eb
        out["executed_sell"] = es
        out["executed_total"] = int(eb + es)
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass

    return out


def _fmt_pct(v: float | None, *, digits: int = 2) -> str:
    if v is None:
        return "-"
    try:
        return f"{(float(v) * 100.0):+.{digits}f}%"
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return "-"


def _fmt_ratio(v: float | None, *, digits: int = 2) -> str:
    if v is None:
        return "-"
    try:
        return f"{(float(v) * 100.0):.{digits}f}%"
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return "-"


def _diff_num(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    try:
        return float(a) - float(b)
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


def _build_planned_repeat_view(repeat_plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in repeat_plan:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "repeat_index": int(item.get("repeat_index") or 0),
                "repeat_total": int(item.get("repeat_total") or 0),
                "seed": int(item.get("seed") or 0),
                "repeat_seed_offset": int(item.get("repeat_seed_offset") or 0),
                "repeat_seed_stride": int(item.get("repeat_seed_stride") or 0),
                "repeat_selection_mode": str(item.get("repeat_selection_mode") or ""),
                "repeat_group_id": str(item.get("repeat_group_id") or ""),
                "schedule_execution_context": str(item.get("schedule_execution_context") or ""),
            }
        )
    return out


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_child_stdout")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        pass

    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    index = 0
    while index < len(raw):
        ch = raw[index]
        if ch != "{":
            index += 1
            continue
        try:
            parsed, end = decoder.raw_decode(raw[index:])
        except json.JSONDecodeError:
            index += 1
            continue
        if isinstance(parsed, dict):
            candidates.append(dict(parsed))
        index += max(int(end), 1)

    if not candidates:
        raise ValueError("child_stdout_json_not_found")

    preferred_keys = ("result_path", "batch_id", "results_by_trader_type", "status")
    for item in reversed(candidates):
        if any(key in item for key in preferred_keys):
            return item
    return candidates[-1]


def _extract_child_batch_payload(child_node: dict[str, Any]) -> tuple[dict[str, Any], Path | None]:
    stdout_json = _parse_batch_stdout(str(child_node.get("stdout") or ""))
    batch_result_path_raw = str(stdout_json.get("result_path") or "").strip()
    batch_result_path = Path(batch_result_path_raw) if batch_result_path_raw else None
    batch_obj = _read_json(batch_result_path) if isinstance(batch_result_path, Path) and batch_result_path.exists() else dict(stdout_json)
    return batch_obj, batch_result_path


def _build_child_batch_execution_record(
    *,
    trader_type: str,
    child_node: dict[str, Any],
) -> dict[str, Any]:
    child_record: dict[str, Any] = {
        "trader": str(trader_type),
        "returncode": int(child_node.get("returncode") or 0),
        "wall_seconds": float(child_node.get("wall_seconds") or 0.0),
        "command": list(child_node.get("command") or []),
    }
    if int(child_record["returncode"]) != 0:
        child_record["stderr"] = str(child_node.get("stderr") or "").strip()
    return child_record


def _merge_parallel_child_batch_results(
    *,
    traders: list[str],
    execution: dict[str, Any],
    results: dict[str, Any],
    write_results: Callable[[], None],
) -> dict[str, dict[str, Any]]:
    failed_children: dict[str, dict[str, Any]] = {}
    results_by_trader = results.get("results_by_trader_type")
    results_by_trader = results_by_trader if isinstance(results_by_trader, dict) else {}
    execution_results_by_trader = execution.get("results_by_trader") or {}
    execution_results_by_trader = execution_results_by_trader if isinstance(execution_results_by_trader, dict) else {}
    execution_node = results.get("execution") if isinstance(results.get("execution"), dict) else {}
    child_batches = execution_node.get("child_batches") if isinstance(execution_node.get("child_batches"), list) else []
    execution_node["child_batches"] = child_batches
    results["execution"] = execution_node

    for tt in traders:
        child_node = execution_results_by_trader.get(str(tt)) or {}
        child_node = child_node if isinstance(child_node, dict) else {}
        child_record = _build_child_batch_execution_record(
            trader_type=str(tt),
            child_node=child_node,
        )
        if int(child_record["returncode"]) != 0:
            failed_children[str(tt)] = dict(child_node)
        try:
            batch_obj, batch_result_path = _extract_child_batch_payload(child_node)
            batch_nodes = (
                batch_obj.get("results_by_trader_type")
                if isinstance(batch_obj.get("results_by_trader_type"), dict)
                else {}
            )
            child_record["child_batch_id"] = str(batch_obj.get("batch_id") or "")
            child_record["child_result_path"] = (
                str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else ""
            )
            results_by_trader[str(tt)] = (
                batch_nodes.get(str(tt))
                if isinstance(batch_nodes.get(str(tt)), dict)
                else results_by_trader.get(str(tt), {})
            )
        except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS as exc:
            child_record["extract_error"] = str(exc)
        child_batches.append(child_record)
        write_results()
    results["results_by_trader_type"] = results_by_trader
    return failed_children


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
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    meta: dict[str, Any] = dict(cfg)
    meta.setdefault("trace_id", f"manual_rl_batch_{batch_id}")
    meta["device"] = str(args.device)
    meta["as_of_date"] = str(as_of_date)
    meta.setdefault("seed", int(args.seed))
    meta["mode"] = str(mode)
    meta["schedule_mode"] = str(mode)
    if bool(getattr(args, "new_standard_precheck", False)):
        meta["new_standard_precheck"] = True
        meta["new_standard_precheck_summary_line"] = (
            "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论"
        )
        meta["new_standard_precheck_source"] = _NEW_STANDARD_PRECHECK_DOC
    observation_schema_arg = str(args.observation_schema_version or "").strip()
    observation_profile_arg = str(args.observation_profile or "").strip()
    observation_schema_version = str(
        observation_schema_arg
        or meta.get("observation_schema_version")
        or observation_profile_arg
        or RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    ).strip() or RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    meta["observation_schema_version"] = observation_schema_version
    meta["observation_profile"] = str(
        observation_profile_arg
        if observation_profile_arg and not observation_schema_arg
        else observation_schema_version
    )
    if str(trader_type) in reuse_selection_map:
        selection_reuse_run_id = str(reuse_selection_map[str(trader_type)])
        meta["selection_reuse_run_id"] = selection_reuse_run_id
        meta["selection_reuse_required"] = True
        meta["selection_reuse_summary_line"] = _build_selection_reuse_summary_line(run_id=selection_reuse_run_id)
    else:
        meta.setdefault("selection_reuse_required", False)
        meta.setdefault("selection_reuse_summary_line", _build_selection_reuse_summary_line(run_id=""))
    if str(trader_type) in compare_baseline_map:
        meta["compare_baseline_run_id"] = str(compare_baseline_map[str(trader_type)])
    if bool(args.force_disable_fundamental):
        meta["enable_fundamental"] = False
        meta.setdefault("fundamental_config", {})
        meta.setdefault("fundamental_note", "forced_disable_fundamental_by_cli")

    if str(mode) == "smoke":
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
        meta["max_broad_symbols"] = min(int(meta.get("max_broad_symbols", 20)), 20)
        meta["max_fine_symbols"] = min(int(meta.get("max_fine_symbols", 20)), 20)
        meta["window_size"] = 20
        meta["min_rows_required"] = 70

    repeat_plan = _build_training_repeat_plan(
        trader_type=str(trader_type),
        mode=str(mode),
        base_seed=int(meta.get("seed", args.seed)),
        metadata=meta,
        repeat_group_id=f"{batch_id}:{trader_type}:{mode}",
    )
    planned = {
        "trader_type": str(trader_type),
        "window_days": int(meta.get("window_days", 365)),
        "meta": meta,
        "repeat_plan": _build_planned_repeat_view(repeat_plan),
    }
    return meta, planned, repeat_plan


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
    if str(args.compare_baseline_run_id or "").strip():
        command.extend(["--compare-baseline-run-id", str(args.compare_baseline_run_id).strip()])
    if bool(args.force_disable_fundamental):
        command.append("--force-disable-fundamental")
    if str(args.observation_profile or "").strip():
        command.extend(["--observation-profile", str(args.observation_profile).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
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


from tools import rl_training_schedule_batch_helpers as _rl_training_schedule_batch_helpers

_rl_training_schedule_batch_helpers.configure_main_module(sys.modules[__name__])
globals().update({name: getattr(_rl_training_schedule_batch_helpers, name) for name in _rl_training_schedule_batch_helpers.__all__})


def _collect_local_index_daily_coverage(*, dataset_dir: Path) -> dict[str, Any]:
    pat = re.compile(r"^(\d{8})_index_daily\.csv$")
    dates: list[str] = []
    if dataset_dir.exists():
        for item in dataset_dir.glob("*.csv"):
            m = pat.match(item.name)
            if m:
                dates.append(m.group(1))
    dates = sorted(set(dates))
    latest = dates[-1] if dates else ""
    oldest = dates[0] if dates else ""
    return {
        "dataset_dir": str(dataset_dir.as_posix()),
        "exists": bool(dataset_dir.exists()),
        "snapshot_file_count": int(len(dates)),
        "oldest_trade_date": oldest,
        "latest_trade_date": latest,
    }


def _build_index_daily_preflight(*, coverage: dict[str, Any], as_of_date: str) -> dict[str, Any]:
    latest = str(coverage.get("latest_trade_date") or "").strip()
    gap_days: int | None = None
    if latest and str(as_of_date or "").strip():
        try:
            latest_dt = datetime.strptime(latest, "%Y%m%d").date()
            target_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
            gap_days = int((target_dt - latest_dt).days)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            gap_days = None
    ready = bool(latest)
    if gap_days is not None:
        ready = ready and gap_days <= 7
    return {
        "status": "ready" if ready else "attention",
        "local_index_daily": dict(coverage),
        "requested_as_of_date": str(as_of_date or ""),
        "calendar_gap_days_vs_as_of_date": gap_days,
        "note": "facts-only：训练前先看本地 index_daily 是否足够新，减少拿旧指数数据白跑长训。",
    }


def _collect_market_env_cache_targets(*, schedule: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    index_symbols: list[str] = []
    lookback_days = 120
    for trader in list(traders or []):
        node = schedule.get(str(trader)) if isinstance(schedule.get(str(trader)), dict) else {}
        index_symbol = str(node.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
        if index_symbol not in index_symbols:
            index_symbols.append(index_symbol)
        try:
            lookback_days = max(int(lookback_days), int(node.get("market_env_lookback_days") or 120))
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            lookback_days = max(int(lookback_days), 120)
    return {
        "index_symbols": list(index_symbols or ["000001.SH"]),
        "lookback_days": int(max(20, lookback_days)),
    }


def _build_training_preflight_summary(preflight: dict[str, Any]) -> dict[str, Any]:
    raw = preflight if isinstance(preflight, dict) else {}
    index_daily = raw.get("index_daily") if isinstance(raw.get("index_daily"), dict) else {}
    market_env = raw.get("market_env_daily_facts") if isinstance(raw.get("market_env_daily_facts"), dict) else {}
    targets = raw.get("market_env_cache_targets") if isinstance(raw.get("market_env_cache_targets"), dict) else {}
    ohlcv_prewarm = raw.get("ohlcv_prewarm") if isinstance(raw.get("ohlcv_prewarm"), dict) else {}
    market_env_status = str(market_env.get("status") or "").strip()
    market_env_ready = bool(market_env.get("ready"))
    if "ready" not in market_env:
        market_env_ready = bool(market_env.get("success")) or market_env_status == "ready"
    market_env_effective_source = str(
        market_env.get("effective_source") or market_env.get("source") or ""
    ).strip()
    return {
        "index_daily_status": str(index_daily.get("status") or ""),
        "index_daily_gap_days": index_daily.get("calendar_gap_days_vs_as_of_date"),
        "market_env_ready": bool(market_env_ready),
        "market_env_status": market_env_status,
        "market_env_effective_source": market_env_effective_source,
        "market_env_index_symbols": list(targets.get("index_symbols") or []),
        "market_env_lookback_days": int(targets.get("lookback_days") or 0),
        **_build_plan_input_consistency_summary_fields(raw.get("plan_input_consistency")),
        **_build_selector_quality_quickcheck_summary_fields(raw.get("stock_selection_quality_quickcheck")),
        **_build_ohlcv_prewarm_summary_fields(ohlcv_prewarm),
    }


def _build_plan_input_consistency_summary_fields(payload: object) -> dict[str, Any]:
    plan_input_consistency = payload if isinstance(payload, dict) else {}
    return {
        "plan_input_consistency_status": str(plan_input_consistency.get("status") or ""),
        "plan_input_consistency_window_end": str(plan_input_consistency.get("latest_plan_window_end") or ""),
        "plan_input_consistency_stale": bool(plan_input_consistency.get("stale_plan_inputs")),
        "plan_input_consistency_refresh_status": str(plan_input_consistency.get("refresh_status") or ""),
        "plan_input_consistency_stale_trader_count": int(
            len(plan_input_consistency.get("stale_traders") or [])
        ),
    }


def _build_selector_quality_quickcheck_summary_fields(payload: object) -> dict[str, Any]:
    selector_quality_quickcheck = payload if isinstance(payload, dict) else {}
    return {
        "selector_quality_quickcheck_status": str(selector_quality_quickcheck.get("status") or ""),
        "selector_quality_quickcheck_recommended_action": str(
            selector_quality_quickcheck.get("recommended_action") or ""
        ),
        "selector_quality_quickcheck_stop_training_recommended": bool(
            selector_quality_quickcheck.get("stop_training_recommended")
        ),
        "selector_quality_quickcheck_severe_trader_count": int(
            len(selector_quality_quickcheck.get("severe_traders") or [])
        ),
        "selector_quality_quickcheck_warning_trader_count": int(
            len(selector_quality_quickcheck.get("warning_traders") or [])
        ),
        "selector_quality_quickcheck_summary_line": str(selector_quality_quickcheck.get("summary_line") or ""),
    }


def _build_ohlcv_prewarm_summary_fields(payload: object) -> dict[str, Any]:
    ohlcv_prewarm = payload if isinstance(payload, dict) else {}
    return {
        "ohlcv_prewarm_status": str(ohlcv_prewarm.get("status") or ""),
        "ohlcv_prewarm_requested_symbols": int(ohlcv_prewarm.get("requested_symbols") or 0),
        "ohlcv_prewarm_loaded_symbols": int(ohlcv_prewarm.get("loaded_symbols") or 0),
        "ohlcv_prewarm_wall_seconds": float(ohlcv_prewarm.get("wall_seconds") or 0.0),
    }


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return None
    return payload if isinstance(payload, dict) else None


def _training_plan_path_for(*, plan_root: Path, as_of_date: str, trader_type: str) -> Path:
    day_dir = Path(plan_root) / str(as_of_date)
    if str(trader_type or "").strip() == "default":
        return day_dir / "trading_plan_default.json"
    return day_dir / f"trading_plan_{str(trader_type).strip()}.json"


def _clone_jsonable_dict(payload: dict[str, Any] | None) -> dict[str, Any]:
    node = payload if isinstance(payload, dict) else {}
    return json.loads(json.dumps(node, ensure_ascii=False)) if node else {}


def _load_plan_inputs_for_refresh(
    *,
    plan_root: Path,
    as_of_date: str,
    trader_type: str,
) -> dict[str, Any]:
    plan_path = _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader_type)
    payload = _try_read_json_dict(plan_path) or {}
    raw_inputs = payload.get("plan_inputs") if isinstance(payload.get("plan_inputs"), dict) else {}
    default_inputs = raw_inputs.get("default") if isinstance(raw_inputs.get("default"), dict) else {}
    trader_inputs = raw_inputs.get(str(trader_type)) if isinstance(raw_inputs.get(str(trader_type)), dict) else {}

    if str(trader_type) == "default":
        return {"default": _clone_jsonable_dict(default_inputs)} if default_inputs else {}

    out: dict[str, Any] = {}
    if default_inputs:
        out["default"] = _clone_jsonable_dict(default_inputs)
    if trader_inputs:
        out[str(trader_type)] = _clone_jsonable_dict(trader_inputs)
    return out


def _refresh_training_plan_inputs_for_window_end(
    *,
    plan_root: Path,
    snapshot_root: Path,
    as_of_date: str,
    stale_traders: list[str],
) -> dict[str, Any]:
    from zservices.trading.trading_plan_backfill_service import backfill_missing_trader_plans
    from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date

    normalized_traders = [
        str(item).strip()
        for item in list(stale_traders or [])
        if str(item).strip()
    ]
    ordered_traders = []
    for trader in ["default", *normalized_traders]:
        if trader in normalized_traders and trader not in ordered_traders:
            ordered_traders.append(trader)
    if not ordered_traders:
        return {
            "status": "skipped",
            "reason": "no_stale_traders",
            "refreshed_traders": [],
            "failed_traders": [],
            "missing_traders_before_refresh": [],
            "backfill": {},
        }

    missing_traders = [
        trader
        for trader in ordered_traders
        if not _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader).exists()
    ]
    backfill_diag: dict[str, Any] = {}
    if missing_traders:
        result = backfill_missing_trader_plans(
            plan_root=str(plan_root).replace("\\", "/"),
            snapshot_root=str(snapshot_root).replace("\\", "/"),
            end_date=str(as_of_date),
            horizon_trading_days=1,
            trader_types=list(missing_traders),
            dry_run=False,
        )
        backfill_diag = {
            "status": "ok" if int(result.errors) == 0 else "error",
            "missing_traders_requested": list(missing_traders),
            "files_written": int(result.files_written),
            "errors": int(result.errors),
            "missing_files_total": int(result.missing_files_total),
        }

    refreshed_traders: list[str] = []
    failed_traders: list[str] = []
    skipped_traders: dict[str, str] = {}
    for trader in ordered_traders:
        plan_path = _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader)
        if not plan_path.exists():
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "plan_missing_after_backfill"
            continue
        refresh_inputs = _load_plan_inputs_for_refresh(
            plan_root=plan_root,
            as_of_date=str(as_of_date),
            trader_type=str(trader),
        )
        if not refresh_inputs:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "missing_plan_inputs_for_refresh"
            continue
        try:
            generate_trading_plan_for_date(
                as_of_date=str(as_of_date),
                trader_types=None if str(trader) == "default" else [str(trader)],
                account_config=None,
                output_dir=str(plan_path.parent).replace("\\", "/"),
                plan_inputs=refresh_inputs,
                prefer_governed_output=False,
            )
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as exc:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = f"refresh_failed:{exc}"
            continue
        if plan_path.exists():
            refreshed_traders.append(str(trader))
        else:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "plan_missing_after_refresh"

    status = "ok" if not failed_traders else ("partial" if refreshed_traders else "error")
    return {
        "status": status,
        "reason": "" if status == "ok" else "refresh_failed_for_some_traders",
        "refreshed_traders": list(refreshed_traders),
        "failed_traders": list(failed_traders),
        "skipped_trader_reasons": dict(skipped_traders),
        "missing_traders_before_refresh": list(missing_traders),
        "backfill": dict(backfill_diag),
    }


def _ensure_latest_trading_plan_input_consistency(
    *,
    trader_types: list[str],
    allow_refresh: bool,
    plan_root: Path | None = None,
    snapshot_root: Path | None = None,
) -> dict[str, Any]:
    from datetime import date as _date

    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_input_consistency_snapshot,
        get_latest_plan_window_end,
    )

    resolved_plan_root = Path(plan_root) if plan_root is not None else (Path("reports") / "trader_plans")
    resolved_snapshot_root = (
        Path(snapshot_root) if snapshot_root is not None else (Path("runtime_data") / "stock_selection_history")
    )
    effective_traders: list[str] = []
    for trader in ["default", *list(trader_types or [])]:
        trader_key = str(trader).strip()
        if trader_key and trader_key not in effective_traders:
            effective_traders.append(trader_key)

    latest_window_end = str(get_latest_plan_window_end(plan_root=str(resolved_plan_root).replace("\\", "/")) or "").strip()
    if not latest_window_end:
        return {
            "facts_only": True,
            "status": "missing_plan_window",
            "latest_plan_window_end": "",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "refresh_attempted": False,
            "refresh_status": "not_needed",
            "blocked": False,
            "summary_line": "当前没有可检查的最新 trader plan 窗口，暂不做 plan_input_consistency 预检。",
        }

    before = _build_window_end_plan_input_consistency_snapshot(
        plan_root=resolved_plan_root,
        window_end_day=_date.fromisoformat(latest_window_end),
        trader_types=list(effective_traders),
    )
    stale_before = bool(before.get("stale_plan_inputs"))
    diag: dict[str, Any] = {
        "facts_only": True,
        "status": "ready" if not stale_before else "attention",
        "latest_plan_window_end": str(latest_window_end),
        "stale_plan_inputs": bool(stale_before),
        "stale_traders": list(before.get("stale_traders") or []),
        "refresh_attempted": False,
        "refresh_status": "not_needed",
        "blocked": False,
        "before": dict(before),
    }
    if not stale_before:
        diag["summary_line"] = f"最新 trader plan({latest_window_end}) 与当前主链一致，无需刷新。"
        return diag

    if not bool(allow_refresh):
        diag["refresh_status"] = "skipped_refresh_disabled"
        diag["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 存在 stale_plan_inputs，但当前不允许自动刷新。"
        )
        return diag

    refresh_diag = _refresh_training_plan_inputs_for_window_end(
        plan_root=resolved_plan_root,
        snapshot_root=resolved_snapshot_root,
        as_of_date=str(latest_window_end),
        stale_traders=list(before.get("stale_traders") or []),
    )
    after = _build_window_end_plan_input_consistency_snapshot(
        plan_root=resolved_plan_root,
        window_end_day=_date.fromisoformat(latest_window_end),
        trader_types=list(effective_traders),
    )
    stale_after = bool(after.get("stale_plan_inputs"))
    diag.update(
        {
            "status": "ready" if not stale_after else "blocked",
            "stale_plan_inputs": bool(stale_after),
            "stale_traders": list(after.get("stale_traders") or []),
            "refresh_attempted": True,
            "refresh_status": "refreshed_ok" if not stale_after else str(refresh_diag.get("status") or "error"),
            "blocked": bool(stale_after),
            "refresh": dict(refresh_diag),
            "after": dict(after),
        }
    )
    if stale_after:
        diag["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 已尝试自动刷新，但仍存在 stale_plan_inputs，正式训练需 fail-fast。"
        )
        diag["reason"] = "stale_plan_inputs_after_refresh"
    else:
        diag["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 原先 stale，现已自动刷新并与当前主链一致。"
        )
    return diag


def _dedupe_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in list(symbols or []):
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def _sample_symbols_for_prewarm(*, symbols: list[str], limit: int, seed: int, preserve_order: bool) -> list[str]:
    ordered = _dedupe_keep_order(symbols)
    if limit <= 0 or len(ordered) <= int(limit):
        return ordered
    if preserve_order:
        return ordered[: int(limit)]
    import numpy as _np

    rng = _np.random.default_rng(int(seed))
    perm = list(rng.permutation(len(ordered)))
    picked = [ordered[int(i)] for i in perm[: int(limit)]]
    return _dedupe_keep_order(picked)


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
        )
        observation_profile_diag = _resolve_observation_profile(meta)
        enable_cyq_features = bool(
            (observation_profile_diag.get("requested_switches") or {}).get("enable_cyq_features", True)
        )
        runtime_dir = Path(str(meta.get("runtime_dir") or pm.get_runtime_dir()))
        data_root = Path(str(meta.get("data_root") or default_symbol_dir))
        data_root = _resolve_symbol_daily_dir(raw_or_symbol_dir=data_root)
        seed = int(meta.get("seed") or args.seed)
        window_days = int(meta.get("window_days") or 365)
        window_size = int(meta.get("window_size") or 30)
        min_rows_required = int(meta.get("min_rows_required") or max(window_size + 2, 70))
        max_broad = int(meta.get("max_broad_symbols") or 200)
        max_fine = int(meta.get("max_fine_symbols") or 300)

        universe_symbols: list[str] = []
        if isinstance(meta.get("universe_symbols"), list):
            universe_symbols = [str(s).strip() for s in meta["universe_symbols"] if str(s).strip()]
        if not universe_symbols and stock_pool_symbols:
            universe_symbols = list(stock_pool_symbols)
        if not universe_symbols:
            universe_symbols = _load_universe_symbols_from_local_daily_dir(data_root=data_root)

        candidate_symbols = _load_candidate_pool(
            runtime_dir=runtime_dir,
            trader_type=str(trader),
            explicit_path=meta.get("candidate_snapshot_path"),
        )

        if stock_pool_symbols:
            universe_symbols, _ = _restrict_symbols_to_formal_universe(
                symbols=universe_symbols,
                allowed_symbols=stock_pool_symbols,
                label="prewarm_universe_formal_stock_pool",
            )
            candidate_symbols, _ = _restrict_symbols_to_formal_universe(
                symbols=candidate_symbols,
                allowed_symbols=stock_pool_symbols,
                label="prewarm_candidate_formal_stock_pool",
            )

        universe_symbols, _ = _filter_symbols_for_local_d1_features(
            symbols=universe_symbols,
            raw_root=raw_root,
            enable_cyq_features=bool(enable_cyq_features),
            label="prewarm_universe",
        )
        candidate_symbols, _ = _filter_symbols_for_local_d1_features(
            symbols=candidate_symbols,
            raw_root=raw_root,
            enable_cyq_features=bool(enable_cyq_features),
            label="prewarm_candidate",
        )

        broad_target = min(len(universe_symbols), max(int(max_broad), min(int(max_broad) * 2, 400)))
        fine_target = min(len(candidate_symbols), max(int(max_fine), min(int(max_fine) * 2, 600)))
        broad_symbols = _sample_symbols_for_prewarm(
            symbols=universe_symbols,
            limit=int(broad_target),
            seed=int(seed),
            preserve_order=False,
        )
        fine_symbols = _sample_symbols_for_prewarm(
            symbols=candidate_symbols,
            limit=int(fine_target),
            seed=int(seed) + 1,
            preserve_order=True,
        )
        requested_symbols = _dedupe_keep_order(list(broad_symbols) + list(fine_symbols))
        loaded_count = 0
        missing_count = 0
        trader_started = time.perf_counter()
        for sym in requested_symbols:
            df = _load_ohlcv_df(
                data_root=data_root,
                symbol=str(sym),
                window_days=int(window_days),
                as_of_date=str(as_of_date),
                min_rows_required=int(min_rows_required),
            )
            if df is None or getattr(df, "empty", True):
                missing_count += 1
            else:
                loaded_count += 1
        total_requested += int(len(requested_symbols))
        total_loaded += int(loaded_count)
        total_missing += int(missing_count)
        per_trader[str(trader)] = {
            "window_days": int(window_days),
            "min_rows_required": int(min_rows_required),
            "requested_symbols": int(len(requested_symbols)),
            "loaded_symbols": int(loaded_count),
            "missing_symbols": int(missing_count),
            "broad_symbols_sampled": int(len(broad_symbols)),
            "candidate_symbols_sampled": int(len(fine_symbols)),
            "enable_cyq_features": bool(enable_cyq_features),
            "wall_seconds": round(max(time.perf_counter() - trader_started, 0.0), 3),
        }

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
    ap.add_argument("--as-of-date", type=str, default="", help="YYYY-MM-DD; empty=auto (snapshot receipt -> today)")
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
        default=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        help=(
            f"统一 observation 输入配方（当前正式默认使用 {RL_OBSERVATION_SCHEMA_VERSION_FORMAL}）。"
            "人话：先固定训练到底看哪套输入，再谈模型学得好不好。"
        ),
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
            "人话：想做桶位实验时，直接换一份 schedule，不用改正式默认配置。"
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
    return ap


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
    try:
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
            allow_refresh=not bool(args.dry_run),
        )
        plan_input_consistency_preflight = _ensure_latest_trading_plan_input_consistency(
            trader_types=list(traders),
            allow_refresh=not bool(args.dry_run),
        )
        stock_selection_quality_quickcheck = _build_stock_selection_quality_quickcheck(trader_types=list(traders))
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
        summary_source = {
            "index_daily": dict(index_daily_preflight),
            "market_env_cache_targets": dict(market_env_cache_targets),
            "market_env_daily_facts": dict(market_env_daily_facts_preflight),
            "plan_input_consistency": dict(plan_input_consistency_preflight),
            "stock_selection_quality_quickcheck": dict(stock_selection_quality_quickcheck),
            "ohlcv_prewarm": dict(ohlcv_prewarm),
        }
        training_preflight: dict[str, Any] = {
            "facts_only": True,
            **summary_source,
            "summary": _build_training_preflight_summary(summary_source),
            "note": "训练前默认只做留痕和预热；但若最新 trader plan 与当前主链仍存在 stale_plan_inputs 且自动刷新失败，则正式训练会 fail-fast 阻断。",
        }
        if bool(plan_input_consistency_preflight.get("blocked")):
            return training_preflight, {
                "status": "blocked",
                "reason": str(plan_input_consistency_preflight.get("reason") or "stale_plan_inputs_after_refresh"),
                "message": str(plan_input_consistency_preflight.get("summary_line") or ""),
                "schedule_path": str(sched_path.as_posix()),
                "trader_types": list(traders),
                "training_preflight": dict(training_preflight),
            }
        return training_preflight, None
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


def _resolve_batch_input_context(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
    sched_path: Path,
    traders: list[str],
    batch_id: str,
) -> dict[str, Any]:
    receipts_dir = Path("runtime_data/tmp/run_receipts")
    auto_ymd = _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir)
    auto_iso = _ymd_to_iso(auto_ymd) if auto_ymd else None
    as_of_date = str(args.as_of_date or "").strip() or str(auto_iso or date.today().isoformat())
    reuse_selection_map = _parse_reuse_selection_mapping(str(args.reuse_selection_from_run_id or ""), traders)
    compare_baseline_map = _parse_run_id_mapping(
        str(args.compare_baseline_run_id or ""),
        traders,
        arg_name="compare_baseline_run_id",
    )
    training_preflight, blocked_preflight_payload = _build_training_preflight_or_blocked(
        args=args,
        sched=sched,
        sched_path=sched_path,
        traders=traders,
        batch_id=batch_id,
        as_of_date=str(as_of_date),
        reuse_selection_map=reuse_selection_map,
        compare_baseline_map=compare_baseline_map,
    )
    return {
        "auto_ymd": auto_ymd,
        "as_of_date": str(as_of_date),
        "reuse_selection_map": reuse_selection_map,
        "compare_baseline_map": compare_baseline_map,
        "training_preflight": training_preflight,
        "blocked_preflight_payload": blocked_preflight_payload,
    }


def _build_regression_report_payload(
    *,
    reg_id: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    base_path: Path,
    baseline_ok: bool,
    baseline_notes: list[str],
    smoke_id: str,
    smoke_res: dict[str, Any],
    formal_id: str,
    formal_res: dict[str, Any],
    new_sum: dict[str, Any],
    deltas: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "finished",
        "schema_version": 1,
        "regression_id": reg_id,
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "baseline_path": str(base_path.as_posix()),
        "baseline_comparable": bool(baseline_ok),
        "baseline_mismatch_notes": ([] if baseline_ok else (baseline_notes or ["baseline_missing_or_not_comparable"])),
        "smoke_batch_id": smoke_id,
        "smoke_result_path": smoke_res.get("result_path"),
        "formal_batch_id": formal_id,
        "formal_result_path": formal_res.get("result_path"),
        "summary_by_trader_type": new_sum,
        "deltas_vs_baseline": deltas,
    }


def _build_regression_baseline_payload(
    *,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    formal_id: str,
    formal_res: dict[str, Any],
    new_sum: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "formal_batch_id": formal_id,
        "formal_result_path": formal_res.get("result_path"),
        "summary_by_trader_type": new_sum,
    }


def _write_regression_report_outputs(*, reg_out: Path, report: dict[str, Any]) -> None:
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    tmp = reg_out.with_suffix(reg_out.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8", newline="\n")
    tmp.replace(reg_out)
    Path("runtime_data/tmp/rl_reward_regression_last.json").write_text(
        payload, encoding="utf-8", newline="\n"
    )


def _load_regression_baseline_summary(
    *,
    base_path: Path,
    as_of_date: str,
    seed: int,
    traders: list[str],
) -> tuple[dict[str, Any] | None, bool, list[str]]:
    baseline_sum: dict[str, Any] | None = None
    baseline_ok = False
    baseline_notes: list[str] = []
    if not base_path.exists():
        return baseline_sum, baseline_ok, baseline_notes
    try:
        baseline_obj = _read_json(base_path)
        if not isinstance(baseline_obj, dict):
            baseline_notes.append("baseline_invalid_shape")
            return baseline_sum, baseline_ok, baseline_notes
        baseline_sum = (
            baseline_obj.get("summary_by_trader_type")
            if isinstance(baseline_obj.get("summary_by_trader_type"), dict)
            else None
        )
        if not isinstance(baseline_sum, dict):
            baseline_notes.append("baseline_invalid_shape")
            return baseline_sum, baseline_ok, baseline_notes
        if baseline_obj.get("as_of_date") != str(as_of_date):
            baseline_notes.append("as_of_date_mismatch")
        if int(baseline_obj.get("seed") or -1) != int(seed):
            baseline_notes.append("seed_mismatch")
        baseline_traders = baseline_obj.get("trader_types")
        baseline_traders = baseline_traders if isinstance(baseline_traders, list) else []
        baseline_trader_set = {str(x) for x in baseline_traders if str(x).strip()}
        current_trader_set = {str(x) for x in traders if str(x).strip()}
        if baseline_trader_set and baseline_trader_set != current_trader_set:
            baseline_notes.append("trader_types_mismatch")
        if not baseline_trader_set:
            baseline_notes.append("baseline_missing_trader_types")
        baseline_ok = bool(not baseline_notes)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        baseline_sum = None
        baseline_ok = False
        baseline_notes.append("baseline_read_failed")
    return baseline_sum, baseline_ok, baseline_notes


def _run_regression_mode(
    *,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    run_one_batch: _RunOneBatchFn,
) -> int:
    reg_id = uuid.uuid4().hex[:12]
    reg_dir = Path("runtime_data/tmp/rl_reward_regression")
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
        payload={
            "regression_id": reg_id,
            "as_of_date": str(as_of_date),
            "device": str(args.device),
            "seed": int(args.seed),
            "trader_types": list(traders),
            "baseline_path": str(base_path.as_posix()),
        },
    )

    smoke_id = uuid.uuid4().hex[:12]
    formal_id = uuid.uuid4().hex[:12]
    smoke_res = run_one_batch(mode="smoke", bid=smoke_id)
    formal_res = run_one_batch(mode="formal", bid=formal_id)

    new_sum: dict[str, Any] = {}
    for tt in traders:
        node = (formal_res.get("results_by_trader_type") or {}).get(str(tt), {})
        node = node if isinstance(node, dict) else {}
        r = node.get("result") if isinstance(node.get("result"), dict) else {}
        new_sum[str(tt)] = _extract_regression_metrics_from_result(r if isinstance(r, dict) else {})

    baseline_sum, baseline_ok, baseline_notes = _load_regression_baseline_summary(
        base_path=base_path,
        as_of_date=str(as_of_date),
        seed=int(args.seed),
        traders=traders,
    )

    deltas = _build_regression_delta_summary_by_trader(
        traders=traders,
        new_sum=new_sum,
        baseline_sum=baseline_sum,
        baseline_ok=bool(baseline_ok),
    )

    report = _build_regression_report_payload(
        reg_id=reg_id,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        base_path=base_path,
        baseline_ok=baseline_ok,
        baseline_notes=baseline_notes,
        smoke_id=smoke_id,
        smoke_res=smoke_res,
        formal_id=formal_id,
        formal_res=formal_res,
        new_sum=new_sum,
        deltas=deltas,
    )

    if bool(args.update_baseline) or (not base_path.exists()):
        baseline_payload = _build_regression_baseline_payload(
            as_of_date=str(as_of_date),
            args=args,
            traders=traders,
            formal_id=formal_id,
            formal_res=formal_res,
            new_sum=new_sum,
        )
        base_path.write_text(json.dumps(baseline_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        report["baseline_updated"] = True
    else:
        report["baseline_updated"] = False

    _write_regression_report_outputs(reg_out=reg_out, report=report)

    print(
        f"[REGRESSION] as_of_date={as_of_date} seed={int(args.seed)} "
        f"comparable={bool(baseline_ok)} baseline_updated={bool(report.get('baseline_updated'))}"
    )
    for tt in traders:
        cur = new_sum.get(str(tt), {}) if isinstance(new_sum.get(str(tt)), dict) else {}
        d = deltas.get(str(tt), {}) if isinstance(deltas.get(str(tt)), dict) else {}
        prof = cur.get("profitability_mean")
        net0 = (
            (cur.get("profitability_after_fee_estimate") or {}).get("net0")
            if isinstance(cur.get("profitability_after_fee_estimate"), dict)
            else None
        )
        net5 = (
            (cur.get("profitability_after_fee_estimate") or {}).get("net5")
            if isinstance(cur.get("profitability_after_fee_estimate"), dict)
            else None
        )
        br = cur.get("buy_rate")
        ex = cur.get("executed_total")
        print(
            f"[REGRESSION] {tt}: prof={_fmt_pct(prof)} (Δ{_fmt_pct(d.get('profitability_mean'))}) "  # type: ignore[arg-type]
            f"net0={_fmt_pct(net0)} (Δ{_fmt_pct(d.get('net0')) if isinstance(d.get('net0'), (int, float)) else '-'}) "  # noqa: E501
            f"net5={_fmt_pct(net5)} (Δ{_fmt_pct(d.get('net5')) if isinstance(d.get('net5'), (int, float)) else '-'}) "  # noqa: E501
            f"buy_rate={_fmt_ratio(br)} (Δ{_fmt_ratio(d.get('buy_rate')) if isinstance(d.get('buy_rate'), (int, float)) else '-'}) "  # noqa: E501
            f"executed={ex if ex is not None else '-'} (Δ{d.get('executed_total') if d.get('executed_total') is not None else '-'})"
        )

    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_reward_regression",
        stage="finish",
        receipt_id=reg_id,
        payload={
            "regression_id": reg_id,
            "status": "finished",
            "as_of_date": str(as_of_date),
            "device": str(args.device),
            "seed": int(args.seed),
            "trader_types": list(traders),
            "baseline_path": str(base_path.as_posix()),
            "baseline_comparable": bool(baseline_ok),
            "regression_result_path": str(reg_out.as_posix()),
            "regression_last_path": "runtime_data/tmp/rl_reward_regression_last.json",
            "smoke_batch_id": smoke_id,
            "formal_batch_id": formal_id,
        },
    )
    print(
        json.dumps(
            {
                "status": "success",
                "mode": "regression",
                "regression_id": reg_id,
                "result_path": str(reg_out.as_posix()),
                "last_path": "runtime_data/tmp/rl_reward_regression_last.json",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _print_json_payload(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _build_batch_status_payload(
    *,
    status: str,
    reason: str,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "status": str(status),
        "reason": str(reason),
    }
    if isinstance(extra_fields, dict):
        payload.update(dict(extra_fields))
    return payload


def _build_diagnostic_schedule_block_payload(
    *,
    sched_path: Path,
    schedule_warning_flags: dict[str, Any],
) -> dict[str, Any]:
    return _build_batch_status_payload(
        status="blocked",
        reason="diagnostic_schedule_requires_allow_flag",
        extra_fields={
            "schedule_path": str(sched_path.as_posix()),
            "schedule_warning_flags": dict(schedule_warning_flags),
            "hint": "如确实要运行临时诊断 schedule，请显式加 --allow-diagnostic-schedule",
        },
    )


def _build_already_running_payload(
    *,
    busy_trader: str,
    lock_paths: dict[str, str],
) -> dict[str, Any]:
    return _build_batch_status_payload(
        status="skipped",
        reason="already_running",
        extra_fields={
            "busy_trader": str(busy_trader),
            "lock_path": str((lock_paths or {}).get(str(busy_trader)) or ""),
            "lock_paths": dict(lock_paths),
        },
    )


def _build_schedule_validation_block_payload(
    *,
    exc: ValueError,
    sched_path: Path,
    traders: list[str],
) -> dict[str, Any]:
    reason = str(exc).split(":", 1)[0] if str(exc) else "schedule_validation_failed"
    return _build_batch_status_payload(
        status="blocked",
        reason=str(reason),
        extra_fields={
            "message": str(exc),
            "schedule_path": str(sched_path.as_posix()),
            "trader_types": list(traders),
        },
    )


def _build_selected_schedule_validation_payload(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
    sched_path: Path,
    traders: list[str],
) -> dict[str, Any] | None:
    try:
        _validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=traders,
            mode=str(args.mode),
            dry_run=bool(args.dry_run),
            inner_child_run=bool(args.inner_child_run),
        )
    except ValueError as exc:
        return _build_schedule_validation_block_payload(
            exc=exc,
            sched_path=sched_path,
            traders=traders,
        )
    return None


def _build_finish_receipt_results_by_trader(
    *,
    results: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    receipt_results: dict[str, Any] = {}
    try:
        rb = results.get("results_by_trader_type", {})
        rb = rb if isinstance(rb, dict) else {}
        for tt in traders:
            node = rb.get(str(tt), {})
            node = node if isinstance(node, dict) else {}
            if node.get("status") != "done":
                continue
            r = node.get("result") if isinstance(node.get("result"), dict) else {}
            eg = r.get("evidence_gate") if isinstance(r.get("evidence_gate"), dict) else {}
            receipt_results[str(tt)] = {
                "run_id": r.get("run_id"),
                "manifest_path": r.get("manifest_path"),
                "success": r.get("success"),
                "evidence_gate_passed": eg.get("passed"),
                "repeat_summary": node.get("repeat_summary") if isinstance(node.get("repeat_summary"), dict) else {},
            }
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        return {}
    return receipt_results


def _write_finish_receipt_for_batch(
    *,
    args: argparse.Namespace,
    bid: str,
    as_of_date: str,
    out_path: Path,
    results: dict[str, Any],
    traders: list[str],
) -> None:
    payload = {
        "batch_id": bid,
        "status": "finished",
        "mode": str(args.mode),
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "result_path": str(out_path.as_posix()),
        "last_path": str(_RL_TRAINING_BATCH_LAST_PATH.as_posix()),
        "homogeneity_report_last_path": results.get("homogeneity_report_last_path"),
        "training_preflight_summary": dict(
            ((results.get("training_preflight") or {}).get("summary") or {})
            if isinstance(results.get("training_preflight"), dict)
            else {}
        ),
        "results_by_trader_type": _build_finish_receipt_results_by_trader(
            results=results,
            traders=traders,
        ),
        "cloud_review_training_post_eval": (
            dict(results.get("cloud_review_training_post_eval"))
            if isinstance(results.get("cloud_review_training_post_eval"), dict)
            else {}
        ),
    }
    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_training_batch",
        stage="finish",
        receipt_id=bid,
        payload=payload,
    )


def _build_regression_delta_summary_by_trader(
    *,
    traders: list[str],
    new_sum: dict[str, Any],
    baseline_sum: dict[str, Any] | None,
    baseline_ok: bool,
) -> dict[str, Any]:
    deltas: dict[str, Any] = {}
    for tt in traders:
        cur = new_sum.get(str(tt), {}) if isinstance(new_sum.get(str(tt)), dict) else {}
        base = (baseline_sum or {}).get(str(tt), {}) if baseline_ok else {}
        base = base if isinstance(base, dict) else {}
        cur_fee = cur.get("profitability_after_fee_estimate") if isinstance(cur.get("profitability_after_fee_estimate"), dict) else {}
        base_fee = (
            base.get("profitability_after_fee_estimate")
            if isinstance(base.get("profitability_after_fee_estimate"), dict)
            else {}
        )
        deltas[str(tt)] = {
            "profitability_mean": _diff_num(
                cur.get("profitability_mean"),
                base.get("profitability_mean") if baseline_ok else None,
            ),
            "net0": _diff_num(cur_fee.get("net0"), base_fee.get("net0") if baseline_ok else None)
            if baseline_ok
            else None,
            "net5": _diff_num(cur_fee.get("net5"), base_fee.get("net5") if baseline_ok else None)
            if baseline_ok
            else None,
            "buy_rate": _diff_num(cur.get("buy_rate"), base.get("buy_rate") if baseline_ok else None),
            "executed_total": (
                int(cur.get("executed_total") or 0) - int(base.get("executed_total") or 0)
                if baseline_ok and cur.get("executed_total") is not None and base.get("executed_total") is not None
                else None
            ),
        }
    return deltas


def _load_schedule_and_selected_traders(
    args: argparse.Namespace,
) -> tuple[Path, dict[str, Any], list[str], dict[str, Any] | None]:
    sched_path = Path(str(args.schedule_path or "config/training_schedule.json"))
    sched = _read_json(sched_path)
    schedule_requires_allow, schedule_warning_flags = _schedule_requires_explicit_allow(
        sched_path=sched_path,
        sched=sched,
    )
    if schedule_requires_allow and not bool(args.allow_diagnostic_schedule):
        return sched_path, sched, [], _build_diagnostic_schedule_block_payload(
            sched_path=sched_path,
            schedule_warning_flags=schedule_warning_flags,
        )

    traders = _split_csv(str(args.trader_types))
    if not traders:
        traders = list(_DEFAULT_TRADERS)
    return sched_path, sched, traders, None


def _acquire_outer_trader_locks(
    *,
    args: argparse.Namespace,
    traders: list[str],
) -> tuple[list[Any], dict[str, str], str | None]:
    if bool(args.inner_child_run):
        return [], {}, None
    return _acquire_trader_locks(traders=traders)


def _prepare_trader_plan_contexts(
    *,
    sched: dict[str, Any],
    args: argparse.Namespace,
    mode: str,
    bid: str,
    as_of_date: str,
    traders: list[str],
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
    results: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    trader_plan_contexts: dict[str, dict[str, Any]] = {}
    for tt in traders:
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        meta, planned, repeat_plan = _build_trader_plan_context(
            trader_type=str(tt),
            cfg=cfg,
            args=args,
            mode=str(mode),
            batch_id=bid,
            as_of_date=str(as_of_date),
            reuse_selection_map=reuse_selection_map,
            compare_baseline_map=compare_baseline_map,
        )
        trader_plan_contexts[str(tt)] = {
            "meta": dict(meta),
            "planned": dict(planned),
            "repeat_plan": list(repeat_plan),
        }
        results["results_by_trader_type"][str(tt)] = {
            "status": "planned",
            "planned": planned,
            "repeat_summary": _summarize_training_repeat_results(
                repeat_plan=repeat_plan,
                repeat_results=[],
            ),
        }
    return trader_plan_contexts


def _should_use_parallel_batch_runner(*, args: argparse.Namespace, traders: list[str]) -> bool:
    return (
        not bool(args.inner_child_run)
        and not bool(args.dry_run)
        and len(traders) > 1
        and int(args.max_parallel_traders) > 1
    )


def _build_batch_success_payload(*, batch_id: str, results: dict[str, Any]) -> dict[str, Any]:
    return _build_batch_status_payload(
        status="success",
        reason="",
        extra_fields={
            "batch_id": batch_id,
            "result_path": results.get("result_path"),
        },
    )


def _write_style_divergence_for_batch(
    *,
    sched: dict[str, Any],
    traders: list[str],
    batch_id: str,
    mode: str,
    as_of_date: str,
    results: dict[str, Any],
    write_results: Callable[[], None],
) -> None:
    compare_score_weight_audit = _build_compare_score_weight_audit(
        sched=sched if isinstance(sched, dict) else {},
        traders=traders,
    )
    training_schedule_profile_audit = _build_training_schedule_profile_audit(
        sched=sched if isinstance(sched, dict) else {},
        traders=traders,
    )
    homo_report = _build_style_divergence_report(
        batch_id=str(batch_id),
        mode=str(mode),
        as_of_date=str(as_of_date),
        results_by_trader_type=results.get("results_by_trader_type") if isinstance(results, dict) else {},
        compare_score_weight_audit=compare_score_weight_audit,
        training_schedule_profile_audit=training_schedule_profile_audit,
    )
    homo_path = _persist_style_divergence_report(batch_id=str(batch_id), report=homo_report)
    _write_style_divergence_manifest_metadata(
        batch_id=str(batch_id),
        as_of_date=str(as_of_date),
        mode=str(mode),
        homo_path=homo_path,
        homo_report=homo_report,
        training_schedule_profile_audit=training_schedule_profile_audit,
        results=results,
    )

    _attach_style_divergence_result_paths(results=results, homo_path=homo_path)
    write_results()


def _run_serial_trader_training_batches(
    *,
    traders: list[str],
    trader_plan_contexts: dict[str, dict[str, Any]],
    args: argparse.Namespace,
    results: dict[str, Any],
    write_results: Callable[[], None],
    publish_active_training_task_update: Callable[[str, int, list[str], str, dict[str, Any] | None], None] | None = None,
) -> None:
    completed_traders: list[str] = []
    for tt in traders:
        context = trader_plan_contexts.get(str(tt)) if isinstance(trader_plan_contexts.get(str(tt)), dict) else {}
        planned = context.get("planned") if isinstance(context.get("planned"), dict) else {}
        repeat_plan = context.get("repeat_plan") if isinstance(context.get("repeat_plan"), list) else []
        if bool(args.dry_run):
            continue
        if callable(publish_active_training_task_update):
            publish_active_training_task_update(
                status="running",
                completed_units=len(completed_traders),
                active_traders=[str(tt)],
                last_event="trader_started",
                last_event_detail={
                    "trader": str(tt),
                    "repeat_runs_planned": int(len(repeat_plan)),
                    "completed_traders": list(completed_traders),
                    "remaining_traders": [str(x) for x in traders if str(x) not in completed_traders and str(x) != str(tt)],
                },
            )

        repeat_results: list[dict[str, Any]] = []
        best_repeat_candidate_reports: dict[str, dict[str, Any]] = {}
        primary_result: dict[str, Any] | None = None
        for repeat_item in repeat_plan:
            repeat_meta = dict(repeat_item.get("extra_metadata") or {})
            repeat_index = int(repeat_item.get("repeat_index") or 0)
            continue_overrides: dict[str, dict[str, Any]] = {}
            if repeat_index > 1:
                continue_overrides = build_continue_overrides_from_candidate_reports(
                    trader_reports=best_repeat_candidate_reports,
                    repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
                )
                repeat_meta.update(dict(continue_overrides.get(str(tt)) or {}))
            repeat_search_signature = build_repeat_search_signature(
                repeat_seed=int(repeat_item.get("seed") or 0),
                continue_overrides=continue_overrides,
                repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
            )
            res = run_scheduled_trader_rl_training_job(
                trader_type=str(tt),
                window_days=int(repeat_meta.get("window_days", 365)),
                trigger_source="manual_batch.run_rl_training_from_schedule",
                extra_metadata=repeat_meta,
            )
            best_repeat_candidate_reports = merge_best_repeat_candidate_reports(
                current_best=best_repeat_candidate_reports,
                candidate_reports={
                    str(tt): build_repeat_candidate_report_from_training_result(
                        trader_type=str(tt),
                        result=res,
                        continue_source_label="formal_repeat_previous_result",
                    )
                },
                best_source_label="formal_repeat_best_so_far",
            )
            repeat_results.append(
                _build_repeat_result_entry(
                    repeat_item=repeat_item,
                    continue_overrides=continue_overrides,
                    trader_type=str(tt),
                    repeat_search_signature=repeat_search_signature,
                    result=res,
                )
            )
            if primary_result is None and isinstance(res, dict):
                primary_result = dict(res)
            results["results_by_trader_type"][str(tt)] = {
                "status": "done" if len(repeat_results) >= len(repeat_plan) else "running",
                "planned": planned,
                "result": dict(primary_result or {}),
                "repeat_results": list(repeat_results),
                "repeat_summary": _summarize_training_repeat_results(
                    repeat_plan=repeat_plan,
                    repeat_results=repeat_results,
                ),
                "repeat_search_reuse_diagnostics": build_repeat_search_reuse_diagnostics(
                    repeat_reports=repeat_results,
                ),
            }
            write_results()
        completed_traders.append(str(tt))
        if callable(publish_active_training_task_update):
            publish_active_training_task_update(
                status="running",
                completed_units=len(completed_traders),
                active_traders=[str(x) for x in traders if str(x) not in completed_traders],
                last_event="trader_completed",
                last_event_detail={
                    "trader": str(tt),
                    "repeat_runs_completed": int(len(repeat_results)),
                    "completed_traders": list(completed_traders),
                    "remaining_traders": [str(x) for x in traders if str(x) not in completed_traders],
                },
            )


def _release_locks(locks: list[Any]) -> None:
    for lock in reversed(locks):
        try:
            lock.release()
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
            pass


def main() -> int:
    args = _build_parser().parse_args()

    sched_path, sched, traders, diagnostic_schedule_block = _load_schedule_and_selected_traders(args)
    if isinstance(diagnostic_schedule_block, dict):
        _print_json_payload(diagnostic_schedule_block)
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
    try:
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
        blocked_preflight_payload = batch_context.get("blocked_preflight_payload")
        if isinstance(blocked_preflight_payload, dict):
            print(json.dumps(blocked_preflight_payload, ensure_ascii=False, indent=2))
            return 2

        def _run_one_batch(*, mode: str, bid: str) -> dict[str, Any]:
            batch_runtime = _start_training_batch_runtime(
                mode=str(mode),
                bid=bid,
                args=args,
                traders=traders,
                as_of_date=str(as_of_date),
                sched_path=sched_path,
                auto_ymd=str(auto_ymd or ""),
                training_preflight=training_preflight,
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
                _write_batch_results(
                    results=results,
                    out_path=out_path,
                    publish_last=not bool(args.inner_child_run),
                )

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
                try:
                    _write_style_divergence_for_batch(
                        sched=sched,
                        traders=traders,
                        batch_id=str(bid),
                        mode=str(mode),
                        as_of_date=str(as_of_date),
                        results=results,
                        write_results=_write_results,
                    )
                except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
                    # best-effort only; never break training batch.
                    pass

                _finalize_successful_training_batch(
                    results=results,
                    as_of_date=str(as_of_date),
                    inner_child_run=bool(args.inner_child_run),
                    write_results=_write_results,
                )

                # Keep finish receipt payload thin but actionable for handoff (avoid "必须再去翻 batch.json 才知道 run_id" brain-split).
                _write_finish_receipt_for_batch(
                    args=args,
                    bid=bid,
                    as_of_date=str(as_of_date),
                    out_path=out_path,
                    results=results,
                    traders=traders,
                )
                return results
            finally:
                if should_publish_active_training_task:
                    remove_active_training_task(job_key=job_key, task_id=str(bid))

        if str(args.mode) != "regression":
            results = _run_one_batch(mode=str(args.mode), bid=batch_id)
            print(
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
        print(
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
    finally:
        _release_locks(locks)


if __name__ == "__main__":
    raise SystemExit(main())
