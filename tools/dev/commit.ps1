# Windows PowerShell 版本的安全提交脚本
# 使用容器内的 AI 提交工具执行安全提交

Write-Host "🚀 使用容器内 AI 提交工具..." -ForegroundColor Cyan
Write-Host "================================" -ForegroundColor Cyan

# 检查 Docker 是否运行
try {
    $null = docker info 2>&1
} catch {
    Write-Host "❌ Docker 未运行，请先启动 Docker Desktop" -ForegroundColor Red
    exit 1
}

# 检查容器是否运行
$containerStatus = docker compose ps | Select-String "app.*running"
if (-not $containerStatus) {
    Write-Host "⚠️ 容器未运行，正在启动..." -ForegroundColor Yellow
    docker compose up -d
    Start-Sleep -Seconds 3
}

# 构建命令参数
$arguments = $args -join " "
$command = "python scripts/ai/aicommit.py $arguments"

Write-Host "执行命令: $command" -ForegroundColor Gray
Write-Host ""

# 执行提交
docker compose exec app sh -lc "$command"

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "================================" -ForegroundColor Cyan
    Write-Host "✅ 提交完成" -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "================================" -ForegroundColor Cyan
    Write-Host "❌ 提交失败（退出码: $LASTEXITCODE）" -ForegroundColor Red
}

exit $LASTEXITCODE
