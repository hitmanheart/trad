# 文件路径：tools/windows/register_ai_trading_decision_task.ps1
# 文件名：register_ai_trading_decision_task.ps1
# 文件职责：注册唯一 AI research shadow 主机任务，不注册或消费正式 scheduler request。

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$TaskName = "trad-ai-trading-decision-shadow",
    [string]$DockerBootstrapTaskName = "trad-ai-docker-desktop-bootstrap",
    [ValidateRange(5, 1440)][int]$IntervalMinutes = 20,
    [string]$CodexHome = $env:CODEX_HOME,
    [string]$UserProfilePath = $env:USERPROFILE,
    [string]$CodexCommand = "",
    [string]$DockerCommand = "",
    [string]$PowerShellCommand = "",
    [switch]$RunAsCurrentUser,
    # Internal guard used only by the one-time UAC self-elevation path.
    [switch]$Elevated
)

$ErrorActionPreference = "Stop"

function Resolve-Executable {
    param(
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$Configured,
        [Parameter(Mandatory = $true)][string]$Fallback
    )
    $candidate = if ($Configured) { $Configured } else { $Fallback }
    $commands = @(Get-Command $candidate -CommandType Application -All -ErrorAction Stop)
    foreach ($command in $commands) {
        $resolved = [System.IO.Path]::GetFullPath([string]$command.Source)
        if ([System.IO.Path]::IsPathRooted($resolved) -and (Test-Path -LiteralPath $resolved -PathType Leaf)) {
            return $resolved
        }
    }
    throw "scheduled_task_executable_invalid:$candidate"
}

