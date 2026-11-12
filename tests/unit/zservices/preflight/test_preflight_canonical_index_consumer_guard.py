# 文件路径：tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py
# 文件名：test_preflight_canonical_index_consumer_guard.py
# 文件职责：防回流护栏；约束生产代码不得重新消费 preflight 顶层 index shim。

from __future__ import annotations

import ast
import re
from pathlib import Path


def test_runtime_code_does_not_import_preflight_top_level_index_shims() -> None:
    root = Path(__file__).resolve().parents[4]
    shim_modules = {
        "zservices.preflight.asset_manifest_index_service",
        "zservices.preflight.context_hub_mongo_index_service",
        "zservices.preflight.coverage_readiness_index_service",
        "zservices.preflight.data_update_scheduler_preflight",
        "zservices.preflight.governance_inventory_index_service",
        "zservices.preflight.offline_eval_compare_index_service",
        "zservices.preflight.readout_index_service",
        "zservices.preflight.research_replay_sandbox_index_service",
        "zservices.preflight.review_readout_index_service",
    }
    shim_files = {
        root / Path(*module.split(".")).with_suffix(".py")
        for module in shim_modules
    }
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
            resolved = path.resolve()
            if resolved in shim_files:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "zservices.preflight" not in src:
                continue

            try:
                tree = ast.parse(src, filename=str(path))
            except SyntaxError as exc:  # pragma: no cover
                violations.append(f"{path.relative_to(root).as_posix()}: syntax_error: {exc}")
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in shim_modules:
                            violations.append(
                                f"{path.relative_to(root).as_posix()}: import {alias.name}"
                            )
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module in shim_modules:
                        violations.append(
                            f"{path.relative_to(root).as_posix()}: from {module} import ..."
                        )

    assert not violations, (
        "preflight 顶层 index shim 已退役；"
        "生产/UI/工具消费者应直接导入 canonical 子域入口。\n"
        + "\n".join(violations)
    )


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_selected_readout_consumers_use_canonical_preflight_entries() -> None:
    root = Path(__file__).resolve().parents[4]
    cases = [
        (
            "zui/services/system_overview_operations.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.context_hub_manifest_service"},
        ),
        (
            "zui/services/system_overview_operations.py",
            "zservices.preflight.context_hub_mongo.index_service",
            {"zservices.preflight.context_hub_mongo_service"},
        ),
        (
            "zui/services/manual_review_data_service.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.d1d2_evidence_chain_service"},
        ),
        (
            "tools/diagnostics/build_context_hub_manifest.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.context_hub_manifest_service"},
        ),
        (
            "tools/diagnostics/build_cognitive_asset_manifest.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.cognitive_asset_manifest_service"},
        ),
        (
            "tools/diagnostics/build_evaluation_asset_manifest.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.evaluation_asset_manifest_service"},
        ),
        (
            "tools/diagnostics/cache_governance_inventory.py",
            "zservices.preflight.governance_inventory.index_service",
            {"zservices.preflight.cache_governance_inventory_service"},
        ),
        (
            "tools/diagnostics/formal_fallback_inventory.py",
            "zservices.preflight.governance_inventory.index_service",
            {"zservices.preflight.formal_fallback_inventory_service"},
        ),
        (
            "tools/diagnostics/raw_snapshot_coverage_audit.py",
            "zservices.preflight.governance_inventory.index_service",
            {"zservices.preflight.raw_snapshot_coverage_audit_service"},
        ),
        (
            "tools/checks/no_scripts_imports_gate.py",
            "zservices.preflight.governance_inventory.index_service",
            {"zservices.preflight.import_surface_audit_service"},
        ),
        (
            "tools/diagnostics/cognitive_review_smoke.py",
            "zservices.preflight.readout.index_service",
            {
                "zservices.preflight.review_case_pack_service",
                "zservices.preflight.review_memory_service",
                "zservices.preflight.strategy_quality_service",
                "zservices.preflight.trading_plan_briefing_service",
            },
        ),
        (
            "tools/diagnostics/build_evidence_chain_freshness.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.evidence_chain_freshness_service"},
        ),
        (
            "tools/diagnostics/d1d2_evidence_chain_report.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.d1d2_evidence_chain_service"},
        ),
        (
            "tools/diagnostics/build_held_quality_for_team_gate_shadow.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.held_quality_for_team_gate_shadow_service"},
        ),
        (
            "tools/diagnostics/build_style_fit_shadow_report.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.style_fit_shadow_report_service"},
        ),
        (
            "tools/diagnostics/build_rl_attribution.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.rl_attribution_service"},
        ),
        (
            "tools/diagnostics/build_held_action_score_report.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.held_action_score_report_service"},
        ),
        (
            "tools/diagnostics/read_redis_readout_cache_status.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.redis_readout_cache_service"},
        ),
        (
            "zui/services/catalog_cache.py",
            "zservices.preflight.readout.index_service",
            {"zservices.preflight.redis_readout_cache_service"},
        ),
        (
            "tools/diagnostics/build_profit_path_diagnostics.py",
            "zservices.preflight.offline_eval_compare.index_service",
            {"zservices.preflight.profit_path_diagnostics_service"},
        ),
        (
            "tools/diagnostics/mirror_context_hub_to_mongo.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.context_hub_manifest_service"},
        ),
        (
            "tools/diagnostics/mirror_context_hub_to_mongo.py",
            "zservices.preflight.context_hub_mongo.index_service",
            {"zservices.preflight.context_hub_mongo_service"},
        ),
        (
            "tools/diagnostics/query_context_hub_index.py",
            "zservices.preflight.asset_manifest.index_service",
            {"zservices.preflight.context_hub_manifest_service"},
        ),
        (
            "tools/diagnostics/query_context_hub_index.py",
            "zservices.preflight.context_hub_mongo.index_service",
            {"zservices.preflight.context_hub_mongo_service"},
        ),
        (
            "tools/diagnostics/build_structure_intent_research_readout.py",
            "zservices.preflight.research_replay_sandbox.index_service",
            {"zservices.preflight.structure_intent_research_readout_service"},
        ),
        (
            "tools/diagnostics/build_structure_intent_phase1a_probe.py",
            "zservices.preflight.research_replay_sandbox.index_service",
            {"zservices.preflight.structure_intent_phase1a_probe_service"},
        ),
        (
            "tools/diagnostics/build_theme_structure_research_readout.py",
            "zservices.preflight.research_replay_sandbox.index_service",
            {"zservices.preflight.theme_structure_research_readout_service"},
        ),
        (
            "tools/diagnostics/build_theme_structure_forward_validation.py",
            "zservices.preflight.research_replay_sandbox.index_service",
            {"zservices.preflight.theme_structure_forward_validation_service"},
        ),
    ]

    violations: list[str] = []
    for relative_path, canonical_module, forbidden_modules in cases:
        modules = _imported_modules(root / relative_path)
        if canonical_module not in modules:
            violations.append(f"{relative_path}: missing {canonical_module}")
        for forbidden_module in sorted(forbidden_modules & modules):
            violations.append(f"{relative_path}: imports {forbidden_module}")

    assert violations == []


