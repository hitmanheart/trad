# 文件路径：tools/windows/run_ai_trading_docker_bootstrap_host.ps1
# 文件名：run_ai_trading_docker_bootstrap_host.ps1
# 文件职责：在用户未登录时以 S4U 用户身份幂等启动 Docker Desktop，并记录不含凭据的状态回执。

[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$DockerCommand = "docker.exe",
    [string]$UserProfilePath = $env:USERPROFILE
)

$ErrorActionPreference = "Stop"

function Write-JsonAtomic {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    $directory = Split-Path -Parent $Path
    [System.IO.Directory]::CreateDirectory($directory) | Out-Null
    $temporaryPath = "$Path.$([Guid]::NewGuid().ToString('N')).tmp"
    $json = $Value | ConvertTo-Json -Depth 20
    [System.IO.File]::WriteAllText(
        $temporaryPath,
        $json + [Environment]::NewLine,
        [System.Text.UTF8Encoding]::new($false)
    )
    [System.IO.File]::Move($temporaryPath, $Path, $true)
}

$startedAt = [DateTimeOffset]::UtcNow
$resolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$resolvedUserProfile = (Resolve-Path -LiteralPath $UserProfilePath).Path
$dockerExecutable = (Get-Command $DockerCommand -CommandType Application -ErrorAction Stop).Source
$receiptPath = Join-Path $resolvedProjectRoot "ai_trading\runtime\automation\docker_bootstrap_last.json"

$env:USERPROFILE = $resolvedUserProfile
$env:APPDATA = Join-Path $resolvedUserProfile "AppData\Roaming"
$env:LOCALAPPDATA = Join-Path $resolvedUserProfile "AppData\Local"
$env:DOCKER_CONFIG = Join-Path $resolvedUserProfile ".docker"

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$engineStarted = $false
try {
    & $dockerExecutable desktop status *> $null
    if ($LASTEXITCODE -ne 0) {
        & $dockerExecutable desktop start --timeout 180 *> $null
        if ($LASTEXITCODE -ne 0) {
            throw "docker_desktop_start_failed"
        }
        $engineStarted = $true
    }
    $serverVersion = (& $dockerExecutable version --format "{{.Server.Version}}" 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($serverVersion)) {
        throw "docker_engine_unavailable_after_start"
    }
    $receipt = [ordered]@{
        schema_version = "ai_trading_docker_bootstrap_receipt_v1"
        status = "ready"
        started_at = $startedAt.ToString("o")
        completed_at = [DateTimeOffset]::UtcNow.ToString("o")
        identity = $identity.Name
        identity_is_system = $identity.IsSystem
        engine_started = $engineStarted
        server_version = $serverVersion
    }
    Write-JsonAtomic -Path $receiptPath -Value $receipt
    $receipt | ConvertTo-Json -Compress
} catch {
    $receipt = [ordered]@{
        schema_version = "ai_trading_docker_bootstrap_receipt_v1"
        status = "failed"
        started_at = $startedAt.ToString("o")
        completed_at = [DateTimeOffset]::UtcNow.ToString("o")
        identity = $identity.Name
        identity_is_system = $identity.IsSystem
        reason = if ($_.Exception.Message -in @(
            "docker_desktop_start_failed",
            "docker_engine_unavailable_after_start"
        )) { $_.Exception.Message } else { "docker_bootstrap_unexpected_failure" }
    }
    Write-JsonAtomic -Path $receiptPath -Value $receipt
    throw
}
