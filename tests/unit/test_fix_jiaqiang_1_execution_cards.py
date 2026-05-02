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


def _project_contracts_doc() -> str:
    root = Path(__file__).resolve().parents[2]
    return (root / "docs" / "architecture" / "PROJECT_CONTRACTS.md").read_text(encoding="utf-8")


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


def test_stage_b_closure_checklist_locks_style_fit_and_held_boundaries() -> None:
    text = _doc()

    required_markers = (
        "Stage B 当前收口清单（2026-04-20，北京时间）",
        "`已接稳`",
        "`影子中`",
        "`禁止前推`",
        "`style_fit`：监督式来源门禁 + 小权重正式排序主分 + diagnostics 留痕",
        "最小 shadow 契约",
        "held_action_score_report_last.json",
        "计划落盘后 best-effort 自动刷新",
        "不得把 `held_action_score` 接入正式持仓裁决",
        "不得把 `held_action_score`、最终 `style_fit` 混分结果、最终 Team Gate 权重或最终持仓裁决回灌成 RL 训练 label",
        "不得把“Stage B 部分完成”误写成“已正式接管 RL 职责”",
        "不得因为 `style_fit` 已正式化，就跳过 Stage C 的系统级审批卡直接删 RL 输入字段",
        "Stage B 不是“没做”，而是“部分正式直用 + 部分影子收口”",
        "`style_fit` 算“已接稳的正式辅助排序职责”",
        "`held_action_score` 算“影子中的持仓解释职责”",
    )
    for marker in required_markers:
        assert marker in text


def test_stage_b_held_supervised_upgrade_plan_is_locked() -> None:
    text = _doc()

    required_markers = (
        "`held_action_score` 监督学习升级预案（2026-04-20，北京时间）",
        "`runtime_data/tmp/held_action_score_archive_summary_last.json`",
        "`runtime_data/tmp/held_action_label_learnability_last.json`",
        "`dates_scanned=297`",
        "`total_held_action_count=200`",
        "`trend=109`、`explorer=68`、`opportunistic=14`、`stable=9`",
        "`3d=191`、`5d=191`、`10d=187`、`20d=183`",
        "`explorer` 现在最适合先做第一版监督学习 shadow",
        "输入输出契约基本不变、内部实现升级",
        "`score_source=rule_shadow|supervised_shadow`、`label_horizons`",
        "`还没有`",
        "固定训练触发频率",
        "固定训练样本范围",
        "固定版本留痕",
        "固定保留策略",
        "固定失败回退策略",
        "`H0 shadow`",
        "`H1 formal_candidate`",
        "`H2 same_direction_assist`",
        "`H3 independent_override`",
        "`H3 independent_override` 实施工作项（五步，2026-04-21，北京时间）",
        "`held_action_h3_independent_override_readiness`",
        "`held_quality_for_team_gate_shadow`",
        "`auxiliary_context_experiment`",
        "`same_direction_rate / conflict_rate` 只对比“监督式 held 建议”和“当前正式计划原始 held 方向”",
        "不能说明谁正确、谁更赚钱，也不能证明原始正式方向合理",
        "若原始正式动作本身错误，同向率高只代表“和错误基线一致”",
        "get_held_action_rl_feedback_policy_contract()",
        "validate_held_action_rl_feedback_request(...)",
        "policy_id=forbid_direct_feedback_except_auxiliary_context_experiment",
        "默认禁止 `reward / observation / training_label / serving` 四类直接反馈",
        "统一 4 trader 纪律（强约束）",
        "4 个 trader 必须一齐启用或一齐不启用",
        "业务核心方法、训练入口、服务入口、CLI、读板、测试入口和 gate 口径必须一致",
        "共享 held 因子 + trader 个性化特征",
        "shared_feature_cols / feature_cols_by_trader",
        "当前仍停在 `H1 formal_candidate`，下一步应先补 replay held 样本，而不是直接开 `H2`",
        "replay 补 held 样本的正确路线（2026-04-20，北京时间）",
        "`production_aligned_replay(rebuild_all_with_current_incumbents)` 已能按当前正式主链重建历史计划",
        "`generate_paper_trading_last_report(...)` 已能从某个 plan root 做纸面成交回放",
        "隔离 `account_snapshot_history`",
        "`account_snapshot_root` 参数",
        "`source_lane=replay`",
        "禁止把 replay 生成的持仓快照写入 `runtime_data/accounting/*` 正式账户目录",
        "weekly shadow retrain",
        "默认滚动窗口先取最近 `18` 个月",
        "`explorer`：优先做 `keep / reduce / exit` 监督式 shadow",
        "`trend`：先做 `keep_vs_nonkeep` 或 `hold_quality_score`",
        "至少保留 `latest + 最近 3 次成功版本`",
        "`held_action_source_mode=supervised_shadow`",
        "现在先做：方案固化 + 归档历史影子补证据 + 标签设计，不立刻切生产实现",
        "模型结构走“共享基础 held 特征 + per-trader 个性化判断”",
        "共享基础窗口：`3d / 5d / 10d`",
        "辅助风险窗口：`20d`",
        "`60d` 当前只建议做后验业务观察，不建议进 held 主训练标签",
        "`stable / trend`：`5d / 10d / 20d` 权重更高",
        "`opportunistic / explorer`：`3d / 5d / 10d` 权重更高",
    )
    for marker in required_markers:
        assert marker in text


