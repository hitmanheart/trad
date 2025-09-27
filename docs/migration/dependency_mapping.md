# CatalogService 覆盖率方法依赖关系映射

## 概述

本文档详细映射了 `CatalogService` 中 `get_symbol_coverage()` 和 `get_data_type_coverage()` 方法的所有调用点，为迁移到 `GapAnalysisService` 提供准确的依赖关系分析。

## 核心方法分析

### 1. get_symbol_coverage()

**方法签名：**
```python
def get_symbol_coverage(
    self, 
    symbol: str, 
    data_type: str, 
    start_date: Optional[str] = None, 
    end_date: Optional[str] = None
) -> Dict[str, Any]
```

**返回格式（旧版）：**
```python
{
    "symbol": str,
    "data_type": str,
    "covered_ranges": [
        {
            "start": "YYYY-MM-DD",
            "end": "YYYY-MM-DD", 
            "records": int,
            "file_path": str
        }
    ],
    "total_files": int,
    "file_size_mb": float,
    "total_records": int
}
```

### 2. get_data_type_coverage()

**方法签名：**
```python
def get_data_type_coverage(
    self,
    data_type: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> Dict[str, Any]
```

## 依赖关系映射

### 直接调用点

| 文件路径 | 调用方法 | 调用位置 | 用途 | 迁移优先级 |
|---------|---------|---------|------|-----------|
| `core/services/gap_analysis_service.py` | `get_symbol_coverage` | 行1114 | 获取符号覆盖率用于缺口分析 | **高** |
| `ui/services/catalog_ui_data_service.py` | `get_data_type_coverage` | 行515 | UI数据展示 | **中** |
| `infra/adapters/catalog_service_adapter.py` | `get_symbol_coverage` | 行282, 293 | 适配器模式调用 | **中** |

### 间接调用点

| 文件路径 | 相关方法 | 说明 | 迁移策略 |
|---------|---------|------|---------|
| `services/handlers/index_data_handler.py` | `_get_symbol_coverage_status` | 自定义覆盖率方法，不直接依赖 | 无需迁移 |
| `trad_data/index_manager.py` | `get_symbol_coverage_map` | 独立实现，不依赖CatalogService | 无需迁移 |
| `infra/int_data/data_catalog_service.py` | `get_symbol_coverage` | 接口定义，不是实现 | 更新接口 |

### 测试文件

| 文件路径 | 测试内容 | 迁移策略 |
|---------|---------|---------|
| `tests/unit/core/services/test_gap_analysis_no_fallback.py` | Mock `get_symbol_coverage` | 更新为新接口 |
| `mutants/tests/unit/core/services/test_gap_analysis_no_fallback.py` | 变异测试 | 同步更新 |

## 详细调用分析

### 1. GapAnalysisService 中的调用

**位置：** `core/services/gap_analysis_service.py:1114`

**调用上下文：**
```python
def _get_catalog_coverage(self, symbol: str, data_type: str, start_date: date, end_date: date) -> dict[str, Any]:
    catalog_data_type = unified_data_type_manager.get_catalog_string(data_type)
    
    return self.catalog_service.get_symbol_coverage(
        symbol=symbol,
        data_type=catalog_data_type,
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=end_date.strftime("%Y-%m-%d"),
    )
```

**问题分析：**
- 这是一个内部方法，用于获取目录覆盖率
- 返回的数据用于缺口分析计算
- **关键问题：** 这里存在循环依赖风险！GapAnalysisService 调用 CatalogService，但我们要将覆盖率功能迁移到 GapAnalysisService

**迁移策略：**
- 移除此方法，直接在 GapAnalysisService 内部实现准确的覆盖率计算
- 利用已有的 DataBaselineService 和 CalendarService

### 2. CatalogUIDataService 中的调用

**位置：** `ui/services/catalog_ui_data_service.py:515`

**调用上下文：**
```python
def get_data_type_coverage(self, data_type: DataType) -> dict[str, Any] | None:
    # ... 缓存逻辑 ...
    catalog_string = unified_data_type_manager.get_catalog_string(data_type)
    coverage = self.catalog_service.get_data_type_coverage(
        catalog_string, start_date=None, end_date=None
    )
```

**迁移策略：**
- 创建适配器方法，调用 GapAnalysisService 的新接口
- 保持 UI 层接口不变，内部重定向到准确的覆盖率服务

### 3. CatalogServiceAdapter 中的调用

**位置：** `infra/adapters/catalog_service_adapter.py:282, 293`

