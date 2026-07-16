#!/usr/bin/env python3
"""
文件路径: tools/checks/check_path_conventions.py
文件名: check_path_conventions.py
主要功能: 检测路径约定漂移（禁止重新引入 /app/data 或根 data/，并禁止绕过路径 SSOT 直接读 DATA_DIR 类 env）。
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SCAN_EXTS: tuple[str, ...] = (
    ".py",
    ".yml",
    ".yaml",
    ".toml",
    ".json",
)

EXCLUDED_DIR_NAMES: set[str] = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".reports",
    ".qoder",
    ".stash_patches",
    "__pycache__",
    "backups",
    "cache",
    "data_cache",
    "docker_data",
    "logs",
    "reports",
    "results",
    "runtime_data",
    "temp",
    "tests",
}

RETIRED_ROOT_DIR_NAMES: tuple[str, ...] = ("evaluation_results",)


DISALLOWED_ABS_DATA_ROOT = "/app/data"
_DISALLOWED_LOCAL_DATA_PATTERNS: tuple[re.Pattern[str], ...] = (
    # 典型： "data/xxx" 或 './data/xxx'（避免误伤 'metadata/'、'cache/data' 等）
    re.compile(r"""["'](?:\./)?data[\\/]+"""),
    # 典型（yaml/compose）：- ./data:/app/data
    re.compile(r"""(?:^|\s)\./data(?::|/|\\)"""),
)

# 这些 env 只允许在 zinfra.config.path_settings 里被读取（SSOT）。
SSOT_ONLY_ENV_NAMES: set[str] = {"DATA_DIR", "TEST_DATA_DIR", "TRAD_DATA_DIR"}

ALLOWED_ENV_READ_FILES: set[Path] = {
    (PROJECT_ROOT / "zinfra/config/path_settings.py").resolve(),
    (PROJECT_ROOT / "tools/checks/check_path_conventions.py").resolve(),
}


@dataclass(frozen=True)
class Violation:
    path: Path
    lineno: int
    message: str


def _iter_candidate_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # prune dirs early
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIR_NAMES]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix in DEFAULT_SCAN_EXTS:
                out.append(p)
            elif p.name.startswith("docker-compose") and p.name.endswith(".yml"):
                out.append(p)
    return out


def _scan_text_for_path_drift(path: Path) -> list[Violation]:
    if path.resolve() in ALLOWED_ENV_READ_FILES:
        return []

    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError):
        return []

    violations: list[Violation] = []

    # 1) 禁止硬编码 /app/data 作为数据根（代码/配置里出现就视为漂移）
    if DISALLOWED_ABS_DATA_ROOT in text:
        for idx, line in enumerate(text.splitlines(), start=1):
            if DISALLOWED_ABS_DATA_ROOT in line:
                violations.append(
                    Violation(
                        path=path,
                        lineno=idx,
                        message=f"检测到硬编码 '{DISALLOWED_ABS_DATA_ROOT}'（应通过路径 SSOT 获取数据根）",
                    )
                )

    # 2) 禁止根目录 data/ 作为数据根（避免 data/ 目录复活）
    for idx, line in enumerate(text.splitlines(), start=1):
        if any(p.search(line) for p in _DISALLOWED_LOCAL_DATA_PATTERNS):
            violations.append(
                Violation(
                    path=path,
                    lineno=idx,
                    message="检测到本地 './data' 或字符串 'data/' 作为数据根（应使用 trad_data/ 或 temp/ 等规范目录）",
                )
            )

    return violations


class _EnvReadVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.env_reads: list[tuple[int, str]] = []

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802 (project style)
        # os.getenv("DATA_DIR")
        if isinstance(node.func, ast.Attribute) and node.func.attr == "getenv":
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "os"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                name = node.args[0].value
                if name in SSOT_ONLY_ENV_NAMES:
                    self.env_reads.append((getattr(node, "lineno", 1), name))

        # os.environ.get("DATA_DIR")
        if isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            if (
                isinstance(node.func.value, ast.Attribute)
                and isinstance(node.func.value.value, ast.Name)
                and node.func.value.value.id == "os"
                and node.func.value.attr == "environ"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                name = node.args[0].value
                if name in SSOT_ONLY_ENV_NAMES:
                    self.env_reads.append((getattr(node, "lineno", 1), name))

        self.generic_visit(node)


def _scan_python_for_env_bypass(path: Path) -> list[Violation]:
    if path.resolve() in ALLOWED_ENV_READ_FILES:
        return []

    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []

    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        # 语法错误不在本工具职责内，由语法闸门/其它检查处理
        return []

    visitor = _EnvReadVisitor()
    visitor.visit(tree)
    return [
        Violation(
            path=path,
            lineno=lineno,
            message=f"检测到绕过路径 SSOT 读取 env: {name}（仅允许在 zinfra/config/path_settings.py 读取）",
        )
        for lineno, name in visitor.env_reads
    ]


def _retired_root_dir_violations(root: Path) -> list[Violation]:
    return [
        Violation(
            path=root / name,
            lineno=1,
            message=f"检测到已退役根目录 '{name}/'（正式评估产物只允许写入 runtime_data/ 或 reports/）",
        )
        for name in RETIRED_ROOT_DIR_NAMES
        if (root / name).exists()
    ]


def main() -> int:
    files = _iter_candidate_files(PROJECT_ROOT)
    violations = _retired_root_dir_violations(PROJECT_ROOT)

    for p in files:
        # 文档中允许出现历史说明，避免误伤：只对可执行/配置做检查（已通过后缀筛选）
        violations.extend(_scan_text_for_path_drift(p))
        if p.suffix == ".py":
            violations.extend(_scan_python_for_env_bypass(p))

    if not violations:
        print("path conventions ok")
        return 0

    print("PATH CONVENTION VIOLATIONS:")
    for v in sorted(violations, key=lambda x: (str(x.path), x.lineno, x.message)):
        rel = v.path.relative_to(PROJECT_ROOT)
        print(f"- {rel}:{v.lineno}: {v.message}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
