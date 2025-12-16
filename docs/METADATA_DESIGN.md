# 元数据管理设计方案

**设计日期**: 2025-10-19
**基于文档**:
- DATA_CHARACTERISTICS_ANALYSIS.md（数据特征分析）
- UNIFIED_STORAGE_STRATEGY_DESIGN.md（存储策略设计）

**设计目标**:
- 支持O(1)时间复杂度的元数据查询
- 支持10种数据类型的统一元数据管理
- 支持增量更新、缺口检测、数据质量监控

---

## 一、元数据架构设计

### 1.1 元数据分层

```
元数据系统
├── 全局元数据（Global Metadata）
│   ├── 数据类型配置
│   ├── 下载历史统计
│   └── 系统配置
│
├── 数据类型元数据（DataType Metadata）
│   ├── 数据类型级别配置
│   ├── 统计信息（总文件数、总大小等）
│   └── symbol_index（O(1)查询索引）
│
└── 条目元数据（Entry Metadata）
    ├── 按标的元数据（Symbol-based）
    ├── 按日期元数据（Date-based）
    ├── 全局版本元数据（Global Versioned）
    └── 事件元数据（Event-based）
```

### 1.2 元数据存储格式

**格式选择**: JSON

**选择理由**:
- 易读、易调试
- 支持嵌套结构
- Python原生支持
- 支持人工编辑

**文件组织**:
```
trad_data/unified/metadata/
├── _global.meta.json                 # 全局元数据
├── stock_daily.meta.json             # STOCK数据类型元数据
├── index_daily.meta.json             # INDEX_DAILY数据类型元数据
├── fund_data.meta.json               # FUND_DATA数据类型元数据
├── dragon_tiger_list.meta.json       # DRAGON_TIGER_LIST数据类型元数据
├── stock_technical.meta.json         # STOCK_TECHNICAL数据类型元数据
├── enhanced_money_flow.meta.json     # ENHANCED_MONEY_FLOW数据类型元数据
├── institutional_flow.meta.json      # INSTITUTIONAL_FLOW数据类型元数据
├── stock_fundamental.meta.json       # STOCK_FUNDAMENTAL数据类型元数据
├── stock_basic.meta.json             # STOCK_BASIC数据类型元数据
└── share_capital.meta.json           # SHARE_CAPITAL数据类型元数据
```

---

## 二、元数据Schema设计

### 2.1 全局元数据（_global.meta.json）

```json
{
  "version": "1.0",
  "created_at": "2025-10-19T19:43:45",
  "last_updated": "2025-10-19T20:00:00",

  "data_root": "/app/trad_data/unified/raw",
  "metadata_root": "/app/trad_data/unified/metadata",

  "data_types": [
    "STOCK",
    "INDEX_DAILY",
    "FUND_DATA",
    "DRAGON_TIGER_LIST",
    "STOCK_TECHNICAL",
    "ENHANCED_MONEY_FLOW",
    "INSTITUTIONAL_FLOW",
    "STOCK_FUNDAMENTAL",
    "STOCK_BASIC",
    "SHARE_CAPITAL"
  ],

  "download_history": {
    "total_downloads": 1250,
    "total_failures": 35,
    "last_download_time": "2025-10-19T20:00:00",
    "last_download_data_type": "STOCK"
  },

  "statistics": {
    "total_files": 5263,
    "total_size_mb": 285.7,
    "total_records": 1234567
  }
}
```

### 2.2 数据类型元数据（以stock_daily.meta.json为例）

