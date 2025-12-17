# 数据下载完全失败根因分析

## 问题描述

用户点击"初始数据下载"按钮后，选择stock（股票日线）类型，下载3年数据：
- 下载进程运行中
- 所有天状态：`成功0种/失败1种`
- 没有任何数据落盘
- 没有详细错误日志

## 完整流程调研

### 1. UI层（simplified_download_tab.py）

```python
# 用户点击按钮
st.session_state["pending_download_task"] = {
    "type": "初始数据下载",
    "data_types": [DataType.STOCK],  # 只选择了stock
    "params": {"years": 3.0}
}
```

### 2. 服务层（data_download_web_service.py）

```python
def download_initial_data(years=3.0, data_types=[DataType.STOCK]):
    # 分离全量和逐日类型
    one_time_types = []  # stock不在全量类型中
    daily_types = [DataType.STOCK]  # stock在逐日类型中

    # 逐日下载
    for date in trading_days:
        result = self.download_single_day(
            date,
            daily_types=[DataType.STOCK],  # ? 传入stock
            overwrite=True
        )
```

### 3. download_single_day（data_download_web_service.py）

```python
def download_single_day(date, data_types=[DataType.STOCK]):
    # 构造请求
    req_types = [dt.value for dt in data_types]  # ["stock"]
    request = DownloadRequest(
        data_types=["stock"],  # ? 正确
        start_date="20221107",
        end_date="20221107",
        symbols=None,
        force=True
    )

    # 调用协调器
    coordinator_results = run_download(request)
```

### 4. 协调器（download_coordinator.py）

**问题根源所在！**

```python
# 数据类型分组
SYMBOL_BASED = {
    "index_daily",
    "stock_technical",  # ? 问题！这个类型已删除，但还在这里
    "institutional_flow",
    "stock_fundamental",
    "share_capital",
}
DATE_BASED = {
    "stock",  # ? stock在这里
    "fund_data",
    "dragon_tiger_list",
    "hsgt_flow",
    "macro",
}

# 适配器映射
ADAPTERS: dict[str, AdapterFunc] = {
    "trading_calendar": run_trading_calendar_download,
    "stock_basic": run_stock_basic_download,
    "stock": _make_generic_adapter("stock"),  # ? 有适配器
    "stock_technical": _make_generic_adapter("stock_technical"),  # ? 问题！调用已删除类型
    ...
}

def run_download(request):
    # 请求：data_types=["stock"]
    ordered_types = _resolve_order(request)  # 解析依赖

    for dt in ordered_types:  # ["trading_calendar", "stock"]
        adapter = ADAPTERS.get(dt)  # stock有适配器

        if adapter is None:  # stock不会走这里
            # 未实现
            ...

        try:
            result, _validation = adapter(request)  # ? 调用stock适配器
            results.append(result)
        except Exception as e:  # ? 这里catch了异常
            results.append(DownloadResult(
                data_type=dt,
                success=False,
                errors=[str(e)],  # 只记录错误字符串
            ))
```

### 5. 适配器（generic_tushare_adapter.py）

**问题根源！**

```python
# DT_MAP定义
DT_MAP: dict[str, DataType] = {
    "stock": DataType.STOCK,  # ? 有映射
    "index_daily": DataType.INDEX_DAILY,
    "fund_data": DataType.FUND_FLOW_BUNDLE,
    # "stock_technical": DataType.STOCK_TECHNICAL,  # ? 已注释，没有映射
    ...
}

def run_generic_download(req: DownloadRequest, dt_key: str):
    dt_key = dt_key.strip()  # "stock"

    if dt_key not in DT_MAP:  # ? "stock"在DT_MAP中，不会报错
        raise ValueError(f"未知数据类型: {dt_key}")

    dt_enum = DT_MAP[dt_key]  # ? DataType.STOCK

    # ... 后续逻辑 ...
```

**等等！stock在DT_MAP中，应该不会失败！**

让我重新分析...

---

## 重新分析：真正的问题

### 问题1：协调器中`stock_technical`残留

`download_coordinator.py`中：
- `SYMBOL_BASED`集合包含`"stock_technical"`
- `ADAPTERS`字典包含`"stock_technical"`适配器

**但这不会影响stock下载！** 因为stock不依赖stock_technical。

### 问题2：适配器中`stock_technical`已删除

`generic_tushare_adapter.py`中：
- `DT_MAP`已注释掉`"stock_technical"`
- `SYMBOL_BASED`已注释掉`"stock_technical"`

**这也不会影响stock下载！** 因为stock不调用stock_technical。

### 问题3：真正的原因？

让我查看异常捕获和错误记录...

协调器的异常捕获：
```python
try:
    result, _validation = adapter(req)
except Exception as e:
    results.append(DownloadResult(
        data_type=dt,
        success=False,
        errors=[str(e)],  # ? 只记录字符串，不输出日志！
    ))
```

**关键问题**：异常被catch后，只记录在`DownloadResult.errors`中，**没有输出到日志**！

`download_single_day`的处理：
```python
try:
    coordinator_results = run_download(request)
except Exception as e:
    # 只有协调器抛出异常才走这里
    logger.error(...)  # 会输出日志

# 协调器返回失败结果
result_map = {r.data_type: r for r in coordinator_results}
# 检查结果
if coordinator_result and not coordinator_result.success:
    # ? 记录failed，但没有输出详细错误！
    self.status_manager.record_download_attempt(
        status='failed',
        error_msg=coordinator_result.errors[0] if coordinator_result.errors else "未知错误"
    )
```

**根本原因**：
1. 适配器抛出异常
2. 协调器catch异常，封装成失败结果（但不输出日志）
3. download_single_day接收失败结果，记录failed（但不输出详细错误日志）
4. 用户只看到"failed"，看不到真正的错误原因

---

## 如何找出真正的错误？

需要在适配器或协调器增加详细日志输出，或者查看MongoDB中记录的error_msg。

让我检查是否有详细错误记录...
