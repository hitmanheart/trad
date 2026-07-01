"""
文件路径：tests/unit/zservices/test_formal_plan_path_helper_specialization_guard.py
文件名：test_formal_plan_path_helper_specialization_guard.py
文件职责：防回流护栏；约束生产消费者优先使用 current/workflow/historical 专用 helper，而不是直接依赖通用 existing helper。
"""

from __future__ import annotations

from pathlib import Path


def test_production_consumers_do_not_call_generic_existing_formal_plan_resolver() -> None:
    root = Path(__file__).resolve().parents[3]
    allowed_files = {
        "zservices/trading/trading_plan_generation_shared.py",
    }
    search_roots = [
        root / "zservices",
        root / "zui",
        root / "tools",
    ]
    violations: list[str] = []
    marker = "resolve_existing_formal_team_plan_path("

    for search_root in search_roots:
        if not search_root.exists():
            continue
        for path in search_root.rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            if relative in allowed_files:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if marker in text:
                violations.append(relative)

    assert violations == []