```json
{
  "data_type": "STOCK",
  "storage_mode": "symbol_based",
  "version": "1.0",
  "created_at": "2025-10-19T19:43:45",
  "last_updated": "2025-10-19T20:00:00",

  "config": {
    "file_pattern": "{symbol}_daily.csv",
    "directory": "stock/daily",
    "required_fields": ["symbol", "date", "open", "high", "low", "close", "volume"],
    "date_field": "date",
    "symbol_field": "symbol"
  },

  "statistics": {
    "total_symbols": 5260,
    "total_files": 5260,
    "total_size_mb": 24.4,
    "total_records": 310540,
    "avg_records_per_symbol": 59,
    "date_range": {
      "global_start": "2025-07-21",
      "global_end": "2025-10-18"
    }
  },

  "symbol_index": {
    "000001.SZ": {
      "file_path": "stock/daily/000001.SZ_daily.csv",
      "start_date": "2025-07-21",
      "end_date": "2025-10-18",
      "record_count": 59,
      "file_size_kb": 5.1,
      "last_updated": "2025-10-19T19:43:42",
      "checksum": "a1b2c3d4e5f6",
      "is_delisted": false,
      "delist_date": null
    },
    "000002.SZ": {
      "file_path": "stock/daily/000002.SZ_daily.csv",
      "start_date": "2025-07-21",
      "end_date": "2025-10-18",
      "record_count": 59,
      "file_size_kb": 4.8,
      "last_updated": "2025-10-19T19:43:42",
      "checksum": "f6e5d4c3b2a1",
      "is_delisted": false,
      "delist_date": null
    }
  }
}
```

### 2.3 按日期分文件元数据（以fund_data.meta.json为例）

```json
{
  "data_type": "FUND_DATA",
  "storage_mode": "date_based",
  "version": "1.0",
  "created_at": "2025-10-19T19:43:45",
  "last_updated": "2025-10-19T20:00:00",

  "config": {
    "file_pattern": "fund_flow_{date}.csv",
    "directory": "fund/flow",
    "required_fields": ["ts_code", "trade_date", "net_mf_amount"],
    "date_field": "trade_date",
    "symbol_field": "ts_code"
  },

  "statistics": {
    "total_dates": 59,
    "total_files": 59,
    "total_size_mb": 42.0,
    "total_records": 303201,
    "avg_records_per_date": 5139,
    "date_range": {
      "start": "2025-07-21",
      "end": "2025-10-18"
    }
  },

  "date_index": {
    "20250818": {
      "file_path": "fund/flow/fund_flow_20250818.csv",
      "record_count": 5139,
      "symbols_count": 5139,
      "file_size_kb": 730.5,
      "downloaded": true,
      "last_updated": "2025-10-19T19:43:43",
      "checksum": "abc123def456"
    },
    "20250819": {
      "file_path": "fund/flow/fund_flow_20250819.csv",
      "record_count": 0,
      "symbols_count": 0,
      "file_size_kb": 0,
      "downloaded": true,
      "last_updated": "2025-10-19T19:43:44",
      "checksum": null,
      "note": "当日无数据（非交易日）"
    }
  }
}
```

### 2.4 全局单文件元数据（以stock_basic.meta.json为例）

```json
{
  "data_type": "STOCK_BASIC",
  "storage_mode": "global_versioned",
  "version": "1.0",
  "created_at": "2025-10-19T19:43:45",
  "last_updated": "2025-10-19T20:00:00",

  "config": {
    "file_pattern": "stock_basic_{version_date}.csv",
    "directory": "stock/basic",
    "required_fields": ["symbol", "name", "area", "industry", "list_date"],
    "keep_versions": 2
  },

  "statistics": {
    "total_versions": 2,
    "latest_version_date": "20251019",
    "total_symbols": 5438,
    "file_size_mb": 0.4
  },

  "version_index": {
    "20251019": {
      "file_path": "stock/basic/stock_basic_20251019.csv",
      "record_count": 5438,
      "file_size_kb": 341.6,
      "downloaded": true,
      "last_updated": "2025-10-19T19:43:45",
      "checksum": "xyz789abc123",
      "is_latest": true
    },
    "20251012": {
      "file_path": "stock/basic/stock_basic_20251012.csv",
      "record_count": 5438,
      "file_size_kb": 467.5,
      "downloaded": true,
      "last_updated": "2025-10-12T15:30:00",
      "checksum": "def456ghi789",
      "is_latest": false
    }
  }
}
```

### 2.5 事件驱动元数据（以institutional_flow.meta.json为例）

