# 数据类型分类与下载策略（简化版）

**制定日期**: 2025-10-20
**基于反馈**: 用户实际需求，摒弃过度设计
**核心原则**: 简单、实用、可维护

---

## 📊 执行摘要

**用户核心观点**:
1. ❌ **不需要复杂的事件驱动型缺口策略** - 强行预估事件发生概率不准确
2. ✅ **简单方案**: 先下载近3年全量 → 每日自动更新 → 每周全量刷新
3. ❌ **不需要静态数据分类** - 不存在，无需制定策略
4. ❌ **不需要3年数据归档清理** - 数据量不大，持续保留

**新的分类逻辑**:
- **类型A（可计算缺口）**: 有准确的全数据口径，可通过元数据计算缺口
- **类型B（无法计算缺口）**: 无准确口径，采用定期全量更新策略

---

## 1. 数据类型重新分类

### 1.1 类型A - 可计算缺口的数据

**特征**:
- ✅ 每个交易日都应该有数据
- ✅ 可以通过交易日历计算缺口
- ✅ 支持元数据管理（start_date/end_date）
- ✅ 支持缺口分析和增量下载

**包含数据类型**:

| 数据类型 | 存储模式 | 元数据文件 | 3年数据 | 下载策略 | 状态 |
|---------|---------|-----------|---------|---------|------|
| **STOCK** | Symbol-based | ✅ stock.meta.json | ✅ 25年 | 缺口分析 + 增量更新 | 🟢 完整 |
| **INDEX_DAILY** | Symbol-based | ✅ index_daily.meta.json | ✅ 支持 | 缺口分析 + 增量更新 | 🟢 完整 |
| **FUND_DATA** | Symbol-based | ✅ fund_data.meta.json | ✅ 支持 | 缺口分析 + 增量更新 | 🟢 完整 |
| **STOCK_TECHNICAL** | Symbol-based | ✅ stock_technical.meta.json | ✅ 支持 | 缺口分析 + 增量更新 | 🟢 完整 |

**现有流程**:
```
1. 缺口分析 (GapAnalysisService)
   ↓
2. 检测缺失交易日 (基于symbol_index.start_date/end_date)
   ↓
3. 增量下载缺失数据
   ↓
4. 刷新元数据 (manager.refresh_cache() + export_metadata())
```

**评价**: 🟢 **架构完整，保持现状**

---

### 1.2 类型B - 无法计算缺口的数据

**特征**:
- ❌ 不是每个交易日都有数据
- ❌ 无法通过交易日历计算缺口
- ⚠️ 无法准确预估应有数据量
- ✅ 数据量较小，适合定期全量更新

**包含数据类型**:

| 数据类型 | 存储模式 | 当前状态 | 数据量 | 推荐策略 |
|---------|---------|---------|--------|---------|
| **DRAGON_TIGER_LIST** | Date-based | 有数据，无元数据 | 17KB (2天样本) | 全量+增量 |
| **INSTITUTIONAL_FLOW** | Symbol-based | 有数据，无元数据 | 小 | 全量+增量 |
| **STOCK_FUNDAMENTAL** | Symbol-based | 有数据，无元数据 | 60条/股 | 全量+增量 |
| **NEWS** | Event-based | 有目录，无元数据 | 未知 | 全量+增量 |
| **POLICY** | Event-based | 有目录，无元数据 | 未知 | 全量+增量 |
| **SHARE_CAPITAL** | Symbol-based | 有数据，稀疏 | 小 | 全量+增量 |
| **STOCK_BASIC** | Global Versioned | 有数据 | 334-457KB | 每日全量 |
| **MACRO** | ❓ 未定义 | 无数据 | 0 | 暂不实施 |
| **STOCK_MINUTE** | Symbol-based | 数据稀疏 | 小 | 按需实施 |

---

## 2. 类型B数据的下载策略

### 2.1 核心策略

```
Step 1: 初次全量下载（一次性）
├─ 脚本: scripts/download_initial_3year_data.py
├─ 范围: 近3年数据
└─ 频率: 仅首次执行

Step 2: 每日自动更新（智能调度）
├─ 任务: zservices/jobs/unified_data_download_job.py
├─ 范围: 当日数据
├─ 频率: 每个交易日 17:30
└─ 机制: 智能调度（已实现）

Step 3: 每周全量刷新（容错机制）
├─ 任务: zservices/jobs/weekly_full_refresh_job.py
├─ 范围: 当周数据（过去7天）
├─ 频率: 每周日 00:00
├─ 作用: 覆盖重复文件 + 补全缺失文件
└─ 原因: 数据量小，直接覆盖比缺口分析更高效
```

