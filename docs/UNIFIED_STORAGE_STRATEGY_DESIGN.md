# 统一存储策略设计方案

**设计日期**: 2025-10-19
**基于文档**: DATA_CHARACTERISTICS_ANALYSIS.md（真实数据分析）
**设计目标**: 支持10种数据类型的统一存储、元数据管理、缺口检测

---

## 一、设计原则

### 1.1 统一性原则
- 统一的目录结构
- 统一的文件命名规范
- 统一的元数据管理
- 统一的缺口检测接口

### 1.2 差异化原则
- 根据数据特点选择合适的存储模式
- 根据业务需求设计不同的缺口检测逻辑
- 根据更新频率设计不同的下载策略

### 1.3 可扩展性原则
- 支持新增数据类型
- 支持多种数据源（Tushare, Wind, 东方财富等）
- 支持多种存储后端（CSV, Parquet, 数据库等）

### 1.4 性能原则
- 元数据索引支持O(1)查询
- 增量更新避免全量扫描
- 大文件支持分块读取

---

## 二、目录结构设计

### 2.1 统一根目录

```
/app/trad_data/unified/
├── raw/                    # 原始数据（CSV格式）
│   ├── stock/             # 股票数据
│   ├── index/             # 指数数据
│   ├── fund/              # 资金数据
│   ├── news/              # 新闻数据
│   └── policy/            # 政策数据
│
├── metadata/              # 元数据索引
│   ├── stock_daily.meta.json
│   ├── index_daily.meta.json
│   ├── fund_data.meta.json
│   └── ...
│
├── cache/                 # 缓存目录
│   └── trading_calendar.pkl
│
└── logs/                  # 审计日志
    └── download_history.log
```

### 2.2 各数据类型目录结构

#### 模式A: 按标的分文件（Symbol-based）

**适用**: STOCK, INDEX_DAILY, STOCK_TECHNICAL, STOCK_FUNDAMENTAL

```
raw/stock/
├── daily/
│   ├── 000001.SZ_daily.csv
│   ├── 000002.SZ_daily.csv
│   └── ...
├── technical/
│   ├── 000001.SZ_technical.csv
│   └── ...
├── fundamental/
│   ├── 000001.SZ_fundamental.csv
│   └── ...
└── share_capital/
    ├── 000001.SZ_share_capital.csv
    └── ...
```

#### 模式B: 按日期分文件（Date-based）

**适用**: FUND_DATA, DRAGON_TIGER_LIST

```
raw/fund/
├── flow/
│   ├── fund_flow_20250818.csv
│   ├── fund_flow_20250819.csv
│   └── ...
└── enhanced_flow/
    ├── enhanced_flow_20250818.csv
    └── ...

raw/dragon_tiger/
├── dragon_tiger_20250818.csv
└── ...
```

#### 模式C: 全局单文件+版本（Global Versioned）

**适用**: STOCK_BASIC

```
raw/stock/
└── basic/
    ├── stock_basic_20251019.csv  # 最新版本
    └── stock_basic_20251012.csv  # 历史版本（保留1-2个）
```

#### 模式D: 事件驱动（Event-based）

**适用**: INSTITUTIONAL_FLOW, SHARE_CAPITAL, ENHANCED_MONEY_FLOW

```
raw/fund/
└── institutional/
    ├── 000001.SZ_institutional.csv  # 有事件才有文件
    ├── 000002.SZ_institutional.csv
    └── ...  # 大部分股票可能没有文件
```

---

## 三、文件命名规范

### 3.1 命名规则

| 存储模式 | 命名规范 | 示例 |
|---------|---------|------|
| Symbol-based | `{symbol}_{data_type}.csv` | `000001.SZ_daily.csv` |
| Date-based | `{data_type}_{date}.csv` | `fund_flow_20250818.csv` |
| Global Versioned | `{data_type}_{version_date}.csv` | `stock_basic_20251019.csv` |
| Event-based | `{symbol}_{data_type}.csv` | `000001.SZ_institutional.csv` |

### 3.2 日期格式

- 统一使用 `YYYYMMDD` 格式（如：20250818）
- 与Tushare API保持一致

### 3.3 标的代码格式

- 统一使用 `{code}.{exchange}` 格式（如：000001.SZ, 600000.SH）
- 与Tushare API保持一致

