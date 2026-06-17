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
import math
import os
import re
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
    upsert_active_training_task,
)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_OPTIMIZATION_LANES = {"baseline", "algo_tune", "reward_candidate"}
_FORMALIZED_REWARD_CANDIDATE_PACK_IDS = {
    "stable_reward_regression_v2",
    "trend_reward_regression_v1",
    "opportunistic_reward_regression_v2a1",
    "explorer_reward_regression_v1_1",
}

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


def _role_contract_fields_for_trader(trader_type: str) -> dict[str, Any]:
    tt = str(trader_type or "").strip().lower()
    node = _ROLE_CONTRACT_FIELDS.get(tt)
    if isinstance(node, dict):
        return dict(node)
    return {
        "role_contract_version": "unknown_role_contract_v1",
        "role_identity": f"{tt or 'unknown'} trader role contract not explicitly registered",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": {},
        "role_profit_style_summary_line": "",
    }


def _build_role_observation_fit_audit(*, trader_type: str, manifest_meta: dict[str, Any]) -> dict[str, Any]:
    tt = str(trader_type or "").strip().lower()
    rule = dict(_ROLE_OBSERVATION_FIT_RULES.get(tt) or {})
    schema = str(manifest_meta.get("observation_schema_version") or manifest_meta.get("observation_profile") or "").strip()
    feature_set_id = str(manifest_meta.get("feature_set_id") or "").strip()
    latest_trade_date = str(manifest_meta.get("latest_complete_trade_date") or "").strip()
    if not rule:
        return {
            "status": "unknown",
            "trader_type": tt,
            "observation_schema_version": schema,
            "feature_set_id": feature_set_id,
            "latest_complete_trade_date": latest_trade_date,
            "summary_line": f"未注册 {tt or 'unknown'} 的 observation 适配规则，暂不能判断。",
        }
    return {
        "status": str(rule.get("status") or "unknown"),
        "trader_type": tt,
        "role_positioning": str(rule.get("positioning") or ""),
        "observation_schema_version": schema,
        "feature_set_id": feature_set_id,
        "latest_complete_trade_date": latest_trade_date,
        "supported_edges": list(rule.get("supported_edges") or []),
        "missing_edges": list(rule.get("missing_edges") or []),
        "next_step": str(rule.get("next_step") or ""),
        "summary_line": str(rule.get("summary_line") or ""),
    }


def _build_reward_candidate_pack_summary(*, manifest_meta: dict[str, Any], trader_type: str) -> dict[str, Any] | None:
    lane = _normalize_optimization_lane(manifest_meta.get("optimization_lane"))
    if str(lane) != "reward_candidate":
        return None
    pack_id = str(manifest_meta.get("optimization_pack_id") or "").strip()
    preset = dict(_REWARD_CANDIDATE_PACK_PRESETS.get(pack_id) or {})
    compare_baseline_run_id = str(manifest_meta.get("compare_baseline_run_id") or "").strip()
    if pack_id in _FORMALIZED_REWARD_CANDIDATE_PACK_IDS:
        return {
            "status": "formalized_default_pack",
            "target_trader": str(trader_type or "").strip().lower(),
            "pack_id": pack_id,
            "compare_baseline_run_id": compare_baseline_run_id,
            "summary_line": (
                f"reward_candidate 已批准并并入正式默认训练入口 pack={pack_id or '-'}；"
                "当前应回到统一 formal/challenger 证据链，重点看 promotion gate 与多窗口真钱表现。"
            ),
        }
    if not preset:
        return {
            "status": "custom_or_unknown_pack",
            "target_trader": str(trader_type or "").strip().lower(),
            "pack_id": pack_id,
            "compare_baseline_run_id": compare_baseline_run_id,
            "summary_line": (
                f"reward_candidate 未注册预设 pack={pack_id or '-'}；"
                "当前仍应先看 smoke+formal regression 与 20d/60d 真钱证据。"
            ),
        }
    return {
        "status": "preset_registered",
        "target_trader": str(preset.get("target_trader") or str(trader_type or "").strip().lower()),
        "pack_id": pack_id,
        "compare_baseline_run_id": compare_baseline_run_id,
        "goal": str(preset.get("goal") or ""),
        "primary_knobs": list(preset.get("primary_knobs") or []),
        "acceptance_focus": list(preset.get("acceptance_focus") or []),
        "summary_line": str(preset.get("summary_line") or ""),
    }


def _build_execution_friction_summary(*, result_node: dict[str, Any]) -> dict[str, Any]:
    result = result_node if isinstance(result_node, dict) else {}
    evalm = _as_dict(_as_dict(result.get("metrics")).get("eval"))
    action_diag = _as_dict(evalm.get("action_diagnostics"))
    trade_exec = _as_dict(action_diag.get("trade_execution"))
    buy_exec = _as_dict(trade_exec.get("buy"))
    sell_exec = _as_dict(trade_exec.get("sell"))
    buy_diag = _as_dict(evalm.get("buy_execution_diagnostics"))
    partial_fill = _safe_float(buy_diag.get("buy_partial_fill_count_mean"))
    lot_blocked = _safe_float(buy_diag.get("buy_lot_size_blocked_count_mean"))
    fill_ratio = _safe_float(buy_diag.get("buy_fill_ratio_total_mean"))
    buy_blocked = int(buy_exec.get("blocked") or 0)
    sell_blocked = int(sell_exec.get("blocked") or 0)
    sell_block_reasons = _as_dict(sell_exec.get("block_reasons"))
    buy_block_reasons = _as_dict(buy_exec.get("block_reasons"))
    sell_no_position = int(sell_block_reasons.get("no_position") or 0)
    buy_cash_blocked = int(buy_block_reasons.get("insufficient_cash") or 0)
    blocked_total = int(buy_blocked + sell_blocked)
    top_reasons: list[str] = []
    for side, node in (("buy", buy_exec), ("sell", sell_exec)):
        reasons = node.get("block_reasons") if isinstance(node.get("block_reasons"), dict) else {}
        for key, raw_val in sorted(reasons.items(), key=lambda item: int(item[1] or 0), reverse=True):
            try:
                val = int(raw_val or 0)
            except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
                val = 0
            if val <= 0:
                continue
            top_reasons.append(f"{side}:{key}={val}")
    if blocked_total <= 0 and (partial_fill or 0.0) <= 0.0 and (lot_blocked or 0.0) <= 0.0:
        summary_line = "执行摩擦较轻：当前训练结果里未见明显拒单/部分成交拖累。"
        status = "light"
    else:
        parts = [f"blocked={blocked_total}"]
        if partial_fill is not None:
            parts.append(f"partial_fill_mean={partial_fill:.2f}")
        if lot_blocked is not None:
            parts.append(f"lot_blocked_mean={lot_blocked:.2f}")
        if fill_ratio is not None:
            parts.append(f"fill_ratio_mean={fill_ratio:.3f}")
        if top_reasons:
            parts.append("top_reasons=" + ",".join(top_reasons[:3]))
        summary_line = "执行摩擦可见：" + "｜".join(parts)
        status = "friction_visible"
    return {
        "status": status,
        "blocked_total": blocked_total,
        "buy_blocked": buy_blocked,
        "sell_blocked": sell_blocked,
        "sell_no_position_count": sell_no_position,
        "buy_insufficient_cash_count": buy_cash_blocked,
        "buy_partial_fill_count_mean": partial_fill,
        "buy_lot_size_blocked_count_mean": lot_blocked,
        "buy_fill_ratio_total_mean": fill_ratio,
        "top_block_reasons": top_reasons[:5],
        "summary_line": summary_line,
    }


def _normalize_compare_score_weights(weights: object) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(weights, dict):
        return out
    for key in sorted(weights.keys(), key=lambda x: str(x)):
        val = _safe_float(weights.get(key))
        if val is None:
            continue
        out[str(key)] = float(round(float(val), 8))
    return out


