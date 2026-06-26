"""
文件路径：zui/pages/system_overview_periodic_workbench_helpers.py
文件名：system_overview_periodic_workbench_helpers.py
文件职责：承接系统概览页周期工作台的数据匹配与训练状态归一化 helper，保持页面文件聚焦渲染和接线。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any


def history_metadata(entry: dict[str, Any]) -> dict[str, Any]:
    return entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}


def canonical_training_job_key(job_key: object) -> str:
    raw = str(job_key or "").strip()
    if raw == "rl_high_budget_training":
        return "rl_manual_compat_training"
    return raw


def summarize_active_training_profile(task: dict[str, Any]) -> str:
    chunks: list[str] = []
    current_pass = task.get("current_pass_index")
    sequential_passes = task.get("sequential_passes")
    if current_pass is not None and sequential_passes is not None:
        chunks.append(f"pass={current_pass}/{sequential_passes}")
    requested_parallel = task.get("requested_max_parallel_traders")
    if requested_parallel is not None:
        chunks.append(f"并行={requested_parallel}")
    schema_version = str(task.get("observation_schema_version") or "").strip()
    if schema_version:
        chunks.append(f"schema={schema_version}")
    profile_by_trader = task.get("profile_by_trader") if isinstance(task.get("profile_by_trader"), dict) else {}
    if profile_by_trader:
        first_key = next(iter(profile_by_trader.keys()), "")
        first_profile = profile_by_trader.get(first_key) if isinstance(profile_by_trader.get(first_key), dict) else {}
        if first_key and first_profile:
            chunks.append(
                f"{first_key}:s1={first_profile.get('stage1_timesteps') or 0},s2={first_profile.get('stage2_timesteps') or 0}"
            )
    return "；".join(chunks) if chunks else "-"


def build_active_training_summary(
    task: dict[str, Any],
    *,
    summarize_profile: Callable[[dict[str, Any]], str],
) -> str:
    targets = ",".join(list(task.get("targets") or [])) or "-"
    active = ",".join(list(task.get("active_traders") or [])) or "-"
    last_event = str(task.get("last_event") or "running")
    return f"运行中：对象={targets}；当前活跃={active}；事件={last_event}；参数={summarize_profile(task) or '-'}"


def overlay_row_with_active_training_task(
    row: dict[str, Any],
    task: dict[str, Any] | None,
    *,
    normalize_utc_text: Callable[[object], str],
    format_progress_pct: Callable[[object], str],
    format_eta_compact: Callable[[object], str],
    summarize_profile: Callable[[dict[str, Any]], str],
) -> dict[str, Any]:
    if not isinstance(task, dict) or not task:
        return dict(row)
    out = dict(row)
    out["last_started_at"] = normalize_utc_text(task.get("started_at_utc") or row.get("last_started_at"))
    out["last_finished_at"] = normalize_utc_text(task.get("finished_at_utc") or row.get("last_finished_at"))
    out["last_status"] = str(task.get("status") or row.get("last_status") or "running")
    out["last_result_summary"] = build_active_training_summary(
        task,
        summarize_profile=summarize_profile,
    )
    out["progress_pct"] = format_progress_pct(task.get("progress_pct"))
    out["eta"] = format_eta_compact(task.get("eta_seconds"))
    out["artifact_path"] = str(task.get("result_path") or row.get("artifact_path") or "-")
    out["current_targets"] = ",".join(list(task.get("targets") or [])) or "-"
    out["current_profile_summary"] = summarize_profile(task)
    return out


def match_periodic_history_entries(
    entries: list[dict[str, Any]],
    *,
    task_type: str,
    schedule_job_id: str | None = None,
    workflow_prefix: str | None = None,
    download_mode: str | None = None,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for entry in entries:
        if str(entry.get("task_type") or "") != str(task_type):
            continue
        metadata = history_metadata(entry)
        if schedule_job_id:
            entry_schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
            if entry_schedule_job_id and entry_schedule_job_id != str(schedule_job_id):
                continue
            if not entry_schedule_job_id and str(task_type) != str(schedule_job_id):
                continue
        if workflow_prefix and not str(metadata.get("workflow_id") or "").startswith(str(workflow_prefix)):
            continue
        if download_mode and str(metadata.get("download_mode") or "").strip() != str(download_mode):
            continue
        matched.append(entry)
    return matched


def extract_market_env_pointer_trade_date_max(pointer: dict[str, Any]) -> str:
    files_by_index_symbol = (
        pointer.get("files_by_index_symbol")
        if isinstance(pointer.get("files_by_index_symbol"), dict)
        else {}
    )
    values = [
        str((node or {}).get("trade_date_max") or "").strip()
        for node in files_by_index_symbol.values()
        if isinstance(node, dict)
    ]
    values = [value for value in values if value]
    return max(values) if values else "-"


def build_rl_regular_training_workbench_row(
    latest_by_trader: dict[str, dict[str, Any]],
    *,
    load_manifest_summary: Callable[[object], dict[str, Any]],
    normalize_utc_text: Callable[[object], str],
) -> dict[str, Any]:
    items = [node for node in latest_by_trader.values() if isinstance(node, dict)]
    if not items:
        return {
            "job_key": "rl_formal_training",
            "job_name_en": "RL Formal Training",
            "job_name_zh": "RL 常规训练",
            "business_meaning_zh": "按正式训练计划持续给 4 个 Trader 做日常补课，维持策略持续进化。",
            "frequency": "每日/按 schedule",
            "cron": "0 4 * * *",
            "last_started_at": "-",
            "last_finished_at": "-",
            "last_status": "N/A",
            "last_result_summary": "暂无训练历史",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/training_history.json",
        }
    manifests = [load_manifest_summary(item.get("manifest_path")) for item in items]
    created_times = [
        normalize_utc_text(m.get("created_at_utc"))
        for m in manifests
        if isinstance(m, dict) and str(m.get("created_at_utc") or "").strip()
    ]
    finished_times = [
        normalize_utc_text(m.get("finished_at_utc"))
        for m in manifests
        if isinstance(m, dict) and str(m.get("finished_at_utc") or "").strip()
    ]
    statuses = [str(item.get("status") or "") for item in items]
    as_of_dates = sorted(
        {str(item.get("as_of_date") or "").strip() for item in items if str(item.get("as_of_date") or "").strip()}
    )
    completed_count = sum(1 for status in statuses if status == "completed")
    return {
        "job_key": "rl_formal_training",
        "job_name_en": "RL Formal Training",
        "job_name_zh": "RL 常规训练",
        "business_meaning_zh": "按正式训练计划持续给 4 个 Trader 做日常补课，维持策略持续进化。",
        "frequency": "每日/按 schedule",
        "cron": "0 4 * * *",
        "last_started_at": min(created_times) if created_times else "-",
        "last_finished_at": (
            max(finished_times)
            if finished_times
            else normalize_utc_text(max((item.get("timestamp") for item in items), default="-"))
        ),
        "last_status": "completed" if completed_count == len(items) else "partial",
        "last_result_summary": (
            f"最近批次 Trader 完成 {completed_count}/{len(items)}；"
            f"as_of_date={as_of_dates[-1] if as_of_dates else '-'}"
        ),
        "progress_pct": "-",
        "eta": "-",
        "artifact_path": "runtime_data/training_history.json",
    }


def build_daily_workflow_summary(
    entry: dict[str, Any],
    *,
    format_trad_data_asset_index_readout: Callable[[], str],
    build_formal_plan_status_for_as_of_date: Callable[..., dict[str, Any]],
    plan_root: Path,
) -> str:
    metadata = history_metadata(entry)
    workflow_id = str(metadata.get("workflow_id") or "-")
    step_name = str(metadata.get("step_name") or entry.get("task_type") or "-")
    if str(entry.get("task_type") or "") == "stock_price":
        repair = (
            metadata.get("required_open_day_snapshot_gap_repair")
            if isinstance(metadata.get("required_open_day_snapshot_gap_repair"), dict)
            else {}
        )
        remain = repair.get("missing_required_total_after")
        data_collection = metadata.get("data_collection") if isinstance(metadata.get("data_collection"), dict) else {}
        index_text = format_trad_data_asset_index_readout()
        if remain is not None:
            return f"workflow={workflow_id}；步骤={step_name}；缺口修复后剩余={remain}；trad_data_index={index_text}"
        return (
            f"workflow={workflow_id}；步骤={step_name}；"
            f"date={data_collection.get('date') or metadata.get('date') or '-'}；"
            f"success={data_collection.get('success') if 'success' in data_collection else '-'}；"
            f"trad_data_index={index_text}"
        )
    if str(entry.get("task_type") or "") == "d1d2_evidence_check":
        diag = metadata.get("d1d2_evidence_check") if isinstance(metadata.get("d1d2_evidence_check"), dict) else {}
        generated = diag.get("generated")
        if generated is not None:
            return f"workflow={workflow_id}；步骤={step_name}；证据报告生成={'是' if bool(generated) else '否'}"
    if str(entry.get("task_type") or "") == "stock_selection":
        refresh = (
            metadata.get("style_fit_shadow_refresh")
            if isinstance(metadata.get("style_fit_shadow_refresh"), dict)
            else {}
        )
        if refresh:
            fit_count = int(refresh.get("fit_trader_count") or 0)
            mismatch_count = int(refresh.get("mismatch_trader_count") or 0)
            return (
                f"workflow={workflow_id}；步骤={step_name}；"
                f"shadow={refresh.get('status') or '-'}；"
                f"fit={fit_count}；mismatch={mismatch_count}"
            )
    if str(entry.get("task_type") or "") == "trader_plan_export":
        as_of_date = str(metadata.get("as_of_date") or "").strip()
        if as_of_date:
            plan_status = build_formal_plan_status_for_as_of_date(
                plan_root=plan_root,
                as_of_date=as_of_date,
            )
            return (
                f"workflow={workflow_id}；步骤={step_name}；"
                f"as_of_date={as_of_date}；"
                f"formal_plan={plan_status.get('today_formal_plan_status_kind') or '-'}；"
                f"formal_exists={'yes' if bool(plan_status.get('current_formal_exists')) else 'no'}"
            )
    return f"workflow={workflow_id}；步骤={step_name}"


def summarize_periodic_history_entry(
    entry: dict[str, Any],
    *,
    build_daily_workflow_summary: Callable[[dict[str, Any]], str],
    format_context_hub_index_readout: Callable[[], str],
    format_trad_data_asset_index_readout: Callable[[], str],
) -> str:
    task_type = str(entry.get("task_type") or "")
    metadata = history_metadata(entry)
    if str(metadata.get("workflow_id") or "").startswith("daily_workflow_"):
        return build_daily_workflow_summary(entry)
    if task_type == "stock_basic":
        refresh = metadata.get("stock_basic_refresh") if isinstance(metadata.get("stock_basic_refresh"), dict) else {}
        return f"records={refresh.get('record_count') or '-'}；文件={Path(str(refresh.get('relative_path') or '-')).name}"
    if task_type == "trading_calendar":
        refresh = (
            metadata.get("trading_calendar_refresh")
            if isinstance(metadata.get("trading_calendar_refresh"), dict)
            else {}
        )
        return f"version={refresh.get('version_date') or '-'}；rows={refresh.get('row_count') or '-'}"
    if task_type == "stock_price" and str(metadata.get("download_mode") or "") == "sector_snapshot":
        types = metadata.get("data_types") if isinstance(metadata.get("data_types"), list) else []
        return f"板块快照={','.join(str(x) for x in types) or '-'}"
    if task_type == "stock_behavior_weekly_prepare":
        prep = (
            metadata.get("stock_behavior_weekly_prepare")
            if isinstance(metadata.get("stock_behavior_weekly_prepare"), dict)
            else {}
        )
        return (
            f"latest_trade_date={prep.get('latest_trade_date') or '-'}；"
            f"窗口={prep.get('prepared_start_date') or '-'}~{prep.get('prepared_end_date') or '-'}；"
            f"补齐={prep.get('refreshed_days') or 0}；"
            f"剩余缺口={prep.get('missing_days') or 0}"
        )
    if task_type == "lgbm_weekly_training":
        train = metadata.get("lgbm_weekly_training") if isinstance(metadata.get("lgbm_weekly_training"), dict) else {}
        style_fit_maintenance = (
            train.get("style_fit_shadow_maintenance")
            if isinstance(train.get("style_fit_shadow_maintenance"), dict)
            else {}
        )
        style_fit_status = str(style_fit_maintenance.get("status") or "")
        style_fit_status_human = {
            "supervised_shadow_pending_refresh_wait_daily_stock_selection": "待正式日选刷新",
            "supervised_shadow_trained": "监督式影子已更新",
            "stale_previous_version_kept": "沿用上一版成功影子",
        }.get(style_fit_status, "")
        style_fit_part = (
            f"；style_fit={style_fit_status or '-'}"
            f"{f'（{style_fit_status_human}）' if style_fit_status_human else ''}"
            if style_fit_maintenance
            else ""
        )
        return (
            f"design={train.get('design_version') or '-'}；"
            f"feature={train.get('feature_set_version') or '-'}；"
            f"Trader={train.get('success_trader_count') or 0}/{train.get('trader_count') or 0}；"
            f"manifest={Path(str(train.get('manifest_path') or '-')).name}"
            f"{style_fit_part}"
        )
    if task_type == "candidate_generation_governance":
        governance = (
            metadata.get("candidate_generation_governance")
            if isinstance(metadata.get("candidate_generation_governance"), dict)
            else {}
        )
        decision = governance.get("decision") if isinstance(governance.get("decision"), dict) else {}
        if governance:
            return (
                f"env={governance.get('env_tag') or '-'}；"
                f"dry_run={governance.get('dry_run') if 'dry_run' in governance else '-'}；"
                f"action={decision.get('action') or '-'}；"
                f"reason={decision.get('reason') or '-'}"
            )
    if task_type == "trade_gate_offline_compare":
        compare = (
            metadata.get("trade_gate_offline_compare")
            if isinstance(metadata.get("trade_gate_offline_compare"), dict)
            else {}
        )
        if compare:
            return (
                f"window={compare.get('window_mode') or '-'}"
                f"/{compare.get('window_days') or '-'}d；"
                f"recommendation={compare.get('recommendation') or '-'}；"
                f"summary={compare.get('summary') or '-'}"
            )
    if task_type == "trading_plan_offline_eval":
        schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
        refresh = (
            metadata.get("fix_jiaqiang_downstream_evidence_refresh")
            if isinstance(metadata.get("fix_jiaqiang_downstream_evidence_refresh"), dict)
            else {}
        )
        refresh_items = refresh.get("items") if isinstance(refresh.get("items"), dict) else {}

        def _refresh_status(item_key: str) -> str:
            node = refresh_items.get(item_key) if isinstance(refresh_items.get(item_key), dict) else {}
            status = str(node.get("status") or "").strip()
            if status:
                return status
            if node.get("generated") is True:
                return "ok"
            if str(node.get("error") or "").strip():
                return "error"
            return "-"

        if refresh_items:
            parts = [
                f"schedule_job_id={schedule_job_id or task_type}",
                f"task_id={entry.get('task_id') or '-'}",
                (
                    "证据刷新="
                    f"profit:{_refresh_status('profit_path_diagnostics')}/"
                    f"rootcause:{_refresh_status('fix_jiaqiang_stage1_rootcause')}/"
                    f"context:{_refresh_status('context_hub_manifest')}"
                ),
                f"context_mongo={format_context_hub_index_readout()}",
            ]
            rootcause = (
                refresh_items.get("fix_jiaqiang_stage1_rootcause")
                if isinstance(refresh_items.get("fix_jiaqiang_stage1_rootcause"), dict)
                else {}
            )
            split_decision = str(rootcause.get("stage2_split_decision") or "").strip()
            readiness = str(rootcause.get("trader_style_divergence_readiness") or "").strip()
            if split_decision:
                parts.append(f"split={split_decision}")
            if readiness:
                parts.append(f"homogeneity={readiness}")
            return "；".join(parts)
    schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
    if task_type == "stock_price":
        data_collection = metadata.get("data_collection") if isinstance(metadata.get("data_collection"), dict) else {}
        parts = [
            f"schedule_job_id={schedule_job_id or task_type}",
            f"task_id={entry.get('task_id') or '-'}",
            f"date={data_collection.get('date') or metadata.get('date') or '-'}",
            f"success={data_collection.get('success') if 'success' in data_collection else '-'}",
            f"trad_data_index={format_trad_data_asset_index_readout()}",
        ]
        return "；".join(parts)
    if schedule_job_id:
        return f"schedule_job_id={schedule_job_id}；task_id={entry.get('task_id') or '-'}"
    return f"task_id={entry.get('task_id') or '-'}；history={entry.get('_file') or '-'}"


def build_periodic_non_training_workbench_rows(
    *,
    schedule: dict[str, str],
    history_entries: list[dict[str, Any]],
    normalize_utc_text: Callable[[object], str],
    summarize_periodic_history_entry: Callable[[dict[str, Any]], str],
) -> list[dict[str, Any]]:
    job_specs: list[dict[str, Any]] = [
        {
            "job_key": "daily_data_collection",
            "job_name_en": "Daily Data Collection",
            "job_name_zh": "每日数据采集",
            "business_meaning_zh": "先把当日行情和关键缺口补齐，后面的选股、计划、训练才不会用旧数据做判断。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_price", "workflow_prefix": "daily_workflow_", "download_mode": "daily"},
        },
        {
            "job_key": "daily_stock_pool_update",
            "job_name_en": "Daily Stock Pool Update",
            "job_name_zh": "每日股票池更新",
            "business_meaning_zh": "先把可交易候选池更新好，Trader 和后续风格分工才有正确教材。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_pool_update", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_stock_selection",
            "job_name_en": "Daily Stock Selection",
            "job_name_zh": "每日选股",
            "business_meaning_zh": "给不同 Trader 推送更贴风格的候选池，直接影响后续命中率和效率。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_selection", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_trader_plan_export",
            "job_name_en": "Daily Trader Plan Export",
            "job_name_zh": "每日交易计划生成",
            "business_meaning_zh": "把当日多 Trader 的计划落盘，供人审阅、回放和后续执行链消费。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "trader_plan_export", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_d1d2_evidence_check",
            "job_name_en": "Daily D1D2 Evidence Check",
            "job_name_zh": "每日 D1D2 证据护栏",
            "business_meaning_zh": "检查计划主链的关键证据是否完整，避免计划生成了但证据链断裂。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "d1d2_evidence_check", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_signal_generation",
            "job_name_en": "Daily Signal Generation",
            "job_name_zh": "每日信号生成",
            "business_meaning_zh": "把 Trader 计划转成可执行信号，直接影响当天有没有东西可审、可下、可回放。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "signal_generation", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "stock_basic_refresh",
            "job_name_en": "Stock Basic Refresh",
            "job_name_zh": "股票基础信息刷新",
            "business_meaning_zh": "刷新上市、退市、停牌等底层状态，避免把不能交易的票当成可交易。",
            "frequency": "每周",
            "cron_key": "stock_basic_refresh",
            "match": {"task_type": "stock_basic"},
        },
        {
            "job_key": "weekly_trading_calendar_update",
            "job_name_en": "Trading Calendar Update",
            "job_name_zh": "交易日历刷新",
            "business_meaning_zh": "先把交易日历校准好，回测、离线评估和周度任务才不会日期错位。",
            "frequency": "每周",
            "cron_key": "weekly_trading_calendar_update",
            "match": {"task_type": "trading_calendar"},
        },
        {
            "job_key": "weekly_sector_snapshot_update",
            "job_name_en": "Sector Snapshot Update",
            "job_name_zh": "板块快照归档",
            "business_meaning_zh": "沉淀板块列表和成分股快照，保证按历史日期回放时还能拿到当时的板块口径。",
            "frequency": "每周",
            "cron_key": "weekly_sector_snapshot_update",
            "match": {
                "task_type": "stock_price",
                "schedule_job_id": "weekly_sector_snapshot_update",
                "download_mode": "sector_snapshot",
            },
        },
        {
            "job_key": "stock_behavior_weekly_prepare",
            "job_name_en": "Stock Behavior Weekly Prepare",
            "job_name_zh": "股性周训前补缺",
            "business_meaning_zh": "在正式周训前把最近窗口的股性文件补齐，避免选股模型吃到缺列或旧列，误判哪版更赚钱。",
            "frequency": "每周",
            "cron_key": "stock_selection_lgbm_weekly_workflow",
            "match": {"task_type": "stock_behavior_weekly_prepare", "workflow_prefix": "weekly_lgbm_training_"},
        },
        {
            "job_key": "candidate_generation_governance",
            "job_name_en": "Candidate Generation Governance",
            "job_name_zh": "候选生成治理",
            "business_meaning_zh": "看候选生成 challenger 是否值得晋升，避免坏候选污染主链。",
            "frequency": "每周",
            "cron_key": "candidate_generation_governance",
            "match": {"task_type": "candidate_generation_governance"},
        },
        {
            "job_key": "trading_plan_offline_eval",
            "job_name_en": "Trading Plan Offline Eval",
            "job_name_zh": "交易计划离线评估",
            "business_meaning_zh": "用正式回放检查计划到底赚不赚钱、回撤大不大，是周度治理的核心证据。",
            "frequency": "每周",
            "cron_key": "trading_plan_offline_eval",
            "match": {"task_type": "trading_plan_offline_eval", "schedule_job_id": "trading_plan_offline_eval"},
        },
        {
            "job_key": "trade_gate_offline_compare",
            "job_name_en": "Trade Gate Offline Compare",
            "job_name_zh": "Trade Gate 离线对照",
            "business_meaning_zh": "验证交易门禁有没有帮你少踩坑，避免收益只是靠放松风控换来的。",
            "frequency": "每周",
            "cron_key": "trade_gate_offline_compare",
            "match": {"task_type": "trade_gate_offline_compare"},
        },
        {
            "job_key": "weekly_governance_review",
            "job_name_en": "Weekly Governance Review",
            "job_name_zh": "周治理总复盘",
            "business_meaning_zh": "把周度关键证据合并成一份总回执，方便判断下周该继续练、该治理，还是该暂停。",
            "frequency": "每周",
            "cron_key": "weekly_governance_review",
            "match": {"task_type": "weekly_governance_review", "schedule_job_id": "weekly_governance_review"},
        },
    ]

    rows: list[dict[str, Any]] = []
    for spec in job_specs:
        match_kwargs = spec.get("match") if isinstance(spec.get("match"), dict) else {}
        matched = match_periodic_history_entries(history_entries, **match_kwargs)
        latest = matched[0] if matched else {}
        rows.append(
            {
                "job_key": str(spec["job_key"]),
                "job_name_en": str(spec["job_name_en"]),
                "job_name_zh": str(spec["job_name_zh"]),
                "business_meaning_zh": str(spec["business_meaning_zh"]),
                "frequency": str(spec["frequency"]),
                "cron": str(schedule.get(str(spec["cron_key"])) or "-"),
                "last_started_at": normalize_utc_text(latest.get("started_at")),
                "last_finished_at": normalize_utc_text(latest.get("completed_at")),
                "last_status": str(latest.get("status") or "N/A"),
                "last_result_summary": summarize_periodic_history_entry(latest) if latest else "暂无自动执行历史",
                "progress_pct": "-",
                "eta": "-",
                "artifact_path": (
                    f"data_cache/data_update_history/{latest.get('_file')}"
                    if latest and str(latest.get("_file") or "").strip()
                    else "data_cache/data_update_history/"
                ),
            }
        )
    return rows


def build_periodic_workbench_rows(
    *,
    schedule: dict[str, str],
    history_entries: list[dict[str, Any]],
    rl_latest: dict[str, dict[str, Any]],
    manual_training_report: dict[str, Any],
    manual_training_progress: dict[str, Any],
    active_training_tasks: list[dict[str, Any]],
    market_env_last: dict[str, Any],
    sector_env_last: dict[str, Any],
    market_env_pointer: dict[str, Any],
    sector_env_snapshot: dict[str, Any],
    weekly_evidence: dict[str, Any],
    weekly_governance: dict[str, Any],
    load_manifest_summary: Callable[[object], dict[str, Any]],
    normalize_utc_text: Callable[[object], str],
    format_metric_float: Callable[[object], str],
    format_progress_pct: Callable[[object], str],
    format_eta_compact: Callable[[object], str],
    summarize_periodic_history_entry: Callable[[dict[str, Any]], str],
    summarize_active_training_profile: Callable[[dict[str, Any]], str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rows.append(
        build_rl_regular_training_workbench_row(
            rl_latest,
            load_manifest_summary=load_manifest_summary,
            normalize_utc_text=normalize_utc_text,
        )
    )

    manual_training_results = (
        manual_training_report.get("results_by_trader_type")
        if isinstance(manual_training_report.get("results_by_trader_type"), dict)
        else {}
    )
    manual_training_acceptance = (
        manual_training_report.get("acceptance_summary")
        if isinstance(manual_training_report.get("acceptance_summary"), dict)
        else {}
    )
    manual_training_completed = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        if isinstance(node, dict) and str(node.get("status") or "").strip().lower() == "done"
    )
    manual_training_quality = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict)
        and isinstance(result, dict)
        and isinstance(promotion.get("challenger_compare_summary"), dict)
        and promotion.get("challenger_compare_summary", {}).get("quality_gate_passed") is True
    )
    manual_training_promoted = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict) and isinstance(result, dict) and promotion.get("promoted") is True
    )
    if not manual_training_completed:
        manual_training_completed = sorted(
            str(x) for x in list(manual_training_acceptance.get("completed_traders") or []) if str(x).strip()
        )
    if not manual_training_quality:
        manual_training_quality = sorted(
            str(x)
            for x in list(manual_training_acceptance.get("quality_gate_passed_traders") or [])
            if str(x).strip()
        )
    if not manual_training_promoted:
        manual_training_promoted = sorted(
            str(x) for x in list(manual_training_acceptance.get("promoted_traders") or []) if str(x).strip()
        )
    manual_training_turnover_ratio = format_metric_float(
        manual_training_acceptance.get("turnover_cost_ratio_mean")
    )
    manual_training_status = str(
        manual_training_progress.get("status") or manual_training_report.get("status") or "N/A"
    )
    rows.append(
        {
            "job_key": "rl_manual_compat_training",
            "job_name_en": "RL Manual Formal Batch",
            "job_name_zh": "RL 手工正式训练",
            "business_meaning_zh": "手工触发正式训练批次，允许按需要放大训练量或指定 trader，但不再维护第二套独立训练主链；旧 high_budget 只按兼容别名理解。",
            "frequency": "人工触发",
            "cron": "-",
            "last_started_at": normalize_utc_text(
                manual_training_progress.get("started_at_utc") or manual_training_report.get("started_at_utc")
            ),
            "last_finished_at": normalize_utc_text(
                manual_training_progress.get("finished_at_utc") or manual_training_report.get("finished_at_utc")
            ),
            "last_status": manual_training_status,
            "last_result_summary": (
                f"完成={len(manual_training_completed)}；"
                f"过质量门={len(manual_training_quality)}；"
                f"晋升={','.join(manual_training_promoted) or '-'}；"
                f"batch_id={str(manual_training_report.get('batch_id') or '-')}；"
                f"换手成本比均值={manual_training_turnover_ratio}"
            ),
            "progress_pct": format_progress_pct(manual_training_progress.get("progress_pct")),
            "eta": format_eta_compact(manual_training_progress.get("eta_seconds")),
            "artifact_path": str(
                manual_training_progress.get("_progress_path")
                or manual_training_report.get("_report_path")
                or "runtime_data/tmp/rl_training_batch_last.json"
            ),
        }
    )

    rows.append(
        {
            "job_key": "market_env_training",
            "job_name_en": "Market Env Training",
            "job_name_zh": "市场环境模型训练",
            "business_meaning_zh": "持续刷新市场环境识别能力，为 RL 训练和交易计划提供市场阶段/趋势/强度等环境输入，不直接给买卖指令。",
            "frequency": "每周",
            "cron": str(schedule.get("market_env_training") or "-"),
            "last_started_at": normalize_utc_text(market_env_last.get("created_at_utc")),
            "last_finished_at": normalize_utc_text(market_env_last.get("created_at_utc")),
            "last_status": str(market_env_last.get("status") or "N/A"),
            "last_result_summary": (
                f"window={market_env_last.get('window_days') or '-'}d；"
                f"active_model={market_env_pointer.get('model_version_id') or market_env_last.get('model_version_id') or '-'}；"
                f"facts_latest={extract_market_env_pointer_trade_date_max(market_env_pointer)}；"
                f"profile={market_env_pointer.get('model_feature_profile') or '-'}"
                f"/{market_env_pointer.get('model_feature_count') or '-'}维"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(
                market_env_pointer.get("_pointer_path")
                or market_env_last.get("manifest_path")
                or "runtime_data/market_env_training_history.json"
            ),
        }
    )

    rows.append(
        {
            "job_key": "sector_env_training",
            "job_name_en": "Sector Env Training",
            "job_name_zh": "板块环境模型训练",
            "business_meaning_zh": "持续刷新板块热点与强度识别能力，为 RL 和计划层提供板块环境输入，不直接给买卖指令。",
            "frequency": "每周",
            "cron": str(schedule.get("sector_env_training") or "-"),
            "last_started_at": normalize_utc_text(sector_env_last.get("created_at_utc")),
            "last_finished_at": normalize_utc_text(sector_env_last.get("created_at_utc")),
            "last_status": str(sector_env_last.get("status") or "N/A") if sector_env_last else "N/A",
            "last_result_summary": (
                f"window={sector_env_last.get('window_days') or '-'}d；"
                f"model={sector_env_snapshot.get('model_version_id') or sector_env_last.get('model_version_id') or '-'}；"
                f"calibration_ready={sector_env_snapshot.get('ready') if sector_env_snapshot else '-'}；"
                f"status={sector_env_snapshot.get('status') or '-'}"
                if sector_env_last
                else "暂无板块模型训练历史"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(
                sector_env_snapshot.get("_snapshot_path")
                or sector_env_last.get("manifest_path")
                or "runtime_data/sector_env_training_history.json"
            ),
        }
    )

    lgbm_histories = match_periodic_history_entries(
        history_entries,
        task_type="lgbm_weekly_training",
        workflow_prefix="weekly_lgbm_training_",
    )
    latest_lgbm = lgbm_histories[0] if lgbm_histories else {}
    lgbm_meta = history_metadata(latest_lgbm)
    lgbm_train = lgbm_meta.get("lgbm_weekly_training") if isinstance(lgbm_meta.get("lgbm_weekly_training"), dict) else {}
    rows.append(
        {
            "job_key": "lgbm_weekly_training",
            "job_name_en": "LGBM Weekly Training",
            "job_name_zh": "LGBM 周度正式训练",
            "business_meaning_zh": "周度刷新正式选股排序模型，直接影响下周候选股票排序质量，目标是更快筛出更值得买的票。",
            "frequency": "每周",
            "cron": str(schedule.get("stock_selection_lgbm_weekly_workflow") or "-"),
            "last_started_at": normalize_utc_text(latest_lgbm.get("started_at")),
            "last_finished_at": normalize_utc_text(latest_lgbm.get("completed_at")),
            "last_status": str(latest_lgbm.get("status") or "N/A"),
            "last_result_summary": summarize_periodic_history_entry(latest_lgbm) if latest_lgbm else "暂无自动执行历史",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(
                lgbm_train.get("manifest_path")
                or (
                    f"data_cache/data_update_history/{latest_lgbm.get('_file')}"
                    if latest_lgbm and str(latest_lgbm.get("_file") or "").strip()
                    else "data_cache/data_update_history/"
                )
            ),
        }
    )

    rows.append(
        {
            "job_key": "weekly_evidence_progress",
            "job_name_en": "Weekly Evidence Progress",
            "job_name_zh": "周度证据进度",
            "business_meaning_zh": "统计周度离线评估证据积累到哪一步，用来判断策略晋升是否已经有足够周数支撑。",
            "frequency": "每周",
            "cron": str(schedule.get("trading_plan_offline_eval") or "-"),
            "last_started_at": "-",
            "last_finished_at": normalize_utc_text(weekly_evidence.get("generated_at")),
            "last_status": str(weekly_evidence.get("status") or "N/A"),
            "last_result_summary": (
                f"unique_weeks={((weekly_evidence.get('summary') or {}).get('unique_window_ends') or '-')}; "
                f"weeks_remaining={((weekly_evidence.get('summary') or {}).get('weeks_remaining') or '-')}"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/weekly_evidence_progress_last.json",
        }
    )

    rows.append(
        {
            "job_key": "weekly_governance_review",
            "job_name_en": "Weekly Governance Review",
            "job_name_zh": "周评审治理产物",
            "business_meaning_zh": "把周度治理证据聚合成正式回执，帮助判断权重校准、回放治理、策略门禁是否健康。",
            "frequency": "每周",
            "cron": str(schedule.get("weekly_governance_review") or "-"),
            "last_started_at": "-",
            "last_finished_at": normalize_utc_text(weekly_governance.get("generated_at")),
            "last_status": str(weekly_governance.get("status") or "N/A"),
            "last_result_summary": f"window_end={weekly_governance.get('window_end') or '-'}",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/weekly_governance_review_last.json",
        }
    )

    active_by_job = {
        canonical_training_job_key(node.get("job_key")): dict(node)
        for node in active_training_tasks
        if isinstance(node, dict) and str(node.get("job_key") or "").strip()
    }
    return [
        overlay_row_with_active_training_task(
            row,
            active_by_job.get(canonical_training_job_key(row.get("job_key"))),
            normalize_utc_text=normalize_utc_text,
            format_progress_pct=format_progress_pct,
            format_eta_compact=format_eta_compact,
            summarize_profile=summarize_active_training_profile,
        )
        for row in rows
    ]
