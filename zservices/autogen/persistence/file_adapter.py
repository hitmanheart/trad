"""
文件系统持久化适配�?用于本地开发和测试的文件系统持久化实现,支持JSON格式的数据存储和检�?设计特点:
1. 轻量�? 无需外部数据库依�?2. 易调�? JSON格式便于调试和查�?3. 目录结构: 按日期和类型组织文件
4. 线程安全: 支持并发读写操作
版本: v1.0.0
创建时间: 2024�?�?"""
import json
import uuid
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any

from .base_adapter import BaseAdapter, PersistenceError


class FileSystemAdapter(BaseAdapter):
    """
    文件系统持久化适配�?    将监控数据和代际结果保存到文本文件系统中
    使用JSON格式存储并按日期类型组织目录结构
    """

    def __init__(self, base_path: str = "data/autogen_persistence"):
        """
        初始化文件系统适配�?        
        Args:
            base_path: 数据存储基目录路�?        """
        self.base_path = Path(base_path)
        self.monitoring_dir = self.base_path / "monitoring"
        self.generation_dir = self.base_path / "generations"
        self._lock = Lock()
        # 确保必要目录存在
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """确保必要目录存在"""
        try:
            self.monitoring_dir.mkdir(parents=True, exist_ok=True)
            self.generation_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise PersistenceError(f"Failed to create directories: {e}", e) from e
    def save_monitoring_data(self, data: dict[str, Any]) -> str:
        """
        保存监控数据到文件系�?        
        Args:
            data: 监控数据字典
        Returns:
            str: 保存记录的文件路径标识符
        """
        try:
            # 生成唯一标识符和时间�?            record_id = str(uuid.uuid4())
            timestamp = datetime.utcnow()
            # 准备保存的数�?            save_data = {
                "id": record_id,
                "timestamp": timestamp.isoformat(),
                "data": self._prepare_for_json(data),
            }
            # 按日期组织文件路�?            date_str = timestamp.strftime("%Y-%m-%d")
            file_path = self.monitoring_dir / f"{date_str}_monitoring.jsonl"
            # 线程安全地写入数�?            with self._lock:
                with open(file_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(save_data, ensure_ascii=False) + "\n")
            return f"monitoring/{date_str}_monitoring.jsonl#{record_id}"
        except Exception as e:
            raise PersistenceError(f"Failed to save monitoring data: {e}", e) from e

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """
        保存代际进化结果到文件系�?        
        Args:
            generation_data: 代际数据字典
        Returns:
            str: 保存记录的文件路径标识符
        """
        try:
            # 生成唯一标识符和时间�?            record_id = str(uuid.uuid4())
            timestamp = datetime.utcnow()
            # 准备保存的数�?            save_data = {
                "id": record_id,
                "timestamp": timestamp.isoformat(),
                "generation_data": self._prepare_for_json(generation_data),
            }
            # 获取运行ID用于文件组织
            run_id = generation_data.get("run_id", "unknown")
            file_path = self.generation_dir / f"run_{run_id}_generations.jsonl"
            # 线程安全地写入数�?            with self._lock:
                with open(file_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(save_data, ensure_ascii=False) + "\n")
            return f"generations/run_{run_id}_generations.jsonl#{record_id}"
        except Exception as e:
            raise PersistenceError(f"Failed to save generation results: {e}", e) from e

    def get_monitoring_history(
        self, start_time: str | None = None, end_time: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """
        获取监控历史数据
        
        Args:
            start_time: 开始时�?(ISO 格式)
            end_time: 结束时间 (ISO 格式)
            limit: 返回记录数量限制
        Returns:
            List[Dict]: 监控数据列表
        """
        try:
            results = []
            # 解析时间过滤条件
            start_dt = datetime.fromisoformat(start_time) if start_time else None
            end_dt = datetime.fromisoformat(end_time) if end_time else None
            # 遍历监控文件
            for file_path in self.monitoring_dir.glob("*_monitoring.jsonl"):
                if not file_path.is_file():
                    continue
                try:
                    with open(file_path, encoding="utf-8") as f:
                        for line in f:
                            if not line.strip():
                                continue
                            record = json.loads(line)
                            record_time = datetime.fromisoformat(record["timestamp"])
                            # 应用时间过滤
                            if start_dt and record_time < start_dt:
                                continue
                            if end_dt and record_time > end_dt:
                                continue
                            results.append(record)
                            # 应用数量限制
                            if limit and len(results) >= limit:
                                break
                except (json.JSONDecodeError, KeyError):
                    # 跳过损坏记录,继续处理
                    continue
                if limit and len(results) >= limit:
                    break
            # 按时间排�?            results.sort(key=lambda x: x["timestamp"])
            return results[:limit] if limit else results
        except Exception as e:
            raise PersistenceError(f"Failed to get monitoring history: {e}", e) from e

    def get_generation_results(
        self, run_id: str | None = None, generation_id: str | None = None
    ) -> list[dict[str, Any]]:
        """
        获取代际进化结果
        
        Args:
            run_id: 运行标识�?            generation_id: 代际标识�?        Returns:
            List[Dict]: 代际结果列表
        """
        try:
            results = []
            if run_id:
                # 获取指定运行的所有代际结�?                file_path = self.generation_dir / f"run_{run_id}_generations.jsonl"
                if file_path.exists():
                    results.extend(self._read_generation_file(file_path))
            else:
                # 获取所有运行的代际结果
                for file_path in self.generation_dir.glob("run_*_generations.jsonl"):
                    if file_path.is_file():
                        results.extend(self._read_generation_file(file_path))
            # 如果指定了generation_id则进行过�?            if generation_id:
                results = [r for r in results if r.get("id") == generation_id]
            return results
        except Exception as e:
            raise PersistenceError(f"Failed to get generation results: {e}", e) from e

    def _read_generation_file(self, file_path: Path) -> list[dict[str, Any]]:
        """读取代际结果文件"""
        results = []
        try:
            with open(file_path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        results.append(json.loads(line))
        except (json.JSONDecodeError, OSError) as e:
            raise PersistenceError(f"Failed to read generation file {file_path}: {e}", e) from e
        return results

    def _prepare_for_json(self, data: Any) -> Any:
        """准备数据以进行JSON序列�?""
        if isinstance(data, dict):
            return {k: self._prepare_for_json(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._prepare_for_json(item) for item in data]
        elif isinstance(data, (str, int, float, bool)) or data is None:
            return data
        else:
            # 对于其他类型,转换为字符串表示
            return str(data)

    def close(self) -> None:
        """关闭文件系统连接"""
        # 文件系统适配器不需要特殊清�?        pass
