#!/usr/bin/env pwsh
<#
.SYNOPSIS
    启动开发环境（带Watch模式自动重载）

.DESCRIPTION
    自动启动Docker Compose服务，并开启Watch模式实现代码热重载。
    适合开发环境使用，修改代码后会自动同步到容器并重载。

.NOTES
    - Watch模式会监控代码变化并自动同步
    - Streamlit会自动检测变化并重载页面
    - 按Ctrl+C停止所有服务
#>

Write-Host "=== 启动开发环境（Watch模式） ===" -ForegroundColor Green
Write-Host ""

# 检查Docker Desktop是否运行
Write-Host "检查Docker Desktop状态..." -ForegroundColor Yellow
$dockerRunning = $false
try {
    docker ps > $null 2>&1
    $dockerRunning = $?
} catch {
    $dockerRunning = $false
}

if (-not $dockerRunning) {
    Write-Host "❌ Docker Desktop未运行！" -ForegroundColor Red
    Write-Host "请先启动Docker Desktop，然后再运行此脚本。" -ForegroundColor Yellow
    exit 1
}

Write-Host "✅ Docker Desktop运行正常" -ForegroundColor Green
Write-Host ""

# 启动服务（带Watch模式）
Write-Host "启动所有服务（开启文件监控）..." -ForegroundColor Yellow
Write-Host "Watch模式功能：" -ForegroundColor Cyan
Write-Host "  • 自动同步代码变化到容器" -ForegroundColor Gray
Write-Host "  • Streamlit自动重载页面" -ForegroundColor Gray
Write-Host "  • requirements.txt变更自动重建" -ForegroundColor Gray
Write-Host ""

docker compose up --watch

Write-Host ""
Write-Host "=== 服务已停止 ===" -ForegroundColor Yellow