---

### 2.2 实施方案

#### 方案1: 初次全量下载脚本

**文件**: `scripts/download_initial_3year_data.py`

```python
#!/usr/bin/env python3
"""
初次全量下载类型B数据的近3年数据

使用场景:
- 系统首次部署
- 数据类型首次启用
- 数据清空后重建

使用方法:
    python scripts/download_initial_3year_data.py --data-types dragon_tiger_list,institutional_flow
"""

from datetime import datetime, timedelta
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
from share.types import DataType

# 类型B数据清单
TYPE_B_DATA_TYPES = [
    DataType.DRAGON_TIGER_LIST,
    DataType.INSTITUTIONAL_FLOW,
    DataType.STOCK_FUNDAMENTAL,
    DataType.SHARE_CAPITAL,
    DataType.NEWS,
    DataType.POLICY,
]

def download_3year_data(data_types: list[DataType]):
    """下载近3年全量数据"""

    # 计算日期范围
    end_date = datetime.now()
    start_date = end_date - timedelta(days=3*365)

    print(f"📥 开始下载近3年数据 ({start_date.date()} 至 {end_date.date()})")

    download_core = UnifiedDataDownloadCore(name="initial_3year_download")
    download_core.initialize()

    for data_type in data_types:
        print(f"\n🔄 处理数据类型: {data_type.value}")

        # 获取标的列表（如果适用）
        symbols = get_symbols_for_type(data_type)

        # 全量下载
        result = download_core.download_data(
            data_type=data_type,
            symbols=symbols,
            date_range=(start_date, end_date),
            force_download=True,  # 忽略已有数据
        )

        print(f"✅ {data_type.value} 下载完成: {result.completed_symbols} 成功")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-types", help="逗号分隔的数据类型", default="all")
    args = parser.parse_args()

    if args.data_types == "all":
        data_types = TYPE_B_DATA_TYPES
    else:
        data_types = [DataType(dt) for dt in args.data_types.split(",")]

    download_3year_data(data_types)
```

---

#### 方案2: 每日自动更新（已实现）

**文件**: `zservices/jobs/unified_data_download_job.py`

**现状**: ✅ 已实施
- 每日17:30执行
- 支持10种数据类型
- 自动刷新元数据

**需要调整**: ❌ 无需修改
- 对于类型B数据，下载当日数据即可
- 无需缺口分析（直接下载最新数据）

---

#### 方案3: 每周全量刷新（新增）

**文件**: `zservices/jobs/weekly_full_refresh_job.py`

```python
#!/usr/bin/env python3
"""
每周全量刷新类型B数据

作用:
- 覆盖重复文件（修复数据错误）
- 补全缺失文件（防止每日更新遗漏）

频率: 每周日 00:00
范围: 过去7天数据
"""

from datetime import datetime, timedelta
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
from share.types import DataType

TYPE_B_DATA_TYPES = [
    DataType.DRAGON_TIGER_LIST,
    DataType.INSTITUTIONAL_FLOW,
    DataType.STOCK_FUNDAMENTAL,
    DataType.SHARE_CAPITAL,
]

def weekly_full_refresh():
    """每周全量刷新过去7天数据"""

    end_date = datetime.now()
    start_date = end_date - timedelta(days=7)

    print(f"🔄 每周全量刷新 ({start_date.date()} 至 {end_date.date()})")

    download_core = UnifiedDataDownloadCore(name="weekly_refresh")
    download_core.initialize()

    for data_type in TYPE_B_DATA_TYPES:
        print(f"\n📥 刷新 {data_type.value}")

        symbols = get_symbols_for_type(data_type)

        result = download_core.download_data(
            data_type=data_type,
            symbols=symbols,
            date_range=(start_date, end_date),
            force_download=True,  # ✅ 强制覆盖已有文件
        )

        print(f"✅ 完成: 成功{result.completed_symbols}, 失败{len(result.failed_symbols)}")

if __name__ == "__main__":
    weekly_full_refresh()
```

