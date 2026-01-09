"""
文件路径：tests/unit/zservices/test_evolution_monitor_di_registration.py
文件名：test_evolution_monitor_di_registration.py
主要职责：回归保护：Web/UI 依赖的 `evolution_monitor` 必须可通过 DI/ServiceLocator 获取（不再出现“未注册”导致页面空态/报错）。
"""

from __future__ import annotations

from bootstrap_app_services import register_zservices_adapters
from zinfra.di.bootstrap import reset_container
from zinfra.di.container import Container


def test_evolution_monitor_registered_in_container() -> None:
    reset_container()
    container = Container.get_instance()
    register_zservices_adapters(container)

    svc = container.resolve("evolution_monitor")
    assert svc is not None
    assert hasattr(svc, "get_evolution_summary")
    assert callable(getattr(svc, "get_evolution_summary"))


def test_trading_plan_offline_eval_can_record_to_evolution_monitor(tmp_path, monkeypatch) -> None:
    """Regression: TRADING_PLAN_OFFLINE_EVAL writes facts-only metrics into evolution_monitor."""
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
        DataUpdateSchedulerTrainingMixin,
    )

    class _StubEvolutionMonitor:
        def __init__(self) -> None:
            self.calls: list[tuple[str, int, dict]] = []

        def record_generation_performance(self, trader_type, generation, performance_record) -> None:
            self.calls.append((str(trader_type), int(generation), dict(performance_record)))

    class _StubServiceLocator:
        def __init__(self, evo) -> None:
            self._evo = evo

        def try_get(self, service_type, name=None):
            _ = name
            if str(service_type) == "evolution_monitor":
                return self._evo
            return None

    evo = _StubEvolutionMonitor()

    # Patch the global ServiceLocator getter used by the helper.
    from zinfra.di import service_locator as sl_mod

    monkeypatch.setattr(sl_mod, "get_service_locator", lambda: _StubServiceLocator(evo))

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
    assert len(evo.calls) == 4
