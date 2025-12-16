# 事件驱动型数据缺口分析策略设计

**文档版本**: v1.0
**创建日期**: 2025-10-20
**最后更新**: 2025-10-20
**作者**: Claude

---

## 📊 执行摘要

**问题定义**: 当前缺口分析系统主要针对**时间序列型数据**(如股票日线、指数日线)设计,这些数据在每个交易日都应该存在。但系统也包含**事件驱动型数据**(如龙虎榜、机构资金流、股东减持),这些数据只在事件发生时才产生。

**核心挑战**: 将"无事件"误判为"数据缺口",导致虚假的缺口报告。

**解决方案**: 设计差异化的缺口检测策略,为事件驱动型数据提供专用的检测逻辑。

---

## 1. 数据类型分类

### 1.1 时间序列型数据 (Continuous Time Series)

**特征**:
- 每个交易日都应该有数据
- 数据连续性要求高
- 缺口定义明确: 缺少的交易日

**包含数据类型**:
| 数据类型 | 说明 | 更新频率 | 存储模式 |
|---------|------|---------|---------|
| `STOCK` | 股票日线数据 | 每交易日 | symbol_based |
| `INDEX_DAILY` | 指数日线数据 | 每交易日 | symbol_based |
| `FUND_DATA` | 基金净值数据 | 每交易日 | symbol_based |
| `STOCK_TECHNICAL` | 技术指标数据 | 每交易日 | symbol_based |

**缺口检测策略**:
```python
# 伪代码示例
def detect_continuous_gaps(symbol, data_type, start_date, end_date):
    # 1. 获取应有的交易日列表
    expected_dates = get_trading_calendar(start_date, end_date)

    # 2. 获取已有的数据日期
    existing_dates = get_existing_dates(symbol, data_type)

    # 3. 找出缺失的交易日
    missing_dates = set(expected_dates) - set(existing_dates)

    # 4. 合并为缺口范围
    gaps = merge_consecutive_dates(missing_dates)

    return gaps
```

---

### 1.2 事件驱动型数据 (Event-Driven Data)

**特征**:
- 只在事件发生时才有数据
- 数据具有稀疏性和不规律性
- **不应将"无事件"判定为缺口**
- 更新频率不固定

**包含数据类型**:
| 数据类型 | 说明 | 事件触发条件 | 存储模式 | 典型频率 |
|---------|------|------------|---------|---------|
| `DRAGON_TIGER_LIST` | 龙虎榜数据 | 日涨跌幅≥7%(ST股5%) | symbol_based | 不定期 |
| `INSTITUTIONAL_FLOW` | 机构资金流 | 发生大宗交易 | symbol_based | 不定期 |
| `STOCK_FUNDAMENTAL` | 财务数据 | 财报发布 | symbol_based | 季度 |
| `SHARE_CAPITAL` | 股本结构 | 增发/回购/送转股 | symbol_based | 不定期 |
| `NEWS` | 新闻数据 | 有相关新闻发布 | event_based | 不定期 |
| `POLICY` | 政策数据 | 有政策发布 | event_based | 不定期 |

---

### 1.3 静态型数据 (Static/Slow-Changing Data)

**特征**:
- 数据几乎不变化
- 变化触发条件明确
- 只需要检查"最后更新时间"

**包含数据类型**:
| 数据类型 | 说明 | 更新触发条件 | 存储模式 | 典型频率 |
|---------|------|------------|---------|---------|
| `STOCK_BASIC` | 股票基本信息 | 上市/退市/更名 | global | 很少 |

---

## 2. 事件驱动型数据的缺口检测策略

### 2.1 策略A: 基于"最后更新时间"的检测

**核心思想**: 不检查"数据连续性",只检查"数据新鲜度"

