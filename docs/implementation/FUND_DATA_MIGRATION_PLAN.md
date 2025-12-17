# fund_data (moneyflow) 迁移方案

**迁移时间：** 2025-11-06
**迁移目标：** 将 fund_data 从 date_based 改为 symbol_based，与 stock_daily、stock_fundamental 保持一致

---

## 📋 修改清单

### 1. 配置修改

**文件：** `config/data_download_config.py`
- ✅ STORAGE_MODE_CONFIG: FUND_DATA 改为 symbol_based
- ✅ BATCH_API_CONFIG: FUND_DATA 的 batch 改为 True

### 2. 适配器修改

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`
- ✅ 从 DATE_BASED_RANGE_ONCE 移到 DATE_BASED_TRADE_DAY_ITER
- ✅ 从 EXPECT_EMPTY_OK 移除 fund_data
- ✅ 写入逻辑：fund_data 复用 stock/stock_fundamental 的逻辑（已有）

### 3. 下载处理器修改

**文件：** `zservices/data/extensions/tushare_download_handler.py`
- ✅ 修改 download 方法：FUND_DATA 改为按 trade_date 下载
- ✅ 添加 _download_fund_data_by_trade_date 方法
- ✅ 删除 _download_fund_flow_range 方法

### 4. 缺口检测修改

**文件：** `zservices/data/core/gap_detector.py`
- ✅ 在 _detect_gaps_for_symbol 中添加 FUND_DATA 到上市日期调整逻辑

---

## 🔄 修改前后对比

### 下载方式

**修改前：**
```python
# DATE_BASED_RANGE_ONCE
df = handler.download(data_type=FUND_DATA, start_date="20240101", end_date="20241231")
# 返回整个区间的合并数据
```

**修改后：**
```python
# DATE_BASED_TRADE_DAY_ITER
for trade_date in trading_days:
    df = handler.download(data_type=FUND_DATA, trade_date=trade_date)
    # 返回单日全市场数据
```

### 存储方式

**修改前：**
```
raw/fund/moneyflow/
├── 20250102_moneyflow.csv  (全市场股票)
├── 20250103_moneyflow.csv
└── ...
```

**修改后：**
```
raw/fund/moneyflow/
├── 000001.SZ_moneyflow.csv  (单股票历史)
├── 000002.SZ_moneyflow.csv
└── ...
```

### 缺口检测

**修改前：**
- 不包含上市日期调整

**修改后：**
- 包含上市日期调整（与 stock_daily 一致）

---

## ✅ 验证点

1. 下载：按 trade_date 逐日下载全市场数据
2. 写入：按 symbol 分文件写入（复用 stock 逻辑）
3. 缺口检测：包含上市日期调整
4. 元数据：按 symbol 更新元数据
5. 性能：单股票查询只需读1个文件

---

**迁移方案完成时间：** 2025-11-06 22:30
