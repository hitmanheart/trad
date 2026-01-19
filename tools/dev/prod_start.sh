#!/bin/bash
# 生产环境启动脚本（无 Docker Watch）

echo "[prod_start] starting production environment ..."
echo ""

# 停止现有容器
echo "[prod_start] stopping existing containers ..."
docker compose down

# 清理 Python 缓存
echo "[prod_start] cleaning Python caches ..."
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -type f -name "*.pyc" -delete 2>/dev/null

# 启动容器（无 watch）
echo "[prod_start] starting containers (standard mode) ..."
docker compose up -d

echo ""
echo "[prod_start] started"
echo ""
echo "[prod_start] endpoints:"
echo "   - Streamlit: http://localhost:8501"
echo "   - API:       http://localhost:8000"
echo ""
echo "[prod_start] useful commands:"
echo "   - 查看日志:   docker compose logs -f app"
echo "   - 查看状态:   docker ps"
echo "   - 重启服务:   docker compose restart app"
echo "   - 停止服务:   docker compose down"
echo ""
echo "[prod_start] notes:"
echo "   - 生产模式不会自动重启"
echo "   - 代码修改后需要手动执行: docker compose restart app"
echo ""
