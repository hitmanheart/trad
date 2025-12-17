# fund_data (moneyflow) 迁移方案 V2

**制定时间：** 2025-11-06 23:30
**目标：** 将 fund_data 从 date_based 改为 symbol_based，与 stock_daily、stock_fundamental 保持一致

---

## 📋 修改完成情况

### ✅ 已回滚的修改

1. ✅ `config/data_download_config.py` - 已回滚
2. ✅ `zservices/data/adapters/generic_tushare_adapter.py` - 已回滚
3. ✅ `zservices/data/extensions/tushare_download_handler.py` - 已回滚
4. ✅ `zservices/data/core/gap_detector.py` - 已回滚
5. ✅ `zui/pages/data_management_page.py` - 已删除降级渲染代码

### ✅ 验证通过

- ✅ 语法检查：所有文件编译通过
- ✅ Lint 检查：All checks passed!
- ✅ UI 降级渲染代码已删除

---

## 🔍 UI 初始化按钮调研

### 调用链路

```
用户点击"开始下载近N年数据"按钮
  ↓
simplified_download_tab.py:631
  web_service.download_initial_data(years=years, data_types=selected_data_types)
  ↓
data_download_web_service.py:99
  def download_initial_data(years, data_types, progress_callback)
  ↓
需要调研：download_initial_data 如何调用底层下载逻辑
```

### 关键发现

**UI层（simplified_download_tab.py:627-643）：**
```python
def download_thread():
    ws = get_web_service()
    result = ws.download_initial_data(
        years=years,
        data_types=selected_data_types,  # ← 用户选择的数据类型
        progress_callback=None
    )
```

**服务层（data_download_web_service.py:99）：**
```python
def download_initial_data(
    years: float = 3.0,
    data_types: list[DataType] | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """下载初始数据（近N年）"""
```

---

## ⚠️ 待调研问题

### 问题1：download_initial_data 如何调用底层下载逻辑？

**需要确认：**
1. 是否使用 `UnifiedDataDownloadService`？
2. 是否调用 `generic_tushare_adapter`？
3. 传递的参数是什么格式？
   - `start_date` / `end_date`？
   - 还是 `trade_date`？

### 问题2：当前 fund_data 使用的下载方式

**当前配置：**
- `DATE_BASED_RANGE_ONCE` - 按区间一次性下载
- `_download_fund_flow_range(start_date, end_date)` - 区间下载方法

**兼容性：**
- ✅ 如果 `download_initial_data` 传递 `start_date`/`end_date`，则当前方式可以工作
- ❌ 如果改为 `DATE_BASED_TRADE_DAY_ITER`，必须传递 `trade_date`

---

## 🎯 下一步调研计划

### Step 1: 调研 download_initial_data 实现

```bash
# 查看 download_initial_data 的完整实现
# 确认它如何计算日期范围
# 确认它如何调用底层下载服务
```

### Step 2: 调研 UnifiedDataDownloadService

```bash
# 查看 UnifiedDataDownloadService 如何处理 fund_data
# 确认它是否支持 trade_date 模式
# 确认它是否支持 symbol_based 存储
```

### Step 3: 制定 UI 适配方案

**选项A：修改 UI 以支持 trade_date 模式**
- 需要修改 `download_initial_data` 的实现
- 需要在下载时迭代交易日

**选项B：保持 UI 不变，仅修改底层逻辑**
- `download_initial_data` 仍然传递 `start_date`/`end_date`
- 底层适配器在接收到区间时，自动转换为 trade_date 模式

---

## 📝 临时方案：为什么当前 moneyflow 下载失败？

### 推测原因

1. **UI 正常渲染异常**
   - 原因：可能是依赖缺失或导入失败
   - 解决：已删除降级渲染代码，强制报错

2. **moneyflow 下载失败**
   - 原因：当前仍然是 `DATE_BASED_RANGE_ONCE` 模式
   - 需要验证：`download_initial_data` 是否正确调用

---

**调研继续中...待完成 download_initial_data 实现调研后继续**