**实施逻辑**:
```python
def detect_event_driven_gaps(symbol, data_type, start_date, end_date):
    """事件驱动型数据缺口检测

    核心原则:
    - 不检查每个交易日是否都有数据
    - 只检查"最后更新时间"是否过期
    - 如果最近X天没有更新,建议重新拉取
    """
    # 1. 获取元数据
    metadata = get_metadata(symbol, data_type)

    if not metadata:
        # 元数据不存在,建议首次下载
        return [GapInfo(
            symbol=symbol,
            data_type=data_type,
            start_date=start_date,
            end_date=end_date,
            gap_days=0,  # 不计入缺口天数
            priority="medium",
            metadata={
                "status": "no_metadata",
                "detection_method": "freshness_check",
                "reason": "元数据不存在,建议首次下载事件数据"
            }
        )]

    # 2. 检查最后更新时间
    last_updated = metadata.get("last_updated")
    if not last_updated:
        return []  # 无法判断,不报告缺口

    # 3. 判断是否过期
    staleness_threshold = get_staleness_threshold(data_type)
    days_since_update = (datetime.now() - last_updated).days

    if days_since_update > staleness_threshold:
        return [GapInfo(
            symbol=symbol,
            data_type=data_type,
            start_date=last_updated.strftime("%Y-%m-%d"),
            end_date=end_date,
            gap_days=days_since_update,
            priority=calculate_priority(days_since_update),
            metadata={
                "status": "stale_data",
                "detection_method": "freshness_check",
                "reason": f"数据已{days_since_update}天未更新,建议增量拉取",
                "last_updated": last_updated.isoformat()
            }
        )]

    # 4. 数据足够新鲜,无需更新
    return []
```

**数据新鲜度阈值配置**:
```python
STALENESS_THRESHOLDS = {
    "DRAGON_TIGER_LIST": 7,        # 7天未更新,建议重新拉取
    "INSTITUTIONAL_FLOW": 7,       # 7天未更新
    "STOCK_FUNDAMENTAL": 95,       # 一个季度(约95天)
    "SHARE_CAPITAL": 30,           # 一个月
    "NEWS": 1,                     # 新闻每天都应该更新
    "POLICY": 7,                   # 政策7天更新一次
    "STOCK_BASIC": 90,             # 静态数据,3个月更新一次即可
}
```

---

### 2.2 策略B: 基于"事件发生概率"的检测

**核心思想**: 根据历史事件频率,推断当前时间窗口应该有多少事件

**适用场景**: 龙虎榜、大宗交易等有一定规律性的事件

**实施逻辑**:
```python
def detect_event_probability_gaps(symbol, data_type, start_date, end_date):
    """基于事件概率的缺口检测

    原理:
    1. 统计历史上该标的的事件发生频率
    2. 根据频率推断当前窗口应该有的事件数量
    3. 如果实际事件数远低于期望,则认为可能有数据缺失
    """
    # 1. 获取历史事件频率
    historical_frequency = calculate_event_frequency(symbol, data_type)

    # 2. 计算当前时间窗口的期望事件数
    days_in_window = (end_date - start_date).days
    expected_events = historical_frequency * days_in_window

    # 3. 获取实际事件数
    actual_events = count_events(symbol, data_type, start_date, end_date)

    # 4. 判断是否存在异常
    if expected_events > 5 and actual_events < expected_events * 0.3:
        # 实际事件数远低于期望(低于30%),可能有数据缺失
        return [GapInfo(
            symbol=symbol,
            data_type=data_type,
            start_date=start_date,
            end_date=end_date,
            gap_days=0,
            priority="low",  # 优先级较低,因为只是"可能"缺失
            metadata={
                "status": "suspected_gap",
                "detection_method": "probability_check",
                "expected_events": expected_events,
                "actual_events": actual_events,
                "reason": f"历史平均{historical_frequency:.2f}次/天,期望{expected_events}次,实际{actual_events}次"
            }
        )]

    return []
```

---

### 2.3 策略C: 混合策略(推荐)

**核心思想**: 结合策略A和策略B,提供更全面的检测

**实施逻辑**:
```python
def detect_hybrid_gaps(symbol, data_type, start_date, end_date):
    """混合策略缺口检测

    优先级:
    1. 首先检查元数据新鲜度(策略A)
    2. 如果数据足够新鲜,进一步检查事件概率(策略B)
    """
    gaps = []

    # Step 1: 检查数据新鲜度
    freshness_gaps = detect_event_driven_gaps(symbol, data_type, start_date, end_date)
    if freshness_gaps:
        # 数据过期,直接返回,优先级高
        return freshness_gaps

    # Step 2: 数据足够新鲜,进一步检查事件概率
    probability_gaps = detect_event_probability_gaps(symbol, data_type, start_date, end_date)
    gaps.extend(probability_gaps)

    return gaps
```

