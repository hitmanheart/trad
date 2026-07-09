"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin.py
文件名：scheduler_training_mixin.py
主要职责：
- DataUpdateScheduler 的 training/evidence lane 拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
- 本文件保持“稳定入口 + thin wrapper”；具体实现下沉到 scheduler_training_mixin_modules/，避免继续膨胀。
"""


from typing import TYPE_CHECKING, cast

from zinfra.logging import get_logger

from .state_store import DataUpdateTask

logger = get_logger(__name__)

TRAINING_SKIPPED_ALERT_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)

if TYPE_CHECKING:
    from .scheduler_config import DataUpdateSchedulerConfig
    from .scheduler_training_mixin_modules.scheduler_training_mixin_candidate_generation_governance import (
        _CandidateGenerationGovernanceHost,
    )
    from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _TradingPlanOfflineEvalHost,
    )


class DataUpdateSchedulerTrainingMixin:
    config: "DataUpdateSchedulerConfig"

    def _should_skip_training_failure(self, *, error_message: str) -> tuple[bool, str]:
        """Classify whether a training-task failure should be treated as SKIPPED (facts-only).

        Training tasks are evidence/monitoring lanes. When the root cause is simply
        "insufficient local SSOT data yet", we skip the task (and still emit an alert SSOT fact)
        to avoid degrading daily workflow health status.
        """
        msg = str(error_message or "").strip().lower()
        if not msg:
            return False, ""

        skip_needles = (
            "no_broad_ohlcv_loaded",
            "index daily csv not found",
            "insufficient index data",
            "insufficient_portfolio_history",
            "no_selection_samples",
            "no_models_trained",
            "no_trainable_rows",
            "data_readiness:",
        )
        for n in skip_needles:
            if n in msg:
                return True, n
        return False, ""

    def _emit_training_skipped_alert(
        self,
        *,
        trace_id: str,
        task: DataUpdateTask,
        task_name: str,
        error_message: str,
        reason: str,
    ) -> None:
        """Best-effort: write a facts-only alert when a training task is skipped."""
        try:
            from zservices.governance.alerting.alert_ssot import write_alert_fact

            task_type = getattr(task.task_type, "value", str(task.task_type))
            write_alert_fact(
                level="warning",
                source="data_update_scheduler.training",
                title="训练任务跳过（数据不足）",
                message=(
                    f"task={task_name}; task_type={task_type}; task_id={task.task_id}; "
                    f"reason={reason}; error={error_message}"
                ),
                dedupe_key=f"training_task_skipped:{task.task_id}",
                evidence={
                    "trace_id": trace_id,
                    "task_id": task.task_id,
                    "task_type": task_type,
                    "task_name": str(task_name),
                    "reason": str(reason),
                    "error_message": str(error_message),
                },
            )
        except TRAINING_SKIPPED_ALERT_EXCEPTIONS:
            logger.debug("emit_training_skipped_alert_failed", exc_info=True)

    def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_stock_pool_update.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_stock_pool_update import (
            _execute_stock_pool_update as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_rl_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_rl_training import (
            _execute_rl_training_task as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_market_env_training.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training import (
            _execute_market_env_training_task as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)
    def _execute_stock_behavior_weekly_prepare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
            _execute_stock_behavior_weekly_prepare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _resolve_latest_stock_behavior_snapshot_window(
        self,
        *,
        lookback_trading_days: int,
    ) -> tuple[str, str, list[str]]:
        """Thin wrapper for scheduler stock-behavior weekly prepare tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
            _resolve_latest_snapshot_window as _impl,
        )

        return _impl(lookback_trading_days=lookback_trading_days)

    def _reconcile_trad_data_asset_index_best_effort(self) -> dict[str, object]:
        """Thin wrapper for scheduler stock-behavior weekly prepare tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
            _reconcile_trad_data_asset_index_best_effort as _impl,
        )

        return _impl()

    def _execute_lgbm_weekly_training(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
            _execute_lgbm_weekly_training as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_training_schedule_runner_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_rl_training import (
            _execute_training_schedule_runner_task as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_candidate_generation_governance(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_candidate_generation_governance.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_candidate_generation_governance import (
            _execute_candidate_generation_governance as _impl,
        )

        return _impl(cast("_CandidateGenerationGovernanceHost", self), task=task, trace_id=trace_id)

    def _execute_trade_gate_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_trade_gate_offline_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trade_gate_offline_compare import (
            _execute_trade_gate_offline_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_team_gate_long_window_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_team_gate_long_window_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_team_gate_long_window_compare import (
            _execute_team_gate_long_window_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_position_sizing_mode_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_position_sizing_mode_offline_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_position_sizing_mode_offline_compare import (
            _execute_position_sizing_mode_offline_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_max_position_size_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_max_position_size_offline_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_max_position_size_offline_compare import (
            _execute_max_position_size_offline_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_exit_policy_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_exit_policy_offline_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_exit_policy_offline_compare import (
            _execute_exit_policy_offline_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_phase0_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_phase0_offline_compare.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_phase0_offline_compare import (
            _execute_phase0_offline_compare as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_trading_policy_tuning_batch(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_trading_policy_tuning_batch.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_policy_tuning_batch import (
            _execute_trading_policy_tuning_batch as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_trading_plan_offline_eval(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _execute_trading_plan_offline_eval as _impl,
        )

        return _impl(cast("_TradingPlanOfflineEvalHost", self), task=task, trace_id=trace_id)

    def _resolve_offline_eval_horizons(self, *, task_metadata: dict[str, object]) -> list[int]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _resolve_offline_eval_horizons as _impl,
        )

        return _impl(task_metadata=task_metadata)

    def _maybe_force_regenerate_for_required_weight_evidence(
        self,
        *,
        precheck: dict[str, object],
        offline_eval_last_path: object,
        trader_types: list[str],
        horizons: list[int],
    ) -> tuple[dict[str, object], dict[str, object] | None]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _maybe_force_regenerate_for_required_weight_evidence as _impl,
        )

        return _impl(
            precheck=precheck,
            offline_eval_last_path=offline_eval_last_path,
            trader_types=trader_types,
            horizons=horizons,
        )

    def _refresh_arbitration_weights_after_offline_eval(
        self,
        *,
        task: DataUpdateTask,
        report: dict[str, object],
        trace_id: str,
        trader_types: list[str],
    ) -> dict[str, object]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _refresh_arbitration_weights_after_offline_eval as _impl,
        )

        return _impl(
            task=task,
            report=report,
            trace_id=trace_id,
            trader_types=trader_types,
        )

    def _build_fair25d_baseline_refresh_plan(self, *, task: DataUpdateTask) -> dict[str, object]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _build_fair25d_baseline_refresh_plan as _impl,
        )

        return _impl(task=task)

    def _execute_trading_plan_fair25d_baseline_refresh(
        self,
        *,
        task: DataUpdateTask,
        trace_id: str,
    ) -> dict[str, object]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _execute_trading_plan_fair25d_baseline_refresh as _impl,
        )

        return _impl(task=task, trace_id=trace_id)

    def _maybe_backfill_recent_trader_plans_for_offline_eval(
        self,
        *,
        task: DataUpdateTask,
        precheck: dict[str, object] | None,
    ) -> dict[str, object]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _maybe_backfill_recent_trader_plans_for_offline_eval as _impl,
        )

        return _impl(task=task, precheck=precheck)

    def _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
        self,
        *,
        task: DataUpdateTask,
        trace_id: str,
        refresh_context: str,
    ) -> dict[str, object]:
        """Thin wrapper for offline-eval helper tests."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval as _impl,
        )

        return _impl(task=task, trace_id=trace_id, refresh_context=refresh_context)

    def _execute_weekly_governance_review(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _execute_weekly_governance_review as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_market_env_regime_similarity(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_cognitive.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_cognitive import (
            _execute_market_env_regime_similarity as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_trading_plan_briefing(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_cognitive.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_cognitive import (
            _execute_trading_plan_briefing as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _execute_review_case_pack(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_cognitive.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_cognitive import (
            _execute_review_case_pack as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)

    def _try_record_offline_eval_to_evolution_monitor(
        self,
        *,
        trace_id: str,
        offline_eval_last_path: object,
        preferred_horizon: int,
    ) -> dict[str, object]:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
            _try_record_offline_eval_to_evolution_monitor as _impl,
        )

        return _impl(
            self,
            trace_id=trace_id,
            offline_eval_last_path=offline_eval_last_path,
            preferred_horizon=preferred_horizon,
        )

    def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Thin wrapper: implementation moved to scheduler_training_mixin_modules/scheduler_training_mixin_fundamental_analysis.py (avoid drift)."""
        from .scheduler_training_mixin_modules.scheduler_training_mixin_fundamental_analysis import (
            _execute_fundamental_analysis as _impl,
        )

        return _impl(self, task=task, trace_id=trace_id)
