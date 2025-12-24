#!/bin/bash
# 开发环境快速语法检查脚本
# 替代 "docker compose exec app sh -lc 'python -m compileall .'" 调用

set -e

echo "🚀 开发环境语法检查..."

# 检查是否在容器内
if [ -f /.dockerenv ]; then
    # 容器内直接执行
    python tools/checks/smart_syntax_check.py --fast
else
    # 容器外通过docker compose执行
    docker compose exec app sh -lc "python tools/checks/smart_syntax_check.py --fast"
fi

echo "✅ 语法检查完成"