---

## 3. 元数据结构扩展

### 3.1 事件驱动型数据的元数据

当前元数据结构:
```json
{
  "data_type": "dragon_tiger_list",
  "last_updated": "2025-10-20T10:30:00",
  "symbol_index": {
    "000001.SZ": {
      "start_date": "2022-10-20",  // 第一条事件日期
      "end_date": "2025-10-17",    // 最后一条事件日期
      "record_count": 15,          // 事件总数
      "file_size_kb": 5.2
    }
  }
}
```

**扩展建议**:
```json
{
  "data_type": "dragon_tiger_list",
  "last_updated": "2025-10-20T10:30:00",
  "data_category": "event_driven",  // ✅ 新增: 标记数据类别
  "update_strategy": "freshness",   // ✅ 新增: 更新策略标记
  "staleness_threshold_days": 7,    // ✅ 新增: 过期阈值
  "symbol_index": {
    "000001.SZ": {
      "start_date": "2022-10-20",
      "end_date": "2025-10-17",
      "record_count": 15,
      "file_size_kb": 5.2,
      "event_frequency": 0.05,      // ✅ 新增: 事件频率(次/天)
      "last_event_date": "2025-10-17",  // ✅ 新增: 最后一次事件日期
      "recent_3month_events": 3     // ✅ 新增: 近3个月事件数
    }
  }
}
```

---

## 4. 配置化设计

### 4.1 数据类型配置

在 `config/data_type_config.yaml` 中添加:

```yaml
data_types:
  # 时间序列型数据
  STOCK:
    category: "continuous_time_series"
    gap_detection_strategy: "calendar_based"
    update_frequency: "daily"

  INDEX_DAILY:
    category: "continuous_time_series"
    gap_detection_strategy: "calendar_based"
    update_frequency: "daily"

  # 事件驱动型数据
  DRAGON_TIGER_LIST:
    category: "event_driven"
    gap_detection_strategy: "freshness"  # 或 "hybrid"
    staleness_threshold_days: 7
    min_expected_frequency: 0.01  # 最小期望频率(次/天)

  INSTITUTIONAL_FLOW:
    category: "event_driven"
    gap_detection_strategy: "freshness"
    staleness_threshold_days: 7

  STOCK_FUNDAMENTAL:
    category: "event_driven"
    gap_detection_strategy: "freshness"
    staleness_threshold_days: 95  # 一个季度
    update_pattern: "quarterly"

  SHARE_CAPITAL:
    category: "event_driven"
    gap_detection_strategy: "freshness"
    staleness_threshold_days: 30

  # 静态型数据
  STOCK_BASIC:
    category: "static"
    gap_detection_strategy: "freshness"
    staleness_threshold_days: 90
    update_pattern: "rare"
```

---

## 5. 代码实现路径

### 5.1 修改 `GapAnalysisService`

**文件**: `zservices/data/gap_analysis_service.py`

