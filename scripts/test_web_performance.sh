#!/bin/bash
# Web性能测试脚本

echo "=================================="
echo "Web应用性能测试"
echo "=================================="
echo ""

# 检查Docker Desktop是否运行
echo "1. 检查Docker Desktop状态..."
docker info > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "❌ Docker Desktop未运行，请先启动Docker Desktop"
    exit 1
fi
echo "✅ Docker Desktop正在运行"
echo ""

# 检查容器状态
echo "2. 检查容器状态..."
docker compose ps
echo ""

# 启动容器（如果未运行）
echo "3. 确保容器正在运行..."
docker compose up -d
echo ""

# 等待容器启动
echo "4. 等待容器启动（5秒）..."
sleep 5
echo ""

# 检查MongoDB连接
echo "5. 测试MongoDB连接..."
docker compose exec -T mongo mongosh --eval "db.adminCommand('ping')" > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ MongoDB连接正常"
else
    echo "⚠️  MongoDB连接失败（部分功能可能不可用）"
fi
echo ""

# 启动Web应用
echo "6. 启动Web应用..."
echo "   访问地址: http://localhost:8501"
echo "   按 Ctrl+C 停止"
echo ""

# 在容器内启动streamlit
docker compose exec app sh -lc "streamlit run dashboard.py --server.port=8501 --server.address=0.0.0.0"
