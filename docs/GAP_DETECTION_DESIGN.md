# 缺口检测与计算逻辑设计

**设计日期**: 2025-10-19
**基于文档**:
- DATA_CHARACTERISTICS_ANALYSIS.md（数据特征分析）
- UNIFIED_STORAGE_STRATEGY_DESIGN.md（存储策略设计）
- METADATA_DESIGN.md（元数据设计）

**设计目标**:
- 支持10种数据类型的差异化缺口检测
- 区分"数据未下载" vs "当日无数据"
- 支持停牌、退市等特殊情况处理
- 高性能、可扩展

---

## 一、缺口检测策略分类

根据数据特征分析，10种数据类型需要4种不同的缺口检测策略：

### 1.1 策略A：连续时间序列缺口检测

**适用数据类型**:
- STOCK（股票日线数据）
- INDEX_DAILY（指数日线数据）
- STOCK_TECHNICAL（技术指标数据）
- STOCK_FUNDAMENTAL（基本面指标数据）

**特点**:
- 严格按交易日历检测缺失日期
- 需要排除停牌日期
- 需要处理退市股票

### 1.2 策略B：按日期分文件缺口检测

**适用数据类型**:
- FUND_DATA（资金流数据）
- DRAGON_TIGER_LIST（龙虎榜数据）

**特点**:
- 检测缺失日期文件
- 需要区分"未下载" vs "当日无数据"
- 龙虎榜当日无上榜股票是正常情况

### 1.3 策略C：版本新鲜度检测

**适用数据类型**:
- STOCK_BASIC（股票基本信息）

**特点**:
- 不使用传统缺口检测
- 检查版本是否过期（超过7天）
- 建议定期更新而非按日更新

### 1.4 策略D：事件驱动检测

**适用数据类型**:
- INSTITUTIONAL_FLOW（机构资金流数据）
- SHARE_CAPITAL（股本结构数据）
- ENHANCED_MONEY_FLOW（增强资金流数据）

**特点**:
- 不使用传统缺口检测
- 按需检查是否有新事件
- 无事件是正常情况

---

## 二、缺口数据结构定义

### 2.1 Gap对象

```python
from dataclasses import dataclass
from datetime import date
from enum import Enum

class GapType(Enum):
    """缺口类型"""
    MISSING_DATA = "missing_data"        # 数据缺失
    NO_DATA_AVAILABLE = "no_data"        # 当日无数据（正常）
    SUSPENDED = "suspended"              # 停牌
    DELISTED = "delisted"                # 已退市
    VERSION_OUTDATED = "version_outdated"  # 版本过期
    EVENT_PENDING = "event_pending"      # 待检查事件

class GapPriority(Enum):
    """缺口优先级"""
    HIGH = "high"      # 高优先级（核心数据缺失）
    MEDIUM = "medium"  # 中优先级（增强数据缺失）
    LOW = "low"        # 低优先级（事件数据）
    INFO = "info"      # 信息级别（无数据是正常情况）

@dataclass
class DataGap:
    """数据缺口"""
    data_type: str              # 数据类型（如 "STOCK"）
    symbol: str                 # 标的代码（或日期）
    start_date: str             # 缺口起始日期
    end_date: str               # 缺口结束日期
    gap_days: int               # 缺口天数
    gap_type: GapType           # 缺口类型
    priority: GapPriority       # 优先级
    estimated_volume_mb: float  # 预估数据量（MB）
    estimated_time_minutes: float  # 预估下载时间（分钟）
    reason: str                 # 缺口原因
    suggestion: str             # 建议操作

    def to_dict(self) -> dict:
        return {
            "data_type": self.data_type,
            "symbol": self.symbol,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "gap_days": self.gap_days,
            "gap_type": self.gap_type.value,
            "priority": self.priority.value,
            "estimated_volume_mb": self.estimated_volume_mb,
            "estimated_time_minutes": self.estimated_time_minutes,
            "reason": self.reason,
            "suggestion": self.suggestion,
        }
```

