"""
文件路径: zservices/preflight/invisible_mainline_scan_service.py
文件名: invisible_mainline_scan_service.py
主要功能/职责: 只读扫描代码库中可能绕开 scheduler->trading_plan_generation_service 的"隐形主线"入口，生成 facts-only SSOT 报告用于反脑裂与治理。
"""

from __future__ import annotations

import ast
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NotRequired, TypedDict

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "invisible_mainline_scan_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "invisible_mainline_scan_history"


TARGET_MODULE = "zservices.trading.trading_plan_generation_service"
TARGET_FUNC = "generate_trading_plan_for_date"


@dataclass(frozen=True)
class ScanFinding:
    path: str
    line: int
    col: int
    kind: str
    detail: str


@dataclass(frozen=True)
class ClassifiedFinding:
    finding: ScanFinding
    rel_path: str
    classification: str
    governance_action: str
    risk_note: str


class ScanFindingRow(TypedDict):
    path: str
    line: int
    col: int
    kind: str
    detail: str


class ClassifiedFindingRow(ScanFindingRow):
    rel_path: str
    classification: str
    governance_action: str
    risk_note: str


class InvisibleMainlineScanInputs(TypedDict):
    repo_root: str
    target: str
    allowed_paths: list[str]
    exclude_dirs: list[str]
    scanned_py_files: int


class InvisibleMainlineScanSummary(TypedDict):
    total_findings: int
    allowed_findings: int
    suspicious_findings: int
    suspicious_by_classification: dict[str, int]


class InvisibleMainlineScanArtifacts(TypedDict):
    last: str
    history_dir: str


class InvisibleMainlineScanPayload(TypedDict):
    run_id: str
    generated_at: str
    facts_only: bool
    inputs: InvisibleMainlineScanInputs
    summary: InvisibleMainlineScanSummary
    status: str
    suspicious_findings: list[ClassifiedFindingRow]
    suspicious_findings_sample: list[ClassifiedFindingRow]
    artifacts: NotRequired[InvisibleMainlineScanArtifacts]


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _iter_python_files(*, repo_root: Path, exclude_dirs: set[str]) -> list[Path]:
    out: list[Path] = []
    for p in repo_root.rglob("*.py"):
        parts = set(p.parts)
        if any(d in parts for d in exclude_dirs):
            continue
        out.append(p)
    return out


def _scan_file_for_target_calls(*, path: Path) -> list[ScanFinding]:
    """Scan a single python file for direct calls/imports of TARGET_FUNC."""
    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        # facts-only：语法错误本身不在本扫描职责内，交给语法闸门处理
        return []

    imported_names: set[str] = set()
    imported_modules: set[str] = set()
    findings: list[ScanFinding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and str(node.module or "") == TARGET_MODULE:
            for alias in node.names or []:
                if alias.name == TARGET_FUNC:
                    imported_names.add(str(alias.asname or alias.name))
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="import_from",
                            detail=f"from {TARGET_MODULE} import {TARGET_FUNC}",
                        )
                    )

        if isinstance(node, ast.Import):
            for alias in node.names or []:
                if alias.name == TARGET_MODULE:
                    imported_modules.add(str(alias.asname or alias.name))
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="import_module",
                            detail=f"import {TARGET_MODULE}",
                        )
                    )

        if isinstance(node, ast.Call):
            fn = node.func
            # direct call: generate_trading_plan_for_date(...)
            if isinstance(fn, ast.Name) and str(fn.id) in imported_names:
                findings.append(
                    ScanFinding(
                        path=str(path).replace("\\", "/"),
                        line=int(getattr(node, "lineno", 0) or 0),
                        col=int(getattr(node, "col_offset", 0) or 0),
                        kind="call",
                        detail=f"{TARGET_FUNC}(...)",  # facts-only summary
                    )
                )
            # module call: tpg.generate_trading_plan_for_date(...)
            if isinstance(fn, ast.Attribute) and str(fn.attr) == TARGET_FUNC:
                base = fn.value
                if isinstance(base, ast.Name) and str(base.id) in imported_modules:
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="call",
                            detail=f"{base.id}.{TARGET_FUNC}(...)",
                        )
                    )

    return findings


