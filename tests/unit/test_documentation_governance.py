"""
文件路径：tests/unit/test_documentation_governance.py
文件名：test_documentation_governance.py
文件职责：保护文档体系治理后的入口分工、专题链接和关键契约口径，避免大文档重新回流或专题 SSOT 漂移。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ACTIVE_DOCUMENT_ENTRYPOINTS = (
    "docs/architecture/PROJECT_CONTRACTS.md",
    "docs/architecture/RL_MAINLINE_GUIDE.md",
    "docs/architecture/TEAM_DECISION_FUSION_GUIDE.md",
    "docs/architecture/MODEL_VERSION_REGISTRY.md",
    "docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md",
    "docs/architecture/RL_TRAINING_GOVERNANCE.md",
    "docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md",
    "docs/architecture/TRAINING_CONTAINER_ROUTING.md",
    "docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md",
    "docs/architecture/LOGGING_GOVERNANCE.md",
    "docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md",
    "docs/architecture/TRADE_GATE_GOVERNANCE.md",
    "docs/howto/add_new_data_type_checklist.md",
    "docs/quality/testing_workflow.md",
    "docs/howto/evaluation_entrypoints.md",
)
DOCUMENT_PATH_PATTERN = re.compile(r"(?<![A-Za-z0-9_./-])(docs/[A-Za-z0-9_./-]+\.md)")


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _document_paths(text: str) -> set[str]:
    return set(DOCUMENT_PATH_PATTERN.findall(text))


def test_project_contracts_lgbm_style_fit_section_stays_summary_with_topic_links() -> None:
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    start = contracts.index("2.1 `LGBM` 周度自动晋级")
    end = contracts.index("2.0 认知层只读扩展产物")
    section = contracts[start:end]

    assert len(section.splitlines()) <= 380
    assert "docs/architecture/MODEL_VERSION_REGISTRY.md" in section
    assert "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md" in section
    assert "style_fit_source_mode" in section
    assert "style_fit_formal_blend_weight=0.10" in section
    assert "supervised_shadow_pending_refresh_wait_daily_stock_selection" in section
    assert "style_fit_shadow_status=stale_previous_version_kept" in section


def test_model_version_registry_keeps_style_fit_missing_evidence_fail_fast() -> None:
    registry = _read("docs/architecture/MODEL_VERSION_REGISTRY.md")
    assert "必须 fail-fast 并写明缺口" in registry
    assert "禁止回退纯 LGBM 分位排序冒充混分结果" in registry
    assert "时，回退纯 LGBM 分位排序" not in registry
    assert "missing_supervised_shadow_model" in registry
    assert "missing_supervised_calibration" in registry


def test_project_contracts_reading_guide_topic_links_exist() -> None:
    guide = _read("docs/architecture/PROJECT_CONTRACTS_READING_GUIDE.md")
    required_paths = (
        "docs/architecture/PROJECT_CONTRACTS.md",
        "docs/architecture/MODEL_VERSION_REGISTRY.md",
        "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md",
        "docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md",
        "docs/howto/evaluation_entrypoints.md",
        "docs/tech_debt_governance.md",
    )
    for path in required_paths:
        assert path in guide
        assert (ROOT / path).exists()

    assert "已完成一批 `style_fit shadow` 摘要化" in guide


def test_active_document_entrypoints_exist_and_are_not_historical_artifacts() -> None:
    readme = _read("README.md")
    entrypoints = _read("docs/architecture/repo_entrypoints.md")
    readme_current_entry = readme[: readme.index("- 当前正式结构特征口径")]
    entrypoints_current = entrypoints[
        entrypoints.index("## 文档入口补充") : entrypoints.index("## Archive 读法补充")
    ]

    assert "docs/architecture/repo_entrypoints.md" in readme
    assert "文档入口健康约束" in entrypoints
    assert "当前正式总契约" in entrypoints_current
    assert "只作为历史归档" in entrypoints
    for path in ACTIVE_DOCUMENT_ENTRYPOINTS:
        assert f"`{path}`" in entrypoints
        assert (ROOT / path).is_file()
        assert not path.startswith(("docs/archive/", "docs/research/", "docs/tech_debt/"))

    referenced_paths = _document_paths(readme_current_entry) | _document_paths(entrypoints_current)
    assert referenced_paths
    for path in referenced_paths:
        assert (ROOT / path).is_file(), path


def test_current_entrypoints_and_team_contracts_match_runtime_boundaries() -> None:
    readme = _read("README.md")
    entrypoints = _read("docs/architecture/repo_entrypoints.md")
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    arbitration = _read("docs/quality/fair_competition_team_arbitration.md")

    scheduler_command = "python -P -m zservices.jobs.data_update_scheduler"
    assert scheduler_command in readme
    assert scheduler_command in entrypoints
    assert scheduler_command in contracts
    assert "统一入口（CLI / Web）" not in entrypoints

    retired_long_window_markers = (
        "payload.request_preset",
        "payload.stop_after_stage",
        "payload.operator_acknowledged_heavy_run",
        "run_team_gate_apply_compare_18m",
    )
    for marker in retired_long_window_markers:
        assert marker not in contracts

    assert "build_fixed_equal_seat_weights" in arbitration
    assert "offline_eval 只评价模型能力和下游兑现，不更新生产权重" in arbitration
    assert "offline_eval）产出/更新仲裁权重" not in arbitration
    assert "EMA 平滑与单次变动上限" not in arbitration


def test_artifact_directory_contract_documents_current_boundaries_and_blocks_retired_path_reentry() -> None:
    readme = _read("README.md")
    entrypoints = _read("docs/architecture/repo_entrypoints.md")
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    evaluation_entrypoints = _read("docs/howto/evaluation_entrypoints.md")
    governance = _read("docs/architecture/RL_TRAINING_GOVERNANCE.md")
    replay_cli = _read("tools/run_production_aligned_replay.py")
    replay_service = _read("zservices/trading/production_aligned_replay_service.py")
    offline_eval_service = _read("zservices/trading/trading_plan_offline_evaluation_service.py")
    assert "生成物目录、生命周期与写盘边界" in readme
    assert "runtime_data/readme-runtime.md" not in readme
    assert "## 产物用途与目录边界" in entrypoints
    assert "### 路径状态（禁止按名称猜新旧）" in entrypoints
    assert "### 代码写盘护栏（当前必须执行）" in entrypoints
    assert "路径冻结 + 产物身份在 manifest / resolver 边界判定" in entrypoints
    assert "created -> provisional -> completed -> candidate/frozen_evidence" in entrypoints
    assert "正式选股快照、正式计划、scheduler request/task/receipt" in entrypoints
    assert "已生效 selector 晋级回执" in entrypoints
    assert "`tmp/structure_intent_fullscope/` 是受契约保护的正式 LGBM 上游供给例外" in entrypoints
    assert "旧全局 `runtime_data/trading_plan_offline_eval_last.json`" in entrypoints
    assert "research_inputs/fair25d_evidence_seed.json" in entrypoints
    assert "### 当前实现状态" in entrypoints
    assert "核心写盘边界已加护栏，目录物理统一尚未完成" in entrypoints
    assert "runtime_data/tmp/rl_manual_compat_training*" in entrypoints
    assert "### 当前 writer matrix（代码输出核对表）" in entrypoints
    assert "runtime_data/training_runs/<run_id>/" in entrypoints
    assert "runtime_data/research_current_selector_snapshots/<channel>/<fingerprint>/" in entrypoints
    assert "`rl_training_batch_last.json` 只是批次读板" in entrypoints
    assert "旧 `trading_plan_offline_eval_*` reader" in entrypoints
    assert "runtime status 属于活动状态且 replay 锁存在" in entrypoints
    assert "重命名需先完成 CLI/UI/任务状态/诊断消费者迁移" in readme
    handoff_section = readme[
        readme.index("2.0.1) 新人 / 新 AI 固定交接清单") : readme.index("## 2.1)")
    ]
    assert "docs/architecture/repo_entrypoints.md" in handoff_section
    assert "COGNITIVE_LAYER_ENTRY_ARCHIVE.md" not in handoff_section
    fixed_read_section = handoff_section[
        handoff_section.index("固定先读") : handoff_section.index("固定先看事实")
    ]
    assert "COGNITIVE_LAYER_ENTRY_ARCHIVE.md" not in fixed_read_section
    fixed_read_order = (
        "`DESIGN.md`",
        "`AGENTS.md`",
        "`README.md`",
        "`docs/architecture/repo_entrypoints.md`",
        "`docs/architecture/PROJECT_CONTRACTS.md`",
    )
    assert all(item in fixed_read_section for item in fixed_read_order)
    assert [fixed_read_section.index(item) for item in fixed_read_order] == sorted(
        fixed_read_section.index(item) for item in fixed_read_order
    )
    assert "正式身份入口" in readme
    assert "运行观察入口（不代表 current 或冠军）" in readme
    assert "official replay 读板" in entrypoints
    assert "research replay / fair25d" in entrypoints
    assert "runtime_data/research_accounts/" in entrypoints
    assert "runtime_data/research/" in entrypoints
    assert "runtime_data/experiments/" in entrypoints
    assert "reports/research/" in entrypoints
    assert "runtime_data/reset_archives/trading_reset_*/" in entrypoints
    assert "`models/research/` 及其对应旧" in entrypoints
    assert "不得作为当前入口或新任务输出根" in entrypoints
    assert "current.metadata.manifest_path_by_trader / selector_model_matrix_by_trader" in entrypoints
    assert "这是跨产物的阅读顺序，不是共享 schema" in entrypoints
    assert "正式加载身份仍只认 incumbent registry 和逐席 manifest" in readme
    assert "current-incumbents policy RAW fair25d" in readme
    assert "formal-current downstream fair25d" in readme
    assert "cache/data/data_update_history/" in readme
    assert "research_current_incumbents_policy_raw_fair25d_<YYYYMMDD>_200kacct" in readme
    assert "启动恢复旁路直接复用业务 handler，不经过标准 task runner/history 生命周期" in readme
    assert "current-incumbents policy RAW fair25d / formal-current downstream fair25d" in evaluation_entrypoints
    assert "formal-current downstream fair25d resolver" in evaluation_entrypoints
    training_appendix = contracts[
        contracts.index("当前允许的只读训练解释附录示例") : contracts.index("`rl_training_homogeneity` 是训练解释资产")
    ]
    assert "runtime_data/position_sizing_posterior_last.json" not in training_appendix
    assert "cache/data/data_update_history/*trader_plan_export*.json" in contracts
    assert "`research_current_incumbents_policy_raw_fair25d` baseline" in governance
    assert "当前受保护研究证据" in entrypoints
    assert "不等于正式 serving/current" in entrypoints
    assert "runtime_data/tmp/rl_training_homogeneity/" in entrypoints
    assert "除非 `README.md` 明确点名" not in entrypoints
    assert "COGNITIVE_LAYER_ENTRY_ARCHIVE.md" not in contracts
    assert "状态分类路线停止后的新设计入口" not in contracts
    assert "不得删除历史证据" not in evaluation_entrypoints

    current_replay_plan_root = "runtime_data/production_aligned_replay_generated_plans"
    assert f'default="{current_replay_plan_root}"' in replay_cli
    assert 'GENERATED_PLAN_ROOT = RUNTIME_DIR / "production_aligned_replay_generated_plans"' in replay_service
    assert 'REPLAY_OFFLINE_EVAL_SEED_RELATIVE_PATH = Path("research_inputs") / "fair25d_evidence_seed.json"' in replay_service
    assert 'Path(plan_root) / "runtime_data" / "trading_plan_offline_eval_last.json"' not in replay_service
    assert f"`{current_replay_plan_root}/`" in entrypoints
    assert "production_aligned_replay_generated_plans__<runtime_channel>/<request_fingerprint>/" in entrypoints
    assert "后者是当前研究/fair25d 运行态，不是历史残留" in entrypoints

    # The retired global offline-eval files must not regain a root-level writer.
    assert 'OUT_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"' not in offline_eval_service
    assert 'OUT_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"' not in offline_eval_service

    retired_path_markers = (
        "runtime_data/tmp/delete_",
        "runtime_data/tmp/rl_high_budget_training/",
        "runtime_data/compat_migration_top10_history/",
        "runtime_data/compat_shim_surface_history/",
        "runtime_data/compat_surface_inventory_history/",
        "cache/runtime_data/",
        "runtime_data/cache/",
    )
    code_roots = (
        ROOT / "share",
        ROOT / "strategies",
        ROOT / "trad_data",
        ROOT / "zapi",
        ROOT / "zcore",
        ROOT / "zinfra",
        ROOT / "zservices",
        ROOT / "zui",
        ROOT / "tools",
    )
    for root in code_roots:
        for path in root.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            for marker in retired_path_markers:
                assert marker not in source, f"retired artifact path re-entry: {path}: {marker}"
            compact_source = "".join(source.split())
            for marker in (
                'Path("cache")/"runtime_data"',
                "Path('cache')/'runtime_data'",
                'os.path.join("cache","runtime_data"',
                "os.path.join('cache','runtime_data'",
            ):
                assert marker not in compact_source, f"composed retired artifact path re-entry: {path}: {marker}"

    for path in (ROOT / "app.py", ROOT / "bootstrap_app_services.py", ROOT / "web_ui.py"):
        source = path.read_text(encoding="utf-8")
        for marker in retired_path_markers:
            assert marker not in source, f"retired artifact path re-entry: {path}: {marker}"


def test_lgbm_optuna_active_documentation_matches_locked_recipe() -> None:
    optional_capabilities = _read("docs/howto/optional_capabilities_entrypoints.md")
    start = optional_capabilities.index("### 2.3 Optuna（LGBM）")
    end = optional_capabilities.index("### 2.4 QuantStats", start)
    section = optional_capabilities[start:end]

    assert "`6/1/1`" in section
    assert "`42` 个交易日" in section
    assert "旧 `18/4/4/84d` 仅用于拒绝测试" in section
    assert "--train-window-months 4" not in section


def test_index_minute_30m_retirement_details_live_in_data_governance() -> None:
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    data_governance = _read("docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md")
    start = contracts.index("0.0F1 `INDEX_MINUTE_30M`")
    end = contracts.index("0.0G `fix-learn-1`")
    section = contracts[start:end]

    assert len(section.splitlines()) <= 8
    assert "docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md" in section
    assert "status=retired" in section
    assert "idx_mins_permission_unavailable_retired" in section
    assert "禁止新增 `index_30m_facts_` 或 `index_minute_30m_shadow_` 新字段" in section
    assert "必须另起高风险任务" in section

    assert "DataType：`DataType.INDEX_MINUTE_30M = \"index_minute_30m\"`" in data_governance
    assert "SSOT 路径：`trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`" in data_governance
    assert "消费者边界" in data_governance


def test_large_research_notes_are_downgraded_from_current_entrypoints() -> None:
    readme = _read("README.md")
    research_paths = (
        "docs/research/rl_model_gate_contract_plan_2026_05.md",
        "docs/research/rl_4trader_reward_regression_review_pack_2026_05.md",
        "docs/research/position_management_mainline_status_2026_05_16.md",
        "docs/research/opportunistic_holding_compare_plan_2026_05.md",
    )
    for path in research_paths:
        assert path not in readme

    model_gate = _read("docs/research/rl_model_gate_contract_plan_2026_05.md")
    reward_pack = _read("docs/research/rl_4trader_reward_regression_review_pack_2026_05.md")
    position_snapshot = _read("docs/research/position_management_mainline_status_2026_05_16.md")
    opportunistic_compare = _read("docs/research/opportunistic_holding_compare_plan_2026_05.md")

    assert "本文只作只读追溯和历史决策对照" in model_gate
    assert "不是新的变更前置审批或当前 SSOT" in model_gate
    assert "不是新的正式训练入口、参数变更入口或 gate 变更入口" in reward_pack
    assert "历史研究快照，只作只读追溯" in position_snapshot
    assert "只作只读追溯" in opportunistic_compare
