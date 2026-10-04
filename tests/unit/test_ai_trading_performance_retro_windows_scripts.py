"""
文件路径：tests/unit/test_ai_trading_performance_retro_windows_scripts.py
文件名：test_ai_trading_performance_retro_windows_scripts.py
文件职责：验证 retro host 与 SYSTEM 注册脚本的隔离调用契约。
"""

from __future__ import annotations

from pathlib import Path


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_retro_host_calls_skill_then_docker_validator() -> None:
    text = (
        _root() / "tools/windows/run_ai_trading_performance_retro_host.ps1"
    ).read_text(encoding="utf-8")

    assert "run_ai_trading_performance_retro.py prepare" in text
    assert '[string]$ProjectRoot = ""' in text
    assert 'if ([string]::IsNullOrWhiteSpace($ProjectRoot))' in text
    assert "$prepareExitCode = $LASTEXITCODE" in text
    assert 'status -eq "drift"' in text
    assert 'status = "drift"' in text
    assert "retro_evidence_drift:" in text
    assert '[string]$prepared.status -eq "skipped"' in text
    assert '$skipReceipt = [ordered]@{' in text
    assert 'unattended_run_success = $true' in text
    assert 'Write-JsonAtomic -Path $receiptPath -Value $skipReceipt' in text
    assert '$backup = "$Path.bak"' in text
    assert '[System.IO.File]::Replace($temporary, $Path, $backup)' in text
    assert '[System.IO.File]::Move($temporary, $Path)' in text
    assert "existing_evidence_sha256" in text
    assert "candidate_evidence_sha256" in text
    assert 'status = "success"' in text
    assert text.index("run_ai_trading_performance_retro.py prepare") < text.index(
        "$resolvedCodex = Resolve-Executable -Value $CodexCommand"
    )
    validated_reuse = text.index("if ([bool]$prepared.validated_review_present)")
    codex_resolution = text.index("$resolvedCodex = Resolve-Executable -Value $CodexCommand")
    assert validated_reuse < codex_resolution
    assert "Write-JsonAtomic -Path $receiptPath -Value $receipt" not in text[
        validated_reuse:codex_resolution
    ]
    assert "Use the supplied performance-retro method" in text
    assert "$performanceRetroSkillText = Get-Content -Raw" in text
    assert "$tradingSystemText = Get-Content -Raw" in text
    assert 'throw "retro_rule_context_missing"' in text
    assert "<frozen_performance_retro_skill>" in text
    assert "<frozen_trading_system_rules>" in text
    assert 'Join-Path $periodRoot "method_bundle.json"' in text
    assert 'method_bundle_sha256 = [string]$methodBundle.bundle_sha256' in text
    assert '$methodBundle.documents.$name' in text
    assert 'retro_method_document_invalid:' in text
    assert 'Copy-Item -LiteralPath (Join-Path $resolvedProjectRoot "ai_trading' not in text
    assert "do not rely on file reads to obtain them" in text
    assert "only supplied trading-rule SSOT" in text
    assert 'ai_trading_user_environment.ps1' in text
    assert "Get-AiTradingUserEnvironmentValue" in text
    assert "$evidenceText" in text
    assert "<frozen_evidence_json>" in text
    assert "retro_evidence_too_large" in text
    assert "user-facing summary" in text
    assert "ai_trading_performance_retro_v1.schema.json" in text
    assert '"--sandbox", "read-only"' in text
    assert '"--disable", "plugins"' in text
    assert "run_ai_trading_performance_retro.py validate" in text
    assert "review.raw.json" in text
    assert "runner_receipt.json" in text
    assert "runtime_data\\task_requests" not in text
    assert "market-research" not in text
    assert "trading-decision" not in text
    assert '[string]$CodexCommand = "codex.cmd"' in text
    assert "Assert-CodexExecCapabilities" in text
    assert "retro_codex_cli_capability_missing" in text
    assert "expected_cli_version" not in text


def test_retro_registration_supports_system_and_current_user() -> None:
    text = (
        _root() / "tools/windows/register_ai_trading_performance_retro_tasks.ps1"
    ).read_text(encoding="utf-8")

    assert 'WeeklyTaskName = "trad-ai-performance-retro-weekly"' in text
    assert 'MonthlyTaskName = "trad-ai-performance-retro-monthly"' in text
    assert 'New-ScheduledTaskPrincipal -UserId "SYSTEM"' in text
    assert "RunAsCurrentUser" in text
    assert "Grant-ScheduledTaskReadExecute" in text
    assert "$readExecuteMask = 0x1200A9" in text
    assert 'DaysOfWeek Saturday -At "10:20"' in text
    assert 'DaysOfWeek Saturday -At "11:30"' in text
    assert "RequireFirstSaturday" not in text
    assert 'monthly_runtime_guard = "idempotent_previous_complete_month"' in text
    assert "-MultipleInstances IgnoreNew" in text
    assert 'Resolve-Executable -Configured $CodexCommand -Fallback "codex.cmd"' in text
    assert "Get-CodexCliVersion" in text
    assert "ai_trading_decision_policy.json" in text
    assert "Assert-CodexExecCapabilities" in text
    assert "retro_codex_cli_capability_missing" in text
    assert "tested_cli_version" in text
    assert "expected_cli_version" not in text
    assert "codex_command = $codex" in text
    assert "codex_version = $codexVersion" in text
