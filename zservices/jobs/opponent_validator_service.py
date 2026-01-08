"""
文件路径：zservices/jobs/opponent_validator_service.py
文件名：opponent_validator_service.py
主要功能/职责：对手盘（OpponentAnalyzer）监控/验证服务（供 DataUpdateScheduler 的 OPPONENT_ANALYSIS 任务调用）。

设计约束（来自 DESIGN.md / fix-liucheng.md）：
- 该任务是“监控任务”，不得阻断当日交易计划生成主链路；缺数据应明确返回 skipped。
- 本服务默认只读本地 SSOT（含 Mongo 若已落盘），不得在无显式授权下触发网络取数；
  若依赖缺失则返回 skipped（可观测），而不是抛异常制造红灯噪音。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri
from zinfra.logging import get_logger

logger = get_logger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class OpponentValidatorService:
    """OpponentAnalyzer 周度验证（监控）服务。

    当前实现策略：
    - 优先从 Mongo 的 `opponent_analysis_accuracy` 集合读取已落盘的验证结果，做“周度汇总”。
    - 若 Mongo 不可用或无记录，返回 skipped（监控任务不制造红灯）。
    """

    validation_window: int = 3
    lookback_days: int = 7

    def run_weekly_validation(self, *, trace_id: str) -> dict[str, Any]:
        try:
            import pymongo
        except Exception as exc:  # pragma: no cover
            return {
                "status": "skipped",
                "reason": "pymongo_unavailable",
                "error": str(exc),
                "trace_id": trace_id,
                "generated_at": _utc_now_iso(),
            }

        uri = resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH)

        # 避免在无 Mongo 环境下长时间卡住（CI/本地不启 Mongo 时应快速 skipped）。
        client = None
        try:
            client = pymongo.MongoClient(
                uri,
                serverSelectionTimeoutMS=300,
                connectTimeoutMS=300,
                socketTimeoutMS=800,
            )
            client.admin.command("ping")
        except Exception as exc:
            try:
                if client is not None:
                    client.close()
            except Exception:
                pass
            return {
                "status": "skipped",
                "reason": "mongo_unavailable",
                "error": str(exc),
                "trace_id": trace_id,
                "generated_at": _utc_now_iso(),
            }

        try:
            db = client["trad_db"]
            col = db["opponent_analysis_accuracy"]

            # accuracy 记录使用 YYYY-MM-DD 字符串口径；按字典序可比较。
            cutoff = (datetime.now() - timedelta(days=int(self.lookback_days))).strftime(
                "%Y-%m-%d"
            )
            cursor = (
                col.find({"prediction_date": {"$gte": cutoff}})
                .sort("prediction_date", -1)
                .limit(2000)
            )
            rows = list(cursor)
        except Exception as exc:
            return {
                "status": "skipped",
                "reason": "mongo_query_failed",
                "error": str(exc),
                "trace_id": trace_id,
                "generated_at": _utc_now_iso(),
            }
        finally:
            try:
                client.close()
            except Exception:
                pass

        if not rows:
            return {
                "status": "skipped",
                "reason": "no_accuracy_records",
                "cutoff_date": cutoff,
                "trace_id": trace_id,
                "generated_at": _utc_now_iso(),
            }

        total = 0
        correct = 0
        by_pattern: dict[str, dict[str, Any]] = {}
        by_stage: dict[str, dict[str, Any]] = {}

        for r in rows:
            ok = bool(r.get("prediction_correct") is True)
            pattern = str(r.get("pattern") or "unknown")
            stage = str(r.get("stage") or "unknown")
            total += 1
            if ok:
                correct += 1

            by_pattern.setdefault(pattern, {"total": 0, "correct": 0})
            by_pattern[pattern]["total"] += 1
            by_pattern[pattern]["correct"] += 1 if ok else 0

            by_stage.setdefault(stage, {"total": 0, "correct": 0})
            by_stage[stage]["total"] += 1
            by_stage[stage]["correct"] += 1 if ok else 0

        overall_accuracy = (float(correct) / float(total)) if total else 0.0
        for d in (by_pattern, by_stage):
            for _k, v in d.items():
                t = int(v.get("total") or 0)
                c = int(v.get("correct") or 0)
                v["accuracy"] = (float(c) / float(t)) if t else 0.0
                v["total"] = t
                v["correct"] = c

        return {
            "status": "success",
            "source": "mongo:opponent_analysis_accuracy",
            "validation_window": int(self.validation_window),
            "lookback_days": int(self.lookback_days),
            "cutoff_date": cutoff,
            "total_predictions": int(total),
            "correct_predictions": int(correct),
            "overall_accuracy": float(overall_accuracy),
            "by_pattern": by_pattern,
            "by_stage": by_stage,
            "trace_id": trace_id,
            "generated_at": _utc_now_iso(),
            "note": "weekly summary from existing validation records; no remote fetch",
        }


def get_validator_service(*, validation_window: int = 3) -> OpponentValidatorService:
    # 当前只用到 validation_window 作为元信息记录；真实验证窗口的“价格回看”逻辑
    # 在后续 Phase B3 扩展时再引入（必须保持本地数据闭环）。
    _ = int(validation_window)
    return OpponentValidatorService(validation_window=int(validation_window))


__all__ = ["OpponentValidatorService", "get_validator_service"]
