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
        ("tools/calibrate_score_return_once.py", "zservices.trading.score_return_calibration_service"),
        ("tools/checks/check_position_sizing_auto_once.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/build_local_intent_shadow_plan_sandbox.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/audit_formal_daily_execution.py", "zservices.trading.calendar_service"),
        ("tools/diagnostics/build_research_account_snapshots.py", "zservices.trading.max_position_size_offline_compare_service"),
        ("tools/diagnostics/build_selection_score_saturation_diagnostics.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/trading_plan_cost_sensitivity.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/walk_forward_governance_report.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/weekly_governance_review.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/replay_weekly_stock_selection_history.py", "zservices.trading.stock_selection_snapshot_replay_service"),
        ("tools/rl_evaluation_p1_facts.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/rl_evaluation_p1_facts.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/run_fair25d_local_intent_shadow_attribution.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/show_rl_training_batch_summary.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/trade_gate/offline_compare.py", "zservices.trading.trade_gate_offline_compare_service"),
        ("tools/update_position_sizing_posterior_once.py", "zservices.trading.position_sizing_posterior_service"),
        ("zui/services/data_management_operations.py", "zservices.trading.calendar_service"),
        ("zui/services/manual_review_data_service.py", "zservices.trading.trading_plan_generation_service"),
        ("zui/services/promotion_review_read_model.py", "zservices.trading.promotion_evidence_service"),
        ("zui/services/rl_training_data_service.py", "zservices.trading.trading_plan_generation_service"),
        ("zui/services/trading_plan_operations.py", "zservices.trading.calendar_service"),
        ("zui/services/trading_plan_operations.py", "zservices.trading.trading_plan_generation_service"),
        ("zui/services/trading_plan_operations.py", "zservices.trading.trading_policy_service"),
    }
    allowed_direct_import_reasons = {
        "tools/audit_trading_plan_exposure.py": "只读交易策略暴露诊断，暂不扩大 policy canonical 面。",
        "tools/calibrate_score_return_once.py": "单次校准 CLI，属于 score-return 校准边界，暂不纳入 replay/readout 收口。",
        "tools/checks/check_position_sizing_auto_once.py": "仓位 sizing 自动检查相邻入口，触碰正式计划生成配置，暂停强迁。",
        "tools/diagnostics/build_local_intent_shadow_plan_sandbox.py": "本地意图影子计划适配，复用离线评估只读路径工具。",
        "tools/diagnostics/audit_formal_daily_execution.py": "正式模拟执行只读审计需要 canonical 交易日历。",
        "tools/diagnostics/build_research_account_snapshots.py": "研究账户快照构造，依赖 max-position-size compare 内部研究口径。",
        "tools/diagnostics/build_selection_score_saturation_diagnostics.py": "选股分数饱和诊断，依赖交易计划生成候选输入口径。",
        "tools/diagnostics/trading_plan_cost_sensitivity.py": "成本敏感性 facts-only 诊断，复用正式 evaluator 的 no-write 路径，不新增评估主链。",
        "tools/diagnostics/walk_forward_governance_report.py": "walk-forward 治理诊断，依赖交易计划生成 SSOT 配置构造。",
        "tools/diagnostics/weekly_governance_review.py": "周治理聚合，横跨校准与离线评估产物，不能按单一 readout 强迁。",
        "tools/replay_weekly_stock_selection_history.py": "选股快照 PIT 重放工具，复用唯一 snapshot replay owner。",
        "tools/rl_evaluation_p1_facts.py": "RL evaluation facts 读取计划配置与离线评估事实，未定义独立 facts canonical 前保留。",
        "tools/rl_training_schedule_audit_helpers.py": "训练计划一致性刷新相邻链路；backfill 已收口，plan generation/offline eval 暂停。",
        "tools/run_fair25d_local_intent_shadow_attribution.py": "fair25d 本地意图影子归因复用 offline evaluator 的只读 no-write 路径。",
        "tools/show_rl_training_batch_summary.py": "RL 批次只读摘要复用 current-incumbent fair25d 正式解析入口，不生成第二套评估。",
        "tools/trade_gate/offline_compare.py": "TradeGate offline compare 独立 compare CLI，未纳入 replay canonical。",
        "tools/update_position_sizing_posterior_once.py": "PositionSizing posterior 更新入口，仓位相关边界暂停。",
        "zui/services/data_management_operations.py": "数据管理 UI facade 需要交易日历服务，后续需 calendar canonical 再迁。",
        "zui/services/manual_review_data_service.py": "人工评审 UI facade 读取计划生成的 canonical 研究证据。",
        "zui/services/promotion_review_read_model.py": "promotion review UI read model 读取 promotion evidence 展示口径。",
        "zui/services/rl_training_data_service.py": "RL 训练 UI facade 读取计划生成的 canonical 研究证据。",
        "zui/services/trading_plan_operations.py": "交易计划 UI facade 读取交易日历、计划证据与 policy 展示/请求口径。",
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
