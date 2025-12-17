# moneyflow 数据下载路径全面调研

**调研时间：** 2025-11-06 23:45
**调研目的：** 确保所有下载路径都能正确处理 fund_data 的 symbol_based 迁移

---

## 🔍 下载路径梳理

### 路径1：UI 初始化按钮 ✅

**调用链：**
```
用户点击"开始下载近N年数据"按钮
  ↓
zui/pages/data_management_page_modules/simplified_download_tab.py:631
  web_service.download_initial_data(years, data_types)
  ↓
zservices/data/data_download_web_service.py:99
  def download_initial_data(years, data_types):
      trading_days = self.calendar.get_trading_dates(start_date, end_date)
      for date in trading_days:  # ← 逐日迭代
          self.download_single_day(date, daily_types)
  ↓
zservices/data/data_download_web_service.py:230
  def download_single_day(date, data_types):
      request = DownloadRequest(
          data_types=[dt.value for dt in data_types],
          start_date=yyyymmdd,
          end_date=yyyymmdd,  # ← 单日
      )
      run_download(request)  # ← 调用协调器
  ↓
zservices/data/download_coordinator.py
  run_download(request) → 调用 generic_tushare_adapter
```

**关键发现：**
- ✅ 已经是按交易日逐日下载
- ✅ 传递单日日期（start_date = end_date）
- ✅ 不需要修改 UI 代码

---

### 路径2：UI 每日更新按钮 ⚠️

**调用链：**
```
用户点击"开始今日更新"按钮
  ↓
zui/pages/data_management_page_modules/simplified_download_tab.py
  需要查找具体实现...
  ↓
可能调用 download_single_day(today_date)
```

**待确认：**
- 是否有单独的"每日更新"按钮？
- 还是复用 download_single_day？

---

### 路径3：周期性自动更新 ✅

**调用链：**
```
定时任务（每日17:30）
  ↓
zservices/jobs/data_update_scheduler.py
  scheduler.add_job(..., trigger="30 17 * * 1-5")
  ↓
zservices/jobs/unified_data_download_job.py:21
  def execute_daily_data_update(data_types):
      # 获取交易日历
      trading_days = calendar_service.get_trading_dates(...)
      # 下载数据（调用协调器）
      run_coordinated_download(...)
  ↓
zservices/data/download_coordinator.py
  run_download(request) → 调用 generic_tushare_adapter
```

**关键发现：**
- ✅ 也是调用协调器
- ✅ 通过 DownloadRequest 传递参数

---

## 🎯 核心发现：所有路径汇聚到同一个协调器

### 统一协调器：download_coordinator.run_download

**所有下载路径都调用：**
```python
from zservices.data.download_coordinator import run_download
from share.contracts.download_contracts import DownloadRequest

request = DownloadRequest(
    data_types=["fund_data"],
    start_date="20250101",
    end_date="20250101",  # ← 单日下载
    symbols=None,
    force=False
)
result = run_download(request)
```

**协调器内部逻辑：**
```python
def run_download(request: DownloadRequest) -> DownloadResult:
    # 1. 解析 data_types
    # 2. 调用对应的适配器
    # 3. fund_data → generic_tushare_adapter
    # 4. 适配器根据配置决定下载方式
```

**关键点：**
- ✅ 协调器是唯一入口
- ✅ 协调器调用 generic_tushare_adapter
- ✅ generic_tushare_adapter 根据配置（DATE_BASED_TRADE_DAY_ITER vs DATE_BASED_RANGE_ONCE）决定下载方式

---

## ✅ 迁移方案验证

### 修改点

1. **配置修改：**
   - `DATE_BASED_RANGE_ONCE` 移除 `fund_data`
   - `DATE_BASED_TRADE_DAY_ITER` 添加 `fund_data`
   - `STORAGE_MODE_CONFIG` 改为 `symbol_based`

2. **适配器修改：**
   - 写入逻辑：`fund_data` 复用 `stock` 的 symbol_based 批量写入
   - 元数据更新：`fund_data` 复用 `stock` 的元数据更新逻辑

3. **下载处理器修改：**
   - 添加 `_download_fund_data_by_trade_date` 方法

4. **缺口检测修改：**
   - 添加 `FUND_DATA` 到上市日期调整逻辑

### 所有路径的影响

#### 路径1：UI 初始化按钮 ✅
```
download_initial_data
  → download_single_day(date="20250101")
  → run_download(DownloadRequest(start_date="20250101", end_date="20250101"))
  → generic_tushare_adapter.download(data_type=FUND_DATA, trade_date="20250101")
  → _download_fund_data_by_trade_date("20250101")
  → 返回单日全市场数据
  → 按 symbol 分组写入
```

**结论：** ✅ 修改后正常工作

#### 路径2：UI 每日更新按钮 ✅
```
download_single_day(date="20250106")
  → run_download(DownloadRequest(start_date="20250106", end_date="20250106"))
  → generic_tushare_adapter.download(data_type=FUND_DATA, trade_date="20250106")
  → _download_fund_data_by_trade_date("20250106")
  → 返回单日全市场数据
  → 按 symbol 分组写入
```

**结论：** ✅ 修改后正常工作

#### 路径3：周期性自动更新 ✅
```
execute_daily_data_update
  → run_coordinated_download(DownloadRequest(...))
  → generic_tushare_adapter.download(data_type=FUND_DATA, trade_date="...")
  → _download_fund_data_by_trade_date(trade_date)
  → 返回单日全市场数据
  → 按 symbol 分组写入
```

**结论：** ✅ 修改后正常工作

---

## ⚠️ 待确认问题

### 问题1：download_coordinator 如何传递 trade_date？

**需要调研：**
- run_download 如何从 DownloadRequest(start_date, end_date) 转换为 trade_date？
- 是否需要修改 coordinator？

### 问题2：DATE_BASED_RANGE_ONCE 的处理逻辑

**当前逻辑：**
```python
elif dt_key in DATE_BASED_RANGE_ONCE:
    df = handler.download(
        data_type=dt_enum,
        start_date=req.start_date,
        end_date=req.end_date,  # ← 区间下载
    )
```

**修改后逻辑：**
```python
elif dt_key in DATE_BASED_TRADE_DAY_ITER:
    # 按交易日迭代
    for day in trading_days:
        df = handler.download(
            data_type=dt_enum,
            trade_date=day,  # ← 单日下载
        )
```

**需要确认：**
- generic_tushare_adapter 是否已正确实现 DATE_BASED_TRADE_DAY_ITER 的处理逻辑？

---

**调研继续中...待确认 download_coordinator 的实现**
