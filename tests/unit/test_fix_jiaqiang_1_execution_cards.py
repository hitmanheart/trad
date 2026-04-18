"""
文件路径：tests/unit/test_fix_jiaqiang_1_execution_cards.py
文件名：test_fix_jiaqiang_1_execution_cards.py
文件职责：
- 回归保护：`fix-jiaqiang-1.md` 必须保留 4 张实施小卡；
- 防止后续实施把诊断/影子/正式口径混回旧实现。
"""

from __future__ import annotations

from pathlib import Path


def _doc() -> str:
    root = Path(__file__).resolve().parents[2]
    return (root / "fix-jiaqiang-1.md").read_text(encoding="utf-8")


def _stage1_status_doc() -> str:
    root = Path(__file__).resolve().parents[2]
    return (root / "docs" / "architecture" / "FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md").read_text(encoding="utf-8")


def test_fix_jiaqiang_execution_cards_are_present() -> None:
    text = _doc()

    required_headings = (
        "小卡 1：方案状态核对表",
        "小卡 2：阶段 2 分流卡",
        "小卡 3：`style_fit / held_action_score` 契约卡",
        "小卡 4：Team Gate apply 准入卡",
    )
    for heading in required_headings:
        assert heading in text

    assert "验收方式分级矩阵" in text
    assert "生产对齐回放使用纪律" in text
    assert "本节只作为总索引和统一定义，不作为唯一施工入口" in text
    assert "每张小卡的关键约束必须同步出现在对应阶段工作项里" in text


def test_status_card_locks_shadow_and_formal_boundaries() -> None:
    text = _doc()

    required_markers = (
        "`已生产使用`",
        "`已诊断`",
        "`影子验证`",
        "`文档草案`",
        "`待实现`",
        "`禁止接入`",
        "`style_fit`",
        "`held_action_score`",
        "`trader_posterior`",
        "`regime_posterior`",
        "`scarcity / crowding`",
        "`replacement`",
        "`Team Gate apply`",
        "不得重算第二套 `offline_eval / promotion_evidence`",
        "不得新建第二 posterior 主链",
    )
    for marker in required_markers:
        assert marker in text


def test_stage2_split_card_requires_fact_based_decision() -> None:
    text = _doc()

    required_markers = (
        "decision=prefer_3A_bayes_kelly / prefer_3B_supervised / hold_for_more_evidence",
        "`runtime_data/stock_selection_quality_last.json`",
        "`runtime_data/trading_plan_offline_eval_last.json`",
        "`runtime_data/promotion_evidence_last.json`",
        "`runtime_data/profit_path_diagnostics_last.json`",
        "若阶段 1 证据不能区分",
        "不进入 3A/3B 正式实现",
    )
    for marker in required_markers:
        assert marker in text


def test_held_action_score_contract_stays_diagnostic_first() -> None:
    text = _doc()

    required_markers = (
        "`schema_version=held_action_score_v0`",
        "`evidence_mode=diagnostic|shadow|formal_candidate`",
        "`action_hint=keep|reduce|exit|add_candidate|unknown`",
        "`formal_use_allowed=false`",
        "不输出最终目标仓位",
        "不输出下单指令",
        "不作为 RL 训练 label",
        "不进入 Team Gate 正式权重",
        "不替代 Order Builder 的 seat / reentry / cash 约束",
    )
    for marker in required_markers:
        assert marker in text


def test_style_fit_contract_stays_shadow_first() -> None:
    text = _doc()

    required_markers = (
        "`schema_version=style_fit_shadow_score_v0`",
        "`style_fit_score_0_1`",
        "`style_fit_bucket=fit|neutral|mismatch|unknown`",
        "`formal_use_allowed=false`",
        "不直接进入正式主排序",
        "不替代 LGBM 收益预测",
        "不作为 RL 训练 label",
        "不作为 MarketEnv 真值标签",
        "监督学习风格标签 / 影子特征",
    )
    for marker in required_markers:
        assert marker in text


def test_team_gate_apply_card_requires_compare_and_replay_evidence() -> None:
    text = _doc()

    required_markers = (
        "`market_env_weight_policy_mode=off|shadow|apply`",
        "`team_gate_long_window_compare`",
        "`project_compare_ready_windows >= 3`",
        "`project_compare_positive_delta_windows >= 2`",
        "shadow 模式至少通过测试证明不改变正式 signals / 权重 / 排序",
        "`off` 回退路径",
        "若 compare 结果和 `promotion_evidence` 或 `profit_path_diagnostics` 冲突",
        "旧 Team Gate compare 脚本被新入口替代",
    )
    for marker in required_markers:
        assert marker in text


