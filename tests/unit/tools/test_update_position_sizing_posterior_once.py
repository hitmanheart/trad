"""
文件路径：tests/unit/tools/test_update_position_sizing_posterior_once.py
文件名：test_update_position_sizing_posterior_once.py
文件职责：验证 posterior 显式研究 CLI 默认不再写退役全局 latest/history。
"""

from __future__ import annotations

import sys
from inspect import signature

import pytest

from tools import update_position_sizing_posterior_once as cli


def test_research_evidence_generators_default_to_no_write() -> None:
    from zservices.trading.position_sizing_posterior_service import (
        generate_position_sizing_posterior_report,
    )
    from zservices.trading.score_return_calibration_service import (
        generate_score_return_calibration_report,
    )

    assert signature(generate_position_sizing_posterior_report).parameters["write"].default is False
    assert signature(generate_score_return_calibration_report).parameters["write"].default is False


@pytest.mark.parametrize("extra_args", [[], ["--no-write"]])
def test_posterior_cli_is_read_only(
    extra_args: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[bool] = []

    def _fake_generate(*, inputs: object, write: bool) -> dict[str, object]:
        assert inputs is not None
        calls.append(write)
        return {"diagnostics": {"status": "ok"}}

    monkeypatch.setattr(cli, "generate_position_sizing_posterior_report", _fake_generate)
    monkeypatch.setattr(
        sys,
        "argv",
        ["update_position_sizing_posterior_once.py", "--offline-eval-history-dir", "isolated", *extra_args],
    )
    cli.main()
    assert calls == [False]
    assert '"status": "ok"' in capsys.readouterr().out


@pytest.mark.parametrize("extra_args", [[], ["--no-write"]])
def test_posterior_cli_rejects_retired_global_writer(
    extra_args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["update_position_sizing_posterior_once.py", "--offline-eval-history-dir", "isolated", "--write-legacy-global", *extra_args],
    )
    with pytest.raises(SystemExit) as failure:
        cli.main()
    assert failure.value.code == 2
    assert "--write-legacy-global 已退役" in capsys.readouterr().err
