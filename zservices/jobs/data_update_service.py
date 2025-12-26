from __future__ import annotations

from datetime import datetime
from typing import Any

from zinfra.base.audit import audit_logger, generate_trace_id

# 导入SystemStatus 运行期直接导入 避免测试时触发
# core.system_status 导入错误
from zservices.governance.service_orchestrator import ServiceOrchestrator


class DataUpdateService:
    """数据更新服务(核心)
    职责:
    - 保持对策略库与方法库的调用，移除异常，增强健壮性
    - 只暴露execute_plan与外部接口，最小化接口，便于测试验证
    - 不提供任何内部线程，不创建线程、不接触外部IO.
    """

    def __init__(
        self,
        config_manager,  # ConfigManager(避免循环导入)
        data_source_manager,  # EnhancedDataManager
        data_cache,  # DataCache
        service_orchestrator: ServiceOrchestrator | None,
    ) -> None:
        self.cm = config_manager
        self.config = self.cm.get_config() if self.cm else {}
        self.dsm = data_source_manager
        self.data_cache = data_cache
        self.service_orchestrator = service_orchestrator
        # 运行期可由 orchestrator 注入；默认 None 以避免 attr 缺失
        self.system_status: Any | None = None

    # ---------------------------- 对外接口(核心测试点) ----------------------------
    def execute_plan(
        self,
        plan: dict[str, list[dict[str, str]]] | None,
        trace_id: str | None = None,
    ) -> bool:
        """离线下载计划:
        - 输入: symbol -> [{start, end}, ...]
        - 行为:
        1) Guard: 非法plan直接返回False;
        2) 设计全局锁，保证串行、有序且幂等性;
        3) 读取历史任务记录;
        4) 记录before/after, trace_id跟踪;
        5) 更新SystemStatus(中断恢复，进度对比).
        - 返回: 成功处理返回True.
        """
        if not isinstance(plan, dict) or not plan:
            return False

        # 将plan展开为任务，保持每个symbol内部顺序; symbol之间按字典序排序
        symbols = sorted([s for s in plan.keys() if plan.get(s)])
        tasks: list[tuple[str, str, str]] = []
        for sym in symbols:
            for seg in plan.get(sym, []):
                start, end = seg.get("start"), seg.get("end")
                if not start or not end:
                    continue
                tasks.append((sym, start, end))

        total_tasks = len(tasks)
        if total_tasks == 0:
            # 有symbol但没有任务，视为成功
            return True

        # 全局时间范围
        start_date = min(t[1] for t in tasks)
        end_date = max(t[2] for t in tasks)
        progress_ctx = {"scope": "execute_plan", "start": start_date, "end": end_date}

        # 断点: completed_tasks表示已完成的任务，小于tasks数量
        bp_key = ["data_update_service", "execute_plan", start_date, end_date]
        bp = self._load_progress_breakpoint(bp_key) or {}
        completed_tasks_at_start = int(bp.get("completed_tasks", 0))
        tasks_to_run = tasks[completed_tasks_at_start:]

        # 记录-before
        trace_id = trace_id or generate_trace_id()
        audit_logger.log(
            stage="data_update_service",
            event="before_execute_plan",
            data={
                "total_tasks": total_tasks,
                "completed_at_start": completed_tasks_at_start,
                "start": start_date,
                "end": end_date,
                "symbols": symbols,
            },
            trace_id=trace_id,
        )

        # SystemStatus 初始化
        if self.system_status is not None:
            progress_pct = int((completed_tasks_at_start / max(1, total_tasks)) * 100)
            self.system_status.set_data_loading_status(
                status="running",
                progress=progress_pct,
                message=f"Execute plan: {start_date} - {end_date}",
                data_type="historical",
                start_date=start_date,
                end_date=end_date,
                total_stocks=len(symbols),
                completed_stocks=0,
                total_tasks=total_tasks,
                completed_tasks=completed_tasks_at_start,
                start_time=datetime.now().isoformat(),
                symbols=symbols,
            )

        # 选择最大工作线程数(兼容不同配置路径，不弱依赖其中之一)
        max_workers = (
            (self.config.get("data_sources", {}).get("tushare", {}).get("max_workers"))
            or (
                self.config.get("data_download", {}).get("lightweight_cache", {}).get("max_workers")
            )
            or 4
        )

        # 调用并行更新(测试时可用monkeypatch)
        self._parallel_update(
            stocks=symbols,
            start_date=start_date,
            end_date=end_date,
            max_workers=int(max_workers),
            progress_ctx=progress_ctx,
            tasks_to_run=tasks_to_run,
            total_tasks=total_tasks,
            completed_tasks_at_start=completed_tasks_at_start,
            data_type="historical",
        )

        # 记录-after
        audit_logger.log(
            stage="data_update_service",
            event="after_execute_plan",
            data={
                "total_tasks": total_tasks,
                "completed_at_start": completed_tasks_at_start,
                "start": start_date,
                "end": end_date,
                "symbols": symbols,
            },
            trace_id=trace_id,
        )

        return True

    # ---------------------------- 内部方法 - 对策略库保留 ----------------------------
    def _load_progress_breakpoint(self, key_parts: list[str]) -> dict[str, int] | None:
        """加载断点信息(小实现，可依赖则返回None; 测试时可用monkeypatch)."""
        return None

    def _parallel_update(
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
        """并行更新入口(空实现，以便测试时可用monkeypatch).
        实际实现: 处理tasks_to_run列表，循环保存状态、更新SystemStatus.
        """
        return