### 2.2 GapAnalysisResult对象

```python
@dataclass
class GapAnalysisResult:
    """缺口分析结果"""
    data_type: str                   # 数据类型
    total_symbols: int               # 总标的数
    total_gaps: int                  # 总缺口数
    gaps: List[DataGap]              # 缺口列表
    estimated_volume_mb: float       # 预估总数据量
    estimated_time_minutes: float    # 预估总下载时间
    gate_decision: GateDecision      # Gate决策
    gate_message: str                # Gate消息

class GateDecision(Enum):
    """Gate决策"""
    PASS = "pass"      # 通过（缺口少，可直接下载）
    WARN = "warn"      # 警告（缺口较多，建议确认）
    BLOCK = "block"    # 阻塞（缺口过多，建议检查）
```

---

## 三、策略A：连续时间序列缺口检测

### 3.1 核心逻辑

```python
def detect_gaps_for_continuous_series(
    data_type: DataType,
    symbol: str,
    start_date: str,
    end_date: str,
    metadata_manager: MetadataManager
) -> List[DataGap]:
    """检测连续时间序列数据的缺口

    Args:
        data_type: 数据类型
        symbol: 标的代码
        start_date: 检测起始日期
        end_date: 检测结束日期
        metadata_manager: 元数据管理器

    Returns:
        缺口列表
    """
    gaps = []

    # 1. 获取交易日历
    trading_calendar = get_trading_calendar(start_date, end_date)

    # 2. 获取已有数据日期
    metadata = metadata_manager.get_metadata(data_type, symbol)

    if not metadata:
        # 无元数据：全部缺失
        gap_days = len(trading_calendar)
        gaps.append(DataGap(
            data_type=data_type.value,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            gap_days=gap_days,
            gap_type=GapType.MISSING_DATA,
            priority=GapPriority.HIGH,
            estimated_volume_mb=estimate_volume(data_type, gap_days),
            estimated_time_minutes=estimate_time(data_type, gap_days),
            reason="首次下载",
            suggestion="建议下载全部数据"
        ))
        return gaps

    # 3. 读取现有数据日期
    existing_dates = get_existing_dates_from_file(metadata["file_path"])

    # 4. 检查退市状态
    if metadata.get("is_delisted"):
        delist_date = metadata.get("delist_date")
        # 退市股票：检测范围截止到退市日期
        trading_calendar = [d for d in trading_calendar if d <= delist_date]

    # 5. 检测缺失日期
    for trade_date in trading_calendar:
        if trade_date not in existing_dates:
            # 检查是否停牌
            if is_suspended(symbol, trade_date):
                # 停牌不算缺口
                continue

            # 查找连续缺口
            gap_start = trade_date
            gap_end = trade_date

            while gap_end in trading_calendar:
                next_date = get_next_trading_date(gap_end)
                if next_date not in existing_dates and not is_suspended(symbol, next_date):
                    gap_end = next_date
                else:
                    break

            # 创建缺口对象
            gap_days = count_trading_days(gap_start, gap_end)
            gaps.append(DataGap(
                data_type=data_type.value,
                symbol=symbol,
                start_date=gap_start,
                end_date=gap_end,
                gap_days=gap_days,
                gap_type=GapType.MISSING_DATA,
                priority=_determine_priority(data_type),
                estimated_volume_mb=estimate_volume(data_type, gap_days),
                estimated_time_minutes=estimate_time(data_type, gap_days),
                reason=f"缺失{gap_days}个交易日数据",
                suggestion="建议下载补全"
            ))

    return gaps
```

### 3.2 停牌检测

