#!/usr/bin/env python3
"""
统一数据访问服务 (UnifiedDataAccessService)

实现方案B深度重构整合的核心组件, 融合Catalog和MetaManager功能,
提供统一的数据访问接口和管理能力.

主要功能:
1. 统一数据查询接口
2. 集成数据管理功能
3. 统一缓存策略
4. 向后兼容支持

Author: AI Assistant
Date: 2024-12-19
"""

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any

from core.audit import AuditLogger
from core.utils.date_utils import DateUtils
from infra.persistence.cache_strategy_manager import cache_strategy_manager
from infra.persistence.catalog_service import CatalogEntry
from trad_data.metadata.manager_factory import MetaManagerFactory


@dataclass
class UnifiedDataEntry:
    """统一数据条目模型"""

    # 基础信息
    symbol: str
    data_type: str
    file_path: str

    # 时间信息
    date_start: str | None = None
    date_end: str | None = None
    last_modified: datetime | None = None

    # 文件信息
    file_size: int = 0
    records_count: int | None = None
    fingerprint: str = ""

    # 质量信息
    quality_score: float = 0.0
    quality_issues: list[str] = field(default_factory=list)
    is_mock_data: bool = False

    # 元数据信息
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_catalog_entry(self) -> CatalogEntry:
        """转换为CatalogEntry格式(兼容性)"""
        return CatalogEntry(
            symbol=self.symbol,
            data_type=self.data_type,
            file_path=self.file_path,
            date_start=self.date_start,
            date_end=self.date_end,
            mtime=(self.last_modified or datetime.now()).timestamp(),
            file_size=self.file_size,
            fingerprint=self.fingerprint,
            records=self.records_count,
        )


@dataclass
class DataCoverageInfo:
    """数据覆盖信息"""

    data_type: str
    total_symbols: int
    total_files: int
    total_size: int
    date_range_start: str | None
    date_range_end: str | None
    symbol_coverage: dict[str, dict[str, Any]]
    quality_summary: dict[str, Any]
    last_updated: datetime


@dataclass
class SymbolDataStatus:
    """单个标的数据状态"""

    symbol: str
    data_type: str
    has_data: bool
    file_count: int
    date_range_start: str | None
    date_range_end: str | None
    total_size: int
    quality_score: float
    last_updated: datetime
    gaps: list[dict[str, str]] = field(default_factory=list)


@dataclass
class DataGap:
    """数据缺口信息"""

    symbol: str
    data_type: str
    gap_start: str
    gap_end: str
    gap_days: int
    priority: str  # 'high', 'medium', 'low'


@dataclass
class RefreshResult:
    """刷新结果"""

    success: bool
    data_types_refreshed: list[str]
    total_entries_processed: int
    new_entries_found: int
    updated_entries: int
    removed_entries: int
    errors: list[str]
    duration_seconds: float
    timestamp: datetime


@dataclass
class ValidationResult:
    """数据验证结果"""

    data_type: str
    total_files: int
    valid_files: int
    invalid_files: int
    issues: list[dict[str, Any]]
    overall_score: float
    timestamp: datetime


@dataclass
class CacheStats:
    """缓存统计信息"""

    memory_entries: int
    disk_entries: int
    total_memory_size: int
    total_disk_size: int
    hit_rate: float
    miss_rate: float
    last_cleanup: datetime


