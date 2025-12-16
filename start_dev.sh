#!/bin/bash
# 启动开发环境（带Watch模式自动重载）

echo "=== 启动开发环境（Watch模式） ==="
echo ""

# 检查Docker是否运行
echo "检查Docker状态..."
if ! docker ps > /dev/null 2>&1; then
    echo "❌ Docker未运行！"
    echo "请先启动Docker，然后再运行此脚本。"
    exit 1
fi

echo "✅ Docker运行正常"
echo ""

# 启动服务（带Watch模式）
echo "启动所有服务（开启文件监控）..."
echo "Watch模式功能："
echo "  • 自动同步代码变化到容器"
echo "  • Streamlit自动重载页面"
echo "  • requirements.txt变更自动重建"
echo ""

docker compose up --watch

echo ""
echo "=== 服务已停止 ==="
