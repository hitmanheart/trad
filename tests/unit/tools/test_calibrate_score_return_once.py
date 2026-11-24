"""
文件路径：tests/unit/tools/test_calibrate_score_return_once.py
文件名：test_calibrate_score_return_once.py
文件职责：验证 score-return 校准 CLI 只读并拒绝已退役的全局写入。
"""

import sys

import pytest

from tools import calibrate_score_return_once as cli


def test_main_is_read_only_by_default(monkeypatch, capsys) -> None:
    captured: dict[str, bool] = {}

    def fake_generate(*, inputs: object, write: bool) -> dict[str, object]:
        captured["write"] = write
        return {"status": "ok"}

    import bootstrap_app_services as bootstrap
    import zservices.trading.score_return_calibration_service as service

    monkeypatch.setattr(bootstrap, "register_di_lifecycle_services", lambda container: None)
    monkeypatch.setattr(service, "generate_score_return_calibration_report", fake_generate)
    monkeypatch.setattr(
        sys,
        "argv",
        ["calibrate_score_return_once.py", "--offline-eval-history-dir", "isolated"],
    )

    assert cli.main() == 0
    assert captured["write"] is False
    assert '"status": "ok"' in capsys.readouterr().out


def test_main_rejects_retired_global_write_flag(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "calibrate_score_return_once.py",
            "--offline-eval-history-dir",
            "isolated",
            "--write-legacy-global",
        ],
    )

    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "--write-legacy-global 已退役" in capsys.readouterr().err
