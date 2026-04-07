"""
文件路径：tests/unit/test_production_aligned_replay_entry_docs.py
文件名：test_production_aligned_replay_entry_docs.py
文件职责：
- 回归保护：生产对齐回放入口必须同时登记在 README、evaluation_entrypoints 与 tools 总目录中；
- 防止后续有人新增/改名工具后忘了更新新人入口地图。
"""

from __future__ import annotations

from pathlib import Path


def test_production_aligned_replay_entrypoints_are_documented() -> None:
    root = Path(__file__).resolve().parents[2]
    readme = (root / "README.md").read_text(encoding="utf-8")
    howto = (root / "docs" / "howto" / "evaluation_entrypoints.md").read_text(encoding="utf-8")
    tools_doc = (root / "tools" / "readme-tools.md").read_text(encoding="utf-8")

    assert "tools/run_production_aligned_replay.py" in readme
    assert "0.5B 回测 / 回放工具地图" in howto
    assert "tools/run_production_aligned_replay.py" in howto
    assert "tools/run_production_aligned_replay.py" in tools_doc
