"""
文件路径: tests/unit/test_no_schema_evaluation_config_imports.py
文件名: test_no_schema_evaluation_config_imports.py
文件职责:
- 防脑裂门禁：禁止业务/证据模块误用 schema 版 EvaluationConfig。

背景:
- 项目对外评估契约 SSOT 是 `share/contracts/evaluation_contracts.py::EvaluationConfig`。
- `share/contracts/unified_evaluator_schema.py::EvaluationConfig` 是历史/示例 schema，名称相同易误用。
- 一旦误用，会出现“配置字段不一致/缺成本字段/评估口径漂移”，属于高风险脑裂源。

策略:
- 只 gate “import surface”（from ... import EvaluationConfig），避免注释/文档误报。
- 不限制 `PerformanceMetrics`（它本就是 unified schema 的指标 SSOT）。
"""

from __future__ import annotations

import re
from pathlib import Path


def test_no_import_schema_evaluation_config() -> None:
    root = Path(__file__).resolve().parents[2]

    scan_roots = [
        root / "zservices",
        root / "strategies",
        root / "tools",
        root / "zcore",
        root / "zui",
    ]

    # Allowlist is intentionally empty: schema EvaluationConfig should not be used by runtime code.
    allowlisted: set[str] = set()

    patterns = [
        re.compile(
            r"^\\s*from\\s+share\\.contracts\\.unified_evaluator_schema\\s+import\\s+.*\\bEvaluationConfig\\b",
            re.M,
        ),
        re.compile(
            r"^\\s*from\\s+share\\.contracts\\.unified_evaluator_schema\\s+import\\s+EvaluationConfig\\b",
            re.M,
        ),
    ]

    offenders: list[str] = []
    for base in scan_roots:
        if not base.exists():
            continue
        for p in base.rglob("*.py"):
            rel = p.relative_to(root).as_posix()
            if rel.startswith("tests/"):
                continue
            if rel in allowlisted:
                continue

            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            if any(pat.search(txt) for pat in patterns):
                offenders.append(rel)

    assert not offenders, (
        "发现业务/证据模块误用 schema EvaluationConfig（脑裂风险）。\\n"
        "请使用 SSOT 契约：share/contracts/evaluation_contracts.py::EvaluationConfig。\\n"
        f"offenders={offenders}"
    )