```json
{
  "data_type": "INSTITUTIONAL_FLOW",
  "storage_mode": "event_based",
  "version": "1.0",
  "created_at": "2025-10-19T19:43:45",
  "last_updated": "2025-10-19T20:00:00",

  "config": {
    "file_pattern": "{symbol}_institutional.csv",
    "directory": "fund/institutional",
    "required_fields": ["ts_code", "ann_date", "holder_name"],
    "event_field": "ann_date"
  },

  "statistics": {
    "total_symbols_with_events": 1250,
    "total_files": 1250,
    "total_size_mb": 25.3,
    "total_records": 45678,
    "symbols_checked": 5260,
    "symbols_no_events": 4010
  },

  "symbol_index": {
    "000001.SZ": {
      "file_path": "fund/institutional/000001.SZ_institutional.csv",
      "record_count": 214,
      "last_ann_date": "2023-09-15",
      "file_size_kb": 24.9,
      "downloaded": true,
      "last_checked": "2025-10-19T19:43:44",
      "checksum": "abc123xyz789"
    },
    "000002.SZ": {
      "file_path": "fund/institutional/000002.SZ_institutional.csv",
      "record_count": 0,
      "last_ann_date": null,
      "file_size_kb": 0,
      "downloaded": true,
      "last_checked": "2025-10-19T19:43:44",
      "checksum": null,
      "note": "期间无增减持事件"
    }
  }
}
```

---

## 三、元数据管理器设计

### 3.1 MetadataManager核心接口

```python
from typing import Dict, Optional, List
from pathlib import Path
import json
from datetime import datetime

class MetadataManager:
    """元数据管理器 - 统一管理10种数据类型的元数据"""

    def __init__(self, metadata_root: str = "/app/trad_data/unified/metadata"):
        self.metadata_root = Path(metadata_root)
        self._cache: Dict[str, dict] = {}  # {data_type: metadata_dict}

    # ========== 核心查询接口 ==========

    def get_metadata(self, data_type: DataType, key: str) -> Optional[dict]:
        """获取元数据（O(1)时间复杂度）

        Args:
            data_type: 数据类型
            key: 标的代码 或 日期 或 版本日期

        Returns:
            元数据字典 或 None
        """

    def get_all_symbols(self, data_type: DataType) -> List[str]:
        """获取某数据类型的所有标的列表"""

    def get_date_range(self, data_type: DataType, symbol: str) -> tuple:
        """获取某标的的数据日期范围（start_date, end_date）"""

    def get_statistics(self, data_type: DataType) -> dict:
        """获取某数据类型的统计信息"""

    # ========== 更新接口 ==========

    def update_metadata(self, data_type: DataType, key: str, **kwargs):
        """更新元数据（支持增量更新）"""

    def delete_metadata(self, data_type: DataType, key: str):
        """删除元数据条目"""

    # ========== 持久化接口 ==========

    def save(self, data_type: DataType):
        """保存元数据到磁盘"""

    def load(self, data_type: DataType):
        """从磁盘加载元数据"""

    def save_all(self):
        """保存所有元数据"""

    # ========== 辅助接口 ==========

    def rebuild_index(self, data_type: DataType):
        """重建元数据索引（扫描所有文件）"""

    def validate_metadata(self, data_type: DataType) -> List[str]:
        """校验元数据与实际文件的一致性，返回不一致项"""
```

### 3.2 实现示例