```python
def is_suspended(symbol: str, trade_date: str) -> bool:
    """检查某日是否停牌"""
    # 方法1: 使用Tushare停牌信息API
    try:
        suspend_df = tushare_loader.pro.suspend(
            ts_code=symbol,
            start_date=trade_date,
            end_date=trade_date
        )
        return not suspend_df.empty
    except Exception as e:
        logger.warning(f"停牌检测失败: {symbol} {trade_date}: {e}")
        return False

    # 方法2: 基于历史数据判断（备用方案）
    # 如果某日交易量为0且无价格变化，可能是停牌
```

### 3.3 退市处理

```python
def handle_delisted_stock(symbol: str, gaps: List[DataGap]) -> List[DataGap]:
    """处理退市股票的缺口"""
    # 1. 获取退市日期
    stock_basic = load_stock_basic()
    delist_info = stock_basic[stock_basic["symbol"] == symbol]

    if delist_info.empty:
        return gaps

    delist_date = delist_info["delist_date"].iloc[0]

    # 2. 过滤退市后的缺口
    filtered_gaps = []
    for gap in gaps:
        if gap.start_date > delist_date:
            # 修改缺口类型为"已退市"
            gap.gap_type = GapType.DELISTED
            gap.priority = GapPriority.INFO
            gap.suggestion = "股票已退市，无需下载后续数据"
        filtered_gaps.append(gap)

    return filtered_gaps
```

---

## 四、策略B：按日期分文件缺口检测

### 4.1 核心逻辑

```python
def detect_gaps_for_date_based_data(
    data_type: DataType,
    start_date: str,
    end_date: str,
    metadata_manager: MetadataManager
) -> List[DataGap]:
    """检测按日期分文件数据的缺口

    Args:
        data_type: 数据类型
        start_date: 检测起始日期
        end_date: 检测结束日期
        metadata_manager: 元数据管理器

    Returns:
        缺口列表
    """
    gaps = []

    # 1. 获取交易日历
    trading_calendar = get_trading_calendar(start_date, end_date)

    # 2. 获取已下载日期
    metadata_manager.load(data_type)
    date_index = metadata_manager._cache[data_type.value].get("date_index", {})

    # 3. 检测缺失日期
    for trade_date in trading_calendar:
        meta = date_index.get(trade_date)

        if not meta or not meta.get("downloaded"):
            # 数据未下载
            gaps.append(DataGap(
                data_type=data_type.value,
                symbol=trade_date,  # 日期作为key
                start_date=trade_date,
                end_date=trade_date,
                gap_days=1,
                gap_type=GapType.MISSING_DATA,
                priority=_determine_priority(data_type),
                estimated_volume_mb=estimate_volume(data_type, 1),
                estimated_time_minutes=estimate_time(data_type, 1),
                reason="数据未下载",
                suggestion="建议下载"
            ))

        elif meta.get("record_count") == 0:
            # 已尝试下载，但无数据（可能是正常情况）
            if data_type == DataType.DRAGON_TIGER_LIST:
                # 龙虎榜无数据是正常情况
                gap_type = GapType.NO_DATA_AVAILABLE
                priority = GapPriority.INFO
                reason = "当日无股票上榜（正常）"
            else:
                # 其他数据类型无数据可能是异常
                gap_type = GapType.NO_DATA_AVAILABLE
                priority = GapPriority.MEDIUM
                reason = "API返回空数据，可能是数据源问题"

            gaps.append(DataGap(
                data_type=data_type.value,
                symbol=trade_date,
                start_date=trade_date,
                end_date=trade_date,
                gap_days=1,
                gap_type=gap_type,
                priority=priority,
                estimated_volume_mb=0,
                estimated_time_minutes=0,
                reason=reason,
                suggestion="无需操作" if gap_type == GapType.NO_DATA_AVAILABLE else "建议重试下载"
            ))

    return gaps
```

---

## 五、策略C：版本新鲜度检测

### 5.1 核心逻辑

