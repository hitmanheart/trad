#!/usr/bin/env python3
"""检测系统核心类型的唯一权威性

防止类型脑裂：确保受保护的核心类型只在权威位置定义一次。

Usage:
    python tools/checks/check_type_authority.py
"""

import ast
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

# 定义需要保护的核心类型及其唯一权威位置
PROTECTED_TYPES = {
    "ValidationResult": "share/types/validation_types.py",
    "DataContract": "zcore/kernel/contracts.py",
}

# These definitions intentionally keep their historical names for import
# compatibility, but they are not the system-wide authority. Their semantics
# differ from the protected type, so they remain explicitly registered.
COMPATIBILITY_DEFINITIONS = {
    ("ValidationResult", "config/news/entity_relation_validator.py"):
        "实体关系配置专用结果，errors/warnings 保存结构化诊断对象",
    ("DataContract", "share/types/contracts/data_contracts.py"):
        "历史 share contract 导出，字段语义不同且当前无生产消费者",
}

# 排除的目录
EXCLUDE_DIRS = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    "htmlcov",
    "mutants",
    "backup",
    "backups",
    "vendor_wcwidth",
    "vendor_zhconv",
    "runtime_data",
    "data",
    "datasets",
    "models",
    "autogen",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "site-packages",
    "hpo_results",
    "results",
    "reports",
    "logs",
    "tmp",
    "temp",
}

# 排除的文件模式
EXCLUDE_FILES = {
    "test_",  # 测试文件
    "_test.py",
    "conftest.py",
}


class TypeDefinitionVisitor(ast.NodeVisitor):
    """访问 AST 查找类定义"""

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.definitions: list[tuple[str, int]] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> Any:
        # 检查是否是受保护的类型
        if node.name in PROTECTED_TYPES:
            self.definitions.append((node.name, node.lineno))
        self.generic_visit(node)


def should_skip_file(file_path: Path, root_dir: Path | None = None) -> bool:
    """判断是否应该跳过该文件"""
    if root_dir is not None:
        try:
            file_path = file_path.relative_to(root_dir)
        except ValueError:
            pass

    # 检查目录
    for part in file_path.parts:
        if part in EXCLUDE_DIRS:
            return True

    # 检查文件名
    file_name = file_path.name
    for pattern in EXCLUDE_FILES:
        if pattern in file_name:
            return True

    return False


def iter_python_files(root_dir: Path) -> Iterator[Path]:
    """遍历源码文件并在目录层面剪枝，避免扫描运行时产物。"""
    resolved_root = root_dir.resolve()
    for current_root, dir_names, file_names in os.walk(resolved_root):
        dir_names[:] = [name for name in dir_names if name not in EXCLUDE_DIRS]
        for file_name in file_names:
            if file_name.endswith(".py"):
                yield Path(current_root) / file_name


def check_type_authority(root_dir: Path = Path()) -> bool:
    """检查核心类型的唯一权威性

    Returns:
        True if all checks pass, False if violations found

    """
    root_dir = root_dir.resolve()
    violations = []
    compatibility_hits: list[tuple[str, str, str]] = []
    files_checked = 0

    print("[inspect] 检查核心类型权威性...")
    print(f"   受保护的类型: {', '.join(PROTECTED_TYPES.keys())}")
    print()

    # 遍历所有 Python 文件
    for py_file in iter_python_files(root_dir):
        # 跳过排除的文件
        if should_skip_file(py_file, root_dir):
            continue

        files_checked += 1

        try:
            with open(py_file, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content, filename=str(py_file))

            visitor = TypeDefinitionVisitor(str(py_file))
            visitor.visit(tree)

            # 检查是否在非权威位置定义了受保护类型
            for class_name, lineno in visitor.definitions:
                authority_path = PROTECTED_TYPES[class_name]
                relative_path = py_file.relative_to(root_dir).as_posix()

                if relative_path != authority_path:
                    compatibility_reason = COMPATIBILITY_DEFINITIONS.get(
                        (class_name, relative_path),
                    )
                    if compatibility_reason is not None:
                        compatibility_hits.append(
                            (class_name, relative_path, compatibility_reason),
                        )
                        continue
                    violations.append(
                        {
                            "file": str(py_file),
                            "line": lineno,
                            "class": class_name,
                            "authority": authority_path,
                        },
                    )

        except SyntaxError as e:
            # 跳过语法错误的文件（可能正在编辑）
            print(f"[warn]️  跳过文件（语法错误）: {py_file}: {e}", file=sys.stderr)
        except (OSError, UnicodeDecodeError) as e:
            # 跳过其他错误的文件
            print(f"[warn]️  跳过文件（读取错误）: {py_file}: {e}", file=sys.stderr)

    # 报告结果
    print(f"[stats] 检查了 {files_checked} 个 Python 文件")
    if compatibility_hits:
        print(f"[compat] 已登记兼容定义: {len(compatibility_hits)} 个")
        for class_name, relative_path, reason in compatibility_hits:
            print(f"   • {class_name}: {relative_path}（{reason}）")
    print()

    if violations:
        print("[fail] 发现类型脑裂违规！")
        print()
        print("以下文件在非权威位置定义了受保护的核心类型：")
        print()

        for v in violations:
            print(f"  [file] 文件: {v['file']}:{v['line']}")
            print(f"     类型: {v['class']}")
            print(f"     权威位置: {v['authority']}")
            print("     [fail] 违规: 在非权威位置定义了受保护类型")
            print()

        print("[fix] 修复建议:")
        print("   1. 删除非权威位置的类型定义")
        print("   2. 从权威位置导入该类型")
        print("   3. 如确需新类型，请使用不同的名称")
        print()

        return False
    print("[ok] 所有未登记的核心类型定义均符合唯一权威原则")
    print()
    print("[summary] 受保护的类型及其权威位置:")
    for type_name, authority_path in PROTECTED_TYPES.items():
        print(f"   • {type_name}: {authority_path}")
    print()
    return True


if __name__ == "__main__":
    success = check_type_authority()
    sys.exit(0 if success else 1)
