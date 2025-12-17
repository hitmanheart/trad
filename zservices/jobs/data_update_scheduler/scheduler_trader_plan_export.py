from __future__ import annotations

from typing import TYPE_CHECKING

from .state_store import DataUpdateTask

if TYPE_CHECKING:
    from .scheduler import DataUpdateScheduler

def execute_trader_plan_export(scheduler, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 Trader 计划导出任务。

    当前版本实现:
    - 调用统一入口 `generate_trading_plan_for_date` 生成/更新当日计划文件;
    - 从标准路径加载 full_plan, 按 Trader 类型和操作类型做简单聚合;
    - 输出 CSV 汇总报表, 并在 metadata 中记录摘要信息。

    注意:
    - 不在此处直接调用 PaperTradingVenue 或下单逻辑;
    - 仅消费计划文件, 由上游 RL/Trader/选股主线逻辑负责保证计划质量;
    - 不在本任务中自行做选股或再造一套 Trader 决策逻辑, 避免在 TP-2/TP-3 层
      形成第二条“隐形选股/决策主线”。
    """
    logger = scheduler.logger
    try:
        import csv

        from scripts.ai.generate_trading_plan_from_trader import (
            generate_trading_plan_for_date,
        )

        logger.info(f"[{trace_id}] 开始 Trader 计划导出任务...")

        as_of_date: str = task.metadata.get("as_of_date") or datetime.date.today().isoformat()
        trader_types: list[str] | None = task.metadata.get("trader_types")
        generation_cfg: dict[str, Any] = task.metadata.get("plan_generation") or {}
        mode = generation_cfg.get("mode", "generate_if_missing")

        output_root = task.metadata.get("plan_output_root", DEFAULT_TRADER_PLAN_ROOT)
        plan_dir = os.path.join(output_root, as_of_date)
        os.makedirs(plan_dir, exist_ok=True)

        # 尝试基于同一工作流中的智能选股结果构造统一候选池（仅作为 TP-2 的只读约束输入）。
        # 说明：
        # - 若当前 DataUpdateScheduler 实例中存在 task_type=STOCK_SELECTION、且
        #   metadata.workflow_id 与本任务一致的已完成任务，则优先使用其中的
        #   stock_selection.selected_symbols 作为 candidate_symbols；
        # - 未找到或构造失败时，不传入 plan_inputs，TP-2 将保持当前行为不变。
        selected_symbols: list[str] | None = None
        selected_symbols_by_trader: dict[str, list[str]] | None = None
        workflow_id = task.metadata.get("workflow_id")
        if workflow_id:
            try:
                for completed_task in scheduler.completed_tasks.values():
                    if getattr(completed_task, "task_type", None) != DataUpdateTaskType.STOCK_SELECTION:
                        continue
                    completed_meta = getattr(completed_task, "metadata", {}) or {}
                    if completed_meta.get("workflow_id") != workflow_id:
                        continue
                    selection_by_trader = completed_meta.get("stock_selection_by_trader") or {}
                    if isinstance(selection_by_trader, dict) and selection_by_trader:
                        selected_symbols_by_trader = {}
                        for trader_type, payload in selection_by_trader.items():
                            if not isinstance(payload, dict):
                                continue
                            symbols = payload.get("selected_symbols") or []
                            if isinstance(symbols, list) and symbols:
                                selected_symbols_by_trader[str(trader_type)] = [str(sym) for sym in symbols]

                    selection_meta = completed_meta.get("stock_selection") or {}
                    symbols = selection_meta.get("selected_symbols") or []
                    if isinstance(symbols, list) and symbols:
                        selected_symbols = [str(sym) for sym in symbols]

                    if selected_symbols_by_trader or selected_symbols:
                        if selected_symbols_by_trader:
                            logger.info(
                                "[%s] 从已完成的智能选股任务中获取到 candidate_symbols_by_trader, "
                                "traders=%d",
                                trace_id,
                                len(selected_symbols_by_trader),
                            )
                        else:
                            logger.info(
                                "[%s] 从已完成的智能选股任务中获取到 candidate_symbols, size=%d",
                                trace_id,
                                len(selected_symbols or []),
                            )
                        break
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] 从已完成任务中提取选股结果失败, 将不传入 plan_inputs: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

        # 根据配置和 trader_types 决定需要使用的计划文件集合
        plan_files: list[str] = []

        def _plan_path_for(tr_type: str | None) -> str:
            name = f"trading_plan_{tr_type}.json" if tr_type else "trading_plan_default.json"
            return os.path.join(plan_dir, name)

        if mode == "read_only":
            # 仅消费已有文件
            if trader_types:
                for tr_type in trader_types:
                    path = _plan_path_for(tr_type)
                    if os.path.exists(path):
                        plan_files.append(path)
            else:
                path = _plan_path_for("default")
                if os.path.exists(path):
                    plan_files.append(path)
        else:
            # 生成缺失文件或强制重建
            if trader_types:
                for tr_type in trader_types:
                    path = _plan_path_for(tr_type)
                    if mode == "force_regenerate" or not os.path.exists(path):
                        logger.info(
                            f"[{trace_id}] 调用 generate_trading_plan_for_date 生成计划 "
                            f"[mode={mode}, trader_type={tr_type}, path={path}]"
                        )
                        plan_inputs = None
                        candidate_symbols = None
                        if selected_symbols_by_trader and tr_type in selected_symbols_by_trader:
                            candidate_symbols = selected_symbols_by_trader.get(tr_type)
                        elif selected_symbols:
                            candidate_symbols = selected_symbols
                        if candidate_symbols:
                            # 针对当前 trader_type 构造最小 plan_inputs 结构，只提供统一候选池约束。
                            plan_inputs = {
                                tr_type: {
                                    "as_of_date": as_of_date,
                                    "trader_type": tr_type,
                                    "candidate_symbols": candidate_symbols,
                                }
                            }
                        generate_trading_plan_for_date(
                            as_of_date=as_of_date,
                            trader_types=[tr_type],
                            account_config=task.metadata.get("account_config"),
                            output_dir=plan_dir,
                            plan_inputs=plan_inputs,
                        )
                    if os.path.exists(path):
                        plan_files.append(path)
            else:
                path = _plan_path_for("default")
                if mode == "force_regenerate" or not os.path.exists(path):
                    logger.info(
                        f"[{trace_id}] 调用 generate_trading_plan_for_date 生成计划 "
                        f"[mode={mode}, trader_type=default, path={path}]"
                    )
                    plan_inputs = None
                    candidate_symbols = selected_symbols
                    if not candidate_symbols and selected_symbols_by_trader:
                        merged: list[str] = []
                        seen: set[str] = set()
                        for symbols in selected_symbols_by_trader.values():
                            for sym in symbols:
                                if sym in seen:
                                    continue
                                seen.add(sym)
                                merged.append(sym)
                        candidate_symbols = merged
                    if candidate_symbols:
                        # 默认场景：使用 key=default 的 plan_inputs，TP-2 内部会优先按当前 trader_type 查找，
                        # 若找不到则回退到 default。
                        plan_inputs = {
                            "default": {
                                "as_of_date": as_of_date,
                                "trader_type": "default",
                                "candidate_symbols": candidate_symbols,
                            }
                        }
                    generate_trading_plan_for_date(
                        as_of_date=as_of_date,
                        trader_types=None,
                        account_config=task.metadata.get("account_config"),
                        output_dir=plan_dir,
                        plan_inputs=plan_inputs,
                    )
                if os.path.exists(path):
                    plan_files.append(path)

        # 读取 full_plan 进行汇总
        if not plan_files:
            msg = f"计划文件不存在: {plan_dir} 下未找到任何 trading_plan_*.json"
            logger.error(f"[{trace_id}] {msg}")
            summary_payload = {
                "has_plan": False,
                "reason": "plan_file_missing",
                "total_orders": 0,
                "total_value": 0.0,
                "summary_path": "",
                "plan_files": 0,
                "empty_plan_count": 0,
                "error_plan_count": 0,
                "groups": [],
            }
            task.metadata["trader_plan_summary"] = summary_payload

            # 即便没有计划文件, 也写入 runtime 快照, 方便在内省页区分“未生成 vs 生成失败”
            try:
                runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                with open(status_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "as_of_date": as_of_date,
                            "summary": summary_payload,
                        },
                        f,
                        ensure_ascii=False,
                        indent=2,
                    )
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )
            task.error_message = f"plan_file_missing: {plan_dir}"
            return False

        all_orders: list[tuple[str, dict[str, Any], float]] = []
        total_value = 0.0
        plan_count = 0
        empty_plan_count = 0
        error_plan_count = 0
        unknown_plan_status_count = 0

        accepted_statuses = {"success", "ok", "no_signals", "risk_blocked"}
        error_statuses = {"error", "failed", "fail"}

        for path in plan_files:
            try:
                with open(path, encoding="utf-8") as f:
                    full_plan = json.load(f)
            except Exception as e:
                msg = f"加载计划文件失败: {path}: {e}"
                logger.error(f"[{trace_id}] {msg}", exc_info=True)
                task.error_message = msg
                return False

            plan_count += 1
            meta = full_plan.get("plan_metadata") or {}
            trader_type_label = meta.get("trader_type")
            if not trader_type_label:
                # 从文件名推断 trader_type, 例如 trading_plan_stable.json -> stable
                filename = os.path.basename(path)
                if filename.startswith("trading_plan_") and filename.endswith(".json"):
                    trader_type_label = filename[len("trading_plan_") : -len(".json")]
                else:
                    trader_type_label = "default"

            plan = full_plan.get("trading_plan") or {}
            orders: list[dict[str, Any]] = plan.get("orders") or []

            # 统计计划状态：空计划与错误计划数量，便于内省与诊断
            if not orders:
                empty_plan_count += 1
            plan_status = str(plan.get("status") or "").lower()
            if not plan_status:
                unknown_plan_status_count += 1
            elif plan_status in error_statuses:
                error_plan_count += 1
            elif plan_status not in accepted_statuses:
                unknown_plan_status_count += 1

            for order in orders:
                value = float(order.get("value", 0.0) or 0.0)
                total_value += value
                all_orders.append((trader_type_label, order, value))

        if error_plan_count or unknown_plan_status_count:
            msg = (
                "plan_status_invalid: "
                f"error_plan_count={error_plan_count}, "
                f"unknown_plan_status_count={unknown_plan_status_count}"
            )
            logger.error(f"[{trace_id}] {msg}")
            task.error_message = msg

            # 即便失败，也尽可能输出可观测的聚合结果（便于排查“部分成功/部分失败”）。
            groups: dict[tuple[str, str], dict[str, Any]] = {}
            for trader_type_label, order, value in all_orders:
                action = order.get("action") or getattr(
                    order.get("action_type"),
                    "value",
                    "unknown",
                )
                key = (trader_type_label, action)
                grp = groups.setdefault(
                    key,
                    {
                        "trader_type": trader_type_label,
                        "action_type": action,
                        "orders_count": 0,
                        "total_value": 0.0,
                    },
                )
                grp["orders_count"] += 1
                grp["total_value"] += value

            summary_payload = {
                "has_plan": True,
                "reason": msg,
                "total_orders": len(all_orders),
                "total_value": total_value,
                "summary_path": "",
                "plan_files": plan_count,
                "empty_plan_count": empty_plan_count,
                "error_plan_count": error_plan_count,
                "unknown_plan_status_count": unknown_plan_status_count,
                "groups": list(groups.values()),
            }
            task.metadata["trader_plan_summary"] = summary_payload

            # 失败也写入 runtime_data 快照，便于内省定位（禁止“失败但无痕”）。
            try:
                runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                with open(status_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "as_of_date": as_of_date,
                            "summary": summary_payload,
                        },
                        f,
                        ensure_ascii=False,
                        indent=2,
                    )
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )
            return False

        if not all_orders:
            logger.info(f"[{trace_id}] 计划中无订单, 输出空汇总。")
            summary = {
                "has_plan": True,
                "total_orders": 0,
                "total_value": 0.0,
                "summary_path": "",
                "plan_files": plan_count,
                "empty_plan_count": empty_plan_count,
                "error_plan_count": error_plan_count,
                "unknown_plan_status_count": unknown_plan_status_count,
                "groups": [],
            }
            task.metadata["trader_plan_summary"] = summary

            # 写入 runtime_data 快照, 让内省页可以看到“计划存在但为空”的状态
            try:
                runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                with open(status_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "as_of_date": as_of_date,
                            "summary": summary,
                        },
                        f,
                        ensure_ascii=False,
                        indent=2,
                    )
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )
            return True

        # 按 trader_type + action_type 聚合
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for trader_type_label, order, value in all_orders:
            action = order.get("action") or getattr(
                order.get("action_type"),
                "value",
                "unknown",
            )
            key = (trader_type_label, action)
            grp = groups.setdefault(
                key,
                {
                    "trader_type": trader_type_label,
                    "action_type": action,
                    "orders_count": 0,
                    "total_value": 0.0,
                },
            )
            grp["orders_count"] += 1
            grp["total_value"] += value

        # 写入 CSV 汇总
        summary_path = os.path.join(plan_dir, "trading_plan_summary.csv")
        with open(summary_path, "w", encoding="utf-8", newline="") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["trader_type", "action_type", "orders_count", "total_value"])
            for grp in groups.values():
                writer.writerow(
                    [
                        grp["trader_type"],
                        grp["action_type"],
                        grp["orders_count"],
                        f"{grp['total_value']:.2f}",
                    ]
                )

        # total_orders 需要统计所有计划文件中的订单数量, 而不是最后一个文件的 orders 数量
        summary_payload = {
            "has_plan": True,
            "total_orders": len(all_orders),
            "total_value": total_value,
            "summary_path": summary_path,
            # 辅助诊断字段：计划文件数、其中空计划/错误计划数
            "plan_files": plan_count,
            "empty_plan_count": empty_plan_count,
            "error_plan_count": error_plan_count,
            "unknown_plan_status_count": unknown_plan_status_count,
            "groups": list(groups.values()),
        }
        task.metadata["trader_plan_summary"] = summary_payload

        # 写入 runtime_data 快照, 供 System Introspection / Overview 消费
        try:
            runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)
            status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
            with open(status_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "as_of_date": as_of_date,
                        "summary": summary_payload,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            logger.warning(
                "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )

        logger.info(
            f"[{trace_id}] Trader 计划导出完成: orders={len(all_orders)}, "
            f"total_value={total_value:.2f}, summary={summary_path}"
        )
        return True

    except Exception as e:  # pragma: no cover - 防御性兜底
        logger.error(f"[{trace_id}] Trader 计划导出任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False
