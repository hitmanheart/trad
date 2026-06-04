"""
文件路径：tests/test_app_strategy_generation_entrypoint.py
文件名：test_app_strategy_generation_entrypoint.py
文件职责：
- 验证 app.py 已移除旧 `--generate-strategy` / `--hpo-config` CLI 暴露面；
- 防止旧 HPO 历史入口被无意恢复回主入口。
"""

from __future__ import annotations

from pathlib import Path


def test_app_entrypoint_no_longer_exposes_legacy_hpo_cli_surface() -> None:
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")

    assert "--generate-strategy" not in source
    assert "--hpo-config" not in source
    assert "def start_strategy_generation(" not in source
