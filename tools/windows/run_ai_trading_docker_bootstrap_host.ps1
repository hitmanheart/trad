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

function Invoke-DockerBootstrapCommand {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][int]$TimeoutSeconds,
        [Parameter(Mandatory = $true)][string]$TimeoutReason,
        [switch]$CaptureOutput
    )

    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $dockerExecutable
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    foreach ($argument in $Arguments) {
        $startInfo.ArgumentList.Add($argument)
    }

    $process = [System.Diagnostics.Process]::Start($startInfo)
    try {
        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        $output = $process.StandardOutput.ReadToEndAsync()
        $null = $process.StandardError.ReadToEndAsync()
        $timeoutMilliseconds = $TimeoutSeconds * 1000
        if (-not $process.WaitForExit($timeoutMilliseconds)) {
            try {
                $process.Kill()
            } catch [System.InvalidOperationException] {
                if (-not $process.HasExited) { throw }
            }
            throw $TimeoutReason
        }

        $text = ""
        if ($CaptureOutput -and $process.ExitCode -eq 0) {
            $remaining = [Math]::Max(0, $timeoutMilliseconds - [int]$timer.ElapsedMilliseconds)
            if (-not $output.Wait($remaining)) { throw $TimeoutReason }
            $text = $output.Result.Trim()
        }
        return @{ ExitCode = $process.ExitCode; Output = $text }
    } finally {
        $process.Dispose()
    }
}

$startedAt = [DateTimeOffset]::UtcNow
$resolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$resolvedUserProfile = (Resolve-Path -LiteralPath $UserProfilePath).Path
$receiptPath = Join-Path $resolvedProjectRoot "ai_trading\runtime\automation\docker_bootstrap_last.json"

$env:USERPROFILE = $resolvedUserProfile
$env:APPDATA = Join-Path $resolvedUserProfile "AppData\Roaming"
$env:LOCALAPPDATA = Join-Path $resolvedUserProfile "AppData\Local"
$env:DOCKER_CONFIG = Join-Path $resolvedUserProfile ".docker"

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$engineStarted = $false
$engineVersionArguments = @("--host", "npipe:////./pipe/dockerDesktopLinuxEngine", "version", "--format", "{{.Server.Version}}")
try {
    $docker = Get-Command $DockerCommand -CommandType Application -TotalCount 1 -ErrorAction SilentlyContinue
    if ($null -eq $docker) {
        throw "docker_cli_unavailable"
    }
    $dockerExecutable = $docker.Source
    $serverVersion = ""
    try {
        $engine = Invoke-DockerBootstrapCommand -Arguments $engineVersionArguments -TimeoutSeconds 15 -TimeoutReason "docker_engine_version_timeout" -CaptureOutput
        $serverVersion = $engine.Output
    } catch {
        if ($_.Exception.Message -ne "docker_engine_version_timeout") { throw }
    }

    if ([string]::IsNullOrWhiteSpace($serverVersion)) {
        $start = Invoke-DockerBootstrapCommand -Arguments @("desktop", "start", "--timeout", "180") -TimeoutSeconds 190 -TimeoutReason "docker_desktop_start_timeout"
        if ($start.ExitCode -ne 0) {
            throw "docker_desktop_start_failed"
        }
        $engineStarted = $true
        $engine = Invoke-DockerBootstrapCommand -Arguments $engineVersionArguments -TimeoutSeconds 15 -TimeoutReason "docker_engine_version_timeout" -CaptureOutput
        $serverVersion = $engine.Output
        if ([string]::IsNullOrWhiteSpace($serverVersion)) {
            throw "docker_engine_unavailable_after_start"
        }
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
            "docker_cli_unavailable",
            "docker_desktop_start_timeout",
            "docker_desktop_start_failed",
            "docker_engine_version_timeout",
            "docker_engine_unavailable_after_start"
        )) { $_.Exception.Message } else { "docker_bootstrap_unexpected_failure" }
    }
    Write-JsonAtomic -Path $receiptPath -Value $receipt
    throw
}