```python
def detect_version_freshness(
    data_type: DataType,
    metadata_manager: MetadataManager
) -> List[DataGap]:
    """检测全局单文件版本新鲜度

    Args:
        data_type: 数据类型（如 STOCK_BASIC）
        metadata_manager: 元数据管理器

    Returns:
        缺口列表（如果版本过期）
    """
    gaps = []

    # 1. 获取最新版本
    metadata_manager.load(data_type)
    metadata = metadata_manager._cache[data_type.value]
    version_index = metadata.get("version_index", {})

    if not version_index:
        # 无版本：首次下载
        gaps.append(DataGap(
            data_type=data_type.value,
            symbol="global",
            start_date=datetime.now().strftime("%Y%m%d"),
            end_date=datetime.now().strftime("%Y%m%d"),
            gap_days=1,
            gap_type=GapType.MISSING_DATA,
            priority=GapPriority.HIGH,
            estimated_volume_mb=estimate_volume(data_type, 1),
            estimated_time_minutes=estimate_time(data_type, 1),
            reason="首次下载全局数据",
            suggestion="建议立即下载"
        ))
        return gaps

    # 2. 获取最新版本日期
    latest_version = max(version_index.keys())
    latest_version_date = datetime.strptime(latest_version, "%Y%m%d")

    # 3. 检查是否过期（超过7天）
    days_old = (datetime.now() - latest_version_date).days

    if days_old > 7:
        gaps.append(DataGap(
            data_type=data_type.value,
            symbol="global",
            start_date=latest_version,
            end_date=datetime.now().strftime("%Y%m%d"),
            gap_days=days_old,
            gap_type=GapType.VERSION_OUTDATED,
            priority=GapPriority.MEDIUM,
            estimated_volume_mb=estimate_volume(data_type, 1),
            estimated_time_minutes=estimate_time(data_type, 1),
            reason=f"版本过期{days_old}天",
            suggestion="建议更新到最新版本"
        ))

    return gaps
```

---

## 六、策略D：事件驱动检测

### 6.1 核心逻辑

```python
def detect_event_based_updates(
    data_type: DataType,
    symbol: str,
    metadata_manager: MetadataManager
) -> List[DataGap]:
    """检测事件驱动数据是否需要更新

    Args:
        data_type: 数据类型
        symbol: 标的代码
        metadata_manager: 元数据管理器

    Returns:
        缺口列表（如果需要检查新事件）
    """
    gaps = []

    # 1. 获取元数据
    metadata = metadata_manager.get_metadata(data_type, symbol)

    if not metadata:
        # 无元数据：首次检查
        gaps.append(DataGap(
            data_type=data_type.value,
            symbol=symbol,
            start_date="20200101",  # 从较早日期开始
            end_date=datetime.now().strftime("%Y%m%d"),
            gap_days=0,
            gap_type=GapType.EVENT_PENDING,
            priority=GapPriority.LOW,
            estimated_volume_mb=estimate_volume(data_type, 1),
            estimated_time_minutes=estimate_time(data_type, 1),
            reason="首次检查事件数据",
            suggestion="建议查询是否有历史事件"
        ))
        return gaps

    # 2. 检查最后检查时间
    last_checked = metadata.get("last_checked")
    if last_checked:
        last_checked_date = datetime.fromisoformat(last_checked)
        days_since_check = (datetime.now() - last_checked_date).days

        if days_since_check < 1:
            # 近期已检查，无需重复
            return gaps

    # 3. 需要检查新事件
    last_ann_date = metadata.get("last_ann_date", "20200101")
    gaps.append(DataGap(
        data_type=data_type.value,
        symbol=symbol,
        start_date=last_ann_date,
        end_date=datetime.now().strftime("%Y%m%d"),
        gap_days=0,
        gap_type=GapType.EVENT_PENDING,
        priority=GapPriority.LOW,
        estimated_volume_mb=0,  # 事件数据量不确定
        estimated_time_minutes=estimate_time(data_type, 1),
        reason="定期检查新事件",
        suggestion="查询API是否有新公告"
    ))

    return gaps
```

---

## 七、数据量与时间估算

