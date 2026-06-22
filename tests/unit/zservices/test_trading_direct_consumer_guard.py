"""
文件路径：tests/unit/zservices/test_trading_direct_consumer_guard.py
文件名：test_trading_direct_consumer_guard.py
文件职责：防回流护栏；约束 tools/zui 新消费者不得继续扩散 zservices.trading 底层 service 直连导入。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def test_trading_direct_service_consumers_stay_explicitly_allowlisted() -> None:
    root = Path(__file__).resolve().parents[3]
    allowed_direct_imports = {
        ("tools/audit_trading_plan_exposure.py", "zservices.trading.trading_policy_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.promotion_evidence_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.score_return_calibration_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/calibrate_score_return_once.py", "zservices.trading.score_return_calibration_service"),
        ("tools/checks/check_position_sizing_auto_once.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/analyze_raw_vs_formal_research.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py", "zservices.trading.calendar_service"),
        ("tools/diagnostics/build_raw_trader_plan_adapter_smoke.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/build_research_account_snapshots.py", "zservices.trading.max_position_size_offline_compare_service"),
        ("tools/diagnostics/build_selection_score_saturation_diagnostics.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/compare_raw_vs_formal_plan_smoke.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/walk_forward_governance_report.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/weekly_governance_review.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/diagnostics/weekly_governance_review.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.position_sizing_mode_policy_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.score_return_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.promotion_evidence_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.score_return_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/replay_weekly_stock_selection_history.py", "zservices.trading.team_gate_long_window_compare_service"),
        ("tools/rl_evaluation_p1_facts.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/run_light_formal_vs_raw_compare_standard.py", "zservices.trading.production_aligned_replay_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.calendar_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.held_action_replay_sandbox_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.max_position_size_offline_compare_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.production_aligned_replay_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/run_weekend_offline_eval_once.py", "zservices.trading.paper_auto_evolution_service"),
        ("tools/trade_gate/offline_compare.py", "zservices.trading.trade_gate_offline_compare_service"),
        ("tools/update_position_sizing_posterior_once.py", "zservices.trading.position_sizing_posterior_service"),
        ("zui/pages/data_management_page_modules/download_business_logic.py", "zservices.trading.calendar_service"),
        ("zui/pages/promotion_review_page.py", "zservices.trading.promotion_evidence_service"),
        ("zui/pages/system_overview_page.py", "zservices.trading.promotion_evidence_service"),
        ("zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py", "zservices.trading.trading_policy_service"),
        ("zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py", "zservices.trading.calendar_service"),
    }
    allowed_direct_import_reasons = {
        "tools/audit_trading_plan_exposure.py": "只读交易策略暴露诊断，暂不扩大 policy canonical 面。",
        "tools/backfill_weekly_offline_eval_history.py": "周度离线评估回填编排，横跨校准、posterior 与 promotion 证据，需单独领域复核。",
        "tools/calibrate_score_return_once.py": "单次校准 CLI，属于 score-return 校准边界，暂不纳入 replay/readout 收口。",
        "tools/checks/check_position_sizing_auto_once.py": "仓位 sizing 自动检查相邻入口，触碰正式计划生成配置，暂停强迁。",
        "tools/diagnostics/analyze_raw_vs_formal_research.py": "raw-vs-formal 研究诊断，直接消费离线评估只读报告口径。",
        "tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py": "长窗 compare 归因诊断，仅取交易日历服务，后续需 calendar canonical 再迁。",
        "tools/diagnostics/build_raw_trader_plan_adapter_smoke.py": "raw trader plan 适配 smoke，贴近离线评估适配边界。",
        "tools/diagnostics/build_research_account_snapshots.py": "研究账户快照构造，依赖 max-position-size compare 内部研究口径。",
        "tools/diagnostics/build_selection_score_saturation_diagnostics.py": "选股分数饱和诊断，依赖交易计划生成候选输入口径。",
        "tools/diagnostics/compare_raw_vs_formal_plan_smoke.py": "raw/formal 计划 smoke，直接验证离线评估报告读取口径。",
        "tools/diagnostics/walk_forward_governance_report.py": "walk-forward 治理诊断，依赖交易计划生成 SSOT 配置构造。",
        "tools/diagnostics/weekly_governance_review.py": "周治理聚合，横跨校准与离线评估产物，不能按单一 readout 强迁。",
        "tools/refresh_bayes_evidence_closure.py": "Bayes evidence closure，触碰 posterior、score-return 与 sizing policy 证据链。",
        "tools/replay_weekly_offline_eval_history.py": "周度离线评估重放编排，横跨校准、posterior 与 promotion 证据。",
        "tools/replay_weekly_stock_selection_history.py": "Team Gate 长窗 compare 重放入口，涉及 Team Gate research compare。",
        "tools/rl_evaluation_p1_facts.py": "RL evaluation facts 读取离线评估事实，未定义独立 facts canonical 前保留。",
        "tools/rl_training_schedule_audit_helpers.py": "训练计划一致性刷新相邻链路；backfill 已收口，plan generation/offline eval 暂停。",
        "tools/run_light_formal_vs_raw_compare_standard.py": "light formal-vs-raw launcher 仍读取 replay 私有 incumbents helper，不能强迁。",
        "tools/run_raw_intent_vs_formal_long_window_compare.py": "raw-intent 长窗研究回放横跨 replay、calendar、account snapshot 与 offline eval。",
        "tools/run_weekend_offline_eval_once.py": "周末 offline eval 入口触碰 paper auto evolution，需单独复核。",
        "tools/trade_gate/offline_compare.py": "TradeGate offline compare 独立 compare CLI，未纳入 replay canonical。",
        "tools/update_position_sizing_posterior_once.py": "PositionSizing posterior 更新入口，仓位相关边界暂停。",
        "zui/pages/data_management_page_modules/download_business_logic.py": "下载 UI 需要交易日历服务，后续需 calendar canonical 再迁。",
        "zui/pages/promotion_review_page.py": "promotion review UI 读取 promotion evidence 展示口径。",
        "zui/pages/system_overview_page.py": "system overview UI 读取 promotion evidence 摘要。",
        "zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py": "交易计划页面展示 adapter 读取 policy 展示口径。",
        "zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py": "交易计划页面 workflow 读取交易日历展示口径。",
    }
    missing_reason_paths = sorted(
        relative_path
        for relative_path, _module in allowed_direct_imports
        if not str(allowed_direct_import_reasons.get(relative_path) or "").strip()
    )
    assert missing_reason_paths == []
    direct_service_pattern = re.compile(r"^zservices\.trading\.[A-Za-z0-9_]+_service$")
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
            if "zservices.trading" not in src:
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