---

## 四、增量更新策略

### 4.1 按标的分文件（Symbol-based）

**更新流程**:
```
1. 读取元数据，获取最后更新日期（end_date）
2. 计算缺口：交易日历 - 已有日期 - 停牌日期
3. 如果有缺口：
   a. 下载增量数据（start_date = end_date + 1, end_date = today）
   b. 读取现有文件
   c. 合并新旧数据（去重）
   d. 保存文件
   e. 更新元数据
4. 如果无缺口：跳过
```

**伪代码**:
```python
def update_symbol_based_data(symbol: str, data_type: DataType):
    # 1. 读取元数据
    meta = metadata_manager.get_metadata(data_type, symbol)

    if not meta:
        # 首次下载：全量下载近3年
        start_date = "20220101"
        end_date = today()
    else:
        # 增量下载：从最后日期+1开始
        start_date = add_days(meta["end_date"], 1)
        end_date = today()

    # 2. 下载数据
    new_data = tushare_loader.download(symbol, start_date, end_date)

    if new_data.empty:
        return  # 无新数据

    # 3. 合并数据
    file_path = get_file_path(data_type, symbol)
    if file_path.exists():
        existing_data = pd.read_csv(file_path)
        merged_data = pd.concat([existing_data, new_data])
        merged_data = merged_data.drop_duplicates(subset=["symbol", "date"])
        merged_data = merged_data.sort_values("date")
    else:
        merged_data = new_data

    # 4. 保存文件
    merged_data.to_csv(file_path, index=False)

    # 5. 更新元数据
    metadata_manager.update_metadata(
        data_type=data_type,
        symbol=symbol,
        start_date=merged_data["date"].min(),
        end_date=merged_data["date"].max(),
        record_count=len(merged_data),
        file_size_kb=file_path.stat().st_size / 1024,
        last_updated=datetime.now()
    )
```

### 4.2 按日期分文件（Date-based）

**更新流程**:
```
1. 获取交易日历（start_date 到 end_date）
2. 获取已有日期文件列表
3. 计算缺失日期 = 交易日历 - 已有日期
4. 逐个下载缺失日期：
   a. 调用API下载该日期数据
   b. 保存为独立文件
   c. 更新元数据
```

**伪代码**:
```python
def update_date_based_data(data_type: DataType, start_date: str, end_date: str):
    # 1. 获取交易日历
    trading_calendar = get_trading_calendar(start_date, end_date)

    # 2. 获取已有日期
    existing_files = glob.glob(f"{data_type}_*.csv")
    existing_dates = [extract_date(f) for f in existing_files]

    # 3. 计算缺失日期
    missing_dates = set(trading_calendar) - set(existing_dates)

    # 4. 下载缺失日期
    for date in missing_dates:
        data = tushare_loader.download_by_date(data_type, date)

        if data is None or data.empty:
            # 记录"无数据"（可能是正常情况）
            metadata_manager.update_metadata(
                data_type=data_type,
                date=date,
                record_count=0,
                downloaded=True,
                last_updated=datetime.now()
            )
            continue

        # 保存文件
        file_path = get_file_path(data_type, date)
        data.to_csv(file_path, index=False)

        # 更新元数据
        metadata_manager.update_metadata(
            data_type=data_type,
            date=date,
            record_count=len(data),
            file_size_kb=file_path.stat().st_size / 1024,
            downloaded=True,
            last_updated=datetime.now()
        )
```

### 4.3 全局单文件（Global Versioned）

**更新流程**:
```
1. 检查最新版本日期
2. 判断是否过期（超过7天）
3. 如果过期：
   a. 下载最新数据
   b. 保存为新版本文件
   c. 清理旧版本（保留最近2个）
   d. 更新元数据
```

**伪代码**:
```python
def update_global_versioned_data(data_type: DataType):
    # 1. 获取最新版本
    latest_version = metadata_manager.get_latest_version(data_type)

    if latest_version:
        days_old = (datetime.now() - latest_version["version_date"]).days
        if days_old < 7:
            return  # 无需更新

    # 2. 下载最新数据
    data = tushare_loader.download_full(data_type)

    # 3. 保存新版本
    version_date = datetime.now().strftime("%Y%m%d")
    file_path = get_file_path(data_type, version_date)
    data.to_csv(file_path, index=False)

    # 4. 更新元数据
    metadata_manager.update_metadata(
        data_type=data_type,
        version_date=version_date,
        record_count=len(data),
        file_size_kb=file_path.stat().st_size / 1024,
        last_updated=datetime.now()
    )

    # 5. 清理旧版本
    cleanup_old_versions(data_type, keep=2)
```

