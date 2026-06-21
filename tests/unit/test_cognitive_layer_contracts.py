"""
文件路径：tests/unit/test_cognitive_layer_contracts.py
文件名：test_cognitive_layer_contracts.py
文件职责：保护认知层扩展与治理入口的最小正式契约，避免后续文档/Makefile 回归旧口径。
"""

from __future__ import annotations

from pathlib import Path


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_makefile_governance_entry_uses_weekly_governance_review() -> None:
    text = _read_text("Makefile")
    assert "tools/diagnostics/weekly_governance_review.py" in text
    assert "tools/architecture/governance_runner.py" not in text
    assert "docker compose exec -T app sh -lc" in text
    assert "--skip-policy-tuning --walk-forward-max-files 20" in text


def test_readme_and_contracts_keep_cognitive_layer_contracts() -> None:
    readme = _read_text("README.md")
    contracts = _read_text("docs/architecture/PROJECT_CONTRACTS.md")
    cognitive_archive = _read_text("docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md")

    readme_entry_markers = (
        "runtime_data/market_env_regime_similarity_last.json",
        "runtime_data/trading_plan_brief_last.json",
        "runtime_data/review/review_case_pack_last.json",
        "runtime_data/review/review_memory_last.json",
        "runtime_data/review/strategy_quality_last.json",
        "cloud_review_last.json",
        "新人 / 新 AI 固定交接清单",
        "docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md",
        "docs/howto/evaluation_entrypoints.md",
        "docs/architecture/PROJECT_CONTRACTS.md",
        "runtime_data/test/*",
        "backfill/replay",
    )
    for marker in readme_entry_markers:
        assert marker in readme, f"README should retain marker: {marker}"

    contract_detail_markers = (
        "runtime_data/market_env_regime_similarity_last.json",
        "runtime_data/trading_plan_brief_last.json",
        "runtime_data/review/review_case_pack_last.json",
        "review_case_pack_history/*.json",
        "runtime_data/review/review_memory_last.json",
        "review_memory_history/*.json",
        "runtime_data/review/strategy_quality_last.json",
        "strategy_quality_history/*.json",
        "runtime_data/review/cloud_review_history/*.json",
        "tools/diagnostics/cognitive_review_smoke.py",
        "tools/diagnostics/build_cognitive_asset_manifest.py",
        "tools/diagnostics/build_evaluation_asset_manifest.py",
        "tools/diagnostics/build_cloud_review_payload.py",
        "tools/diagnostics/materialize_cloud_review_result.py",
        "cognitive_asset_manifest_last.json",
        "evaluation_asset_manifest_last.json",
        "cloud_review_payload_last.json",
        "cloud_review_last.json",
        "config/prompts/cloud_review_reasoning_v1.json",
        "认知资产固定目录",
        "正式财富根目录：`runtime_data/`",
        "测试态镜像根目录：`runtime_data/test/`",
        "桥接层实现不限定 API / CLI",
        "项目正式契约不依赖人工登录终端",
        "`codex exec` / `claude -p`",
        "先看 4 份事实",
        "active_experience_warnings",
        "Stage 3 默认不启动",
        "当前已落地的轻量长期记忆：`review_memory / strategy_quality`",
        "更重的 `pattern memory / 自动经验写回 / 自动改参` 当前不进实施",
        "只允许进入 `experience_warnings` 提醒",
        "`P4` 的正式定位是决策支持，不是自动调参",
        "first_hit_date",
        "real_hit_count",
        "paper_hit_count",
        "research_hit_count",
        "evidence_strength",
        "promotion_status",
        "candidate | paper_validated | real_validated | promoted_warning",
        "analysis_appendix_references",
        "云端或 LLM 不可用时不影响主链",
        "runtime_data/test/*",
        "stock_selection_by_trader",
        "backfill/replay",
    )
    for marker in contract_detail_markers:
        assert marker in contracts, f"PROJECT_CONTRACTS should retain marker: {marker}"

    assert "README 不再维护云端桥接、目录枚举、命令流水和字段级说明" in readme
    assert "长期记忆主链固定为 `facts -> review_case_pack -> review_memory / strategy_quality`" in readme
    assert "当前认知层正式主线是什么" in cognitive_archive
    assert "review_case_pack` 是 `review_memory / strategy_quality` 的唯一上游输入" in contracts
