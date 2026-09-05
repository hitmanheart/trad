"""
文件路径：tests/unit/tools/test_calibrate_score_return_once.py
文件名：test_calibrate_score_return_once.py
文件职责：验证 score-return 校准 CLI 默认只读，旧全局写入必须显式 opt-in。
"""

import sys

from tools import calibrate_score_return_once as cli


def test_main_is_read_only_by_default(monkeypatch, capsys) -> None:
    captured: dict[str, bool] = {}

    def fake_generate(*, inputs: object, write: bool) -> dict[str, object]:
        captured["write"] = write
        return {"status": "ok"}

    import zservices.trading.score_return_calibration_service as service

    monkeypatch.setattr(service, "generate_score_return_calibration_report", fake_generate)
    monkeypatch.setattr(
        sys,
        "argv",
        ["calibrate_score_return_once.py", "--offline-eval-history-dir", "isolated"],
    )

    assert cli.main() == 0
    assert captured["write"] is False
    assert '"status": "ok"' in capsys.readouterr().out


def test_main_requires_explicit_legacy_write_flag(monkeypatch) -> None:
    captured: dict[str, bool] = {}

    def fake_generate(*, inputs: object, write: bool) -> dict[str, object]:
        captured["write"] = write
        return {"status": "ok"}

    import zservices.trading.score_return_calibration_service as service

    monkeypatch.setattr(service, "generate_score_return_calibration_report", fake_generate)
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

    assert cli.main() == 0
    assert captured["write"] is True
