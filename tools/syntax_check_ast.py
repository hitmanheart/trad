"""
文件路径: tools/syntax_check_ast.py
文件名: syntax_check_ast.py
主要功能/职责: 以 AST 解析方式做全仓库 Python 语法检查（不产生 *.pyc / __pycache__），用于提交前最低质量闸门。
"""

from __future__ import annotations

import ast
import pathlib
import sys


def main() -> int:
    bad: list[str] = []
    for p in pathlib.Path(".").rglob("*.py"):
        try:
            ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError as e:
            bad.append(f"{p}:{e.lineno}:{e.msg}")
    if bad:
        print("\n".join(bad))
        return 1
    print("syntax ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
