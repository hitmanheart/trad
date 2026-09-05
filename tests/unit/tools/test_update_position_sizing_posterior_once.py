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


@pytest.mark.parametrize(
    ("extra_args", "expected_write"),
    [([], False), (["--write-legacy-global"], True), (["--write-legacy-global", "--no-write"], False)],
)
def test_posterior_cli_legacy_global_write_requires_explicit_flag(
    extra_args: list[str],
    expected_write: bool,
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
    assert calls == [expected_write]
    assert '"status": "ok"' in capsys.readouterr().out
