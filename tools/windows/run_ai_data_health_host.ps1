# 文件路径：tools/windows/run_ai_data_health_host.ps1
# 文件名：run_ai_data_health_host.ps1
# 文件职责：从 Windows 任务转发每日/周度 AI 数据健康编排到 Docker app 容器。

[CmdletBinding()]
param(
    [ValidateSet("daily", "weekly")][string]$Mode = "daily",
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$DockerCommand = "docker.exe",
    [string]$EndDay = "",
    [ValidateRange(1, 5)][int]$MaxRepairDays = 5
)

$ErrorActionPreference = "Stop"

function Resolve-Executable {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ([System.IO.Path]::IsPathRooted($Value)) {
        if (-not (Test-Path -LiteralPath $Value -PathType Leaf)) {
            throw "data_health_docker_missing:$Value"
        }
        return [System.IO.Path]::GetFullPath($Value)
    }
    $command = Get-Command $Value -CommandType Application -ErrorAction Stop
    return [System.IO.Path]::GetFullPath($command.Source)
}

$root = (Resolve-Path -LiteralPath $ProjectRoot).Path
$docker = Resolve-Executable -Value $DockerCommand
$dayArg = if ([string]::IsNullOrWhiteSpace($EndDay)) { "" } else {
    $normalized = $EndDay.Trim() -replace "-", ""
    if ($normalized -notmatch '^\d{8}$') { throw "data_health_end_day_invalid" }
    " --end-day $normalized"
}
$command = "cd /app && python tools/run_ai_data_health_check.py --mode $Mode --max-repair-days $MaxRepairDays$dayArg"

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$output = & $docker compose exec -T app sh -lc $command 2>&1
$exitCode = $LASTEXITCODE
$payload = @($output | Where-Object { [string]$_ -match '^\s*\{' }) | Select-Object -Last 1
if ($payload) {
    Write-Output $payload
} else {
    $output | ForEach-Object { Write-Output $_ }
}

if ($exitCode -ne 0) {
    throw "data_health_docker_failed:$exitCode"
}

if ($Mode -eq "daily") {
    $cleanupCommand = "cd /app && python tools/run_ai_trading_legacy_cleanup.py"
    $cleanupOutput = & $docker compose exec -T app sh -lc $cleanupCommand 2>&1
    $cleanupExitCode = $LASTEXITCODE
    $cleanupPayload = @(
        $cleanupOutput | Where-Object { [string]$_ -match '^\s*\{' }
    ) | Select-Object -Last 1
    if ($cleanupPayload) {
        Write-Output $cleanupPayload
    } else {
        $cleanupOutput | ForEach-Object { Write-Output $_ }
    }
    if ($cleanupExitCode -ne 0) {
        Write-Warning "legacy_cleanup_blocked:$cleanupExitCode"
    }
}
