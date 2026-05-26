# 文件路径：tests/contracts/test_import_hygiene_exceptions.py
# 文件名：test_import_hygiene_exceptions.py
# 功能：治理最明显的同名文件风险（禁止裸导入常见重复名模块），强制使用全限定导入路径。

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 只治理“最明显”的重复名（不改文件名，仅约束导入方式）。
# - exceptions.py: 多处存在（zcore/zinfra/zservices...）
# - service_factory.py: 多处存在（di / services 等）
FORBIDDEN_TOP_LEVEL_MODULES = {"exceptions", "service_factory"}

# 避免扫描体量过大/非源码目录（只针对 import hygiene，不做语义/结构校验）
SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "data",
    "logs",
    "backups",
    "runtime_data",
    "evaluation_results",
    "hpo_results",
    "results",
    "reports",
    "test-results",
}

# 只扫描核心源码/测试目录，避免遍历无关路径导致超时
SEARCH_DIRS = [
    "zcore",
    "zinfra",
    "zservices",
    "strategies",
    "share",
    "config",
    "trad_data",
    "zui",
    "agents",
    "tests",
]


def _iter_python_files() -> list[Path]:
    files: list[Path] = []
    for subdir in SEARCH_DIRS:
        base = PROJECT_ROOT / subdir
        if not base.exists():
            continue
        for path in base.rglob("*.py"):
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            files.append(path)
    return files


def _find_forbidden_top_level_imports(path: Path) -> list[str]:
    try:
        source = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError):
        return []

    if not any(name in source for name in FORBIDDEN_TOP_LEVEL_MODULES):
        return []

    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        # 本测试只治理 import hygiene；语法错误由其他检查负责。
        return []

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in FORBIDDEN_TOP_LEVEL_MODULES:
                    lineno = getattr(node, "lineno", "?")
                    violations.append(
                        f"{path.relative_to(PROJECT_ROOT)}:{lineno} import {alias.name}"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0:
                continue
            if node.module in FORBIDDEN_TOP_LEVEL_MODULES:
                lineno = getattr(node, "lineno", "?")
                violations.append(
                    f"{path.relative_to(PROJECT_ROOT)}:{lineno} from {node.module} import ..."
                )

    return violations


@pytest.mark.timeout(180)
def test_no_top_level_exceptions_imports() -> None:
    violations: list[str] = []
    for file_path in _iter_python_files():
        violations.extend(_find_forbidden_top_level_imports(file_path))

    if violations:
        preview = "\n".join(violations[:50])
        extra = "" if len(violations) <= 50 else f"\n... (+{len(violations) - 50} more)"
        pytest.fail(
            "检测到禁止的裸导入：请使用全限定导入路径。\n"
            "- 例：`from zcore.kernel import exceptions`\n"
            "- 例：`from zservices.governance import service_factory`\n"
            f"{preview}{extra}"
        )
