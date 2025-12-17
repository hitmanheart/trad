# moneyflow 消费者分析和存储方式评估

**调研时间：** 2025-11-06
**调研目的：** 分析 moneyflow 数据的消费场景，评估当前存储方式是否合理

---

## ?? 消费者调研

### 主要消费者

**1. FundBehaviorAnalyzer（资金行为分析器）**

**文件：** `strategies/fund_behavior_analyzer_impl.py:184-219`

**使用方式：**
```python
def get_fund_data_and_analyze(self, symbol: str, trigger_date: str | None = None):
    """获取资金数据并进行分析"""
    # 1. 确定时间范围（默认近3年）
    start_date = (trigger_dt - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

    # 2. 按单个股票查询资金数据
    fund_data = self.data_manager.get_fund_data(
        symbol=symbol,          # ← 按股票查询！
        start_date=start_date,  # ← 3年前
        end_date=trigger_date,  # ← 今天
    )

    # 3. 分析该股票的资金行为
    analysis_result = self.identify_capital_flow(transaction_data, ...)
```

**关键发现：**
- ? 消费者期望：**按单个股票查询历史数据**
- ? 查询范围：通常是3年（750个交易日）
- ? 使用场景：单股票分析、选股、信号生成

---

**2. DataLoader.get_fund_data()**

**文件：** `trad_data/loader/data_loader.py:628-656`

**接口定义：**
```python
def get_fund_data(
    self,
    symbol: str,              # ← 接口设计期望按 symbol 查询
    start_date: str | None = None,
    end_date: str | None = None,
    **kwargs: Any,
) -> Any:
    loader = self._get_loader(source or self._default_source)
    # 注意：底层加载器的get_fund_data方法不接受symbol参数
    # 而是获取市场整体的资金数据，然后可以根据symbol进行过滤
    return loader.get_fund_data(start_date, end_date, **kwargs)
```

**问题：**
- ?? 接口设计与实现不一致
- ?? 接口接受 symbol 参数，但底层不支持
- ?? 注释说"可以根据symbol进行过滤"（但实际没有实现）

---

## ? 当前存储方式的性能问题

### 存储方式：date_based

**文件结构：**
```
raw/fund/moneyflow/
├── 20250102_moneyflow.csv  (5141行, 全市场股票)
├── 20250103_moneyflow.csv  (5141行, 全市场股票)
├── ...
└── 750个文件（3年数据）
```

### 消费场景：查询单个股票的3年资金流

**需要的操作：**
```python
# 伪代码
all_data = []
for date_file in range(750个文件):
    df = pd.read_csv(f"{date}_moneyflow.csv")  # 读取整个文件（5141行）
    filtered = df[df['symbol'] == '000001.SZ']  # 只取1行！
    all_data.append(filtered)

result = pd.concat(all_data)  # 最终只得到750行数据
```

**性能分析：**
```
读取数据量：750 × 400KB = 300MB
实际需要的数据：750行 × 1KB = 750KB
浪费比例：300MB / 750KB = 400倍！
```

**耗时估算：**
```
读取750个文件：750 × 0.01秒 = 7.5秒（SSD）
内存占用：300MB（峰值）
实际有效数据：<1MB
```

---

## ? 改为 symbol_based 存储的优势

### 存储方式：symbol_based

**文件结构：**
```
raw/fund/moneyflow/
├── 000001.SZ_moneyflow.csv  (750行, 该股票的历史资金流)
├── 000002.SZ_moneyflow.csv  (750行)
├── ...
└── 5000个文件（全市场股票）
```

**单个文件内容：**
```csv
date,symbol,small_buy,small_sell,medium_buy,medium_sell,...
20230101,000001.SZ,2409.34,2391.84,432.2,682.84,...
20230102,000001.SZ,1688.54,1268.56,1398.49,2063.28,...
...（该股票的750个交易日数据）
```

### 消费场景：查询单个股票的3年资金流

**需要的操作：**
```python
# 伪代码
df = pd.read_csv("000001.SZ_moneyflow.csv")  # 只读1个文件！
# 无需过滤，直接使用
```

**性能分析：**
```
读取数据量：1 × 50KB = 50KB
实际需要的数据：750行 × 50字节 = 37.5KB
浪费比例：50KB / 37.5KB = 1.3倍（几乎无浪费）
```

**耗时估算：**
```
读取1个文件：0.01秒（SSD）
内存占用：<1MB
实际有效数据：<1MB
```

---

## ?? 性能对比

| 维度 | 当前方式（date_based） | 改进方式（symbol_based） | 提升 |
|------|----------------------|------------------------|------|
| **文件读取数** | 750个 | 1个 | **750倍** |
| **读取数据量** | 300MB | 50KB | **6000倍** |
| **内存占用** | 300MB | <1MB | **300倍** |
| **读取耗时** | 7.5秒 | 0.01秒 | **750倍** |
| **数据浪费** | 99.75% | <25% | **极大改善** |

