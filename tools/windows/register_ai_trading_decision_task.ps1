# 文件路径：tools/windows/register_ai_trading_decision_task.ps1
# 文件名：register_ai_trading_decision_task.ps1
# 文件职责：注册唯一 AI research shadow 主机任务，不注册或消费正式 scheduler request。

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$TaskName = "trad-ai-trading-decision-shadow",
    [ValidateRange(5, 1440)][int]$IntervalMinutes = 15,
    [string]$CodexHome = $env:CODEX_HOME,
    [string]$UserProfilePath = $env:USERPROFILE,
    [string]$AllProxy = $env:ALL_PROXY,
    [string]$CodexCommand = "",
    [string]$DockerCommand = "",
    [string]$PowerShellCommand = "",
    [switch]$RunAsCurrentUser
)

$ErrorActionPreference = "Stop"

function Resolve-Executable {
    param(
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$Configured,
        [Parameter(Mandatory = $true)][string]$Fallback
    )
    $candidate = if ($Configured) { $Configured } else { $Fallback }
    $command = Get-Command $candidate -ErrorAction Stop
    return $command.Source
}

function Quote-TaskArgument {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ($Value.Contains('"')) {
        throw "scheduled_task_argument_contains_quote"
    }
    return '"' + $Value + '"'
}

$resolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$runnerPath = (Resolve-Path -LiteralPath (
    Join-Path $resolvedProjectRoot "tools\windows\run_ai_trading_decision_host.ps1"
)).Path
$policyPath = Join-Path $resolvedProjectRoot "config\ai_trading_decision_policy.json"
if (-not (Test-Path -LiteralPath $policyPath -PathType Leaf)) {
    throw "ai_trading_decision_policy_missing:$policyPath"
}

$resolvedUserProfile = (Resolve-Path -LiteralPath $UserProfilePath).Path
$resolvedCodexHome = (Resolve-Path -LiteralPath $CodexHome).Path
$resolvedCodexCommand = Resolve-Executable -Configured $CodexCommand -Fallback "codex.exe"
$resolvedDockerCommand = Resolve-Executable -Configured $DockerCommand -Fallback "docker.exe"
$resolvedPowerShell = Resolve-Executable -Configured $PowerShellCommand -Fallback "pwsh.exe"

$argumentParts = @(
    "-NoLogo",
    "-NoProfile",
    "-NonInteractive",
    "-ExecutionPolicy", "Bypass",
    "-File", (Quote-TaskArgument -Value $runnerPath),
    "-ProjectRoot", (Quote-TaskArgument -Value $resolvedProjectRoot),
    "-CodexCommand", (Quote-TaskArgument -Value $resolvedCodexCommand),
    "-DockerCommand", (Quote-TaskArgument -Value $resolvedDockerCommand),
    "-CodexHome", (Quote-TaskArgument -Value $resolvedCodexHome)
)
if (-not [string]::IsNullOrWhiteSpace($AllProxy)) {
    $argumentParts += @("-AllProxy", (Quote-TaskArgument -Value $AllProxy.Trim()))
}
$argumentParts += @("-UserProfilePath", (Quote-TaskArgument -Value $resolvedUserProfile))
$action = New-ScheduledTaskAction `
    -Execute $resolvedPowerShell `
    -Argument ($argumentParts -join " ") `
    -WorkingDirectory $resolvedProjectRoot
$trigger = New-ScheduledTaskTrigger `
    -Once `
    -At ((Get-Date).AddMinutes(1)) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -WakeToRun `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 5)
$principal = if ($RunAsCurrentUser) {
    $currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    New-ScheduledTaskPrincipal -UserId $currentIdentity -LogonType Interactive -RunLevel Highest
} else {
    New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
}
$task = New-ScheduledTask `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "trad research-only AI decision shadow; no formal scheduler request access"

if ($PSCmdlet.ShouldProcess($TaskName, "Register research-only AI trading decision task")) {
    Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null
}

[ordered]@{
    status = if ($WhatIfPreference) { "what_if" } else { "registered" }
    task_name = $TaskName
    interval_minutes = $IntervalMinutes
    principal = if ($RunAsCurrentUser) { "current_user" } else { "SYSTEM" }
    project_root = $resolvedProjectRoot
    runner_path = $runnerPath
    codex_command = $resolvedCodexCommand
    docker_command = $resolvedDockerCommand
    codex_home = $resolvedCodexHome
} | ConvertTo-Json -Compress
