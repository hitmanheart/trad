"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py
文件名：scheduler_selection_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""


from zinfra.logging import get_logger

"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""


import datetime
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from pandas import DataFrame

    from .context_utils import CompletedTaskLike
    from .scheduler_d1d2_evidence_check import _D1D2EvidenceCheckScheduler
    from .scheduler_trader_plan_export import _SchedulerLike as _TraderPlanExportSchedulerLike
    from .scheduler_trading_account_reset import _TradingAccountResetScheduler

from zservices.trading.trading_plan_generation_shared import (
    formal_team_plan_file_candidates,
    resolve_current_formal_team_plan_path,
)

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .defaults import (
    DEFAULT_SIGNAL_OUTPUT_DIR,
)
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType

logger = get_logger(__name__)
JsonDict = dict[str, object]

SIGNAL_GENERATION_AS_OF_DATE_RESOLUTION_EXCEPTIONS = (
    ImportError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
SIGNAL_GENERATION_PLAN_LOAD_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError)
SIGNAL_GENERATION_TRADE_GATE_PREVIEW_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
SIGNAL_GENERATION_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}



def _build_trade_gate_post_signal_paths(
    *,
    output_dir: str,
    workflow_id: str,
    as_of_date: str,
) -> dict[str, Path]:
    safe_workflow_id = workflow_id or "daily_workflow"
    filename = f"{safe_workflow_id}_trade_gate_post_signal.json"
    history_filename = f"{as_of_date}_{safe_workflow_id}_trade_gate_post_signal.json"

    out_dir = Path(output_dir)
    runtime_latest = out_dir / filename
    runtime_history = out_dir / "trade_gate_post_signal_history" / history_filename

    if out_dir.is_absolute():
        return {
            "runtime_latest": runtime_latest,
            "runtime_history": runtime_history,
        }

    cache_latest = Path("cache") / out_dir / filename
    cache_history = (
        Path("cache")
        / out_dir
        / "trade_gate_post_signal_history"
        / history_filename
    )
    return {
        "runtime_latest": runtime_latest,
        "runtime_history": runtime_history,
        "cache_latest": cache_latest,
        "cache_history": cache_history,
    }