```python
class GapAnalysisService(UnifiedBaseManager):

    def _detect_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        trace_id: str | None = None
    ) -> list[GapInfo]:
        """检测单个标的的缺口 - 支持多种数据类型"""

        # ✅ 新增: 根据数据类型选择检测策略
        data_category = self._get_data_category(data_type)

        if data_category == "continuous_time_series":
            # 时间序列型数据: 使用原有逻辑
            return self._detect_continuous_gaps(symbol, data_type, start_date, end_date, trace_id)

        elif data_category == "event_driven":
            # 事件驱动型数据: 使用新策略
            return self._detect_event_driven_gaps(symbol, data_type, start_date, end_date, trace_id)

        elif data_category == "static":
            # 静态型数据: 使用新鲜度检测
            return self._detect_static_data_gaps(symbol, data_type, start_date, end_date, trace_id)

        else:
            # 未知类别,使用默认策略(原有逻辑)
            return self._detect_continuous_gaps(symbol, data_type, start_date, end_date, trace_id)

    def _get_data_category(self, data_type: GapDataType) -> str:
        """获取数据类型的类别"""
        # 从配置中读取,或使用硬编码映射
        DATA_CATEGORY_MAP = {
            "stock": "continuous_time_series",
            "index_daily": "continuous_time_series",
            "fund_data": "continuous_time_series",
            "stock_technical": "continuous_time_series",
            "dragon_tiger_list": "event_driven",
            "institutional_flow": "event_driven",
            "stock_fundamental": "event_driven",
            "share_capital": "event_driven",
            "news": "event_driven",
            "policy": "event_driven",
            "stock_basic": "static",
        }
        return DATA_CATEGORY_MAP.get(data_type.value, "continuous_time_series")

    def _detect_event_driven_gaps(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        trace_id: str | None = None
    ) -> list[GapInfo]:
        """事件驱动型数据的缺口检测"""
        # 实现策略A或策略C
        pass
```

---

## 6. 影响评估

### 6.1 正面影响

1. **消除虚假缺口**: 不再将"无事件"误判为缺口
2. **降低存储和网络开销**: 避免下载不存在的事件数据
3. **提高缺口分析准确性**: 真实反映数据完整性
4. **优化下载策略**: 根据数据新鲜度智能决策

### 6.2 实施复杂度

- **配置扩展**: 需要为每种数据类型定义类别和阈值
- **元数据增强**: 需要在元数据中记录更多统计信息
- **代码改造**: 需要重构 `_detect_symbol_gaps` 方法
- **测试覆盖**: 需要为新策略编写单元测试和集成测试

---

## 7. 实施计划

### Phase 1: 基础配置(1天)
- [ ] 在 `data_type_config.yaml` 中添加数据类别配置
- [ ] 定义各数据类型的过期阈值
- [ ] 更新 `DataType` 枚举,添加类别查询方法

### Phase 2: 策略实现(2天)
- [ ] 实现 `_detect_event_driven_gaps` (策略A)
- [ ] 实现 `_detect_static_data_gaps` (策略A简化版)
- [ ] 重构 `_detect_symbol_gaps`,添加策略路由

### Phase 3: 元数据增强(1天)
- [ ] 扩展元数据结构,添加事件频率等字段
- [ ] 修改 MetadataManager,计算并保存事件统计

### Phase 4: 测试验证(2天)
- [ ] 单元测试: 各检测策略的正确性
- [ ] 集成测试: 端到端缺口分析流程
- [ ] 回归测试: 确保时间序列型数据不受影响

### Phase 5: 文档和监控(1天)
- [ ] 更新用户文档,说明新的缺口检测逻辑
- [ ] 添加监控指标,跟踪各策略的使用情况
- [ ] 编写运维手册,说明配置调整方法

---

## 8. 风险与缓解

| 风险 | 影响 | 概率 | 缓解措施 |
|-----|------|------|---------|
| 新鲜度阈值设置不合理 | 高 | 中 | 通过回测确定合理阈值,支持配置化调整 |
| 事件频率计算不准确 | 中 | 中 | 提供降级方案,只使用新鲜度检测 |
| 影响现有时间序列型数据 | 高 | 低 | 完整的回归测试,保持向后兼容 |
| 元数据格式变更影响旧系统 | 中 | 低 | 采用增量扩展,保持字段兼容 |

---

## 9. 总结

**核心要点**:
1. ✅ 差异化缺口检测策略: 根据数据类别选择不同检测逻辑
2. ✅ 配置化设计: 支持灵活调整阈值和策略
3. ✅ 元数据增强: 记录更多统计信息以支持智能检测
4. ✅ 渐进式实施: 分5个阶段逐步完成,风险可控

**关键收益**:
- 消除42,085个虚假缺口中与事件驱动型数据相关的部分
- 提高缺口分析的准确性和可信度
- 优化下载策略,节省存储和网络资源
- 为未来支持更多数据类型提供框架

---

**文档版本**: v1.0
**维护者**: 数据基础设施团队
**最后更新**: 2025-10-20
