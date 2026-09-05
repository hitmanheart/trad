# 文件路径：tools/windows/register_ai_data_health_tasks.ps1
# 文件名：register_ai_data_health_tasks.ps1
# 文件职责：注册每日 21:00 与周六 03:00 的 AI 数据健康检查 SYSTEM 任务。

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$DailyTaskName = "trad-ai-data-health-daily",
    [string]$WeeklyTaskName = "trad-ai-data-health-weekly",
    [string]$DockerCommand = "docker.exe",
    [string]$PowerShellCommand = "pwsh.exe",
    [switch]$RunAsCurrentUser
)

$ErrorActionPreference = "Stop"

function Resolve-Executable {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ([System.IO.Path]::IsPathRooted($Value)) {
        if (-not (Test-Path -LiteralPath $Value -PathType Leaf)) { throw "data_health_executable_missing:$Value" }
        return [System.IO.Path]::GetFullPath($Value)
    }
    $command = Get-Command $Value -CommandType Application -ErrorAction Stop
    return [System.IO.Path]::GetFullPath($command.Source)
}

function Quote-TaskArgument {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ($Value.Contains('"')) { throw "data_health_task_argument_contains_quote" }
    return '"' + $Value + '"'
}

function Grant-ScheduledTaskReadExecute {
    param([Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$Sid)
    $service = New-Object -ComObject "Schedule.Service"
    $service.Connect()
    $task = $service.GetFolder("\").GetTask("\$Name")
    $descriptor = [System.Security.AccessControl.RawSecurityDescriptor]::new($task.GetSecurityDescriptor(7))
    $identifier = [System.Security.Principal.SecurityIdentifier]::new($Sid)
    $mask = 0x1200A9
    foreach ($ace in $descriptor.DiscretionaryAcl) {
        if ($ace -is [System.Security.AccessControl.CommonAce] -and $ace.SecurityIdentifier -eq $identifier -and ($ace.AccessMask -band $mask) -eq $mask) {
            return "already_present"
        }
    }
    $descriptor.DiscretionaryAcl.InsertAce(
        $descriptor.DiscretionaryAcl.Count,
        [System.Security.AccessControl.CommonAce]::new(
            [System.Security.AccessControl.AceFlags]::None,
            [System.Security.AccessControl.AceQualifier]::AccessAllowed,
            $mask,
            $identifier,
            $false,
            $null
        )
    )
    $task.SetSecurityDescriptor($descriptor.GetSddlForm([System.Security.AccessControl.AccessControlSections]::All), 0)
    return "granted"
}

$root = (Resolve-Path -LiteralPath $ProjectRoot).Path
$runner = (Resolve-Path -LiteralPath (Join-Path $root "tools\windows\run_ai_data_health_host.ps1")).Path
$docker = Resolve-Executable -Value $DockerCommand
$powershell = Resolve-Executable -Value $PowerShellCommand
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $identity.User.Value
$principal = if ($RunAsCurrentUser) {
    New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Highest
} else {
    New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
}
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 5)

function New-HealthTask {
    param([Parameter(Mandatory = $true)][string]$Mode, [Parameter(Mandatory = $true)][object]$Trigger)
    $arguments = @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Quote-TaskArgument $runner),
        "-Mode", $Mode,
        "-ProjectRoot", (Quote-TaskArgument $root),
        "-DockerCommand", (Quote-TaskArgument $docker)
    )
    $action = New-ScheduledTaskAction -Execute $powershell -Argument ($arguments -join " ") -WorkingDirectory $root
    New-ScheduledTask -Action $action -Trigger $Trigger -Settings $settings -Principal $principal -Description "trad AI data health audit and bounded repair ($Mode); reuse unified downloader"
}

$daily = New-HealthTask -Mode "daily" -Trigger (New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "21:00")
$weekly = New-HealthTask -Mode "weekly" -Trigger (New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Saturday -At "03:00")
$dailyAcl = "not_applied"
$weeklyAcl = "not_applied"
if ($PSCmdlet.ShouldProcess("$DailyTaskName,$WeeklyTaskName", "Register AI data health tasks")) {
    Register-ScheduledTask -TaskName $DailyTaskName -InputObject $daily -Force -ErrorAction Stop | Out-Null
    Register-ScheduledTask -TaskName $WeeklyTaskName -InputObject $weekly -Force -ErrorAction Stop | Out-Null
    if (-not $RunAsCurrentUser) {
        $dailyAcl = Grant-ScheduledTaskReadExecute -Name $DailyTaskName -Sid $sid
        $weeklyAcl = Grant-ScheduledTaskReadExecute -Name $WeeklyTaskName -Sid $sid
    }
}

[ordered]@{
    status = if ($WhatIfPreference) { "what_if" } else { "registered" }
    daily_task = $DailyTaskName
    weekly_task = $WeeklyTaskName
    daily_schedule = "weekdays 21:00"
    weekly_schedule = "Saturday 03:00"
    principal = if ($RunAsCurrentUser) { "current_user" } else { "SYSTEM" }
    observer_sid = $sid
    daily_observer_acl = $dailyAcl
    weekly_observer_acl = $weeklyAcl
    runner = $runner
} | ConvertTo-Json -Compress