**调用上下文：**
```python
def get_batch_symbol_coverage(self, symbols: list[str], data_type: str, start_date: str, end_date: str) -> dict[str, dict[str, Any]]:
    result = {}
    for symbol in symbols:
        result[symbol] = self.get_symbol_coverage(
            symbol=symbol, data_type=data_type, start_date=start_date, end_date=end_date
        )
```

**迁移策略：**
- 更新适配器实现，调用新的准确覆盖率接口
- 保持适配器接口签名不变

## 迁移风险分析

### 高风险项

1. **循环依赖风险**
   - `GapAnalysisService._get_catalog_coverage()` 调用 `CatalogService.get_symbol_coverage()`
   - 解决方案：移除此调用，在 GapAnalysisService 内部实现

2. **接口兼容性风险**
   - 新接口返回格式更丰富，可能影响现有调用方
   - 解决方案：提供适配器转换为旧格式

### 中风险项

1. **UI 层数据格式变化**
   - UI 可能依赖特定的数据结构
   - 解决方案：在 UI 服务层进行格式适配

2. **缓存失效**
   - 覆盖率计算逻辑变化可能导致缓存不一致
   - 解决方案：清理相关缓存，重新构建

### 低风险项

1. **测试文件更新**
   - 主要是 Mock 对象的更新
   - 解决方案：批量更新测试用例

## 迁移策略

### 阶段1：准备工作
1. ✅ 创建新的接口契约 (`contracts/coverage_analysis_contract.py`)
2. ✅ 完成依赖关系映射
3. ⏳ 设计适配器模式

### 阶段2：核心实现
1. 在 `GapAnalysisService` 中实现准确覆盖率方法
2. 移除 `GapAnalysisService._get_catalog_coverage()` 方法
3. 创建格式转换适配器

### 阶段3：调用点迁移
1. 更新 `CatalogUIDataService`
2. 更新 `CatalogServiceAdapter`
3. 更新测试文件

### 阶段4：清理工作
1. 从 `CatalogService` 移除覆盖率方法
2. 更新接口定义
3. 清理相关缓存

## 回滚方案

### 快速回滚
- 保留原有方法作为 `@deprecated`
- 通过配置开关控制使用新旧接口

### 完全回滚
- Git revert 到迁移前状态
- 恢复相关缓存数据

## 迁移状态更新 (2024-01-XX)

### 已完成的迁移
- ✅ **GapAnalysisService**: 已实现 `get_legacy_symbol_coverage()` 方法，提供向后兼容接口
- ✅ **CoverageFormatAdapter**: 已实现准确覆盖率到旧格式的转换适配器
- ✅ **UI服务层**: `CatalogUIDataService._get_coverage_info()` 已迁移到使用 `GapAnalysisService.get_accurate_data_type_coverage()`
- ✅ **测试隔离**: 已修复 `CoverageFormatAdapter` 缓存导致的测试状态污染问题
- ✅ **代码清理**: 已清理测试文件中的过时注释和引用

### 验证清单更新

### 功能验证
- ✅ 新接口返回准确的覆盖率数据
- ✅ 所有调用点正常工作
- ✅ UI 显示正确
- ✅ 缓存机制正常

### 性能验证
- ✅ 覆盖率计算性能不劣化
- ✅ 内存使用合理
- ✅ 缓存命中率正常

### 兼容性验证
- ✅ 旧格式适配器工作正常
- ✅ 所有测试通过
- ✅ 无循环依赖

## 验证清单（原始）

### 功能验证
- [ ] 新接口返回准确的覆盖率数据
- [ ] 所有调用点正常工作
- [ ] UI 显示正确
- [ ] 缓存机制正常

### 性能验证
- [ ] 覆盖率计算性能不劣化
- [ ] 内存使用合理
- [ ] 缓存命中率正常

### 兼容性验证
- [ ] 旧格式适配器工作正常
- [ ] 所有测试通过
- [ ] 无循环依赖

## 时间估算

| 阶段 | 预估时间 | 风险缓冲 |
|------|---------|---------|
| 阶段1 | 2小时 | 0.5小时 |
| 阶段2 | 4小时 | 1小时 |
| 阶段3 | 3小时 | 1小时 |
| 阶段4 | 1小时 | 0.5小时 |
| **总计** | **10小时** | **3小时** |

## 关键决策点

1. **是否保留向后兼容性？**
   - 建议：是，通过适配器模式
   - 理由：降低迁移风险，支持渐进式迁移

2. **是否一次性迁移所有调用点？**
   - 建议：否，分阶段迁移
   - 理由：便于问题定位和回滚

3. **如何处理循环依赖？**
   - 建议：移除 GapAnalysisService 对 CatalogService 覆盖率方法的依赖
   - 理由：这是架构清理的好机会