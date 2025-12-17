# fund_data (moneyflow) 迁移完成报告

**完成时间：** 2025-11-06
**迁移目标：** 将 fund_data 从 date_based 改为 symbol_based，与 stock_daily、stock_fundamental 保持一致

---

## ✅ 已完成的修改

### 1. 配置修改 ✅

**文件：** `config/data_download_config.py`

**修改内容：**
- ✅ `STORAGE_MODE_CONFIG`: FUND_DATA 从 `date_based` 改为 `symbol_based`
- ✅ `BATCH_API_CONFIG`: FUND_DATA 的 `batch` 从 `False` 改为 `True`
- ✅ 更新描述：`"个股资金流数据（按单据规模分级，按trade_date全市场下载）"`

### 2. 适配器修改 ✅

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

**修改内容：**
- ✅ 从 `DATE_BASED_RANGE_ONCE` 移到 `DATE_BASED_TRADE_DAY_ITER`
- ✅ 从 `EXPECT_EMPTY_OK` 移除 `fund_data`（改为 trade_date 模式后，空数据应该报错）
- ✅ 写入逻辑：`fund_data` 复用 `stock/stock_fundamental` 的逻辑（在 `DATE_BASED_TRADE_DAY_ITER` 分支中）
- ✅ 元数据更新：`fund_data` 复用 `stock/stock_fundamental` 的元数据更新逻辑

### 3. 下载处理器修改 ✅

**文件：** `zservices/data/extensions/tushare_download_handler.py`

**修改内容：**
- ✅ 修改 `download` 方法：`FUND_DATA` 改为按 `trade_date` 下载（与 `stock_fundamental` 一致）
- ✅ 添加 `_download_fund_data_by_trade_date` 方法（按 trade_date 下载全市场数据）
- ✅ 保留 `_download_fund_flow_range` 方法（标记为已废弃，用于向后兼容）

### 4. 缺口检测修改 ✅

**文件：** `zservices/data/core/gap_detector.py`

**修改内容：**
- ✅ 在 `_detect_gaps_for_symbol` 中添加 `FUND_DATA` 到上市日期调整逻辑
- ✅ 与 `STOCK`、`STOCK_FUNDAMENTAL`、`SHARE_CAPITAL` 保持一致

---

## 📊 修改前后对比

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

## 🔍 代码验证

### 语法检查 ✅

```bash
python -m compileall config/data_download_config.py zservices/data/adapters/generic_tushare_adapter.py zservices/data/extensions/tushare_download_handler.py zservices/data/core/gap_detector.py
# 结果：所有文件编译通过
```

### Lint 检查 ✅

```bash
ruff check --select E,F,B,I,UP config/data_download_config.py zservices/data/adapters/generic_tushare_adapter.py zservices/data/extensions/tushare_download_handler.py zservices/data/core/gap_detector.py
# 结果：All checks passed!
```

---

## 📋 修改文件清单

1. ✅ `config/data_download_config.py` - 配置修改
2. ✅ `zservices/data/adapters/generic_tushare_adapter.py` - 适配器修改
3. ✅ `zservices/data/extensions/tushare_download_handler.py` - 下载处理器修改
4. ✅ `zservices/data/core/gap_detector.py` - 缺口检测修改

---

## 🎯 统一的方式

### 1. 下载方式 ✅

- ✅ 按 `trade_date` 逐日下载全市场数据
- ✅ 使用 `DATE_BASED_TRADE_DAY_ITER` 分组
- ✅ 与 `stock`、`stock_fundamental` 保持一致

### 2. 存储方式 ✅

- ✅ `symbol_based` 模式
- ✅ 文件命名：`{symbol}_moneyflow.csv`
- ✅ 与 `stock_daily`、`stock_fundamental` 保持一致

### 3. 写入方式 ✅

- ✅ 单日全市场数据下载后，按 symbol 分组
- ✅ 使用 `ThreadPoolExecutor` 并发写入（`TUSHARE_WRITE_WORKERS=16`）
- ✅ 与 `stock`、`stock_fundamental` 复用相同逻辑

### 4. 缺口检测 ✅

- ✅ 包含上市日期调整（`_adjust_stock_date_window`）
- ✅ 基于文件扫描（不依赖元数据）
- ✅ 与 `stock`、`stock_fundamental`、`share_capital` 保持一致

### 5. 元数据更新 ✅

- ✅ 按 symbol 更新元数据
- ✅ 包含文件路径、日期范围、记录数
- ✅ 与 `stock`、`stock_fundamental` 复用相同逻辑

---

## ⚠️ 注意事项

### 1. 数据迁移

**用户要求：** 不用迁移，完整数据重新下载

**说明：**
- ✅ 代码已修改完成
- ✅ 可以直接删除旧的 `date_based` 文件
- ✅ 重新下载会按新的 `symbol_based` 方式存储

### 2. 向后兼容

**保留的方法：**
- ✅ `_download_fund_flow_range` 方法保留（标记为已废弃）
- ✅ 如果没有 `trade_date`，仍可回退到区间下载（但实际应该用 trade_date 模式）

### 3. 列名兼容

**moneyflow 数据列名：**
- ✅ 使用 `symbol` 列（MoneyFlowDataProcessor 已映射）
- ✅ 写入逻辑支持 `symbol` 和 `ts_code` 两种列名

---

## 🚀 下一步

1. ✅ 代码修改完成
2. ⏳ 等待用户确认后删除旧数据
3. ⏳ 重新下载完整数据（按新的 symbol_based 方式）

---

**迁移完成时间：** 2025-11-06 22:45
**状态：** ✅ 所有代码修改完成，等待验证
