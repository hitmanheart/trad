#!/usr/bin/env python3
"""检测系统核心类型的唯一权威性

防止类型脑裂：确保受保护的核心类型只在权威位置定义一次。

Usage:
    python tools/checks/check_type_authority.py
    或在 Makefile 中: make check-type-authority
"""

import ast
import sys
from pathlib import Path
from typing import Any

# 定义需要保护的核心类型及其唯一权威位置
PROTECTED_TYPES = {
    "ValidationResult": "share/types/validation_types.py",
    "DataContract": "zcore/kernel/share.contracts.py",
    # 未来可以继续添加其他需要保护的类型
    # "SignalResult": "zcore/domain/signals.py",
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


def should_skip_file(file_path: Path) -> bool:
    """判断是否应该跳过该文件"""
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


def check_type_authority(root_dir: Path = Path()) -> bool:
    """检查核心类型的唯一权威性

    Returns:
        True if all checks pass, False if violations found

    """
    violations = []
    files_checked = 0

    print("[inspect] 检查核心类型权威性...")
    print(f"   受保护的类型: {', '.join(PROTECTED_TYPES.keys())}")
    print()

    # 遍历所有 Python 文件
    for py_file in root_dir.rglob("*.py"):
        # 跳过排除的文件
        if should_skip_file(py_file):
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
                file_path_normalized = str(py_file).replace("\\", "/")

                if authority_path not in file_path_normalized:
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
    print("[ok] 所有核心类型定义符合唯一权威原则")
    print()
    print("[summary] 受保护的类型及其权威位置:")
    for type_name, authority_path in PROTECTED_TYPES.items():
        print(f"   • {type_name}: {authority_path}")
    print()
    return True


if __name__ == "__main__":
    success = check_type_authority()
    sys.exit(0 if success else 1)