**定时任务配置**:
```python
# 在调度器中添加
SCHEDULE_CONFIG = {
    "weekly_full_refresh": {
        "cron": "0 0 * * 0",  # 每周日 00:00
        "job": "zservices.jobs.weekly_full_refresh_job.weekly_full_refresh",
        "enabled": True,
    }
}
```

---

## 3. 日期格式不统一问题

### 3.1 问题定位

**审计发现**: `stock.meta.json` 中混用两种格式

```json
{
  "symbol_index": {
    "300085.SZ": {
      "start_date": "2010-05-26",   // ✅ YYYY-MM-DD
      "end_date": "2025-10-17"
    },
    "300957.SZ": {
      "start_date": "20210325",     // ❌ YYYYMMDD
      "end_date": "20251017"
    }
  }
}
```

**原因**: 不同批次下载的数据使用了不同的日期解析逻辑

---

### 3.2 解决方案（用户建议）

**方案**: 🗑️ **删除已有数据 + 重新下载**

```bash
# Step 1: 备份现有元数据（可选）
cp -r trad_data/unified/metadata trad_data/unified/metadata_backup_20251020

# Step 2: 删除问题数据类型的元数据
rm trad_data/unified/metadata/stock.meta.json
rm trad_data/unified/metadata/stock_technical.meta.json

# Step 3: 删除CSV数据（可选，如果要完全重建）
# rm -rf trad_data/unified/raw/stock/daily/*
# rm -rf trad_data/unified/raw/stock/technical/*

# Step 4: 重新下载（触发元数据重建）
python scripts/download_initial_3year_data.py --data-types stock,stock_technical
```

**优势**:
- ✅ 彻底解决格式不一致问题
- ✅ 确保命名规则统一
- ✅ 无需复杂的迁移脚本

**风险评估**:
- ⚠️ 重新下载需要时间（股票数据约1-2小时）
- ✅ 数据可恢复（Tushare API稳定）
- ✅ 有备份机制

---

### 3.3 标准化日期格式规范

**统一规范**:
```python
# 所有元数据的日期字段统一使用 YYYY-MM-DD 格式
DATE_FORMAT = "%Y-%m-%d"

# 示例
start_date = "2010-05-26"  # ✅ 正确
start_date = "20100526"    # ❌ 错误
```

**代码修正点**:
1. `trad_data/metadata/data_meta_manager.py` - `_calculate_metadata()` 方法
2. CSV文件解析时统一转换格式

---

## 4. 最终架构设计

### 4.1 数据类型处理矩阵

| 数据类型 | 分类 | 缺口分析 | 元数据管理 | 下载策略 | 实施优先级 |
|---------|-----|---------|-----------|---------|-----------|
| STOCK | A | ✅ | ✅ | 缺口+增量 | ✅ 已完成 |
| INDEX_DAILY | A | ✅ | ✅ | 缺口+增量 | ✅ 已完成 |
| FUND_DATA | A | ✅ | ✅ | 缺口+增量 | ✅ 已完成 |
| STOCK_TECHNICAL | A | ✅ | ✅ | 缺口+增量 | ✅ 已完成 |
| DRAGON_TIGER_LIST | B | ❌ | ⚠️ 待建 | 全量+增量 | P1 |
| INSTITUTIONAL_FLOW | B | ❌ | ⚠️ 待建 | 全量+增量 | P1 |
| STOCK_FUNDAMENTAL | B | ❌ | ⚠️ 待建 | 全量+增量 | P1 |
| SHARE_CAPITAL | B | ❌ | ⚠️ 待建 | 全量+增量 | P2 |
| NEWS | B | ❌ | ⚠️ 待建 | 全量+增量 | P2 |
| POLICY | B | ❌ | ⚠️ 待建 | 全量+增量 | P2 |
| STOCK_BASIC | B | ❌ | ⚠️ 待建 | 每日全量 | P1 |
| MACRO | B | ❌ | ❌ | 暂不实施 | P3 |
| STOCK_MINUTE | B | ❌ | ❌ | 按需实施 | P3 |

---

### 4.2 元数据管理简化

**类型A（可计算缺口）**:
- ✅ 保持完整的symbol_index
- ✅ 记录start_date/end_date
- ✅ 用于缺口分析

**类型B（无法计算缺口）**:
- ⚠️ **简化元数据Schema**
- 只记录`last_updated`时间戳
- 不记录详细的start_date/end_date（因为无法准确计算缺口）

