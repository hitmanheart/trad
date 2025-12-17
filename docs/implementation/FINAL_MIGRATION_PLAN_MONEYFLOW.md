# moneyflow (fund_data) 迁移到 symbol_based 最终方案

**制定时间：** 2025-11-07 00:00
**状态：** ? 全面调研完成，准备实施

---

## ? 调研总结

### 1. 所有下载路径已验证

| 路径 | 触发方式 | 调用链 | 验证结果 |
|------|---------|--------|----------|
| 初始化按钮 | UI点击 | download_initial_data → download_single_day → run_download | ? 兼容 |
| 每日更新按钮 | UI点击 | download_single_day → run_download | ? 兼容 |
| 周期性自动更新 | 定时任务 | execute_daily_data_update → run_download | ? 兼容 |

**关键发现：**
- ? 所有路径都汇聚到同一个协调器：`download_coordinator.run_download`
- ? 协调器调用 `run_generic_download(request, "fund_data")`
- ? `run_generic_download` 根据配置决定下载方式
- ? 不需要修改 UI 代码
- ? 不需要修改协调器代码

---

### 2. 核心架构分析

```
所有触发路径
  ↓
download_coordinator.run_download(DownloadRequest)
  ↓
run_generic_download(request, dt_key="fund_data")
  ↓
检查 dt_key 在哪个分组：
  - DATE_BASED_TRADE_DAY_ITER → 按交易日迭代下载，按 symbol 存储
  - DATE_BASED_RANGE_ONCE → 按区间一次性下载，按 date 存储
  ↓
调用 handler.download(trade_date=...) 或 handler.download(start_date=..., end_date=...)
  ↓
写入逻辑：
  - symbol_based：按 symbol 分文件写入
  - date_based：按 date 分文件写入
```

---

## ?? 迁移方案

### Phase 1: 配置修改

**文件：** `config/data_download_config.py`

```python
# 修改1：BATCH_API_CONFIG
DataType.FUND_FLOW_BUNDLE: {
    "api": "moneyflow",
    "params": {"trade_date": "{date}"},
    "batch": True,  # ← False 改为 True
    "desc": "个股资金流数据（按单据规模分级，按trade_date全市场下载）"
},

# 修改2：STORAGE_MODE_CONFIG
DataType.FUND_FLOW_BUNDLE: "symbol_based",  # ← date_based 改为 symbol_based
```

---

### Phase 2: 适配器修改

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

```python
# 修改1：下载分组
DATE_BASED_TRADE_DAY_ITER: set[str] = {
    "dragon_tiger_list",
    "stock",
    "institutional_flow",
    "stock_fundamental",
    "fund_data",  # ← 添加到这里
}

DATE_BASED_RANGE_ONCE: set[str] = {
    "hsgt_flow",
    "macro",
    # "fund_data",  # ← 移除
}

# 修改2：EXPECT_EMPTY_OK
EXPECT_EMPTY_OK: set[str] = {
    "hsgt_flow",
    "macro",
    "dragon_tiger_list"
    # "fund_data",  # ← 移除（改为 trade_date 模式后，空数据应该报错）
}

# 修改3：写入逻辑（复用 stock 逻辑）
elif dt_key in DATE_BASED_TRADE_DAY_ITER:
    if dt_key in ["stock", "stock_fundamental", "fund_data"]:  # ← 添加 fund_data
        # 复用 stock 的 symbol_based 批量写入逻辑
        ...

# 修改4：元数据更新（复用 stock 逻辑）
elif dt_key in DATE_BASED_TRADE_DAY_ITER:
    if dt_key in ["stock", "stock_fundamental", "fund_data"]:  # ← 添加 fund_data
        # 复用 stock 的元数据更新逻辑
        ...
```

---

### Phase 3: 下载处理器修改

**文件：** `zservices/data/extensions/tushare_download_handler.py`

```python
# 修改1：添加 trade_date 下载方法
def _download_fund_data_by_trade_date(self, trade_date: str) -> pd.DataFrame | None:
    """下载指定交易日的全市场资金流数据（moneyflow，按trade_date）"""
    try:
        return self._pro_call(
            "moneyflow",
            trade_date=trade_date,
        )
    except Exception as e:
        logger.warning(f"Download fund data by trade_date failed for {trade_date}: {e}")
        return None

# 修改2：修改 download 方法
elif data_type == DataType.FUND_FLOW_BUNDLE:
    # P3优化：改为按trade_date逐日下载全市场数据（与stock_fundamental一致）
    if trade_date:
        return self._download_fund_data_by_trade_date(trade_date)
    # 向后兼容：如果没有trade_date，则按区间下载（但实际应该用trade_date模式）
    return self._download_fund_flow_range(start_date, end_date)
```

---

### Phase 4: 缺口检测修改

**文件：** `zservices/data/core/gap_detector.py`

```python
# 修改：添加 FUND_DATA 到上市日期调整逻辑
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL, DataType.FUND_FLOW_BUNDLE):
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
```

---

## ? 验证点

### 1. 代码验证

```bash
# 语法检查
docker compose exec app sh -lc "python -m compileall <modified_files>"

# Lint 检查
docker compose exec app sh -lc "ruff check --select E,F,B,I,UP <modified_files>"
```

### 2. 功能验证

**测试场景1：UI 初始化按钮**
1. 选择 moneyflow 数据类型
2. 选择近3年
3. 点击"开始下载"
4. 验证：数据按 symbol 分文件存储在 `raw/fund/moneyflow/`

**测试场景2：UI 每日更新按钮**
1. 点击"开始今日更新"
2. 验证：moneyflow 数据正常下载
3. 验证：数据按 symbol 分文件存储

**测试场景3：周期性自动更新**
1. 等待定时任务触发（17:30）
2. 检查日志：moneyflow 下载成功
3. 验证：数据按 symbol 分文件存储

### 3. 性能验证

**预期性能提升：**
- 单股票查询：从读取750个文件 → 读取1个文件（750倍提升）
- 批量查询100股票：从750秒 → 1秒（750倍提升）
- 内存占用：从300MB → 1MB（300倍降低）

---

## ?? 实施步骤

1. ? 全面调研完成
2. ? 应用代码修改（4个文件）
3. ? 验证代码语法和 Lint
4. ? 删除旧的 date_based 文件
5. ? 重启服务
6. ? 测试场景1：UI 初始化按钮
7. ? 测试场景2：UI 每日更新按钮
8. ? 测试场景3：等待自动更新
9. ? 性能验证
10. ? 生成最终报告

---

**方案制定完成时间：** 2025-11-07 00:00
**准备状态：** ? 可以开始实施
