from __future__ import annotations

from typing import TYPE_CHECKING

from .state_store import DataUpdateTask

if TYPE_CHECKING:
    from .scheduler import DataUpdateScheduler

def execute_stock_selection(scheduler, task: DataUpdateTask, trace_id: str) -> bool:
    """执行智能选股任务（每日工作流中唯一的生产选股调度入口）。

    当前版本：
    - 通过选股服务组件构造 StockSelectionRequest（基于股票池 SSOT）；
    - 使用 StockSelector.select_with_contract 执行选股；
    - 将选股结果摘要写入 task.metadata['stock_selection']。

    生产约束（见 fix-shuli-11）：
    - 本方法只允许通过 StockPoolManager → UnifiedSymbolService → StockSelectionService
      获取股票 universe，不得在此处手写 symbol 列表或绕过选股官；
    - 如需在特定任务中覆盖 universe，必须通过上游配置/contract 显式传入。
    """
    logger = scheduler.logger
    try:
        from datetime import datetime as _dt

        import pandas as pd

        from config import get_config
        from strategies.stock_selector_moe import create_stock_selector
        from zinfra.persistence.unified_data_manager_factory import (
            get_unified_data_manager_factory,
        )
        from zservices.trading.candidate_generation_service import (
            generate_candidates_by_trader,
            write_candidate_generation_snapshot,
        )
        from zservices.trading.candidate_generation_config_registry import (
            get_candidate_generation_config_registry,
            load_effective_candidate_generation_config,
        )
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            run_stock_selection,
        )

        logger.info(f"[{trace_id}] 开始智能选股任务...")

        cfg = get_config()
        selector_cfg = cfg.get("stock_selector", {}) if isinstance(cfg, dict) else {}
        selector_version_id: str | None = None

        # 如配置版本注册表中存在“当前生产版本”，在基础配置上叠加该版本配置。
        try:
            from zservices.trading.stock_selector_config_registry import (
                load_effective_stock_selector_config,
            )

            selector_cfg, selector_version_id = load_effective_stock_selector_config(
                selector_cfg,
                env_tag=task.metadata.get("stock_selector_env_tag"),
            )
            if selector_version_id:
                task.metadata.setdefault("stock_selector_config", {})
                task.metadata["stock_selector_config"]["version_id"] = selector_version_id
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[%s] 加载 StockSelector 配置版本失败，将继续使用基础配置: %s",
                trace_id,
                exc,
            )

        # 构造 StockSelector，优先注入统一数据管理器以便技术指标计算
        data_manager_factory = get_unified_data_manager_factory()
        data_manager = data_manager_factory.get_instance(source="local")
        selector = create_stock_selector(selector_cfg, data_manager=data_manager)

        # 构造选股请求：日期取当前日期（允许上游覆盖），universe 默认来自股票池 SSOT
        as_of_date = task.metadata.get("as_of_date") or _dt.now().strftime("%Y-%m-%d")
        risk_profile = task.metadata.get("risk_profile", "neutral")

        # 多 Trader 支持：若未提供 trader_types，则保持旧行为只跑单个 trader_type（默认 stable）
        trader_types: list[str] | None = task.metadata.get("trader_types")
        if trader_types:
            normalized_trader_types = [str(t).lower() for t in trader_types if str(t).strip()]
        else:
            normalized_trader_types = [str(task.metadata.get("trader_type", "stable")).lower()]

        # primary_trader_type：用于保持旧的 stock_selection 元数据结构与下游兼容
        primary_trader_type = "stable" if "stable" in normalized_trader_types else normalized_trader_types[0]

        # 先构造一次“默认请求”以获取 SSOT universe（用于 fallback / 交集约束）
        base_request = build_stock_selection_request(
            trader_type=primary_trader_type,
            as_of_date=as_of_date,
            risk_profile=risk_profile,
            market_context=None,
            symbol_config=None,
            universe=None,
            trace_id=trace_id,
        )

        if not base_request.universe:
            msg = "选股请求的股票池为空，无法执行智能选股"
            task.error_message = msg
            logger.error(f"[{trace_id}] {msg}")
            return False

        universe_source = "ssot"
        universe = list(base_request.universe)

        # Layer-1：候选预收敛（Candidate Generation，按 trader_type 产出候选集合）
        candidate_universe_by_trader: dict[str, list[str]] | None = None
        candidate_generation_result: dict[str, Any] | None = None
        candidate_generation_version_id: str | None = None
        challenger_candidate_universe_by_trader: dict[str, list[str]] | None = None
        challenger_candidate_generation_result: dict[str, Any] | None = None
        challenger_candidate_generation_version_id: str | None = None
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory
            from share.contracts.candidate_generation_contracts import CandidateGenerationRequest

            factory = StockPoolManagerFactory.get_instance()
            spm = factory.get_stock_pool_manager(config_manager=None)
            if not spm.is_initialized:
                spm.initialize()
            stock_pool = spm.get_stock_pool()

            env_tag = task.metadata.get("stock_selector_env_tag") or "global"
            cg_registry = get_candidate_generation_config_registry(bootstrap=True)
            cg_registry.ensure_bootstrap_defaults(env_tag=str(env_tag))
            cg_cfg, cg_version_id = load_effective_candidate_generation_config({}, env_tag=str(env_tag))
            if cg_version_id:
                cg_cfg = dict(cg_cfg)
                cg_cfg["config_version_id"] = cg_version_id
                candidate_generation_version_id = str(cg_version_id)

            max_candidates_by_trader = task.metadata.get("max_candidates_by_trader")
            if not isinstance(max_candidates_by_trader, dict):
                max_candidates_by_trader = {}
            default_max = int(task.metadata.get("max_candidate_symbols", 200) or 200)
            max_candidates_by_trader.setdefault("stable", default_max)
            max_candidates_by_trader.setdefault("trend", default_max)
            max_candidates_by_trader.setdefault("opportunistic", default_max)
            max_candidates_by_trader.setdefault("explorer", max(default_max, 450))

            cg_req = CandidateGenerationRequest(
                as_of_date=as_of_date,
                universe_symbols=universe,
                trader_types=normalized_trader_types,
                max_candidates_by_trader={str(k).lower(): int(v) for k, v in max_candidates_by_trader.items()},
                market_env=None,
                trace_id=trace_id,
            )
            cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool, config=cg_cfg)
            candidate_universe_by_trader = cg_res.candidate_symbols_by_trader
            candidate_generation_result = cg_res.to_dict()

            if candidate_universe_by_trader:
                universe_source = "candidate_generation"

                runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                cg_path = os.path.join(runtime_dir, "candidate_symbols_by_trader.json")
                write_candidate_generation_snapshot(cg_res, cg_path)
                history_dir = os.path.join(runtime_dir, "candidate_history")
                os.makedirs(history_dir, exist_ok=True)
                dated = os.path.join(history_dir, f"{as_of_date}_candidate_symbols_by_trader.json")
                write_candidate_generation_snapshot(cg_res, dated)
                if candidate_generation_version_id:
                    versioned = os.path.join(
                        history_dir,
                        f"{as_of_date}_candidate_symbols_by_trader__{candidate_generation_version_id}.json",
                    )
                    write_candidate_generation_snapshot(cg_res, versioned)

            # shadow challenger：生成 challenger 候选（不影响生产选股，只落盘对比）
            challenger = cg_registry.get_challenger(str(env_tag))
            if challenger and isinstance(challenger.get("config"), dict):
                challenger_cfg = dict(challenger["config"])
                challenger_candidate_generation_version_id = str(challenger.get("version_id"))
                challenger_cfg["config_version_id"] = challenger_candidate_generation_version_id
                challenger_req = CandidateGenerationRequest(
                    as_of_date=as_of_date,
                    universe_symbols=universe,
                    trader_types=normalized_trader_types,
                    max_candidates_by_trader={str(k).lower(): int(v) for k, v in max_candidates_by_trader.items()},
                    market_env=None,
                    trace_id=trace_id,
                )
                challenger_res = generate_candidates_by_trader(
                    challenger_req,
                    stock_pool=stock_pool,
                    config=challenger_cfg,
                )
                challenger_candidate_universe_by_trader = challenger_res.candidate_symbols_by_trader
                challenger_candidate_generation_result = challenger_res.to_dict()
                if challenger_candidate_universe_by_trader:
                    runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
                    os.makedirs(runtime_dir, exist_ok=True)
                    shadow_dir = os.path.join(runtime_dir, "candidate_shadow")
                    os.makedirs(shadow_dir, exist_ok=True)
                    shadow_path = os.path.join(shadow_dir, "candidate_symbols_by_trader.json")
                    write_candidate_generation_snapshot(challenger_res, shadow_path)
                    history_dir = os.path.join(runtime_dir, "candidate_history")
                    os.makedirs(history_dir, exist_ok=True)
                    dated_shadow = os.path.join(
                        history_dir,
                        f"{as_of_date}_candidate_symbols_by_trader__shadow_{challenger_candidate_generation_version_id}.json",
                    )
                    write_candidate_generation_snapshot(challenger_res, dated_shadow)
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            logger.warning(
                "[%s] CandidateGeneration 失败，将回退到原有候选预收敛逻辑: %s",
                trace_id,
                exc,
                exc_info=True,
            )

        # 候选预收敛（可选）：若同一 workflow 已执行 fundamental_analysis，则优先使用其 ranked_symbols
        workflow_id = task.metadata.get("workflow_id")
        candidate_symbols: list[str] = []
        if workflow_id:
            try:
                for completed_task in scheduler.completed_tasks.values():
                    if completed_task.task_type != DataUpdateTaskType.FUNDAMENTAL_ANALYSIS:
                        continue
                    if completed_task.metadata.get("workflow_id") != workflow_id:
                        continue
                    summary = completed_task.metadata.get("fundamental_summary", {}) or {}
                    ranked = summary.get("ranked_symbols") or []
                    for item in ranked:
                        sym = item.get("symbol")
                        if sym:
                            candidate_symbols.append(str(sym))
                    break
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] 读取 fundamental_summary.ranked_symbols 失败，将回退到 SSOT universe: %s",
                    trace_id,
                    exc,
                )

        if candidate_symbols:
            # 交集约束：确保候选必须属于当前 SSOT universe
            base_set = set(universe)
            candidate_symbols = [s for s in candidate_symbols if s in base_set]
            max_candidates = int(task.metadata.get("max_candidate_symbols", 200) or 200)
            # 仅在未启用 CandidateGeneration 的情况下使用 fundamental_ranked
            if not candidate_universe_by_trader:
                universe = candidate_symbols[: max(0, max_candidates)]
                if universe:
                    universe_source = "fundamental_ranked"

        if not universe:
            # 理论上不应发生（base_request.universe 非空），但防御性兜底
            universe = list(base_request.universe)
            universe_source = "ssot_fallback"

        # market_data 加载 universe：若按 trader_type 生成候选，则使用其并集，避免重复加载
        market_data_universe = universe
        if candidate_universe_by_trader:
            ordered = ["stable", "trend", "opportunistic", "explorer"]
            all_syms: list[str] = []
            for k in ordered:
                all_syms.extend(candidate_universe_by_trader.get(k) or [])
            for k in sorted([x for x in candidate_universe_by_trader.keys() if x not in ordered]):
                all_syms.extend(candidate_universe_by_trader.get(k) or [])
            if challenger_candidate_universe_by_trader:
                for k in ordered:
                    all_syms.extend(challenger_candidate_universe_by_trader.get(k) or [])
                for k in sorted(
                    [x for x in challenger_candidate_universe_by_trader.keys() if x not in ordered],
                ):
                    all_syms.extend(challenger_candidate_universe_by_trader.get(k) or [])
            seen: set[str] = set()
            dedup: list[str] = []
            for s in all_syms:
                if s in seen:
                    continue
                seen.add(s)
                dedup.append(s)
            if dedup:
                market_data_universe = dedup

        # 基于统一数据管理器 + universe 加载真实行情快照
        try:
            market_data = load_equity_market_snapshot(
                as_of_date=as_of_date,
                universe=market_data_universe,
                data_manager=data_manager,
            )
        except Exception as exc:  # noqa: BLE001
            msg = f"加载统一行情数据失败: {exc}"
            logger.error(f"[{trace_id}] {msg}", exc_info=True)
            task.error_message = msg
            return False

        # 每个 trader_type 运行一次选股并截断到对应配额
        max_by_trader = task.metadata.get("max_selections_by_trader") or {}
        default_top_k = int(task.metadata.get("max_selections", 20) or 20)

        by_trader: dict[str, Any] = {}
        shadow_by_trader: dict[str, Any] = {}

        for tt in normalized_trader_types:
            tt_universe = universe
            tt_universe_source = universe_source
            if candidate_universe_by_trader and candidate_universe_by_trader.get(tt):
                tt_universe = candidate_universe_by_trader[tt]
                tt_universe_source = "candidate_generation"

            top_k = default_top_k
            if isinstance(max_by_trader, dict) and tt in max_by_trader:
                try:
                    top_k = int(max_by_trader[tt])
                except Exception:  # pragma: no cover
                    top_k = default_top_k
            # explorer 默认更多：若未显式给配额，则按 60
            if tt == "explorer" and (not isinstance(max_by_trader, dict) or tt not in max_by_trader):
                top_k = 60

            request = build_stock_selection_request(
                trader_type=tt,
                as_of_date=as_of_date,
                risk_profile=risk_profile,
                market_context=None,
                symbol_config=None,
                universe=tt_universe,
                trace_id=trace_id,
            )

            result = run_stock_selection(selector, request, market_data)

            selected = result.selected_symbols[: max(0, top_k)]
            scores = result.scores[: len(selected)] if result.scores else []

            by_trader[tt] = {
                "trader_type": tt,
                "universe_size": len(tt_universe),
                "universe_source": tt_universe_source,
                "selection_count": len(selected),
                "selected_symbols": selected,
                "scores": scores,
                "used_moe": bool(result.used_moe),
                "trace_id": result.trace_id,
            }

            # shadow：同一 selector、同一 market_data，但 universe 换成 challenger 候选集合
            if challenger_candidate_universe_by_trader and challenger_candidate_universe_by_trader.get(tt):
                shadow_universe = challenger_candidate_universe_by_trader.get(tt) or []
                shadow_req = build_stock_selection_request(
                    trader_type=tt,
                    as_of_date=as_of_date,
                    risk_profile=risk_profile,
                    market_context=None,
                    symbol_config=None,
                    universe=shadow_universe,
                    trace_id=trace_id,
                )
                shadow_res = run_stock_selection(selector, shadow_req, market_data)
                shadow_top_k = top_k
                shadow_selected = shadow_res.selected_symbols[: max(0, shadow_top_k)]
                shadow_scores = shadow_res.scores[: len(shadow_selected)] if shadow_res.scores else []
                shadow_by_trader[tt] = {
                    "trader_type": tt,
                    "universe_size": len(shadow_universe),
                    "universe_source": "candidate_generation_shadow",
                    "selection_count": len(shadow_selected),
                    "selected_symbols": shadow_selected,
                    "scores": shadow_scores,
                    "used_moe": bool(shadow_res.used_moe),
                    "trace_id": shadow_res.trace_id,
                }

        primary = by_trader.get(primary_trader_type) or next(iter(by_trader.values()))

        task.metadata["stock_selection"] = {
            "workflow_id": task.metadata.get("workflow_id"),
            "trader_type": primary.get("trader_type"),
            "universe_size": int(primary.get("universe_size", 0) or 0),
            "universe_source": universe_source,
            "selection_count": primary.get("selection_count", 0),
            "selected_symbols": primary.get("selected_symbols", []),
            "scores": primary.get("scores", []),
            "used_moe": primary.get("used_moe", False),
            "trace_id": primary.get("trace_id"),
        }

        task.metadata["stock_selection_by_trader"] = by_trader
        if candidate_generation_result:
            task.metadata["candidate_generation"] = candidate_generation_result
        if shadow_by_trader and challenger_candidate_generation_result:
            task.metadata["candidate_generation_shadow"] = challenger_candidate_generation_result
            task.metadata["stock_selection_shadow_by_trader"] = shadow_by_trader

        # TradeGate：只输出“可回放的门禁决策事实”，不改变任何现有交易行为（WB-1/W10 前置）
        from zservices.trading.trade_gate_service import TradeGateService

        gate_service = TradeGateService()
        trade_gate_by_trader = {
            trader_type: gate_service.decide(
                as_of_date=as_of_date,
                trader_type=trader_type,
                selected_symbols=(by_trader.get(trader_type, {}) or {}).get("selected_symbols", []),
            )
            for trader_type in normalized_trader_types
        }
        task.metadata["trade_gate"] = {
            "gate_version_id": gate_service.gate_version_id,
            "by_trader": trade_gate_by_trader,
        }

        logger.info(
            "[%s] 智能选股完成: universe_size=%d, universe_source=%s, traders=%s",
            trace_id,
            int(primary.get("universe_size", 0) or 0),
            universe_source,
            ",".join(normalized_trader_types),
        )

        # 记录选股器性能统计的快照，供 System Introspection 消费
        try:
            report = selector.get_performance_report()
            status_snapshot = {
                "as_of_date": as_of_date,
                "env_tag": task.metadata.get("stock_selector_env_tag") or "global",
                "selector_version_id": selector_version_id,
                "moe_enabled": bool(report.get("moe_enabled", False)),
                "performance_stats": report.get("performance_stats", {}),
            }
            runtime_dir = os.path.join(scheduler.config.history_dir, "..", "..", "runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)
            status_path = os.path.join(runtime_dir, "stock_selector_status.json")
            with open(status_path, "w", encoding="utf-8") as f:
                json.dump(status_snapshot, f, ensure_ascii=False, indent=2)

            selection_path = os.path.join(runtime_dir, "stock_selection_by_trader.json")
            selection_payload = {
                "as_of_date": as_of_date,
                "universe_source": universe_source,
                "candidate_generation_version_id": candidate_generation_version_id,
                "stock_selector_version_id": selector_version_id,
                "stock_selection_by_trader": by_trader,
                "trade_gate": task.metadata.get("trade_gate"),
                "trace_id": trace_id,
            }

            snapshot_paths = scheduler._persist_stock_selection_snapshot(
                runtime_dir=Path(runtime_dir),
                as_of_date=as_of_date,
                payload=selection_payload,
            )
            task.metadata["stock_selection_snapshot_paths"] = snapshot_paths

            # 选股事实沉淀（SP-07）：按日期落盘，供后续“未来收益/归因/门禁”回放与训练使用。
            #
            # 说明：
            # - runtime_data/stock_selection_by_trader.json 是“最新快照”（会被覆盖）；
            # - 此处额外写入按日期的历史文件，保证未来可计算 t+1/5/20 的收益反馈；
            # - 不改变生产决策语义，仅增加可观测与可回溯能力。
            if shadow_by_trader:
                shadow_payload = {
                    "as_of_date": as_of_date,
                    "universe_source": "candidate_generation_shadow",
                    "candidate_generation_version_id": challenger_candidate_generation_version_id,
                    "stock_selector_version_id": selector_version_id,
                    "stock_selection_by_trader": shadow_by_trader,
                    "trace_id": trace_id,
                }
                shadow_runtime_dir = os.path.join(runtime_dir, "stock_selection_shadow_history")
                os.makedirs(shadow_runtime_dir, exist_ok=True)
                shadow_path = os.path.join(shadow_runtime_dir, f"{as_of_date}_stock_selection_by_trader.json")
                with open(shadow_path, "w", encoding="utf-8") as f:
                    json.dump(shadow_payload, f, ensure_ascii=False, indent=2)
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            logger.warning(f"[{trace_id}] 写入 StockSelector 状态快照失败: {exc}", exc_info=True)

        return True

    except Exception as e:  # pragma: no cover
        logger.error(f"[{trace_id}] 智能选股任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False
