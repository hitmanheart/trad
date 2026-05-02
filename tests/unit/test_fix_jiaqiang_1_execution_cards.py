"""
文件路径：tests/unit/test_fix_jiaqiang_1_execution_cards.py
文件名：test_fix_jiaqiang_1_execution_cards.py
文件职责：
- 回归保护：`fix-jiaqiang-1.md` 只保留当前有效状态、关键边界和后续开发入口；
- 防止后续把已压缩的施工流水、旧 fallback 或旧阶段口径重新写回主文档。
"""

from __future__ import annotations

from pathlib import Path


def _doc() -> str:
    root = Path(__file__).resolve().parents[2]
    return (root / "fix-jiaqiang-1.md").read_text(encoding="utf-8")


def test_fix_jiaqiang_doc_keeps_single_current_read_entry() -> None:
    text = _doc()

    required_markers = (
        "当前唯一主入口：`responsibility_layers_completion_overview`",
        "`rl_responsibility_migration_progress_summary`",
        "`step_c_field_matrix`",
        "不再新增",
        "H2/RL 冲突读板",
        "Step C 新表",
        "Step D 新表",
        "人工 checklist",
    )
    for marker in required_markers:
        assert marker in text


def test_fix_jiaqiang_doc_locks_five_layers_and_route_maps() -> None:
    text = _doc()

    required_markers = (
        "### 五层矩阵",
        "第 1 层 selector owner：当前阶段完成",
        "第 2 层 held 线：当前阶段完成",
        "第 3 层 posterior / position sizing：当前阶段完成",
        "第 4 层 Team Gate：当前阶段完成",
        "第 5 层 RL 保留层：当前阶段完成",
        "### H1-H3 状态",
        "### Step A-D 状态",
        "### 阶段 1-7 状态",
        "`h3_formal_apply_mode=all_held_signals`",
        "`market_env_weight_policy_mode=apply`",
        "`learning_intent_independent_producer_shadow_v1`",
    )
    for marker in required_markers:
        assert marker in text


def test_fix_jiaqiang_doc_locks_local_learning_intent_primary_fields() -> None:
    text = _doc()

    required_markers = (
        "`local_intended_target_position_before_position_sizing`",
        "`local_urgency_before_rebalance_scheduler`",
        "`local_action_intent_before_h3_team_gate_orders`",
        "`trader_intended_target_position`",
        "`urgency`",
        "`trader_local_action_intent`",
        "旧字段只作为历史事实留痕，不再作为正式 runtime 输出、正式读板 fallback 或当前学习意图主读口",
        "历史计划若只有旧字段，必须显示为 `legacy_learning_intent_unsupported` 或等价缺口",
        "不得恢复 legacy fallback",
    )
    for marker in required_markers:
        assert marker in text


def test_fix_jiaqiang_doc_locks_frozen_shared_contract_fields() -> None:
    text = _doc()

    required_markers = (
        "`effective_scores`",
        "`ranked_symbols`",
        "`target_position`",
        "`action_hint`",
        "`signal_action`",
        "`held_keep / held_reduce / held_exit / held_add`",
        "`orders`",
        "`positions`",
        "`reward`",
        "`observation`",
        "`action_space`",
        "`training_label`",
        "`serving_default_inputs`",
        "职责接班不等于所有旧字段都能拔",
    )
    for marker in required_markers:
        assert marker in text


def test_fix_jiaqiang_doc_keeps_next_work_and_stop_conditions() -> None:
    text = _doc()

    required_markers = (
        "把当前阶段归档为完成",
        "`upstream_selection_loss / team_gate_loss`",
        "单字段组 replacement contract + 全消费者迁移 + 同轮测试和文档更新",
        "`model_contract_first_workflow`",
        "`apply_path=capital_behavior_change`",
        "旧流水如需追溯，以 Git 历史、runtime JSON、正式 brief/review 读板和已落盘 reports 为准",
        "若说不清“谁生产、谁消费、谁受影响”，停止高影响编码",
        "若只是在补说明、补清单、补读板，却不能产生代码行为、消费者迁移、输入输出调整、配置契约切换或测试验证，停止扩写材料",
        "`target_position / action_hint / orders / positions` 等无差异 fixture 通过",
    )
    for marker in required_markers:
        assert marker in text
