#!/bin/bash
# 开发环境启动脚本（带 Docker Watch）

echo "🚀 启动开发环境（Docker Watch 模式）..."
echo ""

# 停止现有容器
echo "📦 停止现有容器..."
docker compose down

# 清理 Python 缓存
echo "🧹 清理 Python 缓存..."
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -type f -name "*.pyc" -delete 2>/dev/null

# 启动 watch 模式
echo "👀 启动 Docker Watch 模式..."
echo "   - 代码修改将自动同步"
echo "   - 容器将自动重启"
echo ""
docker compose up -d --watch

echo ""
echo "✅ 开发环境已启动"
echo ""
echo "📊 访问地址："
echo "   - Streamlit: http://localhost:8501"
echo "   - API:       http://localhost:8000"
echo ""
echo "📝 常用命令："
echo "   - 查看日志:   docker compose logs -f app"
echo "   - 查看状态:   docker ps"
echo "   - 停止服务:   docker compose down"
echo ""
echo "💡 提示："
echo "   - Watch 模式已启用，修改代码后会自动重启"
echo "   - 首次启动需要 30-60 秒，请耐心等待"
echo "   - 修改代码后等待 15-30 秒自动重启"
echo ""
