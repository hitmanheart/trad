# Docker自动启动配置脚本
# 配置Windows任务计划程序，在系统启动时自动启动Docker Watch模式

param(
    [switch]$Install,
    [switch]$Uninstall,
    [switch]$Status
)

$TaskName = "Docker-Watch-AutoStart"
$ScriptPath = "$PSScriptRoot\start_dev.ps1"

function Install-AutoStart {
    Write-Host "🔧 配置Docker Watch模式自动启动..." -ForegroundColor Green

    # 检查脚本是否存在
    if (-not (Test-Path $ScriptPath)) {
        Write-Host "❌ 找不到启动脚本: $ScriptPath" -ForegroundColor Red
        exit 1
    }

    # 创建任务触发器（系统启动后2分钟）
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $trigger.Delay = 'PT2M'  # 延迟2分钟，确保Docker Desktop完全启动

    # 创建任务动作
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ScriptPath`""

    # 创建任务设置
    $settings = New-ScheduledTaskSettingsSet -Compatibility Win8 -AllowStartIfOnBatteries -StartWhenAvailable
    $settings.ExecutionTimeLimit = 'PT0S'  # 无时间限制

    # 创建任务主体（以当前用户身份运行）
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

    try {
        # 注册任务
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force
        Write-Host "✅ 自动启动任务已创建成功！" -ForegroundColor Green
        Write-Host "📝 任务详情：" -ForegroundColor Yellow
        Write-Host "   - 任务名称: $TaskName" -ForegroundColor White
        Write-Host "   - 启动延迟: 系统启动后2分钟" -ForegroundColor White
        Write-Host "   - 执行脚本: $ScriptPath" -ForegroundColor White
        Write-Host ""
        Write-Host "🔄 重启电脑后，Docker Watch模式将自动启动" -ForegroundColor Cyan
    } catch {
        Write-Host "❌ 创建任务失败: $($_.Exception.Message)" -ForegroundColor Red
        exit 1
    }
}

function Uninstall-AutoStart {
    Write-Host "🗑️ 移除Docker Watch模式自动启动..." -ForegroundColor Yellow

    try {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
        Write-Host "✅ 自动启动任务已移除" -ForegroundColor Green
    } catch {
        Write-Host "❌ 移除任务失败: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "💡 可能任务不存在或权限不足" -ForegroundColor Yellow
    }
}

function Show-Status {
    Write-Host "📊 Docker Watch自动启动状态：" -ForegroundColor Cyan

    try {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        Write-Host "✅ 自动启动任务已配置" -ForegroundColor Green
        Write-Host "   - 状态: $($task.State)" -ForegroundColor White
        Write-Host "   - 下次运行: $($task.NextRunTime)" -ForegroundColor White
    } catch {
        Write-Host "❌ 未配置自动启动任务" -ForegroundColor Red
    }
}

# 主逻辑
Write-Host "=== Docker Watch 自动启动配置工具 ===" -ForegroundColor Green
Write-Host ""

if ($Install) {
    Install-AutoStart
} elseif ($Uninstall) {
    Uninstall-AutoStart
} elseif ($Status) {
    Show-Status
} else {
    Write-Host "使用方法：" -ForegroundColor Yellow
    Write-Host "  .\setup_auto_start.ps1 -Install    # 安装自动启动" -ForegroundColor White
    Write-Host "  .\setup_auto_start.ps1 -Uninstall  # 移除自动启动" -ForegroundColor White
    Write-Host "  .\setup_auto_start.ps1 -Status     # 查看状态" -ForegroundColor White
    Write-Host ""
    Write-Host "💡 建议：先运行 -Install 配置自动启动" -ForegroundColor Cyan
}
