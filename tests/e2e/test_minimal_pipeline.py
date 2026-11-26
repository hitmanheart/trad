# tests/e2e/test_minimal_pipeline.py
from __future__ import annotations

import importlib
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
    import numpy as np

    np.random.seed(seed)  # noqa: NPY002


def _get_entry_from_env() -> str:
    """
    Entry configured through environment variables.
    E2E_PIPELINE_ENTRY="package.module:func"
    Example: E2E_PIPELINE_ENTRY="quant.pipeline.minimal:run_e2e"
    """
    return os.getenv("E2E_PIPELINE_ENTRY", "").strip()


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
    - Require at least one non-empty file under output_dir, a measured sample count, and a matching trace_id
    - Apply the configured sample threshold and check optional standard metrics
    """
    entry = _get_entry_from_env()
    if not entry:
        pytest.skip("E2E_PIPELINE_ENTRY is not configured; no real end-to-end entry is available")

    min_samples = int(os.getenv("E2E_MIN_SAMPLES", "1"))
    assert min_samples >= 1, "E2E_MIN_SAMPLES must be at least 1"

    seed = int(os.getenv("E2E_SEED", "1234"))
    _set_seed(seed)

    trace_id = f"e2e-{int(time.time())}"
    monkeypatch.setenv("TRACE_ID", trace_id)

    fn = _import_callable(entry)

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

    artifacts = result["artifacts"]
    assert isinstance(artifacts, list | tuple) and artifacts, "artifacts must list generated files"
    output_root = tmp_path.resolve()
    has_nonempty_artifact = False
    for rel in artifacts:
        assert isinstance(rel, str) and rel and not Path(rel).is_absolute(), (
            f"artifact path must be relative to output_dir: {rel!r}"
        )
        artifact_path = (output_root / rel).resolve()
        assert artifact_path.is_relative_to(output_root) and artifact_path.is_file(), (
            f"artifact must be a file under output_dir: {rel!r}"
        )
        has_nonempty_artifact = has_nonempty_artifact or artifact_path.stat().st_size > 0
    assert has_nonempty_artifact, "at least one artifact must be non-empty"

    metrics: dict[str, Any] = result["metrics"]
    assert isinstance(metrics, dict) and metrics, "metrics must be non-empty dictionary"

    # 6) Optional standard metric keys (if present, perform basic legality checks, not mandatory to provide all)
    for k in ("win_rate", "sharpe", "max_drawdown"):
        if k in metrics:
            assert metrics[k] is not None, f"Metric {k} is empty"

    samples = metrics.get("samples")
    assert type(samples) is int, "metrics.samples must report a measured integer count"
    assert samples >= min_samples, f"samples={samples} is less than minimum threshold {min_samples}"