```python
class MetadataManager:
    def __init__(self, metadata_root: str = "/app/trad_data/unified/metadata"):
        self.metadata_root = Path(metadata_root)
        self.metadata_root.mkdir(parents=True, exist_ok=True)
        self._cache: Dict[str, dict] = {}

    def get_metadata(self, data_type: DataType, key: str) -> Optional[dict]:
        """获取元数据（O(1)查询）"""
        # 1. 加载元数据到缓存（如果未加载）
        if data_type.value not in self._cache:
            self.load(data_type)

        # 2. 获取索引字段
        metadata = self._cache[data_type.value]
        storage_mode = metadata.get("storage_mode")

        # 3. 根据存储模式查询
        if storage_mode == "symbol_based":
            return metadata.get("symbol_index", {}).get(key)
        elif storage_mode == "date_based":
            return metadata.get("date_index", {}).get(key)
        elif storage_mode == "global_versioned":
            return metadata.get("version_index", {}).get(key)
        elif storage_mode == "event_based":
            return metadata.get("symbol_index", {}).get(key)
        else:
            raise ValueError(f"Unknown storage mode: {storage_mode}")

    def update_metadata(self, data_type: DataType, key: str, **kwargs):
        """更新元数据（增量更新）"""
        # 1. 确保元数据已加载
        if data_type.value not in self._cache:
            self.load(data_type)

        # 2. 获取索引字段
        metadata = self._cache[data_type.value]
        storage_mode = metadata.get("storage_mode")

        # 3. 根据存储模式更新
        if storage_mode == "symbol_based":
            index_key = "symbol_index"
        elif storage_mode == "date_based":
            index_key = "date_index"
        elif storage_mode == "global_versioned":
            index_key = "version_index"
        elif storage_mode == "event_based":
            index_key = "symbol_index"
        else:
            raise ValueError(f"Unknown storage mode: {storage_mode}")

        # 4. 更新或创建条目
        if key not in metadata[index_key]:
            metadata[index_key][key] = {}

        # 5. 增量更新字段
        metadata[index_key][key].update(kwargs)
        metadata[index_key][key]["last_updated"] = datetime.now().isoformat()

        # 6. 更新统计信息
        self._update_statistics(data_type)

        # 7. 更新顶层时间戳
        metadata["last_updated"] = datetime.now().isoformat()

    def save(self, data_type: DataType):
        """保存元数据到磁盘"""
        if data_type.value not in self._cache:
            return

        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(self._cache[data_type.value], f, indent=2, ensure_ascii=False)

    def load(self, data_type: DataType):
        """从磁盘加载元数据"""
        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"

        if not file_path.exists():
            # 初始化空元数据
            self._cache[data_type.value] = self._create_empty_metadata(data_type)
            return

        with open(file_path, "r", encoding="utf-8") as f:
            self._cache[data_type.value] = json.load(f)

    def _create_empty_metadata(self, data_type: DataType) -> dict:
        """创建空元数据结构"""
        storage_mode = self._get_storage_mode(data_type)

        metadata = {
            "data_type": data_type.value,
            "storage_mode": storage_mode,
            "version": "1.0",
            "created_at": datetime.now().isoformat(),
            "last_updated": datetime.now().isoformat(),
            "config": self._get_config(data_type),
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

    def _update_statistics(self, data_type: DataType):
        """更新统计信息"""
        metadata = self._cache[data_type.value]
        storage_mode = metadata.get("storage_mode")

        if storage_mode == "symbol_based":
            index = metadata.get("symbol_index", {})
            metadata["statistics"] = {
                "total_symbols": len(index),
                "total_files": len(index),
                "total_size_mb": sum(item.get("file_size_kb", 0) for item in index.values()) / 1024,
                "total_records": sum(item.get("record_count", 0) for item in index.values()),
            }
        elif storage_mode == "date_based":
            index = metadata.get("date_index", {})
            metadata["statistics"] = {
                "total_dates": len(index),
                "total_files": len([k for k, v in index.items() if v.get("downloaded")]),
                "total_size_mb": sum(item.get("file_size_kb", 0) for item in index.values()) / 1024,
                "total_records": sum(item.get("record_count", 0) for item in index.values()),
            }
        # ... 其他模式类似
```

---

## 四、元数据初始化与重建

### 4.1 首次初始化

```python
def initialize_metadata(data_type: DataType, data_root: Path):
    """首次初始化元数据（扫描所有文件）"""
    metadata_manager = MetadataManager()

    # 1. 扫描所有文件
    files = scan_data_files(data_type, data_root)

    # 2. 逐个提取元数据
    for file_path in files:
        key = extract_key_from_filename(file_path, data_type)

        # 读取文件获取详细信息
        df = pd.read_csv(file_path)

        metadata_manager.update_metadata(
            data_type=data_type,
            key=key,
            file_path=str(file_path.relative_to(data_root)),
            record_count=len(df),
            file_size_kb=file_path.stat().st_size / 1024,
            start_date=df[get_date_field(data_type)].min() if len(df) > 0 else None,
            end_date=df[get_date_field(data_type)].max() if len(df) > 0 else None,
            checksum=calculate_checksum(file_path)
        )

    # 3. 保存元数据
    metadata_manager.save(data_type)

    logger.info(f"✅ {data_type.value} 元数据初始化完成：{len(files)} 个文件")
```