---

## ?? 当前方式的其他问题

### 问题1：接口与实现不一致

**接口设计：**
```python
def get_fund_data(symbol: str, start_date, end_date):  # 期望按 symbol 查询
```

**实际实现：**
```python
# 不接受 symbol，返回全市场数据
# 注释说"可以过滤"，但实际没实现
```

### 问题2：消费者体验差

**现状：**
- 查询1个股票需要读取750个文件
- 每次查询都是全量读取（无法优化）
- 内存占用大（300MB）

**用户感知：**
- 资金行为分析响应慢（7.5秒）
- 批量分析100只股票：7.5秒 × 100 = 750秒 = **12.5分钟**

---

## ? 改为 symbol_based 的收益

### 收益1：性能提升

**单股票查询：** 7.5秒 → 0.01秒（750倍提升）

**批量查询100只股票：**
- 当前：750秒（12.5分钟）
- 改进：1秒（并发读取100个文件）
- **提升：750倍！**

### 收益2：符合消费者预期

- ? 接口与实现一致
- ? 按 symbol 查询，按 symbol 存储
- ? 符合业务逻辑

### 收益3：与其他数据类型一致

- stock_daily: symbol_based
- stock_fundamental: symbol_based
- **moneyflow: symbol_based** （保持一致）

---

## ?? 改进方案

### 方案：将 FUND_DATA 改为 symbol_based 存储

#### Step 1：修改配置

**文件：** `config/data_download_config.py:122`

```python
# 修改前
STORAGE_MODE_CONFIG = {
    DataType.FUND_FLOW_BUNDLE: "date_based",  # ← 改为 symbol_based
}

# 修改后
STORAGE_MODE_CONFIG = {
    DataType.FUND_FLOW_BUNDLE: "symbol_based",  # ← 与 stock_daily 一致
}
```

#### Step 2：修改下载分组

**文件：** `zservices/data/adapters/generic_tushare_adapter.py:71-75`

```python
# 修改前
DATE_BASED_RANGE_ONCE: set[str] = {
    "fund_data",  # ← 移除
}

# 修改后
# fund_data 移动到 DATE_BASED_TRADE_DAY_ITER
DATE_BASED_TRADE_DAY_ITER: set[str] = {
    "stock",
    "stock_fundamental",
    "fund_data",  # ← 添加到这里，复用 stock 的写入逻辑
}
```

#### Step 3：数据迁移

**迁移脚本思路：**
```python
# 读取所有 date_based 文件
for date_file in glob("*_moneyflow.csv"):
    df = pd.read_csv(date_file)

    # 按 symbol 分组
    for symbol, grp in df.groupby('symbol'):
        # 合并到 symbol_based 文件
        symbol_file = f"{symbol}_moneyflow.csv"
        if symbol_file.exists():
            old = pd.read_csv(symbol_file)
            combined = pd.concat([old, grp])
            combined.drop_duplicates(subset=['date'], keep='last')
        else:
            combined = grp
        combined.to_csv(symbol_file, index=False)
```

---

## ?? 改进方案的注意事项

### 注意1：下载方式需要调整

**当前：** 一次性调用 `get_fund_data(start_date, end_date)` 返回全市场数据

**改进后：** 需要改为按 trade_date 逐日下载（与 stock_daily 一致）

**影响：**
- API调用次数不变（仍然是逐日调用）
- 但返回和写入逻辑需要调整

### 注意2：缺口检测需要调整

**当前：** date_based 模式的缺口检测

**改进后：** symbol_based 模式，可以复用 stock_daily 的缺口检测逻辑（已有上市日期调整）

---

## ?? 推荐决策

### ? **强烈建议改为 symbol_based**

**理由：**
1. ? **性能提升750倍**（单股票查询）
2. ? **符合消费者预期**（按 symbol 查询）
3. ? **接口一致性**（与 stock_daily 保持一致）
4. ? **内存占用降低300倍**（300MB → 1MB）

**代价：**
1. ?? 需要数据迁移（一次性工作）
2. ?? 需要调整下载和写入逻辑（复用 stock 的逻辑）
3. ?? 文件数量增加（750 → 5000）

**权衡：**
- 文件数量增加：可以接受（磁盘便宜，性能重要）
- 一次性迁移：可以接受（长期收益大）
- 逻辑调整：可以复用现有代码（风险低）

---

**调研完成时间：** 2025-11-06 22:00
**调研结论：** ? 强烈建议改为 symbol_based 存储
**下一步：** 等待用户确认后制定详细的迁移方案