def test_remaining_preflight_direct_service_consumers_are_explicitly_allowlisted() -> None:
    root = Path(__file__).resolve().parents[4]
    allowed_direct_imports = {
        (
            "tools/diagnostics/analyze_continuation_shadow_held_windows.py",
            "zservices.preflight.structure_intent_phase1a_probe_service",
        ),
        (
            "tools/diagnostics/build_held_action_formal_candidate_evidence.py",
            "zservices.preflight.held_action_formal_candidate_evidence_service",
        ),
        (
            "tools/run_candidate_opportunity_boundary.py",
            "zservices.preflight.candidate_opportunity_boundary_service",
        ),
        (
            "tools/diagnostics/weekly_governance_review.py",
            "zservices.preflight.weekly_governance_review_service",
        ),
        (
            "tools/run_distribution_t_track_adjustment_once.py",
            "zservices.preflight.distribution_t_track_plan_adjustment_service",
        ),
        (
            "tools/run_distribution_t_track_adjustment_once.py",
            "zservices.preflight.trading_plan_briefing_service",
        ),
        (
            "tools/run_trader_plan_export_once.py",
            "zservices.preflight.trading_plan_briefing_service",
        ),
        (
            "zui/services/trading_plan_operations.py",
            "zservices.preflight.candidate_opportunity_boundary_service",
        ),
        (
            "zui/services/ai_trading_decision_data_service.py",
            "zservices.preflight.ai_trading_decision_exchange_service",
        ),
        (
            "tools/run_ai_trading_decision_exchange.py",
            "zservices.preflight.ai_trading_decision_exchange_service",
        ),
        (
            "tools/run_ai_trading_decision_exchange.py",
            "zservices.preflight.ai_trading_decision_request_service",
        ),
        (
            "tools/run_ai_trading_decision_shadow.py",
            "zservices.preflight.ai_trading_decision_exchange_service",
        ),
            (
                "tools/run_ai_trading_decision_shadow.py",
                "zservices.preflight.ai_trading_decision_shadow_service",
            ),
            (
                "tools/show_ai_trading_decision_forward_evaluation.py",
                "zservices.preflight.ai_trading_decision_forward_evaluation_service",
            ),
        (
            "tools/run_ai_trading_performance_retro.py",
            "zservices.preflight.ai_trading_performance_retro_service",
        ),
        (
            "tools/run_ai_stock_watch_maintenance.py",
            "zservices.preflight.ai_stock_watch_service",
        ),
        (
            "tools/show_ai_stock_watch.py",
            "zservices.preflight.ai_stock_watch_service",
        ),
        (
            "tools/run_ai_data_health_check.py",
            "zservices.preflight.raw_snapshot_coverage_audit_service",
        ),
            (
                "tools/recover_ai_trading_decision_epoch.py",
                "zservices.preflight.ai_trading_decision_epoch_recovery_service",
            ),
    }
    allowed_direct_import_reasons = {
        "tools/diagnostics/analyze_continuation_shadow_held_windows.py": (
            "仍消费 phase1a 私有 helper；不扩大 research_replay_sandbox canonical 到私有函数面。"
        ),
        "tools/diagnostics/build_held_action_formal_candidate_evidence.py": (
            "formal candidate 证据入口，迁移前需单独复核正式候选证据语义。"
        ),
        "tools/run_candidate_opportunity_boundary.py": (
            "冻结候选池的只读机会边界诊断，不接入资金、订单、冠军或晋级决策。"
        ),
        "tools/diagnostics/weekly_governance_review.py": (
            "周治理聚合会写 last/history 并触发多项治理产物，暂不纳入普通 readout 收口。"
        ),
        "tools/run_distribution_t_track_adjustment_once.py": (
            "T 轨与交易简报相邻入口，当前治理边界下暂停。"
        ),
        "tools/run_trader_plan_export_once.py": (
            "交易计划导出 CLI 依赖 briefing 输出口径，迁移前需单独复核。"
        ),
        "zui/services/trading_plan_operations.py": (
            "交易计划 UI facade 统一解析 current fair25d 的只读机会边界产物。"
        ),
        "zui/services/ai_trading_decision_data_service.py": (
            "交易计划页只读核对当前 AI policy 与 skill/schema bundle 身份，不写 exchange 产物。"
        ),
        "tools/run_ai_trading_decision_exchange.py": (
            "AI research exchange 的唯一 CLI 编排入口，直接调用 request 与 exchange canonical 服务。"
        ),
            "tools/run_ai_trading_decision_shadow.py": (
                "AI research shadow 的唯一 CLI 编排入口，直接调用 shadow 与 exchange canonical 服务。"
            ),
            "tools/show_ai_trading_decision_forward_evaluation.py": (
                "AI F/R/A 前瞻评价的唯一只读 CLI，不写账户、计划、registry 或正式状态。"
            ),
        "tools/run_ai_trading_performance_retro.py": (
            "AI performance-retro 研究产物的唯一准备/验证 CLI，不接入正式裁决。"
        ),
        "tools/run_ai_stock_watch_maintenance.py": (
            "research-only 关注池维护的唯一 CLI，复用 ai_stock_watch canonical 服务。"
        ),
        "tools/show_ai_stock_watch.py": (
            "research-only 关注股报告的唯一只读 CLI，复用 ai_stock_watch canonical 服务。"
        ),
        "tools/run_ai_data_health_check.py": (
            "AI 数据健康审计唯一编排 CLI，复用 raw coverage canonical 服务和既有下载入口。"
        ),
            "tools/recover_ai_trading_decision_epoch.py": (
                "A 轨研究账户纪元恢复的唯一 CLI；只执行显式 plan/apply 恢复入口，不读取离线评估产物。"
            ),
    }
    missing_reason_paths = sorted(
        relative_path
        for relative_path, _module in allowed_direct_imports
        if not str(allowed_direct_import_reasons.get(relative_path) or "").strip()
    )
    assert missing_reason_paths == []
    direct_service_pattern = re.compile(r"^zservices\.preflight\.[A-Za-z0-9_]+_service$")
    scan_roots = [
        root / "tools",
        root / "zui",
    ]

    found: set[tuple[str, str]] = set()
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "zservices.preflight" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            relative_path = path.relative_to(root).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module = str(alias.name or "")
                        if direct_service_pattern.match(module):
                            found.add((relative_path, module))
                elif isinstance(node, ast.ImportFrom):
                    module = str(node.module or "")
                    if direct_service_pattern.match(module):
                        found.add((relative_path, module))

    assert found == allowed_direct_imports
