# 实现路线图

**创建日期**: 2025-10-19
**目标**: 完成新架构的下载功能实现

---

## 一、实现概览

基于设计文档，我们需要实现以下核心组件：

```
实现架构
├── Extension层（扩展层）
│   └── TushareDownloadHandler  # Tushare下载处理器
│
├── Core层（核心层）
│   ├── MetadataManager         # 元数据管理器
│   ├── GapDetector             # 缺口检测器
│   └── UnifiedDataDownloadCore # 统一下载核心（_download_single_symbol实现）
│
└── 测试验证
    └── 端到端测试
```

---

## 二、实现步骤

### 步骤1: 实现MetadataManager（基础设施）

**文件**: `zservices/data/core/metadata_manager.py`

**核心功能**:
- 元数据的增删改查（O(1)复杂度）
- 支持4种存储模式
- 持久化与缓存

**预计时间**: 已在METADATA_DESIGN.md中详细设计

### 步骤2: 实现GapDetector（缺口检测）

**文件**: `zservices/data/core/gap_detector.py`

**核心功能**:
- 4种缺口检测策略
- Gate决策逻辑
- 数据量与时间估算

**预计时间**: 已在GAP_DETECTION_DESIGN.md中详细设计

### 步骤3: 实现TushareDownloadHandler（Extension层）

**文件**: `zservices/data/extensions/tushare_download_handler.py`

**核心功能**:
- 从现有TushareLoader迁移下载逻辑
- 支持10种数据类型的下载
- 频率控制（480次/分钟）

**状态**: 🚧 进行中

### 步骤4: 完成UnifiedDataDownloadCore._download_single_symbol

**文件**: `zservices/data/core/unified_data_download_core.py`

**核心功能**:
- 统一下载入口
- 调用Extension层的Handler
- 元数据更新
- 错误处理与重试

**状态**: 🚧 进行中

### 步骤5: 端到端测试

**测试文件**: `tests/e2e/test_new_download_architecture.py`

**测试场景**:
1. 下载单个股票的日线数据
2. 下载多个股票（批量）
3. 增量更新
4. 缺口检测与修复
5. 退市股票处理

**状态**: ⏳ 待开始

---

## 三、关键文件清单

### 新增文件

```
zservices/data/
├── core/                                    # Core层（新增）
│   ├── __init__.py
│   ├── metadata_manager.py                 # 元数据管理器
│   ├── gap_detector.py                     # 缺口检测器
│   └── unified_data_download_core.py       # 核心下载逻辑（修改）
│
└── extensions/                              # Extension层（新增）
    ├── __init__.py
    └── tushare_download_handler.py         # Tushare下载处理器

docs/                                        # 设计文档（已创建）
├── DATA_CHARACTERISTICS_ANALYSIS.md        # 数据特征分析
├── UNIFIED_STORAGE_STRATEGY_DESIGN.md      # 存储策略设计
├── METADATA_DESIGN.md                      # 元数据设计
└── GAP_DETECTION_DESIGN.md                 # 缺口检测设计
```

### 修改文件

```
zservices/data/core/unified_data_download_core.py  # 实现_download_single_symbol
zservices/data/unified_download_service.py          # 调整以使用新Core层
```

---

## 四、实现优先级

### P0（核心功能，必须实现）

1. **MetadataManager**: 基础设施，所有功能依赖
2. **TushareDownloadHandler**: 下载逻辑迁移，核心功能
3. **UnifiedDataDownloadCore._download_single_symbol**: 统一入口

### P1（重要功能，尽快实现）

4. **GapDetector（策略A）**: 连续时间序列缺口检测（STOCK, INDEX_DAILY等）
5. **端到端测试**: 验证功能完整性

### P2（增强功能，后续实现）

6. **GapDetector（策略B/C/D）**: 其他数据类型的缺口检测
7. **性能优化**: 并行下载、缓存优化

---

## 五、实现要点

### 要点1: 复用现有TushareLoader

✅ **已有**: `trad_data/sources/tushare/tushare_loader.py`
- 已实现480次/分钟频率控制
- 已实现重试机制
- 已实现10种数据类型的下载方法

✅ **策略**: 在TushareDownloadHandler中复用，不重复造轮子

### 要点2: 元数据管理

✅ **设计**: METADATA_DESIGN.md已详细设计
- 支持4种存储模式
- O(1)查询复杂度
- 增量更新

✅ **实现**: 按设计实现MetadataManager类

### 要点3: 缺口检测

✅ **设计**: GAP_DETECTION_DESIGN.md已详细设计
- 4种检测策略
- Gate决策机制
- 精准估算

✅ **实现**: 先实现策略A（P0），后续再实现其他策略

### 要点4: 测试驱动

✅ **策略**: 边实现边测试
- 单元测试：测试各组件功能
- 集成测试：测试组件协作
- 端到端测试：测试完整流程

---

## 六、时间规划

| 任务 | 预计时间 | 状态 |
|------|---------|------|
| 1. MetadataManager实现 | 30分钟 | ⏳ |
| 2. TushareDownloadHandler实现 | 30分钟 | ⏳ |
| 3. UnifiedDataDownloadCore实现 | 20分钟 | ⏳ |
| 4. GapDetector（策略A）实现 | 30分钟 | ⏳ |
| 5. 端到端测试 | 20分钟 | ⏳ |
| **总计** | **~2小时** | |

---

## 七、验收标准

### 功能验收

✅ **必须通过的测试**:
1. 下载单个股票的STOCK数据（首次下载）
2. 下载单个股票的STOCK数据（增量更新）
3. 检测缺口（连续时间序列）
4. 元数据正确更新
5. 文件正确保存

### 性能验收

✅ **性能指标**:
- 单股票下载: < 1秒
- 元数据查询: < 0.1ms
- 缺口检测（5000股票）: < 10秒

### 代码质量验收

✅ **质量标准**:
- 所有公共方法有docstring
- 关键逻辑有注释
- 遵循设计文档
- 无明显性能问题

---

## 八、下一步行动

1. **立即开始**: 实现TushareDownloadHandler
   - 文件: `zservices/data/extensions/tushare_download_handler.py`
   - 基于: `trad_data/sources/tushare/tushare_loader.py`

2. **紧接着**: 实现MetadataManager
   - 文件: `zservices/data/core/metadata_manager.py`
   - 基于: METADATA_DESIGN.md

3. **然后**: 完成UnifiedDataDownloadCore._download_single_symbol
   - 文件: `zservices/data/core/unified_data_download_core.py`
   - 整合Handler和MetadataManager

4. **最后**: 端到端测试
   - 文件: `tests/e2e/test_new_download_architecture.py`
   - 验证完整流程

---

**文档版本**: v1.0
**创建日期**: 2025-10-19
**状态**: 实施中