def test_style_fit_contract_uses_supervised_formal_blend_guardrails() -> None:
    text = _doc()

    required_markers = (
        "`schema_version=style_fit_shadow_score_v0`",
        "`style_fit_score_0_1`",
        "`style_fit_bucket=fit|neutral|mismatch|unknown`",
        "`style_fit_formal_blend_weight=0.10`",
        "正式返回 `scores` 为最终混分主分",
        "不得回退旧启发式规则",
        "不替代 LGBM 收益预测",
        "不作为 RL 训练 label",
        "不作为 MarketEnv 真值标签",
        "监督式 `style_fit` 接入正式排序主分",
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
        "自动调参已从本方案阶段删除",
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


def test_stage6_step_c_rl_input_audit_table_is_locked() -> None:
    text = _doc()

    required_markers = (
        "状态：🟡 活跃方案（阶段 0–4 已完成；阶段 5 文档/边界/审批卡已完成但正式行为阻断；阶段 6 门槛/契约已完成但正式收口未做）",
        "阶段 5：`文档/边界/审批卡已完成，正式行为未完成`",
        "减负总顺序红线",
        "必须先证明对应职责已被非 RL 模块稳定承接",
        "再减少 RL 输入、输出或默认职责",
        "禁止只做“少喂字段”就宣称减负完成",
        "先有人接班，再让 RL 少干活",
        "`selection_scores_raw / effective_scores / ranked_symbols` 三张 Step C 系统级复核卡改为只看 `apply_path`",
        "`apply_path`",
        "`readonly_or_zero_behavior`",
        "`bounded_responsibility_transfer`",
        "`capital_behavior_change`",
        "Step A-D 与 H0-H3 的关系",
        "第一判断口径必须是“五层职责矩阵 + apply_path”",
        "当前没有正式 `H4`",
        "posterior enforce 分层修订",
        "`position_sizing_posterior.ready_for_governed_enforce` 继续服务正式仓位主链",
        "`posterior_step_c_review_ready`",
        "`formal_evidence_summary.responsibility_layer_1_completion`",
        "`trading_plan_brief_last.json.responsibility_layer_1_completion`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_1_completion`",
        "complete_readonly_selector_responsibility_strict_money_split",
        "`formal_evidence_summary.responsibility_layer_1_capability_handoff`",
        "`trading_plan_brief_last.json.responsibility_layer_1_capability_handoff`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_1_capability_handoff`",
        "当前进度直写（2026-04-22，北京时间，`selection_scores_raw`）",
        "`selection_scores_raw` 已进入 Step C 第一优先零行为通过口径",
        "`apply_path=readonly_or_zero_behavior / apply_path_status=ready_for_zero_behavior_cleanup / system_review_status=passed_zero_behavior / ready_for_formal_deletion=true / formal_behavior_apply_allowed=false`",
        "第 1 层只承认“原始 selector 分数可见性已具备候选瘦身条件”",
        "当前不因“等自然刷新”卡住五层矩阵推进",
        "正式删除 `selection_scores_raw` 只允许走零行为字段清理，不等于正式行为放权",
        "不得改 selector registry",
        "不得训练新 selector",
        "不得把 `selection_scores_raw` 正式删除包装成第 1 层职责外迁完成",
        "研究链快速证据（2026-04-22，北京时间，隔离 replay）",
        "`runtime_channel=research_step_c_selection_scores_raw / request_source=step_c_selection_scores_raw_research / scene_type=production_aligned_replay`",
        "`2026-04-13..2026-04-17` 的 `historical_artifacts_only` dry-run 因 4 个交易日缺正式 plan 文件而停止",
        "当前本地 `reports/trader_plans/` 在该窗口只保留 `2026-04-17` 正式计划",
        "`historical_artifacts_only` 的职责就是只读真实历史计划",
        "可以用 `rebuild_all_with_current_incumbents` 写入隔离 replay 目录补研究证据",
        "不建议把 4/13-4/16 直接回写成正式 `reports/trader_plans` 历史计划",
        "`2026-04-17..2026-04-17` 单窗口 dry-run 覆盖完整",
        "`status=ok / selected_window_ends=[2026-04-17] / offline_eval_replay.ok_count=1 / error_count=0`",
        "`runtime_data/production_aligned_replay_last__research_step_c_selection_scores_raw.json`",
        "已按授权完成隔离回补（2026-04-22，北京时间）",
        "`runtime_data/production_aligned_replay_generated_plans/5c7a205a4e6efc53`",
        "`runtime_data/production_aligned_replay_last__research_step_c_selection_scores_raw_backfill_20260413_20260417.json`",
        "`status=ok / backfill.status=ok / files_written=25 / plan_coverage_after.trading_days_complete_for_all_traders=5 / selected_window_ends=[2026-04-17] / offline_eval_replay.ok_count=1 / error_count=0`",
        "`runtime_data/reset_archives/trading_reset_20260419_091327/reports__trader_plans/2026-04-13..2026-04-17`",
        "不应误判为 4/13-4/16 计划任务自身失效",
        "`runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json`",
        "非 official 通道只写 replay 场景诊断，不再覆盖 `runtime_data/profit_path_diagnostics_last.json`",
        "不能替代正式 `promotion_evidence / profit_path_diagnostics / offline_eval` 的发布级放行",
        "不能把 `ready_for_formal_deletion=yes` 包装成 RL 主线正式放权",
        "不新增脚本、不新增 latest/history",
        "第 2 层当前阶段完成定义",
        "`formal_evidence_summary.responsibility_layer_2_completion`",
        "`trading_plan_brief_last.json.responsibility_layer_2_completion`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_2_completion`",
        "`status=complete_h0_to_h2_readonly_assist_h3_frozen`",
        "当前进度直写（2026-04-22，北京时间，第 2 层）",
        "`style_fit` 已进入监督式小权重正式排序",
        "`held_action_score` 已完成 H0-H2 只读 / 同方向辅助闭环",
        "H3 独立覆盖继续冻结",
        "不新增第二 held 主脑",
        "不得把 `score_final / held_action_score / same_direction_assist` 回灌成 RL 训练 label",
        "`runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json`",
        "`formal_evidence_summary.responsibility_layer_3_completion`",
        "`trading_plan_brief_last.json.responsibility_layer_3_completion`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_3_completion`",
        "complete_readonly_posterior_confidence_strict_enforce_split",
        "当前进度直写（2026-04-22，北京时间，第 3 层）",
        "posterior 已承担 trader 可信度、regime 条件可信度和调仓阈值解释的只读职责",
        "正式仓位 enforce 仍按 `ready_for_governed_enforce` 严格放行",
        "不新建第二 posterior / sizing 主链",
        "不得把最终 `capital_scale_hint`、最终仓位放缩结论或 posterior enforce 结果回灌给 RL",
        "`runtime_data/score_return_calibration_last.json`",
        "`formal_evidence_summary.responsibility_layer_4_completion`",
        "`trading_plan_brief_last.json.responsibility_layer_4_completion`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_4_completion`",
        "complete_readonly_team_coordination_strict_apply_split",
        "当前进度直写（2026-04-22，北京时间，第 4 层）",
        "Team Gate 已接住市场环境权重策略、席位预算和风险边界的只读协调职责",
        "正式团队权重 apply 与席位行为变化仍未放行",
        "继续补 Team Gate trader 级权重来源解释和长窗 compare",
        "`risk_hard_limits_status=risk_capped` 时第 4 层仍可保持只读完成",
        "不得把最终 Team Gate 结论回灌 RL",
        "不得把 Team Gate 扩成第二下单中心",
        "`tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`",
        "`formal_evidence_summary.held_action_h3_stage_completion`",
        "`trading_plan_brief_last.json.held_action_h3_stage_completion`",
        "`review_case_pack_last.json.governance_summary.held_action_h3_stage_completion`",
        "complete_readonly_h3_research_scaffold_formal_override_frozen",
        "rl_mainline_feedback_allowed=false",
        "`formal_evidence_summary.responsibility_layer_5_completion`",
        "`trading_plan_brief_last.json.responsibility_layer_5_completion`",
        "`review_case_pack_last.json.governance_summary.responsibility_layer_5_completion`",
        "complete_rl_retention_boundary_readonly",
        "第 5 层只允许把 `selection_scores_raw` 记为 `readonly_or_zero_behavior` 的已应用输入瘦身项",
        "RL 仍保留正式局部动作、目标仓位意图和 held 微调职责",
        "不得改 RL reward、observation、serving 默认输入、动作空间、订单、目标仓位、`action_hint` 或 held 主裁决",
        "`effective_scores / ranked_symbols` 到 `ready_for_formal_deletion=yes` 前不得删除正式输入",
        "`rl_step_c_selection_scores_raw_system_review_last.json` 允许进入 `system_review_status=passed_zero_behavior / ready_for_formal_deletion=true / formal_behavior_apply_allowed=false`，但这不等于 RL 主线正式放权。",
        "`formal_evidence_summary.responsibility_layers_completion_overview`",
        "`trading_plan_brief_last.json.responsibility_layers_completion_overview`",
        "`review_case_pack_last.json.governance_summary.responsibility_layers_completion_overview`",
        "不新增脚本、不新增 latest/history",
        "`formal_rl_mainline_change_allowed`",
        "旧四门字段退役",
        "`capability_migration_ready / zero_behavior_apply_allowed / formal_behavior_apply_allowed / money_gate_status` 不再出现在 `rl_step_c_next_apply_candidate` 正式摘要里",
        "`apply_path=readonly_or_zero_behavior` 只代表输入瘦身",
        "不能把 `request_status=zero_behavior_ready_for_apply` 误报为 RL 减负完成",
        "每次实施必须先声明属于五层职责矩阵哪一层，再声明本次 `apply_path`",
        "`owner_module`",
        "`source_of_truth`",
        "`behavior_delta_scope`",
        "`risk_bounds`",
        "`rollback_plan`",
        "`system_evidence_status`",
        "仅刷读板不算有效 RL 减负",
        "Step C：RL 输入可见性审计清单",
        "当前字段级审计表（最小固定版，后续新增字段先补这里）",
        "`keep_in_rl`",
        "`readonly_candidate_for_rl`",
        "`forbidden_feedback_to_rl`",
        "`need_manual_decision`",
        "`ranked_symbols`",
        "`selection_scores_raw`",
        "`effective_scores`",
        "`symbol_to_df.close`",
        "`portfolio_context.seat_state_snapshot.{approved_buying_power,deployable_cash,reserved_cash,committed_capital}`",
        "`owned_symbol_positions.{shares_total,sellable_shares,locked_shares_today,avg_cost}`",
        "`policy_entry_score`",
        "`seat_action_mode / seat_budget_ok / budget_block_reason`",
        "最终 `promotion_evidence` 建议",
        "最终 `Team Gate` 结论 / 最终 `capital_scale_hint` / 最终执行门禁结果",
        "当前 4 个边界字段的消费者核对结论",
        "`policy_entry_score`",
        "`seat_action_mode`",
        "`seat_budget_ok`",
        "`budget_block_reason`",
        "`portfolio_context` 收口成最小白名单",
        "当前白名单只允许 `seat_state_snapshot`",
        "`portfolio_context_guard`",
        "`seat_state_snapshot_only_v1`",
        "当前归类 `forbidden_feedback_to_rl`：",
        "当前分类：`forbidden_feedback_to_rl`",
        "`team_gate.market_env_bias` 系列字段的当前收口与未来新增规则",
        "当前默认状态：",
        "`diagnostics_only`",
        "`need_manual_decision`",
        "新增字段即审计规则（固定执行）",
        "Step C 附卡：`market_env_bias_*` 升级为 RL 只读输入的准入清单",
        "5 个必须同时满足的准入条件：",
        "第 1 条：字段消费者已核对",
        "第 2 条：字段不等于最终 Team Gate 裁决",
        "第 3 条：同窗口正式证据不冲突",
        "第 4 条：最小禁止回灌测试已补",
        "第 5 条：回滚路径明确",
        "截至 `2026-04-19`，`market_env_bias_*` 还不满足上述 5 条同时成立",
        "`readonly_candidate_for_rl` 后续若继续缩减的建议顺序",
        "第 1 优先：`selection_scores_raw`",
        "第 2 优先：`effective_scores`",
        "第 3 优先：`ranked_symbols`",
        "`selection_scores_raw` → `effective_scores` → `ranked_symbols`",
        "`readonly_candidate_for_rl` 缩减时的最小 shadow 实验验收清单",
        "验证“这项责任拆出去后，系统主链没有被破坏，替代承担方能稳定接住这部分职责”",
        "局部 shadow：只看稳定与可归因。",
        "正式字段清理或行为变更前：再看系统级业务证据。",
        "局部 shadow 是“定位器”，不是“正式删除审批器”",
        "不要求“这一步单独必须更赚钱”",
        "不要求“这一步单独必须优于旧版 RL 输入”",
        "必须再看 `offline_eval / promotion_evidence / profit_path_diagnostics`",
        "若局部 shadow 暴露缺口，优先补新的责任承担方，而不是直接把职责塞回 RL",
        "真正决定“能不能正式删”的，仍是后面的系统级业务证据",
        "当前 Step C 路径讨论准入结论",
        "后续任何人只要先看 `apply_path`，就能立刻回答 6 个问题",
        "这属于只读/零行为清理、有界职责迁移还是真钱行为变化",
        "`apply_path = readonly_or_zero_behavior`",
        "`apply_path_status = ready_for_zero_behavior_cleanup`",
        "旧四门字段不再进入 `rl_step_c_next_apply_candidate` 正式摘要",
        "`ready_for_deletion_discussion = yes`",
        "`ready_for_formal_deletion = yes`",
        "当前进度直写规则（2026-04-22，北京时间）",
        "后续优先在本矩阵对应层直接更新进度，不默认新增“下一张执行小卡”",
        "新窗口只要看本矩阵对应层的 `当前进度 / 下一步 / 禁止越界`",
        "`当前进度`：写这层已经完成到哪一步",
        "`下一步`：只写 1 个最小推进点",
        "`禁止越界`：写清不得改变哪些正式行为",
        "`验证锚点`：写现有测试或现有 latest，不新增脚本",
        "当前推荐推进点：",
        "第 1 优先仍是 `selection_scores_raw`",
        "本次只按 Step C 输入瘦身处理，不宣称职责外迁完成",
        "后续优先在本矩阵对应层直接更新进度，不默认新增“下一张执行小卡”",
        "优先直接更新五层职责矩阵对应层的 `当前进度 / 下一步 / 禁止越界 / 验证锚点`",
        "只有矩阵字段已经无法说清职责、消费者、回滚或行为差异时，才补额外执行小卡",
        "不允许把输入字段清理包装成“RL 职责已经被新模块接走”",
        "Step C 系统级复核执行卡",
        "执行者优先看 `apply_path`，不要再把旧四门字段当成并列必跑流程",
        "`readonly_or_zero_behavior`：只读或零行为清理",
        "`bounded_responsibility_transfer`：有界职责迁移",
        "`capital_behavior_change`：真钱行为变化",
        "复核字段：本轮只允许填 1 个字段，禁止一次推进多项；字段进入复核不等于进入删除。",
        "只读引用现有正式 SSOT",
        "`runtime_data/trading_plan_offline_eval_last.json`",
        "`runtime_data/promotion_evidence_last.json`",
        "`runtime_data/profit_path_diagnostics_last.json`",
        "不得出现明确暂停、延后、反对晋级或要求人工阻断的结论",
        "不得新增明显的上游选股损耗、posterior 仓位损耗、Team Gate 损耗或执行约束损耗",
        "需要重算第二套 `offline_eval / promotion_evidence / profit_path_diagnostics` 才能解释结论，停止正式删除",
        "按固定隔离目录重放 `candidate_lane` 的审批专用隔离证据",
        "`selection_scores_raw` 同窗口系统级复核模板",
        "`step_c_selection_scores_raw_system_review_v1`",
        "`selection_scores_raw` 快速验证口径（2026-04-26，北京时间）",
        "不等待下一次正式计划自然生成",
        "`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py::test_trader_rl_serving_drops_selection_scores_raw_before_runtime_but_preserves_signal_field`",
        "确认 `selection_scores_raw={}` 且正式 signal 留痕不抖",
        "`selection_scores_raw` 隔离补充验证",
        "`tests/unit/zservices/test_trading_plan_generation_evidence.py`",
        "不得为了看一个诊断字段而等待或强刷正式计划",
        "暂不实施 `effective_scores` 删除",
        "`effective_scores` 有界职责迁移推进（2026-04-26，北京时间；2026-04-28 继续推进口径）",
        "`rank_based_effective_score_v1` 作为更窄强弱解释供货方",
        "`apply_path=bounded_responsibility_transfer / apply_path_status=ready_for_bounded_transfer_review`",
        "五层责任边界与迁移信息复用评估（2026-04-26，北京时间）",
        "直接复用：`8.6.1 RL 职责迁移矩阵`",
        "轻量修订：只把“承接式减负”集中写进 `responsibility_layers_completion_overview.handoff_first_burden_reduction_contract`",
        "不重画第二套矩阵，不新增第二张五层读板",
        "暂不推进：不把 cloud review、`upstream_selection_loss / team_gate_loss`、第 1 层钱效修复、H2/H3 正式接线当成本阶段五层收口前置",
        "已有五层边界信息足够直接用来推进“当前阶段只读边界 + Step C 红线守护”",
        "当前评审读板已补 `bounded_transfer_review`",
        "`owner_module=StockSelector effective scoring + RL post-processing diagnostics`",
        "`source_of_truth=runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json`",
        "允许变化只限 `confidence / raw_strength / effective_selection_score`",
        "禁止变化覆盖 `target_position / action_hint / projection / seat_action_mode / orders / positions / reward / observation / action_space / rl_training_label`",
        "不表示删除 `effective_scores` 或改变正式交易行为",
        "五层职责承接稳定性评估（2026-04-26，北京时间）",
        "逐层确认“谁已经接住 RL 外迁职责、接得稳不稳、是否足以继续减 RL 输入/输出/职责”",
        "不是顺着 Step C 机械删下一个字段",
        "职责范围内验收红线",
        "每层只用与该层迁移职责直接相关的证据判断合理性",
        "不得因为某个职责迁移，就拿无关的整条交易链路、最终组合收益、下游仓位、执行约束或其他层损耗一票否决",
        "看 selector 接班，就看它有没有接住找票/分票/修题优先级",
        "看 held 接班，就看它有没有接住解释和同方向辅助",
        "只有要改真钱订单、仓位、Team Gate 权重或 held 主裁决时，才回到完整收益链硬门",
        "第 1 层职责范围读板",
        "`responsibility_layer_1_capability_handoff.responsibility_scope_validation.scope=layer_1_selector_candidate_quality_style_fit_repair_priority`",
        "只验收 `candidate_quality_review / trader_style_matching_review / next_trader_repair_priority_order`",
        "正式读板指向 `explorer / trend`",
        "说明第 1 层已经能告诉我们“先修谁、为什么修”",
        "但不宣称最终组合收益已改善",
        "第 1 层 paired-control 证据核对",
        "`responsibility_scope_validation.priority_handoff_claim=selected_repair_priority_is_covered`",
        "`paired_control_evidence_status` 只表示具体 trader 修法证据是否已齐",
        "`partial_selected_pair_evidence_present`",
        "`explorer` 已是 `already_adopted_in_current_production`",
        "`trend` 仍是 `run_paired_selector_repair_before_adopt`",
        "这不影响“谁来排修题顺序”的职责迁移成立",
        "验证锚点：`responsibility_layer_1_completion`",
        "停止条件：若要改正式 selector registry",
        "第 1 层 selector 承接判断：只读承接可用但未到“完全稳定”",
        "`formal_selector_money_improvement_confirmed=false`",
        "第 2 层 style_fit / held_action_score 承接判断：H0-H2 结构承接可读，`promotion_recommendation_blocked / profit_path_has_dominant_loss_layers` 不应阻断第 2 层当前阶段完成，也不应阻断 H2 同方向辅助接线",
        "`promotion_recommendation_blocked / profit_path_has_dominant_loss_layers` 不阻断第 2 层只读承接",
        "对 H2 同方向辅助只作软提醒和归因背景",
        "H2 同方向辅助只要保持“正式主链已有同方向 held 动作",
        "H2 自动接线必须保持同方向、安全护栏、可回滚",
        "验证锚点：`responsibility_layer_2_completion`",
        "H2 不得覆盖正式 held 主裁决",
        "第 2 层 H2 compare 读板噪音修正",
        "compare 缺失才写 `same_direction_assist_compare_not_run`",
        "compare 已存在但未通过时写 `same_direction_assist_compare_not_passed`",
        "已经跑过但系统不让上车，不能误导后续继续重复跑同一张 compare",
        "第 2 层 H2 阻断归因字段",
        "`held_action_same_direction_assist_gate.blocking_attribution`",
        "只读透出 `dominant_loss_layers` 与 `loss_layer_attribution`",
        "当前可指向 `upstream_selection_loss` 和 `team_gate_loss`",
        "票池和团队融合仍有赚钱压力",
        "第 3 层 posterior 承接判断（2026-04-29 北京时间更新）",
        "只读可信度承接稳定，posterior 样本成熟度已补齐，但真钱仓位 enforce 仍不得自动放行",
        "`posterior_step_c_review_ready=true / trader_credibility_status=ready / ready_for_governed_enforce=true / traders_ready_count=5 / windows_used=17 / insufficient_windows=[]`",
        "验证锚点：`responsibility_layer_3_completion`",
        "仍必须另走小范围人工确认、回滚和真钱行为门禁",
        "第 4 层 Team Gate 承接判断：只读团队协调承接可用，风险硬线未知只作为只读软提醒",
        "`risk_hard_limits_status=unknown`",
        "验证锚点：`responsibility_layer_4_completion`",
        "`best_single_trader` 只作事后诊断参照",
        "`opportunity_cost_watch`",
        "提示可能错过当期强势 trader，但不判 Team Gate 失败",
        "第 5 层 RL 保留边界判断：保留职责边界稳定，但 RL 主线减负未放行",
        "`rl_closure_status=not_ready / formal_rl_mainline_change_allowed=false`",
        "验证锚点：`responsibility_layer_5_completion`",
        "`selection_scores_raw.ready_for_formal_deletion=true` 只允许零行为输入瘦身",
        "阻断分级总评",
        "`promotion_recommendation_blocked / profit_path_has_dominant_loss_layers` 是赚钱健康强提醒",
        "对 H2 同方向辅助接线只作软提醒和归因背景",
        "对 `capital_behavior_change`、H3 independent override、正式 held 主裁决、订单仓位变化、Team Gate 正式权重变化仍是发布级硬阻或人工审批前置",
        "真钱主裁决别随便上车",
        "不是说“H2 辅助没人接班”",
        "`effective_scores` 有界职责迁移推进（2026-04-26，北京时间；2026-04-28 继续推进口径）",
        "`formal_deletion_allowed_after_ack=false`",
        "`ranked_symbols` 继续保持阻断",
        "真实 RL 减负剩余证据清单（2026-04-28，北京时间继续推进口径）",
        "保持五层当前阶段只读收口不变",
        "不为同一批输出职责归类继续补清单、扩表或新增审批入口",
        "`strength_explanation_supplier_review.status=ready_for_manual_review_not_deletion`",
        "`strength_explanation_supplier_review.status=ready_for_manual_review_not_deletion`",
        "`rank_based_effective_score_v1` 可作为更窄强弱解释供货方进入人工评审",
        "不得读成 `effective_scores` 可删除、正式 selector registry 可改、订单/仓位可改或 RL 主线已放权",
        "第 2 层推进 H2 同方向辅助接线时只看同方向安全护栏，不申请 H3",
        "第 5 层仍不删除正式 RL 输入、不改 reward / observation / action space / serving",
        "不删除正式 RL 输入、不改 reward / observation / action space / serving",
        "不继续清理 `effective_scores / ranked_symbols`，不正式接线，除非未来满足正式行为签出",
        "`baseline_lane`",
        "`candidate_lane`",
        "`field_under_test=selection_scores_raw`",
        "若 `difference_symbol_count=0`，说明正式信号/订单预计不会变化",
        "若 `difference_symbol_count>0`，必须进入隔离生产对齐回放",
        "`effective_scores` 同窗口系统级复核模板",
        "`step_c_effective_scores_system_review_v1`",
        "`field_under_test=effective_scores`",
        "差异只允许落在 `confidence / raw_strength / effective_selection_score`",
        "`unexpected_difference_symbol_count>0`，直接判失败",
        "`attribution_hint=effective_scores_affects_post_processing_only`",
        "`ranked_symbols` 同窗口系统级复核模板",
        "`step_c_ranked_symbols_system_review_v1`",
        "`field_under_test=ranked_symbols`",
        "`shadow_ranked_symbols_source=effective_scores_then_selection_scores_raw_then_symbol`",
        "不得置空候选池",
        "没有把“有票可看”打成 `no_active_symbols_for_rl_serving`",
        "`ranked_symbols_replaced_by_deterministic_shadow_order`",
        "`system_review_status=pending | passed | failed | blocked`",
        "`system_review_status=blocked`",
        "`recommendation.decision=propose_pause_and_investigate`",
        "`reason=paper_trading_feedback_insufficient_days`",
        "`team_minus_equal_weight_total_return=-0.004146`",
        "不采用替代证据：`runtime_data/reset_archives/*` 与 `runtime_data/*_history/*`",
        "`rollback_plan=restore_rl_input_unchanged_keep_audit_only`",
        "文档回归：`tests/unit/test_fix_jiaqiang_1_execution_cards.py`",
        "RL 入口边界：`tests/unit/zservices/test_rl_serving_runtime.py`",
        "Team Gate 现有模式/解释链地基：`tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`",
    )
    for marker in required_markers:
        assert marker in text


def test_best_single_is_locked_as_opportunity_cost_watch_not_hard_gate() -> None:
    root = Path(__file__).resolve().parents[2]
    fix_doc = _doc()
    contracts = (root / "docs" / "architecture" / "PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    ui_page = (root / "zui" / "pages" / "profit_path_diagnostics_page.py").read_text(encoding="utf-8")

    required_markers = (
        "`official_offline_eval_latest` 场景下",
        "`opportunity_cost_watch`",
        "提示可能错过当期强势 trader，但不判 Team Gate 失败",
        "不得设计成“团队每个窗口必须超过事后最强单 trader”的硬门槛",
    )
    for marker in required_markers:
        assert marker in fix_doc
        assert marker in contracts

    assert "相对最强单 Trader 只作机会成本观察" in ui_page
    assert "不是 Team Gate 硬失败门槛" in ui_page
    assert "正式判断优先看 baseline / EqualWeight、回撤、换手、费用和稳定性" in ui_page


def test_current_phase_closure_is_readonly_step_c_not_rl_mainline_release() -> None:
    text = _doc()

    required_markers = (
        "固定收口结论：RL 五层职责承接当前阶段完成",
        "优先级 1-3 已完成为 scoped fail-safe 放权、字段兼容保留、训练冻结收口",
        "必须聚焦的三个工作",
        "口径一致性轻量清理",
        "H3 有护栏行为扩大",
        "Team Gate 席位/风险硬线行为发布评估",
        "三项聚焦完成收口",
        "`final_acceptance_readout.post_archive_focus_completion.status=complete_three_focus_items_current_phase_no_new_readboard`",
        "H3 有护栏行为扩大已完成到当前允许边界",
        "Team Gate 席位/风险硬线行为发布评估已完成",
        "`formal_seat_budget_behavior_change_allowed=false / formal_risk_hard_limits_behavior_change_allowed=false`",
        "字段级里程碑检查点",
        "behavior_checkpoint -> readout_checkpoint -> contract_checkpoint",
        "第一段真实迁移已完成",
        "第二段 readout 迁移已完成",
        "第三段 contract 迁移已完成",
        "`retirement_precheck.status=runtime_output_stop_completed_after_contract_checkpoint`",
        "`milestone_acceptance_card.status=runtime_output_stop_passed_keep_history_fallback`",
        "`behavior_checkpoint_status=passed`",
        "`readout_checkpoint_status=passed`",
        "`contract_checkpoint_status=passed`",
        "`delete_or_rename_allowed_after_card=true`",
        "`physical_delete_or_rename_allowed_now=false`",
        "三句通过标准保持不扩展",
        "`responsibility_layers_completion_overview.current_phase_closure_status=complete_responsibility_handoff_current_phase`",
        "`current_phase_closure_read=all_five_layers_responsibility_handoff_current_phase_complete_scoped_capital_behavior_released_rl_mainline_delete_training_frozen`",
        "`formal_capital_behavior_release=scoped_default_fail_safe_released_not_unbounded`",
        "`rl_mainline_deletion_or_serving_change=closed_no_additional_delete_or_stop_release`",
        "`responsibility_layers_completion_overview.reward_duty_alignment_review.status=completed_keep_current_reward_contract_frozen`",
        "减负后奖励不是“顺手跟着改”",
        "避免训练目标污染",
        "`final_acceptance_readout.archive_seal.formal_capital_behavior_release=not_released`",
        "没有做无边界全量真钱放开",
        "不和当前阶段顶层的 `formal_capital_behavior_release=scoped_default_fail_safe_released_not_unbounded` 冲突",
        "归档封口口径",
        "scoped 接班口径",
        "`rl_overall_burden_reduction_claim_allowed=false`",
        "`effective_scores / ranked_symbols` 仍为 `ready_for_formal_deletion=false`",
        "`selection_scores_raw` 已完成零行为 runtime 入参清理",
    )
    for marker in required_markers:
        assert marker in text


def test_team_gate_money_efficiency_special_work_is_separate_from_rl_closure() -> None:
    text = _doc()

    required_markers = (
        "Team Gate 钱效独立专项卡（后续，不并入当前 RL 收口主线）",
        "`special_work_status=registered_not_started_after_rl_readonly_closure`",
        "按 baseline / EqualWeight、回撤、换手、费用和收益稳定性做长窗评估",
        "不得用单窗口 `best_single` 差值当硬门",
        "不得反向否定“只读边界与 Step C 红线完成”",
        "只有在 RL 当前阶段只读收口已固定",
        "若只是 `team_minus_best_single_total_return<0`，仍只读成 `opportunity_cost_watch`",
        "`team_minus_equal_weight_total_return`",
        "`team_minus_off_total_return`",
        "只记录观察，不改正式权重",
    )
    for marker in required_markers:
        assert marker in text


def test_rl_layer5_output_default_responsibility_contract_is_locked() -> None:
    text = _doc()

    required_markers = (
        "RL 输出职责 / 默认职责收口核对表（2026-04-26，北京时间）",
        "`responsibility_layer_5_completion.rl_output_default_responsibility_contract.status=current_phase_classified_no_output_or_default_reduction`",
        "不允许读成 RL 输出已减负、`target_position / action_hint` 可改、或最终裁决可回灌 RL",
        "本轮收口落地（2026-04-26，北京时间）",
        "`retained_rl_outputs` 固定为 RL 局部意图与 held 微调",
        "`stable_signal_outputs_keep_for_now` 固定为短期必须保持稳定的 `target_position / action_hint / confidence / raw_strength / effective_selection_score`",
        "`downstream_owned_outputs_not_rl_default` 固定为 `policy_entry_score / seat_action_mode / final_target_position / desired_delta_position / scheduled_target_today / orders / positions`",
        "`current_allowed_reduction=selection_scores_raw_input_only_runtime_cleanup`",
        "`output_reduction_allowed=false` 与 `default_responsibility_expansion_allowed=false` 必须同时保留",
        "这一小步不是让 RL 少输出，也不是让下游最终答案重新喂给 RL",
    )
    for marker in required_markers:
        assert marker in text


def test_current_window_decision_card_locks_apply_path_and_no_script_rebuild() -> None:
    text = _doc()

    required_markers = (
        "当前窗口推进决策卡（2026-04-22，基于 `123trad.txt` 对话截图复核）",
        "以当前窗口的 `apply_path + 五层职责矩阵` 为准推进",
        "`123trad.txt` 只作为上轮设计依据和决策来源，不作为回退实现口径",
        "不按截图里的旧四门字段重新开工",
        "不恢复 `capability_migration_ready / zero_behavior_apply_allowed / formal_behavior_apply_allowed / money_gate_status` 作为新人主入口",
        "先判断属于哪一层，再判断本次是 `readonly_or_zero_behavior`、`bounded_responsibility_transfer`，还是 `capital_behavior_change`",
        "Money Gate 是不是只卡正式行为，不卡零行为字段瘦身",
        "继续复用这些入口，不新建第二套 compare、第二套 promotion evidence、第二套 profit path、第二套 RL 减负读板",
        "先做 `selection_scores_raw` 的 `readonly_or_zero_behavior` 零行为候选收口",
        "优先直接更新五层职责矩阵的对应层进度",
        "支持当前窗口方案",
        "不能把 `readonly_or_zero_behavior` 包装成 RL 职责迁移完成",
        "默认复用现有入口，新增脚本必须先证明现有入口无法覆盖",
        "不新增脚本、不新增 latest/history、不重建已有 replay/sandbox/diagnostic 链",
        "`build_rl_step_c_system_review.py`",
        "`build_held_action_same_direction_assist_apply_candidate_compare.py`",
        "`build_held_action_h3_independent_override_readiness.py`",
        "`build_held_quality_for_team_gate_shadow.py`",
        "不跑长训练、不跑全量长回测、不做大批量重算",
        "若说不清本次属于五层职责矩阵哪一层，停止编码",
        "若说不清本次 `apply_path`，停止编码",
    )
    for marker in required_markers:
        assert marker in text


def test_posterior_history_evidence_refresh_reaches_maturity_without_auto_enforce() -> None:
    text = _doc()
    contracts = _project_contracts_doc()

    fix_markers = (
        "posterior/Bayes-Kelly 成熟度处置",
        "`runtime_data/position_sizing_posterior_last.json.diagnostics.ready_for_governed_enforce=true / status=success / reason=ok`",
        "只代表“有资格进入后续 shadow/apply_candidate 验证”，不代表自动放大真钱仓位",
        "同窗口取样修正为按 `trader__horizon` 合并正式样本",
        "只写入 default-only 与 stable__5 的 reset archive replay_weekly history",
        "不覆盖 `trading_plan_offline_eval_last.json`",
        "`windows_used=17 / traders_ready_count=5 / min_windows_per_trader=12 / insufficient_windows=[]`",
        "`default=16/17/17`",
        "`stable=13/14/14`",
        "不得直接放大正式仓位，不得回灌 RL",
        "第 3 层 posterior 承接判断（2026-04-29 北京时间更新）",
        "`posterior_step_c_review_ready=true / trader_credibility_status=ready / ready_for_governed_enforce=true / traders_ready_count=5 / windows_used=17 / insufficient_windows=[]`",
        "即使最新 `ready_for_governed_enforce=true`，也只能读成 posterior 样本成熟度已补齐",
    )
    for marker in fix_markers:
        assert marker in text

    contract_markers = (
        "posterior / Bayes-Kelly 补样本附加纪律",
        "`position_sizing_posterior` 的 governed 窗口轴仍按 `window_end` 去重",
        "同一窗口内必须按 `trader__horizon` 选择正式样本",
        "同一窗口新增 replay history 不得挤掉既有 reset archive 或 official 厚样本",
        "必须先 dry-run 或 `write=False` 核对",
        "`candidate.total_return - equal_weight.total_return` edge",
        "不得写入 `runtime_data/trading_plan_offline_eval_history`",
        "即使最新 `position_sizing_posterior.ready_for_governed_enforce=true`，也只表示样本成熟度补齐",
        "不得读成允许正式仓位自动放缩",
    )
    for marker in contract_markers:
        assert marker in contracts


def test_stage7_rl_closure_readiness_gate_blocks_formal_mainline_changes() -> None:
    text = _doc()

    required_markers = (
        "阶段 6：`门槛/契约已完成，正式收口未完成`",
        "阶段 6 不具备进入正式缩责、reward 调整、observation 调整、serving 默认输入变更的条件",
        "`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness.status=not_ready`",
        "`formal_mainline_change_allowed=false`",
        "`reason=upstream_or_posterior_or_behavior_evidence_not_ready`",
        "`rl_feedback_policy=readonly_shadow_only`",
        "`recommendation.status=pending_review`",
        "`recommendation.decision=propose_pause_and_investigate`",
        "`reason=paper_trading_feedback_insufficient_days`",
        "`team_minus_equal_weight_total_return=-0.004146`",
        "只允许更新读板状态、保留只读 shadow 证据",
        "不得新开第二套 RL 评分、第二套 promotion evidence 或第二套 profit path 口径",
        "不能升级为“正式收口完成”",
    )
    for marker in required_markers:
        assert marker in text