### 4.4 事件驱动（Event-based）

**更新流程**:
```
1. 读取元数据，获取最后检查日期
2. 如果距上次检查 < 1天：跳过
3. 否则：
   a. 查询是否有新事件（API查询）
   b. 如果有新事件：
      - 下载新事件数据
      - 追加到现有文件（或创建新文件）
      - 更新元数据
   c. 如果无新事件：
      - 更新元数据（last_checked = today）
```

**伪代码**:
```python
def update_event_based_data(symbol: str, data_type: DataType):
    # 1. 读取元数据
    meta = metadata_manager.get_metadata(data_type, symbol)

    if meta and meta.get("last_checked"):
        days_since_check = (datetime.now() - meta["last_checked"]).days
        if days_since_check < 1:
            return  # 近期已检查，跳过

    # 2. 查询新事件
    last_ann_date = meta.get("last_ann_date", "20200101") if meta else "20200101"
    new_events = tushare_loader.query_events(symbol, start_date=last_ann_date)

    if new_events is None or new_events.empty:
        # 无新事件
        metadata_manager.update_metadata(
            data_type=data_type,
            symbol=symbol,
            last_checked=datetime.now()
        )
        return

    # 3. 追加新事件
    file_path = get_file_path(data_type, symbol)
    if file_path.exists():
        existing_data = pd.read_csv(file_path)
        merged_data = pd.concat([existing_data, new_events])
        merged_data = merged_data.drop_duplicates()
    else:
        merged_data = new_events

    merged_data.to_csv(file_path, index=False)

    # 4. 更新元数据
    metadata_manager.update_metadata(
        data_type=data_type,
        symbol=symbol,
        record_count=len(merged_data),
        last_ann_date=merged_data["ann_date"].max(),
        last_checked=datetime.now()
    )
```

---

## 五、数据合并策略

### 5.1 去重规则

**按标的分文件**:
```python
# 按 (symbol, date) 去重
merged_df = merged_df.drop_duplicates(subset=["symbol", "date"], keep="last")
```

**按日期分文件**:
```python
# 按 (ts_code, trade_date) 去重
merged_df = merged_df.drop_duplicates(subset=["ts_code", "trade_date"], keep="last")
```

### 5.2 排序规则

```python
# 按日期升序排序
merged_df = merged_df.sort_values("date", ascending=True)
```

### 5.3 数据校验

```python
# 校验必要字段
required_fields = {
    DataType.STOCK: ["symbol", "date", "open", "high", "low", "close", "volume"],
    DataType.FUND_DATA: ["ts_code", "trade_date", "net_mf_amount"],
}

def validate_data(data: pd.DataFrame, data_type: DataType) -> bool:
    fields = required_fields.get(data_type, [])
    for field in fields:
        if field not in data.columns:
            raise ValueError(f"Missing required field: {field}")
        if data[field].isna().all():
            raise ValueError(f"Field {field} has all NaN values")
    return True
```

---

## 六、文件格式与压缩

### 6.1 当前阶段：CSV格式

**选择理由**:
- 3年数据仅2.3GB，存储压力小
- CSV易读、易调试
- 支持Excel直接打开（方便人工检查）

**配置**:
```python
df.to_csv(file_path, index=False, encoding="utf-8")
```

### 6.2 未来扩展：Parquet格式

**适用场景**:
- 数据量 > 10GB
- 需要列式查询
- 需要压缩存储

**迁移方案**:
```python
# 1. 读取CSV
df = pd.read_csv("000001.SZ_daily.csv")

# 2. 转换为Parquet
df.to_parquet("000001.SZ_daily.parquet", compression="snappy")

# 3. 更新元数据
metadata.update(file_format="parquet")
```

---

## 七、停牌与退市处理

### 7.1 停牌检测

