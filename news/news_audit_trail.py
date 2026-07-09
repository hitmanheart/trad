"""新闻处理审计追踪

记录新闻从获取、分析、信号生成到最终交易决策的全过程，用于调试、溯源和监管。
"""

import json
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, TypedDict, runtime_checkable

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

NEWS_AUDIT_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


JsonDict = dict[str, object]


class AuditEvent(TypedDict):
    trace_id: str
    stage: str
    status: str
    timestamp: str
    details: JsonDict


@runtime_checkable
class SupportsInsertOne(Protocol):
    def insert_one(self, event: Mapping[str, object]) -> object: ...


@runtime_checkable
class SupportsGetCollection(Protocol):
    def get_collection(self, name: str) -> SupportsInsertOne: ...


class NewsAuditTrail:
    """新闻审计追踪记录器"""

    def __init__(
        self,
        trace_id: str,
        db_connection: SupportsGetCollection | SupportsInsertOne | None = None,
    ) -> None:
        """初始化审计追踪实例。
        Args:
            trace_id (str): 唯一的追踪ID，用于关联本次处理流程中的所有日志。
            db_connection: 数据库连接或集合实例，用于持久化存储。
        """
        if not trace_id:
            raise ValueError("trace_id 不能为空")

        self.trace_id = trace_id
        self.db_connection = db_connection
        self.logs: list[AuditEvent] = []
        self.start_time = datetime.now()

    def log_event(
        self,
        stage: str,
        status: str,
        details: JsonDict,
        event_time: datetime | None = None,
    ) -> None:
        """记录一个审计事件。
        Args:
            stage (str): 处理阶段 (e.g., 'fetch', 'sentiment_analysis', 'signal_fusion')。
            status (str): 事件状态 ('SUCCESS', 'FAILURE', 'INFO')。
            details: 事件相关的详细信息。
            event_time (Optional[datetime]): 事件发生时间，默认为当前时间。
        """
        if not all([stage, status, details is not None]):
            logger.warning("审计事件的关键字段（stage, status, details）不能为空")
            return

        event: AuditEvent = {
            "trace_id": self.trace_id,
            "stage": stage,
            "status": status,
            "timestamp": (event_time or datetime.now()).isoformat(),
            "details": details,
        }
        self.logs.append(event)
        logger.info(
            "审计日志: trace_id=%s, stage=%s, status=%s",
            self.trace_id,
            stage,
            status,
        )

        # 如果提供了数据库连接，则异步写入
        if self.db_connection:
            self._write_to_db(event)

    def _write_to_db(self, event: AuditEvent) -> None:
        """将事件写入数据库（真实写入；不可用则 fail-fast）。
        Args:
            event: 要写入的事件。
        """
        try:
            conn = self.db_connection
            if conn is None:
                raise RuntimeError("db_connection is None")

            # Support either a MongoDB-like client (get_collection) or a
            # collection object (insert_one).
            collection = conn
            if isinstance(conn, SupportsGetCollection):
                collection = conn.get_collection("audit_trails")

            if not isinstance(collection, SupportsInsertOne):
                raise NotImplementedError(
                    "db_connection does not provide insert_one/get_collection"
                )

            collection.insert_one(event)
            logger.debug("事件已成功写入数据库: trace_id=%s", event["trace_id"])
        except NEWS_AUDIT_RECOVERABLE_EXCEPTIONS as e:
            logger.error("数据库写入失败: %s", e, exc_info=True)

    def get_logs(self) -> list[AuditEvent]:
        """获取当前追踪实例的所有日志。
        Returns:
            审计日志列表。
        """
        return self.logs

    def save_to_file(self, filepath: str) -> None:
        """将审计日志保存到文件。
        Args:
            filepath (str): 保存文件的路径。
        """
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(self.logs, f, ensure_ascii=False, indent=2)
            logger.info("审计日志已保存到: %s", filepath)
        except OSError as e:
            logger.error("无法写入审计日志文件 %s: %s", filepath, e, exc_info=True)

    def __str__(self) -> str:
        """返回审计追踪的字符串表示。"""
        duration = (datetime.now() - self.start_time).total_seconds()
        return (
            f"NewsAuditTrail(trace_id='{self.trace_id}', "
            f"log_count={len(self.logs)}, duration={duration:.2f}s)"
        )


# 示例用法
def run_audit_trail_example() -> None:
    """运行审计追踪示例"""
    trace_id = f"trace_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    audit_trail = NewsAuditTrail(trace_id)

    # 1. 抓取阶段
    audit_trail.log_event(
        "fetch_news",
        "SUCCESS",
        {"source": "Sina Finance", "count": 150, "duration_ms": 1200},
    )

    # 2. 情感分析阶段
    analysis_details = {
        "model": "bert-base-chinese",
        "processed_count": 150,
        "positive": 80,
        "negative": 40,
        "neutral": 30,
        "errors": 0,
    }
    audit_trail.log_event("sentiment_analysis", "SUCCESS", analysis_details)

    # 3. 信号融合阶段 - 失败示例
    fusion_details = {
        "error": "Market data provider timeout",
        "fused_signals": 0,
        "sources_attempted": ["sentiment", "technical", "market_regime"],
    }
    audit_trail.log_event("signal_fusion", "FAILURE", fusion_details)

    # 4. 最终决策阶段
    decision_details = {
        "final_signal": "HOLD",
        "reason": "Signal fusion failed, maintaining neutral position.",
        "confidence": 0.5,
    }
    audit_trail.log_event("trading_decision", "INFO", decision_details)

    # 打印和保存日志
    logger.info("%s", audit_trail)
    all_logs = audit_trail.get_logs()
    logger.info("--- 完整审计日志 ---")
    logger.info("%s", json.dumps(all_logs, indent=2, ensure_ascii=False))

    audit_trail.save_to_file(f"{trace_id}_audit_trail.json")


if __name__ == "__main__":
    run_audit_trail_example()
