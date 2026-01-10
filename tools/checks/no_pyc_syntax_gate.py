#!/usr/bin/env python3
"""
文件路径：tools/checks/no_pyc_syntax_gate.py
文件名：no_pyc_syntax_gate.py
主要功能/职责：以 ast.parse 方式做无产物语法检查（不生成 __pycache__/*.pyc），用于 Backup/Quality Checkpoint 语法闸门。
"""

from __future__ import annotations

import ast
import pathlib

bad: list[str] = []
for p in pathlib.Path(".").rglob("*.py"):
    try:
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
    except SyntaxError as e:
        bad.append(f"{p}:{e.lineno}:{e.msg}")

if bad:
    print("\n".join(bad))
    raise SystemExit(1)

print("syntax ok")
