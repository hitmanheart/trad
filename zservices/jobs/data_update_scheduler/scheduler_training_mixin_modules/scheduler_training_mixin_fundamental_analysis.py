"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_fundamental_analysis.py
文件名：scheduler_training_mixin_fundamental_analysis.py
文件职责：从 scheduler_training_mixin.py 拆分：基本面分析/对手分析等训练侧任务（facts-only）。
"""

from __future__ import annotations

import datetime
import json
import logging
import os
from typing import TYPE_CHECKING, Any

from ..defaults import DEFAULT_MAX_FUNDAMENTAL_SYMBOLS, DEFAULT_TOP_N_SELECTIONS
from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..scheduler_config import DataUpdateSchedulerConfig

def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行基本面分析任务。

    当前版本：
    - 这是 scheduler 的独立历史分析/监控任务（facts-only），不是正式赚钱主链；
    - 不参与正式选股、正式 RL 训练、正式交易计划生成的默认输入闭环；
    - 通过 StockPoolManager 获取股票池；
    - 使用本地 `daily_basic` 共享服务对部分股票做 facts-only 基本面评分；
    - 将评分摘要写入 task.metadata['fundamental_summary']。
    """
    try:
        from share.contracts.candidate_generation_contracts import (
            CandidateGenerationRequest,
        )
        from share.utils.daily_basic_fundamental_service import (
            LocalDailyBasicFundamentalService,
        )
        from trad_data.stock_pool_factory import StockPoolManagerFactory
        from zservices.trading.candidate_generation_service import (
            generate_candidates_by_trader,
        )

        logger.info(
            "[%s] 开始独立历史基本面分析任务（facts-only，非正式赚钱主链）...",
            trace_id,
        )

        # 获取股票池（与股票池更新步骤使用相同的 SSOT）
        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)

        if not spm.is_initialized:
            spm.initialize()

        # 股票池：统一使用核心 Universe（V1 单一策略）
        stock_pool = spm.get_stock_pool()

        if stock_pool is None or stock_pool.empty:
            msg = "股票池为空，无法执行基本面分析"
            task.error_message = msg
            logger.error(f"[{trace_id}] {msg}")
            return False

        # 控制单次分析的股票数量，避免过长运行时间
        max_symbols = int(
            task.metadata.get("max_fundamental_symbols", DEFAULT_MAX_FUNDAMENTAL_SYMBOLS)
        )
        top_n = int(task.metadata.get("top_n", DEFAULT_TOP_N_SELECTIONS))

        # 提取股票代码列表（列名 symbol 为主，回退到索引）。
        #
        # 业务语义（关键）：
        # - fundamental_analysis 是“高成本步骤”，因此需要先做候选预收敛
        #   （从 4000+ 缩到 200 左右）；
        # - 若直接取 symbols[:max_symbols]，会退化为“按 CSV/字母序随缘挑前 200”，不具业务意义；
        # - 这里使用本地可得、覆盖最稳定的 V1 指标（成交额/流通市值）构造一个
        #   确定性的候选排序，让进入基本面分析的 200 只更接近“可交易且更有代表性”的集合。
        symbols: list[str]
        candidate_score_by_symbol: dict[str, float | None] = {}
        try:
            pool_symbols = (
                stock_pool["symbol"].astype(str).tolist()
                if "symbol" in stock_pool.columns
                else [str(s) for s in list(stock_pool.index)]
            )
            cg_req = CandidateGenerationRequest(
                as_of_date=datetime.date.today().isoformat(),
                universe_symbols=pool_symbols,
                trader_types=["stable"],
                max_candidates_by_trader={"stable": int(max_symbols)},
                market_env=None,
                trace_id=trace_id,
            )
            cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool)
            symbols = cg_res.candidate_symbols_by_trader.get("stable") or pool_symbols
            stable_scores = cg_res.candidate_scores_by_trader.get("stable") or []
            for item in stable_scores:
                sym = item.get("symbol")
                score = item.get("score")
                if sym and score is not None:
                    try:
                        candidate_score_by_symbol[str(sym)] = float(score)
                    except Exception:
                        candidate_score_by_symbol[str(sym)] = None
        except Exception as exc:  # pragma: no cover - 防御性兜底
            logger.warning(
                "[%s] CandidateGeneration 失败，将回退为 symbol 排序: %s",
                trace_id,
                exc,
            )
            if "symbol" in stock_pool.columns:
                symbols = stock_pool["symbol"].astype(str).sort_values().tolist()
            else:
                symbols = [str(s) for s in list(stock_pool.index)]

        if not symbols:
            msg = "股票池中无可用股票代码，无法执行基本面分析"
            task.error_message = msg
            logger.error(f"[{trace_id}] {msg}")
            return False

        analysis_as_of_date = str(task.metadata.get("as_of_date") or "").strip()
        if not analysis_as_of_date:
            analysis_as_of_date = datetime.date.today().isoformat()
        analysis_as_of_yyyymmdd = analysis_as_of_date.replace("-", "")[:8]

        fundamental_service = LocalDailyBasicFundamentalService()
        snapshot = fundamental_service.load_snapshot(analysis_as_of_yyyymmdd)
        if snapshot.empty:
            logger.warning(
                "[%s] 本地 daily_basic 快照缺失或为空，将输出 facts-only 空分析结果: as_of=%s",
                trace_id,
                analysis_as_of_yyyymmdd,
            )

        summary: dict[str, dict[str, object]] = {}
        analyzed = 0

        selected_for_analysis = symbols[:max_symbols]
        for symbol in selected_for_analysis:
            candidate_score = candidate_score_by_symbol.get(str(symbol))
            result: dict[str, Any] | None = None
            try:
                result = fundamental_service.get_analysis(
                    symbol=str(symbol),
                    as_of_yyyymmdd=analysis_as_of_yyyymmdd,
                )
            except Exception as e:  # pragma: no cover - 保留兜底
                logger.warning(
                    f"[{trace_id}] 本地 daily_basic 基本面分析失败: {symbol}, 错误: {e}",
                    exc_info=True,
                )
                summary[str(symbol)] = {
                    "score": None,
                    "rating": None,
                    "candidate_score": candidate_score,
                    "error": f"daily_basic_analysis_failed:{e}",
                }
                continue

            if not isinstance(result, dict) or not result:
                summary[str(symbol)] = {
                    "score": None,
                    "rating": None,
                    "candidate_score": candidate_score,
                    "error": f"daily_basic_snapshot_missing:{analysis_as_of_yyyymmdd}",
                }
                continue

            score = result.get("comprehensive_score")
            rating = result.get("rating")
            summary[str(symbol)] = {
                "score": score,
                "rating": rating,
                "candidate_score": candidate_score,
            }
            analyzed += 1

        # 基于基本面综合评分排序，供后续任务复用（候选预收敛）
        ranked_items = sorted(
            summary.items(),
            key=lambda kv: (
                1 if kv[1].get("score") is not None else 0,
                (kv[1].get("score") or 0),
                (kv[1].get("candidate_score") or 0),
            ),
            reverse=True,
        )
        # Top-N 概要：保持原行为，避免在 metadata 中存放过大结构
        top_items = ranked_items[:top_n]

        task.metadata["fundamental_summary"] = {
            "chain_boundary": "historical_analysis_only",
            "mainline_affects_formal_selection": False,
            "mainline_affects_formal_rl_training": False,
            "mainline_affects_formal_trading_plan": False,
            "fundamental_data_mode": "daily_basic",
            "analysis_backend": "local_daily_basic_fundamental_service",
            "analysis_as_of_date": analysis_as_of_date,
            "workflow_id": task.metadata.get("workflow_id"),
            "universe_size": len(symbols),
            "candidate_selection": {
                "method": "candidate_generation_service",
                "max_fundamental_symbols": max_symbols,
                "selected_universe_size": len(selected_for_analysis),
                "score_formula": (
                    "cg_v1: stable = log1p(avg_amount_wanyuan)*0.7 + log1p(float_mv_yi)*0.3"
                ),
            },
            "analyzed_count": analyzed,
            "top_symbols": [
                {
                    "symbol": sym,
                    "score": info.get("score"),
                    "rating": info.get("rating"),
                }
                for sym, info in top_items
            ],
            # ranked_symbols：提供给后续 stock_selection / 计划等步骤做候选预收敛，
            # 默认规模受 max_fundamental_symbols 限制（defaults.py: 200）。
            "ranked_symbols": [
                {
                    "symbol": sym,
                    "score": info.get("score"),
                    "rating": info.get("rating"),
                    "candidate_score": info.get("candidate_score"),
                    "error": info.get("error"),
                    "rank": idx,
                }
                for idx, (sym, info) in enumerate(ranked_items, start=1)
            ],
        }

        logger.info(
            f"[{trace_id}] 独立历史基本面分析完成: 总股票数={len(symbols)}, 已分析={analyzed}, "
            f"Top{top_n} 已写入 metadata（facts-only，非正式赚钱主链）"
        )
        return True

    except Exception as e:  # pragma: no cover
        logger.error(f"[{trace_id}] 基本面分析任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False


def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行对手盘分析任务（监控任务，不阻断当日计划产出）。

    当前版本：
    - 通过 OpponentValidatorService 执行一次“周度汇总/验证”（若缺数据则 skipped）；
    - 结果写入 task.metadata["opponent_validation"]；
    - 导入失败/依赖缺失时不抛异常，改为可观测 skipped（避免红灯噪音）。
    """
    try:
        from zservices.jobs.opponent_validator_service import get_validator_service
    except Exception as exc:  # pragma: no cover
        summary = {
            "status": "skipped",
            "reason": "validator_service_import_failed",
            "error": str(exc),
        }
        task.metadata["opponent_validation"] = summary
        logger.warning(
            f"[{trace_id}] 对手盘验证服务不可用，跳过监控任务: {exc}",
            exc_info=True,
        )
        return True

    logger.info(f"[{trace_id}] 开始对手盘分析/验证任务(监控)...")

    try:
        service = get_validator_service(
            validation_window=int(task.metadata.get("validation_window", 3))
        )
        summary = service.run_weekly_validation(trace_id=trace_id)
    except Exception as exc:  # pragma: no cover
        summary = {
            "status": "skipped",
            "reason": "validator_service_runtime_error",
            "error": str(exc),
        }
        task.metadata["opponent_validation"] = summary
        logger.warning(
            f"[{trace_id}] 对手盘验证执行异常，跳过监控任务: {exc}",
            exc_info=True,
        )
        return True

    task.metadata["opponent_validation"] = summary

    status = str(summary.get("status") or "")
    if status in {"success", "skipped"}:
        if status == "success":
            total = summary.get("total_predictions")
            accuracy = summary.get("overall_accuracy")
            logger.info(
                f"[{trace_id}] 对手盘验证完成: total={total}, accuracy={accuracy}"
            )
        else:
            reason = summary.get("reason")
            logger.info(f"[{trace_id}] 对手盘验证跳过: reason={reason}")
        return True

    error_msg = str(summary.get("error") or "OpponentAnalyzer 验证失败")
    task.error_message = error_msg
    logger.error(f"[{trace_id}] 对手盘验证返回错误状态: {error_msg}")
    return False
