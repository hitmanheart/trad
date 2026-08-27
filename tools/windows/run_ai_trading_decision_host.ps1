# 文件路径：tools/windows/run_ai_trading_decision_host.ps1
# 文件名：run_ai_trading_decision_host.ps1
# 文件职责：只消费 AI research outbox，调用 Codex CLI，并原子写不可信 inbox/runner receipt。

[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$ResearchRoot = "runtime_data\research\ai_trading_decision",
    [string]$PolicyPath = "config\ai_trading_decision_policy.json",
    [string]$RequestId = "",
    [string]$CodexCommand = "codex",
    [string]$DockerCommand = "docker",
    [string]$CodexHome = "",
    [string]$UserProfilePath = "",
    [string]$AllProxy = $env:ALL_PROXY,
    [switch]$SkipDockerFinalize
)

$ErrorActionPreference = "Stop"

if ($UserProfilePath) {
    $resolvedUserProfile = [System.IO.Path]::GetFullPath($UserProfilePath)
    if (-not (Test-Path -LiteralPath $resolvedUserProfile -PathType Container)) {
        throw "user_profile_missing:$resolvedUserProfile"
    }
    $env:USERPROFILE = $resolvedUserProfile
}
if ($CodexHome) {
    $resolvedCodexHome = [System.IO.Path]::GetFullPath($CodexHome)
    if (-not (Test-Path -LiteralPath $resolvedCodexHome -PathType Container)) {
        throw "codex_home_missing:$resolvedCodexHome"
    }
    $env:CODEX_HOME = $resolvedCodexHome
}