### 7.1 估算参数配置

```python
# 基于真实数据的估算参数
ESTIMATION_PARAMS = {
    DataType.STOCK: {
        "avg_size_per_day_kb": 0.086,  # 5.1KB / 59天 ≈ 0.086KB/天
        "avg_time_per_symbol_ms": 78,  # 基于实测
    },
    DataType.INDEX_DAILY: {
        "avg_size_per_day_kb": 0.119,  # 7KB / 59天
        "avg_time_per_symbol_ms": 70,
    },
    DataType.FUND_DATA: {
        "avg_size_per_day_kb": 730,  # 每日一个文件
        "avg_time_per_date_ms": 100,
    },
    DataType.DRAGON_TIGER_LIST: {
        "avg_size_per_day_kb": 15,  # 每日约15KB
        "avg_time_per_date_ms": 50,
    },
    DataType.STOCK_TECHNICAL: {
        "avg_size_per_day_kb": 0.271,  # 16KB / 59天
        "avg_time_per_symbol_ms": 80,
    },
    DataType.STOCK_FUNDAMENTAL: {
        "avg_size_per_day_kb": 0.136,  # 8KB / 59天
        "avg_time_per_symbol_ms": 75,
    },
    DataType.STOCK_BASIC: {
        "avg_size_per_version_kb": 400,  # 全局文件
        "avg_time_per_download_ms": 100,
    },
    DataType.SHARE_CAPITAL: {
        "avg_size_per_symbol_kb": 20,  # 平均大小
        "avg_time_per_symbol_ms": 90,
    },
}
```

### 7.2 估算函数

```python
def estimate_volume(data_type: DataType, gap_days: int, symbols_count: int = 1) -> float:
    """估算数据量（MB）

    Args:
        data_type: 数据类型
        gap_days: 缺口天数
        symbols_count: 标的数量

    Returns:
        数据量（MB）
    """
    params = ESTIMATION_PARAMS.get(data_type, {})

    if data_type in [DataType.STOCK, DataType.INDEX_DAILY, DataType.STOCK_TECHNICAL, DataType.STOCK_FUNDAMENTAL]:
        # 按标的分文件
        size_kb = params.get("avg_size_per_day_kb", 0.1) * gap_days * symbols_count
    elif data_type in [DataType.FUND_DATA, DataType.DRAGON_TIGER_LIST]:
        # 按日期分文件
        size_kb = params.get("avg_size_per_day_kb", 100) * gap_days
    elif data_type == DataType.STOCK_BASIC:
        # 全局单文件
        size_kb = params.get("avg_size_per_version_kb", 400)
    else:
        # 事件驱动
        size_kb = params.get("avg_size_per_symbol_kb", 20) * symbols_count

    return round(size_kb / 1024, 2)  # 转换为MB


def estimate_time(data_type: DataType, gap_days: int, symbols_count: int = 1) -> float:
    """估算下载时间（分钟）

    考虑因素：
    1. API调用次数
    2. 频率限制（480次/分钟）
    3. 网络延迟

    Returns:
        时间（分钟）
    """
    params = ESTIMATION_PARAMS.get(data_type, {})

    if data_type in [DataType.STOCK, DataType.INDEX_DAILY, DataType.STOCK_TECHNICAL, DataType.STOCK_FUNDAMENTAL]:
        # 按标的分文件：每个标的1次API调用
        api_calls = symbols_count
        time_ms = params.get("avg_time_per_symbol_ms", 80) * symbols_count
    elif data_type in [DataType.FUND_DATA, DataType.DRAGON_TIGER_LIST]:
        # 按日期分文件：每个日期1次API调用
        api_calls = gap_days
        time_ms = params.get("avg_time_per_date_ms", 100) * gap_days
    elif data_type == DataType.STOCK_BASIC:
        # 全局单文件：1次API调用
        api_calls = 1
        time_ms = params.get("avg_time_per_download_ms", 100)
    else:
        # 事件驱动：每个标的1次API调用
        api_calls = symbols_count
        time_ms = params.get("avg_time_per_symbol_ms", 90) * symbols_count

    # 考虑频率限制（480次/分钟 = 0.125秒/次）
    rate_limit_time_ms = api_calls * 125

    # 取较大值（实际时间 vs 频率限制时间）
    total_time_ms = max(time_ms, rate_limit_time_ms)

    return round(total_time_ms / 60000, 2)  # 转换为分钟
```

