# 文件路径：tools/windows/run_ai_data_health_host.ps1
# 文件名：run_ai_data_health_host.ps1
# 文件职责：从 Windows 任务转发每日/周度 AI 数据健康编排到 Docker app 容器。

[CmdletBinding()]
param(
    [ValidateSet("daily", "weekly")][string]$Mode = "daily",
    [string]$ProjectRoot = "",
    [string]$DockerCommand = "docker.exe",
    [string]$EndDay = "",
    [ValidateRange(1, 5)][int]$MaxRepairDays = 5
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    # PowerShell evaluates parameter defaults before $PSScriptRoot is
    # available in direct -File invocation.  Resolve the repository root
    # after binding so manual recovery and new-machine registration use the
    # same default as the registered task.
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path
}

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
Push-Location -LiteralPath $root
try {
    $output = & $docker compose exec -T app sh -lc $command 2>&1
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
$payload = @($output | Where-Object { [string]$_ -match '^\s*\{' }) | Select-Object -Last 1
if ($payload) {
    Write-Output $payload
} else {
    $output | ForEach-Object { Write-Output $_ }
}

if ($exitCode -ne 0) {
    throw "data_health_docker_failed:$exitCode"
}