function Write-JsonAtomic {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    $directory = Split-Path -Parent $Path
    [System.IO.Directory]::CreateDirectory($directory) | Out-Null
    $temporaryPath = "$Path.$([Guid]::NewGuid().ToString('N')).tmp"
    $json = $Value | ConvertTo-Json -Depth 100
    [System.IO.File]::WriteAllText($temporaryPath, $json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
    [System.IO.File]::Move($temporaryPath, $Path, $true)
}

function Get-Sha256 {
    param([Parameter(Mandatory = $true)][string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Resolve-AllProxy {
    param([AllowEmptyString()][string]$Value)
    if ([string]::IsNullOrWhiteSpace($Value)) {
        return ""
    }
    $candidate = $Value.Trim()
    $uri = $null
    if (-not [Uri]::TryCreate($candidate, [UriKind]::Absolute, [ref]$uri)) {
        throw "all_proxy_invalid_absolute_uri"
    }
    if ([string]$uri.Scheme -notin @("http", "https", "socks5", "socks5h")) {
        throw "all_proxy_scheme_invalid"
    }
    if (-not [string]::IsNullOrEmpty($uri.UserInfo)) {
        throw "all_proxy_userinfo_forbidden"
    }
    if ([string]::IsNullOrWhiteSpace($uri.Host)) {
        throw "all_proxy_host_missing"
    }
    return $candidate
}

function Resolve-CodexFailureReason {
    param(
        [Parameter(Mandatory = $true)][string]$DefaultReason,
        [AllowEmptyString()][string]$Stdout,
        [AllowEmptyString()][string]$Stderr
    )
    $diagnosticText = ($Stdout + "`n" + $Stderr).ToLowerInvariant()
    if ($diagnosticText -match "\b401\b|unauthorized|access token|sign in again|authentication failed|logged out") {
        return "authentication_failed"
    }
    if ($diagnosticText -match "\b429\b|rate[_ -]?limit|too many requests|usage limit|quota exceeded") {
        return "rate_limited"
    }
    if ($diagnosticText -match "\b(451|500|502|503|504)\b|service unavailable|temporarily unavailable|overloaded|no_biscuit_no_service") {
        return "service_unavailable"
    }
    if ($diagnosticText -match "request timed out|error sending request|failed to connect|connection timed out|tls handshake|stream disconnected|network is unreachable|connection refused|\bdns\b|name resolution|fallback from websockets") {
        return "network_unavailable"
    }
    return $DefaultReason
}

function Resolve-ProjectFile {
    param([Parameter(Mandatory = $true)][string]$RelativePath)
    $candidate = [System.IO.Path]::GetFullPath((Join-Path $script:ResolvedProjectRoot $RelativePath))
    $projectPrefix = $script:ResolvedProjectRoot.TrimEnd('\') + '\'
    if (-not $candidate.StartsWith($projectPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "bundle_file_outside_project:$RelativePath"
    }
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        throw "bundle_file_missing:$RelativePath"
    }
    return $candidate
}

function Add-VerifiedWorkspaceFile {
    param(
        [Parameter(Mandatory = $true)][string]$SourcePath,
        [Parameter(Mandatory = $true)][string]$ExpectedSha256,
        [Parameter(Mandatory = $true)][string]$RelativePath
    )
    $sourceSha256 = Get-Sha256 -Path $SourcePath
    if ($sourceSha256 -ne $ExpectedSha256) {
        throw "bundle_file_sha256_mismatch:$RelativePath"
    }
    $targetPath = Join-Path $script:WorkspaceRoot $RelativePath
    [System.IO.Directory]::CreateDirectory((Split-Path -Parent $targetPath)) | Out-Null
    if (Test-Path -LiteralPath $targetPath -PathType Leaf) {
        if ((Get-Sha256 -Path $targetPath) -ne $ExpectedSha256) {
            throw "runner_workspace_content_conflict:$RelativePath"
        }
    } else {
        Copy-Item -LiteralPath $SourcePath -Destination $targetPath
    }
    $script:ExpectedWorkspaceFiles.Add($RelativePath.Replace('\', '/'))
    return $targetPath
}

function New-Receipt {
    param(
        [string]$Status,
        [int]$Attempt,
        [string]$StartedAt,
        [string]$FinishedAt,
        [object]$ExitCode,
        [string]$FailureReason,
        [string]$CliVersion,
        [object[]]$AttemptHistory
    )
    return [ordered]@{
        schema_version = "ai_trading_decision_runner_receipt_v1"
        request_id = $script:SelectedRequestId
        status = $Status
        attempt = $Attempt
        started_at = $StartedAt
        finished_at = $FinishedAt
        exit_code = $ExitCode
        failure_reason = $FailureReason
        outbox_sha256 = [string]$script:Outbox.outbox_sha256
        outbox_file_sha256 = Get-Sha256 -Path $script:OutboxPath
        response_file_sha256 = if (Test-Path -LiteralPath $script:ResponsePath -PathType Leaf) {
            Get-Sha256 -Path $script:ResponsePath
        } else {
            ""
        }
        cli_version = $CliVersion
        provider = "not_exposed_by_cli"
        model = [string]$script:Policy.model
        reasoning_effort = [string]$script:Policy.reasoning_effort
        sandbox = "read-only"
        required_flags = @(
            "--output-schema", "--ephemeral", "--sandbox", "read-only",
            "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check"
        )
        workspace_mode = "minimal_request_bundle_v1"
        attempt_history = $AttemptHistory
    }
}

function Convert-ToContainerProjectPath {
    param([Parameter(Mandatory = $true)][string]$HostPath)
    $candidate = if ([System.IO.Path]::IsPathRooted($HostPath)) {
        [System.IO.Path]::GetFullPath($HostPath)
    } else {
        [System.IO.Path]::GetFullPath((Join-Path $script:ResolvedProjectRoot $HostPath))
    }
    $projectPrefix = $script:ResolvedProjectRoot.TrimEnd('\') + '\'
    if (-not $candidate.StartsWith($projectPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "docker_finalize_path_outside_project:$candidate"
    }
    $relative = [System.IO.Path]::GetRelativePath($script:ResolvedProjectRoot, $candidate)
    return "/app/" + $relative.Replace('\', '/')
}

function Invoke-DockerFinalize {
    if ($SkipDockerFinalize) {
        return '{"status":"skipped","reason":"explicit_skip_docker_finalize"}'
    }
    $containerPolicyPath = Convert-ToContainerProjectPath -HostPath $PolicyPath
    $containerResearchRoot = Convert-ToContainerProjectPath -HostPath $ResearchRoot
    $processInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $processInfo.FileName = $DockerCommand
    $processInfo.WorkingDirectory = $script:ResolvedProjectRoot
    $processInfo.UseShellExecute = $false
    $processInfo.RedirectStandardOutput = $true
    $processInfo.RedirectStandardError = $true
    foreach ($argument in @(
        "compose", "exec", "-T", "app",
        "python", "tools/run_ai_trading_decision_shadow.py",
        "--project-root", "/app",
        "--policy-path", $containerPolicyPath,
        "--research-root", $containerResearchRoot,
        "finalize", "--request-id", $script:SelectedRequestId
    )) {
        $processInfo.ArgumentList.Add($argument)
    }
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $processInfo
    $null = $process.Start()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit(600000)) {
        $process.Kill($true)
        $process.WaitForExit()
        throw "docker_finalize_timeout"
    }
    $stdout = $stdoutTask.GetAwaiter().GetResult().Trim()
    $stderr = $stderrTask.GetAwaiter().GetResult().Trim()
    if ($process.ExitCode -ne 0) {
        throw "docker_finalize_failed:$($process.ExitCode):$stderr"
    }
    if (-not $stdout) {
        throw "docker_finalize_output_missing"
    }
    return $stdout
}

$script:ResolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$script:ResolvedAllProxy = Resolve-AllProxy -Value $AllProxy
$resolvedProjectRoot = $script:ResolvedProjectRoot
$resolvedPolicyPath = (Resolve-Path -LiteralPath (Join-Path $resolvedProjectRoot $PolicyPath)).Path
$resolvedResearchRoot = if ([System.IO.Path]::IsPathRooted($ResearchRoot)) {
    [System.IO.Path]::GetFullPath($ResearchRoot)
} else {
    [System.IO.Path]::GetFullPath((Join-Path $resolvedProjectRoot $ResearchRoot))
}
$projectPrefix = $resolvedProjectRoot.TrimEnd('\') + '\'
$defaultResearchRoot = [System.IO.Path]::GetFullPath(
    (Join-Path $resolvedProjectRoot "runtime_data\research\ai_trading_decision")
)
$testResearchPrefix = [System.IO.Path]::GetFullPath(
    (Join-Path $resolvedProjectRoot "runtime_data\test")
).TrimEnd('\') + '\'
if (
    $resolvedResearchRoot.StartsWith($projectPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and
    $resolvedResearchRoot -ne $defaultResearchRoot -and
    -not $resolvedResearchRoot.StartsWith(
        $testResearchPrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )
) {
    throw "ai_research_root_not_isolated:$resolvedResearchRoot"
}
$script:Policy = Get-Content -Raw -LiteralPath $resolvedPolicyPath | ConvertFrom-Json
if ($script:Policy.enabled -ne $true) {
    Write-Output '{"status":"idle","reason":"ai_trading_decision_disabled"}'
    exit 0
}
if ([string]$script:Policy.transport -ne "codex_cli") {
    throw "ai_trading_decision_transport_invalid"
}

$outboxDirectory = Join-Path $resolvedResearchRoot "outbox"
if ($RequestId) {
    $script:OutboxPath = Join-Path $outboxDirectory "$RequestId.json"
    if (-not (Test-Path -LiteralPath $script:OutboxPath -PathType Leaf)) {
        throw "requested_outbox_missing:$RequestId"
    }
} else {
    $candidate = Get-ChildItem -LiteralPath $outboxDirectory -Filter "atd_*.json" -File |
        Sort-Object LastWriteTimeUtc, Name |
        Where-Object {
            $candidateRequestId = $_.BaseName
            $candidateReceipt = Join-Path $resolvedResearchRoot "inbox\$candidateRequestId\runner_receipt.json"
            return -not (Test-Path -LiteralPath $candidateReceipt -PathType Leaf)
        } |
        Select-Object -First 1
    if ($null -eq $candidate) {
        Write-Output '{"status":"idle","reason":"no_pending_ai_trading_decision_outbox"}'
        exit 0
    }
    $script:OutboxPath = $candidate.FullName
}

$script:Outbox = Get-Content -Raw -LiteralPath $script:OutboxPath | ConvertFrom-Json
$script:SelectedRequestId = [string]$script:Outbox.request_id
if ($script:SelectedRequestId -notmatch '^atd_[0-9a-f]{32}$') {
    throw "outbox_request_id_invalid"
}
if ($RequestId -and $script:SelectedRequestId -ne $RequestId) {
    throw "outbox_request_id_mismatch"
}

$mutexName = "Global\trad_ai_$($script:SelectedRequestId)"
$mutex = [System.Threading.Mutex]::new($false, $mutexName)
if (-not $mutex.WaitOne(0)) {
    Write-Output "{`"status`":`"busy`",`"request_id`":`"$script:SelectedRequestId`"}"
    exit 3
}

try {
    $inboxDirectory = Join-Path $resolvedResearchRoot "inbox\$script:SelectedRequestId"
    [System.IO.Directory]::CreateDirectory($inboxDirectory) | Out-Null
    $receiptPath = Join-Path $inboxDirectory "runner_receipt.json"
    $responsePath = Join-Path $inboxDirectory "response.raw.json"
    $script:ResponsePath = $responsePath
    if (Test-Path -LiteralPath $receiptPath -PathType Leaf) {
        Write-Output "{`"status`":`"already_processed`",`"request_id`":`"$script:SelectedRequestId`"}"
        Write-Output (Invoke-DockerFinalize)
        exit 0
    }

    $script:WorkspaceRoot = Join-Path $inboxDirectory "runner_workspace"
    [System.IO.Directory]::CreateDirectory($script:WorkspaceRoot) | Out-Null
    $script:ExpectedWorkspaceFiles = [System.Collections.Generic.List[string]]::new()
    $workspaceOutboxPath = Add-VerifiedWorkspaceFile `
        -SourcePath $script:OutboxPath `
        -ExpectedSha256 (Get-Sha256 -Path $script:OutboxPath) `
        -RelativePath "outbox.json"

    $skillBundle = $script:Outbox.bundle.skill
    $skillSource = Resolve-ProjectFile -RelativePath ([string]$skillBundle.path)
    $null = Add-VerifiedWorkspaceFile `
        -SourcePath $skillSource `
        -ExpectedSha256 ([string]$skillBundle.sha256) `
        -RelativePath ([string]$skillBundle.path)
    foreach ($reference in @($script:Outbox.bundle.references)) {
        $referenceSource = Resolve-ProjectFile -RelativePath ([string]$reference.path)
        $null = Add-VerifiedWorkspaceFile `
            -SourcePath $referenceSource `
            -ExpectedSha256 ([string]$reference.sha256) `
            -RelativePath ([string]$reference.path)
    }
    $schemaBundle = $script:Outbox.bundle.output_schema
    $schemaSource = Resolve-ProjectFile -RelativePath ([string]$schemaBundle.path)
    $outputSchemaPath = Add-VerifiedWorkspaceFile `
        -SourcePath $schemaSource `
        -ExpectedSha256 ([string]$schemaBundle.sha256) `
        -RelativePath ([string]$schemaBundle.path)
    $actualWorkspaceFiles = @(
        Get-ChildItem -LiteralPath $script:WorkspaceRoot -Recurse -File | ForEach-Object {
            [System.IO.Path]::GetRelativePath($script:WorkspaceRoot, $_.FullName).Replace('\', '/')
        }
    ) | Sort-Object
    $expectedWorkspaceFiles = @($script:ExpectedWorkspaceFiles) | Sort-Object
    if ((Compare-Object $actualWorkspaceFiles $expectedWorkspaceFiles).Count -ne 0) {
        throw "runner_workspace_file_set_invalid"
    }

    $cliVersion = (& $CodexCommand --version 2>&1 | Out-String).Trim()
    if ($cliVersion -ne [string]$script:Policy.expected_cli_version) {
        $now = [DateTimeOffset]::UtcNow.ToString("o")
        $receipt = New-Receipt -Status "failed" -Attempt 0 -StartedAt $now -FinishedAt $now -ExitCode $null -FailureReason "cli_version_mismatch" -CliVersion $cliVersion -AttemptHistory @()
        Write-JsonAtomic -Path $receiptPath -Value $receipt
        Write-Output ($receipt | ConvertTo-Json -Depth 100 -Compress)
        Write-Output (Invoke-DockerFinalize)
        exit 0
    }

    $prompt = @"
Use `$trading-decision for the research-only compact request in:
$workspaceOutboxPath

The working directory contains only that frozen outbox, its declared skill/references, and output schema. The compact_request.model_input is the complete fact boundary. Return only one trading_decision_v1 JSON object and echo compact_request.ai_input_fingerprint exactly. Do not read outside the working directory, browse, edit files, or produce prose.
"@
    $attemptHistory = [System.Collections.Generic.List[object]]::new()
    $finalStatus = "failed"
    $finalExitCode = $null
    $finalFailure = "attempts_exhausted"
    $firstStartedAt = ""
    $lastFinishedAt = ""
    $maxAttempts = [int]$script:Policy.max_attempts
    $timeoutMilliseconds = [int]$script:Policy.timeout_seconds * 1000

    for ($attempt = 1; $attempt -le $maxAttempts; $attempt++) {
        $startedAt = [DateTimeOffset]::UtcNow.ToString("o")
        if (-not $firstStartedAt) {
            $firstStartedAt = $startedAt
        }
        $temporaryResponse = "$responsePath.attempt-$attempt.tmp"
        $processInfo = [System.Diagnostics.ProcessStartInfo]::new()
        $processInfo.FileName = $CodexCommand
        $processInfo.UseShellExecute = $false
        $processInfo.RedirectStandardInput = $true
        $processInfo.RedirectStandardOutput = $true
        $processInfo.RedirectStandardError = $true
        if ($script:ResolvedAllProxy) {
            $processInfo.Environment["ALL_PROXY"] = $script:ResolvedAllProxy
        }
        foreach ($argument in @(
            "exec", "-C", $script:WorkspaceRoot,
            "--model", [string]$script:Policy.model,
            "--config", "model_reasoning_effort=`"$([string]$script:Policy.reasoning_effort)`"",
            "--output-schema", $outputSchemaPath,
            "--ephemeral",
            "--sandbox", "read-only",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--output-last-message", $temporaryResponse,
            $prompt
        )) {
            $processInfo.ArgumentList.Add($argument)
        }
        $process = [System.Diagnostics.Process]::new()
        $process.StartInfo = $processInfo
        $null = $process.Start()
        $process.StandardInput.Close()
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $completed = $process.WaitForExit($timeoutMilliseconds)
        $failure = ""
        if (-not $completed) {
            $process.Kill($true)
            $process.WaitForExit()
            $failure = "timeout"
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult()
        $stderr = $stderrTask.GetAwaiter().GetResult()
        $exitCode = if ($completed) { $process.ExitCode } else { $null }
        $finishedAt = [DateTimeOffset]::UtcNow.ToString("o")
        $lastFinishedAt = $finishedAt
        if (-not $failure -and $exitCode -ne 0) {
            $failure = "codex_exit_nonzero"
        }
        if (-not $failure -and -not (Test-Path -LiteralPath $temporaryResponse -PathType Leaf)) {
            $failure = "response_missing"
        }
        if (Test-Path -LiteralPath $temporaryResponse -PathType Leaf) {
            [System.IO.File]::Move($temporaryResponse, $responsePath, $true)
        }
        if ($failure) {
            $failure = Resolve-CodexFailureReason `
                -DefaultReason $failure `
                -Stdout $stdout `
                -Stderr $stderr
        }
        $attemptHistory.Add([ordered]@{
            attempt = $attempt
            started_at = $startedAt
            finished_at = $finishedAt
            exit_code = $exitCode
            failure_reason = $failure
            stdout_sha256 = if ($stdout) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($stdout))).ToLowerInvariant() } else { "" }
            stderr_sha256 = if ($stderr) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($stderr))).ToLowerInvariant() } else { "" }
        })
        $finalExitCode = $exitCode
        $finalFailure = $failure
        if (-not $failure) {
            $finalStatus = "success"
            break
        }
    }

    $receipt = New-Receipt -Status $finalStatus -Attempt $attemptHistory.Count -StartedAt $firstStartedAt -FinishedAt $lastFinishedAt -ExitCode $finalExitCode -FailureReason $finalFailure -CliVersion $cliVersion -AttemptHistory $attemptHistory.ToArray()
    Write-JsonAtomic -Path $receiptPath -Value $receipt
    Write-Output ($receipt | ConvertTo-Json -Depth 100 -Compress)
    Write-Output (Invoke-DockerFinalize)
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
