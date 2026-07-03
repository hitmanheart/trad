# g:\gp\trad\core\evaluation\feedback_analyzer.py

import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class FeedbackAnalyzer:
    """分析审计日志, 为策略的自我优化提供反馈."""

    def __init__(self, log_dir: str = "logs/audit") -> None:
        """初始化 FeedbackAnalyzer.

        Args:
            log_dir (str, optional): 审计日志目录. 默认为 "logs/audit".

        """
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def load_logs(self, date_str: str | None = None) -> list[dict[str, Any]]:
        """加载指定日期的审计日志.

        Args:
            date_str (str | None, optional): 日期字符串 (YYYYMMDD). 如果为 None, 则加载所有日志.

        Returns:
            List[Dict[str, Any]]: 加载的日志条目列表.

        """
        log_entries = []
        if date_str:
            log_files = list(self.log_dir.glob(f"audit_{date_str}_*.log"))
        else:
            log_files = list(self.log_dir.glob("audit_*.log"))

        for log_file in log_files:
            try:
                with open(log_file, encoding="utf-8") as f:
                    for line in f:
                        try:
                            log_entries.append(json.loads(line))
                        except json.JSONDecodeError:
                            logger.warning("无法解析日志行: %s in file %s", line.strip(), log_file)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
                logger.error("读取审计日志文件失败 %s: %s", log_file, e)

        return log_entries

    def get_all_trace_ids(self) -> list[str]:
        """从所有日志文件中扫描并返回所有唯一的 trace_id.

        Returns:
            List[str]: 唯一的 trace_id 列表.

        """
        all_logs = self.load_logs()
        trace_ids = {trace_id for log in all_logs if isinstance((trace_id := log.get("trace_id")), str)}
        return sorted(list(trace_ids))

    def get_rebalance_cycles(
        self,
        logs: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """从日志中提取完整的再平衡周期（通过 trace_id 关联）.

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表. 如果未提供, 将加载所有日志.
            trace_id (str, optional): 用于筛选特定周期的 trace_id. 如果提供, 只返回该ID的周期.

        Returns:
            Dict[str, Dict[str, Any]]: 以 trace_id 为键, 包含 before, after, error 事件的字典.

        """
        if logs is None:
            logs = self.load_logs()

        cycles: dict[str, dict[str, Any]] = {}
        for log in logs:
            current_trace_id = log.get("trace_id")
            event = log.get("event")

            # 如果指定了 trace_id, 则只处理匹配的日志
            if trace_id and current_trace_id != trace_id:
                continue

            if not current_trace_id:
                continue

            if event in ["before_rebalance", "after_rebalance", "rebalance_error"]:
                if current_trace_id not in cycles:
                    cycles[current_trace_id] = {}
                cycles[current_trace_id][event] = log.get("data")

        return cycles

    def get_gating_decisions(
        self,
        logs: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """从日志中提取门控网络决策事件.

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表. 如果未提供, 将加载所有日志.
            trace_id (str, optional): 用于筛选特定周期的 trace_id. 如果提供, 只返回该ID的事件.

        Returns:
            Dict[str, List[Dict[str, Any]]]: 以 trace_id 为键, 包含该追踪ID下所有门控决策事件的列表.

        """
        if logs is None:
            logs = self.load_logs()

        decisions: dict[str, list[dict[str, Any]]] = {}
        for log in logs:
            if log.get("stage") == "gate_decision":
                current_trace_id = log.get("trace_id")
                if trace_id and current_trace_id != trace_id:
                    continue

                if not current_trace_id:
                    continue

                if current_trace_id not in decisions:
                    decisions[current_trace_id] = []
                decisions[current_trace_id].append(log)
        return decisions

    def get_decision_fusion_cycles(
        self,
        logs: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """从日志中提取完整的决策融合周期.

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表. 如果未提供, 将加载所有日志.
            trace_id (str, optional): 用于筛选特定周期的 trace_id. 如果提供, 只返回该ID的周期.

        Returns:
            Dict[str, Dict[str, Any]]: 以 trace_id 为键, 包含融合过程各阶段事件的字典.

        """
        if logs is None:
            logs = self.load_logs()

        cycles: dict[str, dict[str, Any]] = {}
        fusion_events = [
            "fusion_started",
            "strategy_decision_received",
            "strategy_decision_error",
            "fusion_completed",
        ]
        for log in logs:
            current_trace_id = log.get("trace_id")
            event = log.get("event")

            if trace_id and current_trace_id != trace_id:
                continue

            if not current_trace_id:
                continue

            if event in fusion_events:
                if current_trace_id not in cycles:
                    cycles[current_trace_id] = {}

                # 对于错误, 可能一个周期有多个, 需要累积
                if event == "strategy_decision_error" and event not in cycles[current_trace_id]:
                    cycles[current_trace_id][event] = []
                    cycles[current_trace_id][event].append(log.get("data"))
                else:
                    cycles[current_trace_id][event] = log.get("data")
        return cycles

    def analyze_rebalance_performance(self, cycles: dict[str, dict[str, Any]]) -> None:
        """分析再平衡周期的表现."""
        logger.info("分析 %s 个再平衡周期...", len(cycles))
        scaling_factors = []
        for _trace_id, cycle in cycles.items():
            if "after_rebalance" in cycle and "scaling_factor" in cycle["after_rebalance"]:
                scaling_factors.append(
                    {
                        "trace_id": _trace_id,
                        "scaling_factor": cycle["after_rebalance"]["scaling_factor"],
                    },
                )

        if not scaling_factors:
            logger.info("未找到可分析的再平衡缩放因子. ")
            return

        df = pd.DataFrame(scaling_factors)
        logger.info("再平衡缩放因子统计摘要:")
        logger.info("\n%s", df["scaling_factor"].describe().to_string())

        # 识别极端的缩放
        extreme_scaling = df[(df["scaling_factor"] > 1.5) | (df["scaling_factor"] < 0.5)]
        if not extreme_scaling.empty:
            # 进一步分析（例如, 与阈值的比较）
            logger.warning("发现 %s 次极端的缩放调整 (大于1.5或小于0.5). ", len(extreme_scaling))
            logger.warning("\n%s", extreme_scaling.to_string())

    def analyze_gating_performance(
        self,
        decisions: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """分析门控网络决策的表现, 并返回结构化的分析结果.

        Args:
            decisions (Dict[str, List[Dict[str, Any]]]): 以 trace_id 为键的门控决策事件列表.

        Returns:
            Dict[str, Any]: 包含门控表现分析结果的字典.

        """
        logger.info("分析 %s 个门控网络决策周期...", len(decisions))
        decision_events = []
        for trace_id, decision_logs in decisions.items():
            for log in decision_logs:
                if log.get("event") == "decision":
                    decision_data = log.get("data", {})
                    decision_events.append(
                        {
                            "trace_id": trace_id,
                            "decision": decision_data.get("decision"),
                            "reason": decision_data.get("reason"),
                        },
                    )

        if not decision_events:
            logger.info("未找到可分析的门控决策事件. ")
            return {}

        df = pd.DataFrame(decision_events)
        decision_counts = df["decision"].value_counts()
        logger.info("门控决策统计: %s", decision_counts)

        total_decisions = len(df)
        warn_frequency = decision_counts.get("WARN", 0) / total_decisions
        block_frequency = decision_counts.get("BLOCK", 0) / total_decisions

        # 准备返回的分析结果
        analysis_result = {
            "decision_counts": decision_counts.to_dict(),
            "total_decisions": total_decisions,
            "warn_frequency": warn_frequency,
            "block_frequency": block_frequency,
            "has_significant_warnings": warn_frequency > 0.3,  # 示例阈值
        }

        return analysis_result

    def analyze_fusion_performance(self, cycles: dict[str, dict[str, Any]]) -> None:
        """分析决策融合过程的表现."""
        logger.info("分析 %s 个决策融合周期...", len(cycles))
        analysis_data = []
        for trace_id, cycle in cycles.items():
            if "fusion_completed" not in cycle or "fusion_started" not in cycle:
                continue

            final_signals = cycle["fusion_completed"].get("final_signals", {})
            strategy_decisions = cycle.get("strategy_decision_received", [])
            if not isinstance(strategy_decisions, list):
                strategy_decisions = [strategy_decisions]

            if not final_signals or not strategy_decisions:
                continue

            # 分析每个标的
            for symbol, final_pos in final_signals.items():
                symbol_decisions = [d for d in strategy_decisions if d.get("symbol") == symbol]
                if not symbol_decisions:
                    continue

                # 计算加权平均决策
                weighted_avg_pos = 0.0
                total_weight = 0.0
                for dec in symbol_decisions:
                    pos = float(dec.get("position", 0.0))
                    strategy_weight = float(dec.get("weight", 1.0))  # 假设默认为1
                    weighted_avg_pos += pos * strategy_weight
                    total_weight += strategy_weight

                if total_weight > 0:
                    weighted_avg_pos /= total_weight

                analysis_data.append(
                    {
                        "trace_id": trace_id,
                        "symbol": symbol,
                        "final_position": final_pos,
                        "weighted_avg_position": weighted_avg_pos,
                        "decision_count": len(symbol_decisions),
                        "deviation": final_pos - weighted_avg_pos,
                    },
                )

        if not analysis_data:
            logger.info("未找到可分析的决策融合数据. ")
            return

        df = pd.DataFrame(analysis_data)
        df["abs_deviation_pct"] = (abs(df["deviation"]) / abs(df["weighted_avg_position"])).fillna(
            0,
        ) * 100

        # 分析偏差
        logger.info("最终信号与加权平均决策的偏差分析:")
        logger.info("\n%s", df["deviation"].describe().to_string())

        # 识别大的偏差
        large_deviation = df[df["abs_deviation_pct"] > 10]
        if not large_deviation.empty:
            logger.warning("发现 %s 次显著的决策偏差 (超过10%). ", len(large_deviation))
            logger.warning("\n%s", large_deviation.to_string())
