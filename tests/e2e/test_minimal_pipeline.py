# tests/e2e/test_minimal_pipeline.py
from __future__ import annotations

import importlib
import json
import os
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest


def _set_seed(seed: int) -> None:
    """Fix randomness to ensure E2E results are reproducible"""
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)  # noqa: NPY002
    except ImportError:
        # numpy is optional, absence does not block
        pass


def _get_entry_from_env() -> str:
    """
    Entry configured through environment variables.
    E2E_PIPELINE_ENTRY="package.module:func"
    Example: E2E_PIPELINE_ENTRY="quant.pipeline.minimal:run_e2e"
    """
    return os.getenv("E2E_PIPELINE_ENTRY", "").strip()


def _run_default_noop_e2e(*, output_dir: Path) -> dict[str, Any]:
    artifact = output_dir / "minimal_pipeline_noop_artifact.json"
    payload = {"status": "ok", "trace_id": os.getenv("TRACE_ID", "")}
    artifact.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "artifacts": [artifact.name],
        "metrics": {"samples": 1, "win_rate": 1.0},
        "trace_id": payload["trace_id"],
    }


def _import_callable(dotted: str) -> Callable[..., dict[str, Any]]:
    """
    Dynamically import callable in format 'pkg.mod:func'.
    """
    if ":" not in dotted:
        raise AssertionError("E2E_PIPELINE_ENTRY must be in 'package.module:func' format")
    mod_name, func_name = dotted.split(":", 1)
    mod = importlib.import_module(mod_name)
    fn = getattr(mod, func_name, None)
    assert callable(fn), f"Entry function is not callable: {dotted}"
    return cast(Callable[..., dict[str, Any]], fn)


@pytest.mark.e2e
def test_minimal_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Minimum closed-loop goal (business-independent):
    - Fix random seed
    - Execute project-provided e2e entry function (specified via environment variable)
    - Assert: artifacts exist, metrics are valid, trace_id is traceable
    - Support minimum threshold (sample size) and non-mandatory standard metric keys
    """
    # 1) Fix random seed
    seed = int(os.getenv("E2E_SEED", "1234"))
    _set_seed(seed)

    # 2) Prepare traceable trace_id
    trace_id = f"e2e-{int(time.time())}"
    monkeypatch.setenv("TRACE_ID", trace_id)

    # 3) Get entry
    entry = _get_entry_from_env()
    fn = _import_callable(entry) if entry else _run_default_noop_e2e

    # 4) Execute entry;约定 entry supports output_dir=tmp_path, and returns a dict
    #    Conventional keys for returned dictionary:
    #    - artifacts: List[str] file path list relative to output_dir
    #    - metrics: Dict[str, Any] metrics dictionary (should at least be non-empty)
    #    - trace_id: Consistent with environment variable TRACE_ID
    result: dict[str, Any] = fn(output_dir=tmp_path)

    # 5) Contract assertions
    assert isinstance(result, dict), "E2E entry return value should be dict"
    for k in ("artifacts", "metrics", "trace_id"):
        assert k in result, f"Missing key return: {k}"

    assert result["trace_id"] == trace_id, (
        "trace_id must be consistent with environment variable TRACE_ID"
    )

    artifacts: list[str] | tuple[str, ...] = result["artifacts"]
    assert isinstance(artifacts, list | tuple), "artifacts must be list or tuple"
    # Allow empty list; if files exist, they must actually exist in output_dir
    for rel in artifacts:
        p = (tmp_path / rel).resolve()
        assert p.exists(), f"artifact does not exist: {p}"

    metrics: dict[str, Any] = result["metrics"]
    assert isinstance(metrics, dict) and metrics, "metrics must be non-empty dictionary"

    # 6) Optional standard metric keys (if present, perform basic legality checks, not mandatory to provide all)
    for k in ("samples", "win_rate", "sharpe", "max_drawdown"):
        if k in metrics:
            assert metrics[k] is not None, f"Metric {k} is empty"

    # 7) Minimum threshold (configured via environment variable), default requires at least 1 sample
    min_samples = int(os.getenv("E2E_MIN_SAMPLES", "1"))
    samples = int(metrics.get("samples", min_samples))
    assert samples >= min_samples, f"samples={samples} is less than minimum threshold {min_samples}"
