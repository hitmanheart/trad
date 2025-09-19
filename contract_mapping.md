# Contract Mapping: analyze_gaps_for_download → GapAnalysisService.analyze_gaps

## 概述
本文档定义了从 `UnifiedDataStatusService.analyze_gaps_for_download` 到 `GapAnalysisService.analyze_gaps` 的契约映射关系，确保重构过程中的参数兼容性和返回值一致性。

## 方法签名对比

### 原方法（测试中期望的）
```python
def analyze_gaps_for_download(
    self,
    symbols: list[str],
    data_type: str = "stock",
    use_full_market: bool = False,
    trace_id: str | None = None
) -> UnifiedGapAnalysisResult
```

### 目标方法（GapAnalysisService）
```python
def analyze_gaps(
    self,
    symbols: list[str] | None = None,
    data_type: GapDataType = GapDataType.STOCK_DAILY,
    use_full_market: bool = True,
    force_refresh: bool = False,
    trace_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> UnifiedGapAnalysisResult
```

## 参数映射表

| 原参数 | 目标参数 | 映射规则 | 默认值变化 | 备注 |
|--------|----------|----------|------------|------|
| `symbols` | `symbols` | 直接映射 | 无 | 类型兼容 |
| `data_type` | `data_type` | 需要转换 | "stock" → GapDataType.STOCK_DAILY | 使用DATA_TYPE_MAPPING |
| `use_full_market` | `use_full_market` | 直接映射 | False → True | 默认值不同，需保持原值 |
| `trace_id` | `trace_id` | 直接映射 | 无 | 完全兼容 |
| - | `force_refresh` | 固定值 | False | 新增参数，使用默认值 |
| - | `start_date` | 固定值 | None | 新增参数，使用默认值 |
| - | `end_date` | 固定值 | None | 新增参数，使用默认值 |

## 数据类型转换映射

```python
DATA_TYPE_MAPPING = {
    "stock": "STOCK_DAILY",
    "stock_daily": "STOCK_DAILY",
    "fund": "FUND_DATA",
    "fund_data": "FUND_DATA"
}
```

## 返回值映射

### 原返回值结构（测试期望）
```python
result.status_info.status_level  # DataStatusLevel枚举
result.status_info.data_consistency  # 数据一致性信息
result.trace_id  # 追踪ID
```

### 目标返回值结构（GapAnalysisService）
```python
result.gate_decision  # GateDecision枚举 → 需映射到status_level
result.diagnosis  # 诊断信息 → 需映射到data_consistency
result.trace_id  # 追踪ID（直接兼容）
```

## 状态级别映射

| GateDecision | DataStatusLevel | 映射逻辑 |
|--------------|-----------------|----------|
| PASS | GOOD | 无缺口或轻微缺口 |
| WARNING | WARNING | 有缺口但可接受 |
| BLOCK | ERROR | 严重缺口，阻止操作 |

## 实现策略

### 方案A：适配器方法（推荐）
在 `UnifiedDataStatusService` 中添加适配器方法：

```python
def analyze_gaps_for_download(
    self,
    symbols: list[str],
    data_type: str = "stock",
    use_full_market: bool = False,
    trace_id: str | None = None
) -> UnifiedGapAnalysisResult:
    """适配器方法：将调用转发到GapAnalysisService.analyze_gaps"""

    # 1. 参数转换
    from core.interfaces.i_gap_analysis_service import GapDataType
    gap_data_type = GapDataType[self.DATA_TYPE_MAPPING.get(data_type, "STOCK_DAILY")]

    # 2. 调用目标方法
    gap_result = self.gap_analysis_service.analyze_gaps(
        symbols=symbols,
        data_type=gap_data_type,
        use_full_market=use_full_market,
        trace_id=trace_id
    )

    # 3. 返回值转换
    return self._convert_gap_result_to_unified_format(gap_result)
```

### 方案B：测试重构（备选）
直接修改测试代码调用 `GapAnalysisService.analyze_gaps`：

```python
# 原测试代码
result = self.unified_service.analyze_gaps_for_download(
    symbols=symbols, data_type="stock", use_full_market=False
)

# 重构后测试代码  
result = self.gap_service.analyze_gaps(
    symbols=symbols,
    data_type=GapDataType.STOCK_DAILY,
    use_full_market=False
)
```

## 风险评估

### 兼容性风险
- **低风险**：参数类型基本兼容，主要是枚举转换
- **中风险**：默认值差异（use_full_market: False vs True）
- **低风险**：返回值结构需要映射，但字段齐全

### 迁移路径
1. **Phase 1**：实现适配器方法，保持测试不变
2. **Phase 2**：逐步重构测试代码使用新接口
3. **Phase 3**：标记适配器方法为 @deprecated
4. **Phase 4**：在N个版本后移除适配器方法

## 测试验证清单

### 单元测试
- [ ] 参数转换正确性
- [ ] 返回值映射完整性  
- [ ] 错误处理兼容性
- [ ] 默认值行为一致性

### 集成测试
- [ ] 端到端流程验证
- [ ] 缓存行为一致性
- [ ] 审计日志完整性
- [ ] 性能基准对比

### 契约测试
- [ ] 输入边界值测试
- [ ] 输出格式验证
- [ ] 异常场景处理
- [ ] 向后兼容性验证

## 回滚方案

### 配置开关
```python
# 环境变量控制
USE_LEGACY_GAP_ANALYSIS = os.getenv('USE_LEGACY_GAP_ANALYSIS', 'false')

if USE_LEGACY_GAP_ANALYSIS.lower() == 'true':
    # 使用原有实现
    return self._legacy_analyze_gaps_for_download(...)
else:
    # 使用新的适配器实现
    return self._adapter_analyze_gaps_for_download(...)
```

### 数据库回滚
- 保留原有方法实现作为备份
- 通过feature flag控制切换
- 监控关键指标，异常时自动回滚

## 审计要求

### 变更日志
- 记录所有参数转换操作
- 追踪返回值映射过程
- 监控性能影响

### 审计字段
```python
audit_logger.log(
    stage="rebalance_signals",
    event="gap_analysis_adapter_call",
    data={
        "before": {"method": "analyze_gaps_for_download", "params": ...},
        "after": {"method": "analyze_gaps", "params": ...},
        "mapping_applied": True,
        "performance_ms": elapsed_time
    },
    trace_id=trace_id
)
```