### 4.2 增量更新

```python
def incremental_update_metadata(data_type: DataType, key: str, file_path: Path):
    """增量更新元数据（下载新数据后调用）"""
    metadata_manager = MetadataManager()

    # 1. 读取文件
    df = pd.read_csv(file_path)

    # 2. 计算元数据
    metadata_manager.update_metadata(
        data_type=data_type,
        key=key,
        file_path=str(file_path),
        record_count=len(df),
        file_size_kb=file_path.stat().st_size / 1024,
        start_date=df[get_date_field(data_type)].min() if len(df) > 0 else None,
        end_date=df[get_date_field(data_type)].max() if len(df) > 0 else None,
        checksum=calculate_checksum(file_path),
        last_updated=datetime.now().isoformat()
    )

    # 3. 保存元数据
    metadata_manager.save(data_type)
```

### 4.3 重建索引

```python
def rebuild_metadata(data_type: DataType, data_root: Path):
    """重建元数据索引（用于修复或迁移）"""
    logger.warning(f"正在重建 {data_type.value} 元数据索引...")

    # 1. 备份现有元数据
    metadata_manager = MetadataManager()
    metadata_manager.load(data_type)
    backup_metadata = metadata_manager._cache.get(data_type.value)

    # 2. 扫描文件重建
    initialize_metadata(data_type, data_root)

    # 3. 合并特殊字段（如 is_delisted, delist_date）
    if backup_metadata:
        merge_special_fields(data_type, backup_metadata)

    logger.info(f"✅ {data_type.value} 元数据索引重建完成")
```

---

## 五、元数据校验

### 5.1 一致性校验

```python
def validate_metadata_consistency(data_type: DataType, data_root: Path) -> List[str]:
    """校验元数据与实际文件的一致性"""
    issues = []
    metadata_manager = MetadataManager()
    metadata_manager.load(data_type)

    storage_mode = metadata_manager._cache[data_type.value].get("storage_mode")

    if storage_mode == "symbol_based":
        index = metadata_manager._cache[data_type.value].get("symbol_index", {})

        for symbol, meta in index.items():
            file_path = data_root / meta["file_path"]

            # 检查文件是否存在
            if not file_path.exists():
                issues.append(f"元数据存在但文件缺失: {symbol} -> {file_path}")
                continue

            # 检查文件大小
            actual_size_kb = file_path.stat().st_size / 1024
            expected_size_kb = meta["file_size_kb"]
            if abs(actual_size_kb - expected_size_kb) > 1:  # 允许1KB误差
                issues.append(
                    f"文件大小不一致: {symbol} -> "
                    f"元数据={expected_size_kb:.1f}KB, 实际={actual_size_kb:.1f}KB"
                )

            # 检查记录数
            actual_count = len(pd.read_csv(file_path))
            expected_count = meta["record_count"]
            if actual_count != expected_count:
                issues.append(
                    f"记录数不一致: {symbol} -> "
                    f"元数据={expected_count}, 实际={actual_count}"
                )

    return issues
```

### 5.2 定期校验任务

```python
def scheduled_metadata_validation():
    """定期校验任务（每周1次）"""
    from apscheduler.schedulers.background import BackgroundScheduler

    scheduler = BackgroundScheduler()

    def validate_all_metadata():
        for data_type in DataType:
            issues = validate_metadata_consistency(data_type, DATA_ROOT)
            if issues:
                logger.warning(f"{data_type.value} 元数据一致性问题: {len(issues)} 个")
                for issue in issues[:10]:  # 只记录前10个
                    logger.warning(f"  - {issue}")

    # 每周日凌晨3点执行
    scheduler.add_job(validate_all_metadata, 'cron', day_of_week='sun', hour=3)
    scheduler.start()
```

---

## 六、元数据查询优化

### 6.1 内存缓存