---

## 八、Gate决策逻辑

### 8.1 Gate阈值配置

```python
GATE_THRESHOLDS = {
    "total_gaps_warn": 1000,        # 总缺口数警告阈值
    "total_gaps_block": 5000,       # 总缺口数阻塞阈值
    "total_time_warn_minutes": 30,  # 总时间警告阈值（分钟）
    "total_time_block_minutes": 120,  # 总时间阻塞阈值（分钟）
    "total_volume_warn_mb": 500,    # 总数据量警告阈值（MB）
    "total_volume_block_mb": 2000,  # 总数据量阻塞阈值（MB）
}
```

### 8.2 Gate决策函数

```python
def make_gate_decision(result: GapAnalysisResult) -> tuple[GateDecision, str]:
    """做出Gate决策

    Args:
        result: 缺口分析结果

    Returns:
        (决策, 消息)
    """
    # 1. 检查总缺口数
    if result.total_gaps >= GATE_THRESHOLDS["total_gaps_block"]:
        return (
            GateDecision.BLOCK,
            f"缺口过多（{result.total_gaps}个），建议检查数据完整性后再下载"
        )
    elif result.total_gaps >= GATE_THRESHOLDS["total_gaps_warn"]:
        return (
            GateDecision.WARN,
            f"缺口较多（{result.total_gaps}个），预计耗时{result.estimated_time_minutes:.1f}分钟"
        )

    # 2. 检查总时间
    if result.estimated_time_minutes >= GATE_THRESHOLDS["total_time_block_minutes"]:
        return (
            GateDecision.BLOCK,
            f"预计耗时过长（{result.estimated_time_minutes:.1f}分钟），建议分批下载"
        )
    elif result.estimated_time_minutes >= GATE_THRESHOLDS["total_time_warn_minutes"]:
        return (
            GateDecision.WARN,
            f"预计耗时{result.estimated_time_minutes:.1f}分钟，请确认是否继续"
        )

    # 3. 检查总数据量
    if result.estimated_volume_mb >= GATE_THRESHOLDS["total_volume_block_mb"]:
        return (
            GateDecision.BLOCK,
            f"数据量过大（{result.estimated_volume_mb:.1f}MB），建议检查磁盘空间"
        )
    elif result.estimated_volume_mb >= GATE_THRESHOLDS["total_volume_warn_mb"]:
        return (
            GateDecision.WARN,
            f"数据量较大（{result.estimated_volume_mb:.1f}MB），请确认磁盘空间充足"
        )

    # 4. 通过
    if result.total_gaps == 0:
        return (GateDecision.PASS, "数据完整，无需下载")
    else:
        return (
            GateDecision.PASS,
            f"缺口{result.total_gaps}个，预计{result.estimated_time_minutes:.1f}分钟，可直接下载"
        )
```

---

## 九、统一缺口检测接口

### 9.1 GapDetector类

