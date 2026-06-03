"""
文件路径：tests/test_app_strategy_generation_entrypoint.py
文件名：test_app_strategy_generation_entrypoint.py
文件职责：
- 验证历史 `--generate-strategy` 入口已显式退役；
- 防止旧 HPO 断链入口继续伪装成可用正式能力。
"""

from __future__ import annotations

from argparse import Namespace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def _load_app_module():
    path = Path(__file__).resolve().parents[1] / "app.py"
    spec = spec_from_file_location("trad_app_entrypoint", path)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_start_strategy_generation_returns_fail_fast_for_retired_hpo_entrypoint() -> None:
    app_module = _load_app_module()
    args = Namespace(
        strategy_config="default",
        hpo_config="default",
        population_size=20,
        top_k=3,
    )

    rc = app_module.start_strategy_generation(args)

    assert rc == 1
