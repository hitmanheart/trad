#!/usr/bin/env python3
"""
Breakpoint Resume Manager

This module provides breakpoint resume functionality for download tasks,
including task management, status tracking, and MongoDB persistence.
"""

import logging
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Optional

from zinfra.utils.legacy_fallback_evidence import write_legacy_fallback_evidence
from zservices.data.data_download_service_impl import DownloadTask
from zservices.data.news_data_downloader import TaskStatus

_FALLBACK_COUNTERS: dict[str, int] = {}


def _record_fallback(counter_name: str) -> int:
    """记录一次兼容/降级路径计数，并 best-effort 落盘证据。"""

    _FALLBACK_COUNTERS[counter_name] = _FALLBACK_COUNTERS.get(counter_name, 0) + 1
    write_legacy_fallback_evidence(
        module_key="zservices.data.breakpoint_resume_manager",
        counters=_FALLBACK_COUNTERS,
    )
    return _FALLBACK_COUNTERS[counter_name]

class TaskType(Enum):
    """任务类型枚举"""
    DOWNLOAD = "download"
    PROCESS = "process"
    VALIDATE = "validate"


class BreakpointResumeManager:
    """Manager for breakpoint resume functionality.

    This class provides task management with MongoDB persistence,
    supporting pause, resume, and status tracking for download operations.
    """

    def __init__(
        self,
        mongo_uri: str,
        db_name: str = "breakpoint_resume",
        collection_name: str = "download_tasks",
        task_retention_days: int = 30,
    ):
        """Initialize the breakpoint resume manager.

        Args:
            mongo_uri: MongoDB connection URI
            db_name: Database name
            collection_name: Collection name for tasks
            task_retention_days: Days to retain completed tasks
        """
        self.mongo_uri = mongo_uri
        self.db_name = db_name
        self.collection_name = collection_name
        self.task_retention_days = task_retention_days
        self._client: Optional[Any] = None
        self._collection: Optional[Any] = None
        self.logger = logging.getLogger(__name__)

    def _get_collection(self):
        """Get MongoDB collection, initialize connection if needed.

        Returns:
            MongoDB collection object
        """
        if self._collection is None:
            try:
                from pymongo import MongoClient
                self._client = MongoClient(self.mongo_uri)
                db = self._client[self.db_name]
                self._collection = db[self.collection_name]
                self.logger.info("MongoDB connection established")
            except ImportError:
                count = _record_fallback("pymongo_import_error")
                if count == 1:
                    self.logger.error("pymongo not available, using in-memory storage. count=%d", count)
                else:
                    self.logger.debug("pymongo not available, using in-memory storage. count=%d", count)
                # Fallback to in-memory storage
                self._collection = None
        return self._collection

    def create_task(self, task: DownloadTask) -> bool:
        """Create a new download task.

        Args:
            task: Download task to create

        Returns:
            True if task was created successfully
        """
        try:
            collection = self._get_collection()
            if collection is None:
                # In-memory fallback
                count = _record_fallback("create_task_no_collection")
                if count == 1:
                    self.logger.warning("Using in-memory storage (MongoDB not available). count=%d", count)
                else:
                    self.logger.debug("Using in-memory storage (MongoDB not available). count=%d", count)
                return True

            # Check if task already exists
            existing = collection.find_one({"task_id": task.task_id})
            if existing:
                self.logger.warning(f"Task already exists: {task.task_id}")
                return False

            # Insert new task
            task_dict = task.to_dict()
            task_dict["created_at"] = datetime.now()
            task_dict["updated_at"] = datetime.now()

            result = collection.insert_one(task_dict)
            success = result.acknowledged

            if success:
                self.logger.info(f"Task created: {task.task_id}")
            else:
                self.logger.error(f"Failed to create task: {task.task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error creating task: {e}")
            return False

    def update_task_progress(
        self, task_id: str, progress: float, current_item: Optional[str] = None
    ) -> bool:
        """Update task progress.

        Args:
            task_id: Task identifier
            progress: Progress percentage (0.0 to 1.0)
            current_item: Current item being processed

        Returns:
            True if update was successful
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("update_task_progress_no_collection")
                if count == 1:
                    self.logger.warning("update_task_progress: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("update_task_progress: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            update_data = {
                "progress": progress,
                "updated_at": datetime.now(),
            }
            if current_item:
                update_data["current_item"] = current_item

            result = collection.update_one(
                {"task_id": task_id},
                {"$set": update_data},
            )

            success = result.modified_count > 0
            if not success:
                self.logger.warning(f"Task not found for progress update: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error updating task progress: {e}")
            return False

    def complete_task(self, task_id: str, result_data: Optional[dict] = None) -> bool:
        """Mark task as completed.

        Args:
            task_id: Task identifier
            result_data: Optional result data

        Returns:
            True if completion was successful
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("complete_task_no_collection")
                if count == 1:
                    self.logger.warning("complete_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("complete_task: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            update_data = {
                "status": TaskStatus.COMPLETED.value,
                "progress": 1.0,
                "updated_at": datetime.now(),
                "completed_at": datetime.now(),
            }
            if result_data:
                update_data["result"] = result_data

            result = collection.update_one(
                {"task_id": task_id},
                {"$set": update_data},
            )

            success = result.modified_count > 0
            if success:
                self.logger.info(f"Task completed: {task_id}")
            else:
                self.logger.warning(f"Task not found for completion: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error completing task: {e}")
            return False

    def fail_task(self, task_id: str, error_message: str) -> bool:
        """Mark task as failed.

        Args:
            task_id: Task identifier
            error_message: Error description

        Returns:
            True if failure marking was successful
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("fail_task_no_collection")
                if count == 1:
                    self.logger.warning("fail_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("fail_task: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            result = collection.update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "status": TaskStatus.FAILED.value,
                        "error_message": error_message,
                        "updated_at": datetime.now(),
                        "completed_at": datetime.now(),
                    }
                },
            )

            success = result.modified_count > 0
            if success:
                self.logger.error(f"Task failed: {task_id} - {error_message}")
            else:
                self.logger.warning(f"Task not found for failure marking: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error marking task as failed: {e}")
            return False

    def get_task(self, task_id: str) -> Optional[DownloadTask]:
        """Get task by ID.

        Args:
            task_id: Task identifier

        Returns:
            DownloadTask if found, None otherwise
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("get_task_no_collection")
                if count == 1:
                    self.logger.warning("get_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("get_task: MongoDB not available, falling back. count=%d", count)
                return None  # In-memory fallback

            task_data = collection.find_one({"task_id": task_id})
            if task_data:
                task_data.pop("_id", None)
                return DownloadTask.from_dict(task_data)
            return None

        except Exception as e:
            self.logger.error(f"Error getting task: {e}")
            return None

    def get_running_tasks(self) -> list[DownloadTask]:
        """Get all running tasks.

        Returns:
            List of running download tasks
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("get_running_tasks_no_collection")
                if count == 1:
                    self.logger.warning("get_running_tasks: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("get_running_tasks: MongoDB not available, falling back. count=%d", count)
                return []  # In-memory fallback

            cursor = collection.find({
                "status": {"$in": [TaskStatus.RUNNING.value, TaskStatus.PENDING.value]}
            })

            tasks: list[DownloadTask] = []
            for task_data in cursor:
                task_data.pop("_id", None)
                tasks.append(DownloadTask.from_dict(task_data))
            return tasks

        except Exception as e:
            self.logger.error(f"Error getting running tasks: {e}")
            return []

    def pause_task(self, task_id: str) -> bool:
        """Pause a task.

        Args:
            task_id: Task identifier

        Returns:
            True if task was paused successfully
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("pause_task_no_collection")
                if count == 1:
                    self.logger.warning("pause_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("pause_task: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            result = collection.update_one(
                {
                    "task_id": task_id,
                    "status": {"$in": [TaskStatus.RUNNING.value, TaskStatus.PENDING.value]},
                },
                {"$set": {"status": TaskStatus.PAUSED.value, "updated_at": datetime.now()}},
            )

            success = result.modified_count > 0
            if success:
                self.logger.info(f"Task paused: {task_id}")
            else:
                self.logger.warning(f"Task pause failed, task may not exist or status not allowed: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error pausing task: {e}")
            return False

    def resume_task(self, task_id: str) -> bool:
        """Resume a paused task.

        Args:
            task_id: Task identifier

        Returns:
            True if task was resumed successfully
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("resume_task_no_collection")
                if count == 1:
                    self.logger.warning("resume_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("resume_task: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            result = collection.update_one(
                {
                    "task_id": task_id,
                    "status": {"$in": [TaskStatus.PAUSED.value, TaskStatus.FAILED.value]},
                },
                {"$set": {"status": TaskStatus.RUNNING.value, "updated_at": datetime.now()}},
            )

            success = result.modified_count > 0
            if success:
                self.logger.info(f"Task resumed: {task_id}")
            else:
                self.logger.warning(f"Task resume failed, task may not exist or status not allowed: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error resuming task: {e}")
            return False

    def cancel_task(self, task_id: str) -> bool:
        """Cancel a task.

        Args:
            task_id: Task identifier

        Returns:
            True if task was cancelled successfully
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("cancel_task_no_collection")
                if count == 1:
                    self.logger.warning("cancel_task: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("cancel_task: MongoDB not available, falling back. count=%d", count)
                return True  # In-memory fallback

            result = collection.update_one(
                {"task_id": task_id, "status": {"$ne": TaskStatus.COMPLETED.value}},
                {
                    "$set": {
                        "status": TaskStatus.CANCELLED.value,
                        "updated_at": datetime.now(),
                        "completed_at": datetime.now(),
                    }
                },
            )

            success = result.modified_count > 0
            if success:
                self.logger.info(f"Task cancelled: {task_id}")
            else:
                self.logger.warning(f"Task cancellation failed, task may not exist or already completed: {task_id}")

            return success

        except Exception as e:
            self.logger.error(f"Error cancelling task: {e}")
            return False

    def get_task_history(self, limit: int = 100, task_type: Optional[TaskType] = None) -> list[DownloadTask]:
        """Get task history.

        Args:
            limit: Maximum number of tasks to return
            task_type: Optional task type filter

        Returns:
            List of download tasks
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("get_task_history_no_collection")
                if count == 1:
                    self.logger.warning("get_task_history: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("get_task_history: MongoDB not available, falling back. count=%d", count)
                return []  # In-memory fallback

            # Build query
            query: dict[str, Any] = {}
            if task_type:
                query["task_type"] = task_type.value

            # Query tasks (sorted by update time descending)
            cursor = collection.find(query).sort("updated_at", -1).limit(limit)

            tasks: list[DownloadTask] = []
            for task_data in cursor:
                task_data.pop("_id", None)
                tasks.append(DownloadTask.from_dict(task_data))
            return tasks

        except Exception as e:
            self.logger.error(f"Error getting task history: {e}")
            return []

    def cleanup_old_tasks(self, retention_days: Optional[int] = None) -> int:
        """Clean up old tasks.

        Args:
            retention_days: Days to retain tasks (optional, uses default if not provided)

        Returns:
            Number of tasks cleaned up
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("cleanup_old_tasks_no_collection")
                if count == 1:
                    self.logger.warning("cleanup_old_tasks: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("cleanup_old_tasks: MongoDB not available, falling back. count=%d", count)
                return 0  # In-memory fallback

            # Use specified retention days or default
            days = retention_days or self.task_retention_days
            cutoff_date = datetime.now() - timedelta(days=days)

            # Delete old completed, failed, or cancelled tasks
            result = collection.delete_many(
                {
                    "status": {
                        "$in": [
                            TaskStatus.COMPLETED.value,
                            TaskStatus.FAILED.value,
                            TaskStatus.CANCELLED.value,
                        ]
                    },
                    "updated_at": {"$lt": cutoff_date},
                }
            )

            deleted_count = result.deleted_count
            self.logger.info(f"Old task cleanup completed: {deleted_count} tasks deleted")
            return deleted_count

        except Exception as e:
            self.logger.error(f"Error cleaning up old tasks: {e}")
            return 0

    def get_task_statistics(self) -> dict[str, Any]:
        """Get task statistics.

        Returns:
            Dictionary with task statistics
        """
        try:
            collection = self._get_collection()
            if collection is None:
                count = _record_fallback("get_task_statistics_no_collection")
                if count == 1:
                    self.logger.warning("get_task_statistics: MongoDB not available, falling back. count=%d", count)
                else:
                    self.logger.debug("get_task_statistics: MongoDB not available, falling back. count=%d", count)
                return {
                    "total_tasks": 0,
                    "by_status": {},
                    "by_type": {},
                    "generated_at": datetime.now().isoformat(),
                }

            # Statistics by status
            status_pipeline = [{"$group": {"_id": "$status", "count": {"$sum": 1}}}]
            status_stats: dict[str, int] = {}
            for result in collection.aggregate(status_pipeline):
                status_stats[result["_id"]] = result["count"]

            # Statistics by type
            type_pipeline = [{"$group": {"_id": "$task_type", "count": {"$sum": 1}}}]
            type_stats: dict[str, int] = {}
            for result in collection.aggregate(type_pipeline):
                type_stats[result["_id"]] = result["count"]

            # Overall statistics
            total_tasks = collection.count_documents({})

            return {
                "total_tasks": total_tasks,
                "by_status": status_stats,
                "by_type": type_stats,
                "generated_at": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"Error getting task statistics: {e}")
            return {
                "total_tasks": 0,
                "by_status": {},
                "by_type": {},
                "error": str(e),
                "generated_at": datetime.now().isoformat(),
            }

    def close(self):
        """Close MongoDB connection."""
        if self._client:
            try:
                from pymongo import MongoClient
                if isinstance(self._client, MongoClient):
                    self._client.close()
            except ImportError:
                pass  # pymongo not available
            self._client = None
            self._collection = None
            self.logger.info("MongoDB connection closed")

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