def test_execution_cards_are_referenced_by_stage_work_items() -> None:
    text = _doc()

    required_stage_markers = (
        "按 `7.1 小卡 1` 建立并维护“方案状态核对表”",
        "按 `7.1 小卡 2` 输出阶段 2 分流结论",
        "开工前必须回看 `7.1 小卡 1`，确认 `style_fit / held_action_score` 的当前状态",
        "按 `7.1 小卡 3` 为 `held_action_score` 落一份最小契约草案",
        "为 `held_action_score` 补文档回归测试",
        "开工前必须回看 `7.1 小卡 4`",
        "若申请 Team Gate apply，必须按小卡 4 输出准入证据",
        "若未满足 `project_compare_ready_windows >= 3` 且 `project_compare_positive_delta_windows >= 2`",
        "开工前必须回看 `7.1 小卡 1`，确认迁出字段当前状态",
    )
    for marker in required_stage_markers:
        assert marker in text


def test_unified_evaluation_center_stays_entry_contract_and_backtest_facts() -> None:
    text = _doc()

    required_markers = (
        "统一评估中心 / 回测事实入口",
        "统一评估中心只保留三类长期职责：统一入口、统一契约、统一回测事实",
        "`UnifiedTrainingEvaluator.evaluate(EvaluationRequest)`",
        "`EvaluationResult` / `PerformanceMetrics`",
        "`EvaluationResult.metadata.engine_facts`",
        "统一评估中心不是新的报告中心，也不是 `promotion_evidence / profit_path_diagnostics` 的替代品",
        "`unified_entry`",
        "`contract_normalizer`",
        "`backtest_fact_router`",
        "不新增 `unified_evaluation_last.json` 这类第二正式报告",
        "不在统一评估中心里聚合所有报告后重新给“是否赚钱 / 是否晋级”结论",
        "`tests/backtest/test_unified_backtest_metrics_convergence.py`",
        "`tests/backtest/test_unified_backtest_engine_facts_contract.py`",
        "`tests/unit/test_no_new_direct_backtest_entrypoints.py`",
        "若发现旧兼容分支在生成第二套赚钱结论",
    )
    for marker in required_markers:
        assert marker in text


def test_stage1_recommended_execution_order_is_locked_before_stage2_split() -> None:
    text = _doc()

    required_markers = (
        "推荐施工顺序（阶段 1 内部必须按这个排）",
        "第 1 步：先建“方案状态核对表”",
        "第 2 步：再补或复核 `profit_path_diagnostics` 的只读分层归因",
        "第 3 步：同步复核统一评估中心边界",
        "第 4 步：吸收 `fix-rl-3` 当前选股因子测试结果，形成阶段 1 根因复核结论",
        "第 5 步：再输出“复用 / 扩展 / 不做”清单，作为阶段 2 分流输入",
        "阶段 2 开始前必须已经拿到阶段 1 的 5 个输入",
        "方案状态核对表",
        "`profit_path_diagnostics` 分层归因复核",
        "统一评估中心边界复核",
        "吸收 `fix-rl-3` 后的根因复核结论",
        "“复用 / 扩展 / 不做”清单",
    )
    for marker in required_markers:
        assert marker in text


def test_fix_jiaqiang_allows_downgraded_progress_without_relaxing_formal_gates() -> None:
    text = _doc()

    required_markers = (
        "允许快速推进",
        "只能保留只读诊断，不得改变正式交易行为",
        "允许停在 shadow / apply_candidate，不视为失败",
        "未达门槛时不删除研究成果，降级为 B/C/D 类继续观察；正式接入门槛不放松",
        "只允许保留研究报告 / shadow 读板，不得进入正式训练默认配置",
        "若证据暂时不足，不暂停全部推进；允许降级做 A/B/C 类工作",
        "必须给出可推进的降级任务清单",
        "降级保留为契约 / 只读诊断 / shadow 评分",
        "降级保留为 shadow / apply_candidate",
        "自动调参结果继续保留为研究候选，不得写入正式配置",
    )
    for marker in required_markers:
        assert marker in text


def test_stage1_status_checklist_doc_exists_and_locks_formal_boundaries() -> None:
    text = _stage1_status_doc()

    required_markers = (
        "fix-jiaqiang-1 阶段 1 状态核对表",
        "`style_fit`",
        "`held_action_score`",
        "`trader_posterior`",
        "`regime_posterior`",
        "`profit_path_diagnostics` 分层损耗字段",
        "`scarcity / crowding`",
        "`replacement`",
        "`Team Gate apply`",
        "是否允许正式接入",
        "不得静默改正式主排序",
        "不得新建第二 posterior 主链",
        "不得重算第二套 `offline_eval / promotion_evidence`",
        "阶段完成即清理 checklist",
    )
    for marker in required_markers:
        assert marker in text
