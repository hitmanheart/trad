import pytest

from core.audit import audit_logger
from core.data.data_update_service import DataUpdateService

# ------------------------------- 测试替身与夹具 -------------------------------


class _DummyConfigManager:
    """瘦身版的 ConfigManager，仅提供 get_config"""

    def __init__(self, conf: dict):
        self._conf = conf

    def get_config(self) -> dict:
        return self._conf


class _DummySystemStatus:
    """收集 set_data_loading_status 的入参，便于断言进度与上下文"""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def set_data_loading_status(
        self,
        status: str,
        progress: int,
        message: str,
        data_type: str,
        start_date: str,
        end_date: str,
        total_stocks: int,
        completed_stocks: int,
        total_tasks: int,
        completed_tasks: int,
        start_time: str,
        symbols: list[str],
    ) -> None:
        # 仅记录，不做任何业务
        self.calls.append(
            {
                "status": status,
                "progress": progress,
                "message": message,
                "data_type": data_type,
                "start_date": start_date,
                "end_date": end_date,
                "total_stocks": total_stocks,
                "completed_stocks": completed_stocks,
                "total_tasks": total_tasks,
                "completed_tasks": completed_tasks,
                "start_time": start_time,
                "symbols": symbols,
            }
        )


@pytest.fixture()
def service(monkeypatch):
    """
    构造可控的 DataUpdateService 实例：
    - 禁用业务缓存 (enable_biz_cache=False)，避免访问外部缓存
    - 提供最小依赖对象（仅满足 DataUpdateService 的属性访问需求）
    - 使用 monkeypatch 捕获审计日志与并行执行的调用参数
    """
    cfg = {
        "enable_biz_cache": False,
        "data_sources": {"tushare": {"max_workers": 2}},
        "data_download": {"lightweight_cache": {"max_workers": 2}},
    }
    cm = _DummyConfigManager(cfg)

    class _DummyDSM:
        def __init__(self):
            self.data_loader = object()

    dsm = _DummyDSM()
    data_cache = object()
    sys_status = _DummySystemStatus()
    svc = DataUpdateService(
        config_manager=cm, data_source_manager=dsm, data_cache=data_cache, system_status=sys_status
    )

    # 捕获审计日志
    audited: list[tuple[str, str, dict, str]] = []

    def _fake_log(stage: str, event: str, data: dict, trace_id: str | None = None) -> str:
        audited.append((stage, event, data, trace_id or ""))
        # 返回 trace_id 以模拟真实行为
        return trace_id or ""

    monkeypatch.setattr(audit_logger, "log", _fake_log, raising=True)

    # 捕获 _parallel_update 的调用参数，避免真实执行
    parallel_calls: list[dict] = []

    def _fake_parallel_update(
        self,
        stocks: list[str],
        start_date: str,
        end_date: str,
        max_workers: int,
        progress_ctx: dict,
        tasks_to_run: list[tuple[str, str, str]],
        total_tasks: int,
        completed_tasks_at_start: int,
        data_type: str = "historical",
    ) -> None:
        parallel_calls.append(
            {
                "stocks": stocks,
                "start_date": start_date,
                "end_date": end_date,
                "max_workers": max_workers,
                "progress_ctx": progress_ctx,
                "tasks_to_run": list(tasks_to_run),
                "total_tasks": total_tasks,
                "completed_tasks_at_start": completed_tasks_at_start,
                "data_type": data_type,
            }
        )
        return None

    monkeypatch.setattr(DataUpdateService, "_parallel_update", _fake_parallel_update, raising=True)
    return svc, audited, parallel_calls, sys_status


def _make_plan() -> dict[str, list[dict[str, str]]]:
    """固定的下载计划，便于断言 tasks_to_run 的顺序与边界"""
    return {
        "000001.SZ": [
            {"start": "2024-01-02", "end": "2024-01-05"},
            {"start": "2024-01-08", "end": "2024-01-09"},
        ],
        "000002.SZ": [
            {"start": "2024-01-03", "end": "2024-01-04"},
        ],
    }


# ------------------------------- 测试用例 -------------------------------


def test_execute_plan_basic_and_audit(service, monkeypatch):
    svc, audited, parallel_calls, sys_status = service
    # 无断点：返回 None 即可
    monkeypatch.setattr(
        DataUpdateService, "_load_progress_breakpoint", lambda self, key: None, raising=True
    )
    plan = _make_plan()
    ok = svc.execute_plan(plan, trace_id="TRACE-XYZ")
    assert ok is True
    # 验证 _parallel_update 被调用一次
    assert len(parallel_calls) == 1
    call = parallel_calls[0]
    assert call["stocks"] == ["000001.SZ", "000002.SZ"]  # 排序后的唯一股票
    assert call["start_date"] == "2024-01-02"
    assert call["end_date"] == "2024-01-09"
    # 进度上下文（进度键契约）
    assert call["progress_ctx"] == {
        "scope": "execute_plan",
        "start": "2024-01-02",
        "end": "2024-01-09",
    }
    # 所有任务（无断点裁剪）
    assert call["total_tasks"] == 3
    assert call["completed_tasks_at_start"] == 0
    assert call["tasks_to_run"] == [
        ("000001.SZ", "2024-01-02", "2024-01-05"),
        ("000001.SZ", "2024-01-08", "2024-01-09"),
        ("000002.SZ", "2024-01-03", "2024-01-04"),
    ]
    # 审计日志 before/after，trace_id 一致
    events = audited
    assert len(events) == 2
    assert events[0][0] == "data_update_service" and events[0][1] == "before_execute_plan"
    assert events[1][0] == "data_update_service" and events[1][1] == "after_execute_plan"
    assert events[0][3] == "TRACE-XYZ" and events[1][3] == "TRACE-XYZ"
    # SystemStatus 初始进度 0%（0/3）
    assert sys_status.calls, "SystemStatus 未被更新"
    first_status = sys_status.calls[0]
    assert first_status["completed_tasks"] == 0
    assert first_status["total_tasks"] == 3
    assert first_status["start_date"] == "2024-01-02"
    assert first_status["end_date"] == "2024-01-09"
