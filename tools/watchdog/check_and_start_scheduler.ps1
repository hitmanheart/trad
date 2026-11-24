<#
文件路径：tools/watchdog/check_and_start_scheduler.ps1
文件名：check_and_start_scheduler.ps1
文件职责：
- 给宿主机计划任务调用，检查 `scheduler` 容器是否在运行；
- 若已存在的容器未运行，则最多尝试启动 2 次，并把结果写入运行态事实文件；
- 这是宿主机 watchdog，不替代 scheduler 启动后的正式补洞逻辑。
#>

param(
    [string]$ProjectDirectory = "G:\gp\trad",
    [string]$ComposeFile = "G:\gp\trad\docker-compose.yml",
    [string]$ServiceName = "scheduler",
    [int]$MaxAttempts = 2
)

$ErrorActionPreference = "Stop"

function Write-JsonFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][hashtable]$Payload
    )
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    $tmp = "$Path.tmp"
    ($Payload | ConvertTo-Json -Depth 8) + "`n" | Set-Content -LiteralPath $tmp -Encoding UTF8
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Get-ComposeArgs {
    return @("--project-directory", $ProjectDirectory, "-f", $ComposeFile)
}

$statusPath = Join-Path $ProjectDirectory "runtime_data\system_scheduler_watchdog_last.json"
$startedAt = [DateTimeOffset]::Now.ToString("o")
$composeArgs = Get-ComposeArgs
$result = @{
    schema_version = "system_scheduler_watchdog_v1"
    generated_at = $startedAt
    project_directory = $ProjectDirectory
    compose_file = $ComposeFile
    service = $ServiceName
    status = "unknown"
    attempts = @()
}

try {
    $psArgs = $composeArgs + @("ps", "--status", "running", "--services")
    $runningServices = & docker compose @psArgs 2>&1
    if ($LASTEXITCODE -ne 0) { throw "compose_running_services_unavailable" }
    $isRunning = @($runningServices) -contains $ServiceName
    if ($isRunning) {
        $result.status = "already_running"
        Write-JsonFile -Path $statusPath -Payload $result
        exit 0
    }

    $containerArgs = $composeArgs + @("ps", "--all", "--quiet", $ServiceName)
    $containerIds = @( & docker compose @containerArgs 2>&1 )
    if ($LASTEXITCODE -ne 0) { throw "compose_service_container_unavailable" }
    if ($containerIds.Count -ne 1 -or $containerIds[0] -notmatch '^[0-9a-f]{12,64}$') {
        $result.status = "service_container_unavailable"
        Write-JsonFile -Path $statusPath -Payload $result
        exit 1
    }
    $containerId = [string]$containerIds[0]

    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        $attemptPayload = @{
            attempt = $attempt
            started_at = [DateTimeOffset]::Now.ToString("o")
            action = "docker start"
        }
        try {
            $output = & docker start $containerId 2>&1
            $attemptPayload.output = @($output) -join "`n"
            if ($LASTEXITCODE -ne 0) { throw "docker_start_failed" }
            Start-Sleep -Seconds 8
            $containerState = & docker inspect --format '{{.State.Running}}' $containerId 2>&1
            $isRunning = $LASTEXITCODE -eq 0 -and [string]$containerState -eq "true"
            $attemptPayload.running = $isRunning
            $attemptPayload.finished_at = [DateTimeOffset]::Now.ToString("o")
            $result.attempts += $attemptPayload
            if ($isRunning) {
                $result.status = "started"
                Write-JsonFile -Path $statusPath -Payload $result
                exit 0
            }
        } catch {
            $attemptPayload.error = $_.Exception.Message
            $attemptPayload.finished_at = [DateTimeOffset]::Now.ToString("o")
            $attemptPayload.running = $false
            $result.attempts += $attemptPayload
        }
    }

    $result.status = "failed_after_retry"
    Write-JsonFile -Path $statusPath -Payload $result
    exit 1
} catch {
    $result.status = "watchdog_exception"
    $result.error = $_.Exception.Message
    Write-JsonFile -Path $statusPath -Payload $result
    exit 2
}
