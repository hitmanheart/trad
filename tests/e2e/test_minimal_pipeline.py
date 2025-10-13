# tests/e2e/test_minimal_pipeline.py
from __future__ import annotations

import importlib
import os
import random
import time
from pathlib import Path
from typing import Any

import pytest


def _set_seed(seed: int) -> None:
    """固定随机性，确保 E2E 结果可重复�?""
    random.seed(seed)
    try:
        import numpy as np  # type: ignore

        np.random.seed(seed)  # noqa: NPY002
    except Exception:
        # numpy 非必需，缺失不阻断
        pass


def _get_entry_from_env() -> str:
    """
    入口通过环境变量配置�?    E2E_PIPELINE_ENTRY="package.module:func"
    例如：E2E_PIPELINE_ENTRY="quant.pipeline.minimal:run_e2e"
    """
    return os.getenv("E2E_PIPELINE_ENTRY", "").strip()


def _import_callable(dotted: str):
    """
    动态导入形�?'pkg.mod:func' 的可调用对象�?    """
    if ":" not in dotted:
        raise AssertionError("E2E_PIPELINE_ENTRY 必须�?'package.module:func' 形式")
    mod_name, func_name = dotted.split(":", 1)
    mod = importlib.import_module(mod_name)
    fn = getattr(mod, func_name, None)
    assert callable(fn), f"入口函数不可调用：{dotted}"
    return fn


@pytest.mark.e2e
def test_minimal_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    最小闭环目标（与业务无关）�?    - 固定随机种子
    - 执行项目提供�?e2e 入口函数（由环境变量指定�?    - 断言：产物存在、指标有效、trace_id 可追�?    - 支持最小阈值（样本量）与非强制的标准指标键�?    """
    # 1) 固定随机�?    seed = int(os.getenv("E2E_SEED", "1234"))
    _set_seed(seed)

    # 2) 准备可追�?trace_id
    trace_id = f"e2e-{int(time.time())}"
    monkeypatch.setenv("TRACE_ID", trace_id)

    # 3) 获取入口
    entry = _get_entry_from_env()
    if not entry:
        pytest.skip("未设�?E2E_PIPELINE_ENTRY，跳�?E2E（配置后将自动生效）")

    fn = _import_callable(entry)

    # 4) 执行入口；约定入口支�?output_dir=tmp_path，并返回一�?dict
    #    返回字典的约定键�?    #    - artifacts: List[str] 相对�?output_dir 的文件路径列�?    #    - metrics: Dict[str, Any] 指标字典（至少应非空�?    #    - trace_id: 与环境变�?TRACE_ID 一�?    result: dict[str, Any] = fn(output_dir=tmp_path)

    # 5) 合同断言（Contract�?    assert isinstance(result, dict), "E2E 入口返回值应�?dict"
    for k in ("artifacts", "metrics", "trace_id"):
        assert k in result, f"缺少关键返回键：{k}"

    assert result["trace_id"] == trace_id, "trace_id 必须与环境变�?TRACE_ID 一�?

    artifacts: list[str] | tuple[str, ...] = result["artifacts"]
    assert isinstance(artifacts, list | tuple), "artifacts 必须是列�?元组"
    # 允许空列表；若有文件，则必须真实存在�?output_dir
    for rel in artifacts:
        p = (tmp_path / rel).resolve()
        assert p.exists(), f"artifact 不存在：{p}"

    metrics: dict[str, Any] = result["metrics"]
    assert isinstance(metrics, dict) and metrics, "metrics 必须为非空字�?

    # 6) 可选的标准指标键（存在则进行基本合法性检查，不强制全部提供）
    for k in ("samples", "win_rate", "sharpe", "max_drawdown"):
        if k in metrics:
            assert metrics[k] is not None, f"指标 {k} 为空"

    # 7) 最小阈值（通过环境变量配置），默认要求至少 1 个样�?    min_samples = int(os.getenv("E2E_MIN_SAMPLES", "1"))
    samples = int(metrics.get("samples", min_samples))
    assert samples >= min_samples, f"samples={samples} 小于最小阈�?{min_samples}"
