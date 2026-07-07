"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py
文件名：scheduler_training_mixin_trading_plan_offline_eval.py
文件职责：
- 从 scheduler_training_mixin.py 拆分：TradingPlan offline eval / 周治理 review / 进化监控落盘等训练/证据任务；
- 保持主文件为稳定入口（thin wrapper），避免大面积引用改动。
"""

from __future__ import annotations

from typing import Any, Protocol, cast

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask
from ..task_defs import DataUpdateTaskType, TaskPriority

logger = get_logger(__name__)

BEST_EFFORT_EVIDENCE_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
OFFLINE_EVAL_BACKFILL_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _TradingPlanOfflineEvalHost(Protocol):
    def _try_record_offline_eval_to_evolution_monitor(
        self,
        *,
        trace_id: str,
        offline_eval_last_path: object,
        preferred_horizon: int,
    ) -> dict[str, object]: ...

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str: ...


def _dict_or_empty(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _resolve_offline_eval_horizons(*, task_metadata: dict[str, Any]) -> list[int]:
    """Resolve scheduled offline-eval horizons from the formal fair-window SSOT."""
    horizons_set: set[int] = set()
    try:
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        cfg = try_build_trading_plan_generation_config_from_ssot()
        preferred = int(getattr(cfg, "offline_eval_horizon", 25) or 25)
        if preferred > 0:
            horizons_set.add(preferred)
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS:
        horizons_set.add(25)

    raw_h = task_metadata.get("horizons") if isinstance(task_metadata, dict) else None
    if isinstance(raw_h, list):
        for x in raw_h:
            try:
                xx = int(x)
            except (TypeError, ValueError, OverflowError):
                continue
            if xx > 0:
                horizons_set.add(xx)
    return sorted(horizons_set)


def _maybe_backfill_recent_trader_plans_for_offline_eval(
    *,
    task: DataUpdateTask,
    precheck: dict[str, Any] | None,
) -> dict[str, Any]:
    """在离线评估前，只补最近窗口里"已有选股快照但缺 trader plan"的缺口。"""
    diag: dict[str, Any] = {
        "enabled": False,
        "ran": False,
        "reason": "",
        "facts_only": True,
    }
    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    enabled = bool(metadata.get("auto_backfill_missing_trader_plans", True))
    diag["enabled"] = bool(enabled)
    if not enabled:
        diag["reason"] = "disabled"
        return diag

    window_end = str((precheck or {}).get("latest_plan_window_end") or "").strip()
    if not window_end:
        diag["reason"] = "missing_window_end"
        return diag

    try:
        from zservices.trading.trading_plan_backfill_service import (
            DEFAULT_BACKFILL_TRADER_TYPES,
            backfill_missing_trader_plans,
        )

        raw_traders = metadata.get("plan_backfill_trader_types")
        trader_types = [
            str(item).strip()
            for item in (raw_traders if isinstance(raw_traders, list) else list(DEFAULT_BACKFILL_TRADER_TYPES))
            if str(item).strip()
        ]
        horizon_trading_days = int(metadata.get("plan_backfill_horizon_trading_days", 60) or 60)
        plan_root = str(metadata.get("plan_root") or "reports/trader_plans")
        snapshot_root = str(metadata.get("snapshot_root") or "runtime_data/stock_selection_history")
        account_snapshot_root = metadata.get("account_snapshot_root")
        result = backfill_missing_trader_plans(
            plan_root=plan_root,
            snapshot_root=snapshot_root,
            account_snapshot_root=str(account_snapshot_root) if account_snapshot_root is not None else None,
            start_date=None,
            end_date=window_end,
            horizon_trading_days=horizon_trading_days,
            trader_types=trader_types,
            dry_run=False,
        )
        diag.update(
            {
                "ran": True,
                "reason": "ok",
                "plan_root": plan_root.replace("\\", "/"),
                "snapshot_root": snapshot_root.replace("\\", "/"),
                "window_end": window_end,
                "horizon_trading_days": int(horizon_trading_days),
                "trader_types": list(trader_types),
                "considered_days": int(result.considered_days),
                "days_with_missing_snapshot": int(result.days_with_missing_snapshot),
                "missing_files_total": int(result.missing_files_total),
                "missing_files_by_trader": dict(result.missing_files_by_trader),
                "files_written": int(result.files_written),
                "errors": int(result.errors),
            }
        )
        return diag
    except OFFLINE_EVAL_BACKFILL_EXCEPTIONS as exc:
        diag.update(
            {
                "ran": True,
                "reason": f"error:{exc}",
                "error": str(exc),
            }
        )
        return diag


def _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
    *,
    task: DataUpdateTask,
    trace_id: str,
    refresh_context: str,
) -> dict[str, Any]:
    """Refresh facts-only downstream evidence after weekly offline-eval state changes."""

    summary: dict[str, Any] = {
        "generated": True,
        "facts_only": True,
        "refresh_context": str(refresh_context or ""),
        "trace_id": str(trace_id or ""),
        "items": {},
    }

    try:
        from zservices.preflight.profit_path_diagnostics_service import generate_profit_path_diagnostics

        profit_path = generate_profit_path_diagnostics(
            scene_type="official_offline_eval_latest",
            write=True,
        )
        artifacts = _dict_or_empty(profit_path.get("artifacts"))
        item = {
            "generated": True,
            "status": str(profit_path.get("status") or ""),
            "scene_type": str(profit_path.get("scene_type") or "official_offline_eval_latest"),
            "window_end": str(profit_path.get("window_end") or ""),
            "output_path": str(artifacts.get("last_path") or "runtime_data/profit_path_diagnostics_last.json"),
            "scene_last_path": str(
                artifacts.get("scene_last_path")
                or "runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json"
            ),
        }
        task.metadata["profit_path_diagnostics"] = item
        summary["items"]["profit_path_diagnostics"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["profit_path_diagnostics"] = item
        summary["items"]["profit_path_diagnostics"] = item

    try:
        from zservices.preflight.fix_jiaqiang_stage1_rootcause_service import (
            generate_fix_jiaqiang_stage1_rootcause_report,
        )

        rootcause = generate_fix_jiaqiang_stage1_rootcause_report(write=True)
        artifacts = _dict_or_empty(rootcause.get("artifacts"))
        homogeneity = _dict_or_empty(rootcause.get("homogeneity_section"))
        readiness = _dict_or_empty(homogeneity.get("trader_style_divergence_review_readiness"))
        stage2_split = _dict_or_empty(rootcause.get("stage2_split"))
        rl_closure_readiness = _dict_or_empty(rootcause.get("rl_closure_readiness"))
        item = {
            "generated": True,
            "status": str(rootcause.get("status") or ""),
            "output_path": str(
                artifacts.get("last_path") or "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json"
            ),
            "stage2_split_decision": str(stage2_split.get("decision") or ""),
            "trader_style_divergence_readiness": str(readiness.get("status") or ""),
            "official_latest_symbol_count_total": int(readiness.get("official_latest_symbol_count_total") or 0),
            "rl_closure_readiness_status": str(rl_closure_readiness.get("status") or ""),
        }
        task.metadata["fix_jiaqiang_stage1_rootcause"] = item
        summary["items"]["fix_jiaqiang_stage1_rootcause"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["fix_jiaqiang_stage1_rootcause"] = item
        summary["items"]["fix_jiaqiang_stage1_rootcause"] = item

    try:
        from zservices.preflight.context_hub_manifest_service import generate_context_hub_manifest

        manifest = generate_context_hub_manifest(write=True)
        item = {
            "generated": True,
            "status": str(manifest.get("status") or ""),
            "as_of_date": str(manifest.get("as_of_date") or ""),
            "output_path": "runtime_data/context_hub/manifest/context_hub_last.json",
            "missing_required_assets": _list_or_empty(manifest.get("missing_required_assets")),
        }
        task.metadata["context_hub_manifest"] = item
        summary["items"]["context_hub_manifest"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["context_hub_manifest"] = item
        summary["items"]["context_hub_manifest"] = item

    task.metadata["fix_jiaqiang_downstream_evidence_refresh"] = summary
    return summary


def _execute_trading_plan_offline_eval(
    self: _TradingPlanOfflineEvalHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """TradingPlan 离线评估证据任务（周末定时跑；不改变交易行为）。

    目标：
    - 基于 reports/trader_plans 的落盘计划信号（signals）回放，生成 A/B 基线对照报告；
    - A: 现金基线（全程空仓）；B: 同 universe 等权；C: 指数基线可选（无成本口径）；
    - 产物落盘为 SSOT：runtime_data/trading_plan_offline_eval_last.json（+history）；
    """
    try:
        from zservices.trading.trading_plan_offline_evaluation_service import (
            OUT_LAST,
            generate_trading_plan_offline_evaluation_report,
            should_generate_new_offline_eval,
        )

        force_rerun = bool(task.metadata.get("force_rerun"))
        precheck = should_generate_new_offline_eval(force_rerun=force_rerun)
        task.metadata["trading_plan_offline_eval_precheck"] = dict(precheck)

        # 强约束：默认只持续跟踪正式权重主窗口。
        # 其他 horizon 仅在任务 metadata 显式要求时作为临时诊断窗口加入。
        horizons = _resolve_offline_eval_horizons(task_metadata=dict(task.metadata))
        task.metadata["trading_plan_offline_eval_horizons"] = list(horizons)
        trader_types = task.metadata.get("trader_types")

        if not bool(precheck.get("should_generate")):
            # Weekly evidence discipline: do not re-generate the same window_end by default.
            task.metadata["trading_plan_offline_eval"] = {
                "generated": False,
                "skipped": True,
                "reason": str(precheck.get("reason") or ""),
                "latest_plan_window_end": precheck.get("latest_plan_window_end"),
                "last_offline_eval_window_end": precheck.get("last_offline_eval_window_end"),
                "force_rerun": force_rerun,
            }
            # Still update progress SSOT for Web visibility.
            try:
                from zservices.preflight.weekly_evidence_progress_service import (
                    OUT_LAST as PROGRESS_LAST,
                    generate_weekly_evidence_progress_report,
                )

                progress = generate_weekly_evidence_progress_report(write=True)
                summ_p = _dict_or_empty(progress.get("summary"))
                task.metadata["weekly_evidence_progress"] = {
                    "generated": True,
                    "output_path": str(PROGRESS_LAST).replace("\\", "/"),
                    "unique_window_ends": int(summ_p.get("unique_window_ends", 0) or 0),
                    "weeks_remaining": int(summ_p.get("weeks_remaining", 0) or 0),
                }
            except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
                task.metadata["weekly_evidence_progress"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # Raw snapshot 覆盖审计（facts-only，不触发下载）：即使本周离线评估跳过，
            # 也可以周期性产出"近3年关键数据缺口"证据，便于排障与治理门禁消费。
            try:
                from zservices.preflight.raw_snapshot_coverage_audit_service import (
                    OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
                    generate_raw_snapshot_coverage_audit_report,
                )

                lookback_years = float(task.metadata.get("raw_snapshot_coverage_lookback_years", 3.0) or 3.0)
                audit = generate_raw_snapshot_coverage_audit_report(lookback_years=lookback_years, write=True)
                summ = _dict_or_empty(audit.get("summary"))
                task.metadata["raw_snapshot_coverage_audit"] = {
                    "generated": True,
                    "output_path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
                    "status": str(audit.get("status") or ""),
                    "missing_required_total": int(summ.get("missing_required_total", 0) or 0),
                }
            except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
                task.metadata["raw_snapshot_coverage_audit"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # D1/D2 证据链完整性（facts-only，不触发下载/回测）：
            # - 验证 selection snapshot -> trading_plan_default -> offline_eval_last 的"最小可回放闭环"；
            # - 周末证据任务不做 fail-fast（fail-fast 由 daily_workflow 的 d1d2_evidence_check 承担）。
            try:
                from zservices.preflight.d1d2_evidence_chain_service import (
                    OUT_LAST as D1D2_LAST,
                    generate_d1d2_evidence_chain_report,
                    summarize_d1d2_evidence_chain_issues,
                )

                as_of = str(precheck.get("latest_plan_window_end") or "").strip() or None
                d1d2 = generate_d1d2_evidence_chain_report(
                    plan_root=str(task.metadata.get("plan_root") or "reports/trader_plans"),
                    offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
                    as_of_date=as_of,
                    write=True,
                )
                issues = summarize_d1d2_evidence_chain_issues(d1d2 if isinstance(d1d2, dict) else {})
                task.metadata["d1d2_evidence_chain"] = {
                    "generated": True,
                    "output_path": str(D1D2_LAST).replace("\\", "/"),
                    "as_of_date": issues.get("as_of_date"),
                    "hard_failed": bool(issues.get("hard_failed")),
                    "hard_missing": _list_or_empty(issues.get("hard_missing")),
                    "warnings": _list_or_empty(issues.get("warnings")),
                }
            except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
                task.metadata["d1d2_evidence_chain"] = {
                    "generated": False,
                    "error": str(exc),
                }
            _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
                task=task,
                trace_id=trace_id,
                refresh_context="offline_eval_skipped_same_window",
            )
            logger.info(
                "[%s] TradingPlan 离线评估证据跳过（无新 window_end）: latest=%s last=%s",
                trace_id,
                precheck.get("latest_plan_window_end"),
                precheck.get("last_offline_eval_window_end"),
            )
            return True

        task.metadata["trader_plan_auto_backfill"] = _maybe_backfill_recent_trader_plans_for_offline_eval(
            task=task,
            precheck=precheck if isinstance(precheck, dict) else {},
        )

        report = generate_trading_plan_offline_evaluation_report(
            horizons=[int(x) for x in horizons],
            trader_types=[str(x) for x in trader_types] if isinstance(trader_types, list) else None,
            write=True,
        )

        # 本地数据覆盖率预检（facts-only，不触发下载）：用于识别"回测结果不稳定
        # 是否来自数据缺失/口径问题"。不阻塞生产链路。
        try:
            from zservices.preflight.local_data_coverage_service import (
                OUT_LAST as COVERAGE_LAST,
                generate_local_stock_daily_coverage_report,
            )

            window_end = str(report.get("window_end") or "").strip()
            max_h = max(horizons) if horizons else 60
            cov = generate_local_stock_daily_coverage_report(
                end_date=window_end,
                lookback_trading_days=int(max_h),
                sample_limit=int(task.metadata.get("coverage_sample_limit", 200) or 200),
                write=True,
            )
            stock_daily = _dict_or_empty(cov.get("stock_daily"))
            inputs = _dict_or_empty(cov.get("inputs"))
            task.metadata["local_data_coverage"] = {
                "generated": True,
                "output_path": str(COVERAGE_LAST).replace("\\", "/"),
                "ok": bool(stock_daily.get("ok")),
                "end_date": str(inputs.get("end_date") or window_end),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["local_data_coverage"] = {
                "generated": False,
                "error": str(exc),
            }

        # Raw snapshot 覆盖审计（facts-only，不触发下载）：对关键按交易日落盘的原始快照做缺口审计。
        # 不阻塞生产链路。
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import (
                OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
                generate_raw_snapshot_coverage_audit_report,
            )

            lookback_years = float(task.metadata.get("raw_snapshot_coverage_lookback_years", 3.0) or 3.0)
            audit = generate_raw_snapshot_coverage_audit_report(lookback_years=lookback_years, write=True)
            audit_summary = _dict_or_empty(audit.get("summary"))
            task.metadata["raw_snapshot_coverage_audit"] = {
                "generated": True,
                "output_path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
                "status": str(audit.get("status") or ""),
                "missing_required_total": int(audit_summary.get("missing_required_total", 0) or 0),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["raw_snapshot_coverage_audit"] = {
                "generated": False,
                "error": str(exc),
            }

        # D1/D2 证据链完整性（facts-only，不触发下载/回测）：
        # - 周末证据任务写入 d1d2_evidence_chain_last.json，供人工/系统总览复核；
        # - 不做 fail-fast（daily_workflow 已有护栏任务）。
        try:
            from zservices.preflight.d1d2_evidence_chain_service import (
                OUT_LAST as D1D2_LAST,
                generate_d1d2_evidence_chain_report,
                summarize_d1d2_evidence_chain_issues,
            )

            as_of = str(report.get("window_end") or "").strip() or None
            d1d2 = generate_d1d2_evidence_chain_report(
                plan_root=str(task.metadata.get("plan_root") or "reports/trader_plans"),
                offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
                as_of_date=as_of,
                write=True,
            )
            issues = summarize_d1d2_evidence_chain_issues(d1d2 if isinstance(d1d2, dict) else {})
            task.metadata["d1d2_evidence_chain"] = {
                "generated": True,
                "output_path": str(D1D2_LAST).replace("\\", "/"),
                "as_of_date": issues.get("as_of_date"),
                "hard_failed": bool(issues.get("hard_failed")),
                "hard_missing": list(issues.get("hard_missing") or []),
                "warnings": list(issues.get("warnings") or []),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["d1d2_evidence_chain"] = {
                "generated": False,
                "error": str(exc),
            }

        # Paper Trading 自反馈摘要（facts-only）：从 paper_trading_last 派生一个小型稳定 SSOT，
        # 供晋升证据/风控晋升/自进化门禁消费；不影响建议生成主链路。
        try:
            from zservices.preflight.paper_trading_feedback_service import (
                OUT_LAST_DEFAULT as PAPER_FEEDBACK_LAST,
                generate_paper_trading_feedback_report,
            )

            pf = generate_paper_trading_feedback_report(write=True)
            task.metadata["paper_trading_feedback"] = {
                "generated": True,
                "output_path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
                "status": str(pf.get("status") or ""),
                "window_end": str(((pf.get("paper") or {}) if isinstance(pf.get("paper"), dict) else {}).get("window_end") or ""),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["paper_trading_feedback"] = {
                "generated": False,
                "error": str(exc),
            }

        # 隐形主线扫描（facts-only）：用于反脑裂，识别是否存在绕开
        # scheduler->trading_plan_generation_service 的第二条主线入口。
        # 不阻塞生产链路。
        try:
            from zservices.preflight.invisible_mainline_scan_service import (
                OUT_LAST as INVISIBLE_SCAN_LAST,
                generate_invisible_mainline_scan_report,
            )

            scan = generate_invisible_mainline_scan_report(write=True)
            summary = _dict_or_empty(scan.get("summary"))
            task.metadata["invisible_mainline_scan"] = {
                "generated": True,
                "output_path": str(INVISIBLE_SCAN_LAST).replace("\\", "/"),
                "status": str(scan.get("status") or ""),
                "suspicious_findings": int(summary.get("suspicious_findings", 0) or 0),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["invisible_mainline_scan"] = {
                "generated": False,
                "error": str(exc),
            }

        # import surface / scripts 依赖审计（facts-only）：避免生产链路暗依赖 scripts 或 shim。
        # 不阻塞生产链路。
        try:
            from zservices.preflight.import_surface_audit_service import (
                OUT_LAST as IMPORT_SURFACE_AUDIT_LAST,
                generate_import_surface_audit_report,
            )

            audit = generate_import_surface_audit_report(write=True)
            summ_a = _dict_or_empty(audit.get("summary"))
            task.metadata["import_surface_audit"] = {
                "generated": True,
                "output_path": str(IMPORT_SURFACE_AUDIT_LAST).replace("\\", "/"),
                "status": str(audit.get("status") or ""),
                "scripts_import_findings": int(summ_a.get("scripts_import_findings", 0) or 0),
                "shim_import_findings": int(summ_a.get("shim_import_findings", 0) or 0),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["import_surface_audit"] = {
                "generated": False,
                "error": str(exc),
            }

        evo_diag = self._try_record_offline_eval_to_evolution_monitor(
            trace_id=trace_id,
            offline_eval_last_path=OUT_LAST,
            preferred_horizon=int(task.metadata.get("preferred_horizon", 60) or 60),
        )
        task.metadata["trading_plan_offline_eval"] = {
            "generated": True,
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "generated_at": report.get("generated_at"),
            "window_end": report.get("window_end"),
            "horizons": horizons,
            "summary": str(report.get("summary") or ""),
            "evolution_monitor": evo_diag,
        }

        # TradingPolicy 调参报告（facts-only）：综合评分网格扫描；不自动修改生产参数。
        # 目的：用同一套回放引擎（T+1 open）评估"现金/换手/入场阈值"等参数的收益-风险-成本权衡。
        try:
            from zservices.trading.trading_plan_offline_evaluation_service import (
                POLICY_TUNING_OUT_LAST,
                generate_trading_policy_tuning_report,
            )

            max_h = max(horizons) if horizons else 60
            rep = generate_trading_policy_tuning_report(
                horizon_trading_days=int(max_h),
                write=True,
            )
            task.metadata["trading_policy_tuning"] = {
                "generated": True,
                "output_path": str(POLICY_TUNING_OUT_LAST).replace("\\", "/"),
                "window_end": rep.get("window_end"),
                "summary": str(rep.get("summary") or ""),
                "best": rep.get("best"),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["trading_policy_tuning"] = {
                "generated": False,
                "error": str(exc),
            }

        # Score->Return 校准报告（facts-only）：把"可解释分数（policy_entry_score）"校准为
        # "扣费后期望收益 + 不确定性"，为后续 switch_value_gate / exit_policy / learned_urgency 铺路。
        # 不自动改写生产配置；证据不足时显式标记为 insufficient_calibration_data（fail-closed）。
        try:
            from zservices.trading.score_return_calibration_service import (
                OUT_LAST as SCORE_RET_LAST,
                generate_score_return_calibration_report,
            )

            rep = generate_score_return_calibration_report(
                write=True,
            )
            diag = _dict_or_empty(rep.get("diagnostics"))
            task.metadata["score_return_calibration"] = {
                "generated": True,
                "output_path": str(SCORE_RET_LAST).replace("\\", "/"),
                "status": str(diag.get("status") or ""),
                "reason": str(diag.get("reason") or ""),
                "window_end": rep.get("window_end"),
                "n_windows": int(diag.get("n_windows", 0) or 0),
                "n_samples_total": int(diag.get("n_samples_total", 0) or 0),
                "ready_for_governed_enforce": bool(diag.get("ready_for_governed_enforce")),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["score_return_calibration"] = {
                "generated": False,
                "error": str(exc),
            }

        # PositionSizing 后验（facts-only）：把 offline_eval_history 汇总成"各 trader_type 的超额收益/胜率后验"，
        # 供 position_sizing(bayes_kelly) 做仓位缩放（默认保守以缩仓为主；证据极强时允许小幅加仓，且仍受 cap 约束）。
        # 证据不足/过期必须 fail-closed。
        try:
            from zservices.trading.position_sizing_posterior_service import (
                OUT_LAST as PS_POST_LAST,
                PositionSizingPosteriorInputs,
                generate_position_sizing_posterior_report,
            )

            rep = generate_position_sizing_posterior_report(
                inputs=PositionSizingPosteriorInputs(
                    max_windows=52,
                    retention_days=400,
                    # fix-RL-1：与校准层/标签分桶一致，默认覆盖 5/20/60 交易日，
                    # 便于 PositionSizer 在不同"持有周期"口径下做证据选择与解释。
                    horizons_days=[5, 20, 60],
                ),
                write=True,
            )
            diag = _dict_or_empty(rep.get("diagnostics"))
            gov = _dict_or_empty(rep.get("governed"))
            gov_diagnostics = _dict_or_empty(gov.get("diagnostics"))
            task.metadata["position_sizing_posterior"] = {
                "generated": True,
                "output_path": str(PS_POST_LAST).replace("\\", "/"),
                "status": str(diag.get("status") or ""),
                "reason": str(diag.get("reason") or ""),
                "window_end_latest": gov.get("window_end_latest"),
                "n_windows": int(gov_diagnostics.get("n_windows") or 0),
                "ready_for_governed_enforce": bool(diag.get("ready_for_governed_enforce")),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["position_sizing_posterior"] = {
                "generated": False,
                "error": str(exc),
            }

        # Paper 自动进化（周频，scheduled-only）：基于 tuning 证据自动落地到 runtime_data/paper_active/。
        # 注意：UI/CLI 触发的补跑不应自动 apply（避免误操作导致频繁抖动/不可归因）。
        try:
            from zservices.trading.paper_auto_evolution_service import (
                ACTIVE_POLICY_PATH,
                STATE_LAST_PATH,
                maybe_apply_paper_auto_evolution,
            )

            if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
                ae = maybe_apply_paper_auto_evolution(write=True)
                task.metadata["paper_auto_evolution"] = {
                    "ran": True,
                    "status": str(ae.get("status") or ""),
                    "window_end": ae.get("window_end"),
                    "active_policy_path": str(ACTIVE_POLICY_PATH).replace("\\", "/"),
                    "state_last_path": str(STATE_LAST_PATH).replace("\\", "/"),
                    "decision": ae.get("decision") if isinstance(ae.get("decision"), dict) else None,
                    "gates_ok": bool((ae.get("gates") or {}).get("ok"))
                    if isinstance(ae.get("gates"), dict)
                    else None,
                }
            else:
                task.metadata["paper_auto_evolution"] = {
                    "ran": False,
                    "skipped": True,
                    "reason": "not_scheduled_job",
                }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
            task.metadata["paper_auto_evolution"] = {
                "ran": False,
                "error": str(exc),
            }

        # TradingPolicy 链路证据（facts-only）：把 offline_eval/tuning/auto_evolution/paper_active 关联成一条可回放链路。
        try:
            from zservices.trading.trading_policy_chain_evidence_service import (
                OUT_LAST as TP_CHAIN_LAST,
                generate_trading_policy_chain_evidence_report,
            )

            rep = generate_trading_policy_chain_evidence_report(write=True)
            task.metadata["trading_policy_chain_evidence"] = {
                "generated": True,
                "output_path": str(TP_CHAIN_LAST).replace("\\", "/"),
                "status": str(rep.get("status") or "success"),
                "consistency": rep.get("consistency") if isinstance(rep.get("consistency"), dict) else None,
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
            task.metadata["trading_policy_chain_evidence"] = {
                "generated": False,
                "error": str(exc),
            }

        # 晋升/切换证据（facts-only）：从离线评估 SSOT 派生 promotion_evidence_last.json
        try:
            from zservices.trading.promotion_evidence_service import (
                OUT_LAST as PROMOTION_LAST,
                generate_promotion_evidence_report,
            )

            pe = generate_promotion_evidence_report(write=True)
            rec = _dict_or_empty(pe.get("recommendation"))
            task.metadata["promotion_evidence"] = {
                "generated": True,
                "output_path": str(PROMOTION_LAST).replace("\\", "/"),
                "decision": str(rec.get("decision") or ""),
                "status": str(rec.get("status") or ""),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - 证据增强兜底
            task.metadata["promotion_evidence"] = {
                "generated": False,
                "error": str(exc),
            }

        # Paper 风控 overrides 晋升（周频，scheduled-only）：
        # - 证据来源：paper_trading_last.json（由离线评估任务生成，facts-only）
        # - 输出落盘：runtime_data/paper_active/risk_management_overrides.json（只影响 paper）
        try:
            from zservices.trading.paper_risk_management_promotion_service import (
                ACTIVE_OVERRIDE_PATH as RISK_ACTIVE_OVERRIDE_PATH,
                STATE_LAST_PATH as RISK_STATE_LAST_PATH,
                maybe_apply_paper_risk_management_promotion,
            )

            if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
                rp = maybe_apply_paper_risk_management_promotion(write=True)
                gates = _dict_or_empty(rp.get("gates"))
                decision = _dict_or_empty(rp.get("decision"))
                task.metadata["paper_risk_management_promotion"] = {
                    "ran": True,
                    "status": str(rp.get("status") or ""),
                    "active_override_path": str(RISK_ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
                    "state_last_path": str(RISK_STATE_LAST_PATH).replace("\\", "/"),
                    "tier": str(gates.get("tier") or ""),
                    "reason": str(decision.get("reason") or ""),
                }
            else:
                task.metadata["paper_risk_management_promotion"] = {
                    "ran": False,
                    "skipped": True,
                    "reason": "not_scheduled_job",
                }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
            task.metadata["paper_risk_management_promotion"] = {
                "ran": False,
                "error": str(exc),
            }

        # MarketEnv->Trader 权重影响校准策略（monitoring-only, facts-only）：
        # - 基于 offline_eval_history × MarketEnv evidence 的证据闭环产出 SSOT；
        # - 当前阶段不改写生产权重，仅用于审计/后续 governed artifacts；
        # - 不依赖 enabled 开关：证据不足时策略自然退化为 multiplier=1.0。
        try:
            from zservices.trading.market_env_trader_weight_calibration_service import (
                OUT_LAST as POLICY_LAST,
                generate_market_env_trader_weight_policy_report,
            )

            pol = generate_market_env_trader_weight_policy_report(write=True)
            task.metadata["market_env_trader_weight_policy"] = {
                "generated": True,
                "output_path": str(POLICY_LAST).replace("\\", "/"),
                "status": str(pol.get("status") or ""),
                "window_end_latest": pol.get("window_end_latest"),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
            task.metadata["market_env_trader_weight_policy"] = {
                "generated": False,
                "error": str(exc),
            }

        # 周度证据进度（facts-only）：用于 Web 展示"距离 min_weeks 还差多少周"
        # 不阻塞生产链路。
        try:
            from zservices.preflight.weekly_evidence_progress_service import (
                OUT_LAST as PROGRESS_LAST,
                generate_weekly_evidence_progress_report,
            )

            progress = generate_weekly_evidence_progress_report(write=True)
            summ_p = _dict_or_empty(progress.get("summary"))
            task.metadata["weekly_evidence_progress"] = {
                "generated": True,
                "output_path": str(PROGRESS_LAST).replace("\\", "/"),
                "unique_window_ends": int(summ_p.get("unique_window_ends", 0) or 0),
                "weeks_remaining": int(summ_p.get("weeks_remaining", 0) or 0),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
            task.metadata["weekly_evidence_progress"] = {
                "generated": False,
                "error": str(exc),
            }
        _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
            task=task,
            trace_id=trace_id,
            refresh_context="offline_eval_generated",
        )
        try:
            review_case_pack_task_id = self.create_task(
                DataUpdateTaskType.REVIEW_CASE_PACK,
                priority=TaskPriority.LOW,
                metadata={
                    "as_of_date": str(report.get("window_end") or ""),
                    "source_lane": "real",
                    "trigger_source": "trading_plan_offline_eval",
                    "upstream_offline_eval_task_id": str(task.task_id),
                },
            )
            task.metadata["review_case_pack_followup"] = {
                "created": True,
                "task_id": str(review_case_pack_task_id),
            }
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
            task.metadata["review_case_pack_followup"] = {
                "created": False,
                "error": str(exc),
            }
        logger.info(
            "[%s] TradingPlan 离线评估证据生成完成: window_end=%s",
            trace_id,
            report.get("window_end"),
        )
        return True

    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["trading_plan_offline_eval"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.warning(
            "[%s] TradingPlan 离线评估证据任务失败（不阻塞生产链路）: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True


def _execute_weekly_governance_review(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """周评审一键治理产物（facts-only, monitoring-only；不改变交易行为）。

    说明：
    - 这是"汇总/复盘"任务，不应阻塞生产链路；失败也应返回 True（仅记录 metadata）。
    - 输出为 SSOT：runtime_data/weekly_governance_review_last.json（+history）。
    """
    try:
        from zservices.preflight.weekly_governance_review_service import (
            OUT_LAST,
            generate_weekly_governance_review_report,
        )

        # Allow small knobs via task metadata (contract-first; keep bounded).
        hz = int(task.metadata.get("policy_tuning_horizon_trading_days", 60) or 60)
        max_files = int(task.metadata.get("walk_forward_max_files", 80) or 80)
        ctx = {
            "trace_id": str(trace_id),
            "schedule_job_id": str(task.metadata.get("schedule_job_id") or ""),
        }

        rep = generate_weekly_governance_review_report(
            policy_tuning_horizon_trading_days=hz,
            walk_forward_max_files=max_files,
            write=True,
            context=ctx,
        )
        task.metadata["weekly_governance_review"] = {
            "generated": True,
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "status": str(rep.get("status") or ""),
            "window_end": str(rep.get("window_end") or ""),
            "artifacts": rep.get("artifacts") if isinstance(rep.get("artifacts"), dict) else {},
        }
        logger.info(
            "[%s] 周评审治理产物生成完成: output=%s status=%s window_end=%s",
            trace_id,
            str(OUT_LAST).replace("\\", "/"),
            str(rep.get("status") or ""),
            str(rep.get("window_end") or ""),
        )
        return True

    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["weekly_governance_review"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.warning(
            "[%s] 周评审治理产物任务失败（不阻塞生产链路）: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True


def _try_record_offline_eval_to_evolution_monitor(
    self: object,
    *,
    trace_id: str,
    offline_eval_last_path: object,
    preferred_horizon: int,
) -> dict[str, object]:
    """把离线评估 SSOT 的真实指标写入 evolution_monitor（监控事实，不改变交易行为）。

    关键约束：
    - 仅从"已落盘 SSOT 文件"读取输入，避免内存对象与落盘事实不一致；
    - 不造假：candidate 指标缺失或失败时不写入（仅在 diagnostics 返回）。
    """
    diag: dict[str, object] = {
        "recorded": False,
        "reason": "",
        "preferred_horizon": int(preferred_horizon),
        "recorded_trader_types": [],
    }
    try:
        import json
        from pathlib import Path

        from share.types.business_types import TraderType
        from zservices.governance.evolution_monitor_service import (
            EvolutionMonitorService,
        )

        last_path = Path(str(offline_eval_last_path))
        if not last_path.exists():
            diag["reason"] = "offline_eval_last_missing"
            return diag
        raw = last_path.read_text(encoding="utf-8").strip()
        if not raw:
            diag["reason"] = "offline_eval_last_empty"
            return diag
        report = json.loads(raw)
        if not isinstance(report, dict):
            diag["reason"] = "offline_eval_last_invalid_json"
            return diag

        try:
            # 关键约束：不依赖 Web/UI 进程的 DI 注册；直接基于本地 SSOT 文件写入监控事实。
            evo = EvolutionMonitorService()
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:
            diag["reason"] = f"evolution_monitor_init_failed: {exc}"
            return diag

        window_end = str(report.get("window_end") or "").strip()
        generation: int | None = None
        if window_end and len(window_end) == 10 and window_end[4] == "-" and window_end[7] == "-":
            try:
                generation = int(window_end.replace("-", ""))
            except (TypeError, ValueError, OverflowError):
                generation = None
        if generation is None:
            diag["reason"] = "offline_eval_missing_window_end"
            return diag

        results = report.get("results")
        if not isinstance(results, dict) or not results:
            diag["reason"] = "offline_eval_missing_results"
            return diag

        def _pick_candidate_metrics(
            trader_type: str,
        ) -> tuple[dict[str, object] | None, dict[str, object]]:
            pick_diag: dict[str, object] = {"picked": False, "reason": "", "horizon": None}
            for h in [preferred_horizon, 60, 20, 5]:
                key = f"{trader_type}__{int(h)}"
                per = results.get(key)
                if not isinstance(per, dict):
                    continue
                cand = per.get("candidate")
                if not isinstance(cand, dict):
                    continue
                metrics = cand.get("metrics")
                if not isinstance(metrics, dict):
                    continue
                if not bool(metrics.get("success", False)):
                    pick_diag["picked"] = False
                    pick_diag["reason"] = str(metrics.get("reason") or "candidate_failed")
                    pick_diag["horizon"] = int(h)
                    continue
                pick_diag["picked"] = True
                pick_diag["reason"] = ""
                pick_diag["horizon"] = int(h)
                return metrics, pick_diag
            if not pick_diag.get("reason"):
                pick_diag["reason"] = "candidate_metrics_not_found"
            return None, pick_diag

        recorded: list[str] = []
        failures: dict[str, object] = {}

        # 监控口径：fitness 取 sharpe_ratio（真实可回放）；缺失则回退 total_return。
        for tt in [TraderType.STABLE, TraderType.TREND, TraderType.OPPORTUNISTIC, TraderType.EXPLORER]:
            trader_key = tt.value
            metrics, pick = _pick_candidate_metrics(trader_key)
            if metrics is None:
                failures[trader_key] = pick
                continue

            fitness_val = metrics.get("sharpe_ratio")
            if fitness_val is None:
                fitness_val = metrics.get("total_return")

            record: dict[str, object] = {
                "generation": int(generation),
                "strategy_name": "trading_plan_signals",
                "trader_type": trader_key,
                "timestamp": str(report.get("generated_at") or ""),
                "fitness": fitness_val,
                "total_return": metrics.get("total_return"),
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "volatility": metrics.get("volatility"),
                "max_drawdown": metrics.get("max_drawdown"),
                "profit_factor": metrics.get("profit_factor"),
                "win_rate": metrics.get("win_rate"),
                "trade_count": metrics.get("trade_count"),
                "source": "trading_plan_offline_eval_last",
                "window_end": window_end,
                "picked": pick,
                "trace_id": trace_id,
            }
            evo.record_generation_performance(trader_key, int(generation), record)
            recorded.append(trader_key)

        diag["recorded_trader_types"] = recorded
        if recorded:
            diag["recorded"] = True
            diag["generation"] = int(generation)
            diag["window_end"] = window_end
        if failures:
            diag["failures"] = failures
            if not recorded:
                diag["reason"] = "no_trader_metrics_recorded"
        return diag

    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        diag["recorded"] = False
        diag["reason"] = f"error: {exc}"
        return diag