def _classify_suspicious_finding(*, finding: ScanFinding, repo_root: Path) -> ClassifiedFinding:
    rel = str(Path(finding.path).resolve().relative_to(repo_root)).replace("\\", "/")
    classification = "needs_owner_review"
    governance_action = "review_before_allowing_or_migrating"
    risk_note = "未归类调用点；进入治理前必须确认是否会写正式计划、订单、仓位或正式 latest。"

    if rel.startswith("tools/checks/"):
        classification = "diagnostic_check_tool"
        governance_action = "keep_as_manual_or_ci_check_if_output_is_not_formal_plan"
        risk_note = "检查工具调用；重点确认只用于人工/CI 诊断，不写正式计划链。"
    elif rel.startswith("zservices/trading/trading_plan_generation_service_modules/"):
        classification = "canonical_internal_runtime_bind"
        governance_action = "keep_inside_canonical_generator_boundary"
        risk_note = "交易计划 canonical 内部模块运行时绑定；用于稳定 monkeypatch/内部 helper，不是外部第二主线。"
    elif rel == "zui/pages/trading_plan_page.py":
        classification = "ui_availability_probe_review_required"
        governance_action = "review_ui_trigger_boundary_and_prefer_request_or_readonly_probe"
        risk_note = "UI 页面导入计划生成入口；需确认只是可用性检查或正式触发，不在 UI 内绕过 scheduler 写正式产物。"
    elif rel == "tools/run_rl_training_from_schedule.py":
        classification = "formal_latest_plan_input_consistency_refresh_contract_governed"
        governance_action = "allow_only_with_latest_window_preflight_contract"
        risk_note = "RL 训练调度入口会为训练前一致性预检刷新正式最新计划根；已按契约限制为最新窗口、preflight 留痕与 fail-fast，不得补历史或写官方账本。"
    elif rel.endswith("_offline_compare_service.py"):
        classification = "offline_compare_evidence"
        governance_action = "allow_only_if_outputs_are_compare_or_sandbox_evidence"
        risk_note = "离线对照服务调用；需确认输出为 compare 证据，不覆盖正式 reports/trader_plans 或官方账本。"
    elif rel == "zservices/trading/production_aligned_replay_service.py":
        classification = "production_aligned_replay"
        governance_action = "allow_only_with_isolated_replay_outputs"
        risk_note = "生产对齐回放调用；必须保持 replay 场景隔离，不覆盖 official offline eval latest。"
    elif rel == "zservices/trading/team_gate_long_window_compare_service.py":
        classification = "long_window_compare_sandbox"
        governance_action = "allow_only_with_sandbox_root_and_no_formal_write"
        risk_note = "Team Gate 长窗研究调用；必须限制在 sandbox/compare 证据，不直接改变正式资金行为。"
    elif rel == "zservices/trading/trading_plan_backfill_service.py":
        classification = "formal_gap_fill_missing_only"
        governance_action = "allow_as_missing_only_gap_fill_with_existing_file_no_rewrite_contract"
        risk_note = "计划补洞服务调用；已治理为 missing-only，只补不存在的计划文件，不覆盖既有历史。"

    return ClassifiedFinding(
        finding=finding,
        rel_path=rel,
        classification=classification,
        governance_action=governance_action,
        risk_note=risk_note,
    )


def _classified_finding_to_row(item: ClassifiedFinding) -> ClassifiedFindingRow:
    return {
        "path": item.finding.path,
        "line": item.finding.line,
        "col": item.finding.col,
        "kind": item.finding.kind,
        "detail": item.finding.detail,
        "rel_path": item.rel_path,
        "classification": item.classification,
        "governance_action": item.governance_action,
        "risk_note": item.risk_note,
    }


def generate_invisible_mainline_scan_report(
    *,
    repo_root: Path | None = None,
    allowed_paths: list[str] | None = None,
    write: bool = True,
) -> InvisibleMainlineScanPayload:
    """Generate facts-only SSOT report about potential invisible mainlines.

    This does NOT change any trading behavior; it only scans source code.
    """
    root = Path(repo_root) if repo_root is not None else _resolve_repo_root()
    root = root.resolve()

    allowed_default = [
        "zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py",
        "zservices/trading/trading_plan_generation_service.py",
    ]
    allowed = [str(p).replace("\\", "/") for p in (allowed_paths or allowed_default)]
    allowed_set = set(allowed)

    exclude_dirs = {
        ".git",
        ".venv",
        "__pycache__",
        "runtime_data",
        "reports",
    }

    files = _iter_python_files(repo_root=root, exclude_dirs=exclude_dirs)
    findings: list[ScanFinding] = []
    for p in files:
        findings.extend(_scan_file_for_target_calls(path=p))

    suspicious: list[ClassifiedFinding] = []
    allowed_hits: list[ScanFinding] = []
    for f in findings:
        rel = str(Path(f.path).resolve().relative_to(root)).replace("\\", "/")
        if rel in allowed_set or rel.startswith("tests/"):
            allowed_hits.append(f)
        else:
            suspicious.append(_classify_suspicious_finding(finding=f, repo_root=root))

    suspicious_by_classification: dict[str, int] = {}
    for item in suspicious:
        suspicious_by_classification[item.classification] = suspicious_by_classification.get(item.classification, 0) + 1

    run_id = uuid.uuid4().hex[:12]
    out: InvisibleMainlineScanPayload = {
        "run_id": f"invisible_mainline_scan_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "repo_root": str(root).replace("\\", "/"),
            "target": f"{TARGET_MODULE}.{TARGET_FUNC}",
            "allowed_paths": list(allowed),
            "exclude_dirs": sorted(exclude_dirs),
            "scanned_py_files": int(len(files)),
        },
        "summary": {
            "total_findings": int(len(findings)),
            "allowed_findings": int(len(allowed_hits)),
            "suspicious_findings": int(len(suspicious)),
            "suspicious_by_classification": dict(sorted(suspicious_by_classification.items())),
        },
        "status": "ok" if not suspicious else "suspicious",
        "suspicious_findings": [_classified_finding_to_row(f) for f in suspicious],
        "suspicious_findings_sample": [_classified_finding_to_row(f) for f in suspicious[:20]],
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(
            OUT_HIST_DIR / f"{out['run_id']}_invisible_mainline_scan.json",
            out,
        )
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\", "/"),
        }

    return out


__all__ = ["OUT_LAST", "OUT_HIST_DIR", "generate_invisible_mainline_scan_report"]
