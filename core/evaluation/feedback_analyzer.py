# g:\gp\trad\core\evaluation\feedback_analyzer.py

import json
import os

from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class FeedbackAnalyzer:
    """
    分析审计日志，为策略的自我优化提供反馈。
    """

    def __init__(self, log_dir: Optional[Path | str] = None):
        if log_dir is None:
            # 使用相对路径而不是绝对路径
            log_dir = os.path.join(os.getcwd(), "logs", "audit")
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        if not self.log_dir.exists():
            logger.warning(f"审计日志目录不存在: {self.log_dir}")

    def load_logs(self, date_str: str | None = None) -> List[Dict[str, Any]]:
        """
        加载指定日期的审计日志。

        Args:
            date_str (str | None, optional): 日期字符串 (YYYYMMDD)。如果为 None，则加载所有日志。

        Returns:
            List[Dict[str, Any]]: 加载的日志条目列表。
        """
        log_entries = []
        log_files = []
        if date_str:
            log_file = self.log_dir / f"audit_{date_str}.jsonl"
            if log_file.exists():
                log_files.append(log_file)
        else:
            log_files = sorted(self.log_dir.glob("audit_*.jsonl"))

        for log_file in log_files:
            try:
                with open(log_file, encoding="utf-8") as f:
                    for line in f:
                        try:
                            log_entries.append(json.loads(line))
                        except json.JSONDecodeError:
                            logger.warning(f"无法解析日志行: {line.strip()} in file {log_file}")
            except Exception as e:
                logger.error(f"读取审计日志文件失败 {log_file}: {e}")

        return log_entries

    def get_all_trace_ids(self) -> List[str]:
        """
        从所有日志文件中扫描并返回所有唯一的 trace_id。

        Returns:
            List[str]: 唯一的 trace_id 列表。
        """
        all_logs = self.load_logs()
        trace_ids = {log.get("trace_id") for log in all_logs if log.get("trace_id")}
        return list(trace_ids)

    def get_rebalance_cycles(
        self, logs: Optional[List[Dict[str, Any]]] = None, trace_id: Optional[str] = None
    ) -> Dict[str, Dict[str, Any]]:
        """
        从日志中提取完整的再平衡周期（通过 trace_id 关联）。

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表。如果未提供，将加载所有日志。
            trace_id (str, optional): 用于筛选特定周期的 trace_id。如果提供，只返回该ID的周期。

        Returns:
            Dict[str, Dict[str, Any]]: 以 trace_id 为键，包含 before, after, error 事件的字典。
        """
        if logs is None:
            logs = self.load_logs()

        cycles = {}
        for log in logs:
            current_trace_id = log.get("trace_id")
            if log.get("stage") == "rebalance_signals":
                # 如果指定了 trace_id，则只处理匹配的日志
                if trace_id and current_trace_id != trace_id:
                    continue

                if not current_trace_id:
                    continue

                if current_trace_id not in cycles:
                    cycles[current_trace_id] = {}

                event = log.get("event")
                if event in ["before_rebalance", "after_rebalance", "rebalance_error"]:
                    cycles[current_trace_id][event] = log.get("data")

        return cycles

    def get_gating_decisions(
        self, logs: Optional[List[Dict[str, Any]]] = None, trace_id: Optional[str] = None
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        从日志中提取门控网络决策事件。

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表。如果未提供，将加载所有日志。
            trace_id (str, optional): 用于筛选特定周期的 trace_id。如果提供，只返回该ID的事件。

        Returns:
            Dict[str, List[Dict[str, Any]]]: 以 trace_id 为键，包含该追踪ID下所有门控决策事件的列表。
        """
        if logs is None:
            logs = self.load_logs()

        decisions = {}
        for log in logs:
            current_trace_id = log.get("trace_id")
            if log.get("stage") == "gate_decision":
                if trace_id and current_trace_id != trace_id:
                    continue

                if not current_trace_id:
                    continue

                if current_trace_id not in decisions:
                    decisions[current_trace_id] = []
                decisions[current_trace_id].append(log)
        return decisions

    def get_decision_fusion_cycles(
        self, logs: Optional[List[Dict[str, Any]]] = None, trace_id: Optional[str] = None
    ) -> Dict[str, Dict[str, Any]]:
        """
        从日志中提取完整的决策融合周期。

        Args:
            logs (List[Dict[str, Any]], optional): 审计日志条目列表。如果未提供，将加载所有日志。
            trace_id (str, optional): 用于筛选特定周期的 trace_id。如果提供，只返回该ID的周期。

        Returns:
            Dict[str, Dict[str, Any]]: 以 trace_id 为键，包含融合过程各阶段事件的字典。
        """
        if logs is None:
            logs = self.load_logs()

        cycles = {}
        for log in logs:
            current_trace_id = log.get("trace_id")
            if log.get("stage") == "decision_fusion":
                if trace_id and current_trace_id != trace_id:
                    continue

                if not current_trace_id:
                    continue

                if current_trace_id not in cycles:
                    cycles[current_trace_id] = {}

                event = log.get("event")
                if event in ["fusion_started", "fusion_completed", "strategy_decision_error"]:
                    # 对于错误，可能一个周期有多个，需要累积
                    if event == "strategy_decision_error":
                        if event not in cycles[current_trace_id]:
                            cycles[current_trace_id][event] = []
                        cycles[current_trace_id][event].append(log.get("data"))
                    else:
                        cycles[current_trace_id][event] = log.get("data")
        return cycles

    def analyze_rebalance_performance(self, cycles: Dict[str, Dict[str, Any]]):
        """
        分析再平衡周期的表现。
        """
        logger.info(f"分析 {len(cycles)} 个再平衡周期...")

        scaling_factors = []
        for _trace_id, cycle in cycles.items():
            if "after_rebalance" in cycle and "scaling_factor" in cycle["after_rebalance"]:
                scaling_factors.append(cycle["after_rebalance"]["scaling_factor"])

        if not scaling_factors:
            logger.info("未找到可分析的再平衡缩放因子。")
            return

        df = pd.DataFrame(scaling_factors, columns=["scaling_factor"])

        # 描述性统计
        stats = df["scaling_factor"].describe()
        logger.info("再平衡缩放因子统计分析:")
        logger.info(f"\n{stats.to_string()}")

        # 进一步分析（例如，与阈值的比较）
        extreme_scaling = df[(df["scaling_factor"] > 1.5) | (df["scaling_factor"] < 0.5)]
        if not extreme_scaling.empty:
            logger.warning(f"发现 {len(extreme_scaling)} 次极端的缩放调整 (大于1.5或小于0.5)。")
            logger.warning(f"\n{extreme_scaling.to_string()}")

        # TODO: 关联执行结果，评估有效性

    def analyze_gating_performance(self, decisions: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        """
        分析门控网络决策的表现，并返回结构化的分析结果。

        Args:
            decisions (Dict[str, List[Dict[str, Any]]]): 以 trace_id 为键的门控决策事件列表。

        Returns:
            Dict[str, Any]: 包含门控表现分析结果的字典。
        """
        logger.info(f"分析 {len(decisions)} 个门控网络决策周期...")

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
                        }
                    )

        if not decision_events:
            logger.info("未找到可分析的门控决策事件。")
            return {}

        df = pd.DataFrame(decision_events)

        # 统计各种决策的数量
        decision_counts = df["decision"].value_counts().to_dict()
        total_decisions = len(df)

        # 计算频率
        warn_frequency = decision_counts.get("WARN", 0) / total_decisions if total_decisions > 0 else 0
        block_frequency = decision_counts.get("BLOCK", 0) / total_decisions if total_decisions > 0 else 0

        logger.info(f"门控决策统计: {decision_counts}")
        logger.info(f"警告频率: {warn_frequency:.2%}, 阻塞频率: {block_frequency:.2%}")

        # 准备返回的分析结果
        analysis_result = {
            "decision_counts": decision_counts,
            "total_decisions": total_decisions,
            "warn_frequency": warn_frequency,
            "block_frequency": block_frequency,
            "has_significant_warnings": warn_frequency > 0.3,  # 示例阈值
        }

        return analysis_result

    def analyze_fusion_performance(self, cycles: Dict[str, Dict[str, Any]]):
        """
        分析决策融合过程的表现。
        """
        logger.info(f"分析 {len(cycles)} 个决策融合周期...")

        analysis_data = []
        for trace_id, cycle in cycles.items():
            if "fusion_completed" not in cycle or "fusion_started" not in cycle:
                continue

            final_signals = cycle["fusion_completed"].get("final_signals", {})
            initial_decisions = cycle["fusion_started"].get("strategy_decisions", {})
            weights = cycle["fusion_started"].get("strategy_weights", {})

            if not final_signals or not initial_decisions:
                continue

            # 分析每个标的
            all_symbols = set(final_signals.keys()) | {k.split("_")[0] for k in initial_decisions}

            for symbol in all_symbols:
                final_pos = final_signals.get(symbol, {}).get("target_position", 0)

                # 找到该标的对应的所有策略决策
                symbol_decisions = {k: v for k, v in initial_decisions.items() if k.startswith(symbol)}

                if not symbol_decisions:
                    continue

                # 计算加权平均决策
                weighted_avg_pos = 0
                total_weight = 0
                for _decision_key, decision_data in symbol_decisions.items():
                    strategy_name = decision_data.get("strategy_name")
                    strategy_weight = weights.get(strategy_name, 0)
                    pos = decision_data.get("target_position", 0)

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
                    }
                )

        if not analysis_data:
            logger.info("未找到可分析的决策融合数据。")
            return

        df = pd.DataFrame(analysis_data)

        # 分析偏差
        deviation_stats = df["deviation"].abs().describe()
        logger.info("最终信号与加权平均决策的偏差分析:")
        logger.info(f"\n{deviation_stats.to_string()}")

        # 识别大的偏差
        large_deviation = df[df["deviation"].abs() > 0.1]  # 假设偏差大于10%为显著
        if not large_deviation.empty:
            logger.warning(f"发现 {len(large_deviation)} 次显著的决策偏差 (超过10%)。")
            logger.warning(f"\n{large_deviation.to_string()}")
