"""
新闻政策专用审计追踪模块

专门用于记录新闻政策相关的评估、权重调整、训练结果等审计信息。
避免与系统通用审计日志混淆，提供清晰的职责边界。
"""

import json
import os
import uuid

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger


class NewsPolicyAuditTrail:
    """
    新闻政策专用审计追踪器

    负责记录：
    1. 政策影响评估过程
    2. 新闻权重调整历史
    3. 模型训练结果
    4. A/B测试数据
    5. 异常情况和错误处理
    """

    def __init__(self, log_dir: Optional[Path | str] = None):
        """初始化审计追踪器"""
        if log_dir is None:
            # 使用新闻模块专用的审计目录
            log_dir = os.path.join(os.getcwd(), "logs", "news_audit")

        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # 按日期分文件存储，便于管理和查询
        today = datetime.now().strftime("%Y%m%d")
        self.log_file = self.log_dir / f"news_policy_audit_{today}.jsonl"

        logger.info(f"新闻政策审计追踪器初始化完成，日志将写入: {self.log_file}")

    def _generate_trace_id(self) -> str:
        """生成唯一的追踪ID"""
        return str(uuid.uuid4())

    def log_policy_evaluation(
        self,
        policy_id: str,
        policy_content: str,
        affected_stocks: list,
        impact_scores: Dict[str, float],
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录政策影响评估结果

        Args:
            policy_id: 政策唯一标识
            policy_content: 政策内容摘要
            affected_stocks: 受影响的股票列表
            impact_scores: 各股票的影响评分
            trace_id: 追踪ID，用于关联相关事件

        Returns:
            str: 本次日志使用的追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "policy_evaluation",
            "policy_id": policy_id,
            "policy_content": policy_content[:200],  # 限制内容长度
            "affected_stocks": affected_stocks,
            "impact_scores": impact_scores,
            "total_affected": len(affected_stocks),
        }

        self._write_log(log_entry)
        return trace_id

    def log_weight_adjustment(
        self,
        news_source: str,
        old_weight: float,
        new_weight: float,
        adjustment_reason: str,
        performance_delta: float,
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录新闻权重调整

        Args:
            news_source: 新闻来源
            old_weight: 调整前权重
            new_weight: 调整后权重
            adjustment_reason: 调整原因
            performance_delta: 性能变化
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "weight_adjustment",
            "news_source": news_source,
            "old_weight": old_weight,
            "new_weight": new_weight,
            "weight_change": new_weight - old_weight,
            "adjustment_reason": adjustment_reason,
            "performance_delta": performance_delta,
        }

        self._write_log(log_entry)
        return trace_id

    def log_training_result(
        self,
        model_name: str,
        training_type: str,
        metrics: Dict[str, Any],
        training_duration: float,
        data_points: int,
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录模型训练结果

        Args:
            model_name: 模型名称
            training_type: 训练类型（如：adaptive_weight, policy_impact）
            metrics: 训练指标
            training_duration: 训练耗时（秒）
            data_points: 使用的数据点数量
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "training_result",
            "model_name": model_name,
            "training_type": training_type,
            "metrics": metrics,
            "training_duration": training_duration,
            "data_points": data_points,
        }

        self._write_log(log_entry)
        return trace_id

    def log_ab_test_result(
        self,
        test_name: str,
        variant_a: Dict[str, Any],
        variant_b: Dict[str, Any],
        winner: str,
        confidence: float,
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录A/B测试结果

        Args:
            test_name: 测试名称
            variant_a: A版本数据
            variant_b: B版本数据
            winner: 获胜版本（'A'或'B'）
            confidence: 置信度
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "ab_test_result",
            "test_name": test_name,
            "variant_a": variant_a,
            "variant_b": variant_b,
            "winner": winner,
            "confidence": confidence,
        }

        self._write_log(log_entry)
        return trace_id

    def log_weight_reset(
        self,
        reset_type: str,
        old_weights: Dict[str, float],
        new_weights: Dict[str, float],
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录权重重置

        Args:
            reset_type: 重置类型（config或average）
            old_weights: 重置前的权重
            new_weights: 重置后的权重
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "weight_reset",
            "reset_type": reset_type,
            "old_weights": old_weights,
            "new_weights": new_weights,
            "weight_changes": {
                k: new_weights.get(k, 0) - old_weights.get(k, 0)
                for k in set(old_weights.keys()) | set(new_weights.keys())
            },
        }

        self._write_log(log_entry)
        return trace_id

    def log_error(
        self, error_type: str, error_message: str, context: Dict[str, Any], trace_id: Optional[str] = None
    ) -> str:
        """
        记录异常情况

        Args:
            error_type: 错误类型
            error_message: 错误信息
            context: 错误上下文
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "error",
            "error_type": error_type,
            "error_message": error_message,
            "context": context,
        }

        self._write_log(log_entry)
        return trace_id

    def _write_log(self, log_entry: Dict[str, Any]) -> None:
        """写入日志文件"""
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error(f"写入新闻政策审计日志失败: {e}")
            logger.error(f"失败的日志条目: {log_entry}")


# 创建单例实例
news_audit_trail = NewsPolicyAuditTrail()
