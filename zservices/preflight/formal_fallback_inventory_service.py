"""
文件路径：zservices/preflight/formal_fallback_inventory_service.py
文件名：formal_fallback_inventory_service.py
文件职责：
- 只读盘点正式生产链中的 fallback / 降级面；
- 同时扫描源码线索与当前 runtime/交易计划产物中的实际触发情况；
- 输出退役优先级建议，不改变订单、仓位、账户、模型或正式 latest/manifest。
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "formal_fallback_inventory_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "formal_fallback_inventory_history"

DEFAULT_SCAN_ROOTS: tuple[str, ...] = (
    "zservices/trading",
    "zservices/accounting",
    "zservices/jobs/data_update_scheduler",
    "zservices/data",
    "strategies",
    "share",
)

_EXCLUDE_DIR_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "reports",
    "runtime_data",
    "temp",
}

_SURFACES: tuple[dict[str, Any], ...] = (
    {
        "surface_id": "order_signal_meta_budget_fallback",
        "title": "订单层信号预算兜底",
        "category": "orders_and_seat_budget",
        "production_layer": "trading_plan_order_builder",
        "formal_behavior_impact": "orders",
        "business_harm": "high",
        "retirement_priority": "P0_replace_with_data_quality_fix",
        "current_policy": "retire_candidate",
        "recommendation": "修正 live seat budget / seat_state_snapshot 供给，订单层不再从 signal meta 反向兜底预算。",
        "retirement_condition": "team_account_exposure + team_seat_budget + seat_state_snapshot 对所有正式 seat 输出完整预算，且连续交易日 fallback_count=0。",
        "patterns": (r"signal_meta_budget_fallback", r"seat_budget_signal_fallback_count"),
    },
    {
        "surface_id": "seat_ledger_named_seat_budget_limit_fallback",
        "title": "命名席位账本缺预算限制兜底",
        "category": "orders_and_seat_budget",
        "production_layer": "trading_plan_generate_plan_inputs",
        "formal_behavior_impact": "orders",
        "business_harm": "high",
        "retirement_priority": "P0_replace_with_data_quality_fix",
        "current_policy": "retire_candidate",
        "recommendation": "补齐 seat ledger 命名席位预算字段，避免交易计划输入层用 team_seat_budget 限制字段替代。",
        "retirement_condition": "seat_ledger_history/last 对正式 4 seat 均有命名预算字段，计划产物不再出现该 constraint。",
        "patterns": (r"seat_ledger_named_seat_missing_budget_limit_fallback",),
    },
    {
        "surface_id": "selector_legacy_traditional_fallback_lane",
        "title": "正式 LGBM 选股失败后回旧规则选股",
        "category": "stock_selection",
        "production_layer": "StockSelector",
        "formal_behavior_impact": "selection",
        "business_harm": "high",
        "retirement_priority": "P1_retire_to_fail_fast",
        "current_policy": "formal_disabled_compat_explicit_only",
        "recommendation": "正式选股主链不可用时应显式失败，推动修 registry/模型/数据；旧规则仅允许显式测试/研究兼容开关。",
        "retirement_condition": "正式默认已禁用；后续若测试/研究兼容入口无消费者，再物理删除 legacy_traditional_fallback_lane。",
        "patterns": (r"legacy_traditional_fallback_lane", r"legacy_fallback_active"),
    },
    {
        "surface_id": "account_epoch_cold_start_seed",
        "title": "账户 reset 后冷启动 seed",
        "category": "accounting",
        "production_layer": "paper_trading/account_snapshot",
        "formal_behavior_impact": "account_config",
        "business_harm": "medium",
        "retirement_priority": "P1_add_expiry_guard",
        "current_policy": "reset_day_only",
        "recommendation": "仅允许 reset 当日产生空仓初始资金快照；后续日期仍未接上真实 replay 应显式报错。",
        "retirement_condition": "已加 reset_day 过期保护；paper replay 足够窗口后自动切回真实回放，超期 seed 阻断正式计划导出。",
        "patterns": (r"paper_window_too_short_after_epoch_reset", r"account_seed_source"),
    },
    {
        "surface_id": "rl_serving_rule_fallback_blocked",
        "title": "RL serving 失败阻断旧规则回退",
        "category": "rl_serving",
        "production_layer": "trader_rl_serving",
        "formal_behavior_impact": "selection",
        "business_harm": "protective",
        "retirement_priority": "KEEP_FAIL_CLOSED",
        "current_policy": "keep_fail_closed",
        "recommendation": "保留 fallback_blocked=true；这是防止旧规则静默回流的保护性失败。",
        "retirement_condition": "不退役；只可加强错误可观测性。",
        "patterns": (r"fallback_blocked", r"decision_source.*rl_error"),
    },
    {
        "surface_id": "stock_basic_future_snapshot_fallback",
        "title": "stock_basic 近未来版本快照兜底",
        "category": "data_quality",
        "production_layer": "stock_basic_snapshot",
        "formal_behavior_impact": "selection_features",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_formal_default",
        "current_policy": "formal_disabled_compat_explicit_only",
        "recommendation": "正式推理、训练和账户暴露默认只读 <= as_of_date 的 stock_basic 快照；近未来快照只允许显式研究/测试兼容。",
        "retirement_condition": "正式默认已禁用；后续若研究/测试兼容入口无消费者，可物理删除 allow_future_fallback 分支。",
        "patterns": (r"nearest_future_global_versioned_snapshot", r"fallback_used"),
    },
    {
        "surface_id": "style_fit_missing_degraded_ranker_result_retained",
        "title": "style_fit 证据缺失时保留 LGBM 排序",
        "category": "stock_selection",
        "production_layer": "stock_selector_lgbm_ranker",
        "formal_behavior_impact": "selection_ranking",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_fail_fast",
        "current_policy": "formal_fail_fast",
        "recommendation": "正式 blend 权重 >0 时必须保证 shadow artifact 与逐票预测可用；缺失时阻断选股评分。",
        "retirement_condition": "已改为明确 error；后续验收重点是自动维护 style_fit shadow，避免正式链因缺产物失败。",
        "patterns": (r"style_fit_missing_fail_fast_for_formal_blend", r"style_fit_shadow_model_missing_for_formal_blend"),
    },
    {
        "surface_id": "position_sizing_candidate_safe_fallback",
        "title": "PositionSizing 候选模式未放行时回正式安全模式",
        "category": "position_sizing",
        "production_layer": "position_sizing",
        "formal_behavior_impact": "position_size",
        "business_harm": "low",
        "retirement_priority": "KEEP_UNTIL_CANDIDATE_RETIRED",
        "current_policy": "keep_fail_closed",
        "recommendation": "保留显式 fail-closed，但候选模式长期不推进时应删除候选开关，减少读板噪音。",
        "retirement_condition": "候选 sizing 模式正式退役或正式晋级后，删除 safe fallback 分支。",
        "patterns": (r"candidate_mode_safe_fallback", r"bayes_kelly_not_ready"),
    },
    {
        "surface_id": "rebalance_scheduler_candidate_safe_fallback",
        "title": "RebalanceScheduler 候选模式未放行时回 static_urgency_v1",
        "category": "rebalance_scheduler",
        "production_layer": "rebalance_scheduler",
        "formal_behavior_impact": "order_timing",
        "business_harm": "low",
        "retirement_priority": "KEEP_UNTIL_CANDIDATE_RETIRED",
        "current_policy": "keep_fail_closed",
        "recommendation": "正式默认已是 static_urgency_v1；若 successor 长期不用，应退役候选 fallback 分支。",
        "retirement_condition": "learning_intent_successor_v1 在调度层晋级或退役后，删除候选 safe fallback。",
        "patterns": (r"fallback_to_static_urgency_v1", r"static_urgency_v1_fallback"),
    },
    {
        "surface_id": "trading_calendar_workday_fallback",
        "title": "交易日历工作日兜底",
        "category": "data_quality",
        "production_layer": "calendar_service",
        "formal_behavior_impact": "data_window",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "生产日历服务只读本地 SSOT；覆盖不足时返回明确错误，不再生成工作日兜底。",
        "retirement_condition": "源码中的工作日兜底生成方法和枚举已移除；保留上游对历史来源字符串的防御识别。",
        "patterns": (r"_get_workday_fallback", r"WORKDAY_FALLBACK"),
    },
    {
        "surface_id": "unified_symbol_placeholder_fallback",
        "title": "股票池占位符 fallback",
        "category": "data_quality",
        "production_layer": "unified_symbol_service",
        "formal_behavior_impact": "selection_universe",
        "business_harm": "high",
        "retirement_priority": "P1_fail_fast_for_formal_selection",
        "current_policy": "formal_disabled_compat_explicit_only",
        "recommendation": "正式选股遇到 fallback 股票池必须失败；底层占位符只可在显式 allow_fallback_symbols 的测试/诊断入口使用。",
        "retirement_condition": "正式默认已禁用；后续若测试/诊断入口无消费者，再物理删除 _build_fallback_stock_symbols。",
        "patterns": (r"_build_fallback_stock_symbols", r"source.*fallback"),
    },
    {
        "surface_id": "rl_promotion_degraded_read_metrics",
        "title": "RL 晋级评估 degraded_read 指标",
        "category": "model_governance",
        "production_layer": "rl_incumbent_registry",
        "formal_behavior_impact": "model_promotion",
        "business_harm": "medium",
        "retirement_priority": "P1_rebuild_evidence_quality",
        "current_policy": "controlled_degraded_read",
        "recommendation": "晋级评估应逐步替换 degraded_read 来源，避免弱证据长期支撑 promote 结论；历史 registry 中已存在的 degraded_read 只能作为旧证据提示。",
        "retirement_condition": "生产端已修订为缺 after-fee 证据时输出 missing，不再新写 *_degraded_read 指标；当前 registry 的 degraded_read 只读标记为历史证据，等新训练/晋级刷新后自然退出。",
        "patterns": (r"degraded_read", r"profitability_mean_degraded_read"),
    },
)


def _resolve_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _is_excluded(path: Path) -> bool:
    return any(part in _EXCLUDE_DIR_NAMES for part in path.parts)


def _iter_python_files(*, repo_root: Path, scan_roots: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for root_name in scan_roots:
        root = repo_root / root_name
        if not root.exists():
            continue
        if root.is_file() and root.suffix == ".py":
            files.append(root)
            continue
        for path in root.rglob("*.py"):
            rel = path.relative_to(repo_root)
            if _is_excluded(rel):
                continue
            files.append(path)
    return sorted({str(path): path for path in files}.values(), key=lambda p: p.as_posix())


def _scan_source_refs(
    *,
    repo_root: Path,
    scan_roots: tuple[str, ...],
    max_refs_per_surface: int,
) -> dict[str, list[dict[str, Any]]]:
    compiled = {
        str(surface["surface_id"]): [re.compile(str(pattern)) for pattern in surface.get("patterns", ())]
        for surface in _SURFACES
    }
    refs: dict[str, list[dict[str, Any]]] = {str(surface["surface_id"]): [] for surface in _SURFACES}
    for path in _iter_python_files(repo_root=repo_root, scan_roots=scan_roots):
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        rel = path.relative_to(repo_root).as_posix()
        for lineno, line in enumerate(lines, start=1):
            for surface_id, regexes in compiled.items():
                if len(refs[surface_id]) >= int(max_refs_per_surface):
                    continue
                if not any(regex.search(line) for regex in regexes):
                    continue
                refs[surface_id].append(
                    {
                        "path": rel,
                        "line": int(lineno),
                        "snippet": line.strip()[:220],
                    }
                )
    return refs


def _latest_plan_dir(repo_root: Path) -> Path | None:
    plans_root = repo_root / "reports" / "trader_plans"
    if not plans_root.exists():
        return None
    dirs = sorted([path for path in plans_root.iterdir() if path.is_dir()], key=lambda p: p.name)
    return dirs[-1] if dirs else None


def _append(evidence: dict[str, list[dict[str, Any]]], surface_id: str, row: dict[str, Any]) -> None:
    evidence.setdefault(surface_id, []).append(row)


def _count_nested_string(value: Any, needle: str) -> int:
    if isinstance(value, dict):
        return sum(_count_nested_string(v, needle) for v in value.values())
    if isinstance(value, list):
        return sum(_count_nested_string(v, needle) for v in value)
    return 1 if str(value) == needle else 0


def _scan_plan_runtime(*, repo_root: Path, evidence: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    latest_dir = _latest_plan_dir(repo_root)
    summary: dict[str, Any] = {
        "latest_plan_dir": latest_dir.relative_to(repo_root).as_posix() if latest_dir else None,
        "plan_files_scanned": 0,
    }
    if latest_dir is None:
        return summary
    for path in sorted(latest_dir.glob("trading_plan*.json")):
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        summary["plan_files_scanned"] = int(summary["plan_files_scanned"]) + 1
        rel = path.relative_to(repo_root).as_posix()
        diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
        executable = (
            diagnostics.get("executable_orders")
            if isinstance(diagnostics.get("executable_orders"), dict)
            else {}
        )
        fallback_count = int(executable.get("seat_budget_signal_fallback_count") or 0)
        if fallback_count > 0:
            _append(
                evidence,
                "order_signal_meta_budget_fallback",
                {
                    "path": rel,
                    "count": fallback_count,
                    "preview": executable.get("seat_budget_signal_fallback_preview") or [],
                },
            )
        constraint_count = _count_nested_string(
            payload,
            "seat_ledger_named_seat_missing_budget_limit_fallback",
        )
        if constraint_count > 0:
            _append(
                evidence,
                "seat_ledger_named_seat_budget_limit_fallback",
                {
                    "path": rel,
                    "count": int(constraint_count),
                },
            )
        rebalance = (
            executable.get("rebalance_scheduler")
            if isinstance(executable.get("rebalance_scheduler"), dict)
            else {}
        )
        if rebalance.get("candidate_mode_safe_fallback") or "fallback" in str(rebalance.get("reason") or ""):
            _append(
                evidence,
                "rebalance_scheduler_candidate_safe_fallback",
                {
                    "path": rel,
                    "status": rebalance.get("status"),
                    "reason": rebalance.get("reason"),
                    "candidate_mode_safe_fallback": rebalance.get("candidate_mode_safe_fallback"),
                },
            )
        position_sizing = (
            diagnostics.get("position_sizing_preview")
            if isinstance(diagnostics.get("position_sizing_preview"), dict)
            else {}
        )
        formal_boundary = (
            position_sizing.get("formal_boundary")
            if isinstance(position_sizing.get("formal_boundary"), dict)
            else {}
        )
        if formal_boundary.get("candidate_mode_safe_fallback") or str(position_sizing.get("status") or "") == "degraded":
            _append(
                evidence,
                "position_sizing_candidate_safe_fallback",
                {
                    "path": rel,
                    "status": position_sizing.get("status"),
                    "reason": position_sizing.get("reason"),
                    "candidate_mode_safe_fallback": formal_boundary.get("candidate_mode_safe_fallback"),
                },
            )
        if '"fallback_blocked": true' in json.dumps(payload, ensure_ascii=False).lower():
            _append(evidence, "rl_serving_rule_fallback_blocked", {"path": rel, "status": "blocked"})
    return summary


def _scan_runtime_files(*, repo_root: Path, evidence: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    runtime_summary: dict[str, Any] = {}
    selector_status = _safe_read_json(repo_root / "runtime_data" / "stock_selector_status.json")
    if isinstance(selector_status, dict):
        stats = selector_status.get("performance_stats") if isinstance(selector_status.get("performance_stats"), dict) else {}
        legacy_count = int(stats.get("legacy_fallback_count") or 0)
        if legacy_count > 0:
            _append(
                evidence,
                "selector_legacy_traditional_fallback_lane",
                {
                    "path": "runtime_data/stock_selector_status.json",
                    "legacy_fallback_count": legacy_count,
                    "legacy_fallback_reason_counts": stats.get("legacy_fallback_reason_counts") or {},
                },
            )
        runtime_summary["selector_legacy_fallback_count"] = legacy_count

    stock_selection = _safe_read_json(repo_root / "runtime_data" / "stock_selection_by_trader.json")
    if isinstance(stock_selection, dict):
        by_trader = (
            stock_selection.get("stock_selection_by_trader")
            if isinstance(stock_selection.get("stock_selection_by_trader"), dict)
            else {}
        )
        for trader, row in by_trader.items():
            diagnostics = row.get("diagnostics") if isinstance(row, dict) and isinstance(row.get("diagnostics"), dict) else {}
            stock_basic = (
                diagnostics.get("stock_basic_snapshot")
                if isinstance(diagnostics.get("stock_basic_snapshot"), dict)
                else {}
            )
            if bool(stock_basic.get("fallback_used")):
                _append(
                    evidence,
                    "stock_basic_future_snapshot_fallback",
                    {
                        "path": "runtime_data/stock_selection_by_trader.json",
                        "trader": str(trader),
                        "snapshot": dict(stock_basic),
                    },
                )
            missing_count = int(diagnostics.get("style_fit_formal_blend_missing_count") or 0)
            if missing_count > 0:
                _append(
                    evidence,
                    "style_fit_missing_degraded_ranker_result_retained",
                    {
                        "path": "runtime_data/stock_selection_by_trader.json",
                        "trader": str(trader),
                        "missing_count": missing_count,
                        "policy": diagnostics.get("style_fit_missing_policy"),
                    },
                )

    paper = _safe_read_json(repo_root / "runtime_data" / "paper_trading_last.json")
    if isinstance(paper, dict):
        paper_text = json.dumps(paper, ensure_ascii=False)
        if "paper_window_too_short_after_epoch_reset" in paper_text or "_seed_paper" in str(paper.get("run_id") or ""):
            _append(
                evidence,
                "account_epoch_cold_start_seed",
                {
                    "path": "runtime_data/paper_trading_last.json",
                    "status": paper.get("status"),
                    "run_id": paper.get("run_id"),
                    "window_end": paper.get("window_end"),
                },
            )

    registry = _safe_read_json(repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    if isinstance(registry, dict):
        registry_text = json.dumps(registry, ensure_ascii=False)
        degraded_count = registry_text.count("degraded_read")
        if degraded_count > 0:
            _append(
                evidence,
                "rl_promotion_degraded_read_metrics",
                {
                    "path": "runtime_data/trader_rl_incumbent_registry.json",
                    "degraded_read_occurrences": int(degraded_count),
                },
            )
    return runtime_summary


def _surface_status(*, surface: dict[str, Any], evidence_count: int) -> str:
    policy = str(surface.get("current_policy") or "")
    if evidence_count > 0:
        if policy == "keep_fail_closed":
            return "protective_triggered"
        return "active_triggered"
    if policy == "keep_fail_closed":
        return "protective_not_triggered"
    return "not_observed_in_current_runtime"


def generate_formal_fallback_inventory(
    *,
    repo_root: str | Path | None = None,
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
    write: bool = True,
    max_source_refs_per_surface: int = 20,
    max_evidence_samples_per_surface: int = 20,
) -> dict[str, Any]:
    """Generate a facts-only inventory for formal-chain fallback surfaces."""
    root = (Path(repo_root) if repo_root is not None else _resolve_repo_root()).resolve()
    source_refs = _scan_source_refs(
        repo_root=root,
        scan_roots=scan_roots,
        max_refs_per_surface=int(max_source_refs_per_surface),
    )
    runtime_evidence: dict[str, list[dict[str, Any]]] = {str(surface["surface_id"]): [] for surface in _SURFACES}
    plan_summary = _scan_plan_runtime(repo_root=root, evidence=runtime_evidence)
    runtime_summary = _scan_runtime_files(repo_root=root, evidence=runtime_evidence)

    surfaces: list[dict[str, Any]] = []
    for surface in _SURFACES:
        surface_id = str(surface["surface_id"])
        evidence = list(runtime_evidence.get(surface_id) or [])
        source = list(source_refs.get(surface_id) or [])
        row = {k: v for k, v in surface.items() if k != "patterns"}
        row.update(
            {
                "source_ref_count": int(len(source)),
                "source_ref_samples": source[: int(max_source_refs_per_surface)],
                "current_runtime_triggered": bool(evidence),
                "current_runtime_evidence_count": int(len(evidence)),
                "current_runtime_evidence_samples": evidence[: int(max_evidence_samples_per_surface)],
                "status": _surface_status(surface=surface, evidence_count=len(evidence)),
            }
        )
        surfaces.append(row)

    priority_counts = Counter(str(row.get("retirement_priority") or "") for row in surfaces)
    policy_counts = Counter(str(row.get("current_policy") or "") for row in surfaces)
    status_counts = Counter(str(row.get("status") or "") for row in surfaces)
    behavior_counts = Counter(str(row.get("formal_behavior_impact") or "") for row in surfaces)
    active = [row for row in surfaces if bool(row.get("current_runtime_triggered"))]
    retire_first = [
        row
        for row in surfaces
        if str(row.get("retirement_priority") or "").startswith(("P0", "P1"))
        and str(row.get("current_policy") or "") != "keep_fail_closed"
    ]
    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": f"formal_fallback_inventory_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "status": "ok",
        "inputs": {
            "repo_root": str(root).replace("\\", "/"),
            "scan_roots": list(scan_roots),
            "scanned_plan_summary": plan_summary,
            "runtime_summary": runtime_summary,
        },
        "summary": {
            "surface_count": int(len(surfaces)),
            "active_triggered_surface_count": int(len(active)),
            "active_triggered_surface_ids": [str(row.get("surface_id")) for row in active],
            "priority_counts": dict(priority_counts),
            "policy_counts": dict(policy_counts),
            "status_counts": dict(status_counts),
            "formal_behavior_impact_counts": dict(behavior_counts),
            "retire_first_surface_ids": [str(row.get("surface_id")) for row in retire_first],
        },
        "governance_policy": {
            "default": "正式链 fallback 默认应退役或转 fail-fast；只读诊断和保护性 fail-closed 例外。",
            "do_not_silently_mask": "模型、账户、选股、订单、仓位、正式数据窗口失败不得用旧逻辑/假数据包装成正常结果。",
            "preferred_fix": "优先提高数据、模型、账户和席位预算供给质量，而不是新增门禁或扩大兜底。",
        },
        "surfaces": surfaces,
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{out['run_id']}.json", out)
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\", "/"),
        }
    return out


__all__ = [
    "DEFAULT_SCAN_ROOTS",
    "OUT_HIST_DIR",
    "OUT_LAST",
    "generate_formal_fallback_inventory",
]
