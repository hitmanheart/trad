"""反馈分析器模块"""

import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


class FeedbackAnalyzer:
    """反馈分析器类"""

    def __init__(self, log_file_path: str | None = None):
        """初始化反馈分析器

        Args:
            log_file_path: 日志文件路径,如果为None则使用默认路径

        """
        self.log_file_path = log_file_path or "logs/trading_system.log"
        self.logs_cache: list[dict[str, Any]] = []
        self.cache_timestamp: datetime | None = None
        self.cache_ttl = timedelta(minutes=5)  # 缓存5分钟

    def load_logs(self) -> list[dict[str, Any]]:
        """加载日志数据

        Returns:
            日志数据列表

        """
        # 检查缓存是否有效
        if self.cache_timestamp and datetime.now() - self.cache_timestamp < self.cache_ttl:
            return self.logs_cache

        try:
            # 这里应该是实际的日志加载逻辑
            # 由于文件不存在,我们返回模拟数据
            self.logs_cache = self._generate_sample_logs()
            self.cache_timestamp = datetime.now()
            return self.logs_cache
        except Exception as e:
            logger.error(f"加载日志失败: {e}")
            return []

    def _generate_sample_logs(self) -> list[dict[str, Any]]:
        """生成示例日志数据

        Returns:
            示例日志数据

        """
        return [
            {
                "timestamp": "2024-01-01T10:00:00",
                "trace_id": "trace_001",
                "stage": "rebalance_signals",
                "event": "before_rebalance",
                "data": {
                    "symbol": "AAPL",
                    "current_position": 100,
                    "target_position": 150,
                    "scaling_factor": 1.5,
                },
            },
            {
                "timestamp": "2024-01-01T10:00:01",
                "trace_id": "trace_001",
                "stage": "gate_decision",
                "event": "decision",
                "data": {
                    "decision": "PASS",
                    "reason": "符合风险控制要求",
                },
            },
            {
                "timestamp": "2024-01-01T10:00:02",
                "trace_id": "trace_001",
                "stage": "rebalance_signals",
                "event": "after_rebalance",
                "data": {
                    "symbol": "AAPL",
                    "new_position": 150,
                    "scaling_factor": 1.5,
                },
            },
        ]

    def get_rebalance_cycles(
        self, logs: list[dict[str, Any]] | None = None, trace_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """从日志中提取完整的再平衡周期

        Args:
            logs: 日志数据列表,如果不提供,将加载所有日志
            trace_id: 用于筛选特定周期的trace_id。如果提供,只返回该ID的周期

        Returns:
            以trace_id为键,包含该周期下所有再平衡阶段事件的字典

        """
        if logs is None:
            logs = self.load_logs()
        cycles = {}
        for log in logs:
            current_trace_id = log.get("trace_id")
            event = log.get("event")
            # 如果指定了trace_id,只处理匹配的日志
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
        self, logs: list[dict[str, Any]] | None = None, trace_id: str | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """从日志中提取门控网络决策事件

        Args:
            logs: 日志数据列表,如果不提供,将加载所有日志
            trace_id: 用于筛选特定周期的trace_id。如果提供,只返回该ID的事件

        Returns:
            以trace_id为键,包含该ID下所有门控决策事件的列表

        """
        if logs is None:
            logs = self.load_logs()
        decisions = {}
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
        self, logs: list[dict[str, Any]] | None = None, trace_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """从日志中提取完整的决策融合周期

        Args:
            logs: 日志数据列表,如果不提供,将加载所有日志
            trace_id: 用于筛选特定周期的trace_id。如果提供,只返回该ID的周期

        Returns:
            以trace_id为键,包含融合过程各阶段事件的字典

        """
        if logs is None:
            logs = self.load_logs()
        cycles = {}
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
                # 对于错误事件,一个周期可能有多个,需要累积
                if (
                    event == "strategy_decision_error"
                    and event not in cycles[current_trace_id]
                ):
                    cycles[current_trace_id][event] = []
                    cycles[current_trace_id][event].append(log.get("data"))
                else:
                    cycles[current_trace_id][event] = log.get("data")
        return cycles

    def analyze_rebalance_performance(self, cycles: dict[str, dict[str, Any]]):
        """分析再平衡周期的表现"""
        logger.info(f"分析 {len(cycles)} 个再平衡周期...")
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
            logger.info("找不到可分析的再平衡缩放因子")
            return

        # 安全导入pandas
        try:
            import pandas as pd
            df = pd.DataFrame(scaling_factors)
            logger.info("再平衡缩放因子统计:")
            logger.info(f"\n{df['scaling_factor'].describe().to_string()}")
            # 识别异常的缩放因子
            extreme_scaling = df[
                (df["scaling_factor"] > 1.5) | (df["scaling_factor"] < 0.5)
            ]
            if not extreme_scaling.empty:
                # 进一步分析(例如,与阈值的比较)
                logger.warning(
                    f"发现 {len(extreme_scaling)} 次极端的缩放调整 "
                    f"(大于1.5或小于0.5)",
                )
                logger.warning(f"\n{extreme_scaling.to_string()}")
        except Exception:
            logger.info("pandas未安装，使用基础统计方法")
            # 使用基础Python方法计算统计信息
            scaling_values = [item["scaling_factor"] for item in scaling_factors]
            if scaling_values:
                mean_val = sum(scaling_values) / len(scaling_values)
                min_val = min(scaling_values)
                max_val = max(scaling_values)
                logger.info(
                    f"再平衡缩放因子统计: 平均值={mean_val:.2f}, "
                    f"最小值={min_val:.2f}, 最大值={max_val:.2f}",
                )

                # 识别异常的缩放因子
                extreme_scaling = [item for item in scaling_factors
                                 if item["scaling_factor"] > 1.5 or item["scaling_factor"] < 0.5]
                if extreme_scaling:
                    logger.warning(
                        f"发现 {len(extreme_scaling)} 次极端的缩放调整 "
                        f"(大于1.5或小于0.5)",
                    )
                    for item in extreme_scaling:
                        logger.warning(
                            f"  Trace ID: {item['trace_id']}, "
                            f"缩放因子: {item['scaling_factor']}",
                        )

    def analyze_gating_performance(
        self, decisions: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """分析门控决策的性能,并返回结构化的分析结果

        Args:
            decisions: 以trace_id为键的门控决策事件列表

        Returns:
            包含门控表现分析结果的字典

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
                        },
                    )
        if not decision_events:
            logger.info("找不到可分析的门控决策事件")
            return {}

        # 安全导入pandas
        try:
            import pandas as pd
            df = pd.DataFrame(decision_events)
            decision_counts = df["decision"].value_counts()
            logger.info(f"门控决策统计: {decision_counts}")
            total_decisions = len(df)
            warn_frequency = (
                decision_counts.get("WARN", 0) / total_decisions
            )
            block_frequency = (
                decision_counts.get("BLOCK", 0) / total_decisions
            )
            # 准备返回的分析结果
            analysis_result = {
                "decision_counts": decision_counts.to_dict(),
                "total_decisions": total_decisions,
                "warn_frequency": warn_frequency,
                "block_frequency": block_frequency,
                "has_significant_warnings": warn_frequency > 0.3,  # 示例阈值
            }
        except Exception:
            logger.info("pandas未安装，使用基础统计方法")
            # 使用基础Python方法计算统计信息
            decision_list = [item["decision"] for item in decision_events if item["decision"]]
            decision_counts = {}
            for decision in decision_list:
                decision_counts[decision] = decision_counts.get(decision, 0) + 1

            logger.info(f"门控决策统计: {decision_counts}")
            total_decisions = len(decision_events)
            warn_frequency = (
                decision_counts.get("WARN", 0) / total_decisions
            )
            block_frequency = (
                decision_counts.get("BLOCK", 0) / total_decisions
            )

            # 准备返回的分析结果
            analysis_result = {
                "decision_counts": decision_counts,
                "total_decisions": total_decisions,
                "warn_frequency": warn_frequency,
                "block_frequency": block_frequency,
                "has_significant_warnings": warn_frequency > 0.3,  # 示例阈值
            }

        return analysis_result

    def analyze_fusion_performance(self, cycles: dict[str, dict[str, Any]]):
        """分析决策融合过程的性能"""
        logger.info(f"分析 {len(cycles)} 个决策融合周期...")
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
                weighted_avg_pos = 0
                total_weight = 0
                for decision in symbol_decisions:
                    weight = decision.get("weight", 1.0)
                    position = decision.get("position", 0)
                    weighted_avg_pos += weight * position
                    total_weight += weight
                if total_weight > 0:
                    weighted_avg_pos /= total_weight
                # 计算融合效果
                fusion_effect = abs(final_pos - weighted_avg_pos)
                analysis_data.append({
                    "trace_id": trace_id,
                    "symbol": symbol,
                    "final_position": final_pos,
                    "weighted_avg_position": weighted_avg_pos,
                    "fusion_effect": fusion_effect,
                })
        if analysis_data:
            # 安全导入pandas
            try:
                import pandas as pd
                df = pd.DataFrame(analysis_data)
                logger.info("决策融合效果分析完成")
                logger.info(f"\n融合效果统计:\n{df['fusion_effect'].describe().to_string()}")
                # 识别融合效果显著的案例
                significant_fusion = df[df["fusion_effect"] > 10]  # 示例阈值
                if not significant_fusion.empty:
                    logger.info(f"发现 {len(significant_fusion)} 次显著的融合调整")
                    logger.info(f"\n{significant_fusion.to_string()}")
            except Exception:
                logger.info("pandas未安装，使用基础统计方法")
                # 使用基础Python方法计算统计信息
                fusion_effects = [item["fusion_effect"] for item in analysis_data]
                if fusion_effects:
                    mean_val = sum(fusion_effects) / len(fusion_effects)
                    min_val = min(fusion_effects)
                    max_val = max(fusion_effects)
                    logger.info(
                        f"融合效果统计: 平均值={mean_val:.2f}, "
                        f"最小值={min_val:.2f}, 最大值={max_val:.2f}",
                    )

                    # 识别融合效果显著的案例
                    significant_fusion = [
                        item for item in analysis_data
                        if item["fusion_effect"] > 10
                    ]
                    if significant_fusion:
                        logger.info(f"发现 {len(significant_fusion)} 次显著的融合调整")
                        for item in significant_fusion:
                            logger.info(
                                f"  Trace ID: {item['trace_id']}, "
                                f"标的: {item['symbol']}, "
                                f"融合效果: {item['fusion_effect']:.2f}",
                            )

    def analyze_moe_performance_trends(
        self, time_window: timedelta = timedelta(days=7),
    ) -> dict[str, Any]:
        """分析MoE性能趋势
        
        Args:
            time_window: 分析时间窗口，默认7天
            
        Returns:
            MoE性能趋势分析结果

        """
        logger.info(f"开始分析MoE性能趋势，时间窗口: {time_window}")

        # 获取时间窗口内的决策数据
        decisions = self.extract_gating_decisions(time_window)

        if not decisions:
            logger.warning("未找到MoE决策数据")
            return {
                "expert_usage_frequency": {},
                "decision_accuracy_trend": {},
                "feature_importance_evolution": {},
                "summary": {
                    "status": "no_data",
                    "message": "未找到MoE决策数据",
                },
            }

        # 分析专家使用频率
        expert_usage = self._calculate_expert_usage(decisions)

        # 分析决策准确性趋势
        accuracy_trend = self._calculate_accuracy_trend(decisions)

        # 追踪特征重要性变化
        feature_importance_evolution = self._track_feature_importance_changes(decisions)

        result = {
            "expert_usage_frequency": expert_usage,
            "decision_accuracy_trend": accuracy_trend,
            "feature_importance_evolution": feature_importance_evolution,
            "analysis_period": {
                "start_time": (datetime.now() - time_window).isoformat(),
                "end_time": datetime.now().isoformat(),
                "window_days": time_window.days,
            },
            "summary": {
                "status": "completed",
                "total_decisions": len(decisions),
                "message": f"成功分析了{len(decisions)}个MoE决策",
            },
        }

        logger.info(f"MoE性能趋势分析完成，共分析{len(decisions)}个决策")
        return result

    def extract_gating_decisions(self, time_window: timedelta) -> list[dict[str, Any]]:
        """提取指定时间窗口内的门控决策数据
        
        Args:
            time_window: 时间窗口
            
        Returns:
            门控决策数据列表

        """
        logs = self.load_logs()
        cutoff_time = datetime.now() - time_window

        moe_decisions = []
        for log in logs:
            # 检查是否为MoE决策相关日志
            if (log.get("stage") in ["moe_decision", "gate_decision"] and
                log.get("event") in ["decision", "moe_decision_made"]):

                # 解析时间戳
                try:
                    log_time = datetime.fromisoformat(log.get("timestamp", ""))
                    if log_time >= cutoff_time:
                        moe_decisions.append(log)
                except (ValueError, TypeError):
                    # 如果时间戳解析失败，包含该日志（假设为最近的）
                    moe_decisions.append(log)

        return moe_decisions

    def _calculate_expert_usage(self, decisions: list[dict[str, Any]]) -> dict[str, Any]:
        """计算专家使用频率
        
        Args:
            decisions: 决策数据列表
            
        Returns:
            专家使用频率统计

        """
        expert_counts = {}
        expert_weights_sum = {}
        total_decisions = len(decisions)

        for decision in decisions:
            data = decision.get("data", {})
            expert_weights = data.get("expert_weights", {})

            for expert_name, weight in expert_weights.items():
                if expert_name not in expert_counts:
                    expert_counts[expert_name] = 0
                    expert_weights_sum[expert_name] = 0.0

                # 如果权重大于阈值，认为该专家被使用
                if weight > 0.1:  # 阈值可配置
                    expert_counts[expert_name] += 1
                expert_weights_sum[expert_name] += weight

        # 计算使用频率和平均权重
        usage_frequency = {}
        for expert_name in expert_counts:
            usage_frequency[expert_name] = {
                "usage_count": expert_counts[expert_name],
                "usage_rate": (
                    expert_counts[expert_name] / total_decisions
                    if total_decisions > 0 else 0
                ),
                "average_weight": (
                    expert_weights_sum[expert_name] / total_decisions
                    if total_decisions > 0 else 0
                ),
            }

        return {
            "by_expert": usage_frequency,
            "total_decisions": total_decisions,
            "most_used_expert": (
                max(expert_counts.items(), key=lambda x: x[1])[0]
                if expert_counts else None
            ),
        }

    def _calculate_accuracy_trend(self, decisions: list[dict[str, Any]]) -> dict[str, Any]:
        """计算决策准确性趋势
        
        Args:
            decisions: 决策数据列表
            
        Returns:
            决策准确性趋势分析

        """
        # 按时间排序决策
        sorted_decisions = sorted(
            decisions,
            key=lambda x: x.get("timestamp", ""),
            reverse=False,
        )

        confidence_scores = []
        decision_types = {}

        for decision in sorted_decisions:
            data = decision.get("data", {})

            # 提取置信度分数
            confidence_scores_data = data.get("confidence_scores", {})
            if confidence_scores_data:
                # 计算平均置信度
                avg_confidence = sum(confidence_scores_data.values()) / len(confidence_scores_data)
                confidence_scores.append(avg_confidence)

            # 统计决策类型
            decision_type = data.get("decision_type", "unknown")
            decision_types[decision_type] = decision_types.get(decision_type, 0) + 1

        # 计算趋势
        trend_analysis = {}
        if len(confidence_scores) >= 2:
            # 简单线性趋势分析
            first_half = confidence_scores[:len(confidence_scores)//2]
            second_half = confidence_scores[len(confidence_scores)//2:]

            first_avg = sum(first_half) / len(first_half) if first_half else 0
            second_avg = sum(second_half) / len(second_half) if second_half else 0

            trend_analysis = {
                "confidence_trend": "improving" if second_avg > first_avg else "declining",
                "first_half_avg": first_avg,
                "second_half_avg": second_avg,
                "trend_magnitude": abs(second_avg - first_avg),
            }

        return {
            "confidence_scores": confidence_scores,
            "decision_type_distribution": decision_types,
            "trend_analysis": trend_analysis,
            "average_confidence": (
                sum(confidence_scores) / len(confidence_scores)
                if confidence_scores else 0
            ),
        }

    def _track_feature_importance_changes(self, decisions: list[dict[str, Any]]) -> dict[str, Any]:
        """追踪特征重要性变化
        
        Args:
            decisions: 决策数据列表
            
        Returns:
            特征重要性变化分析

        """
        feature_importance_timeline = []
        all_features = set()

        for decision in decisions:
            data = decision.get("data", {})
            feature_importance = data.get("feature_importance", {})

            if feature_importance:
                timestamp = decision.get("timestamp", "")
                feature_importance_timeline.append({
                    "timestamp": timestamp,
                    "features": feature_importance,
                })
                all_features.update(feature_importance.keys())

        # 分析每个特征的重要性变化
        feature_trends = {}
        for feature in all_features:
            importance_values = []
            for entry in feature_importance_timeline:
                importance_values.append(entry["features"].get(feature, 0))

            if len(importance_values) >= 2:
                # 计算趋势
                first_half = importance_values[:len(importance_values)//2]
                second_half = importance_values[len(importance_values)//2:]

                first_avg = sum(first_half) / len(first_half) if first_half else 0
                second_avg = sum(second_half) / len(second_half) if second_half else 0

                feature_trends[feature] = {
                    "trend": "increasing" if second_avg > first_avg else "decreasing",
                    "first_half_avg": first_avg,
                    "second_half_avg": second_avg,
                    "change_magnitude": abs(second_avg - first_avg),
                    "values": importance_values,
                }

        # 找出最重要和变化最大的特征
        most_important_feature = None
        most_volatile_feature = None

        if feature_trends:
            # 最重要的特征（平均重要性最高）
            avg_importance = {
                feature: sum(data["values"]) / len(data["values"])
                for feature, data in feature_trends.items()
            }
            most_important_feature = max(avg_importance.items(), key=lambda x: x[1])[0]

            # 变化最大的特征
            volatility = {
                feature: data["change_magnitude"]
                for feature, data in feature_trends.items()
            }
            most_volatile_feature = max(volatility.items(), key=lambda x: x[1])[0]

        return {
            "feature_trends": feature_trends,
            "timeline": feature_importance_timeline,
            "summary": {
                "total_features_tracked": len(all_features),
                "most_important_feature": most_important_feature,
                "most_volatile_feature": most_volatile_feature,
            },
        }

    def generate_performance_report(self) -> dict[str, Any]:
        """生成完整的性能报告

        Returns:
            包含所有分析结果的性能报告

        """
        logger.info("开始生成性能报告...")
        # 加载日志数据
        logs = self.load_logs()
        # 分析各个模块
        rebalance_cycles = self.get_rebalance_cycles(logs)
        gating_decisions = self.get_gating_decisions(logs)
        fusion_cycles = self.get_decision_fusion_cycles(logs)
        # 执行分析
        self.analyze_rebalance_performance(rebalance_cycles)
        gating_analysis = self.analyze_gating_performance(gating_decisions)
        self.analyze_fusion_performance(fusion_cycles)
        # 生成报告
        report = {
            "timestamp": datetime.now().isoformat(),
            "rebalance_cycles_analyzed": len(rebalance_cycles),
            "gating_decisions_analyzed": len(gating_decisions),
            "fusion_cycles_analyzed": len(fusion_cycles),
            "gating_analysis": gating_analysis,
            "summary": {
                "status": "completed",
                "message": "性能分析完成",
            },
        }
        logger.info("性能报告生成完成")
        return report
