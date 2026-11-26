#!/usr/bin/env python3
"""下载状态管理器

管理数据下载任务的状态记录和查询
"""

from zinfra.logging import get_logger
import json
import sqlite3
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path

from share.types import DataType
from config.path_manager import PathManager

logger = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _json_list(raw: object) -> list[object]:
    if isinstance(raw, list):
        return list(raw)
    try:
        payload = json.loads(str(raw or "[]"))
    except (TypeError, ValueError):
        return []
    return payload if isinstance(payload, list) else []


def _as_dict(raw: object) -> JsonDict:
    if not isinstance(raw, dict):
        return {}
    return {str(key): item for key, item in raw.items()}


def _json_rows(raw: object) -> JsonRows:
    return [_as_dict(row) for row in _json_list(raw) if isinstance(row, dict)]


def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return int(default)
    return int(default)


def _string_values(rows: JsonRows, key: str) -> list[str]:
    return sorted({value for row in rows if isinstance((value := row.get(key)), str) and value})


class UpdateStatus(Enum):
    """更新状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"  # 部分成功


class DownloadStatusManager:
    """下载状态管理器"""

    def __init__(self, db_path: str | None = None, *, retention_days: int | None = 90) -> None:
        """初始化

        Args:
            db_path: 数据库路径（默认持久化在 runtime_data，支持跨重启的状态查询）
            retention_days: 状态记录保留天数（只影响 download_status.db，不影响真实数据文件）
        """
        if db_path is None:
            pm = PathManager()
            self.db_path = pm.get_runtime_dir() / "download_status.db"
        else:
            self.db_path = Path(db_path)
        self.retention_days = retention_days
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_database()
        if self.retention_days is not None:
            try:
                self.purge_older_than(self.retention_days)
            except (sqlite3.Error, OSError, TypeError, ValueError) as e:
                logger.warning(f"下载状态清理失败（忽略，不影响主流程）: {e}")

    def _init_database(self) -> None:
        """初始化数据库"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 创建下载历史表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS download_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date DATE NOT NULL,
                data_type VARCHAR(50) NOT NULL,
                status VARCHAR(20) NOT NULL,
                error_msg TEXT,
                record_count INTEGER,
                file_size_kb REAL,
                download_duration_seconds REAL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(date, data_type)
            )
        """)

        # 创建每日更新状态表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS daily_update_status (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                update_date DATE NOT NULL UNIQUE,
                update_time TIMESTAMP,
                status VARCHAR(20),
                trigger_type VARCHAR(20),
                data_types_json TEXT,
                total_types INTEGER,
                success_types INTEGER,
                failed_types INTEGER,
                error_details TEXT,
                started_at TIMESTAMP,
                completed_at TIMESTAMP
            )
        """)

        # 创建索引
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_download_history_date
            ON download_history(date)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_download_history_type_status
            ON download_history(data_type, status)
        """)

        conn.commit()
        conn.close()

        logger.info(f"数据库初始化完成: {self.db_path}")

    def purge_older_than(self, days: int) -> None:
        """清理过旧的下载状态记录（不影响真实数据文件）。"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute(
                "DELETE FROM download_history WHERE date < ?",
                (cutoff,),
            )
            cursor.execute(
                "DELETE FROM daily_update_status WHERE update_date < ?",
                (cutoff,),
            )
            conn.commit()
        finally:
            conn.close()

    def record_download_attempt(
        self,
        date: str,
        data_type: DataType,
        status: str,
        error_msg: str | None = None,
        record_count: int | None = None,
        file_size_kb: float | None = None,
        download_duration: float | None = None
    ) -> None:
        """记录下载尝试

        Args:
            date: 日期
            data_type: 数据类型
            status: 状态（success/failed/partial）
            error_msg: 错误信息
            record_count: 记录数
            file_size_kb: 文件大小（KB）
            download_duration: 下载耗时（秒）
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT OR REPLACE INTO download_history
                (date, data_type, status, error_msg, record_count,
                 file_size_kb, download_duration_seconds, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                date,
                data_type.value,
                status,
                error_msg,
                record_count,
                file_size_kb,
                download_duration,
                datetime.now().isoformat()
            ))

            conn.commit()
            logger.debug(f"记录下载尝试: {date} {data_type.value} {status}")

        except (sqlite3.Error, TypeError, ValueError) as e:
            logger.error(f"记录下载尝试失败: {e}")
            conn.rollback()
        finally:
            conn.close()

    def get_last_success_date(self, data_type: DataType) -> str | None:
        """获取指定数据类型的最后成功日期

        Args:
            data_type: 数据类型

        Returns:
            最后成功日期，如果没有则返回None
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT MAX(date) FROM download_history
            WHERE data_type = ? AND status = 'success'
        """, (data_type.value,))

        result = cursor.fetchone()
        conn.close()

        return result[0] if result and result[0] else None

    def get_overall_last_success_date(
        self,
        data_types: list[DataType]
    ) -> str | None:
        """获取所有数据类型都成功的最后日期

        Args:
            data_types: 数据类型列表

        Returns:
            所有类型都成功的最后日期
        """
        # 获取每个数据类型的最后成功日期
        last_dates = []
        for data_type in data_types:
            last_date = self.get_last_success_date(data_type)
            if last_date:
                last_dates.append(last_date)

        if not last_dates:
            return None

        # 返回最小的日期（所有类型都有的最近日期）
        return min(last_dates)

    def get_download_status(self, data_type: DataType, date: str) -> str:
        """获取指定数据类型和日期的下载状态

        Args:
            data_type: 数据类型
            date: 日期

        Returns:
            状态（success/failed/partial/unknown）
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT status FROM download_history
            WHERE data_type = ? AND date = ?
        """, (data_type.value, date))

        result = cursor.fetchone()
        conn.close()

        return result[0] if result else "unknown"

    def get_downloaded_dates(
        self,
        start_date: str,
        end_date: str,
        *,
        data_types: list[DataType] | None = None,
    ) -> list[str]:
        """获取区间内"已下载完成"的日期列表。

        说明：
        - 若提供 data_types，则仅当该日期下这些类型均为 success 才认为"已下载完成"；
        - 否则返回区间内任意类型 success 的日期集合（较宽松，仅用于调试）。
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            if data_types:
                placeholders = ",".join(["?"] * len(data_types))
                params: list[object] = [start_date, end_date] + [dt.value for dt in data_types] + [len(data_types)]
                cursor.execute(
                    f"""
                    SELECT date
                    FROM download_history
                    WHERE date BETWEEN ? AND ?
                      AND status='success'
                      AND data_type IN ({placeholders})
                    GROUP BY date
                    HAVING COUNT(DISTINCT data_type) = ?
                    ORDER BY date
                    """,
                    params,
                )
            else:
                cursor.execute(
                    """
                    SELECT DISTINCT date
                    FROM download_history
                    WHERE date BETWEEN ? AND ?
                      AND status='success'
                    ORDER BY date
                    """,
                    (start_date, end_date),
                )
            rows = cursor.fetchall()
            return [r[0] for r in rows if r and r[0]]
        finally:
            conn.close()

    @staticmethod
    def _to_yyyymmdd(date: str) -> str:
        return str(date or "").strip().replace("-", "")[:8]

    @staticmethod
    def _to_yyyy_mm_dd(day: str | None) -> str | None:
        s = str(day or "").strip()
        if len(s) == 8 and s.isdigit():
            return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
        return None

    def _build_raw_snapshot_coverage_status(self, date: str) -> JsonDict:
        ymd = self._to_yyyymmdd(date)
        target_day = self._to_yyyy_mm_dd(ymd)
        if target_day is None:
            return {"checked": False, "error": f"invalid_date:{date}"}
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import (
                read_latest_required_snapshot_coverage,
            )

            latest_expected, missing = read_latest_required_snapshot_coverage(trade_date=target_day)
            complete = latest_expected == ymd and not missing
            return {
                "checked": True,
                "status": "success" if latest_expected else "error",
                "latest_expected_open_day": latest_expected,
                "latest_expected_open_date": self._to_yyyy_mm_dd(latest_expected),
                "missing_required_latest_expected_total": len(missing),
                "datasets_missing_latest_expected": missing,
                "complete": complete,
                "complete_day": target_day if complete else None,
            }
        except (
            ImportError,
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
        ) as exc:
            return {"checked": False, "error": str(exc)}

    def _attach_effective_status(
        self,
        row: JsonDict,
        *,
        include_raw_audit: bool,
    ) -> JsonDict:
        row["db_status"] = row.get("status") or "unknown"
        row["db_updated"] = bool(row.get("updated"))
        row["effective_data_status"] = (
            "db_completed" if bool(row.get("updated")) else str(row["db_status"])
        )
        row["effective_updated"] = bool(row.get("updated"))
        row["db_status_overridden_by_raw_coverage"] = False
        if not include_raw_audit:
            return row

        raw_status = self._build_raw_snapshot_coverage_status(str(row.get("date") or ""))
        row["raw_snapshot_coverage"] = raw_status
        if bool(raw_status.get("complete")):
            if (
                _int_value(row.get("failed_types")) > 0
                or str(row.get("status") or "") == UpdateStatus.FAILED.value
            ):
                row["effective_data_status"] = "db_failed_raw_complete"
                row["db_status_overridden_by_raw_coverage"] = True
            row["effective_updated"] = True
            row["raw_audit_complete_day"] = raw_status.get("complete_day")
        elif bool(raw_status.get("checked")):
            row["effective_data_status"] = "raw_incomplete"
            row["effective_updated"] = False
            row["raw_audit_complete_day"] = None
        return row

    def get_download_history(
        self,
        days: int = 7,
        *,
        include_raw_audit: bool = False,
    ) -> JsonRows:
        """获取最近 N 天的下载历史（用于 UI 展示）。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT *
                FROM daily_update_status
                ORDER BY update_date DESC
                LIMIT ?
                """,
                (days,),
            )
            rows = cursor.fetchall()
            out: JsonRows = []
            for r in rows:
                details = _json_list(r["data_types_json"])
                row: JsonDict = {
                    "date": r["update_date"],
                    "status": r["status"] or "unknown",
                    "updated": (r["status"] or "") == UpdateStatus.COMPLETED.value,
                    "update_time": r["update_time"],
                    "trigger_type": r["trigger_type"],
                    "success_types": r["success_types"],
                    "failed_types": r["failed_types"],
                    "total_types": r["total_types"],
                    "details": details,
                }
                out.append(self._attach_effective_status(row, include_raw_audit=include_raw_audit))
            return out
        finally:
            conn.close()

    def get_download_summary(
        self,
        start_date: str,
        end_date: str,
        data_types: list[DataType]
    ) -> dict[str, JsonDict]:
        """获取下载摘要

        Args:
            start_date: 开始日期
            end_date: 结束日期
            data_types: 数据类型列表

        Returns:
            摘要字典
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        summary: dict[str, JsonDict] = {}

        for data_type in data_types:
            cursor.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed
                FROM download_history
                WHERE data_type = ? AND date BETWEEN ? AND ?
            """, (data_type.value, start_date, end_date))

            result = cursor.fetchone()
            summary[data_type.value] = {
                "total": result[0],
                "success": result[1] or 0,
                "failed": result[2] or 0,
            }

        conn.close()
        return summary

    def get_download_history_window(
        self,
        *,
        start_timestamp: str,
        end_timestamp: str,
    ) -> JsonRows:
        """按时间窗口获取 download_history 记录（用于 UI 展示某次批量下载的完成态）。

        说明：
        - timestamp 字段使用 datetime.now().isoformat() 写入，字符串可按时间字
          典序比较（不含时区）；
        - 该查询仅用于"展示/回溯/定位"，不作为真实数据 SSOT。
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT *
                FROM download_history
                WHERE timestamp >= ? AND timestamp <= ?
                ORDER BY timestamp ASC
                """,
                (start_timestamp, end_timestamp),
            )
            rows = cursor.fetchall()
            return [_as_dict(dict(r)) for r in rows]
        finally:
            conn.close()

    def get_download_batch_summary(
        self,
        *,
        start_timestamp: str,
        end_timestamp: str,
    ) -> JsonDict:
        """给定时间窗口，汇总批量下载的完成情况（日期范围/类型覆盖/失败数）。"""
        rows = self.get_download_history_window(
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
        )
        if not rows:
            return {
                "total_rows": 0,
                "date_count": 0,
                "date_range": None,
                "data_types": [],
                "failed_rows": 0,
                "by_type": {},
            }

        dates = _string_values(rows, "date")
        data_types = _string_values(rows, "data_type")
        by_type: dict[str, dict[str, int]] = {}
        failed_rows = 0

        for r in rows:
            dt = str(r.get("data_type") or "unknown")
            st = str(r.get("status") or "unknown")
            by_type.setdefault(dt, {"total": 0, "success": 0, "failed": 0, "partial": 0})
            by_type[dt]["total"] += 1
            if st == "success":
                by_type[dt]["success"] += 1
            elif st == "failed":
                by_type[dt]["failed"] += 1
                failed_rows += 1
            elif st == "partial":
                by_type[dt]["partial"] += 1
                failed_rows += 1
            else:
                failed_rows += 1

        date_range = (dates[0], dates[-1]) if dates else None
        return {
            "total_rows": len(rows),
            "date_count": len(dates),
            "date_range": date_range,
            "data_types": data_types,
            "failed_rows": failed_rows,
            "by_type": by_type,
        }

    def get_latest_download_timestamp(self) -> str | None:
        """获取 download_history 的最新 timestamp（用于 UI 回溯最近一次批量写入窗口）。"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT MAX(timestamp) FROM download_history")
            row = cursor.fetchone()
            if not row or not row[0]:
                return None
            return str(row[0])
        finally:
            conn.close()

    def get_recent_batch_summary(self, *, window_minutes: int = 30) -> JsonDict:
        """以最新 timestamp 为锚点，回溯一个时间窗口的批量下载摘要（弱保证）。"""
        latest = self.get_latest_download_timestamp()
        if not latest:
            return {
                "anchor_timestamp": None,
                "window_minutes": int(window_minutes),
                **self.get_download_batch_summary(
                    start_timestamp="0000-01-01T00:00:00",
                    end_timestamp="0000-01-01T00:00:00",
                ),
            }
        try:
            end_dt = datetime.fromisoformat(latest)
        except (TypeError, ValueError):
            end_dt = datetime.now()
        start_dt = end_dt - timedelta(minutes=int(window_minutes))
        summary = self.get_download_batch_summary(
            start_timestamp=start_dt.isoformat(),
            end_timestamp=end_dt.isoformat(),
        )
        summary["anchor_timestamp"] = latest
        summary["window_minutes"] = int(window_minutes)
        return summary

    def start_daily_update(
        self,
        date: str,
        trigger_type: str = 'manual',
        data_types: list[DataType] | None = None,
        *,
        retrying_types: list[DataType] | None = None,
    ) -> int:
        """开始当日数据更新

        Args:
            date: 日期
            trigger_type: 触发类型（auto/manual）
            data_types: 数据类型列表
            retrying_types: 缩窄重试实际下载的类型，其余类型恢复同日逐类状态。

        Returns:
            更新任务ID
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        total_types = len(data_types) if data_types else 0

        details: JsonRows = []
        if retrying_types and data_types:
            carried_types = {kind.value for kind in data_types if kind not in retrying_types}
            cursor.execute("BEGIN IMMEDIATE")
            rows = cursor.execute(
                """
                SELECT data_type, status, record_count, error_msg
                FROM download_history WHERE date = ?
                ORDER BY data_type
                """,
                (date,),
            ).fetchall()
            for data_type, status, records, error in rows:
                if data_type in carried_types:
                    details.append({"type": data_type, "status": status, "records": records, "error": error})

        cursor.execute("""
            INSERT OR REPLACE INTO daily_update_status
            (update_date, update_time, status, trigger_type,
             total_types, success_types, failed_types, started_at, data_types_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            date,
            datetime.now().isoformat(),
            UpdateStatus.RUNNING.value,
            trigger_type,
            total_types,
            sum(detail["status"] == "success" for detail in details),
            sum(detail["status"] == "failed" for detail in details),
            datetime.now().isoformat(),
            json.dumps(details, ensure_ascii=False) if details else None,
        ))

        update_id = int(cursor.lastrowid or 0)
        conn.commit()
        conn.close()

        logger.info(f"开始当日更新: {date} (ID: {update_id})")
        return update_id

    def update_daily_progress(
        self,
        update_id: int,
        data_type: DataType,
        status: str,
        **kwargs: object
    ) -> None:
        """更新当日进度

        Args:
            update_id: 更新任务ID
            data_type: 数据类型
            status: 状态
            **kwargs: 其他信息
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 读取当前状态
        cursor.execute("""
            SELECT data_types_json, success_types, failed_types
            FROM daily_update_status
            WHERE id = ?
        """, (update_id,))

        result = cursor.fetchone()
        if not result:
            conn.close()
            return

        data_types_json = _json_list(result[0])
        success_types = result[1] or 0
        failed_types = result[2] or 0

        # 更新数据类型状态
        data_types_json.append({
            "type": data_type.value,
            "status": status,
            **kwargs
        })

        # 统计成功/失败数
        if status == 'success':
            success_types += 1
        elif status == 'failed':
            failed_types += 1

        # 更新数据库
        cursor.execute("""
            UPDATE daily_update_status
            SET data_types_json = ?, success_types = ?, failed_types = ?
            WHERE id = ?
        """, (
            json.dumps(data_types_json, ensure_ascii=False),
            success_types,
            failed_types,
            update_id
        ))

        conn.commit()
        conn.close()

    def complete_daily_update(
        self,
        update_id: int,
        status: str = 'completed'
    ) -> None:
        """完成当日更新

        Args:
            update_id: 更新任务ID
            status: 最终状态
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE daily_update_status
            SET status = ?, completed_at = ?
            WHERE id = ?
        """, (status, datetime.now().isoformat(), update_id))

        conn.commit()
        conn.close()

        logger.info(f"完成当日更新: ID {update_id}, 状态: {status}")

    def get_today_status(self, date: str, *, include_raw_audit: bool = False) -> JsonDict:
        """获取今日更新状态

        Args:
            date: 日期

        Returns:
            状态字典
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM daily_update_status
            WHERE update_date = ?
        """, (date,))

        result = cursor.fetchone()
        conn.close()

        if not result:
            pending_row: JsonDict = {
                "date": date,
                "status": "pending",
                "updated": False,
                "update_time": None,
                "details": []
            }
            return self._attach_effective_status(pending_row, include_raw_audit=include_raw_audit)

        status_row: JsonDict = {
            "date": date,
            "status": result['status'],
            "updated": result['status'] == 'completed',
            "update_time": result['update_time'],
            "trigger_type": result['trigger_type'],
            "success_types": result['success_types'],
            "failed_types": result['failed_types'],
            "total_types": result['total_types'],
            "details": _json_list(result["data_types_json"])
        }
        return self._attach_effective_status(status_row, include_raw_audit=include_raw_audit)
