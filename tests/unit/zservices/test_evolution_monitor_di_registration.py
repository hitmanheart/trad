"""
文件路径：tests/unit/zservices/test_evolution_monitor_di_registration.py
文件名：test_evolution_monitor_di_registration.py
主要职责：回归保护：Web/UI 依赖的 `evolution_monitor` 必须可通过 DI/ServiceLocator 获取（不再出现“未注册”导致页面空态/报错）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest

from bootstrap_app_services import register_zservices_adapters
from zinfra.di.bootstrap import reset_container
from zinfra.di.container import Container


def test_evolution_monitor_registered_in_container() -> None:
    reset_container()
    container = Container.get_instance()
    register_zservices_adapters(container)

    svc = cast(Any, container.resolve("evolution_monitor"))
    assert svc is not None
    assert hasattr(svc, "get_evolution_summary")
    assert callable(svc.get_evolution_summary)


def test_trading_plan_offline_eval_can_record_to_evolution_monitor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: TRADING_PLAN_OFFLINE_EVAL writes facts-only metrics into evolution_monitor SSOT.

    关键约束：
    - 写入必须不依赖 Web/DI 的 ServiceLocator 注册（避免“调度进程里未注册导致空态”）。
    - 写入目标是本地 SSOT 文件：runtime_data/evolution_monitor_history.json
    """
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
        DataUpdateSchedulerTrainingMixin,
    )

    # 将 CWD 切到 tmp_path，避免污染仓库内 runtime_data
    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    last = tmp_path / "trading_plan_offline_eval_last.json"
    last.write_text(
        """
{
  "window_end": "2026-01-08",
  "generated_at": "2026-01-09T00:00:00+00:00",
  "results": {
    "stable__60": {"candidate": {"metrics": {"success": true, "total_return": 0.1, "sharpe_ratio": 1.1}}},
    "trend__60": {"candidate": {"metrics": {"success": true, "total_return": 0.2, "sharpe_ratio": 1.2}}},
    "opportunistic__60": {"candidate": {"metrics": {"success": true, "total_return": 0.3, "sharpe_ratio": 1.3}}},
    "explorer__60": {"candidate": {"metrics": {"success": true, "total_return": 0.4, "sharpe_ratio": 1.4}}}
  }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    m = DataUpdateSchedulerTrainingMixin()
    diag = m._try_record_offline_eval_to_evolution_monitor(
        trace_id="t",
        offline_eval_last_path=last,
        preferred_horizon=60,
    )
    assert diag.get("recorded") is True
    assert diag.get("generation") == 20260108

    hist = tmp_path / "runtime_data" / "evolution_monitor_history.json"
    assert hist.exists()
    raw = hist.read_text(encoding="utf-8")
    assert "performance_archive" in raw
    # 至少 4 个 trader 记录写入（stable/trend/opportunistic/explorer）
    assert raw.count('\"trader_type\"') >= 4
