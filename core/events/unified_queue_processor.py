"""统一队列处理器

整合事件驱动和文件监听两个数据, 实现去抖+批量处理机制.
提供版本指纹去重、WAL崩溃恢复、原子文件操作等核心功能.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .event_queue import EventQueue
from .event_types import EventType
from .events import DataSaveEvent


@dataclass
class FileFingerprint:
    """文件指纹, 用于去重检测"""

    path: str
    mtime: float
    size: int
    hash_md5: str | None = None  # 可选的文件内容哈希

    def __str__(self) -> str:
        return f"{self.path}:{self.mtime}:{self.size}:{self.hash_md5 or 'no_hash'}"


@dataclass
class ProcessingTask:
    """处理任务"""

    event: Any  # 事件对象
    fingerprint: FileFingerprint
    timestamp: datetime = field(default_factory=datetime.now)
    retry_count: int = 0


class UnifiedQueueProcessor:
    """统一队列处理器

    核心功能:
    1. 去抖+批量处理: 相同文件的多次变更合并为一次处理
    2. 版本指纹去重: 基于(mtime, size, hash)避免重复处理
    3. WAL崩溃恢复: 写前日志确保处理的原子性
    4. 原子文件操作: 防护半成品文件
    """

    _instance: UnifiedQueueProcessor | None = None
    _lock_instance = threading.Lock()

    @classmethod
    def get_instance(cls) -> UnifiedQueueProcessor | None:
        """获取单例实例"""
        return cls._instance

    @classmethod
    def set_instance(cls, instance: UnifiedQueueProcessor) -> None:
        """设置单例实例"""
        with cls._lock_instance:
            cls._instance = instance

    def __init__(
        self,
        event_queue: EventQueue,
        debounce_seconds: float = 2.0,
        batch_window_seconds: float = 10.0,
        max_batch_size: int = 100,
        wal_file_path: str | None = None,
        enable_file_hash: bool = False,
    ):
        self.event_queue = event_queue
        self.debounce_seconds = debounce_seconds
        self.batch_window_seconds = batch_window_seconds
        self.max_batch_size = max_batch_size
        self.enable_file_hash = enable_file_hash

        # WAL 写前日志文件路径
        self.wal_file_path = wal_file_path or "data_cache/metadata_update.wal"

        # 内部状态
        self._pending_tasks: dict[str, ProcessingTask] = {}  # 文件路径 -> 任务
        self._processed_fingerprints: set[str] = set()  # 已处理的指纹集合
        self._batch_timer: threading.Timer | None = None
        self._lock = threading.RLock()
        self._running = False
        self._worker_thread: threading.Thread | None = None

        # 统计信息
        self._stats = {
            "events_received": 0,
            "events_deduplicated": 0,
            "batches_processed": 0,
            "files_processed": 0,
            "errors": 0,
        }

        # 处理回调函数
        self._processors: dict[EventType, Callable] = {}

    def register_processor(self, event_type: EventType, processor: Callable):
        """注册事件处理器"""
        self._processors[event_type] = processor

    def start(self):
        """启动处理器"""
        with self._lock:
            if self._running:
                return

            self._running = True
            # 恢复WAL中未完成的任务
            self._recover_from_wal()

            # 启动工作线程
            self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
            self._worker_thread.start()

    def stop(self):
        """停止处理器"""
        with self._lock:
            self._running = False
            if self._batch_timer:
                self._batch_timer.cancel()

        if self._worker_thread:
            self._worker_thread.join(timeout=5.0)

    def submit_event(self, event: Any) -> bool:
        """提交事件到队列

        Returns:
            bool: True表示事件被接受, False表示被去重跳过
        """
        with self._lock:
            if not self._running:
                return False

            self._stats["events_received"] += 1

            # 只处理数据保存事件
            if not isinstance(event, DataSaveEvent):
                self.event_queue.put(event)
                return True

            # 生成文件指纹
            fingerprint = self._generate_fingerprint(event.file_path)
            if not fingerprint:
                return False

            # 检查是否已处理过相同指纹
            fingerprint_str = str(fingerprint)
            if fingerprint_str in self._processed_fingerprints:
                self._stats["events_deduplicated"] += 1
                return False

            # 创建处理任务
            task = ProcessingTask(event=event, fingerprint=fingerprint)

            # 如果是相同文件的重复事件, 更新任务（去抖）
            if event.file_path in self._pending_tasks:
                old_task = self._pending_tasks[event.file_path]
                task.retry_count = old_task.retry_count

            self._pending_tasks[event.file_path] = task

            # 启动或重置批处理定时器
            self._schedule_batch_processing()

            return True

    def _generate_fingerprint(self, file_path: str) -> FileFingerprint | None:
        """生成文件指纹"""
        try:
            path_obj = Path(file_path)
            if not path_obj.exists():
                return None

            stat = path_obj.stat()
            fingerprint = FileFingerprint(path=file_path, mtime=stat.st_mtime, size=stat.st_size)

            # 可选: 计算文件内容哈希
            if self.enable_file_hash and stat.st_size < 10 * 1024 * 1024:  # 小于10MB
                try:
                    with open(file_path, "rb") as f:
                        content = f.read()
                        fingerprint.hash_md5 = hashlib.sha256(content).hexdigest()
                except Exception:
                    pass  # 哈希计算失败不影响主流程

            return fingerprint

        except Exception:
            return None

    def _schedule_batch_processing(self):
        """调度批处理"""
        if self._batch_timer:
            self._batch_timer.cancel()

        # 检查是否达到批处理条件
        should_process_now = len(self._pending_tasks) >= self.max_batch_size or any(
            datetime.now() - task.timestamp > timedelta(seconds=self.batch_window_seconds)
            for task in self._pending_tasks.values()
        )

        if should_process_now:
            self._process_batch()
        else:
            # 设置定时器
            self._batch_timer = threading.Timer(self.debounce_seconds, self._process_batch)
            self._batch_timer.start()

    def _process_batch(self):
        """处理当前批次"""
        with self._lock:
            if not self._pending_tasks:
                return

            # 获取当前批次任务
            current_batch = dict(self._pending_tasks)
            self._pending_tasks.clear()

            # 写入WAL
            wal_entry = {
                "timestamp": datetime.now().isoformat(),
                "batch_id": f"batch_{int(time.time() * 1000)}",
                "tasks": [
                    {
                        "file_path": task.fingerprint.path,
                        "event_type": task.event.type.value,
                        "fingerprint": str(task.fingerprint),
                    }
                    for task in current_batch.values()
                ],
            }

            self._write_wal_entry(wal_entry)

        try:
            # 处理批次
            self._execute_batch(current_batch, wal_entry["batch_id"])

            # 更新已处理指纹集合
            with self._lock:
                for task in current_batch.values():
                    self._processed_fingerprints.add(str(task.fingerprint))

                self._stats["batches_processed"] += 1
                self._stats["files_processed"] += len(current_batch)

            # 清理WAL条目
            self._clear_wal_entry(wal_entry["batch_id"])

        except Exception as e:
            # 处理失败, 记录错误
            with self._lock:
                self._stats["errors"] += 1

            # 可以选择重试或记录到错误日志
            print(f"批处理失败: {e}")

    def _execute_batch(self, batch: dict[str, ProcessingTask], batch_id: str):
        """执行批处理任务"""
        # 按事件类型分组
        events_by_type = defaultdict(list)
        for task in batch.values():
            events_by_type[task.event.type].append(task.event)

        # 调用对应的处理器
        for event_type, events in events_by_type.items():
            if event_type in self._processors:
                processor = self._processors[event_type]
                processor(events, batch_id)

    def _write_wal_entry(self, entry: dict[str, Any]):
        """写入WAL条目"""
        try:
            os.makedirs(os.path.dirname(self.wal_file_path), exist_ok=True)
            with open(self.wal_file_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"WAL写入失败: {e}")

    def _clear_wal_entry(self, batch_id: str):
        """清理已完成的WAL条目"""
        try:
            if not os.path.exists(self.wal_file_path):
                return

            # 读取所有条目, 过滤掉已完成的
            remaining_entries = []
            with open(self.wal_file_path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        entry = json.loads(line)
                        if entry.get("batch_id") != batch_id:
                            remaining_entries.append(line)

            # 重写文件
            with open(self.wal_file_path, "w", encoding="utf-8") as f:
                f.writelines(remaining_entries)

        except Exception as e:
            print(f"WAL清理失败: {e}")

    def _recover_from_wal(self):
        """从WAL恢复未完成的任务"""
        recovered_count = 0
        try:
            if not os.path.exists(self.wal_file_path):
                return

            with open(self.wal_file_path, encoding="utf-8") as f:
                lines = f.readlines()

            # 处理每个WAL条目
            for line in lines:
                if line.strip():
                    try:
                        entry = json.loads(line)
                        batch_id = entry.get("batch_id")
                        events_data = entry.get("events", [])

                        # 重建事件对象
                        recovered_events = []
                        for event_data in events_data:
                            event_type = EventType(event_data.get("type"))
                            if event_type == EventType.DATA_SAVE:
                                from core.events.data_save_event import DataSaveEvent

                                event = DataSaveEvent(
                                    file_path=event_data.get("file_path"),
                                    data_type=event_data.get("data_type"),
                                    metadata=event_data.get("metadata", {}),
                                )
                                recovered_events.append(event)

                        # 重新处理恢复的事件
                        if recovered_events:
                            event_type = recovered_events[0].type
                            if event_type in self._processors:
                                processor = self._processors[event_type]
                                processor(recovered_events, batch_id)
                                recovered_count += 1
                                print(f"恢复WAL条目: {batch_id} ({len(recovered_events)}个事件)")

                    except Exception as entry_error:
                        print(f"恢复WAL条目失败: {entry_error}")

            # 清空WAL文件（恢复完成）
            if recovered_count > 0:
                open(self.wal_file_path, "w").close()
                print(f"WAL恢复完成, 共恢复{recovered_count}个批次")

        except Exception as e:
            print(f"WAL恢复失败: {e}")

        return recovered_count

    def _worker_loop(self):
        """工作线程主循环"""
        while self._running:
            try:
                # 处理普通事件队列中的事件
                if not self.event_queue.empty():
                    event = self.event_queue.get()
                    if event.type in self._processors:
                        processor = self._processors[event.type]
                        processor([event], f"single_{int(time.time() * 1000)}")

                time.sleep(0.1)  # 避免CPU占用过高

            except Exception as e:
                print(f"工作线程错误: {e}")
                time.sleep(1.0)

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息"""
        with self._lock:
            return dict(self._stats)

    def clear_fingerprint_cache(self):
        """清理指纹缓存（用于测试或重置）"""
        with self._lock:
            self._processed_fingerprints.clear()