**简化后的Schema示例**（dragon_tiger_list.meta.json）:
```json
{
  "data_type": "dragon_tiger_list",
  "storage_mode": "date_based",
  "last_updated": "2025-10-20T15:00:00",
  "statistics": {
    "total_files": 2,
    "total_size_mb": 0.03,
    "date_range": {
      "earliest": "2025-08-18",
      "latest": "2025-09-17"
    }
  },
  "files": [
    "dragon_tiger_20250818.csv",
    "dragon_tiger_20250917.csv"
  ]
}
```

**优势**:
- ✅ 简单明了
- ✅ 无需复杂的缺口检测逻辑
- ✅ 只需记录"最后更新时间"

---

## 5. 实施路线图（简化版）

### Phase 1: 修复类型A数据（本周，2天）

**目标**: 解决日期格式不统一问题

- [ ] **Day 1**: 备份 + 删除不一致的元数据
  ```bash
  # 备份
  cp -r trad_data/unified/metadata trad_data/unified/metadata_backup

  # 删除问题元数据
  rm trad_data/unified/metadata/stock.meta.json
  rm trad_data/unified/metadata/stock_technical.meta.json
  ```

- [ ] **Day 2**: 运行一次下载任务，重建元数据
  ```bash
  # 触发下载（会自动刷新元数据）
  python -m zservices.jobs.unified_data_download_job

  # 验证日期格式统一
  jq '.symbol_index | to_entries | .[0:5] | .[].value | {start_date, end_date}' \
      trad_data/unified/metadata/stock.meta.json
  ```

**验收标准**: 所有日期格式为YYYY-MM-DD

---

### Phase 2: 实施类型B初次下载（下周，3天）

**目标**: 为类型B数据下载近3年全量数据

- [ ] **Day 1**: 编写初次全量下载脚本
  - 创建 `scripts/download_initial_3year_data.py`
  - 支持参数化选择数据类型

- [ ] **Day 2-3**: 执行全量下载
  ```bash
  # 下载龙虎榜
  python scripts/download_initial_3year_data.py \
      --data-types dragon_tiger_list,institutional_flow,stock_fundamental
  ```

- [ ] **创建简化的元数据**
  - 只记录last_updated和文件列表
  - 不需要symbol_index

**验收标准**:
- 3种数据类型有近3年数据
- 元数据文件存在并正确

---

### Phase 3: 实施每周全量刷新（2周后，2天）

**目标**: 防止每日更新遗漏数据

- [ ] **Day 1**: 编写每周刷新任务
  - 创建 `zservices/jobs/weekly_full_refresh_job.py`
  - 下载过去7天数据，强制覆盖

- [ ] **Day 2**: 配置定时任务
  - 添加到调度器
  - 设置每周日 00:00 执行

**验收标准**:
- 定时任务正常执行
- 能覆盖重复文件

---

### Phase 4: 验证和监控（持续）

- [ ] 监控每日自动更新是否正常
- [ ] 检查元数据是否自动刷新
- [ ] 验证"近3年数据下载"按钮功能

---

## 6. 总结

### 6.1 核心简化

1. ❌ **删除**: 事件驱动型缺口策略（过度设计）
2. ❌ **删除**: 静态数据分类（不存在）
3. ❌ **删除**: 3年数据归档清理（无必要）
4. ✅ **保留**: 类型A（可计算缺口）的现有架构
5. ✅ **新增**: 类型B（无法计算缺口）的简单策略

### 6.2 新的处理逻辑

**类型A（STOCK, INDEX, FUND, TECHNICAL）**:
```
缺口分析 → 增量下载 → 元数据更新
```

**类型B（DRAGON_TIGER, INSTITUTIONAL_FLOW等）**:
```
初次: 全量下载近3年
日常: 每日更新当日 + 每周全量刷新
```

### 6.3 关键收益

1. ✅ **简单实用** - 无需复杂的事件概率计算
2. ✅ **容错能力强** - 每周全量刷新防止遗漏
3. ✅ **数据量小** - 直接覆盖比缺口分析更高效
4. ✅ **易于维护** - 逻辑清晰，代码简单

---

**制定时间**: 2025-10-20 15:00
**版本**: v2.0（基于用户反馈简化）
**下次审查**: 完成Phase 2后