**方法1: 使用Tushare停牌信息**
```python
# API: suspend(ts_code, start_date, end_date)
suspend_df = tushare_loader.pro.suspend(
    ts_code=symbol,
    start_date=start_date,
    end_date=end_date
)

suspend_dates = suspend_df["suspend_date"].tolist()
```

**方法2: 基于交易量判断**
```python
# 如果某日交易量为0，可能是停牌
# 但也可能是数据缺失，需结合API确认
```

### 7.2 退市处理

**检测方法**:
```python
# 从 STOCK_BASIC 获取退市日期
stock_basic = pd.read_csv("stock_basic_latest.csv")
delisted_stocks = stock_basic[stock_basic["list_status"] == "D"]

for symbol in delisted_stocks["symbol"]:
    delist_date = stock_basic[stock_basic["symbol"] == symbol]["delist_date"].iloc[0]
    metadata_manager.mark_as_delisted(symbol, delist_date)
```

**处理策略**:
```python
def handle_delisted_stock(symbol: str, delist_date: str):
    # 1. 更新元数据
    metadata_manager.update_metadata(
        data_type=DataType.STOCK,
        symbol=symbol,
        is_delisted=True,
        delist_date=delist_date
    )

    # 2. 停止增量更新
    # （缺口检测时，end_date 不超过 delist_date）

    # 3. 保留历史数据
    # （不删除文件，用于回测）
```

---

## 八、缓存策略

### 8.1 交易日历缓存

```python
# 缓存交易日历（避免每次查询API）
CACHE_FILE = "trad_data/unified/cache/trading_calendar.pkl"

def get_trading_calendar(start_date: str, end_date: str) -> List[str]:
    # 1. 尝试从缓存读取
    if os.path.exists(CACHE_FILE):
        cache = pickle.load(open(CACHE_FILE, "rb"))
        if cache["start_date"] <= start_date and cache["end_date"] >= end_date:
            return [d for d in cache["dates"] if start_date <= d <= end_date]

    # 2. 从API获取
    cal_df = tushare_loader.pro.trade_cal(
        exchange="SSE",
        start_date=start_date,
        end_date=end_date
    )
    trading_dates = cal_df[cal_df["is_open"] == 1]["cal_date"].tolist()

    # 3. 更新缓存
    cache = {
        "start_date": start_date,
        "end_date": end_date,
        "dates": trading_dates,
        "updated_at": datetime.now()
    }
    pickle.dump(cache, open(CACHE_FILE, "wb"))

    return trading_dates
```

### 8.2 元数据缓存

```python
# 元数据保存在内存中（首次加载后）
class MetadataManager:
    def __init__(self):
        self._cache = {}  # {data_type: {symbol: metadata}}

    def load_metadata(self, data_type: DataType):
        if data_type not in self._cache:
            meta_file = f"metadata/{data_type.value}.meta.json"
            if os.path.exists(meta_file):
                self._cache[data_type] = json.load(open(meta_file))
            else:
                self._cache[data_type] = {}

        return self._cache[data_type]
```

---

## 九、并发下载策略

### 9.1 线程池下载

```python
from concurrent.futures import ThreadPoolExecutor, as_completed

def download_multiple_symbols(symbols: List[str], data_type: DataType):
    # 使用线程池并发下载
    max_workers = 5  # 限制并发数（避免触发频率限制）

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(update_symbol_based_data, symbol, data_type): symbol
            for symbol in symbols
        }

        for future in as_completed(futures):
            symbol = futures[future]
            try:
                future.result()
                logger.info(f"✅ {symbol} 下载成功")
            except Exception as e:
                logger.error(f"❌ {symbol} 下载失败: {e}")
```

### 9.2 频率控制

```python
# 全局频率控制（480次/分钟）
# 由 TushareLoader 实现，见 trad_data/sources/tushare/tushare_loader.py
_GLOBAL_CALL_INTERVAL = 60 / 480  # 0.125秒/次
```

---

## 十、错误处理与重试

### 10.1 下载失败重试

```python
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10)
)
def download_with_retry(symbol: str, start_date: str, end_date: str):
    try:
        data = tushare_loader.load_stock_daily(symbol, start_date, end_date)
        if data is None or data.empty:
            raise ValueError("API返回空数据")
        return data
    except Exception as e:
        logger.warning(f"下载失败，重试中... {symbol}: {e}")
        raise
```

