# 文件路径：tools/windows/register_ai_trading_performance_retro_tasks.ps1
# 文件名：register_ai_trading_performance_retro_tasks.ps1
# 文件职责：注册独立的周/月 AI performance-retro SYSTEM 计划任务。

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$WeeklyTaskName = "trad-ai-performance-retro-weekly",
    [string]$MonthlyTaskName = "trad-ai-performance-retro-monthly",
    [string]$CodexHome = $env:CODEX_HOME,
    [string]$UserProfilePath = $env:USERPROFILE,
    [string]$CodexCommand = "",
    [string]$DockerCommand = "",
    [string]$PowerShellCommand = "",
    [switch]$RunAsCurrentUser
)

$ErrorActionPreference = "Stop"

function Resolve-Executable {
    param([string]$Configured, [string]$Fallback)
    $command = Get-Command $(if ($Configured) { $Configured } else { $Fallback }) -CommandType Application -ErrorAction Stop
    return [System.IO.Path]::GetFullPath($command.Source)
}

function Quote-TaskArgument {
    param([string]$Value)
    if ($Value.Contains('"')) { throw "retro_task_argument_contains_quote" }
    return '"' + $Value + '"'
}

function Grant-ScheduledTaskReadExecute {
    param([string]$Name, [string]$Sid)
    $service = New-Object -ComObject "Schedule.Service"
    $service.Connect()
    $registeredTask = $service.GetFolder("\").GetTask("\$Name")
    $descriptor = [System.Security.AccessControl.RawSecurityDescriptor]::new($registeredTask.GetSecurityDescriptor(7))
    $identifier = [System.Security.Principal.SecurityIdentifier]::new($Sid)
    $readExecuteMask = 0x1200A9
    foreach ($ace in $descriptor.DiscretionaryAcl) {
        if ($ace -is [System.Security.AccessControl.CommonAce] -and $ace.SecurityIdentifier -eq $identifier -and ($ace.AccessMask -band $readExecuteMask) -eq $readExecuteMask) {
            return "already_present"
        }
    }
    $descriptor.DiscretionaryAcl.InsertAce(
        $descriptor.DiscretionaryAcl.Count,
        [System.Security.AccessControl.CommonAce]::new(
            [System.Security.AccessControl.AceFlags]::None,
            [System.Security.AccessControl.AceQualifier]::AccessAllowed,
            $readExecuteMask,
            $identifier,
            $false,
            $null
        )
    )
    $registeredTask.SetSecurityDescriptor($descriptor.GetSddlForm([System.Security.AccessControl.AccessControlSections]::All), 0)
    return "granted"
}

$root = (Resolve-Path -LiteralPath $ProjectRoot).Path
$runner = (Resolve-Path -LiteralPath (Join-Path $root "tools\windows\run_ai_trading_performance_retro_host.ps1")).Path
$profile = (Resolve-Path -LiteralPath $UserProfilePath).Path
$codexHomeResolved = (Resolve-Path -LiteralPath $CodexHome).Path
$codex = Resolve-Executable -Configured $CodexCommand -Fallback "codex.exe"
$docker = Resolve-Executable -Configured $DockerCommand -Fallback "docker.exe"
$powershell = Resolve-Executable -Configured $PowerShellCommand -Fallback "pwsh.exe"
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $identity.User.Value
$principal = if ($RunAsCurrentUser) {
    New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Highest
} else {
    New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
}
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10)

function New-RetroTask {
    param([string]$Kind, [object]$Trigger)
    $arguments = @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Quote-TaskArgument $runner),
        "-PeriodKind", $Kind,
        "-ProjectRoot", (Quote-TaskArgument $root),
        "-CodexCommand", (Quote-TaskArgument $codex),
        "-DockerCommand", (Quote-TaskArgument $docker),
        "-CodexHome", (Quote-TaskArgument $codexHomeResolved),
        "-UserProfilePath", (Quote-TaskArgument $profile),
        "-UserSid", (Quote-TaskArgument $sid)
    )
    $action = New-ScheduledTaskAction -Execute $powershell -Argument ($arguments -join " ") -WorkingDirectory $root
    return New-ScheduledTask -Action $action -Trigger $Trigger -Settings $settings -Principal $principal -Description "trad research-only AI $Kind performance retro; no automatic rule publication"
}

$weeklyTrigger = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Saturday -At "10:20"
$monthlyTrigger = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Saturday -At "11:30"
$weeklyTask = New-RetroTask -Kind "weekly" -Trigger $weeklyTrigger
$monthlyTask = New-RetroTask -Kind "monthly" -Trigger $monthlyTrigger

$weeklyAcl = "not_applied"
$monthlyAcl = "not_applied"
if ($PSCmdlet.ShouldProcess("$WeeklyTaskName,$MonthlyTaskName", "Register AI performance retro tasks")) {
    Register-ScheduledTask -TaskName $WeeklyTaskName -InputObject $weeklyTask -Force -ErrorAction Stop | Out-Null
    Register-ScheduledTask -TaskName $MonthlyTaskName -InputObject $monthlyTask -Force -ErrorAction Stop | Out-Null
    if (-not $RunAsCurrentUser) {
        $weeklyAcl = Grant-ScheduledTaskReadExecute -Name $WeeklyTaskName -Sid $sid
        $monthlyAcl = Grant-ScheduledTaskReadExecute -Name $MonthlyTaskName -Sid $sid
    }
}

[ordered]@{
    status = if ($WhatIfPreference) { "what_if" } else { "registered" }
    weekly_task = $WeeklyTaskName
    monthly_task = $MonthlyTaskName
    principal = if ($RunAsCurrentUser) { "current_user" } else { "SYSTEM" }
    observer_sid = $sid
    weekly_observer_acl = $weeklyAcl
    monthly_observer_acl = $monthlyAcl
    monthly_runtime_guard = "idempotent_previous_complete_month"
} | ConvertTo-Json -Compress
