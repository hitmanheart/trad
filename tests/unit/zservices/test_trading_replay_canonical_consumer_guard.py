"""
文件路径：tests/unit/zservices/test_trading_replay_canonical_consumer_guard.py
文件名：test_trading_replay_canonical_consumer_guard.py
文件职责：防回流护栏；约束新生产/工具/UI 消费者不得绕过 trading/replay canonical 入口直接扩散底层 replay 服务导入。
"""

from __future__ import annotations

import ast
from pathlib import Path

DIRECT_REPLAY_SERVICE_MODULES = {
    "zservices.trading.held_action_replay_sandbox_service",
    "zservices.trading.production_aligned_replay_service",
    "zservices.trading.stock_selection_snapshot_replay_service",
    "zservices.trading.trading_plan_backfill_service",
}

ALLOWED_DIRECT_REPLAY_SERVICE_CONSUMERS = {
    (
        "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/"
        "scheduler_training_mixin_trading_plan_offline_eval.py"
    ),
    "zservices/trading/held_action_replay_sandbox_service.py",
    "zservices/trading/production_aligned_replay_service.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py",
    "zservices/trading/trading_plan_backfill_service.py",
    "zservices/trading/replay/index_service.py",
}
ALLOWED_DIRECT_REPLAY_SERVICE_CONSUMER_REASONS = {
    (
        "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/"
        "scheduler_training_mixin_trading_plan_offline_eval.py"
    ): "scheduler 离线评估 mixin 属正式调度相邻链路，当前不强迁。",
    "zservices/trading/held_action_replay_sandbox_service.py": "replay 子域内部实现互调。",
    "zservices/trading/production_aligned_replay_service.py": "replay 子域内部实现互调。",
    "zservices/trading/replay/index_service.py": "canonical 入口自身允许导入底层实现并 re-export。",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py": (
        "只读构造当前 fair25d request 指纹，需使用 replay 私有身份 helper；不执行 replay。"
    ),
    "zservices/trading/trading_plan_backfill_service.py": "replay 子域内部实现互调。",
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_direct_replay_service_consumers_stay_classified_allowlisted() -> None:
    root = Path(__file__).resolve().parents[3]
    missing_reasons = sorted(
        relative
        for relative in ALLOWED_DIRECT_REPLAY_SERVICE_CONSUMERS
        if not str(ALLOWED_DIRECT_REPLAY_SERVICE_CONSUMER_REASONS.get(relative) or "").strip()
    )
    assert missing_reasons == []
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            src = path.read_text(encoding="utf-8", errors="ignore")
            if not any(module in src for module in DIRECT_REPLAY_SERVICE_MODULES):
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                imports_direct_service = False
                if isinstance(node, ast.Import):
                    imports_direct_service = any(
                        alias.name in DIRECT_REPLAY_SERVICE_MODULES for alias in node.names
                    )
                elif isinstance(node, ast.ImportFrom):
                    imports_direct_service = node.module in DIRECT_REPLAY_SERVICE_MODULES

                if imports_direct_service and relative not in ALLOWED_DIRECT_REPLAY_SERVICE_CONSUMERS:
                    violations.append(
                        f"{relative}: imports direct replay service; use "
                        "zservices.trading.replay.index_service for new consumers"
                    )

    assert violations == []


def test_selected_replay_cli_consumers_use_canonical_entry() -> None:
    root = Path(__file__).resolve().parents[3]
    canonical_module = "zservices.trading.replay.index_service"
    cases = [
        "tools/run_production_aligned_replay.py",
        "tools/backfill_trader_plans.py",
        "tools/diagnostics/build_held_action_replay_sandbox.py",
        "tools/rl_training_schedule_audit_helpers.py",
    ]

    violations: list[str] = []
    for relative in cases:
        modules = _imported_modules(root / relative)
        if canonical_module not in modules:
            violations.append(f"{relative}: missing {canonical_module}")
        for forbidden_module in sorted(DIRECT_REPLAY_SERVICE_MODULES & modules):
            violations.append(f"{relative}: imports {forbidden_module}")

    assert violations == []


def test_stock_selection_snapshot_replay_consumers_use_canonical_entry() -> None:
    root = Path(__file__).resolve().parents[3]
    canonical_module = "zservices.trading.replay.index_service"
    direct_module = "zservices.trading.stock_selection_snapshot_replay_service"
    cases = [
        "tools/replay_weekly_stock_selection_history.py",
        (
            "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/"
            "scheduler_training_mixin_trading_plan_offline_eval.py"
        ),
        "zservices/training/rl_training_runtime_eval_flow_helpers.py",
        (
            "zservices/trading/trading_plan_generation_service_modules/"
            "trading_plan_generation_service_arbitration_weights.py"
        ),
    ]

    violations: list[str] = []
    for relative in cases:
        modules = _imported_modules(root / relative)
        if canonical_module not in modules:
            violations.append(f"{relative}: missing {canonical_module}")
        if direct_module in modules:
            violations.append(f"{relative}: imports {direct_module}")

    assert violations == []