function Test-IsAdministrator {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [System.Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-CurrentPowerShellExecutable {
    $path = (Get-Process -Id $PID -ErrorAction Stop).Path
    if (-not [string]::IsNullOrWhiteSpace($path) -and (Test-Path -LiteralPath $path -PathType Leaf)) {
        return [System.IO.Path]::GetFullPath($path)
    }
    $pwshPath = Join-Path $PSHOME "pwsh.exe"
    if (Test-Path -LiteralPath $pwshPath -PathType Leaf) {
        return [System.IO.Path]::GetFullPath($pwshPath)
    }
    $powershellPath = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
    if (Test-Path -LiteralPath $powershellPath -PathType Leaf) {
        return [System.IO.Path]::GetFullPath($powershellPath)
    }
    throw "scheduled_task_powershell_executable_missing"
}

function Start-ElevatedSelf {
    param([Parameter(Mandatory = $true)][System.Collections.IDictionary]$OriginalParameters)

    if ($WhatIfPreference -or $RunAsCurrentUser -or $Elevated -or (Test-IsAdministrator)) {
        return $false
    }

    $argumentList = @(
        "-NoLogo",
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", (Quote-TaskArgument -Value $PSCommandPath)
    )
    foreach ($entry in $OriginalParameters.GetEnumerator()) {
        if ($entry.Key -eq "Elevated") {
            continue
        }
        if ($entry.Value -is [System.Management.Automation.SwitchParameter]) {
            if ($entry.Value.IsPresent) {
                $argumentList += "-$($entry.Key)"
            }
            continue
        }
        if ($null -ne $entry.Value) {
            $argumentList += "-$($entry.Key)"
            $argumentList += Quote-TaskArgument -Value ([string]$entry.Value)
        }
    }
    $argumentList += "-Elevated"

    try {
        $child = Start-Process `
            -FilePath (Get-CurrentPowerShellExecutable) `
            -ArgumentList $argumentList `
            -Verb RunAs `
            -Wait `
            -PassThru `
            -ErrorAction Stop
    } catch {
        throw "scheduled_task_elevation_unavailable:$($_.Exception.Message)"
    }
    if ($child.ExitCode -ne 0) {
        throw "scheduled_task_registration_failed:$($child.ExitCode)"
    }
    return $true
}

function Get-CodexCliVersion {
    param([Parameter(Mandatory = $true)][string]$Executable)

    $version = (& $Executable --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($version)) {
        throw "codex_version_probe_failed"
    }
    return $version
}

function Assert-CodexExecCapabilities {
    param([Parameter(Mandatory = $true)][string]$Executable)

    $globalHelpText = (& $Executable --help 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($globalHelpText)) {
        throw "codex_global_help_probe_failed"
    }
    if (-not $globalHelpText.Contains("--search")) {
        throw "codex_cli_capability_missing:--search"
    }
    $helpText = (& $Executable exec --help 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($helpText)) {
        throw "codex_exec_help_probe_failed"
    }
    $required = @(
        "-C", "--model", "--config", "--json", "--disable", "--enable", "--output-schema",
        "--ephemeral", "--sandbox", "--ignore-rules", "--skip-git-repo-check",
        "--output-last-message"
    )
    $missing = @($required | Where-Object { -not $helpText.Contains($_) })
    if ($missing.Count -gt 0) {
        throw "codex_cli_capability_missing:$($missing -join ',')"
    }
}

function Quote-TaskArgument {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ($Value.Contains('"')) {
        throw "scheduled_task_argument_contains_quote"
    }
    return '"' + $Value + '"'
}

if (Start-ElevatedSelf -OriginalParameters $PSBoundParameters) {
    exit 0
}

function Grant-ScheduledTaskReadExecute {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Sid
    )

    $service = New-Object -ComObject "Schedule.Service"
    $service.Connect()
    $registeredTask = $service.GetFolder("\").GetTask("\$Name")
    $securityDescriptor = [System.Security.AccessControl.RawSecurityDescriptor]::new(
        $registeredTask.GetSecurityDescriptor(7)
    )
    $securityIdentifier = [System.Security.Principal.SecurityIdentifier]::new($Sid)
    $readExecuteMask = 0x1200A9
    foreach ($existingAce in $securityDescriptor.DiscretionaryAcl) {
        if (
            $existingAce -is [System.Security.AccessControl.CommonAce] -and
            $existingAce.AceQualifier -eq [System.Security.AccessControl.AceQualifier]::AccessAllowed -and
            $existingAce.SecurityIdentifier -eq $securityIdentifier -and
            ($existingAce.AccessMask -band $readExecuteMask) -eq $readExecuteMask
        ) {
            return "already_present"
        }
    }
    $ace = [System.Security.AccessControl.CommonAce]::new(
        [System.Security.AccessControl.AceFlags]::None,
        [System.Security.AccessControl.AceQualifier]::AccessAllowed,
        $readExecuteMask,
        $securityIdentifier,
        $false,
        $null
    )
    $securityDescriptor.DiscretionaryAcl.InsertAce(
        $securityDescriptor.DiscretionaryAcl.Count,
        $ace
    )
    $registeredTask.SetSecurityDescriptor(
        $securityDescriptor.GetSddlForm(
            [System.Security.AccessControl.AccessControlSections]::All
        ),
        0
    )
    return "granted"
}

$resolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$runnerPath = (Resolve-Path -LiteralPath (
    Join-Path $resolvedProjectRoot "tools\windows\run_ai_trading_decision_host.ps1"
)).Path
$dockerBootstrapRunnerPath = (Resolve-Path -LiteralPath (
    Join-Path $resolvedProjectRoot "tools\windows\run_ai_trading_docker_bootstrap_host.ps1"
)).Path
$policyPath = Join-Path $resolvedProjectRoot "config\ai_trading_decision_policy.json"
if (-not (Test-Path -LiteralPath $policyPath -PathType Leaf)) {
    throw "ai_trading_decision_policy_missing:$policyPath"
}
$policy = Get-Content -Raw -LiteralPath $policyPath | ConvertFrom-Json
$testedCliVersion = [string]$policy.tested_cli_version
if ([string]::IsNullOrWhiteSpace($testedCliVersion)) {
    throw "ai_trading_decision_tested_cli_version_missing"
}

$resolvedUserProfile = (Resolve-Path -LiteralPath $UserProfilePath).Path
$resolvedCodexHome = (Resolve-Path -LiteralPath $CodexHome).Path
$resolvedCodexCommand = Resolve-Executable -Configured $CodexCommand -Fallback "codex.cmd"
$resolvedDockerCommand = Resolve-Executable -Configured $DockerCommand -Fallback "docker.exe"
$resolvedPowerShell = Resolve-Executable -Configured $PowerShellCommand -Fallback "pwsh.exe"
$resolvedCodexVersion = Get-CodexCliVersion -Executable $resolvedCodexCommand
Assert-CodexExecCapabilities -Executable $resolvedCodexCommand
$currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$currentPrincipal = [System.Security.Principal.WindowsPrincipal]::new($currentIdentity)
if (-not $WhatIfPreference -and -not $RunAsCurrentUser -and -not $currentPrincipal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "scheduled_task_admin_required:self_elevation_did_not_complete"
}
$resolvedUserSid = $currentIdentity.User.Value

$argumentParts = @(
    "-NoLogo",
    "-NoProfile",
    "-NonInteractive",
    "-ExecutionPolicy", "Bypass",
    "-File", (Quote-TaskArgument -Value $runnerPath),
    "-ProjectRoot", (Quote-TaskArgument -Value $resolvedProjectRoot),
    "-CodexCommand", (Quote-TaskArgument -Value $resolvedCodexCommand),
    "-DockerCommand", (Quote-TaskArgument -Value $resolvedDockerCommand),
    "-CodexHome", (Quote-TaskArgument -Value $resolvedCodexHome),
    "-UserSid", (Quote-TaskArgument -Value $resolvedUserSid)
)
$argumentParts += @("-UserProfilePath", (Quote-TaskArgument -Value $resolvedUserProfile))
$action = New-ScheduledTaskAction `
    -Execute $resolvedPowerShell `
    -Argument ($argumentParts -join " ") `
    -WorkingDirectory $resolvedProjectRoot
# Task Scheduler otherwise exports StopAtDurationEnd=true without a
# duration, which can leave the one-time trigger stuck after its first run.
# Anchor polling to fixed premarket times instead of registration time.  The
# ScheduledTasks module does not support repetition on a daily trigger, so
# create deterministic daily triggers from 06:30 through 09:05 (20 minutes by
# default, plus explicit 09:00 and 09:05 recovery polls), followed by the
# policy-deadline poll and a 5-minute finalizer poll. A registration during the
# afternoon therefore cannot postpone the next morning's first attempt until
# that afternoon; the runner still enforces the policy deadline at 09:10.
$firstPremarket = [DateTime]::Today.AddHours(6).AddMinutes(30)
$premarketTriggers = [System.Collections.Generic.List[object]]::new()
for ($offset = 0; $offset -le 150; $offset += $IntervalMinutes) {
    $premarketTriggers.Add(
        (New-ScheduledTaskTrigger -Daily -At $firstPremarket.AddMinutes($offset))
    )
}
if ($IntervalMinutes -gt 150 -or (150 % $IntervalMinutes) -ne 0) {
    $premarketTriggers.Add(
        (New-ScheduledTaskTrigger -Daily -At $firstPremarket.AddMinutes(150))
    )
}
if ($IntervalMinutes -gt 155 -or (155 % $IntervalMinutes) -ne 0) {
    $premarketTriggers.Add(
        (New-ScheduledTaskTrigger -Daily -At $firstPremarket.AddMinutes(155))
    )
}
# Poll once at the policy deadline and once after an in-flight runner has
# had time to finish. IgnoreNew can drop the first poll; neither poll may
# extend the model/evidence window enforced by the runner and Docker ensure.
$deadlineTime = [DateTime]::ParseExact(
    [string]$policy.premarket_deadline,
    "HH:mm",
    [Globalization.CultureInfo]::InvariantCulture
)
$deadlinePoll = [DateTime]::Today.Add($deadlineTime.TimeOfDay)
foreach ($terminalPoll in @($deadlinePoll, $deadlinePoll.AddMinutes(5))) {
    $premarketTriggers.Add((New-ScheduledTaskTrigger -Daily -At $terminalPoll))
}
$trigger = @($premarketTriggers)
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -WakeToRun `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 45) `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 5)
$principal = if ($RunAsCurrentUser) {
    New-ScheduledTaskPrincipal -UserId $currentIdentity.Name -LogonType Interactive -RunLevel Highest
} else {
    New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
}
$task = New-ScheduledTask `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "trad research-only AI decision shadow; no formal scheduler request access"

$dockerBootstrapArguments = @(
    "-NoLogo",
    "-NoProfile",
    "-NonInteractive",
    "-ExecutionPolicy", "Bypass",
    "-File", (Quote-TaskArgument -Value $dockerBootstrapRunnerPath),
    "-ProjectRoot", (Quote-TaskArgument -Value $resolvedProjectRoot),
    "-DockerCommand", (Quote-TaskArgument -Value $resolvedDockerCommand),
    "-UserProfilePath", (Quote-TaskArgument -Value $resolvedUserProfile)
)
$dockerBootstrapAction = New-ScheduledTaskAction `
    -Execute $resolvedPowerShell `
    -Argument ($dockerBootstrapArguments -join " ") `
    -WorkingDirectory $resolvedProjectRoot
$dockerBootstrapTrigger = New-ScheduledTaskTrigger -AtStartup
$dockerBootstrapSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 2)
$dockerBootstrapPrincipal = New-ScheduledTaskPrincipal `
    -UserId $currentIdentity.Name `
    -LogonType S4U `
    -RunLevel Limited
$dockerBootstrapTask = New-ScheduledTask `
    -Action $dockerBootstrapAction `
    -Trigger $dockerBootstrapTrigger `
    -Settings $dockerBootstrapSettings `
    -Principal $dockerBootstrapPrincipal `
    -Description "start Docker Desktop without interactive logon for trad scheduled workloads"

$observerAcl = "not_applied"
$dockerBootstrapObserverAcl = "not_applied"
if ($PSCmdlet.ShouldProcess($TaskName, "Register research-only AI trading decision task")) {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -InputObject $task `
        -Force `
        -ErrorAction Stop | Out-Null
    if (-not $RunAsCurrentUser) {
        $observerAcl = Grant-ScheduledTaskReadExecute `
            -Name $TaskName `
            -Sid $resolvedUserSid
    }
    Register-ScheduledTask `
        -TaskName $DockerBootstrapTaskName `
        -InputObject $dockerBootstrapTask `
        -Force `
        -ErrorAction Stop | Out-Null
    $dockerBootstrapObserverAcl = Grant-ScheduledTaskReadExecute `
        -Name $DockerBootstrapTaskName `
        -Sid $resolvedUserSid
}

[ordered]@{
    status = if ($WhatIfPreference) { "what_if" } else { "registered" }
    task_name = $TaskName
    docker_bootstrap_task_name = $DockerBootstrapTaskName
    interval_minutes = $IntervalMinutes
    principal = if ($RunAsCurrentUser) { "current_user" } else { "SYSTEM" }
    observer_sid = $resolvedUserSid
    observer_acl = $observerAcl
    docker_bootstrap_principal = "current_user_s4u"
    docker_bootstrap_observer_acl = $dockerBootstrapObserverAcl
    project_root = $resolvedProjectRoot
    runner_path = $runnerPath
    codex_command = $resolvedCodexCommand
    codex_version = $resolvedCodexVersion
    docker_command = $resolvedDockerCommand
    codex_home = $resolvedCodexHome
} | ConvertTo-Json -Compress