### 10.2 错误记录

```python
def record_download_error(symbol: str, error: str):
    error_log = {
        "symbol": symbol,
        "error": str(error),
        "timestamp": datetime.now().isoformat()
    }

    # 记录到日志文件
    with open("logs/download_errors.log", "a") as f:
        f.write(json.dumps(error_log) + "\n")

    # 更新元数据
    metadata_manager.update_metadata(
        symbol=symbol,
        last_error=str(error),
        last_error_time=datetime.now()
    )
```

---

## 十一、数据质量检查

### 11.1 下载后校验

```python
def validate_downloaded_data(file_path: str, data_type: DataType):
    """下载后校验数据质量"""
    df = pd.read_csv(file_path)

    # 1. 检查字段完整性
    required_fields = get_required_fields(data_type)
    missing_fields = set(required_fields) - set(df.columns)
    if missing_fields:
        raise ValueError(f"缺少必要字段: {missing_fields}")

    # 2. 检查数据量
    if len(df) == 0:
        raise ValueError("数据为空")

    # 3. 检查日期连续性（仅连续时间序列）
    if data_type in [DataType.STOCK, DataType.INDEX_DAILY]:
        dates = pd.to_datetime(df["date"])
        date_gaps = (dates.diff() > pd.Timedelta(days=7)).sum()
        if date_gaps > 0:
            logger.warning(f"检测到 {date_gaps} 个大于7天的日期跳跃")

    # 4. 检查数值字段
    numeric_fields = ["open", "high", "low", "close", "volume"]
    for field in numeric_fields:
        if field in df.columns:
            if df[field].isna().sum() > len(df) * 0.5:
                logger.warning(f"字段 {field} 超过50%为空值")

    return True
```

### 11.2 定期完整性检查

```python
def check_data_integrity(data_type: DataType):
    """定期检查数据完整性"""
    # 1. 检查元数据与实际文件是否一致
    metadata = metadata_manager.load_metadata(data_type)

    for symbol, meta in metadata.items():
        file_path = get_file_path(data_type, symbol)

        # 检查文件是否存在
        if not file_path.exists():
            logger.error(f"元数据存在但文件缺失: {symbol}")
            continue

        # 检查记录数是否一致
        actual_count = len(pd.read_csv(file_path))
        if actual_count != meta["record_count"]:
            logger.warning(
                f"{symbol}: 元数据记录数 {meta['record_count']}, "
                f"实际记录数 {actual_count}"
            )
```

---

## 十二、迁移与备份策略

### 12.1 数据备份

```python
def backup_data(backup_dir: str):
    """备份数据和元数据"""
    import shutil

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{backup_dir}/backup_{timestamp}"

    # 备份原始数据
    shutil.copytree("trad_data/unified/raw", f"{backup_path}/raw")

    # 备份元数据
    shutil.copytree("trad_data/unified/metadata", f"{backup_path}/metadata")

    logger.info(f"✅ 数据已备份至: {backup_path}")
```

### 12.2 数据恢复

```python
def restore_data(backup_path: str):
    """从备份恢复数据"""
    import shutil

    # 恢复原始数据
    shutil.copytree(f"{backup_path}/raw", "trad_data/unified/raw")

    # 恢复元数据
    shutil.copytree(f"{backup_path}/metadata", "trad_data/unified/metadata")

    logger.info(f"✅ 数据已从备份恢复: {backup_path}")
```

---

## 十三、总结

### 设计特点

1. **统一性**: 统一的目录结构、命名规范、元数据管理
2. **差异化**: 根据数据特点选择4种存储模式
3. **可扩展**: 支持新增数据类型、数据源、存储后端
4. **性能优化**: 元数据索引、缓存机制、并发下载
5. **容错性**: 重试机制、错误记录、数据校验

### 下一步

1. 设计元数据方案（METADATA_DESIGN.md）
2. 设计缺口计算逻辑（GAP_DETECTION_DESIGN.md）
3. 实现 TushareDownloadHandler
4. 完成 Core 层下载逻辑
5. 端到端测试验证

---

**文档版本**: v1.0
**作者**: Claude
**日期**: 2025-10-19