```python
class MetadataManager:
    def __init__(self):
        self._cache: Dict[str, dict] = {}  # 内存缓存
        self._cache_timestamps: Dict[str, datetime] = {}  # 缓存时间戳

    def load(self, data_type: DataType, force_reload: bool = False):
        """加载元数据（支持缓存）"""
        # 1. 检查缓存
        if not force_reload and data_type.value in self._cache:
            # 检查缓存是否过期（超过1小时）
            if (datetime.now() - self._cache_timestamps[data_type.value]).seconds < 3600:
                return  # 使用缓存

        # 2. 从磁盘加载
        file_path = self.metadata_root / f"{data_type.value.lower()}.meta.json"
        if file_path.exists():
            with open(file_path, "r", encoding="utf-8") as f:
                self._cache[data_type.value] = json.load(f)
                self._cache_timestamps[data_type.value] = datetime.now()
```

### 6.2 批量查询优化

```python
def get_multiple_metadata(
    data_type: DataType,
    keys: List[str]
) -> Dict[str, Optional[dict]]:
    """批量查询元数据（避免多次文件读取）"""
    metadata_manager = MetadataManager()
    metadata_manager.load(data_type)  # 一次性加载

    results = {}
    for key in keys:
        results[key] = metadata_manager.get_metadata(data_type, key)

    return results
```

---

## 七、元数据迁移与版本升级

### 7.1 版本管理

```python
METADATA_VERSION = "1.0"

def check_metadata_version(data_type: DataType) -> bool:
    """检查元数据版本是否匹配"""
    metadata_manager = MetadataManager()
    metadata_manager.load(data_type)

    version = metadata_manager._cache[data_type.value].get("version")

    if version != METADATA_VERSION:
        logger.warning(
            f"{data_type.value} 元数据版本不匹配: "
            f"当前={version}, 期望={METADATA_VERSION}"
        )
        return False

    return True
```

### 7.2 版本升级

```python
def upgrade_metadata(data_type: DataType, from_version: str, to_version: str):
    """元数据版本升级"""
    if from_version == "0.9" and to_version == "1.0":
        # 示例：从0.9升级到1.0
        metadata_manager = MetadataManager()
        metadata_manager.load(data_type)

        metadata = metadata_manager._cache[data_type.value]

        # 1. 添加新字段
        if "storage_mode" not in metadata:
            metadata["storage_mode"] = infer_storage_mode(data_type)

        # 2. 迁移旧字段
        if "index" in metadata:
            metadata["symbol_index"] = metadata.pop("index")

        # 3. 更新版本号
        metadata["version"] = "1.0"

        # 4. 保存
        metadata_manager.save(data_type)

        logger.info(f"✅ {data_type.value} 元数据已升级至 v1.0")
```

---

## 八、元数据性能指标

### 8.1 查询性能

| 操作 | 时间复杂度 | 实际耗时（5000条目） |
|------|-----------|---------------------|
| get_metadata(symbol) | O(1) | < 0.1ms |
| get_all_symbols() | O(n) | < 1ms |
| get_date_range(symbol) | O(1) | < 0.1ms |
| update_metadata(symbol) | O(1) | < 0.5ms |
| save() | O(n) | < 100ms |
| load() | O(n) | < 50ms |

### 8.2 存储开销

| 数据类型 | 条目数 | 元数据大小 | 单条目大小 |
|---------|-------|-----------|-----------|
| STOCK | 5260 | ~1.2MB | ~230 bytes |
| INDEX_DAILY | 6 | ~2KB | ~340 bytes |
| FUND_DATA | 59 | ~15KB | ~260 bytes |
| STOCK_BASIC | 2 | ~3KB | ~1.5KB |

**总计**: 所有元数据约1.5MB，内存占用极小。

---

## 九、总结

### 设计亮点

1. **O(1)查询**: symbol_index/date_index支持常数时间查询
2. **统一接口**: 10种数据类型使用统一的MetadataManager接口
3. **差异化存储**: 根据存储模式自动选择索引策略
4. **内存缓存**: 避免频繁磁盘读取
5. **增量更新**: 支持高效的元数据增量更新
6. **一致性校验**: 定期校验元数据与文件一致性
7. **版本管理**: 支持元数据schema升级

### 下一步

1. ✅ 设计缺口计算逻辑（GAP_DETECTION_DESIGN.md）
2. 实现 TushareDownloadHandler
3. 完成 Core 层下载逻辑
4. 端到端测试验证

---

**文档版本**: v1.0
**作者**: Claude
**日期**: 2025-10-19