class DataUpdateSchedulerSelectionMixin:
    if TYPE_CHECKING:
        completed_tasks: Mapping[str, CompletedTaskLike]

        def _json_safe(self, payload: object) -> object: ...

        def _write_json(self, path: Path, payload: object) -> None: ...

    def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行智能选股任务（入口保持不变；逻辑已拆分到 scheduler_stock_selection）。"""
        from .scheduler_stock_selection import execute_stock_selection

        return execute_stock_selection(self, task, trace_id)

    def _persist_stock_selection_snapshot(
        self,
        *,
        runtime_dir: Path,
        as_of_date: str,
        payload: Mapping[str, object],
        update_latest: bool = True,
        history_suffix: str | None = None,
    ) -> dict[str, str]:
        """Persist selection snapshot (runtime_data + cache/runtime_data) for offline replay.

        注意：仅增加可观测性，不改变生产决策语义。
        """
        safe_payload = self._json_safe(payload)

        runtime_latest = runtime_dir / "stock_selection_by_trader.json"
        history_filename = f"{as_of_date}_stock_selection_by_trader.json"
        if history_suffix:
            history_filename = f"{as_of_date}_stock_selection_by_trader__{history_suffix}.json"
        runtime_history = runtime_dir / "stock_selection_history" / history_filename

        # cache/runtime_data 与 runtime_data 并行双写，便于容器挂载/只读场景回放兜底
        cache_runtime_dir = runtime_dir.parent / "cache" / "runtime_data"
        cache_latest = cache_runtime_dir / "stock_selection_by_trader.json"
        cache_history = cache_runtime_dir / "stock_selection_history" / history_filename

        self._write_json(runtime_history, safe_payload)
        self._write_json(cache_history, safe_payload)
        if update_latest:
            self._write_json(runtime_latest, safe_payload)
            self._write_json(cache_latest, safe_payload)

        return {
            "runtime_latest": str(runtime_latest).replace("\\", "/"),
            "runtime_history": str(runtime_history).replace("\\", "/"),
            "cache_latest": str(cache_latest).replace("\\", "/"),
            "cache_history": str(cache_history).replace("\\", "/"),
            "latest_updated": "true" if update_latest else "false",
            "history_suffix": str(history_suffix or ""),
        }

    def persist_stock_selection_snapshot(
        self,
        *,
        runtime_dir: Path,
        as_of_date: str,
        payload: Mapping[str, object],
        update_latest: bool = True,
        history_suffix: str | None = None,
    ) -> dict[str, str]:
        """Persist selection snapshot through the scheduler public surface."""
        return self._persist_stock_selection_snapshot(
            runtime_dir=runtime_dir,
            as_of_date=as_of_date,
            payload=payload,
            update_latest=update_latest,
            history_suffix=history_suffix,
        )

    @staticmethod
    def _dedup_keep_order(items: list[str]) -> list[str]:
        return dedup_keep_order(items)

    def _resolve_stock_selection_for_downstream_tasks(
        self,
        task: DataUpdateTask,
        *,
        expected_task_type: DataUpdateTaskType,
    ) -> tuple[JsonDict, JsonDict]:
        """在 daily_workflow 场景下，从已完成任务中回填上游 metadata。"""
        selection_meta = _as_dict(task.metadata.get("stock_selection"))
        selection_by_trader = _as_dict(task.metadata.get("stock_selection_by_trader"))

        if selection_meta or selection_by_trader:
            return selection_meta, selection_by_trader

        workflow_id = task.metadata.get("workflow_id")
        if not workflow_id:
            return selection_meta, selection_by_trader

        completed_meta = find_completed_task_metadata(
            self.completed_tasks,
            workflow_id=str(workflow_id),
            task_type=expected_task_type,
        )
        if completed_meta:
            selection_meta = _as_dict(completed_meta.get("stock_selection"))
            selection_by_trader = _as_dict(completed_meta.get("stock_selection_by_trader"))

        return selection_meta, selection_by_trader

    def _write_signal_files(
        self,
        df: "DataFrame",
        *,
        output_dir: str,
        filename_base: str,
        as_of_date: str,
        gov_grade: str | None,
        gov_cap: float | None,
    ) -> tuple[str, str | None, str, str | None]:
        output_path = os.path.join(output_dir, f"{filename_base}.csv")
        df.to_csv(output_path, index=False, encoding="utf-8")

        # 写入带日期的历史快照，支撑离线对照/回放（不影响默认消费者路径）
        history_dir = os.path.join(output_dir, "signals_history")
        os.makedirs(history_dir, exist_ok=True)
        output_history_path = os.path.join(history_dir, f"{as_of_date}_{filename_base}.csv")
        df.to_csv(output_history_path, index=False, encoding="utf-8")

        governed_output_path: str | None = None
        governed_history_path: str | None = None
        if gov_grade is not None and gov_cap is not None and "position_size" in df.columns:
            governed_df = df.copy()
            governed_df["position_size_governed"] = governed_df["position_size"] * gov_cap
            governed_output_path = os.path.join(output_dir, f"{filename_base}_governed.csv")
            governed_df.to_csv(governed_output_path, index=False, encoding="utf-8")
            governed_history_path = os.path.join(
                history_dir,
                f"{as_of_date}_{filename_base}_governed.csv",
            )
            governed_df.to_csv(governed_history_path, index=False, encoding="utf-8")
        return output_path, governed_output_path, output_history_path, governed_history_path

    def _signals_df_from_plan(self, *, full_plan: Mapping[str, object], as_of_date: str) -> "DataFrame":
        from zservices.trading.signal_generation_service import (
            export_signals_dataframe_from_trading_plan,
        )

        return export_signals_dataframe_from_trading_plan(
            full_plan=full_plan,
            analysis_date=str(as_of_date),
        )

    def _export_per_trader_signal_files(
        self,
        *,
        plan_dir: str,
        output_dir: str,
        base_name: str,
        as_of_date: str,
        gov_grade: str | None,
        gov_cap: float | None,
        trace_id: str,
    ) -> JsonDict:
        signal_by_trader: JsonDict = {}
        if not os.path.isdir(plan_dir):
            return signal_by_trader

        for name in sorted(os.listdir(plan_dir)):
            if not (name.startswith("trading_plan_") and name.endswith(".json")):
                continue
            if name in formal_team_plan_file_candidates(include_baseline=True):
                continue
            if name.startswith("trading_plan_baseline_") or name.startswith("trading_plan_governed_"):
                continue
            tr_type = name[len("trading_plan_") : -len(".json")]
            if not tr_type:
                continue
            plan_path = os.path.join(plan_dir, name)
            try:
                with open(plan_path, encoding="utf-8") as f:
                    per_plan = json.load(f)
            except SIGNAL_GENERATION_PLAN_LOAD_EXCEPTIONS as exc:
                logger.warning(
                    "[%s] 加载 trader 计划失败，将跳过信号导出: %s: %s",
                    trace_id,
                    plan_path,
                    exc,
                    exc_info=True,
                )
                continue

            df = self._signals_df_from_plan(full_plan=per_plan, as_of_date=as_of_date)
            (
                per_path,
                per_governed,
                per_history_path,
                per_governed_history_path,
            ) = self._write_signal_files(
                df,
                output_dir=output_dir,
                filename_base=f"{base_name}_{tr_type}",
                as_of_date=as_of_date,
                gov_grade=gov_grade,
                gov_cap=gov_cap,
            )
            per_meta: JsonDict = {
                "generated": True,
                "plan_path": str(plan_path).replace("\\", "/"),
                "output_path": per_path,
                "output_history_path": per_history_path,
                "signal_count": int(len(df)),
            }
            if per_governed is not None:
                per_meta["governed_output_path"] = per_governed
            if per_governed_history_path is not None:
                per_meta["governed_output_history_path"] = per_governed_history_path
            if per_governed is not None and gov_grade is not None and gov_cap is not None:
                per_meta["governance"] = {
                    "grade": str(gov_grade),
                    "cap_factor": float(gov_cap),
                    "governed_output_path": str(per_governed),
                }
            signal_by_trader[str(tr_type)] = per_meta
        return signal_by_trader

    def _write_trade_gate_post_signal_preview(
        self,
        *,
        task: DataUpdateTask,
        signals_df: "DataFrame",
        selected_symbols: list[str],
        output_dir: str,
        workflow_id: object,
        as_of_date: str,
        output_path: str,
        output_history_path: str,
        governed_output_path: str | None,
        governed_history_path: str | None,
        gov_grade: str | None,
        gov_cap: float | None,
        trace_id: str,
    ) -> None:
        try:
            from zservices.trading.trade_gate_service import get_trade_gate_service_factory

            workflow_id_str = str(workflow_id or "daily_workflow")
            gate_paths = _build_trade_gate_post_signal_paths(
                output_dir=str(output_dir),
                workflow_id=workflow_id_str,
                as_of_date=str(as_of_date),
            )
            pos = (
                signals_df["position_size"].astype("float64")
                if "position_size" in signals_df.columns
                else None
            )
            gross_exposure = float(pos.abs().sum()) if pos is not None else None
            max_abs_position = float(pos.abs().max()) if pos is not None else None

            signals_summary: JsonDict = {
                "as_of_date": str(as_of_date),
                "workflow_id": workflow_id_str,
                "signal_count": int(len(signals_df)),
                "unique_symbols": int(signals_df["symbol"].nunique())
                if "symbol" in signals_df.columns
                else int(len(selected_symbols)),
                "gross_exposure": gross_exposure,
                "max_abs_position_size": max_abs_position,
                "artifacts": {
                    "signals_csv": str(output_path),
                    "signals_csv_history": str(output_history_path),
                    "signals_governed_csv": str(governed_output_path)
                    if governed_output_path is not None
                    else None,
                    "signals_governed_csv_history": str(governed_history_path)
                    if governed_history_path is not None
                    else None,
                },
            }
            if gov_grade is not None and gov_cap is not None and governed_output_path is not None:
                signals_summary["governance"] = {
                    "grade": str(gov_grade),
                    "cap_factor": float(gov_cap),
                    "governed_output_path": str(governed_output_path),
                }

            service = get_trade_gate_service_factory().create(gate_version_id="gate_v1_preview")
            decision = service.decide(
                as_of_date=str(as_of_date),
                trader_type=str(task.metadata.get("primary_trader_type") or "default"),
                selected_symbols=list(selected_symbols),
                signals_summary=signals_summary,
                trace_id=str(trace_id),
                workflow_id=workflow_id_str,
            )
            payload = self._json_safe(
                {
                    "trade_gate_post_signal": decision,
                    "signals_summary": signals_summary,
                }
            )
            self._write_json(gate_paths["runtime_latest"], payload)
            self._write_json(gate_paths["runtime_history"], payload)
            if "cache_latest" in gate_paths:
                self._write_json(gate_paths["cache_latest"], payload)
            if "cache_history" in gate_paths:
                self._write_json(gate_paths["cache_history"], payload)

            task.metadata["trade_gate_post_signal"] = {
                "generated": True,
                "gate_version_id": "gate_v1_preview",
                "output_path": str(gate_paths["runtime_latest"]).replace("\\", "/"),
                "history_path": str(gate_paths["runtime_history"]).replace("\\", "/"),
                "cache_output_path": str(gate_paths.get("cache_latest", "")).replace("\\", "/")
                if "cache_latest" in gate_paths
                else None,
                "cache_history_path": str(gate_paths.get("cache_history", "")).replace("\\", "/")
                if "cache_history" in gate_paths
                else None,
            }
        except SIGNAL_GENERATION_TRADE_GATE_PREVIEW_EXCEPTIONS as exc:  # pragma: no cover - 防御性兜底（但禁止静默）
            logger.warning(
                "[%s] 写入 trade_gate_post_signal 预览事实失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            task.metadata["trade_gate_post_signal"] = {
                "generated": False,
                "gate_version_id": "gate_v1_preview",
                "error": str(exc),
            }

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行交易信号生成任务。

        当前版本：
        - 从已落盘的 TraderPlan（team default + per-trader artifacts）导出信号 CSV；
        - 将信号写入配置路径（CSV 文件，供 UI/审计/离线对照回放）；
        - 输出 TradeGate v1 preview（post-signal）事实，不改变交易行为。

        设计约束：
        - 禁止在此任务内把候选列表等权变交易语义；
        - 信号 CSV 必须来自 canonical 计划落盘事实（`reports/trader_plans/...`）。
        """
        try:
            import os

            logger.info("[%s] 开始交易信号生成任务...", trace_id)

            requested_as_of_date = str(task.metadata.get("as_of_date") or datetime.date.today().isoformat())
            as_of_date: str = str(requested_as_of_date)
            workflow_id = str(task.metadata.get("workflow_id") or "daily_workflow")

            # Align as_of_date with upstream TRADER_PLAN_EXPORT effective date.
            # Otherwise this task may look for plan files under the wrong date dir.
            try:
                from .context_utils import find_completed_task_metadata
                from .task_defs import DataUpdateTaskType

                plan_meta = find_completed_task_metadata(
                    self.completed_tasks,
                    workflow_id=str(workflow_id),
                    task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
                )
                if isinstance(plan_meta, dict):
                    eff = plan_meta.get("as_of_date") or plan_meta.get("as_of_date_effective")
                    if eff:
                        as_of_date = str(eff)
                        task.metadata["as_of_date"] = str(as_of_date)
                        task.metadata["as_of_date_resolution"] = {
                            "requested_as_of_date": str(requested_as_of_date),
                            "effective_as_of_date": str(as_of_date),
                            "source": "trader_plan_export_task",
                        }
            except SIGNAL_GENERATION_AS_OF_DATE_RESOLUTION_EXCEPTIONS:
                pass
            plan_output_root = task.metadata.get("plan_output_root") or "reports/trader_plans"
            plan_dir = os.path.join(str(plan_output_root), str(as_of_date))
            formal_plan_path = resolve_current_formal_team_plan_path(plan_dir)
            if formal_plan_path is None:
                msg = f"missing formal_team_plan: {plan_dir}"
                logger.error("[%s] %s", trace_id, msg)
                task.error_message = "missing_formal_team_plan"
                task.metadata["signal_generation"] = {
                    "generated": False,
                    "reason": "missing_formal_team_plan",
                    "plan_dir": str(plan_dir).replace("\\", "/"),
                }
                return False

            try:
                with open(formal_plan_path, encoding="utf-8") as f:
                    formal_plan = json.load(f)
            except SIGNAL_GENERATION_PLAN_LOAD_EXCEPTIONS as exc:
                msg = f"load formal_team_plan failed: {exc}"
                logger.error("[%s] %s", trace_id, msg, exc_info=True)
                task.error_message = "load_formal_team_plan_failed"
                task.metadata["signal_generation"] = {
                    "generated": False,
                    "reason": "load_formal_team_plan_failed",
                    "plan_path": str(formal_plan_path).replace("\\", "/"),
                }
                return False

            try:
                import pandas  # noqa: F401
            except SIGNAL_GENERATION_AS_OF_DATE_RESOLUTION_EXCEPTIONS as exc:  # pragma: no cover
                raise RuntimeError("pandas is required for signal export") from exc

            signals_df = self._signals_df_from_plan(full_plan=formal_plan, as_of_date=str(as_of_date))
            selected_symbols = (
                [str(s) for s in signals_df["symbol"].tolist()]
                if "symbol" in signals_df.columns
                else []
            )

            output_dir = str(task.metadata.get("output_path") or DEFAULT_SIGNAL_OUTPUT_DIR)
            os.makedirs(output_dir, exist_ok=True)
            base_name = f"{workflow_id or 'daily_workflow'}_signals"

            gov_grade: str | None = None
            gov_cap: float | None = None

            # 1) 兼容旧路径：写入聚合信号文件（默认消费者继续读取该文件）
            output_path, governed_output_path, output_history_path, governed_history_path = self._write_signal_files(
                signals_df,
                output_dir=output_dir,
                filename_base=base_name,
                as_of_date=as_of_date,
                gov_grade=gov_grade,
                gov_cap=gov_cap,
            )

            # 2) 新路径：按 Trader 拆分输出（从 per-trader TraderPlan artifacts 导出）
            signal_by_trader = self._export_per_trader_signal_files(
                plan_dir=plan_dir,
                output_dir=str(output_dir),
                base_name=str(base_name),
                as_of_date=str(as_of_date),
                gov_grade=gov_grade,
                gov_cap=gov_cap,
                trace_id=str(trace_id),
            )

            meta: JsonDict = {
                "generated": True,
                "output_path": output_path,
                "output_history_path": output_history_path,
                "signal_count": int(len(signals_df)),
            }
            if governed_output_path is not None and gov_grade is not None and gov_cap is not None:
                meta["governance"] = {
                    "grade": gov_grade,
                    "cap_factor": gov_cap,
                    "governed_output_path": governed_output_path,
                }
            if governed_history_path is not None:
                governance = _as_dict(meta.get("governance"))
                governance["governed_output_history_path"] = governed_history_path
                meta["governance"] = governance
            if signal_by_trader:
                meta["signal_generation_by_trader"] = signal_by_trader

            task.metadata["signal_generation"] = meta

            # TradeGate v1 preview（post-signal）：输出证据事实，不改变交易行为
            self._write_trade_gate_post_signal_preview(
                task=task,
                signals_df=signals_df,
                selected_symbols=selected_symbols,
                output_dir=str(output_dir),
                workflow_id=workflow_id,
                as_of_date=str(as_of_date),
                output_path=output_path,
                output_history_path=output_history_path,
                governed_output_path=governed_output_path,
                governed_history_path=governed_history_path,
                gov_grade=gov_grade,
                gov_cap=gov_cap,
                trace_id=str(trace_id),
            )

            logger.info("[%s] 交易信号生成完成: count=%s, path=%s", trace_id, len(signals_df), output_path)
            return True

        except SIGNAL_GENERATION_TASK_EXCEPTIONS as e:  # pragma: no cover
            logger.error("[%s] 交易信号生成任务执行失败: %s", trace_id, e, exc_info=True)
            task.error_message = str(e)
            return False

    def execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行交易信号生成任务，供拆分模块复用。"""
        return self._execute_signal_generation(task, trace_id)

    def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 Trader 计划导出任务（入口保持不变；逻辑已拆分到 scheduler_trader_plan_export）。"""
        from .scheduler_trader_plan_export import execute_trader_plan_export

        return execute_trader_plan_export(cast("_TraderPlanExportSchedulerLike", self), task, trace_id)

    def execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 Trader 计划导出任务，供拆分模块复用。"""
        return self._execute_trader_plan_export(task, trace_id)

    def _execute_trading_account_reset(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行纸面账户完整重置任务（高危维护；逻辑已拆分到 scheduler_trading_account_reset）。"""
        from .scheduler_trading_account_reset import execute_trading_account_reset

        return execute_trading_account_reset(cast("_TradingAccountResetScheduler", self), task, trace_id)

    def _execute_trading_account_cash_event(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行人工出入金任务（账本仅由 scheduler 写入）。"""
        from .scheduler_trading_account_cash_event import execute_trading_account_cash_event

        return execute_trading_account_cash_event(task, trace_id)

    def _execute_d1d2_evidence_check(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 D1/D2 证据链护栏任务（facts-only）。

        目标：在进入“信号导出/执行/回放”等会污染 SSOT 的步骤之前，验证
        选股快照/计划文件的关键口径字段稳定存在，避免“坏产物”传播。
        """
        from .scheduler_d1d2_evidence_check import execute_d1d2_evidence_check

        return execute_d1d2_evidence_check(cast("_D1D2EvidenceCheckScheduler", self), task, trace_id)
