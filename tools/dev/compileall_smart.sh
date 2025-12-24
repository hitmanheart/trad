#!/bin/sh
# ============================================================================#!/bin/bash
# 智能 compileall 替代脚本
# 用于替代 "docker compose exec app sh -lc 'python -m compileall .'" 调用

set -e

echo "🧠 智能语法检查 (替代compileall)..."

# 检查参数
FAST_MODE=""
if [[ "$1" == "--fast" || "$1" == "-f" ]]; then
    FAST_MODE="--fast"
    echo "⚡ 快速模式启用"
fi

# 检查是否在容器内
if [ -f /.dockerenv ]; then
    # 容器内直接执行
    python tools/checks/smart_syntax_check.py $FAST_MODE
else
    # 容器外通过docker compose执行
    docker compose exec app sh -lc "python tools/checks/smart_syntax_check.py $FAST_MODE"
fi

echo "✅ 智能语法检查完成"
# ============================================================================

# 设置项目根目录
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# 检查是否在容器内
if [ -f /.dockerenv ]; then
    # 在容器内，直接执行智能语法检查
    cd "$PROJECT_ROOT"
    python tools/checks/syntax_check.py
else
    # 在容器外，通过 docker compose 执行
    cd "$PROJECT_ROOT"
    docker compose exec app python tools/checks/syntax_check.py
fi