class UnifiedCacheManager:
    """统一缓存管理器"""

    def __init__(self, cache_dir: str = "cache/unified", ttl_seconds: int = 3600):
        self.memory_cache: dict[str, dict[str, Any]] = {}
        self.disk_cache_dir = Path(cache_dir)
        self.disk_cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl = ttl_seconds
        self.lock = Lock()
        self.hit_count = 0
        self.miss_count = 0

        self.logger = logging.getLogger(self.__class__.__name__)

    def get_cached_data(self, cache_key: str) -> Any | None:
        """获取缓存数据"""
        with self.lock:
            # 1. 检查内存缓存
            if cache_key in self.memory_cache:
                entry = self.memory_cache[cache_key]
                if not self._is_expired(entry):
                    self.hit_count += 1
                    return entry["data"]
                else:
                    # 过期, 删除内存缓存
                    del self.memory_cache[cache_key]

            # 2. 检查磁盘缓存
            disk_data = self._load_from_disk(cache_key)
            if disk_data and not self._is_expired(disk_data):
                # 加载到内存缓存
                self.memory_cache[cache_key] = disk_data
                self.hit_count += 1
                return disk_data["data"]

            self.miss_count += 1
            return None

    def set_cached_data(self, cache_key: str, data: Any) -> None:
        """设置缓存数据"""
        entry = {"data": data, "timestamp": datetime.now(), "ttl": self.cache_ttl}

        with self.lock:
            # 内存缓存
            self.memory_cache[cache_key] = entry

            # 磁盘缓存(异步保存)
            try:
                self._save_to_disk(cache_key, entry)
            except Exception as e:
                self.logger.warning(f"保存磁盘缓存失败 {cache_key}: {e}")

    def clear_cache(self, pattern: str = None) -> None:
        """清理缓存"""
        with self.lock:
            if pattern:
                # 清理匹配模式的缓存
                keys_to_remove = [k for k in self.memory_cache.keys() if pattern in k]
                for key in keys_to_remove:
                    del self.memory_cache[key]
                    self._remove_from_disk(key)
            else:
                # 清理所有缓存
                self.memory_cache.clear()
                for cache_file in self.disk_cache_dir.glob("*.json"):
                    cache_file.unlink(missing_ok=True)

    def get_stats(self) -> CacheStats:
        """获取缓存统计"""
        with self.lock:
            memory_size = sum(len(str(entry["data"])) for entry in self.memory_cache.values())
            disk_size = sum(f.stat().st_size for f in self.disk_cache_dir.glob("*.json"))

            total_requests = self.hit_count + self.miss_count
            hit_rate = self.hit_count / total_requests if total_requests > 0 else 0.0

            return CacheStats(
                memory_entries=len(self.memory_cache),
                disk_entries=len(list(self.disk_cache_dir.glob("*.json"))),
                total_memory_size=memory_size,
                total_disk_size=disk_size,
                hit_rate=hit_rate,
                miss_rate=1.0 - hit_rate,
                last_cleanup=datetime.now(),
            )

    def _is_expired(self, entry: dict[str, Any]) -> bool:
        """检查缓存是否过期"""
        if "timestamp" not in entry or "ttl" not in entry:
            return True

        age = (datetime.now() - entry["timestamp"]).total_seconds()
        return age > entry["ttl"]

    def _load_from_disk(self, cache_key: str) -> dict[str, Any] | None:
        """从磁盘加载缓存"""
        cache_file = self.disk_cache_dir / f"{self._safe_filename(cache_key)}.json"
        if not cache_file.exists():
            return None

        try:
            with open(cache_file, encoding="utf-8") as f:
                data = json.load(f)
                # 恢复datetime对象
                return self._deserialize_from_json(data)
        except Exception as e:
            self.logger.warning(f"加载磁盘缓存失败 {cache_file}: {e}")
            return None

    def _save_to_disk(self, cache_key: str, entry: dict[str, Any]) -> None:
        """保存到磁盘缓存"""
        cache_file = self.disk_cache_dir / f"{self._safe_filename(cache_key)}.json"

        # 序列化数据
        serializable_entry = self._serialize_for_json(entry)

        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(serializable_entry, f, ensure_ascii=False, indent=2)

    def _remove_from_disk(self, cache_key: str) -> None:
        """从磁盘删除缓存"""
        cache_file = self.disk_cache_dir / f"{self._safe_filename(cache_key)}.json"
        cache_file.unlink(missing_ok=True)

    def _safe_filename(self, cache_key: str) -> str:
        """生成安全的文件名"""
        # 使用SHA256哈希生成安全的文件名
        return hashlib.sha256(cache_key.encode("utf-8")).hexdigest()

    def _serialize_for_json(self, obj: Any) -> Any:
        """将对象序列化为JSON兼容格式"""
        if isinstance(obj, datetime):
            return {"__datetime__": obj.isoformat()}
        elif hasattr(obj, "__dataclass_fields__"):  # dataclass对象
            result = {"__dataclass__": obj.__class__.__name__}
            for field_name, field_value in obj.__dict__.items():
                result[field_name] = self._serialize_for_json(field_value)
            return result
        elif isinstance(obj, dict):
            return {key: self._serialize_for_json(value) for key, value in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._serialize_for_json(item) for item in obj]
        else:
            return obj

    def _deserialize_from_json(self, obj: Any) -> Any:
        """从JSON格式反序列化对象"""
        if isinstance(obj, dict):
            if "__datetime__" in obj:
                return datetime.fromisoformat(obj["__datetime__"])
            elif "__dataclass__" in obj:
                # 重建dataclass对象
                class_name = obj["__dataclass__"]
                if class_name == "SymbolDataStatus":
                    # 移除特殊标记字段
                    data = {
                        k: self._deserialize_from_json(v)
                        for k, v in obj.items()
                        if k != "__dataclass__"
                    }
                    return SymbolDataStatus(**data)
                else:
                    # 对于其他dataclass, 返回字典形式
                    return {
                        k: self._deserialize_from_json(v)
                        for k, v in obj.items()
                        if k != "__dataclass__"
                    }
            else:
                return {key: self._deserialize_from_json(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [self._deserialize_from_json(item) for item in obj]
        else:
            return obj


class UnifiedDataAccessService:
    """统一数据访问服务

    融合Catalog和MetaManager功能, 提供统一的数据访问接口.
    """

    def __init__(self, config: dict[str, Any] = None):
        self.config = config or {}
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 使用统一缓存策略管理器
        self.cache_manager = cache_strategy_manager.get_cache_manager("data_access")

        # 元数据管理工厂
        self.meta_manager_factory = MetaManagerFactory()

        # 内部状态
        self._unified_index: dict[str, list[UnifiedDataEntry]] = {}
        self._last_refresh: dict[str, datetime] = {}
        self._refresh_lock = Lock()

        # 数据类型注册表
        self._registered_data_types: dict[str, dict[str, Any]] = {}

        self.logger.info("统一数据访问服务初始化完成")

    # ==================== 数据类型管理接口 ====================

    def register_data_type(self, data_type: str, config: dict[str, Any]) -> None:
        """注册数据类型

        Args:
            data_type: 数据类型名称
            config: 数据类型配置, 包含data_directory、file_pattern等
        """
        try:
            self._registered_data_types[data_type] = config

            # 审计日志
            self.audit_logger.log(
                stage="unified_data_access",
                event="register_data_type",
                data={"data_type": data_type, "config": config},
            )

            self.logger.info(f"数据类型 {data_type} 注册成功")

        except Exception as e:
            self.logger.error(f"注册数据类型 {data_type} 失败: {e}")
            raise

    def get_registered_data_types(self) -> list[str]:
        """获取已注册的数据类型列表"""
        return list(self._registered_data_types.keys())

    def get_data_type_config(self, data_type: str) -> dict[str, Any]:
        """获取数据类型配置

        Args:
            data_type: 数据类型名称

        Returns:
            Dict[str, Any]: 数据类型配置

        Raises:
            ValueError: 如果数据类型未注册
        """
        if data_type not in self._registered_data_types:
            raise ValueError(f"数据类型 {data_type} 未注册")
        return self._registered_data_types[data_type]

    def refresh_all_data(self, force: bool = False) -> RefreshResult:
        """刷新所有数据类型的索引

        Args:
            force: 是否强制刷新

        Returns:
            RefreshResult: 刷新结果
        """
        return self.refresh_data_index(data_type=None, force=force)

    def get_supported_data_types(self) -> list[str]:
        """获取支持的数据类型列表

        Returns:
            List[str]: 支持的数据类型列表
        """
        return self.get_registered_data_types()

    def get_entries_by_symbol(self, symbol: str) -> list["CatalogEntry"]:
        """根据symbol获取条目

        Args:
            symbol: 标的代码

        Returns:
            匹配的条目列表
        """
        # 从所有数据类型中查找匹配的条目
        catalog_entries = []

        for data_type in self.get_registered_data_types():
            # 确保数据索引是最新的
            self._ensure_fresh_index(data_type)

            # 从统一索引获取该数据类型的条目
            unified_entries = self._unified_index.get(data_type, [])

            # 筛选匹配的symbol
            matching_entries = [entry for entry in unified_entries if entry.symbol == symbol]

            # 转换为CatalogEntry格式
            catalog_entries.extend([entry.to_catalog_entry() for entry in matching_entries])

        return catalog_entries

    def get_entries_by_data_type(self, data_type: str) -> list["CatalogEntry"]:
        """根据数据类型获取条目

        Args:
            data_type: 数据类型

        Returns:
            匹配的条目列表
        """
        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        # 从统一索引获取条目
        unified_entries = self._unified_index.get(data_type, [])

        # 转换为CatalogEntry格式
        catalog_entries = [entry.to_catalog_entry() for entry in unified_entries]

        return catalog_entries

    def get_symbols_by_data_type(self, data_type: str) -> set[str]:
        """根据数据类型获取所有symbol

        Args:
            data_type: 数据类型

        Returns:
            symbol集合
        """
        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        # 从统一索引获取条目
        unified_entries = self._unified_index.get(data_type, [])

        # 提取所有symbol
        return {entry.symbol for entry in unified_entries}

    # ==================== 数据查询接口 ====================

    def get_data_coverage(self, data_type: str, symbols: list[str] = None) -> DataCoverageInfo:
        """获取数据覆盖信息

        Args:
            data_type: 数据类型
            symbols: 可选的标的列表, 如果提供则只返回这些标的的覆盖信息

        Returns:
            DataCoverageInfo: 数据覆盖信息
        """
        cache_key = f"coverage_{data_type}_{hash(tuple(symbols or []))}"
        cached_result = self.cache_manager.get_cached_data(cache_key)
        if cached_result:
            return cached_result

        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        entries = self._unified_index.get(data_type, [])
        if symbols:
            entries = [e for e in entries if e.symbol in symbols]

        # 构建覆盖信息
        coverage_info = self._build_coverage_info(data_type, entries)

        # 缓存结果
        self.cache_manager.set_cached_data(cache_key, coverage_info)

        # 审计日志
        self.audit_logger.log(
            stage="unified_data_access",
            event="get_data_coverage",
            data={
                "data_type": data_type,
                "symbols_count": len(symbols) if symbols else "all",
                "total_entries": len(entries),
                "coverage_symbols": coverage_info.total_symbols,
            },
        )

        return coverage_info

    def get_symbol_data_status(self, symbol: str, data_type: str) -> SymbolDataStatus:
        """获取单个标的的数据状态

        Args:
            symbol: 标的代码
            data_type: 数据类型

        Returns:
            SymbolDataStatus: 标的数据状态
        """
        cache_key = f"symbol_status_{symbol}_{data_type}"
        cached_result = self.cache_manager.get_cached_data(cache_key)
        if cached_result:
            return cached_result

        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        entries = [e for e in self._unified_index.get(data_type, []) if e.symbol == symbol]

        if not entries:
            status = SymbolDataStatus(
                symbol=symbol,
                data_type=data_type,
                has_data=False,
                file_count=0,
                date_range_start=None,
                date_range_end=None,
                total_size=0,
                quality_score=0.0,
                last_updated=datetime.now(),
            )
        else:
            # 计算状态信息
            total_size = sum(e.file_size for e in entries)
            avg_quality = sum(e.quality_score for e in entries) / len(entries)

            # 提取日期范围
            dates = []
            for entry in entries:
                if entry.date_start:
                    dates.append(entry.date_start)
                if entry.date_end:
                    dates.append(entry.date_end)

            date_start = min(dates) if dates else None
            date_end = max(dates) if dates else None

            # 检测数据缺口
            gaps = self._detect_data_gaps(entries)

            status = SymbolDataStatus(
                symbol=symbol,
                data_type=data_type,
                has_data=True,
                file_count=len(entries),
                date_range_start=date_start,
                date_range_end=date_end,
                total_size=total_size,
                quality_score=avg_quality,
                last_updated=datetime.now(),
                gaps=gaps,
            )

        # 缓存结果
        self.cache_manager.set_cached_data(cache_key, status)

        return status

    def get_data_gaps(self, data_type: str, date_range: tuple = None) -> list[DataGap]:
        """获取数据缺口列表

        Args:
            data_type: 数据类型
            date_range: 可选的日期范围 (start_date, end_date)

        Returns:
            List[DataGap]: 数据缺口列表
        """
        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        entries = self._unified_index.get(data_type, [])
        gaps = []

        # 按标的分组
        symbol_entries = {}
        for entry in entries:
            if entry.symbol not in symbol_entries:
                symbol_entries[entry.symbol] = []
            symbol_entries[entry.symbol].append(entry)

        # 检测每个标的的缺口
        for symbol, symbol_entries_list in symbol_entries.items():
            symbol_gaps = self._detect_symbol_gaps(
                symbol, data_type, symbol_entries_list, date_range
            )
            gaps.extend(symbol_gaps)

        # 按优先级排序
        gaps.sort(key=lambda g: (g.priority, g.gap_days), reverse=True)

        return gaps

    # ==================== 数据管理接口 ====================

    def refresh_data_index(self, data_type: str = None, force: bool = False) -> RefreshResult:
        """刷新数据索引

        Args:
            data_type: 可选的数据类型, 如果不提供则刷新所有类型
            force: 是否强制刷新

        Returns:
            RefreshResult: 刷新结果
        """
        start_time = datetime.now()

        with self._refresh_lock:
            try:
                if data_type:
                    data_types = [data_type]
                else:
                    # 获取所有已注册的数据类型
                    data_types = list(self._registered_data_types.keys())

                total_processed = 0
                new_found = 0
                updated = 0
                removed = 0
                errors = []

                for dt in data_types:
                    try:
                        result = self._refresh_single_data_type(dt, force)
                        total_processed += result["processed"]
                        new_found += result["new"]
                        updated += result["updated"]
                        removed += result["removed"]
                        errors.extend(result["errors"])

                    except Exception as e:
                        error_msg = f"刷新数据类型 {dt} 失败: {str(e)}"
                        self.logger.error(error_msg)
                        errors.append(error_msg)

                # 清理相关缓存
                if data_type:
                    self.cache_manager.clear_cache(data_type)
                else:
                    self.cache_manager.clear_cache()

                duration = (datetime.now() - start_time).total_seconds()

                result = RefreshResult(
                    success=len(errors) == 0,
                    data_types_refreshed=data_types,
                    total_entries_processed=total_processed,
                    new_entries_found=new_found,
                    updated_entries=updated,
                    removed_entries=removed,
                    errors=errors,
                    duration_seconds=duration,
                    timestamp=datetime.now(),
                )

                # 审计日志
                self.audit_logger.log(
                    stage="unified_data_access",
                    event="refresh_data_index",
                    data={
                        "data_types": data_types,
                        "force": force,
                        "result": {
                            "success": result.success,
                            "total_processed": result.total_entries_processed,
                            "new_found": result.new_entries_found,
                            "updated": result.updated_entries,
                            "removed": result.removed_entries,
                            "duration_seconds": result.duration_seconds,
                        },
                    },
                )

                return result

            except Exception as e:
                error_msg = f"刷新数据索引失败: {str(e)}"
                self.logger.error(error_msg)

                return RefreshResult(
                    success=False,
                    data_types_refreshed=[],
                    total_entries_processed=0,
                    new_entries_found=0,
                    updated_entries=0,
                    removed_entries=0,
                    errors=[error_msg],
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    timestamp=datetime.now(),
                )

    def update_after_download(self, symbol: str, data_type: str, file_path: str) -> None:
        """数据下载后更新索引

        Args:
            symbol: 标的代码
            data_type: 数据类型
            file_path: 文件路径
        """
        try:
            # 处理新文件
            entry = self._process_single_file(Path(file_path), data_type)
            if entry:
                # 更新索引
                if data_type not in self._unified_index:
                    self._unified_index[data_type] = []

                # 移除旧条目(如果存在)
                self._unified_index[data_type] = [
                    e
                    for e in self._unified_index[data_type]
                    if not (e.symbol == symbol and e.file_path == file_path)
                ]

                # 添加新条目
                self._unified_index[data_type].append(entry)

                # 清理相关缓存
                self.cache_manager.clear_cache(f"{data_type}_{symbol}")

                # 审计日志
                self.audit_logger.log(
                    stage="unified_data_access",
                    event="update_after_download",
                    data={
                        "symbol": symbol,
                        "data_type": data_type,
                        "file_path": file_path,
                        "file_size": entry.file_size,
                        "quality_score": entry.quality_score,
                    },
                )

                self.logger.info(f"已更新数据索引: {symbol} - {data_type}")

        except Exception as e:
            error_msg = f"更新数据索引失败 {symbol}-{data_type}: {str(e)}"
            self.logger.error(error_msg)
            raise

    def validate_data_integrity(self, data_type: str) -> ValidationResult:
        """验证数据完整性

        Args:
            data_type: 数据类型

        Returns:
            ValidationResult: 验证结果
        """
        # 确保数据索引是最新的
        self._ensure_fresh_index(data_type)

        entries = self._unified_index.get(data_type, [])

        valid_files = 0
        invalid_files = 0
        issues = []

        for entry in entries:
            file_path = Path(entry.file_path)

            # 检查文件是否存在
            if not file_path.exists():
                invalid_files += 1
                issues.append(
                    {
                        "type": "file_not_found",
                        "symbol": entry.symbol,
                        "file_path": entry.file_path,
                        "severity": "high",
                    }
                )
                continue

            # 检查文件大小
            actual_size = file_path.stat().st_size
            if actual_size != entry.file_size:
                invalid_files += 1
                issues.append(
                    {
                        "type": "size_mismatch",
                        "symbol": entry.symbol,
                        "file_path": entry.file_path,
                        "expected_size": entry.file_size,
                        "actual_size": actual_size,
                        "severity": "medium",
                    }
                )
                continue

            # 检查质量问题
            if entry.quality_issues:
                issues.append(
                    {
                        "type": "quality_issues",
                        "symbol": entry.symbol,
                        "file_path": entry.file_path,
                        "issues": entry.quality_issues,
                        "severity": "low" if entry.quality_score > 0.7 else "medium",
                    }
                )

            valid_files += 1

        total_files = len(entries)
        overall_score = valid_files / total_files if total_files > 0 else 1.0

        result = ValidationResult(
            data_type=data_type,
            total_files=total_files,
            valid_files=valid_files,
            invalid_files=invalid_files,
            issues=issues,
            overall_score=overall_score,
            timestamp=datetime.now(),
        )

        # 审计日志
        self.audit_logger.log(
            stage="unified_data_access",
            event="validate_data_integrity",
            data={
                "data_type": data_type,
                "total_files": total_files,
                "valid_files": valid_files,
                "invalid_files": invalid_files,
                "overall_score": overall_score,
                "issues_count": len(issues),
            },
        )

        return result

    # ==================== 缓存管理接口 ====================

    def clear_cache(self, data_type: str = None) -> None:
        """清理缓存

        Args:
            data_type: 可选的数据类型, 如果不提供则清理所有缓存
        """
        self.cache_manager.clear_cache(data_type)

        self.audit_logger.log(
            stage="unified_data_access", event="clear_cache", data={"data_type": data_type or "all"}
        )

        self.logger.info(f"已清理缓存: {data_type or '全部'}")

    def get_cache_stats(self) -> CacheStats:
        """获取缓存统计信息

        Returns:
            CacheStats: 缓存统计信息
        """
        return self.cache_manager.get_stats()

    # ==================== 内部辅助方法 ====================

    def _ensure_fresh_index(self, data_type: str) -> None:
        """确保数据索引是最新的"""
        last_refresh = self._last_refresh.get(data_type)
        refresh_interval = timedelta(minutes=self.config.get("refresh_interval_minutes", 30))

        if not last_refresh or datetime.now() - last_refresh > refresh_interval:
            self._refresh_single_data_type(data_type, force=False)

    def _refresh_single_data_type(self, data_type: str, force: bool) -> dict[str, Any]:
        """刷新单个数据类型的索引"""
        # 获取数据类型配置
        if data_type not in self._registered_data_types:
            raise ValueError(f"数据类型 {data_type} 未注册")

        config = self._registered_data_types[data_type]

        # 扫描数据文件
        data_directory = config.get("data_directory")
        files = list(Path(data_directory).rglob("*"))
        files = [f for f in files if f.is_file() and self._is_valid_data_file(f)]

        # 并行处理文件
        new_entries = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(self._process_single_file, file_path, data_type)
                for file_path in files
            ]

            for future in as_completed(futures):
                try:
                    entry = future.result()
                    if entry:
                        new_entries.append(entry)
                except Exception as e:
                    self.logger.warning(f"处理文件失败: {e}")

        # 更新索引
        old_entries = self._unified_index.get(data_type, [])
        self._unified_index[data_type] = new_entries
        self._last_refresh[data_type] = datetime.now()

        # 计算变更统计
        old_paths = {e.file_path for e in old_entries}
        new_paths = {e.file_path for e in new_entries}

        new_found = len(new_paths - old_paths)
        removed = len(old_paths - new_paths)
        updated = len(new_paths & old_paths)  # 简化: 假设相同路径的文件都是更新

        return {
            "processed": len(new_entries),
            "new": new_found,
            "updated": updated,
            "removed": removed,
            "errors": [],
        }

    def _process_single_file(self, file_path: Path, data_type: str) -> UnifiedDataEntry | None:
        """处理单个文件, 提取完整元数据"""
        try:
            # 获取数据类型配置
            if data_type not in self._registered_data_types:
                return None

            # 基础文件信息
            stat = file_path.stat()

            # 提取symbol(使用MetaManager的逻辑)
            symbol = self._extract_symbol_from_path(file_path, data_type)
            if not symbol:
                return None

            # 提取日期范围
            date_range = self._extract_date_range_from_file(file_path, data_type)

            # 计算文件指纹
            fingerprint = self._calculate_file_fingerprint(file_path)

            # 质量评估
            quality_info = self._assess_file_quality(file_path, data_type)

            # 提取记录数
            records_count = self._count_file_records(file_path, data_type)

            return UnifiedDataEntry(
                symbol=symbol,
                data_type=data_type,
                file_path=str(file_path),
                date_start=date_range[0] if date_range else None,
                date_end=date_range[1] if date_range else None,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                file_size=stat.st_size,
                records_count=records_count,
                fingerprint=fingerprint,
                quality_score=quality_info["score"],
                quality_issues=quality_info["issues"],
                is_mock_data=quality_info["is_mock"],
                metadata=self._extract_file_metadata(file_path, data_type),
            )

        except Exception as e:
            self.logger.warning(f"处理文件失败 {file_path}: {e}")
            return None

    def _build_coverage_info(
        self, data_type: str, entries: list[UnifiedDataEntry]
    ) -> DataCoverageInfo:
        """构建数据覆盖信息"""
        if not entries:
            return DataCoverageInfo(
                data_type=data_type,
                total_symbols=0,
                total_files=0,
                total_size=0,
                date_range_start=None,
                date_range_end=None,
                symbol_coverage={},
                quality_summary={},
                last_updated=datetime.now(),
            )

        # 按标的分组
        symbol_groups = {}
        for entry in entries:
            if entry.symbol not in symbol_groups:
                symbol_groups[entry.symbol] = []
            symbol_groups[entry.symbol].append(entry)

        # 构建symbol覆盖信息
        symbol_coverage = {}
        all_dates = []
        total_size = 0
        quality_scores = []

        for symbol, symbol_entries in symbol_groups.items():
            symbol_size = sum(e.file_size for e in symbol_entries)
            symbol_quality = sum(e.quality_score for e in symbol_entries) / len(symbol_entries)

            # 收集日期
            symbol_dates = []
            for entry in symbol_entries:
                if entry.date_start:
                    symbol_dates.append(entry.date_start)
                    all_dates.append(entry.date_start)
                if entry.date_end:
                    symbol_dates.append(entry.date_end)
                    all_dates.append(entry.date_end)

            symbol_coverage[symbol] = {
                "file_count": len(symbol_entries),
                "total_size": symbol_size,
                "date_range_start": min(symbol_dates) if symbol_dates else None,
                "date_range_end": max(symbol_dates) if symbol_dates else None,
                "quality_score": symbol_quality,
                "has_issues": any(e.quality_issues for e in symbol_entries),
            }

            total_size += symbol_size
            quality_scores.append(symbol_quality)

        # 质量摘要
        avg_quality = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0
        quality_summary = {
            "average_score": avg_quality,
            "high_quality_symbols": len([s for s in quality_scores if s >= 0.8]),
            "medium_quality_symbols": len([s for s in quality_scores if 0.5 <= s < 0.8]),
            "low_quality_symbols": len([s for s in quality_scores if s < 0.5]),
        }

        return DataCoverageInfo(
            data_type=data_type,
            total_symbols=len(symbol_groups),
            total_files=len(entries),
            total_size=total_size,
            date_range_start=min(all_dates) if all_dates else None,
            date_range_end=max(all_dates) if all_dates else None,
            symbol_coverage=symbol_coverage,
            quality_summary=quality_summary,
            last_updated=datetime.now(),
        )

    def _detect_data_gaps(self, entries: list[UnifiedDataEntry]) -> list[dict[str, str]]:
        """检测数据缺口(简化实现)"""
        # 这里是简化实现, 实际应该根据数据类型的特点来检测缺口
        gaps = []

        # 按日期排序
        dated_entries = [e for e in entries if e.date_start and e.date_end]
        if len(dated_entries) < 2:
            return gaps

        dated_entries.sort(key=lambda x: x.date_start)

        # 检测连续性
        for i in range(len(dated_entries) - 1):
            current_end = dated_entries[i].date_end
            next_start = dated_entries[i + 1].date_start

            if current_end and next_start:
                # 简单的日期比较(实际应该考虑工作日等)
                if current_end < next_start:
                    gaps.append(
                        {"gap_start": current_end, "gap_end": next_start, "type": "date_gap"}
                    )

        return gaps

    def _detect_symbol_gaps(
        self, symbol: str, data_type: str, entries: list[UnifiedDataEntry], date_range: tuple = None
    ) -> list[DataGap]:
        """检测单个标的的数据缺口"""
        gaps = []

        # 简化实现: 基于日期连续性检测
        dated_entries = [e for e in entries if e.date_start and e.date_end]
        if len(dated_entries) < 2:
            return gaps

        dated_entries.sort(key=lambda x: x.date_start)

        for i in range(len(dated_entries) - 1):
            current_end = dated_entries[i].date_end
            next_start = dated_entries[i + 1].date_start

            if current_end and next_start and current_end < next_start:
                # 计算缺口天数(简化)
                gap_days = DateUtils.calculate_business_days(current_end, next_start)

                if gap_days > 1:  # 超过1天的缺口
                    priority = "high" if gap_days > 30 else "medium" if gap_days > 7 else "low"

                    gaps.append(
                        DataGap(
                            symbol=symbol,
                            data_type=data_type,
                            gap_start=current_end,
                            gap_end=next_start,
                            gap_days=gap_days,
                            priority=priority,
                        )
                    )

        return gaps

    def _is_valid_data_file(self, file_path: Path) -> bool:
        """检查文件是否为有效的数据文件

        Args:
            file_path: 文件路径

        Returns:
            bool: 是否为有效数据文件
        """
        filename = file_path.name.lower()

        # 排除的文件类型
        excluded_patterns = [
            "metadata.json",
            ".bak",
            ".tmp",
            ".temp",
            ".log",
            ".lock",
            "thumbs.db",
            ".ds_store",
        ]

        # 检查是否匹配排除模式
        for pattern in excluded_patterns:
            if pattern in filename:
                return False

        # 只接受常见的数据文件扩展名
        valid_extensions = {".csv", ".parquet", ".json", ".xlsx", ".xls"}
        if file_path.suffix.lower() not in valid_extensions:
            return False

        return True

    def _extract_symbol_from_path(self, file_path: Path, data_type: str) -> str | None:
        """从文件路径提取标的代码"""
        try:
            # 通用提取逻辑: 从文件名提取
            filename = file_path.stem
            # 假设文件名格式为 symbol_xxx 或 symbol.xxx
            parts = filename.replace(".", "_").split("_")
            return parts[0] if parts else None
        except Exception:
            return None

    def _extract_date_range_from_file(self, file_path: Path, data_type: str) -> tuple | None:
        """从文件提取日期范围"""
        try:
            # 通用日期提取逻辑: 从文件内容或文件名提取
            # 简化实现: 返回None, 让后续处理逻辑处理
            return None
        except Exception:
            return None

    def _calculate_file_fingerprint(self, file_path: Path) -> str:
        """计算文件指纹"""
        try:
            stat = file_path.stat()
            content = f"{file_path.name}_{stat.st_size}_{stat.st_mtime}"
            return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        except Exception:
            return ""

    def _assess_file_quality(self, file_path: Path, data_type: str) -> dict[str, Any]:
        """评估文件质量"""
        try:
            # 基础质量检查
            issues = []
            score = 1.0

            # 检查文件大小
            size = file_path.stat().st_size
            if size == 0:
                issues.append("文件为空")
                score -= 0.5
            elif size < 100:  # 小于100字节可能有问题
                issues.append("文件过小")
                score -= 0.2

            # 检查文件扩展名
            if file_path.suffix.lower() not in [".csv", ".json", ".parquet", ".xlsx"]:
                issues.append(f"未知文件格式: {file_path.suffix}")
                score -= 0.1

            # 检查是否为模拟数据
            is_mock = "mock" in file_path.name.lower() or "test" in file_path.name.lower()
            if is_mock:
                issues.append("疑似模拟数据")
                score -= 0.3

            return {"score": max(0.0, score), "issues": issues, "is_mock": is_mock}

        except Exception as e:
            return {"score": 0.0, "issues": [f"质量评估失败: {str(e)}"], "is_mock": False}

    def _count_file_records(self, file_path: Path, data_type: str) -> int | None:
        """统计文件记录数"""
        try:
            if file_path.suffix.lower() == ".csv":
                with open(file_path, encoding="utf-8") as f:
                    return sum(1 for line in f) - 1  # 减去标题行
            # 其他格式的记录数统计可以后续扩展
            return None
        except Exception:
            return None

    def _extract_file_metadata(self, file_path: Path, data_type: str) -> dict[str, Any]:
        """提取文件元数据"""
        try:
            stat = file_path.stat()
            return {
                "file_name": file_path.name,
                "file_extension": file_path.suffix,
                "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "data_type": data_type,
            }
        except Exception:
            return {}

    def update_entry_after_download(self, symbol: str, data_type: str, file_path: str) -> None:
        """下载后更新条目信息

        Args:
            symbol: 标的代码
            data_type: 数据类型
            file_path: 文件路径
        """
        try:
            # 检查文件是否存在
            path = Path(file_path)
            if not path.exists():
                self.logger.warning(f"文件不存在, 无法更新条目: {file_path}")
                return

            # 处理文件并创建新条目
            new_entry = self._process_file_for_update(path, data_type)
            if not new_entry:
                self.logger.warning(f"处理文件失败, 无法更新条目: {file_path}")
                return

            # 更新统一索引中的条目
            if data_type not in self._unified_index:
                self._unified_index[data_type] = []

            entries = self._unified_index[data_type]

            # 查找并替换现有条目
            for i, entry in enumerate(entries):
                if entry.symbol == new_entry.symbol and entry.data_type == data_type:
                    entries[i] = new_entry
                    break
            else:
                # 如果没找到, 添加新条目
                entries.append(new_entry)

            # 清除相关缓存
            self._clear_related_cache(data_type, symbol)

            # 审计日志
            self.audit_logger.log(
                stage="unified_data_access",
                event="update_entry_after_download",
                data={
                    "symbol": symbol,
                    "data_type": data_type,
                    "file_path": file_path,
                    "file_size": new_entry.file_size,
                },
            )

        except Exception as e:
            self.logger.error(f"更新条目失败 {symbol} {data_type} {file_path}: {e}")

    def _process_file_for_update(self, file_path: Path, data_type: str) -> UnifiedDataEntry | None:
        """处理文件用于更新条目

        Args:
            file_path: 文件路径
            data_type: 数据类型

        Returns:
            UnifiedDataEntry或None
        """
        try:
            stat = file_path.stat()

            # 从文件名提取symbol
            symbol = self._extract_symbol_from_filename_for_update(file_path.name, data_type)
            if not symbol:
                return None

            # 计算文件指纹
            fingerprint = self._calculate_file_fingerprint(file_path)

            # 创建统一数据条目
            entry = UnifiedDataEntry(
                symbol=symbol,
                data_type=data_type,
                file_path=str(file_path),
                file_size=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                fingerprint=fingerprint,
            )

            # 尝试提取日期范围和记录数
            try:
                date_info = self._extract_date_range(file_path)
                if date_info:
                    entry.date_start, entry.date_end, entry.records_count = date_info
            except Exception as e:
                self.logger.debug(f"提取日期信息失败 {file_path}: {e}")

            return entry

        except Exception as e:
            self.logger.warning(f"处理文件失败 {file_path}: {e}")
            return None

    def _extract_symbol_from_filename_for_update(self, filename: str, data_type: str) -> str | None:
        """从文件名提取symbol (用于更新操作)

        Args:
            filename: 文件名
            data_type: 数据类型

        Returns:
            symbol或None
        """
        # 移除.csv扩展名
        name = filename.replace(".csv", "")

        if data_type == "stock_daily":
            # 处理带下划线的文件名优先
            if "_" in name:
                symbol_part = name.split("_")[0]

                # 检查是否为 000001.SZ 格式
                if "." in symbol_part:
                    parts = symbol_part.split(".")
                    if (
                        len(parts) == 2
                        and parts[0].isdigit()
                        and len(parts[0]) == 6
                        and parts[1] in ["SH", "SZ"]
                    ):
                        return f"{parts[1]}{parts[0]}"

                # 检查是否为纯6位数字
                if symbol_part.isdigit() and len(symbol_part) == 6:
                    return symbol_part

                # 检查是否为SH/SZ前缀格式
                if (
                    symbol_part.startswith(("SH", "SZ"))
                    and len(symbol_part) == 8
                    and symbol_part[2:].isdigit()
                ):
                    return symbol_part

            # 处理不带下划线的格式
            elif "." in name:
                parts = name.split(".")
                if (
                    len(parts) == 2
                    and parts[0].isdigit()
                    and len(parts[0]) == 6
                    and parts[1] in ["SH", "SZ"]
                ):
                    return f"{parts[1]}{parts[0]}"

            # 处理纯数字格式
            elif name.isdigit() and len(name) == 6:
                return name

            # 处理SH/SZ前缀格式
            elif name.startswith(("SH", "SZ")) and len(name) == 8 and name[2:].isdigit():
                return name

        return None

    def _clear_related_cache(self, data_type: str, symbol: str) -> None:
        """清除相关缓存

        Args:
            data_type: 数据类型
            symbol: 标的代码
        """
        try:
            # 清除数据类型相关的缓存
            self.cache_manager.clear_cache(f"coverage_{data_type}_*")
            self.cache_manager.clear_cache(f"symbol_status_{symbol}_{data_type}")
            self.cache_manager.clear_cache(f"entries_{data_type}_*")
        except Exception as e:
            self.logger.debug(f"清除缓存失败: {e}")
