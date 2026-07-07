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
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import TypedDict

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "formal_fallback_inventory_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "formal_fallback_inventory_history"

DEFAULT_SCAN_ROOTS: tuple[str, ...] = (
    "zservices/trading",
    "zservices/training",
    "zservices/sector",
    "zservices/preflight",
    "zservices/accounting",
    "zservices/jobs/data_update_scheduler",
    "zservices/data",
    "strategies",
    "share",
    "tools",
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

JsonObject = dict[str, object]


class FormalFallbackSurfaceSpec(TypedDict):
    surface_id: str
    title: str
    category: str
    production_layer: str
    formal_behavior_impact: str
    business_harm: str
    retirement_priority: str
    current_policy: str
    recommendation: str
    retirement_condition: str
    patterns: tuple[str, ...]


class SourceRefRow(TypedDict):
    path: str
    line: int
    snippet: str


class RuntimeEvidenceRow(TypedDict, total=False):
    path: str
    count: int
    preview: object
    status: object
    reason: object
    candidate_mode_safe_fallback: object
    trader: str
    snapshot: JsonObject
    missing_count: int
    policy: object
    run_id: object
    window_end: object
    degraded_read_occurrences: int
    degraded_read_refs_preview: list[str]


RuntimeEvidenceMap = dict[str, list[RuntimeEvidenceRow]]


class PlanRuntimeScanSummary(TypedDict):
    latest_plan_dir: str | None
    plan_files_scanned: int


_SURFACES: tuple[FormalFallbackSurfaceSpec, ...] = (
    {
        "surface_id": "account_epoch_cold_start_seed",
        "title": "账户 reset 后初始状态 seed",
        "category": "accounting",
        "production_layer": "paper_trading/account_snapshot",
        "formal_behavior_impact": "account_config",
        "business_harm": "not_fallback",
        "retirement_priority": "KEEP_RESET_SEED",
        "current_policy": "not_fallback_reset_seed",
        "recommendation": "保留 reset 当日 20 万现金、0 持股的初始状态事实；它不是替代业务结果，后续日期仍必须等待真实 replay / 正式工作流。",
        "retirement_condition": "不退役 reset seed；只禁止把 reset seed 延用到 reset 后续交易日或伪装成历史 replay。",
        "patterns": (
            r"paper_window_too_short_after_epoch_reset",
            r"account_seed_source",
            r"formal_account_epoch_initial_state",
        ),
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
        "surface_id": "style_fit_missing_degraded_ranker_result_retained",
        "title": "style_fit 正式 blend 缺证据时 fail-fast",
        "category": "stock_selection",
        "production_layer": "stock_selector_lgbm_ranker",
        "formal_behavior_impact": "selection_ranking",
        "business_harm": "protective",
        "retirement_priority": "KEEP_FAIL_CLOSED",
        "current_policy": "keep_fail_closed",
        "recommendation": "保留 formal blend 缺证据即 fail-fast；它阻止把缺失 style_fit 证据包装成仍可正式使用的排序结果。",
        "retirement_condition": "不退役；后续只继续提升 style_fit shadow 产物可用性、错误可观测性和读板说明。",
        "patterns": (
            r"style_fit_missing_fail_fast_for_formal_blend",
            r"style_fit_shadow_model_missing_for_formal_blend",
        ),
    },
    {
        "surface_id": "rl_promotion_degraded_read_metrics",
        "title": "RL 晋级评估 degraded_read 风险残留",
        "category": "model_governance",
        "production_layer": "rl_incumbent_registry",
        "formal_behavior_impact": "model_promotion",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_current_epoch",
        "current_policy": "retired_current_epoch_missing_on_weak_evidence",
        "recommendation": "当前新纪元 registry 应避免 degraded_read；后续晋级缺 after-fee 证据时必须输出 missing，不得用 profitability_mean 降级替代。",
        "retirement_condition": "inventory 只扫描当前正式 registry 的晋级 source 字段；真正清零条件是正式 incumbent summary 不再引用 profitability_mean_degraded_read。",
        "patterns": (r"profitability_mean_degraded_read",),
    },
)



def _resolve_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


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
            if rel.as_posix() == "zservices/preflight/formal_fallback_inventory_service.py":
                continue
            files.append(path)
    return sorted({str(path): path for path in files}.values(), key=lambda p: p.as_posix())


def _scan_source_refs(
    *,
    repo_root: Path,
    scan_roots: tuple[str, ...],
    max_refs_per_surface: int,
) -> dict[str, list[SourceRefRow]]:
    compiled = {
        str(surface["surface_id"]): [re.compile(str(pattern)) for pattern in surface.get("patterns", ())]
        for surface in _SURFACES
    }
    refs: dict[str, list[SourceRefRow]] = {str(surface["surface_id"]): [] for surface in _SURFACES}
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


def _append(evidence: RuntimeEvidenceMap, surface_id: str, row: RuntimeEvidenceRow) -> None:
    evidence.setdefault(surface_id, []).append(row)


def _count_nested_string(value: object, needle: str) -> int:
    if isinstance(value, dict):
        return sum(_count_nested_string(v, needle) for v in value.values())
    if isinstance(value, list):
        return sum(_count_nested_string(v, needle) for v in value)
    return 1 if str(value) == needle else 0


def _int_value(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _scan_plan_runtime(*, repo_root: Path, evidence: RuntimeEvidenceMap) -> PlanRuntimeScanSummary:
    latest_dir = _latest_plan_dir(repo_root)
    summary: PlanRuntimeScanSummary = {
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
        diagnostics = _as_dict(payload.get("diagnostics"))
        executable = _as_dict(diagnostics.get("executable_orders"))
        fallback_count = _int_value(executable.get("seat_budget_signal_fallback_count"))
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
        rebalance = _as_dict(executable.get("rebalance_scheduler"))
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
        position_sizing = _as_dict(diagnostics.get("position_sizing_preview"))
        formal_boundary = _as_dict(position_sizing.get("formal_boundary"))
        if formal_boundary.get("candidate_mode_safe_fallback"):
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


def _scan_runtime_files(*, repo_root: Path, evidence: RuntimeEvidenceMap) -> JsonObject:
    runtime_summary: JsonObject = {}
    stock_selection = _safe_read_json(repo_root / "runtime_data" / "stock_selection_by_trader.json")
    if isinstance(stock_selection, dict):
        by_trader = _as_dict(stock_selection.get("stock_selection_by_trader"))
        for trader, row in by_trader.items():
            diagnostics = _as_dict(_as_dict(row).get("diagnostics"))
            stock_basic = _as_dict(diagnostics.get("stock_basic_snapshot"))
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
            missing_count = _int_value(diagnostics.get("style_fit_formal_blend_missing_count"))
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
        degraded_refs = _collect_registry_degraded_read_refs(registry)
        if degraded_refs:
            _append(
                evidence,
                "rl_promotion_degraded_read_metrics",
                {
                    "path": "runtime_data/trader_rl_incumbent_registry.json",
                    "degraded_read_occurrences": int(len(degraded_refs)),
                    "degraded_read_refs_preview": list(degraded_refs[:8]),
                },
            )
    return runtime_summary


def _collect_registry_degraded_read_refs(registry: Mapping[str, object]) -> list[str]:
    refs: list[str] = []
    incumbents = _as_dict(registry.get("incumbents"))
    for trader, payload in incumbents.items():
        summary = _as_dict(_as_dict(payload).get("summary"))
        for key, value in summary.items():
            if not str(key).endswith("_source"):
                continue
            source = str(value or "")
            if "profitability_mean_degraded_read" not in source:
                continue
            refs.append(f"{trader}.{key}={source}")
    return refs


def _surface_status(*, surface: Mapping[str, object], evidence_count: int) -> str:
    policy = str(surface.get("current_policy") or "")
    if evidence_count > 0:
        if policy == "keep_fail_closed":
            return "protective_triggered"
        if policy == "not_fallback_reset_seed":
            return "reset_seed_observed"
        return "active_triggered"
    if policy == "keep_fail_closed":
        return "protective_not_triggered"
    if policy == "not_fallback_reset_seed":
        return "reset_seed_not_observed"
    return "not_observed_in_current_runtime"


def _counts_as_active_fallback(row: Mapping[str, object]) -> bool:
    if not bool(row.get("current_runtime_triggered")):
        return False
    policy = str(row.get("current_policy") or "")
    return policy not in {"keep_fail_closed", "not_fallback_reset_seed"}


def generate_formal_fallback_inventory(
    *,
    repo_root: str | Path | None = None,
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
    write: bool = True,
    max_source_refs_per_surface: int = 20,
    max_evidence_samples_per_surface: int = 20,
) -> JsonObject:
    """Generate a facts-only inventory for formal-chain fallback surfaces."""
    root = (Path(repo_root) if repo_root is not None else _resolve_repo_root()).resolve()
    source_refs = _scan_source_refs(
        repo_root=root,
        scan_roots=scan_roots,
        max_refs_per_surface=int(max_source_refs_per_surface),
    )
    runtime_evidence: RuntimeEvidenceMap = {str(surface["surface_id"]): [] for surface in _SURFACES}
    plan_summary = _scan_plan_runtime(repo_root=root, evidence=runtime_evidence)
    runtime_summary = _scan_runtime_files(repo_root=root, evidence=runtime_evidence)

    surfaces: list[JsonObject] = []
    for surface in _SURFACES:
        surface_id = str(surface["surface_id"])
        evidence = list(runtime_evidence.get(surface_id) or [])
        source = list(source_refs.get(surface_id) or [])
        row: JsonObject = {k: v for k, v in surface.items() if k != "patterns"}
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
    active = [row for row in surfaces if _counts_as_active_fallback(row)]
    retire_first = [
        row
        for row in surfaces
        if str(row.get("retirement_priority") or "").startswith(("P0", "P1"))
        and str(row.get("current_policy") or "")
        not in {
            "keep_fail_closed",
            "not_fallback_reset_seed",
            "retired_current_epoch_missing_on_weak_evidence",
        }
    ]
    run_id = uuid.uuid4().hex[:12]
    out: JsonObject = {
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
