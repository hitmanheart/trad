#!/bin/bash
# 生产环境启动脚本（无 Docker Watch）

echo "🚀 启动生产环境..."
echo ""

# 停止现有容器
echo "📦 停止现有容器..."
docker compose down

# 清理 Python 缓存
echo "🧹 清理 Python 缓存..."
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -type f -name "*.pyc" -delete 2>/dev/null

# 启动容器（无 watch）
echo "🏭 启动生产环境（标准模式）..."
docker compose up -d

echo ""
echo "✅ 生产环境已启动"
echo ""
echo "📊 访问地址："
echo "   - Streamlit: http://localhost:8501"
echo "   - API:       http://localhost:8000"
echo ""
echo "📝 常用命令："
echo "   - 查看日志:   docker compose logs -f app"
echo "   - 查看状态:   docker ps"
echo "   - 重启服务:   docker compose restart app"
echo "   - 停止服务:   docker compose down"
echo ""
echo "💡 提示："
echo "   - 生产模式不会自动重启"
echo "   - 代码修改后需要手动执行: docker compose restart app"
echo ""
