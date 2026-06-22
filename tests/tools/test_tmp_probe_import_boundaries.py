"""
文件路径：tests/tools/test_tmp_probe_import_boundaries.py
文件名：test_tmp_probe_import_boundaries.py
文件职责：保护已退役 research-only tmp probe 不得回流。
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest

RETIRED_TMP_PROBE_PATHS = (
    Path("tools/tmp_explorer_baseline_history_topk_replay_20260519.py"),
    Path("tools/tmp_explorer_current_topk_formal_probe_20260519.py"),
    Path("tools/tmp_explorer_topk_19d_value_probe_20260519.py"),
    Path("tools/tmp_stable_candidate_generation_lite_18d_probe_20260520.py"),
    Path("tools/tmp_stable_selector_boundary_feature_probe_20260520.py"),
    Path("tools/tmp_stable_selector_boundary_rerank_v2_20260520.py"),
    Path("tools/tmp_stable_selector_boundary_rerank_v3_20260520.py"),
    Path("tools/tmp_stable_selector_shadow_repair_v1_20260520.py"),
    Path("tools/tmp_stable_selector_transmission_probe_20260520.py"),
    Path("tools/tmp_trend_candidate_generation_challenger_18d_probe_20260520.py"),
    Path("tools/tmp_trend_normal_negative_window_profile_probe_20260520.py"),
    Path("tools/tmp_trend_ranker_feature_priority_probe_20260520.py"),
    Path("tools/tmp_trend_selector_propagation_probe_20260520.py"),
    Path("tools/tmp_trend_selector_rank_mismatch_probe_20260520.py"),
    Path("tools/tmp_trend_soft_gate_conditional_constraint_probe_20260520.py"),
    Path("tools/tmp_trend_soft_gate_promote_preflight_20260520.py"),
    Path("tools/tmp_trend_soft_gate_promote_scope_probe_20260520.py"),
    Path("tools/tmp_trend_soft_gate_rebalance_probe_20260520.py"),
)


def test_retired_tmp_probe_files_stay_deleted() -> None:
    existing = [path.as_posix() for path in RETIRED_TMP_PROBE_PATHS if path.exists()]

    assert existing == []


def test_retired_tmp_probe_names_stay_out_of_active_entrypoints() -> None:
    scan_paths = [
        Path("README.md"),
        Path("tools/readme-tools.md"),
        Path("docs/tech_debt_governance.md"),
        Path("docs/tech_debt/tool_script_thinning.md"),
        Path(".github"),
        Path("config"),
    ]
    retired_names = {path.name for path in RETIRED_TMP_PROBE_PATHS}

    violations: list[str] = []
    for scan_path in scan_paths:
        if scan_path.is_file():
            candidates = [scan_path]
        elif scan_path.is_dir():
            candidates = [path for path in scan_path.rglob("*") if path.is_file()]
        else:
            continue
        for path in candidates:
            if path.suffix not in {".md", ".py", ".yml", ".yaml", ".json", ".toml"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for name in retired_names:
                if name in text:
                    violations.append(f"{path.as_posix()}: {name}")

    assert violations == []


@pytest.mark.parametrize("path", RETIRED_TMP_PROBE_PATHS)
def test_retired_tmp_probe_modules_are_not_importable(path: Path) -> None:
    module = path.with_suffix("").as_posix().replace("/", ".")

    with pytest.raises(ModuleNotFoundError):
        import_module(module)