def _build_compare_score_weight_audit(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    groups: dict[str, dict[str, Any]] = {}
    for tt in [str(x).strip() for x in (traders or []) if str(x).strip()]:
        cfg = sched.get(str(tt)) if isinstance(sched.get(str(tt)), dict) else {}
        weights = _normalize_compare_score_weights((cfg or {}).get("compare_score_weights"))
        if not weights:
            continue
        signature = json.dumps(weights, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        by_trader[str(tt)] = {
            "weights": dict(weights),
            "signature": signature,
        }
        bucket = groups.setdefault(
            signature,
            {
                "weights": dict(weights),
                "traders": [],
            },
        )
        bucket["traders"].append(str(tt))

    identical_groups: list[dict[str, Any]] = []
    for signature, node in groups.items():
        traders_in_group = sorted([str(x) for x in (node.get("traders") or []) if str(x).strip()])
        if len(traders_in_group) <= 1:
            continue
        identical_groups.append(
            {
                "signature": str(signature),
                "weights": dict(node.get("weights") or {}),
                "traders": traders_in_group,
            }
        )

    return {
        "by_trader": by_trader,
        "distinct_signature_count": int(len(groups)),
        "configured_trader_count": int(len(by_trader)),
        "all_distinct": bool(by_trader) and len(groups) == len(by_trader),
        "identical_groups": identical_groups,
        "status": "all_distinct" if by_trader and len(groups) == len(by_trader) else "shared_weights_detected",
    }


def _extract_schedule_profile_for_audit(cfg: dict[str, Any]) -> dict[str, Any]:
    algo_overrides = cfg.get("algo_overrides") if isinstance(cfg.get("algo_overrides"), dict) else {}
    ent_coef = _safe_float(algo_overrides.get("ent_coef"))
    if ent_coef is None:
        ent_coef = _safe_float(cfg.get("ent_coef"))
    profile = {
        "ent_coef": float(round(float(ent_coef), 8)) if ent_coef is not None else None,
        "turnover_penalty_coef": _safe_float(cfg.get("turnover_penalty_coef")),
        "holding_count_penalty_coef": _safe_float(cfg.get("holding_count_penalty_coef")),
        "risk_pressure_reward_scale": _safe_float(cfg.get("risk_pressure_reward_scale")),
        "formal_repeat_runs": int(cfg.get("formal_repeat_runs") or 0),
        "formal_repeat_selection_mode": str(cfg.get("formal_repeat_selection_mode") or "").strip(),
        "repeat_seed_stride": int(cfg.get("repeat_seed_stride") or 0),
        "fine_selection_priority_ratio": _safe_float(cfg.get("fine_selection_priority_ratio")),
    }
    return {
        str(key): (float(round(float(value), 8)) if isinstance(value, float) else value)
        for key, value in profile.items()
    }


def _build_training_schedule_profile_audit(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    field_value_sets: dict[str, set[str]] = {}
    by_trader: dict[str, Any] = {}
    groups: dict[str, dict[str, Any]] = {}
    normalized_traders = [str(x).strip() for x in (traders or []) if str(x).strip()]
    for tt in normalized_traders:
        cfg = sched.get(str(tt)) if isinstance(sched.get(str(tt)), dict) else {}
        if not cfg:
            continue
        profile = _extract_schedule_profile_for_audit(cfg)
        signature = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        by_trader[str(tt)] = {
            "profile": dict(profile),
            "signature": signature,
        }
        for key, value in profile.items():
            field_value_sets.setdefault(str(key), set()).add(json.dumps(value, ensure_ascii=False, sort_keys=True))
        bucket = groups.setdefault(
            signature,
            {
                "profile": dict(profile),
                "traders": [],
            },
        )
        bucket["traders"].append(str(tt))

    identical_groups: list[dict[str, Any]] = []
    for signature, node in groups.items():
        traders_in_group = sorted([str(x) for x in (node.get("traders") or []) if str(x).strip()])
        if len(traders_in_group) <= 1:
            continue
        identical_groups.append(
            {
                "signature": str(signature),
                "profile": dict(node.get("profile") or {}),
                "traders": traders_in_group,
            }
        )
    differing_fields = sorted(
        [str(key) for key, values in field_value_sets.items() if len(values) > 1],
    )
    shared_fields = sorted(
        [str(key) for key, values in field_value_sets.items() if len(values) == 1],
    )
    all_distinct = bool(by_trader) and len(groups) == len(by_trader)
    return {
        "by_trader": by_trader,
        "distinct_signature_count": int(len(groups)),
        "configured_trader_count": int(len(by_trader)),
        "differing_fields": differing_fields,
        "shared_fields": shared_fields,
        "all_distinct": all_distinct,
        "identical_groups": identical_groups,
        "status": "all_distinct" if all_distinct else "shared_profiles_detected",
    }


def _build_research_divergence_gate(
    *,
    divergence_alert_level: str,
    divergence_alert_reasons: list[str],
) -> dict[str, Any]:
    alert_level = str(divergence_alert_level or "ok").strip() or "ok"
    reasons = [str(x).strip() for x in (divergence_alert_reasons or []) if str(x).strip()]
    if alert_level == "critical":
        return {
            "status": "restricted_independent_alpha_claim",
            "can_claim_independent_alpha_leg": False,
            "blocking_scope": "research_only",
            "summary_line": "行为重叠过高：本轮不得宣称新增独立赚钱腿",
            "reasons": reasons,
        }
    if alert_level == "warning":
        return {
            "status": "review_required",
            "can_claim_independent_alpha_leg": False,
            "blocking_scope": "research_only",
            "summary_line": "行为分化不足：本轮需人工复核后才能宣称新增独立赚钱腿",
            "reasons": reasons,
        }
    return {
        "status": "pass",
        "can_claim_independent_alpha_leg": True,
        "blocking_scope": "research_only",
        "summary_line": "行为分化达标：本轮允许继续按独立赚钱腿研究",
        "reasons": reasons,
    }


def _extract_schedule_meta(sched: dict[str, Any]) -> dict[str, Any]:
    node = sched.get("__schedule_meta__") if isinstance(sched, dict) else {}
    return dict(node) if isinstance(node, dict) else {}


def _schedule_requires_explicit_allow(*, sched_path: Path, sched: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    path_s = str(sched_path.as_posix())
    meta = _extract_schedule_meta(sched)
    is_tmp_schedule = path_s.startswith("runtime_data/tmp/")
    diagnostic_only = bool(meta.get("diagnostic_only"))
    warning_flags = {
        "tmp_runtime_schedule": bool(is_tmp_schedule),
        "diagnostic_only": bool(diagnostic_only),
        "diagnostic_kind": str(meta.get("diagnostic_kind") or ""),
        "do_not_use_for_regular_weekly_training": bool(meta.get("do_not_use_for_regular_weekly_training")),
    }
    return bool(is_tmp_schedule or diagnostic_only), warning_flags


def _split_csv(s: str) -> list[str]:
    out: list[str] = []
    for x in str(s or "").split(","):
        v = x.strip()
        if v:
            out.append(v)
    return out


def _normalized_trader_list(traders: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in traders:
        tt = str(item or "").strip()
        if not tt or tt in seen:
            continue
        seen.add(tt)
        out.append(tt)
    return out


def _build_active_task_payload_from_parallel_event(
    *,
    event: dict[str, Any],
    total_traders: list[str],
) -> dict[str, Any]:
    evt = dict(event or {})
    wave_traders = _normalized_trader_list([str(x) for x in (evt.get("wave_traders") or [])])
    completed_traders = _normalized_trader_list([str(x) for x in (evt.get("completed_traders") or [])])
    remaining_traders = _normalized_trader_list([str(x) for x in (evt.get("remaining_traders") or [])])
    total_units = max(len(_normalized_trader_list(total_traders)), 1)
    completed_units = max(0, min(len(completed_traders), total_units))
    active_traders = _active_traders_for_parallel_event(
        event_name=str(evt.get("event") or ""),
        wave_traders=wave_traders,
        completed_traders=completed_traders,
    )
    return {
        "completed_units": int(completed_units),
        "active_traders": list(active_traders),
        "last_event": str(evt.get("event") or ""),
        "last_event_detail": {
            "wave_index": evt.get("wave_index"),
            "wave_traders": list(wave_traders),
            "completed_traders": list(completed_traders),
            "remaining_traders": list(remaining_traders),
            "trader": str(evt.get("trader") or ""),
            "returncode": evt.get("returncode"),
            "wall_seconds": evt.get("wall_seconds"),
        },
        "effective_max_parallel_traders": int(evt.get("effective_max_parallel_traders") or 1),
    }


def _active_traders_for_parallel_event(
    *,
    event_name: str,
    wave_traders: list[str],
    completed_traders: list[str],
) -> list[str]:
    normalized_event = str(event_name or "").strip().lower()
    if normalized_event == "wave_completed":
        return []
    if normalized_event == "trader_completed":
        completed = set(completed_traders)
        return [trader for trader in wave_traders if trader not in completed]
    return list(wave_traders)


def _normalize_optimization_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANES:
        return lane
    return "baseline"


def _selected_schedule_lanes(*, sched: dict[str, Any], traders: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        out[str(tt)] = _normalize_optimization_lane(cfg.get("optimization_lane"))
    return out


def _selected_reward_candidate_traders_requiring_regression(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> list[str]:
    out: list[str] = []
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        lane = _normalize_optimization_lane(cfg.get("optimization_lane"))
        if str(lane) != "reward_candidate":
            continue
        pack_id = str(cfg.get("optimization_pack_id") or "").strip()
        if pack_id in _FORMALIZED_REWARD_CANDIDATE_PACK_IDS:
            continue
        out.append(str(tt))
    return sorted(out)


def _selected_shadow_reset_enabled_traders(*, sched: dict[str, Any], traders: list[str]) -> list[str]:
    out: list[str] = []
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        if bool(cfg.get("shadow_reset_enabled", False)):
            out.append(str(tt))
    return out


def _selected_observation_schema_overrides(*, sched: dict[str, Any], traders: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        raw = str(cfg.get("observation_schema_version") or "").strip()
        if raw:
            out[str(tt)] = raw
    return out


def _schedule_allows_shadow_reset_diagnostic(*, sched: dict[str, Any]) -> bool:
    meta = _extract_schedule_meta(sched)
    return bool(meta.get("diagnostic_only")) and bool(meta.get("shadow_reset_diagnostic_allowed")) and str(
        meta.get("diagnostic_kind") or ""
    ) == "shadow_reset_diagnostic"


def _validate_selected_schedule_entries_for_mode(
    *,
    sched: dict[str, Any],
    traders: list[str],
    mode: str,
    dry_run: bool,
    inner_child_run: bool = False,
) -> None:
    shadow_reset_enabled_traders = _selected_shadow_reset_enabled_traders(sched=sched, traders=traders)
    schema_overrides = _selected_observation_schema_overrides(sched=sched, traders=traders)
    reward_candidate_traders = _selected_reward_candidate_traders_requiring_regression(
        sched=sched,
        traders=traders,
    )
    mismatched_schema_traders = sorted(
        (str(tt), str(schema))
        for tt, schema in schema_overrides.items()
        if str(schema) != str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    )
    if mismatched_schema_traders and not _schedule_allows_shadow_reset_diagnostic(sched=sched):
        details = ",".join(f"{tt}={schema}" for tt, schema in mismatched_schema_traders)
        raise ValueError(
            "formal_observation_schema_mismatch:"
            f" traders={details}; formal_default={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}; "
            "fix=config/training_schedule.json 中对应 trader 的 observation_schema_version 改成正式默认值；"
            f"若要做显式候选/诊断，请改用临时 schedule 并加 --allow-diagnostic-schedule。"
        )
    if shadow_reset_enabled_traders and not _schedule_allows_shadow_reset_diagnostic(sched=sched):
        joined = ",".join(shadow_reset_enabled_traders)
        raise ValueError(
            "shadow_reset_requires_explicit_diagnostic_tool:"
            f" traders={joined}; regular formal/high_budget lanes must not auto-enter shadow reset; "
            "use tools/run_rl_shadow_reset_diagnostic.py to run observation-only reset diagnostics"
        )
    if reward_candidate_traders and str(mode) != "regression" and not bool(dry_run) and not bool(inner_child_run):
        joined = ",".join(reward_candidate_traders)
        raise ValueError(
            "reward_candidate_requires_regression_mode:"
            f" traders={joined}; use --mode regression, because reward changes must "
            "first go through smoke+formal regression evidence instead of direct formal/smoke runs"
        )


def _regression_baseline_file_name(traders: list[str]) -> str:
    normalized = _normalized_trader_list(traders)
    suffix = "__".join(normalized) if normalized else "all"
    return f"baseline__{suffix}.json"


def _baseline_trader_types_match(payload: dict[str, Any] | None, traders: list[str]) -> bool:
    if not isinstance(payload, dict):
        return False
    baseline_traders = payload.get("trader_types") if isinstance(payload.get("trader_types"), list) else []
    return set(str(x).strip() for x in baseline_traders if str(x).strip()) == set(_normalized_trader_list(traders))


def _resolve_regression_baseline_path(*, requested_path: str, reg_dir: Path, traders: list[str]) -> Path:
    raw = str(requested_path or "").strip()
    if raw:
        return Path(raw)
    legacy = reg_dir / "baseline.json"
    if legacy.exists():
        try:
            if _baseline_trader_types_match(_read_json(legacy), traders):
                return legacy
        except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
            pass
    return reg_dir / _regression_baseline_file_name(traders)


def _parse_reuse_selection_mapping(raw: str, traders: list[str]) -> dict[str, str]:
    s = str(raw or "").strip()
    if not s:
        return {}
    items = [x.strip() for x in s.split(",") if x.strip()]
    if not items:
        return {}
    out: dict[str, str] = {}
    if all("=" in item for item in items):
        for item in items:
            left, right = item.split("=", 1)
            tt = str(left).strip()
            run_id = str(right).strip()
            if tt and run_id:
                out[tt] = run_id
        return out
    if len(traders) != 1:
        raise ValueError("reuse_selection_from_run_id_requires_single_trader_or_mapping")
    return {str(traders[0]): items[0]}


def _parse_run_id_mapping(raw: str, traders: list[str], *, arg_name: str) -> dict[str, str]:
    s = str(raw or "").strip()
    if not s:
        return {}
    items = [x.strip() for x in s.split(",") if x.strip()]
    if not items:
        return {}
    out: dict[str, str] = {}
    if all("=" in item for item in items):
        for item in items:
            left, right = item.split("=", 1)
            tt = str(left).strip()
            run_id = str(right).strip()
            if tt and run_id:
                out[tt] = run_id
        return out
    if len(traders) != 1:
        raise ValueError(f"{arg_name}_requires_single_trader_or_mapping")
    return {str(traders[0]): items[0]}


def _build_selection_reuse_summary_line(*, run_id: str) -> str:
    rid = str(run_id or "").strip()
    if not rid:
        return "选股池=独立采样"
    return f"选股池=复用 run_id={rid}"


def _latest_snapshot_trade_date_ymd_from_receipts(*, receipts_dir: Path) -> str | None:
    """Best-effort: infer latest_trade_date from snapshot refresh receipts (facts-only)."""
    try:
        if not receipts_dir.exists():
            return None
        cands = sorted(receipts_dir.glob("*__trad_data_unified_snapshot_refresh__*__finish__*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in cands[:10]:
            obj = json.loads(p.read_text(encoding="utf-8"))
            payload = obj.get("payload") if isinstance(obj, dict) else None
            if not isinstance(payload, dict):
                continue
            ymd = payload.get("latest_stock_daily_ymd")
            if isinstance(ymd, int):
                return f"{ymd:08d}"
            if isinstance(ymd, str) and ymd.isdigit() and len(ymd) == 8:
                return ymd
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return None
    return None


def _ymd_to_iso(ymd: str) -> str | None:
    s = str(ymd or "").strip()
    if not (len(s) == 8 and s.isdigit()):
        return None
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def _safe_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _select_stock_selection_quality_weekly_row(
    *,
    rows: list[dict[str, Any]],
    lane_order: list[str],
    trader: str,
    weeks: int,
    horizon: str,
) -> dict[str, Any]:
    candidates = [
        row
        for row in rows
        if str(row.get("trader_type") or "").strip() == str(trader)
        and str(row.get("horizon") or "").strip() == str(horizon)
        and int(row.get("weeks_requested") or 0) == int(weeks)
    ]
    if not candidates:
        return {}

    def _is_valid(node: dict[str, Any]) -> bool:
        weeks_used = int(node.get("weeks_used") or 0)
        total_sample_days = int(node.get("total_sample_days") or 0)
        avg_coverage = _safe_float(node.get("avg_coverage"))
        return weeks_used > 0 and (total_sample_days > 0 or (avg_coverage is not None and avg_coverage > 0))

    for lane in lane_order:
        for node in candidates:
            if str(node.get("lane") or "").strip() == lane and _is_valid(node):
                return dict(node)
    for lane in lane_order:
        for node in candidates:
            if str(node.get("lane") or "").strip() == lane:
                return dict(node)
    return dict(candidates[0])


def _build_stock_selection_quality_quickcheck_trader_row(
    *,
    trader: str,
    rows: list[dict[str, Any]],
    lane_order: list[str],
    windows_requested: tuple[int, ...],
    horizons: tuple[str, ...],
) -> tuple[dict[str, Any], str]:
    windows_out: dict[str, Any] = {}
    valid_20_windows: list[int] = []
    negative_20_windows: list[int] = []
    valid_60_windows: list[int] = []
    negative_60_windows: list[int] = []
    chosen_lanes: list[str] = []
    for weeks in windows_requested:
        week_key = f"{int(weeks)}w"
        horizon_map: dict[str, Any] = {}
        for horizon in horizons:
            row = _select_stock_selection_quality_weekly_row(
                rows=rows,
                lane_order=lane_order,
                trader=str(trader),
                weeks=int(weeks),
                horizon=str(horizon),
            )
            avg_return = _safe_float(row.get("avg_topk_avg_return"))
            weeks_used = int(row.get("weeks_used") or 0)
            total_sample_days = int(row.get("total_sample_days") or 0)
            avg_coverage = _safe_float(row.get("avg_coverage"))
            valid = bool(row) and weeks_used > 0 and (
                total_sample_days > 0 or (avg_coverage is not None and avg_coverage > 0)
            )
            lane = str(row.get("lane") or "").strip()
            if lane and lane not in chosen_lanes:
                chosen_lanes.append(lane)
            horizon_map[str(horizon)] = {
                "lane": lane,
                "weeks_used": weeks_used,
                "latest_week_end": str(row.get("latest_week_end") or ""),
                "avg_topk_avg_return": avg_return,
                "worst_topk_max_loss": _safe_float(row.get("worst_topk_max_loss")),
                "avg_rank_ic_mean": _safe_float(row.get("avg_rank_ic_mean")),
                "avg_decile_spread": _safe_float(row.get("avg_decile_spread")),
                "avg_coverage": avg_coverage,
                "valid": bool(valid),
            }
            if not valid or avg_return is None:
                continue
            if str(horizon) == "20d":
                valid_20_windows.append(int(weeks))
                if avg_return < 0:
                    negative_20_windows.append(int(weeks))
            if str(horizon) == "60d":
                valid_60_windows.append(int(weeks))
                if avg_return < 0:
                    negative_60_windows.append(int(weeks))
        windows_out[week_key] = horizon_map

    if not valid_20_windows:
        trader_status = "insufficient"
        summary_line = "缺少可用的 20d 周度选股质量窗口，当前只做留痕。"
    elif len(valid_20_windows) >= min(2, len(windows_requested)) and len(negative_20_windows) == len(valid_20_windows) and (
        not valid_60_windows or len(negative_60_windows) == len(valid_60_windows)
    ):
        trader_status = "severe"
        summary_line = f"20d 在 {','.join(str(x) for x in negative_20_windows)} 周窗口持续为负，建议先修 selector。"
    elif negative_20_windows or negative_60_windows:
        trader_status = "warning"
        summary_line = (
            f"20d负窗口={negative_20_windows or '无'}；60d负窗口={negative_60_windows or '无'}，继续训练前先人工复核。"
        )
    else:
        trader_status = "pass"
        summary_line = "最近 4/12 周未见持续性负向 topk 收益，当前不提示 selector 止损。"

    return {
        "status": trader_status,
        "chosen_lanes": chosen_lanes,
        "negative_20d_windows": negative_20_windows,
        "negative_60d_windows": negative_60_windows,
        "windows": windows_out,
        "summary_line": summary_line,
    }, trader_status


def _build_stock_selection_quality_quickcheck(
    *,
    trader_types: list[str],
    weekly_rollup_path: Path = _STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH,
    windows_requested: tuple[int, ...] = (4, 12),
    horizons: tuple[str, ...] = ("20d", "60d"),
) -> dict[str, Any]:
    normalized_traders = [str(x).strip() for x in (trader_types or []) if str(x).strip()]
    if not weekly_rollup_path.exists():
        return {
            "status": "missing",
            "source_path": str(weekly_rollup_path.as_posix()),
            "summary_line": "未找到 selector 周度质量总表，当前只跳过快检，不阻断训练。",
            "stop_training_recommended": False,
            "recommended_action": "continue_without_selector_quickcheck",
            "by_trader": {},
            "severe_traders": [],
            "warning_traders": [],
        }
    try:
        payload = _read_json(weekly_rollup_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS as exc:
        return {
            "status": "error",
            "source_path": str(weekly_rollup_path.as_posix()),
            "summary_line": f"selector 周度质量总表读取失败：{exc}",
            "stop_training_recommended": False,
            "recommended_action": "continue_without_selector_quickcheck",
            "by_trader": {},
            "severe_traders": [],
            "warning_traders": [],
        }

    lane_order = [str(x).strip() for x in (payload.get("lane_order") or []) if str(x).strip()]
    if not lane_order:
        lane_order = ["real_weekly", "replay_weekly"]
    rows = [dict(item) for item in (payload.get("window_summaries") or []) if isinstance(item, dict)]

    by_trader: dict[str, Any] = {}
    severe_traders: list[str] = []
    warning_traders: list[str] = []
    for trader in normalized_traders:
        row, trader_status = _build_stock_selection_quality_quickcheck_trader_row(
            trader=str(trader),
            rows=rows,
            lane_order=lane_order,
            windows_requested=windows_requested,
            horizons=horizons,
        )
        if trader_status == "severe":
            severe_traders.append(str(trader))
        elif trader_status == "warning":
            warning_traders.append(str(trader))
        by_trader[str(trader)] = row

    stop_training_recommended = len(severe_traders) >= 2
    if stop_training_recommended:
        summary_line = (
            f"selector 快检提示 {len(severe_traders)} 个 trader 最近 4/12 周持续偏弱，建议先暂停高预算并修选股。"
        )
        status = "pause_recommended"
        recommended_action = "pause_high_budget_and_repair_selector"
    elif severe_traders or warning_traders:
        summary_line = (
            f"selector 快检发现 severe={severe_traders or []} warning={warning_traders or []}，建议先人工复核再加大训练预算。"
        )
        status = "warning"
        recommended_action = "manual_review_before_extra_budget"
    else:
        summary_line = "selector 快检未见持续性偏弱证据，当前不建议因股票池质量暂停训练。"
        status = "pass"
        recommended_action = "continue"
    return {
        "status": status,
        "source_path": str(weekly_rollup_path.as_posix()),
        "generated_at": str(payload.get("generated_at") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "weekly_windows": [int(x) for x in windows_requested],
        "horizons": [str(x) for x in horizons],
        "preferred_lane_order": lane_order,
        "stop_training_recommended": bool(stop_training_recommended),
        "recommended_action": recommended_action,
        "severe_traders": severe_traders,
        "warning_traders": warning_traders,
        "by_trader": by_trader,
        "summary_line": summary_line,
    }


def _trigger_training_post_eval_cloud_review_for_batch(
    *,
    as_of_date: str,
    batch_results: dict[str, Any],
    trigger_source: str,
) -> dict[str, Any]:
    from zservices.review.cloud_review_auto_service import run_cloud_review_auto_if_source_fresh

    results_by_trader = (
        batch_results.get("results_by_trader_type")
        if isinstance(batch_results.get("results_by_trader_type"), dict)
        else {}
    )
    completed_traders = sorted(
        str(tt)
        for tt, node in results_by_trader.items()
        if isinstance(node, dict) and str(node.get("status") or "") == "done"
    )
    source_signature = "|".join(
        [
            str(as_of_date or ""),
            str(batch_results.get("batch_id") or ""),
            ",".join(completed_traders),
        ]
    )
    review = run_cloud_review_auto_if_source_fresh(
        as_of_date=str(as_of_date or "").strip() or None,
        review_scene="training_post_eval",
        producer_task_type="training_post_eval",
        source_signature=source_signature,
        source_meta={
            "batch_id": str(batch_results.get("batch_id") or ""),
            "result_path": str(batch_results.get("result_path") or ""),
            "completed_traders": list(completed_traders),
            "trigger_source": str(trigger_source),
        },
    )
    return {
        "generated": str(review.get("status") or "") in _CLOUD_REVIEW_ACCEPTED_STATUSES,
        "status": str(review.get("status") or ""),
        "review_scene": str(review.get("review_scene") or ""),
        "completed_traders": list(completed_traders),
    }


def _cosine_sim_3(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    """Cosine similarity for action_rates vectors (hold/buy/sell)."""
    try:
        va = [float(a.get("hold") or 0.0), float(a.get("buy") or 0.0), float(a.get("sell") or 0.0)]
        vb = [float(b.get("hold") or 0.0), float(b.get("buy") or 0.0), float(b.get("sell") or 0.0)]
        da = math.sqrt(sum(x * x for x in va))
        db = math.sqrt(sum(x * x for x in vb))
        if da <= 0.0 or db <= 0.0:
            return None
        return float(sum(x * y for x, y in zip(va, vb, strict=True))) / float(da * db)
    except (RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS, ZeroDivisionError):
        return None


def _jaccard(sa: set[str], sb: set[str]) -> float | None:
    if not sa and not sb:
        return None
    inter = len(sa & sb)
    uni = len(sa | sb)
    return float(inter) / float(uni) if uni > 0 else None


def _topn_jaccard(symbols_a: list[str], symbols_b: list[str], topn: int) -> float | None:
    limit = max(int(topn), 0)
    sa = {str(s).strip() for s in list(symbols_a or [])[:limit] if str(s).strip()}
    sb = {str(s).strip() for s in list(symbols_b or [])[:limit] if str(s).strip()}
    return _jaccard(sa, sb)


def _abs_diff(a: object, b: object) -> float | None:
    fa = _safe_float(a)
    fb = _safe_float(b)
    if fa is None or fb is None:
        return None
    return abs(float(fa) - float(fb))


def _host_path_from_container_path(p: str) -> Path:
    s = str(p or "").strip()
    if s.startswith("/app/"):
        s = s[len("/app/") :]
    return Path(s)


def _load_selection_artifact_fine_symbols(manifest_path: str) -> list[str]:
    mp = _host_path_from_container_path(manifest_path)
    if not mp.exists():
        return []
    try:
        manifest = _read_json(mp)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return []
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    art_path_raw = str(meta.get("selection_artifact_path") or "").strip()
    if not art_path_raw:
        return []
    art_path = _host_path_from_container_path(art_path_raw)
    if not art_path.exists():
        return []
    try:
        art = _read_json(art_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return []
    fine_symbols = art.get("fine_symbols") if isinstance(art.get("fine_symbols"), list) else []
    return [str(s).strip() for s in fine_symbols if str(s).strip()]


def _extract_style_divergence_metrics_from_result(res: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "profitability_mean": None,
        "risk_adjusted_return_mean": None,
        "max_drawdown_mean": None,
        "win_rate_mean": None,
        "trade_win_rate_mean": None,
        "turnover_cost_ratio": None,
        "avg_target_position_ratio": None,
        "avg_target_position_delta_abs": None,
        "boundary_hit_rate": None,
        "upper_boundary_hit_rate": None,
        "lower_boundary_hit_rate": None,
        "action_rates": {},
        "symbols_traded": [],
        "fine_symbols": [],
        "manifest_path": str(res.get("manifest_path") or ""),
        "behavior_profile": {},
        "behavior_profile_summary_line": "",
        "risk_response": {
            "stop_loss_seen_count_total": None,
            "stop_loss_de_risk_rate": None,
            "stop_loss_adding_risk_rate": None,
            "take_profit_seen_count_total": None,
            "take_profit_de_risk_rate": None,
            "take_profit_adding_risk_rate": None,
        },
    }
    m = res.get("metrics") if isinstance(res.get("metrics"), dict) else {}
    evalm = m.get("eval") if isinstance(m.get("eval"), dict) else {}
    out["profitability_mean"] = _safe_float(evalm.get("profitability_mean"))
    out["risk_adjusted_return_mean"] = _safe_float(evalm.get("risk_adjusted_return_mean"))
    out["max_drawdown_mean"] = _safe_float(evalm.get("max_drawdown_mean"))
    out["win_rate_mean"] = _safe_float(evalm.get("win_rate_mean"))
    out["trade_win_rate_mean"] = _safe_float(evalm.get("trade_win_rate_mean"))
    out["turnover_cost_ratio"] = _safe_float(evalm.get("turnover_cost_ratio"))
    ad = evalm.get("action_diagnostics") if isinstance(evalm.get("action_diagnostics"), dict) else {}
    ar = ad.get("action_rates") if isinstance(ad.get("action_rates"), dict) else {}
    out["action_rates"] = dict(ar)
    symd = ad.get("symbol_diagnostics") if isinstance(ad.get("symbol_diagnostics"), dict) else {}
    syms_traded = symd.get("symbols_traded") if isinstance(symd.get("symbols_traded"), list) else []
    out["symbols_traded"] = sorted({str(s).strip() for s in syms_traded if str(s).strip()})
    action_space_summary = ad.get("action_space_summary") if isinstance(ad.get("action_space_summary"), dict) else {}
    continuous_usage = (
        action_space_summary.get("continuous_action_usage")
        if isinstance(action_space_summary.get("continuous_action_usage"), dict)
        else {}
    )
    out["avg_target_position_ratio"] = _safe_float(
        continuous_usage.get("avg_target_position_ratio")
        if continuous_usage
        else evalm.get("avg_target_position_ratio")
    )
    out["avg_target_position_delta_abs"] = _safe_float(action_space_summary.get("avg_target_position_delta_abs"))
    out["boundary_hit_rate"] = _safe_float(action_space_summary.get("boundary_hit_rate"))
    out["upper_boundary_hit_rate"] = _safe_float(action_space_summary.get("upper_boundary_hit_rate"))
    out["lower_boundary_hit_rate"] = _safe_float(action_space_summary.get("lower_boundary_hit_rate"))
    risk_response = (
        evalm.get("risk_response_diagnostics")
        if isinstance(evalm.get("risk_response_diagnostics"), dict)
        else {}
    )
    by_signal = risk_response.get("by_signal") if isinstance(risk_response.get("by_signal"), dict) else {}
    stop_loss = by_signal.get("stop_loss") if isinstance(by_signal.get("stop_loss"), dict) else {}
    take_profit = by_signal.get("take_profit") if isinstance(by_signal.get("take_profit"), dict) else {}
    out["risk_response"] = {
        "stop_loss_seen_count_total": stop_loss.get("seen_count_total"),
        "stop_loss_de_risk_rate": _safe_float(stop_loss.get("de_risk_rate")),
        "stop_loss_adding_risk_rate": _safe_float(stop_loss.get("adding_risk_rate")),
        "take_profit_seen_count_total": take_profit.get("seen_count_total"),
        "take_profit_de_risk_rate": _safe_float(take_profit.get("de_risk_rate")),
        "take_profit_adding_risk_rate": _safe_float(take_profit.get("adding_risk_rate")),
    }
    out["fine_symbols"] = _load_selection_artifact_fine_symbols(str(out["manifest_path"]))
    out["behavior_profile"] = _build_behavior_profile_from_style_metrics(out)
    out["behavior_profile_summary_line"] = _build_behavior_profile_summary_line(out["behavior_profile"])
    return out


def _build_behavior_profile_from_style_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    action_rates = metrics.get("action_rates") if isinstance(metrics.get("action_rates"), dict) else {}
    hold_rate = _safe_float(action_rates.get("hold")) or 0.0
    buy_rate = _safe_float(action_rates.get("buy")) or 0.0
    sell_rate = _safe_float(action_rates.get("sell")) or 0.0
    avg_pos = _safe_float(metrics.get("avg_target_position_ratio")) or 0.0
    avg_delta = _safe_float(metrics.get("avg_target_position_delta_abs")) or 0.0
    upper_hit = _safe_float(metrics.get("upper_boundary_hit_rate")) or 0.0
    stop_loss_derisk = _safe_float((metrics.get("risk_response") or {}).get("stop_loss_de_risk_rate")) or 0.0
    take_profit_derisk = _safe_float((metrics.get("risk_response") or {}).get("take_profit_de_risk_rate")) or 0.0
    take_profit_add = _safe_float((metrics.get("risk_response") or {}).get("take_profit_adding_risk_rate")) or 0.0

    if buy_rate >= 0.42 and avg_delta >= 0.09:
        entry_mode = "主动进攻"
    elif hold_rate >= 0.48 and buy_rate <= 0.28:
        entry_mode = "耐心等待"
    else:
        entry_mode = "均衡出手"

    if hold_rate >= 0.45:
        holding_mode = "耐心持有"
    elif hold_rate <= 0.32 and sell_rate >= 0.18:
        holding_mode = "主动轮动"
    else:
        holding_mode = "均衡持有"

    if upper_hit >= 0.35 or avg_pos >= 0.17:
        sizing_mode = "高仓位冲击"
    elif avg_pos <= 0.12:
        sizing_mode = "轻仓试探"
    else:
        sizing_mode = "中性仓位"

    if stop_loss_derisk >= 0.60:
        stop_loss_mode = "止损快降风险"
    elif stop_loss_derisk <= 0.30:
        stop_loss_mode = "止损降风险偏慢"
    else:
        stop_loss_mode = "止损降风险中性"

    if take_profit_add >= 0.15:
        take_profit_mode = "顺风敢加风险"
    elif take_profit_derisk >= 0.50:
        take_profit_mode = "顺风先锁利润"
    else:
        take_profit_mode = "顺风持平推进"

    return {
        "entry_mode": entry_mode,
        "holding_mode": holding_mode,
        "sizing_mode": sizing_mode,
        "stop_loss_mode": stop_loss_mode,
        "take_profit_mode": take_profit_mode,
    }


def _build_behavior_profile_summary_line(profile: dict[str, Any]) -> str:
    if not isinstance(profile, dict) or not profile:
        return ""
    parts = [
        str(profile.get("entry_mode") or "").strip(),
        str(profile.get("holding_mode") or "").strip(),
        str(profile.get("sizing_mode") or "").strip(),
        str(profile.get("stop_loss_mode") or "").strip(),
        str(profile.get("take_profit_mode") or "").strip(),
    ]
    parts = [p for p in parts if p]
    return "｜".join(parts)


def _build_style_divergence_pair_row(
    *,
    trader_a: str,
    trader_b: str,
    by_trader: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    metrics_a = by_trader.get(str(trader_a)) or {}
    metrics_b = by_trader.get(str(trader_b)) or {}
    ar_a = metrics_a.get("action_rates") or {}
    ar_b = metrics_b.get("action_rates") or {}
    sa = set(metrics_a.get("symbols_traded") or [])
    sb = set(metrics_b.get("symbols_traded") or [])
    fa = set(metrics_a.get("fine_symbols") or [])
    fb = set(metrics_b.get("fine_symbols") or [])
    risk_a = metrics_a.get("risk_response") or {}
    risk_b = metrics_b.get("risk_response") or {}
    return {
        "trader_a": str(trader_a),
        "trader_b": str(trader_b),
        "a": str(trader_a),
        "b": str(trader_b),
        "action_rates_cosine": _cosine_sim_3(ar_a, ar_b),
        "symbols_traded_jaccard": _jaccard(sa, sb),
        "fine_symbols_jaccard": _jaccard(fa, fb),
        "fine_top20_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 20),
        "fine_top50_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 50),
        "fine_top100_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 100),
        "profitability_diff": _abs_diff(metrics_a.get("profitability_mean"), metrics_b.get("profitability_mean")),
        "max_drawdown_diff": _abs_diff(metrics_a.get("max_drawdown_mean"), metrics_b.get("max_drawdown_mean")),
        "turnover_cost_ratio_diff": _abs_diff(metrics_a.get("turnover_cost_ratio"), metrics_b.get("turnover_cost_ratio")),
        "trade_win_rate_diff": _abs_diff(metrics_a.get("trade_win_rate_mean"), metrics_b.get("trade_win_rate_mean")),
        "avg_target_position_ratio_diff": _abs_diff(
            metrics_a.get("avg_target_position_ratio"),
            metrics_b.get("avg_target_position_ratio"),
        ),
        "stop_loss_de_risk_rate_diff": _abs_diff(
            risk_a.get("stop_loss_de_risk_rate"),
            risk_b.get("stop_loss_de_risk_rate"),
        ),
        "stop_loss_adding_risk_rate_diff": _abs_diff(
            risk_a.get("stop_loss_adding_risk_rate"),
            risk_b.get("stop_loss_adding_risk_rate"),
        ),
        "take_profit_de_risk_rate_diff": _abs_diff(
            risk_a.get("take_profit_de_risk_rate"),
            risk_b.get("take_profit_de_risk_rate"),
        ),
        "take_profit_adding_risk_rate_diff": _abs_diff(
            risk_a.get("take_profit_adding_risk_rate"),
            risk_b.get("take_profit_adding_risk_rate"),
        ),
    }


def _build_style_divergence_summary_block(
    *,
    pairs: list[dict[str, Any]],
    key: str,
) -> dict[str, Any] | None:
    vals = [float(p.get(key)) for p in pairs if isinstance(p, dict) and isinstance(p.get(key), (int, float))]
    if not vals:
        return None
    return {
        "n_pairs": int(len(vals)),
        "avg": float(sum(vals) / float(len(vals))),
        "min": float(min(vals)),
        "max": float(max(vals)),
    }


def _build_style_divergence_report_base(
    *,
    batch_id: str,
    mode: str,
    as_of_date: str,
    traders: list[str],
    by_trader: dict[str, Any],
    pairwise: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "report_kind": "rl_trader_style_divergence",
        "facts_only": True,
        "computed_at_utc": None,
        "batch_id": str(batch_id),
        "mode": str(mode),
        "as_of_date": str(as_of_date),
        "traders": list(traders),
        "by_trader": dict(by_trader),
        "pairwise": list(pairwise),
        "summary": {},
        "limits": {
            "note": "facts-only：风格分化报告只复用现有训练结果，不额外发明买卖规则。",
        },
    }


def _build_style_divergence_report(
    *,
    batch_id: str,
    mode: str,
    as_of_date: str,
    results_by_trader_type: dict[str, Any],
    compare_score_weight_audit: dict[str, Any] | None = None,
    training_schedule_profile_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_tt: dict[str, dict[str, Any]] = {}
    compare_by_trader = (
        compare_score_weight_audit.get("by_trader")
        if isinstance(compare_score_weight_audit, dict) and isinstance(compare_score_weight_audit.get("by_trader"), dict)
        else {}
    )
    schedule_profile_by_trader = (
        training_schedule_profile_audit.get("by_trader")
        if isinstance(training_schedule_profile_audit, dict)
        and isinstance(training_schedule_profile_audit.get("by_trader"), dict)
        else {}
    )
    for tt, node in (results_by_trader_type or {}).items():
        if not isinstance(node, dict) or node.get("status") != "done":
            continue
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        role_fields = _role_contract_fields_for_trader(str(tt))
        metrics = _extract_style_divergence_metrics_from_result(result if isinstance(result, dict) else {})
        metrics.update(role_fields)
        compare_meta = compare_by_trader.get(str(tt)) if isinstance(compare_by_trader.get(str(tt)), dict) else {}
        if compare_meta:
            metrics["compare_score_weights"] = dict(compare_meta.get("weights") or {})
            metrics["compare_score_weight_signature"] = str(compare_meta.get("signature") or "")
        schedule_meta = (
            schedule_profile_by_trader.get(str(tt))
            if isinstance(schedule_profile_by_trader.get(str(tt)), dict)
            else {}
        )
        if schedule_meta:
            metrics["training_schedule_profile"] = dict(schedule_meta.get("profile") or {})
            metrics["training_schedule_profile_signature"] = str(schedule_meta.get("signature") or "")
        by_tt[str(tt)] = metrics

    pairs: list[dict[str, Any]] = []
    tts = sorted(by_tt.keys())
    for i, a in enumerate(tts):
        for b in tts[i + 1 :]:
            pairs.append(
                _build_style_divergence_pair_row(
                    trader_a=str(a),
                    trader_b=str(b),
                    by_trader=by_tt,
                )
            )

    report = _build_style_divergence_report_base(
        batch_id=batch_id,
        mode=mode,
        as_of_date=as_of_date,
        traders=tts,
        by_trader=by_tt,
        pairwise=pairs,
    )
    try:
        for key in _STYLE_DIVERGENCE_SUMMARY_KEYS:
            block = _build_style_divergence_summary_block(pairs=pairs, key=key)
            if block is not None:
                report["summary"][str(key)] = block
        avg_cos = None
        avg_symbol_jaccard = None
        if "action_rates_cosine" in report["summary"]:
            report["avg_cosine_similarity"] = report["summary"]["action_rates_cosine"]["avg"]
            report["min_cosine_similarity"] = report["summary"]["action_rates_cosine"]["min"]
            report["max_cosine_similarity"] = report["summary"]["action_rates_cosine"]["max"]
            avg_cos = _safe_float(report["summary"]["action_rates_cosine"]["avg"])
        if "symbols_traded_jaccard" in report["summary"]:
            avg_symbol_jaccard = _safe_float(report["summary"]["symbols_traded_jaccard"]["avg"])

        critical_reasons: list[str] = []
        warning_reasons: list[str] = []
        if isinstance(avg_cos, (int, float)) and float(avg_cos) >= 0.97:
            critical_reasons.append(f"avg_action_rates_cosine_high:{float(avg_cos):.4f}")
        elif isinstance(avg_cos, (int, float)) and float(avg_cos) >= 0.94:
            warning_reasons.append(f"avg_action_rates_cosine_elevated:{float(avg_cos):.4f}")

        if isinstance(avg_symbol_jaccard, (int, float)) and float(avg_symbol_jaccard) >= 0.95:
            critical_reasons.append(f"avg_symbols_traded_overlap_high:{float(avg_symbol_jaccard):.4f}")
        elif isinstance(avg_symbol_jaccard, (int, float)) and float(avg_symbol_jaccard) >= 0.85:
            warning_reasons.append(f"avg_symbols_traded_overlap_elevated:{float(avg_symbol_jaccard):.4f}")

        for pair in pairs:
            if not isinstance(pair, dict):
                continue
            pair_name = f"{pair.get('a')}-{pair.get('b')}"
            pair_cos = _safe_float(pair.get("action_rates_cosine"))
            pair_symbol_overlap = _safe_float(pair.get("symbols_traded_jaccard"))
            if (
                isinstance(pair_cos, (int, float))
                and isinstance(pair_symbol_overlap, (int, float))
                and float(pair_cos) >= 0.995
                and float(pair_symbol_overlap) >= 0.95
            ):
                critical_reasons.append(
                    f"pairwise_behavior_overlap_critical:{pair_name}:{float(pair_cos):.4f}/{float(pair_symbol_overlap):.4f}"
                )
            elif (
                isinstance(pair_cos, (int, float))
                and isinstance(pair_symbol_overlap, (int, float))
                and float(pair_cos) >= 0.98
                and float(pair_symbol_overlap) >= 0.85
            ):
                warning_reasons.append(
                    f"pairwise_behavior_overlap_warning:{pair_name}:{float(pair_cos):.4f}/{float(pair_symbol_overlap):.4f}"
                )

        alert_level = "ok"
        alert_reasons: list[str] = []
        if critical_reasons:
            alert_level = "critical"
            alert_reasons = critical_reasons
        elif warning_reasons:
            alert_level = "warning"
            alert_reasons = warning_reasons
        research_gate = _build_research_divergence_gate(
            divergence_alert_level=alert_level,
            divergence_alert_reasons=alert_reasons,
        )
        report["summary"]["divergence_alert_level"] = alert_level
        report["summary"]["divergence_alert_reasons"] = alert_reasons
        report["summary"]["research_gate_status"] = str(research_gate.get("status") or "")
        report["summary"]["can_claim_independent_alpha_leg"] = bool(
            research_gate.get("can_claim_independent_alpha_leg")
        )
        report["summary"]["research_gate_summary_line"] = str(research_gate.get("summary_line") or "")
        if isinstance(compare_score_weight_audit, dict) and compare_score_weight_audit:
            report["summary"]["compare_score_weight_audit"] = dict(compare_score_weight_audit)
            report["compare_score_weight_audit"] = dict(compare_score_weight_audit)
        if isinstance(training_schedule_profile_audit, dict) and training_schedule_profile_audit:
            report["summary"]["training_schedule_profile_audit"] = dict(training_schedule_profile_audit)
            report["training_schedule_profile_audit"] = dict(training_schedule_profile_audit)
        report["research_divergence_gate"] = dict(research_gate)
    except (
        RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS,
        RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS,
    ):
        pass
    try:
        from datetime import datetime as _dt

        report["computed_at_utc"] = _dt.utcnow().isoformat() + "Z"
    except (ImportError, ModuleNotFoundError, AttributeError, TypeError, ValueError):
        pass
    return report


def _apply_style_divergence_manifest_metadata(
    *,
    manifest_path: Path,
    trader_type: str,
    batch_id: str,
    as_of_date: str,
    mode: str,
    homo_path: Path,
    own_metrics: dict[str, Any],
    pairs: list[dict[str, Any]],
    research_gate: dict[str, Any] | None = None,
    training_schedule_profile: dict[str, Any] | None = None,
    result_node: dict[str, Any] | None = None,
) -> bool:
    if not manifest_path.exists():
        return False
    try:
        mobj = json.loads(manifest_path.read_text(encoding="utf-8"))
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return False
    if not isinstance(mobj, dict):
        return False
    meta0 = mobj.get("metadata")
    if not isinstance(meta0, dict):
        meta0 = {}
        mobj["metadata"] = meta0

    role_fields = _role_contract_fields_for_trader(str(trader_type))
    meta0.update(role_fields)
    pairwise_vs = [p for p in pairs if p.get("a") == trader_type or p.get("b") == trader_type]
    training_schedule_profile = (
        dict(training_schedule_profile or {})
        if isinstance(training_schedule_profile, dict)
        else {}
    )
    if training_schedule_profile:
        meta0["training_schedule_profile"] = dict(training_schedule_profile)
    meta0["homogeneity_report"] = {
        "facts_only": True,
        "batch_id": str(batch_id),
        "as_of_date": str(as_of_date),
        "mode": str(mode),
        "homogeneity_report_path": str(homo_path.as_posix()),
        "own_metrics": dict(own_metrics or {}),
        "pairwise_vs": pairwise_vs,
        "research_gate": dict(research_gate or {}),
        "training_schedule_profile": training_schedule_profile,
        **role_fields,
    }
    meta0["style_divergence_report"] = {
        "facts_only": True,
        "batch_id": str(batch_id),
        "as_of_date": str(as_of_date),
        "mode": str(mode),
        "report_path": str(homo_path.as_posix()),
        "own_metrics": dict(own_metrics or {}),
        "pairwise_vs": pairwise_vs,
        "research_gate": dict(research_gate or {}),
        "training_schedule_profile": training_schedule_profile,
        **role_fields,
    }
    meta0["role_observation_fit_audit"] = _build_role_observation_fit_audit(
        trader_type=str(trader_type),
        manifest_meta=meta0,
    )
    reward_pack_summary = _build_reward_candidate_pack_summary(
        manifest_meta=meta0,
        trader_type=str(trader_type),
    )
    if isinstance(reward_pack_summary, dict):
        meta0["reward_candidate_pack_summary"] = reward_pack_summary
    execution_friction_summary = _build_execution_friction_summary(
        result_node=dict(result_node or {}) if isinstance(result_node, dict) else {},
    )
    meta0["execution_friction_summary"] = execution_friction_summary
    meta0["research_divergence_gate"] = dict(research_gate or {})
    manifest_path.write_text(
        json.dumps(mobj, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return True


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


def _build_initial_batch_results(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
    out_path: Path,
) -> dict[str, Any]:
    execution = _build_serial_execution_record(args=args)
    return {
        "status": "running",
        "batch_id": bid,
        "mode": str(mode),
        "as_of_date": as_of_date,
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "results_by_trader_type": {},
        "training_preflight": dict(training_preflight),
        "is_stub": False,
        "execution": execution,
        "result_path": str(out_path.as_posix()),
        "last_path": str(_RL_TRAINING_BATCH_LAST_PATH.as_posix()),
    }


def _initialize_training_batch_runtime(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    out_dir = _RL_TRAINING_BATCH_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{bid}.json"
    results = _build_initial_batch_results(
        mode=str(mode),
        bid=bid,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        training_preflight=training_preflight,
        out_path=out_path,
    )
    results["started_at_utc"] = _utc_now_iso()
    return {
        "out_path": out_path,
        "results": results,
        "should_publish_active_training_task": not bool(args.inner_child_run),
    }


def _start_training_batch_runtime(
    *,
    mode: str,
    bid: str,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    sched_path: Path,
    auto_ymd: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    job_key = _derive_training_job_key(mode=str(mode))
    batch_started_at = time.monotonic()
    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_training_batch",
        stage="start",
        receipt_id=bid,
        payload=_build_batch_start_receipt_payload(
            bid=bid,
            mode=str(mode),
            args=args,
            traders=traders,
            as_of_date=str(as_of_date),
            sched_path=sched_path,
            auto_ymd=str(auto_ymd or ""),
            training_preflight=training_preflight,
        ),
    )
    batch_runtime = _initialize_training_batch_runtime(
        mode=str(mode),
        bid=bid,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        training_preflight=training_preflight,
    )
    return {
        "job_key": job_key,
        "batch_started_at": batch_started_at,
        "out_path": batch_runtime["out_path"],
        "results": batch_runtime["results"],
        "should_publish_active_training_task": bool(batch_runtime["should_publish_active_training_task"]),
    }


def _build_batch_start_receipt_payload(
    *,
    bid: str,
    mode: str,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    sched_path: Path,
    auto_ymd: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": bid,
        "mode": str(mode),
        "trader_types": list(traders),
        "device": str(args.device),
        "seed": int(args.seed),
        "as_of_date": str(as_of_date),
        "schedule_path": str(sched_path.as_posix()),
        "snapshot_latest_stock_daily_ymd": str(auto_ymd or ""),
        "training_preflight_summary": dict(
            training_preflight.get("summary") if isinstance(training_preflight.get("summary"), dict) else {}
        ),
    }


def _build_batch_execution_record(
    *,
    requested_max_parallel_traders: int,
    effective_max_parallel_traders: int,
    serial_fallback: bool,
    parallelized_by_batch_runner: bool,
    wave_count: int,
    waves: list[Any] | None = None,
    clean_after: bool,
    preflight_before: list[dict[str, Any]] | None = None,
    preflight_after: list[dict[str, Any]] | None = None,
    child_batches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "requested_max_parallel_traders": int(requested_max_parallel_traders),
        "effective_max_parallel_traders": int(effective_max_parallel_traders),
        "serial_fallback": bool(serial_fallback),
        "parallelized_by_batch_runner": bool(parallelized_by_batch_runner),
        "wave_count": int(wave_count),
        "waves": list(waves or []),
        "clean_after": bool(clean_after),
        "preflight_before": list(preflight_before or []),
        "preflight_after": list(preflight_after or []),
        "child_batches": list(child_batches or []),
    }


def _build_serial_execution_record(*, args: argparse.Namespace) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(args.max_parallel_traders),
        effective_max_parallel_traders=1,
        serial_fallback=True,
        parallelized_by_batch_runner=False,
        wave_count=0,
        clean_after=True,
    )


def _build_parallel_execution_record(*, execution: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(
            execution.get("requested_max_parallel_traders") or args.max_parallel_traders
        ),
        effective_max_parallel_traders=int(execution.get("effective_max_parallel_traders") or 1),
        serial_fallback=bool(execution.get("serial_fallback")),
        parallelized_by_batch_runner=True,
        wave_count=int(execution.get("wave_count") or 0),
        waves=list(execution.get("waves") or []),
        clean_after=bool(execution.get("clean_after")),
        preflight_before=list(execution.get("preflight_before") or []),
        preflight_after=list(execution.get("preflight_after") or []),
    )


def _build_residual_training_execution_record(
    *,
    args: argparse.Namespace,
    residuals: list[dict[str, Any]],
) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(args.max_parallel_traders),
        effective_max_parallel_traders=0,
        serial_fallback=False,
        parallelized_by_batch_runner=True,
        wave_count=0,
        clean_after=False,
        preflight_before=list(residuals),
        preflight_after=list(residuals),
    )


def _build_repeat_result_entry(
    *,
    repeat_item: dict[str, Any],
    continue_overrides: dict[str, dict[str, Any]],
    trader_type: str,
    repeat_search_signature: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    trader_overrides = dict(continue_overrides.get(str(trader_type)) or {})
    return {
        "repeat_index": int(repeat_item.get("repeat_index") or 0),
        "repeat_total": int(repeat_item.get("repeat_total") or 0),
        "seed": int(repeat_item.get("seed") or 0),
        "repeat_seed_offset": int(repeat_item.get("repeat_seed_offset") or 0),
        "repeat_seed_stride": int(repeat_item.get("repeat_seed_stride") or 0),
        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
        "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
        "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
        "continue_override_artifact_id": str(trader_overrides.get("force_continue_artifact_id") or ""),
        "continue_override_source": str(trader_overrides.get("force_continue_source") or ""),
        "selection_reuse_run_id": str(trader_overrides.get("selection_reuse_run_id") or ""),
        "selection_artifact_path": str(trader_overrides.get("selection_artifact_path") or ""),
        "search_signature": dict(repeat_search_signature),
        "result": result,
    }


def _write_batch_results(
    *,
    results: dict[str, Any],
    out_path: Path,
    publish_last: bool = True,
) -> None:
    # Stable "last" pointer for handoff. Hidden inner-child runs keep their own batch artifact
    # but must not clobber the outer manual/formal batch "last" view.
    _write_json_atomic_and_last(
        path=out_path,
        payload=results,
        last_path=(_RL_TRAINING_BATCH_LAST_PATH if bool(publish_last) else None),
    )


def _mark_batch_terminal(
    *,
    results: dict[str, Any],
    status: str,
    reason: str | None = None,
) -> None:
    results["status"] = str(status)
    results["finished_at_utc"] = _utc_now_iso()
    if reason is None:
        results.pop("reason", None)
    else:
        results["reason"] = str(reason)


def _finalize_failed_parallel_child_batch(
    *,
    results: dict[str, Any],
    write_results: Callable[[], None],
) -> dict[str, Any]:
    _mark_batch_terminal(results=results, status="failed", reason="child_batch_failed")
    write_results()
    return results


def _finalize_successful_training_batch(
    *,
    results: dict[str, Any],
    as_of_date: str,
    inner_child_run: bool,
    write_results: Callable[[], None],
) -> dict[str, Any]:
    _mark_batch_terminal(results=results, status="finished")
    write_results()

    if not bool(inner_child_run):
        try:
            results["cloud_review_training_post_eval"] = _trigger_training_post_eval_cloud_review_for_batch(
                as_of_date=str(as_of_date),
                batch_results=results,
                trigger_source="run_rl_training_from_schedule",
            )
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as cloud_exc:  # pragma: no cover
            results["cloud_review_training_post_eval"] = {
                "generated": False,
                "error": str(cloud_exc),
            }
        write_results()

    return results


def _build_batch_started_active_event_detail(
    *,
    mode: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    summary = training_preflight.get("summary") if isinstance(training_preflight.get("summary"), dict) else {}
    return {
        "mode": str(mode),
        "training_preflight_summary": dict(summary),
    }


def _build_active_training_profile_by_trader(
    *,
    traders: list[str],
    results: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    profile_by_trader: dict[str, dict[str, Any]] = {}
    results_by_trader = results.get("results_by_trader_type") or {}
    results_by_trader = results_by_trader if isinstance(results_by_trader, dict) else {}
    for tt in traders:
        node = results_by_trader.get(str(tt))
        node = node if isinstance(node, dict) else {}
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        repeat_summary = node.get("repeat_summary") if isinstance(node.get("repeat_summary"), dict) else {}
        profile_by_trader[str(tt)] = {
            "window_days": int(planned.get("window_days") or 0),
            "formal_repeat_runs": int(repeat_summary.get("repeat_runs_planned") or 0),
            "observation_schema_version": str(meta.get("observation_schema_version") or ""),
            "stage1_timesteps": int(meta.get("stage1_timesteps") or 0),
            "stage2_timesteps": int(meta.get("stage2_timesteps") or 0),
        }
    return profile_by_trader


def _build_active_training_progress_metrics(
    *,
    completed_units: int,
    total_traders: int,
    batch_started_at: float,
) -> dict[str, Any]:
    total_units = max(int(total_traders), 1)
    completed = max(0, min(int(completed_units), total_units))
    elapsed = max(time.monotonic() - batch_started_at, 0.0)
    eta_seconds = None
    if completed > 0 and completed < total_units and elapsed > 0:
        eta_seconds = elapsed * (float(total_units - completed) / float(completed))
    return {
        "completed": int(completed),
        "total_units": int(total_units),
        "progress_pct": round(float(completed) / float(total_units) * 100.0, 2),
        "elapsed_seconds": round(float(elapsed), 3),
        "eta_seconds": round(float(eta_seconds), 3) if eta_seconds is not None else None,
    }


def _resolve_active_training_effective_parallel(
    *,
    effective_max_parallel_traders_override: int | None,
    results: dict[str, Any],
    args: argparse.Namespace,
    active_traders: list[str],
    traders: list[str],
) -> int:
    return int(
        effective_max_parallel_traders_override
        or ((results.get("execution") or {}).get("effective_max_parallel_traders"))
        or (1 if not active_traders else min(int(args.max_parallel_traders), len(traders)))
    )


def _build_active_training_task_payload(
    *,
    status: str,
    mode: str,
    bid: str,
    traders: list[str],
    active_traders: list[str],
    completed_units: int,
    batch_started_at: float,
    args: argparse.Namespace,
    results: dict[str, Any],
    as_of_date: str,
    sched_path: Path,
    out_path: Path,
    last_event: str,
    last_event_detail: dict[str, Any] | None = None,
    effective_max_parallel_traders_override: int | None = None,
) -> dict[str, Any]:
    progress_metrics = _build_active_training_progress_metrics(
        completed_units=completed_units,
        total_traders=len(traders),
        batch_started_at=batch_started_at,
    )
    return {
        "status": str(status),
        "training_kind": str(mode),
        "batch_id": str(bid),
        "targets": list(traders),
        "active_traders": list(active_traders),
        "completed_units": int(progress_metrics["completed"]),
        "total_units": int(progress_metrics["total_units"]),
        "progress_pct": progress_metrics["progress_pct"],
        "elapsed_seconds": progress_metrics["elapsed_seconds"],
        "eta_seconds": progress_metrics["eta_seconds"],
        "started_at_utc": str(results.get("started_at_utc") or _utc_now_iso()),
        "as_of_date": str(as_of_date),
        "schedule_path": str(sched_path.as_posix()),
        "device": str(args.device),
        "requested_max_parallel_traders": int(args.max_parallel_traders),
        "effective_max_parallel_traders": _resolve_active_training_effective_parallel(
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            results=results,
            args=args,
            active_traders=active_traders,
            traders=traders,
        ),
        "last_event": str(last_event),
        "last_event_detail": dict(last_event_detail or {}),
        "profile_by_trader": _build_active_training_profile_by_trader(
            traders=traders,
            results=results,
        ),
        "result_path": str(out_path.as_posix()),
    }


def _write_json_atomic_and_last(
    *,
    path: Path,
    payload: dict[str, Any],
    last_path: Path | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)
    if last_path is not None:
        last_path.parent.mkdir(parents=True, exist_ok=True)
        last_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def _persist_style_divergence_report(
    *,
    batch_id: str,
    report: dict[str, Any],
) -> Path:
    homo_path = _RL_TRAINING_HOMOGENEITY_DIR / f"{batch_id}.json"
    _write_json_atomic_and_last(
        path=homo_path,
        payload=report,
        last_path=_RL_TRAINING_HOMOGENEITY_LAST_PATH,
    )
    return homo_path


def _write_style_divergence_manifest_metadata(
    *,
    batch_id: str,
    as_of_date: str,
    mode: str,
    homo_path: Path,
    homo_report: dict[str, Any],
    training_schedule_profile_audit: dict[str, Any],
    results: dict[str, Any],
) -> None:
    by_tt = homo_report.get("by_trader") if isinstance(homo_report.get("by_trader"), dict) else {}
    tts = [str(x) for x in (homo_report.get("traders") or []) if str(x).strip()]
    pairs = homo_report.get("pairwise") if isinstance(homo_report.get("pairwise"), list) else []
    research_gate = (
        homo_report.get("research_divergence_gate")
        if isinstance(homo_report.get("research_divergence_gate"), dict)
        else {}
    )
    results_by_trader = results.get("results_by_trader_type") if isinstance(results.get("results_by_trader_type"), dict) else {}
    schedule_profiles = (
        training_schedule_profile_audit.get("by_trader")
        if isinstance(training_schedule_profile_audit.get("by_trader"), dict)
        else {}
    )
    for tt in tts:
        own_metrics = dict(by_tt.get(tt) or {})
        mp0 = str(own_metrics.get("manifest_path") or "")
        if not mp0:
            continue
        result_node = results_by_trader.get(str(tt)) if isinstance(results_by_trader.get(str(tt)), dict) else {}
        schedule_node = schedule_profiles.get(str(tt)) if isinstance(schedule_profiles.get(str(tt)), dict) else {}
        _apply_style_divergence_manifest_metadata(
            manifest_path=_host_path_from_container_path(mp0),
            trader_type=str(tt),
            batch_id=str(batch_id),
            as_of_date=str(as_of_date),
            mode=str(mode),
            homo_path=homo_path,
            own_metrics=own_metrics,
            pairs=pairs,
            research_gate=dict(research_gate or {}),
            training_schedule_profile=(
                schedule_node.get("profile") if isinstance(schedule_node.get("profile"), dict) else {}
            ),
            result_node=(result_node.get("result") if isinstance(result_node.get("result"), dict) else {}),
        )


def _attach_style_divergence_result_paths(*, results: dict[str, Any], homo_path: Path) -> None:
    results["homogeneity_report_path"] = str(homo_path.as_posix())
    results["homogeneity_report_last_path"] = str(_RL_TRAINING_HOMOGENEITY_LAST_PATH.as_posix())


def _update_active_training_task(
    *,
    should_publish: bool,
    job_key: str,
    task_id: str,
    payload: dict[str, Any],
) -> None:
    if not should_publish:
        return
    upsert_active_training_task(
        job_key=job_key,
        task_id=str(task_id),
        payload=payload,
    )


def _publish_active_training_task_update(
    *,
    should_publish: bool,
    job_key: str,
    task_id: str,
    status: str,
    mode: str,
    bid: str,
    traders: list[str],
    active_traders: list[str],
    completed_units: int,
    batch_started_at: float,
    args: argparse.Namespace,
    results: dict[str, Any],
    as_of_date: str,
    sched_path: Path,
    out_path: Path,
    last_event: str,
    last_event_detail: dict[str, Any] | None = None,
    effective_max_parallel_traders_override: int | None = None,
) -> None:
    _update_active_training_task(
        should_publish=should_publish,
        job_key=job_key,
        task_id=str(task_id),
        payload=_build_active_training_task_payload(
            status=status,
            mode=mode,
            bid=bid,
            traders=traders,
            active_traders=active_traders,
            completed_units=completed_units,
            batch_started_at=batch_started_at,
            args=args,
            results=results,
            as_of_date=as_of_date,
            sched_path=sched_path,
            out_path=out_path,
            last_event=last_event,
            last_event_detail=last_event_detail,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
        ),
    )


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
