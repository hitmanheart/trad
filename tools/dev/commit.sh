#!/bin/bash
# 安全提交快捷脚本
# 使用容器内的 AI 提交工具执行安全提交

set -e

echo "🚀 使用容器内 AI 提交工具..."
echo "================================"

# 检查 Docker 是否运行
if ! docker info > /dev/null 2>&1; then
    echo "❌ Docker 未运行，请先启动 Docker Desktop"
    exit 1
fi

# 检查容器是否运行
if ! docker compose ps | grep -q "app.*running"; then
    echo "⚠️ 容器未运行，正在启动..."
    docker compose up -d
    sleep 3
fi

# 执行提交
docker compose exec app sh -lc "python scripts/ai/aicommit.py $*"

exit_code=$?

if [ $exit_code -eq 0 ]; then
    echo ""
    echo "================================"
    echo "✅ 提交完成"
else
    echo ""
    echo "================================"
    echo "❌ 提交失败（退出码: $exit_code）"
fi

exit $exit_code
