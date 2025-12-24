# Web性能测试脚本 (PowerShell版本)

Write-Host "==================================" -ForegroundColor Cyan
Write-Host "Web应用性能测试" -ForegroundColor Cyan
Write-Host "==================================" -ForegroundColor Cyan
Write-Host ""

# 检查Docker Desktop是否运行
Write-Host "1. 检查Docker Desktop状态..." -ForegroundColor Yellow
docker info > $null 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Docker Desktop未运行，请先启动Docker Desktop" -ForegroundColor Red
    exit 1
}
Write-Host "✅ Docker Desktop正在运行" -ForegroundColor Green
Write-Host ""

# 检查容器状态
Write-Host "2. 检查容器状态..." -ForegroundColor Yellow
docker compose ps
Write-Host ""

# 启动容器（如果未运行）
Write-Host "3. 确保容器正在运行..." -ForegroundColor Yellow
docker compose up -d
Write-Host ""

# 等待容器启动
Write-Host "4. 等待容器启动（5秒）..." -ForegroundColor Yellow
Start-Sleep -Seconds 5
Write-Host ""

# 检查MongoDB连接
Write-Host "5. 测试MongoDB连接..." -ForegroundColor Yellow
docker compose exec -T mongo mongosh --eval "db.adminCommand('ping')" > $null 2>&1
if ($LASTEXITCODE -eq 0) {
    Write-Host "✅ MongoDB连接正常" -ForegroundColor Green
} else {
    Write-Host "⚠️  MongoDB连接失败（部分功能可能不可用）" -ForegroundColor Yellow
}
Write-Host ""

# 启动Web应用
Write-Host "6. 启动Web应用..." -ForegroundColor Yellow
Write-Host "   访问地址: http://localhost:8501" -ForegroundColor Cyan
Write-Host "   按 Ctrl+C 停止" -ForegroundColor Cyan
Write-Host ""

# 在容器内启动streamlit
docker compose exec app sh -lc "streamlit run dashboard.py --server.port=8501 --server.address=0.0.0.0"
