"""
文件路径：tests/unit/test_ai_trading_decision_windows_scripts.py
文件名：test_ai_trading_decision_windows_scripts.py
文件职责：验证 AI research shadow Windows runner 与注册入口的隔离和无人值守契约。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


_ACCOUNT_IDENTITY_PROBE = r'''
param([string]$SourcePath, [string]$ProjectRoot, [string]$ResearchRoot, [string]$OutboxPath)
$ErrorActionPreference = "Stop"
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($SourcePath, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw "source_parse_failed" }
$names = @("Get-Sha256Hex", "Get-FileSha256Local", "Get-Sha256", "Assert-CurrentOutboxAccountIdentity")
$functions = $ast.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in $names
}, $false)
if ($functions.Count -ne $names.Count) { throw "probe_function_set_invalid" }
foreach ($function in $functions) { . ([scriptblock]::Create($function.Extent.Text)) }
$outbox = Get-Content -Raw -LiteralPath $OutboxPath -Encoding UTF8 | ConvertFrom-Json
$results = @(1..2 | ForEach-Object {
    try {
        Assert-CurrentOutboxAccountIdentity -Outbox $outbox -ProjectRoot $ProjectRoot -ResearchRoot $ResearchRoot
        "accepted"
    } catch { [string]$_.Exception.Message }
})
if ($results.Count -ne 2 -or $results[0] -cne $results[1]) { throw "repeat_outcome_changed" }
Write-Output $results[0]
'''


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("normal_repeat", "accepted"),
        ("old_epoch", "outbox_account_epoch_mismatch"),
        ("old_seed", "outbox_account_epoch_mismatch"),
        ("epoch_flag_string", "outbox_account_epoch_mismatch"),
        ("snapshot_changed", "outbox_account_snapshot_mismatch"),
        ("snapshot_missing", "outbox_account_state_missing"),
        ("epoch_missing", "outbox_account_state_missing"),
        ("identity_missing", "outbox_account_identity_missing"),
        ("identity_empty", "outbox_account_identity_invalid"),
        ("identity_array", "outbox_account_identity_missing"),
        ("wrong_path", "outbox_account_snapshot_path_mismatch"),
        ("wrong_date", "outbox_account_snapshot_mismatch"),
        ("empty_snapshot", "outbox_account_snapshot_mismatch"),
        ("malformed_epoch", ""),
    ],
)
def test_host_account_identity_guard_behavior(
    tmp_path: Path, case: str, expected: str
) -> None:
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if powershell is None:
        pytest.skip("PowerShell behavior probe requires the Windows auxiliary environment")
    research_root = tmp_path / "ai_trading" / "test" / "account-identity"
    account_root = research_root / "accounts" / "A"
    snapshot_path = account_root / "account_snapshot_history" / "2026-10-16_account_snapshot.json"
    snapshot_path.parent.mkdir(parents=True)
    epoch_path = account_root / "account_epoch.json"
    snapshot: dict[str, object] = {
        "status": "ok", "as_of_date": "2026-10-16", "epoch_id": "new-epoch"
    }
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    epoch: dict[str, object] = {
        "research_only": True, "lane_id": "A", "epoch_id": "new-epoch",
        "seed_state_digest": "a" * 64,
    }
    identity: dict[str, object] = {
        "epoch_id": "new-epoch", "seed_state_digest": "a" * 64,
        "snapshot_content_digest": hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
        "account_snapshot_path": snapshot_path.relative_to(tmp_path).as_posix(),
    }
    account_identity: object = identity
    if case == "old_epoch":
        identity["epoch_id"] = "old-epoch"
    elif case == "old_seed":
        identity["seed_state_digest"] = "b" * 64
    elif case == "epoch_flag_string":
        epoch["research_only"] = "true"
    elif case == "snapshot_changed":
        snapshot_path.write_text(json.dumps({**snapshot, "cash": 1}), encoding="utf-8")
    elif case == "snapshot_missing":
        snapshot_path.unlink()
    elif case == "identity_missing":
        account_identity = None
    elif case == "identity_empty":
        account_identity = {}
    elif case == "identity_array":
        account_identity = [identity]
    elif case == "wrong_path":
        identity["account_snapshot_path"] = "ai_trading/runtime/accounts/A/account_snapshot_last.json"
    elif case == "wrong_date":
        snapshot_path.write_text(json.dumps({**snapshot, "as_of_date": "2026-10-15"}), encoding="utf-8")
        identity["snapshot_content_digest"] = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
    elif case == "empty_snapshot":
        snapshot_path.write_text("{}", encoding="utf-8")
        identity["snapshot_content_digest"] = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
    if case != "epoch_missing":
        epoch_path.write_text("{" if case == "malformed_epoch" else json.dumps(epoch), encoding="utf-8")
    outbox_path = tmp_path / "outbox.json"
    outbox_path.write_text(json.dumps({
        "as_of_date": "2026-10-16",
        "compact_request": {
            "decision_clock": {"as_of_date": "2026-10-16"},
            "upstream_identity_refs": {"account_state": account_identity},
        },
    }), encoding="utf-8")
    probe = tmp_path / "probe.ps1"
    probe.write_text(_ACCOUNT_IDENTITY_PROBE, encoding="utf-8")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-File", str(probe),
         str(_root() / "tools/windows/run_ai_trading_decision_host.ps1"),
         str(tmp_path), str(research_root), str(outbox_path)],
        text=True, capture_output=True, check=True, timeout=30,
    )
    actual = result.stdout.strip()
    if case == "malformed_epoch":
        assert actual and actual != "accepted"
    else:
        assert actual == expected, result.stderr
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before


def test_host_checks_account_identity_before_receipts_and_model() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")
    check = text.index("Assert-CurrentOutboxAccountIdentity -Outbox $script:Outbox")
    assert text.index('throw "outbox_policy_identity_mismatch"') < check
    assert check < text.index("$hasIncidentRecovery =") < text.index("$mutexName =")
    assert check < text.index("$inboxDirectory =") < text.rindex("$process.Start()")


def test_host_runner_restores_explicit_codex_user_context() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert '[string]$ProjectRoot = ""' in text
    assert 'if ([string]::IsNullOrWhiteSpace($ProjectRoot))' in text
    assert '$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\\..")).Path' in text
    assert "[string]$CodexHome = $env:CODEX_HOME" in text
    assert "[string]$UserProfilePath = $env:USERPROFILE" in text
    assert '[string]$CodexCommand = "codex.cmd"' in text
    assert "codex_command_absolute_required_for_system" in text
    assert "$script:ResolvedCodexCommand = Resolve-CodexExecutable" in text
    assert "Get-CodexCliVersion -Executable $script:ResolvedCodexCommand" in text
    assert "Get-MissingCodexExecCapabilities" in text
    assert '$globalHelpText = (& $Executable --help 2>&1 | Out-String)' in text
    assert '$globalHelpText.Contains("--search")' in text
    assert 'FailureReason "cli_capability_missing"' in text
    assert "expected_cli_version" not in text
    assert "$processInfo.FileName = $script:ResolvedCodexCommand" in text
    assert "$env:USERPROFILE = $resolvedUserProfile" in text
    assert "$script:SourceCodexHome = $resolvedCodexHome" in text
    assert '$processInfo.Environment["CODEX_HOME"] = $script:EphemeralCodexHome' in text
    assert "$processInfo.Environment.Clear()" in text
    assert 'Join-Path $inboxDirectory "runner_codex_home"' in text
    assert "Remove-Item -LiteralPath $script:WorkspaceRoot -Recurse -Force" in text
    assert "Remove-EphemeralDirectory -Path $script:EphemeralCodexHome" in text
    assert '"finalize", "--request-id", $script:SelectedRequestId' in text
    assert '"compose", "exec", "-T", "app"' in text
    assert '"Global\\trad_ai_' in text
    assert "ai_trading\\runtime" in text
    assert "ai_trading\\test" in text
    assert "[switch]$RetryFailed" in text
    assert "runner_receipt.previous." in text
    assert "runtime_data\\task_requests" not in text
    assert "runtime_data\\test" not in text
    assert "$resolvedResearchRoot -ne $defaultResearchRoot" in text
    assert "$resolvedResearchRoot.StartsWith($projectPrefix" not in text


def test_host_runner_has_only_daily_or_test_roots_and_no_clock_bypass() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert "HistoricalReplay" not in text
    assert "historical_replay" not in text
    assert "runtime\\replay" not in text
    assert '"manifest.json"' not in text
    assert 'throw "ai_research_root_not_isolated:$resolvedResearchRoot"' in text
    assert "$premarketState = Get-PremarketWindowState" in text
    assert "$attemptWindow = Get-PremarketWindowState" in text
    assert '$externalEvidenceDeadline = ([DateTimeOffset]$attemptWindow.evidence_deadline).ToString("o")' in text


def test_host_runner_scopes_proxy_and_stdin_to_codex_child() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert "[string]$AllProxy = $env:ALL_PROXY" in text
    assert '@("http", "https", "socks5", "socks5h")' in text
    assert 'throw "all_proxy_userinfo_forbidden"' in text
    assert '-EnvironmentKey "ALL_PROXY"' in text
    assert "-UserSid $script:ResolvedUserSid" in text
    assert '$processInfo.Environment["ALL_PROXY"] = $script:ResolvedAllProxy' in text
    assert "$processInfo.RedirectStandardInput = $true" in text
    assert "$processInfo.StandardInputEncoding = [System.Text.UTF8Encoding]::new($false)" in text
    assert "$outboxJson = Get-Content -Raw -LiteralPath $workspaceOutboxPath" in text
    assert "$promptBytes = [System.Text.Encoding]::UTF8.GetBytes($prompt)" in text
    assert "$process.StandardInput.BaseStream.Write(" in text
    assert "$process.StandardInput.Close()" in text
    assert '"--output-last-message", $temporaryResponse,\n            "-"' in text


def test_host_runner_uses_allowlisted_provider_without_user_config_passthrough() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert "Resolve-CodexProviderConfig" in text
    assert "provider_identity_mismatch" in text
    assert "$script:ProviderActual = $provider" in text
    assert "$script:ProviderBaseUrl = $baseUrl" in text
    assert text.index("$script:ProviderActual = $provider") < text.index(
        'throw "provider_identity_mismatch"'
    )
    assert "provider_credential_missing" in text
    assert "provider_credential_user_sid_missing" in text
    assert "ai_trading_user_environment.ps1" in text
    assert "Get-AiTradingUserEnvironmentValue" in text
    assert '@("User", "Machine")' not in text
    assert "disable_response_storage = true" in text
    assert "$processInfo.Environment[$providerEnvironmentKey] = $providerCredential" in text
    assert "Test-PolicySnapshotMatch" in text
    assert "Convert-ToCanonicalJson" in text
    assert "outbox_policy_identity_mismatch" in text
    assert "$script:PolicyCompactJson" in text
    assert "runner_retry_receipt.json" in text
    assert 'validatorReceiptPath = Join-Path $inboxDirectory "validator_receipt.json"' in text
    assert '$retryableValidatorRejection = $validatorRejected -and [string]$semanticRetryWindow.status -eq "in_window"' in text
    assert '$retryableTransportFailure' in text
    assert '$automaticRetryAllowed = $retryableValidatorRejection -or $retryableTransportFailure' in text
    assert 'AddMinutes(155)' in (
        (_root() / "tools/windows/register_ai_trading_decision_task.ps1").read_text(encoding="utf-8")
    )
    assert "response.raw.previous." in text
    assert '"retryable_failure"' in text
    assert "$script:MaxRetryCycles = 3" in text
    assert '"retry_cycles_exhausted:$finalFailure"' in text
    assert "retry_cycle_count" in text
    assert "ai_trading_decision_disabled" in text
    assert '"--disable", "plugins"' in text
    assert '"--disable", "remote_plugin"' in text
    assert "function Get-CodexRequiredFlags" in text
    assert '"--search"' in text
    assert "configured tushareMcp tools plus one bounded native web-search pass" in text
    assert '$eventRiskScanDue = (' in text
    assert '$script:Outbox.compact_request.model_input.evidence.event_risk.scan_due -eq $true' in text
    assert "when an allowed external tool is available, the first action when entering market-research must be at least one bounded call" in text
    assert "This is a required first-action precondition" in text
    assert "before drafting any market-research conclusion or trading-decision output" in text
    assert "A zero-tool-call response violates this request" not in text
    assert "If both allowed source classes are unavailable" in text
    assert "never claim the scan completed or invent a negative fact" in text
    assert "does not automatically make every seat partial" in text
    assert "reject any exposure increase that depends on missing evidence" in text
    assert "Tool unavailability is not buy, sell or liquidation evidence" in text
    assert "do not mechanically convert a missing scan into an all-cash portfolio" in text
    assert "base each action only on supplied facts" in text
    assert "frozen local facts support their complete defensible decisions" in text
    assert "If material uncertainty remains or a required gap pointer is missing" in text
    assert "never force ready solely to complete this request" in text
    assert "Scope and priority are explicit" in text
    assert "market-research allowance becomes a required first action" in text
    assert "trading-decision must not make further external calls" in text
    assert '$stageScopeInstruction = if ($script:RecoveryMode -eq "authorized_rerun")' in text
    assert '$eventScanInstruction = if ($script:RecoveryMode -eq "authorized_rerun")' in text
    assert '} elseif ($eventRiskScanDue) {' in text
    assert "This is an authorized rerun. All stages are local-only" in text
    assert "market-research and trading-decision must return external_evidence as an empty array" in text
    assert "function Get-FrozenMethodBundle" in text
    assert "@($Bundle.skills) + @($Bundle.references)" in text
    assert "(Get-Sha256 -Path $path) -ne [string]$entry.sha256" in text
    assert "$script:FrozenMethodText = Get-FrozenMethodBundle" in text
    assert "<frozen_method_bundle>\n$script:FrozenMethodText\n</frozen_method_bundle>" in text
    assert "do not read local files at runtime" in text
    assert "frozen_method_size_exceeded" in text
    assert "frozen_method_sha256_mismatch" in text
    assert "does not provide file-reading, shell, browser, or computer-use tools" in text
    assert "Code-mode is available only to route calls" in text
    assert "Disabled filesystem and shell tools are not a research failure" in text
    assert '$codexArguments += @("--enable", "code_mode_host")' in text
    assert '@("standalone_web_search", "code_mode_host")' in text
    normal_router = text.split('foreach ($externalFeature in @("standalone_web_search", "code_mode_host"))', 1)[1]
    assert 'if ($script:RecoveryMode -eq "authorized_rerun")' in text
    assert '} else {\n            $codexArguments += @("--enable", "code_mode_host")' in normal_router
    assert "For every unified portfolio target that carries reason code cash_constraint" in text
    assert "$researchInstruction $eventScanInstruction" in text
    assert '"--json"' in text
    search_position = text.index('$codexArguments += "--search"')
    exec_position = text.index('"exec", "-C", $script:WorkspaceRoot,\n            "--json"')
    assert search_position < exec_position < text.rindex('"--output-last-message"')
    assert 'if ($script:RecoveryMode -ne "authorized_rerun")' in text
    assert "Update-ToolActivitySummary" in text
    assert '([string]$item.server) + "." + ([string]$item.tool)' in text
    assert '"mcp_tool_call"' in text
    assert '"web_search"' in text
    assert '$script:ToolActivityStatus = "none_observed"' in text
    assert '$script:ToolActivityStatus = "not_observed"' not in text
    assert "tool_activity_status" in text
    assert "tool_event_count" in text
    assert 'itemType -in @("mcp_tool_call", "web_search")' in text
    assert "tool_call_count" in text
    assert "tool_completed_count" in text
    assert "tool_failed_count" in text
    assert "tool_incomplete_count" in text
    assert "tool_events_sha256" in text
    assert "use only the configured tushareMcp tools" in text
    assert "Native web search is not available in this unattended runner" not in text
    assert "state the endpoint, observation or trade date, metric and window" in text
    assert "configured tushareMcp tools plus one bounded native web-search pass" in text
    assert "The unattended lane is intentionally MCP-only" not in text
    assert "Return only one trading_decision_v2 JSON object" in text
    assert "emit top-level portfolio_targets" in text
    assert "the compiler will reject an excess and will not merge maxima or scale weights" in text
    assert "cash_comparison_status is beats_cash" in text
    assert "The RAW rows express strategy intent only" in text
    assert '"[mcp_servers.$([string]$McpConfig.name)]"' in text
    assert "default_tools_approval_mode" in text
    assert '$defaultToolsApprovalMode -ne "approve"' in text
    assert "enabled_tools = [" in text
    assert "TRAD_TUSHARE_MCP_URL" not in text
    assert "mcp_enabled_tools_sha256" in text
    assert '"--ignore-user-config"' not in text
    assert "ANTHROPIC" not in text
    assert "function Write-DecisionShadowStatus" in text
    assert "ai_trading_decision_shadow_status_v1" in text
    assert "decision_shadow_last.json" in text
    assert '"ensure-current-outbox", "--execution-date", $ExecutionDate' in text
    assert "Get-Content -Raw -LiteralPath $script:OutboxPath -Encoding UTF8 | ConvertFrom-Json" in text


def test_registration_resolves_first_valid_executable_when_path_has_duplicates() -> None:
    text = (_root() / "tools/windows/register_ai_trading_decision_task.ps1").read_text(encoding="utf-8")

    assert "Get-Command $candidate -CommandType Application -All" in text
    assert "foreach ($command in $commands)" in text
    assert 'throw "scheduled_task_executable_invalid:$candidate"' in text
    assert "150 % $IntervalMinutes" in text
    assert "155 % $IntervalMinutes" in text
    assert '$globalHelpText = (& $Executable --help 2>&1 | Out-String)' in text
    assert 'throw "codex_global_help_probe_failed"' in text
    assert 'throw "codex_cli_capability_missing:--search"' in text


def test_host_runner_consumes_only_exact_request_returned_by_ensure() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    ensure_call = "$ensureRaw = Invoke-DockerEnsureCurrentOutbox -ExecutionDate $currentExecutionDate"
    exact_read = "Get-Content -Raw -LiteralPath $script:OutboxPath -Encoding UTF8 | ConvertFrom-Json"
    assert ensure_call in text
    assert "$ensureResult = $ensureRaw | ConvertFrom-Json" in text
    assert "$ensureStatus = [string]$ensureResult.status" in text
    assert '$ensureStatus -eq "prepared"' in text
    assert "$ensuredRequestId = [string]$ensureResult.outbox.request_id" in text
    assert "$ensuredRequestId -notmatch '^atd_[0-9a-f]{32}$'" in text
    assert 'Join-Path $outboxDirectory "$ensuredRequestId.json"' in text
    assert text.index(ensure_call) < text.index(exact_read)
    assert "Test-PolicySnapshotMatch -Policy $script:Policy -Snapshot $script:Outbox.policy" in text
    assert 'Get-ChildItem -LiteralPath $outboxDirectory -Filter "atd_*.json"' not in text
    assert "Get-Content -Raw -LiteralPath $_.FullName -Encoding UTF8 | ConvertFrom-Json" not in text


def test_host_runner_does_not_scan_old_outboxes_when_ensure_is_retryable() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    retryable_branch = '$ensureStatus -in @(\"busy\", \"input_unavailable\")'
    retryable_error = 'throw "ensure_current_outbox_retryable:$ensureStatus"'
    assert retryable_branch in text
    assert retryable_error in text
    assert text.index(retryable_branch) < text.index(retryable_error)
    assert "$stalePolicyRequestCount" not in text
    assert "$currentPolicyRequestCount" not in text
    assert "$candidateExecutionDate" not in text
    assert "no_current_policy_ai_trading_decision_outbox" not in text


def test_host_runner_keeps_only_redacted_failure_classification() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    for reason in (
        "network_unavailable",
        "authentication_failed",
        "rate_limited",
        "service_unavailable",
    ):
        assert f'return "{reason}"' in text
    assert "stdout_sha256" in text
    assert "stderr_sha256" in text
    assert "\n            stdout = $stdout" not in text
    assert "\n            stderr = $stderr" not in text


def test_host_runner_normalizes_retry_receipt_timestamps_before_reuse() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert "function Convert-To-IsoTimestamp" in text
    assert "$normalizedStartedAt = Convert-To-IsoTimestamp -Value $StartedAt" in text
    assert "$normalizedFinishedAt = Convert-To-IsoTimestamp -Value $FinishedAt" in text
    assert "started_at = $normalizedStartedAt" in text
    assert "finished_at = $normalizedFinishedAt" in text
    assert "Convert-To-IsoTimestamp -Value $priorAttemptHistory[0].started_at" in text


def test_forward_evaluation_cli_exposes_bounded_outcome_date() -> None:
    text = (_root() / "tools/show_ai_trading_decision_forward_evaluation.py").read_text(encoding="utf-8")

    assert '"--outcome-end-date"' in text
    assert "outcome_end_date=args.outcome_end_date" in text


def test_host_runner_enforces_one_premarket_window_before_codex_start() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    for policy_field in (
        "premarket_timezone",
        "premarket_window_start",
        "premarket_deadline",
    ):
        assert policy_field in text
    assert '"Asia/Shanghai"' in text
    assert "compact_request.decision_clock.execution_date" in text
    assert '"premarket_window_not_open"' in text
    assert '"premarket_deadline_elapsed"' in text
    assert "Get-PremarketWindowState" in text
    assert "attemptTimeoutMilliseconds" in text
    assert "($attemptDeadline - $attemptNow).TotalMilliseconds" in text
    assert text.index('status -eq "before_window"') < text.index("$script:ResolvedCodexCommand = Resolve-CodexExecutable")
    assert text.index('status -eq "deadline_elapsed"') < text.rindex("$process.Start()")


def test_host_runner_requires_explicit_authorized_rerun_request() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert '[Alias("IncidentRecovery")][switch]$AuthorizedRerun' in text
    assert "authorized_rerun_requires_explicit_request_id" in text
    assert "authorized_rerun_switch_required" in text
    assert "authorized_rerun_outbox_required" in text
    assert '"authorized_rerun"' in text
    assert '"execution_recovery"' not in text
    assert '"advisory_recovery"' not in text
    assert "$attemptWindow.evidence_deadline" in text
    assert "analyze only the frozen local facts in this compact request" in text
    assert "Do not browse, call MCP, or use any other external tool" in text
    assert "return external_evidence as an empty array" in text
    assert 'status = "disabled_for_authorized_rerun"' in text
    assert '$mcpEnabledToolsJson = if ($mcpEnabledTools.Count -eq 0)' in text
    for external_feature in (
        "standalone_web_search",
        "browser_use",
        "browser_use_external",
        "in_app_browser",
        "computer_use",
        "shell_tool",
        "unified_exec",
        "code_mode_host",
    ):
        assert f'"{external_feature}"' in text


def test_host_runner_prompt_separates_local_and_external_fact_cutoffs() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")

    assert "frozen at the local decision cutoff $localDecisionCutoff" in text
    assert "already occurred by this call start $startedAt" in text
    assert "explicit premarket deadline $externalEvidenceDeadline" in text
    assert "Do not wait for, predict, or promise future facts." in text
    assert "evidence_time no later than compact_request.model_input.decision_context.decision_cutoff" not in text
    assert "Use `$stock-discovery first, then `$market-research, then `$trading-decision" in text
    assert "The fixed traders path segment is mandatory" in text
    assert "/model_input/traders/trend/..." in text
    assert "never /model_input/trend/..." in text
    assert "the only seat keys are stable, trend, opportunistic, and explorer" in text
    assert "each seat's sum across the final unique emitted symbols is at most 0.8" in text
    assert "each individual value is at most 0.4" in text
    assert "first build one map keyed by symbol" in text
    assert (
        "every current holding and every positive RAW target appears exactly once per seat"
        in text
    )


def test_registration_uses_one_bounded_research_task() -> None:
    text = (_root() / "tools/windows/register_ai_trading_decision_task.ps1").read_text(encoding="utf-8")

    assert 'TaskName = "trad-ai-trading-decision-shadow"' in text
    assert "[ValidateRange(5, 1440)][int]$IntervalMinutes = 20" in text
    assert 'DockerBootstrapTaskName = "trad-ai-docker-desktop-bootstrap"' in text
    assert 'New-ScheduledTaskPrincipal -UserId "SYSTEM"' in text
    assert "-MultipleInstances IgnoreNew" in text
    assert "-ExecutionTimeLimit (New-TimeSpan -Minutes 45)" in text
    assert "-ErrorAction Stop | Out-Null" in text
    assert '"-CodexHome"' in text
    assert '"-UserProfilePath"' in text
    assert '"-UserSid"' in text
    assert '"-DockerCommand"' in text
    assert "Get-CodexCliVersion -Executable $resolvedCodexCommand" in text
    assert 'Resolve-Executable -Configured $CodexCommand -Fallback "codex.cmd"' in text
    assert "Assert-CodexExecCapabilities" in text
    assert "scheduled_task_admin_required" in text
    assert "function Start-ElevatedSelf" in text
    assert "-Verb RunAs" in text
    assert "scheduled_task_elevation_unavailable" in text
    assert '"-Elevated"' in text
    assert "scheduled_task_registration_failed" in text
    assert "codex_cli_capability_missing" in text
    assert "tested_cli_version" in text
    assert "expected_cli_version" not in text
    assert "codex_version = $resolvedCodexVersion" in text
    assert '"-AllProxy"' not in text
    assert "$AllProxy" not in text
    assert "-WakeToRun" in text
    assert "Grant-ScheduledTaskReadExecute" in text
    assert "GetSecurityDescriptor(7)" in text
    assert "$readExecuteMask = 0x1200A9" in text
    assert "SetSecurityDescriptor" in text
    assert "observer_acl = $observerAcl" in text
    assert "New-ScheduledTaskTrigger -AtStartup" in text
    assert "-LogonType S4U" in text
    assert 'docker_bootstrap_principal = "current_user_s4u"' in text
    assert "$firstPremarket = [DateTime]::Today.AddHours(6).AddMinutes(30)" in text
    assert "for ($offset = 0; $offset -le 150; $offset += $IntervalMinutes)" in text
    assert "150 % $IntervalMinutes" in text
    assert "155 % $IntervalMinutes" in text
    assert "New-ScheduledTaskTrigger -Daily -At $firstPremarket.AddMinutes($offset)" in text
    assert '[string]$policy.premarket_deadline' in text
    assert '$deadlinePoll.AddMinutes(5)' in text
    assert 'New-ScheduledTaskTrigger -Daily -At $terminalPoll' in text
    assert "cloud_review" not in text
    assert "runtime_data\\task_requests" not in text


def test_host_runner_defaults_to_current_codex_path_entrypoint() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(encoding="utf-8")
    assert '[string]$CodexCommand = "codex.cmd"' in text
    assert '$processInfo.Environment["HOME"] = $script:ResolvedUserProfile' in text
    assert "$process.StandardInput.BaseStream.Write(" in text
    assert "runner_stderr_attempt-$attempt.txt" in text


def test_docker_bootstrap_uses_official_idempotent_desktop_start() -> None:
    text = (_root() / "tools/windows/run_ai_trading_docker_bootstrap_host.ps1").read_text(encoding="utf-8")

    assert "npipe:////./pipe/dockerDesktopLinuxEngine" in text
    assert '@("desktop", "start", "--timeout", "180")' in text
    assert "ai_trading\\runtime\\automation\\docker_bootstrap_last.json" in text
    assert "identity_is_system = $identity.IsSystem" in text
    assert "docker compose up" not in text
    assert "BOOK_API_KEY" not in text
    assert "TRAD_TUSHARE_MCP_URL" not in text


def test_system_user_environment_loader_is_temporary_and_user_scoped() -> None:
    text = (_root() / "tools/windows/ai_trading_user_environment.ps1").read_text(encoding="utf-8")

    assert 'foreach ($scope in @("Process", "User"))' in text
    assert '"Registry::HKEY_USERS\\$UserSid\\Environment"' in text
    assert 'Join-Path $UserProfilePath "NTUSER.DAT"' in text
    assert '& $reg load "HKU\\$temporaryHiveName" $hivePath' in text
    assert "$temporaryHiveLoaded = $true" in text
    assert "if ($temporaryHiveLoaded)" in text
    assert '& $reg unload "HKU\\$temporaryHiveName"' in text
    assert "Machine" not in text
