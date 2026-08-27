"""
文件路径：tests/unit/test_ai_trading_decision_windows_scripts.py
文件名：test_ai_trading_decision_windows_scripts.py
文件职责：验证 AI research shadow Windows runner 与注册入口的隔离和无人值守契约。
"""

from __future__ import annotations

from pathlib import Path


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_host_runner_restores_explicit_codex_user_context() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(
        encoding="utf-8"
    )

    assert "$env:USERPROFILE = $resolvedUserProfile" in text
    assert "$env:CODEX_HOME = $resolvedCodexHome" in text
    assert '"finalize", "--request-id", $script:SelectedRequestId' in text
    assert '"compose", "exec", "-T", "app"' in text
    assert '"Global\\trad_ai_' in text
    assert "runtime_data\\research\\ai_trading_decision" in text
    assert "runtime_data\\task_requests" not in text


def test_host_runner_scopes_proxy_and_stdin_to_codex_child() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(
        encoding="utf-8"
    )

    assert '[string]$AllProxy = $env:ALL_PROXY' in text
    assert '@("http", "https", "socks5", "socks5h")' in text
    assert 'throw "all_proxy_userinfo_forbidden"' in text
    assert '$processInfo.Environment["ALL_PROXY"] = $script:ResolvedAllProxy' in text
    assert "$processInfo.RedirectStandardInput = $true" in text
    assert "$process.StandardInput.Close()" in text


def test_host_runner_keeps_only_redacted_failure_classification() -> None:
    text = (_root() / "tools/windows/run_ai_trading_decision_host.ps1").read_text(
        encoding="utf-8"
    )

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


def test_registration_uses_one_bounded_research_task() -> None:
    text = (_root() / "tools/windows/register_ai_trading_decision_task.ps1").read_text(
        encoding="utf-8"
    )

    assert 'TaskName = "trad-ai-trading-decision-shadow"' in text
    assert 'New-ScheduledTaskPrincipal -UserId "SYSTEM"' in text
    assert "-MultipleInstances IgnoreNew" in text
    assert "-ExecutionTimeLimit (New-TimeSpan -Minutes 30)" in text
    assert '"-CodexHome"' in text
    assert '"-UserProfilePath"' in text
    assert '"-DockerCommand"' in text
    assert '"-AllProxy"' in text
    assert "if (-not [string]::IsNullOrWhiteSpace($AllProxy))" in text
    assert "-WakeToRun" in text
    assert "cloud_review" not in text
    assert "runtime_data\\task_requests" not in text