```python
class GapDetector:
    """统一缺口检测器"""

    def __init__(self, metadata_manager: MetadataManager):
        self.metadata_manager = metadata_manager

    def detect_gaps(
        self,
        data_type: DataType,
        symbols: Optional[List[str]] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> GapAnalysisResult:
        """统一缺口检测接口

        Args:
            data_type: 数据类型
            symbols: 标的列表（可选，用于symbol-based数据）
            start_date: 检测起始日期（可选）
            end_date: 检测结束日期（可选）

        Returns:
            缺口分析结果
        """
        # 1. 根据数据类型选择策略
        storage_mode = self._get_storage_mode(data_type)

        if storage_mode == "symbol_based":
            return self._detect_symbol_based_gaps(data_type, symbols, start_date, end_date)
        elif storage_mode == "date_based":
            return self._detect_date_based_gaps(data_type, start_date, end_date)
        elif storage_mode == "global_versioned":
            return self._detect_version_freshness(data_type)
        elif storage_mode == "event_based":
            return self._detect_event_based_gaps(data_type, symbols)
        else:
            raise ValueError(f"Unknown storage mode: {storage_mode}")

    def _detect_symbol_based_gaps(self, data_type, symbols, start_date, end_date) -> GapAnalysisResult:
        """检测Symbol-based数据缺口"""
        all_gaps = []

        for symbol in symbols:
            gaps = detect_gaps_for_continuous_series(
                data_type, symbol, start_date, end_date, self.metadata_manager
            )
            all_gaps.extend(gaps)

        # 计算统计信息
        total_gaps = len(all_gaps)
        total_volume_mb = sum(gap.estimated_volume_mb for gap in all_gaps)
        total_time_minutes = sum(gap.estimated_time_minutes for gap in all_gaps)

        # 做出Gate决策
        result = GapAnalysisResult(
            data_type=data_type.value,
            total_symbols=len(symbols),
            total_gaps=total_gaps,
            gaps=all_gaps,
            estimated_volume_mb=total_volume_mb,
            estimated_time_minutes=total_time_minutes,
            gate_decision=GateDecision.PASS,
            gate_message=""
        )

        gate_decision, gate_message = make_gate_decision(result)
        result.gate_decision = gate_decision
        result.gate_message = gate_message

        return result

    # ... 其他策略的实现
```

---

## 十、性能优化

### 10.1 并行缺口检测

```python
from concurrent.futures import ThreadPoolExecutor, as_completed

def detect_gaps_in_parallel(
    data_types: List[DataType],
    symbols: List[str],
    start_date: str,
    end_date: str
) -> Dict[DataType, GapAnalysisResult]:
    """并行检测多个数据类型的缺口"""
    gap_detector = GapDetector(metadata_manager)
    results = {}

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(gap_detector.detect_gaps, dt, symbols, start_date, end_date): dt
            for dt in data_types
        }

        for future in as_completed(futures):
            data_type = futures[future]
            try:
                result = future.result()
                results[data_type] = result
                logger.info(f"✅ {data_type.value}: {result.total_gaps} 个缺口")
            except Exception as e:
                logger.error(f"❌ {data_type.value} 缺口检测失败: {e}")

    return results
```

### 10.2 缓存优化

```python
from functools import lru_cache

@lru_cache(maxsize=128)
def get_trading_calendar_cached(start_date: str, end_date: str) -> List[str]:
    """缓存交易日历查询"""
    return get_trading_calendar(start_date, end_date)
```

---

## 十一、总结

### 设计亮点

1. **差异化策略**: 4种策略应对10种数据类型的不同特点
2. **智能区分**: 区分"数据未下载" vs "当日无数据"
3. **停牌退市**: 妥善处理停牌、退市等特殊情况
4. **精准估算**: 基于真实数据的数据量和时间估算
5. **Gate机制**: 智能决策，避免盲目大批量下载
6. **高性能**: 并行检测、缓存优化

### 实现优先级

1. **P0**: 策略A（连续时间序列）- 核心数据
2. **P1**: 策略B（按日期分文件）- 资金流等重要数据
3. **P2**: 策略C（版本新鲜度）- 股票基本信息
4. **P3**: 策略D（事件驱动）- 可选数据

### 下一步

1. ✅ 实现 TushareDownloadHandler
2. 完成 Core 层下载逻辑
3. 端到端测试验证

---

**文档版本**: v1.0
**作者**: Claude
**日期**: 2025-10-19
