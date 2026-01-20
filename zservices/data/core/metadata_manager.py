"""元数据管理器

统一管理10种数据类型的元数据，支持O(1)查询。

设计文档: docs/METADATA_DESIGN.md
"""

import json
import logging
from datetime import datetime
from typing import Any
from pathlib import Path
from typing import Dict, List, Optional

from share.types.business.data_types import DataType

logger = logging.getLogger(__name__)


class MetadataManager:
    """元数据管理器

    功能:
    - O(1)时间复杂度的元数据查询
    - 支持4种存储模式（Symbol-based, Date-based, Global Versioned, Event-based）
    - 增量更新
    - 持久化与内存缓存
    """

    def __init__(self, metadata_root: str = "trad_data/unified/metadata"):
        """初始化元数据管理器

        Args:
            metadata_root: 元数据根目录
        """
        self.metadata_root = Path(metadata_root)
        self.metadata_root.mkdir(parents=True, exist_ok=True)

        # 内存缓存: {data_type.value: metadata_dict}
        self._cache: Dict[str, dict] = {}
        self._cache_timestamps: Dict[str, datetime] = {}

        logger.info(f"✅ MetadataManager initialized: {self.metadata_root}")

    # ========== 核心查询接口 ==========

    def get_metadata(self, data_type: DataType, key: str) -> Optional[dict]:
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
        storage_mode = metadata.get("storage_mode")

        logger.debug(f"🔍 [META-QUERY] storage_mode={storage_mode}, cache_size={len(metadata)}")

        # 3. 根据存储模式查询
        result = None
        if storage_mode == "symbol_based":
            result = metadata.get("symbol_index", {}).get(key)
        elif storage_mode == "date_based":
            result = metadata.get("date_index", {}).get(key)
        elif storage_mode == "global_versioned":
            result = metadata.get("version_index", {}).get(key)
        elif storage_mode == "event_based":
            result = metadata.get("symbol_index", {}).get(key)
        else:
            logger.warning(f"Unknown storage mode: {storage_mode}")

        # ===== 临时调试日志 START =====
        if result:
            logger.debug(f"✅ [META-QUERY] 找到元数据: start={result.get('start_date')}, end={result.get('end_date')}, records={result.get('record_count')}")
        else:
            logger.debug(f"⚠️ [META-QUERY] 未找到元数据（首次下载）")
        # ===== 临时调试日志 END =====

        return result

    def get_all_keys(self, data_type: DataType) -> List[str]:
        """获取某数据类型的所有key列表（symbols或dates）

        Args:
            data_type: 数据类型

        Returns:
            key列表
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache.get(data_type.value, {})
        storage_mode = metadata.get("storage_mode")

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            return list(metadata.get("symbol_index", {}).keys())
        elif storage_mode == "date_based":
            return list(metadata.get("date_index", {}).keys())
        elif storage_mode == "global_versioned":
            return list(metadata.get("version_index", {}).keys())
        else:
            return []

    def get_statistics(self, data_type: DataType) -> dict:
        """获取某数据类型的统计信息

        Args:
            data_type: 数据类型

        Returns:
            统计信息字典
        """
        if data_type.value not in self._cache:
            self.load(data_type)

        metadata = self._cache.get(data_type.value, {})
        return metadata.get("statistics", {})

    # ========== 更新接口 ==========

    def update_metadata(self, data_type: DataType, key: str, **kwargs):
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
        storage_mode = metadata.get("storage_mode")

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            index_key = "symbol_index"
        elif storage_mode == "date_based":
            index_key = "date_index"
        elif storage_mode == "global_versioned":
            index_key = "version_index"
        else:
            raise ValueError(f"Unknown storage mode: {storage_mode}")

        # 3. 更新或创建条目
        if key not in metadata[index_key]:
            metadata[index_key][key] = {}
            logger.debug(f"📊 [META-UPDATE] 创建新条目: {key}")

        # 4. 增量更新字段
        metadata[index_key][key].update(kwargs)
        metadata[index_key][key]["last_updated"] = datetime.now().isoformat()

        # ===== 临时调试日志 START =====
        logger.info(f"✅ [META-UPDATE] 更新完成: records={kwargs.get('record_count', 0)}, size={kwargs.get('file_size_kb', 0)}KB")
        # ===== 临时调试日志 END =====

        # 5. 更新统计信息
        self._update_statistics(data_type)

        # 6. 更新顶层时间戳
        metadata["last_updated"] = datetime.now().isoformat()

    def delete_metadata(self, data_type: DataType, key: str):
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
        elif storage_mode == "date_based":
            index_key = "date_index"
        elif storage_mode == "global_versioned":
            index_key = "version_index"
        else:
            return

        if key in metadata[index_key]:
            del metadata[index_key][key]
            self._update_statistics(data_type)
            logger.info(f"✅ Deleted metadata: {data_type.value}/{key}")

    # ========== 持久化接口 ==========

    def save(self, data_type: DataType):
        """保存元数据到磁盘

        Args:
            data_type: 数据类型
        """
        if data_type.value not in self._cache:
            return

        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(self._cache[data_type.value], f, indent=2, ensure_ascii=False)
            logger.debug(f"✅ Saved metadata: {file_path}")
        except Exception as e:
            logger.error(f"❌ Failed to save metadata {file_path}: {e}")

    def load(self, data_type: DataType, force_reload: bool = False):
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
                self._cache[data_type.value] = json.load(f)
            self._cache_timestamps[data_type.value] = datetime.now()
            logger.debug(f"✅ Loaded metadata: {file_path}")
        except Exception as e:
            logger.error(f"❌ Failed to load metadata {file_path}: {e}")
            self._cache[data_type.value] = self._create_empty_metadata(data_type)

    def save_all(self):
        """保存所有元数据"""
        for data_type_value in self._cache.keys():
            try:
                data_type = DataType(data_type_value)
                self.save(data_type)
            except ValueError:
                logger.warning(f"Unknown data type: {data_type_value}")

    # ========== 辅助方法 ==========

    def _create_empty_metadata(self, data_type: DataType) -> dict:
        """创建空元数据结构

        Args:
            data_type: 数据类型

        Returns:
            空元数据字典
        """
        storage_mode = self._get_storage_mode(data_type)

        metadata: dict[str, Any] = {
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
        elif storage_mode == "date_based":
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
        # 基于设计文档的分类
        symbol_based = [
            DataType.STOCK,
            DataType.INDEX_DAILY,
            DataType.STOCK_TECHNICAL,
            DataType.STOCK_FUNDAMENTAL,
        ]
        date_based = [DataType.FUND_DATA, DataType.DRAGON_TIGER_LIST]
        # SSOT (historical): macro is stored as date-versioned snapshots under
        # trad_data/unified/raw/macro/{YYYYMMDD}_macro.csv and tracked via
        # metadata version_index, i.e. global_versioned semantics.
        global_versioned = [DataType.STOCK_BASIC, DataType.MACRO]
        event_based = [
            DataType.INSTITUTIONAL_FLOW,
            DataType.SHARE_CAPITAL,
        ]

        if data_type in symbol_based:
            return "symbol_based"
        elif data_type in date_based:
            return "date_based"
        elif data_type in global_versioned:
            return "global_versioned"
        elif data_type in event_based:
            return "event_based"
        else:
            return "unknown"

    def _update_statistics(self, data_type: DataType):
        """更新统计信息

        Args:
            data_type: 数据类型
        """
        metadata = self._cache[data_type.value]
        storage_mode = metadata.get("storage_mode")

        if storage_mode == "symbol_based" or storage_mode == "event_based":
            index = metadata.get("symbol_index", {})
            metadata["statistics"] = {
                "total_symbols": len(index),
                "total_files": len(index),
                "total_size_mb": round(
                    sum(item.get("file_size_kb", 0) for item in index.values()) / 1024,
                    2,
                ),
                "total_records": sum(item.get("record_count", 0) for item in index.values()),
            }
        elif storage_mode == "date_based":
            index = metadata.get("date_index", {})
            metadata["statistics"] = {
                "total_dates": len(index),
                "total_files": len([k for k, v in index.items() if v.get("downloaded")]),
                "total_size_mb": round(
                    sum(item.get("file_size_kb", 0) for item in index.values()) / 1024,
                    2,
                ),
                "total_records": sum(item.get("record_count", 0) for item in index.values()),
            }
        elif storage_mode == "global_versioned":
            index = metadata.get("version_index", {})
            latest = max(index.keys()) if index else None
            metadata["statistics"] = {
                "total_versions": len(index),
                "latest_version_date": latest,
                "total_records": index[latest].get("record_count", 0) if latest else 0,
            }
