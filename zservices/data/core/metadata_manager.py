"""元数据管理器

统一管理10种数据类型的元数据，支持O(1)查询。

设计文档: docs/METADATA_DESIGN.md
"""

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
import json
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
import os
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from datetime import datetime
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from pathlib import Path

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.logging import get_logger

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from share.types.business.data_types import DataType

logger = get_logger(__name__)

JsonDict = dict[str, object]
MetadataEntry = JsonDict
MetadataPayload = JsonDict
MetadataIndex = dict[str, MetadataEntry]




def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


class MetadataManager:
    """元数据管理器

    功能:
    - O(1)时间复杂度的元数据查询
    - 支持4种存储模式（Symbol-based, Date-based, Global Versioned, Event-based）
    - 增量更新
    - 持久化与内存缓存
    """

    def __init__(self, metadata_root: str = "trad_data/unified/metadata") -> None:
        """初始化元数据管理器

        Args:
            metadata_root: 元数据根目录
        """
        self.metadata_root = Path(metadata_root)
        self.metadata_root.mkdir(parents=True, exist_ok=True)

        # 内存缓存: {data_type.value: metadata_dict}
        self._cache: dict[str, MetadataPayload] = {}
        self._cache_timestamps: dict[str, datetime] = {}

        logger.info(f"✅ MetadataManager initialized: {self.metadata_root}")

    # ========== 核心查询接口 ==========

    def get_metadata(self, data_type: DataType, key: str) -> MetadataEntry | None:
        """获取元数据（O(1)时间复杂度）

        Args:
            data_type: 数据类型
            key: 标的代码 或 日期 或 版本日期

        Returns:
            元数据字典 或 None
        """
        # ===== 临时调试日志 START =====
        logger.debug(f"🔍 [META-QUERY] 查询元数据: {data_type.value}/{key}")
        # ===== 临时调试日志 END =====

        # 1. 确保元数据已加载
        if data_type.value not in self._cache:
            logger.debug(f"🔍 [META-QUERY] 缓存未命中，加载元数据: {data_type.value}")
            self.load(data_type)

        # 2. 获取元数据
        metadata = self._cache.get(data_type.value, {})
        storage_mode = self._ensure_metadata_index_shape(data_type=data_type, metadata=metadata)

        logger.debug(f"🔍 [META-QUERY] storage_mode={storage_mode}, cache_size={len(metadata)}")

        # 3. 根据存储模式查询
        if storage_mode not in {
            "symbol_based",
            "date_based",
            "period_based",
            "global_versioned",
            "event_based",
        }:
            logger.warning(f"Unknown storage mode: {storage_mode}")
        result = self._metadata_index(metadata, storage_mode).get(key)

        # ===== 临时调试日志 START =====
        if result:
            logger.debug(f"✅ [META-QUERY] 找到元数据: start={result.get('start_date')}, end={result.get('end_date')}, records={result.get('record_count')}")
        else:
            logger.debug("⚠️ [META-QUERY] 未找到元数据（首次下载）")
        # ===== 临时调试日志 END =====

        return result

    def get_all_keys(self, data_type: DataType) -> list[str]:
        """获取某数据类型的所有key列表（symbols或dates）

        Args:
            data_type: 数据类型

        Returns:
            key列表
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache.get(data_type.value, {})
        storage_mode = self._ensure_metadata_index_shape(data_type=data_type, metadata=metadata)

        return list(self._metadata_index(metadata, storage_mode).keys())

    def get_statistics(self, data_type: DataType) -> JsonDict:
        """获取某数据类型的统计信息

        Args:
            data_type: 数据类型

        Returns:
            统计信息字典
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache.get(data_type.value, {})
        statistics = metadata.get("statistics", {})
        return _json_dict(statistics)

    def get_index_mapping(self, data_type: DataType) -> MetadataIndex:
        """返回当前数据类型的主索引映射只读视图。

        用途：
        - 让上层在大循环里先取一次索引，再做集合/映射判断；
        - 避免 1000+ 次重复调用 `get_metadata()`。

        返回：
        - symbol_based / event_based -> symbol_index
        - date_based / period_based -> date_index
        - global_versioned -> version_index
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache.get(data_type.value, {})
        storage_mode = self._ensure_metadata_index_shape(data_type=data_type, metadata=metadata)

        return self._metadata_index(metadata, storage_mode)

    # ========== 更新接口 ==========

    def update_metadata(self, data_type: DataType, key: str, **kwargs: object) -> None:
        """更新元数据（支持增量更新）

        Args:
            data_type: 数据类型
            key: 标的代码 或 日期 或 版本日期
            **kwargs: 要更新的字段
        """
        # ===== 临时调试日志 START =====
        logger.info(f"📊 [META-UPDATE] 更新元数据: {data_type.value}/{key}")
        logger.debug(f"📊 [META-UPDATE] 更新字段: {list(kwargs.keys())}")
        # ===== 临时调试日志 END =====

        # 1. 确保元数据已加载
        if data_type.value not in self._cache:
            self.load(data_type)

        # 2. 获取索引字段
        metadata = self._cache[data_type.value]
        storage_mode = self._ensure_metadata_index_shape(data_type=data_type, metadata=metadata)

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            index_key = "symbol_index"
        elif storage_mode in {"date_based", "period_based"}:
            index_key = "date_index"
        elif storage_mode == "global_versioned":
            index_key = "version_index"
        else:
            raise ValueError(f"Unknown storage mode: {storage_mode}")

        # 3. 更新或创建条目
        index = metadata.get(index_key)
        if not isinstance(index, dict):
            index = {}
            metadata[index_key] = index
        entry = index.get(key)
        if not isinstance(entry, dict):
            entry = {}
            index[key] = entry
            logger.debug(f"📊 [META-UPDATE] 创建新条目: {key}")

        # 4. 增量更新字段
        entry.update(kwargs)
        entry["last_updated"] = datetime.now().isoformat()

        # ===== 临时调试日志 START =====
        logger.info(f"✅ [META-UPDATE] 更新完成: records={kwargs.get('record_count', 0)}, size={kwargs.get('file_size_kb', 0)}KB")
        # ===== 临时调试日志 END =====

        # 5. 更新统计信息
        self._update_statistics(data_type)

        # 6. 更新顶层时间戳
        metadata["last_updated"] = datetime.now().isoformat()

    def delete_metadata(self, data_type: DataType, key: str) -> None:
        """删除元数据条目

        Args:
            data_type: 数据类型
            key: 标的代码 或 日期
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache[data_type.value]
        storage_mode = metadata.get("storage_mode")

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            index_key = "symbol_index"
        elif storage_mode in {"date_based", "period_based"}:
            index_key = "date_index"
        elif storage_mode == "global_versioned":
            index_key = "version_index"
        else:
            return

        index = metadata.get(index_key)
        if isinstance(index, dict) and key in index:
            del index[key]
            self._update_statistics(data_type)
            logger.info(f"✅ Deleted metadata: {data_type.value}/{key}")

    # ========== 持久化接口 ==========

    def save(self, data_type: DataType, *, raise_on_error: bool = False) -> None:
        """保存元数据到磁盘

        Args:
            data_type: 数据类型
            raise_on_error: 保存失败时丢弃未提交的缓存并报告错误
        """
        if data_type.value not in self._cache:
            return

        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"
        tmp_path = file_path.with_suffix(file_path.suffix + ".tmp")

        try:
            # Atomic write: write a temp file then replace.
            # This reduces "data written but metadata missing" inconsistencies on crashes.
            payload = json.dumps(self._cache[data_type.value], indent=2, ensure_ascii=False)
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    # Best-effort: some FS/drivers do not support fsync.
                    pass
            os.replace(tmp_path, file_path)
            logger.debug(f"✅ Saved metadata (atomic): {file_path}")
        except (OSError, TypeError, ValueError) as e:
            logger.error(f"❌ Failed to save metadata {file_path}: {e}")
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            if raise_on_error:
                self._cache.pop(data_type.value, None)
                self._cache_timestamps.pop(data_type.value, None)
                raise

    def load(self, data_type: DataType, force_reload: bool = False) -> None:
        """从磁盘加载元数据

        Args:
            data_type: 数据类型
            force_reload: 是否强制重新加载
        """
        # 1. 检查缓存
        if not force_reload and data_type.value in self._cache:
            # 检查缓存是否过期（超过1小时）
            if data_type.value in self._cache_timestamps:
                elapsed = (datetime.now() - self._cache_timestamps[data_type.value]).seconds
                if elapsed < 3600:
                    return  # 使用缓存

        # 2. 从磁盘加载
        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"

        if not file_path.exists():
            # 初始化空元数据
            self._cache[data_type.value] = self._create_empty_metadata(data_type)
            logger.info(f"✅ Created empty metadata: {data_type.value}")
            return

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                raise ValueError(f"metadata json is not an object: {file_path}")
            self._cache[data_type.value] = payload
            self._ensure_metadata_index_shape(data_type=data_type, metadata=self._cache[data_type.value])
            self._cache_timestamps[data_type.value] = datetime.now()
            logger.debug(f"✅ Loaded metadata: {file_path}")
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            logger.error(f"❌ Failed to load metadata {file_path}: {e}")
            self._cache[data_type.value] = self._create_empty_metadata(data_type)

    def save_all(self) -> None:
        """保存所有元数据"""
        for data_type_value in self._cache.keys():
            try:
                data_type = DataType(data_type_value)
                self.save(data_type)
            except ValueError:
                logger.warning(f"Unknown data type: {data_type_value}")

    # ========== 辅助方法 ==========

    def _create_empty_metadata(self, data_type: DataType) -> MetadataPayload:
        """创建空元数据结构

        Args:
            data_type: 数据类型

        Returns:
            空元数据字典
        """
        storage_mode = self._get_storage_mode(data_type)

        metadata: MetadataPayload = {
            "data_type": data_type.value,
            "storage_mode": storage_mode,
            "version": "1.0",
            "created_at": datetime.now().isoformat(),
            "last_updated": datetime.now().isoformat(),
            "config": {},
            "statistics": {},
        }

        # 添加索引字段
        if storage_mode == "symbol_based":
            metadata["symbol_index"] = {}
        elif storage_mode in {"date_based", "period_based"}:
            metadata["date_index"] = {}
        elif storage_mode == "global_versioned":
            metadata["version_index"] = {}
        elif storage_mode == "event_based":
            metadata["symbol_index"] = {}

        return metadata

    def _get_storage_mode(self, data_type: DataType) -> str:
        """获取数据类型的存储模式

        Args:
            data_type: 数据类型

        Returns:
            存储模式字符串
        """
        # SSOT: storage-mode registration lives in config.data_download_config.
        # Keeping a second hard-coded list here caused ths_index/ths_member/ths_daily
        # metadata to be rebuilt with storage_mode=unknown.
        from config.data_download_config import STORAGE_MODE_CONFIG

        return str(STORAGE_MODE_CONFIG.get(data_type) or "unknown")

    def _ensure_metadata_index_shape(self, *, data_type: DataType, metadata: MetadataPayload) -> str:
        """Keep loaded legacy metadata aligned with the storage-mode SSOT."""
        expected_mode = self._get_storage_mode(data_type)
        storage_mode = str(metadata.get("storage_mode") or expected_mode or "unknown")
        if expected_mode != "unknown" and storage_mode != expected_mode:
            metadata.setdefault("legacy_storage_mode", storage_mode)
            metadata["storage_mode"] = expected_mode
            storage_mode = expected_mode
        metadata.setdefault("data_type", data_type.value)
        metadata.setdefault("config", {})
        metadata.setdefault("statistics", {})
        if storage_mode in {"symbol_based", "event_based"}:
            metadata.setdefault("symbol_index", {})
        elif storage_mode in {"date_based", "period_based"}:
            metadata.setdefault("date_index", {})
        elif storage_mode == "global_versioned":
            metadata.setdefault("version_index", {})
        return storage_mode

    @staticmethod
    def _metadata_index(metadata: MetadataPayload, storage_mode: str) -> MetadataIndex:
        if storage_mode in {"symbol_based", "event_based"}:
            raw_index = metadata.get("symbol_index", {})
        elif storage_mode in {"date_based", "period_based"}:
            raw_index = metadata.get("date_index", {})
        elif storage_mode == "global_versioned":
            raw_index = metadata.get("version_index", {})
        else:
            return {}
        if not isinstance(raw_index, dict):
            return {}
        return {str(key): _json_dict(value) for key, value in raw_index.items() if isinstance(value, dict)}

    # ========== 向后兼容（读侧）辅助接口 ==========

    @staticmethod
    def _parse_date_str(date_str: str) -> datetime | None:
        s = str(date_str or "").strip()
        if not s:
            return None
        try:
            if "-" in s and len(s) >= 10:
                return datetime.strptime(s[:10], "%Y-%m-%d")
            if len(s) >= 8 and s[:8].isdigit():
                return datetime.strptime(s[:8], "%Y%m%d")
        except (TypeError, ValueError):
            return None
        return None

    def get_file_count(self, data_type: DataType) -> int:
        """兼容 legacy MetaManagerFactory.get_manager(...).get_file_count() 语义。

        约束：该接口仅用于读侧事实查询（UI/状态页/治理），不得成为写侧业务语义依赖。
        """
        stats = self.get_statistics(data_type)
        if isinstance(stats, dict):
            v = stats.get("total_files")
            if v is not None:
                return _int_value(v)

        if data_type.value not in self._cache:
            self.load(data_type)
        md = self._cache.get(data_type.value, {})
        storage_mode = md.get("storage_mode")
        if storage_mode in {"symbol_based", "event_based"}:
            return len(_json_dict(md.get("symbol_index")))
        if storage_mode in {"date_based", "period_based"}:
            idx = _json_dict(md.get("date_index"))
            return int(
                len([1 for _, v in idx.items() if isinstance(v, dict) and bool(v.get("downloaded"))])
            )
        if storage_mode == "global_versioned":
            return len(_json_dict(md.get("version_index")))
        return 0

    def get_latest_data_date(self, data_type: DataType) -> datetime | None:
        """兼容 legacy get_latest_data_date()，返回最新 end_date / key 的 datetime。"""
        if data_type.value not in self._cache:
            self.load(data_type)
        md = self._cache.get(data_type.value, {})
        storage_mode = md.get("storage_mode")

        latest: datetime | None = None
        if storage_mode in {"symbol_based", "event_based"}:
            idx = _json_dict(md.get("symbol_index"))
            for v in idx.values():
                if not isinstance(v, dict):
                    continue
                dt = self._parse_date_str(str(v.get("end_date") or "")) or self._parse_date_str(
                    str(v.get("start_date") or "")
                )
                if dt and (latest is None or dt > latest):
                    latest = dt
            return latest

        if storage_mode in {"date_based", "period_based"}:
            idx = _json_dict(md.get("date_index"))
            keys = [
                k
                for k, v in idx.items()
                if isinstance(k, str) and isinstance(v, dict) and bool(v.get("downloaded"))
            ]
            if not keys:
                return None
            return self._parse_date_str(max(keys))

        if storage_mode == "global_versioned":
            idx = _json_dict(md.get("version_index"))
            keys = [k for k in idx.keys() if isinstance(k, str)]
            if not keys:
                return None
            return self._parse_date_str(max(keys))

        return None

    def _update_statistics(self, data_type: DataType) -> None:
        """更新统计信息

        Args:
            data_type: 数据类型
        """
        metadata = self._cache[data_type.value]
        storage_mode = self._ensure_metadata_index_shape(data_type=data_type, metadata=metadata)

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            index = self._metadata_index(metadata, storage_mode)
            metadata["statistics"] = {
                "total_symbols": len(index),
                "total_files": len(index),
                "total_size_mb": round(
                    sum(_float_value(item.get("file_size_kb")) for item in index.values()) / 1024,
                    2,
                ),
                "total_records": sum(_int_value(item.get("record_count")) for item in index.values()),
            }
        elif storage_mode in {"date_based", "period_based"}:
            index = self._metadata_index(metadata, storage_mode)
            metadata["statistics"] = {
                "total_dates": len(index),
                "total_files": len([k for k, v in index.items() if v.get("downloaded")]),
                "total_size_mb": round(
                    sum(_float_value(item.get("file_size_kb")) for item in index.values()) / 1024,
                    2,
                ),
                "total_records": sum(_int_value(item.get("record_count")) for item in index.values()),
            }
        elif storage_mode == "global_versioned":
            index = self._metadata_index(metadata, storage_mode)
            macro_yearly_index = {
                k: v
                for k, v in index.items()
                if (
                    data_type == DataType.MACRO
                    and isinstance(k, str)
                    and len(k) == 4
                    and k.isdigit()
                    and isinstance(v, dict)
                    and str(v.get("file_path") or "").startswith("macro/yearly/")
                )
            }
            active_index = macro_yearly_index or index
            latest = max(active_index.keys()) if active_index else None
            metadata["statistics"] = {
                "total_versions": len(active_index),
                "latest_version_date": latest,
                "total_records": _int_value(active_index[latest].get("record_count")) if latest else 0,
            }
