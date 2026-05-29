"""
文件路径：tests/unit/test_read_redis_readout_cache_status_cli.py
文件名：test_read_redis_readout_cache_status_cli.py
文件职责：验证 Redis readout cache 只读诊断 CLI 的摘要与 JSON 输出。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/read_redis_readout_cache_status.py")
    spec = importlib.util.spec_from_file_location("read_redis_readout_cache_status", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_report() -> dict[str, Any]:
    return {
        "status": "ok",
        "source": "redis_readout_cache_probe",
        "catalog_pattern": "trad:readout_cache_v1:catalog_ui_model:*",
        "summary": {
            "entry_count": 2,
            "hit_count": 1,
            "miss_count": 1,
            "invalid_json_count": 0,
        },
        "entries": [
            {
                "key": "trad:readout_cache_v1:context_hub_index",
                "exists": True,
                "ttl_seconds": 30,
                "json_ok": True,
                "payload_type": "dict",
            },
            {
                "key": "trad:readout_cache_v1:trad_data_asset_index",
                "exists": False,
                "ttl_seconds": -2,
                "json_ok": False,
                "payload_type": "-",
            },
        ],
    }


def test_read_redis_readout_cache_status_cli_prints_summary(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    monkeypatch.setattr(module, "probe_readout_cache_keys", lambda **_kwargs: _fake_report())

    code = module.main(["--catalog-limit", "3"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "redis_readout_cache_status ok" in captured
    assert "summary entries=2 hits=1 misses=1 invalid_json=0" in captured
    assert "trad:readout_cache_v1:context_hub_index exists=True ttl=30 json_ok=True" in captured


def test_read_redis_readout_cache_status_cli_json(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    monkeypatch.setattr(module, "probe_readout_cache_keys", lambda **_kwargs: _fake_report())

    code = module.main(["--json"])
    captured = capsys.readouterr().out

    assert code == 0
    assert json.loads(captured)["summary"]["hit_count"] == 1
