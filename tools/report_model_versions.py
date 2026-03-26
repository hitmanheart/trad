#!/usr/bin/env python3
"""
文件路径：tools/report_model_versions.py
文件名：report_model_versions.py
文件职责：输出当前项目训练模型版本总表，供新窗口 / 新 AI / 人工快速确认正式版本口径。
"""

from __future__ import annotations

import json

from share.contracts.model_version_contracts import get_model_version_registry


def main() -> int:
    print(json.dumps(get_model_version_registry(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
