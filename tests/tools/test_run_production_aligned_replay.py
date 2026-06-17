# 文件路径：tests/tools/test_run_production_aligned_replay.py
# 文件名：test_run_production_aligned_replay.py
# 文件职责：验证 production_aligned_replay CLI 会把 research override 参数透传给 service。

from __future__ import annotations

import importlib


def test_run_production_aligned_replay_forwards_research_override_paths(monkeypatch) -> None:
    mod = importlib.import_module("tools.run_production_aligned_replay")
    captured: dict[str, object] = {}

    def _fake_generate(**kwargs):
        captured.update(kwargs)
        return {"status": "ok", "facts_only": True}

    monkeypatch.setattr(mod, "generate_production_aligned_replay_report", _fake_generate)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_production_aligned_replay.py",
            "--start-date",
            "2026-01-05",
            "--end-date",
            "2026-01-06",
            "--runtime-channel",
            "research_demo",
            "--replay-mode",
            "rebuild_all_with_current_incumbents",
            "--current-incumbents-snapshot-override-path",
            "runtime_data/tmp/pre_pollution_snapshot.json",
            "--trader-rl-serving-registry-override-path",
            "runtime_data/tmp/pre_pollution_registry.json",
        ],
    )

    rc = mod.main()

    assert rc == 0
    assert captured["runtime_channel"] == "research_demo"
    assert captured["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert captured["current_incumbents_snapshot_override_path"] == "runtime_data/tmp/pre_pollution_snapshot.json"
    assert captured["trader_rl_serving_registry_override_path"] == "runtime_data/tmp/pre_pollution_registry.json"
