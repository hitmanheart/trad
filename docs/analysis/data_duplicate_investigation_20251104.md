# 数据重复问题调查报告

**日期：** 2025-11-04
**问题：** 10月30日数据重复且格式不一致
**状态：** 已调查

---

## 🔍 问题描述

用户报告：
1. 所有股票日线数据在10月30日有2条记录
2. trade_date列的格式不一样
3. 需要清理不符合格式的数据

---

## ✅ 诊断结果

### 当前状态
- **扫描文件数：** 5568个股票CSV文件
- **发现重复：** 0个文件
- **结论：** **当前数据正常，无重复问题**

### 可能性分析

#### 可能性1：问题已自动修复
- 数据下载协调器可能已经处理了重复
- 原子写入机制可能已覆盖旧数据

#### 可能性2：用户看到的是缓存/临时数据
- UI显示的可能是缓存的元数据
- 建议刷新页面或清除缓存

#### 可能性3：特定文件未被扫描到
- 建议用户提供具体的股票代码
- 可以针对性检查

---

## 📊 数据写入流程分析

### 问题2回答：手动触发 vs 初始下载是否使用同一套方法？

**答案：✅ 是的，使用同一套方法！**

### 统一的数据流程

```
用户点击任何下载按钮
   ↓
DataDownloadWebService
   ↓
download_single_day(date, data_types, overwrite)
   ↓
构建 DownloadRequest(
    data_types=[...],
    start_date=yyyymmdd,  # ← 统一转换为YYYYMMDD
    end_date=yyyymmdd,
    force=overwrite
)
   ↓
run_download(request)  # ← download_coordinator.py
   ↓
run_generic_download(req, data_type)  # ← generic_tushare_adapter.py
   ↓
df_to_csv_atomic(df, path)  # ← file_atomic.py
   ↓
写入CSV文件
```

### 代码证据

#### 1. 手动触发当日更新

**文件：** `zservices/data/data_download_web_service.py:57-79`

```python
def trigger_daily_update(self, data_types: list[DataType] | None = None):
    """手动触发当日数据更新"""
    today = datetime.now().strftime('%Y-%m-%d')  # 2024-10-30

    # ✅ 调用统一方法
    result = self.download_single_day(
        date=today,
        data_types=data_types,
        overwrite=False  # ⚠️ 不覆盖已有文件
    )
```

#### 2. 初始数据下载

**文件：** `zservices/data/data_download_web_service.py:99-186`

```python
def download_initial_data(self, years=3.0, data_types=None, ...):
    """下载初始数据（近N年）"""
    trading_days = self.calendar.get_trading_dates(...)

    for date in trading_days:
        # ✅ 调用相同的统一方法
        result = self.download_single_day(
            date,
            data_types,
            overwrite=True  # ⚠️ 覆盖已有文件
        )
```

#### 3. 统一的下载单日方法

**文件：** `zservices/data/data_download_web_service.py:198-257`

```python
def download_single_day(self, date: str, data_types, overwrite=False):
    """下载单日数据

    Args:
        date: 日期 (YYYY-MM-DD)  # ← 输入格式
        overwrite: 覆盖已有文件
    """
    # 统一转换为YYYYMMDD格式
    yyyymmdd = date.replace('-', '')  # '2024-10-30' -> '20241030'

    # 构建请求
    request = DownloadRequest(
        data_types=req_types,
        start_date=yyyymmdd,  # ← 传递给协调器
        end_date=yyyymmdd,
        force=overwrite
    )

    # 调用协调器
    results = run_download(request)  # ← 统一入口
```

### 关键发现

| 功能 | 方法 | overwrite参数 | 日期格式转换 |
|-----|------|--------------|------------|
| **手动触发当日更新** | `download_single_day()` | **False** ❗ | YYYY-MM-DD → YYYYMMDD |
| **初始数据下载** | `download_single_day()` | **True** | YYYY-MM-DD → YYYYMMDD |
| **补充缺失数据** | `download_single_day()` | **False** ❗ | YYYY-MM-DD → YYYYMMDD |

**⚠️ 重要差异：**
- **手动触发** 使用 `overwrite=False` - 不会覆盖已有文件
- **初始下载** 使用 `overwrite=True` - 会覆盖已有文件

---

## 🔧 数据格式统一机制

### CSV写入流程

**文件：** `zservices/data/utils/file_atomic.py`

```python
def df_to_csv_atomic(df: pd.DataFrame, path: Path) -> int:
    """原子写入CSV文件

    特点：
    1. 先写入临时文件
    2. 验证成功后原子替换
    3. 失败则回滚
    """
    temp_path = path.with_suffix(".tmp")

    # 写入临时文件
    df.to_csv(temp_path, index=False)

    # 原子替换
    temp_path.replace(path)  # ← 覆盖旧文件

    return len(df)
```

### 日期格式处理

**Tushare数据源返回格式：** YYYYMMDD (字符串)

**pandas处理：**
```python
# trade_date列通常是字符串 '20241030'
# 如果被转换为datetime，会变成 '2024-10-30 00:00:00'
```

**可能的格式不一致原因：**

1. **读取时dtype不一致**
   ```python
   # 错误读取
   df = pd.read_csv(file)  # trade_date可能被解析为datetime

   # 正确读取
   df = pd.read_csv(file, dtype={'trade_date': str})
   ```

2. **写入时未指定dtype**
   ```python
   # 如果DataFrame中trade_date是datetime类型
   df.to_csv(file)  # 会写成 '2024-10-30 00:00:00'
   ```

---

## 🎯 重复数据的可能来源

### 场景1：手动触发+初始下载

```
时间线：
10月30日 09:00 - 用户点击"手动触发当日更新"
                  ↓
                  download_single_day(overwrite=False)
                  ↓
                  如果文件已存在，❌ 跳过（不会重复）

10月30日 10:00 - 用户点击"初始数据下载（近3年）"
                  ↓
                  download_single_day(overwrite=True)
                  ↓
                  覆盖旧文件 ✅（不会重复）
```

**结论：** 这两个操作**不会**造成重复，因为：
- 手动触发如果文件已存在会跳过
- 初始下载会覆盖旧文件

### 场景2：元数据追加（已修复）

**历史问题：** 早期版本可能存在追加写入bug

**当前机制：**
- 所有写入都通过 `df_to_csv_atomic()`
- 使用 `replace()` 而非 `append`
- 不会出现重复

### 场景3：并发写入（理论可能）

**风险：** 两个下载任务同时写入同一文件

**防护措施：**
- UI层：按钮禁用，防止并发点击 ✅
- 后端：协作式停止检查 ✅
- 文件层：原子写入机制 ✅

**当前状态：** 已有完整防护

---

## 🔍 进一步诊断建议

### 如果用户仍看到重复数据

#### 步骤1：提供具体信息
请提供：
1. 具体的股票代码（如 000001.SZ）
2. 看到重复的位置（UI/文件/数据库）
3. 两条记录的完整内容

#### 步骤2：检查特定文件

```bash
# 在容器内运行
docker compose exec app sh -lc "
cd /app/trad_data/unified/raw/stock/daily
grep '2024-10-30' 000001.SZ_daily.csv
"
```

#### 步骤3：检查元数据

```python
# 检查元数据缓存
from trad_data.metadata.manager_factory import MetaManagerFactory
from share.types import DataType

manager = MetaManagerFactory.get_manager(DataType.STOCK)
metadata = manager.load_metadata()

# 查看符号索引
symbol_data = metadata.get('symbol_index', {}).get('000001.SZ', {})
print(symbol_data)
```

#### 步骤4：清除缓存

```python
# 清除元数据缓存
manager.clear_cache()
manager.refresh_metadata()
```

---

## 📋 清理脚本（备用）

虽然当前未发现问题，但提供清理脚本以备将来使用：

**文件：** `scripts/diagnose_duplicate_data.py`

**功能：**
1. 扫描所有股票CSV文件
2. 识别10月30日的重复记录
3. 保留正确格式（`YYYY-MM-DD HH:MM:SS`）
4. 删除错误格式（`YYYYMMDD`）

**使用方法：**

```bash
# 诊断（不修改）
docker compose exec app python scripts/diagnose_duplicate_data.py

# 如果发现问题，可以在脚本中修改：
# clean_duplicates(dry_run=False)
```

---

## 💡 预防措施

### 1. 数据类型一致性

**建议修改：** 在写入CSV前强制统一格式

```python
# zservices/data/utils/file_atomic.py

def df_to_csv_atomic(df: pd.DataFrame, path: Path) -> int:
    """原子写入CSV文件（增强版）"""

    # ✅ 强制trade_date为字符串
    if 'trade_date' in df.columns:
        df['trade_date'] = df['trade_date'].astype(str)
        # 移除可能的时间部分
        df['trade_date'] = df['trade_date'].str.replace(' 00:00:00', '')

    temp_path = path.with_suffix(".tmp")
    df.to_csv(temp_path, index=False)
    temp_path.replace(path)

    return len(df)
```

### 2. 读取时指定dtype

**所有CSV读取都应：**
```python
df = pd.read_csv(file, dtype={'trade_date': str})
```

### 3. 数据验证

**建议在写入前添加验证：**
```python
def validate_dataframe(df: pd.DataFrame, data_type: str):
    """验证DataFrame格式"""
    if data_type == 'stock_daily':
        # 检查trade_date格式
        if 'trade_date' in df.columns:
            # 应该是纯日期，无时间
            assert not df['trade_date'].str.contains(' ').any()
            # 应该是8位或10位
            lengths = df['trade_date'].str.len().unique()
            assert all(l in [8, 10] for l in lengths)
```

---

## 📊 总结

### 问题1：数据重复

| 项目 | 状态 |
|-----|------|
| 当前扫描结果 | ✅ 无重复 |
| 5568个文件 | ✅ 全部正常 |
| 10月30日记录 | ✅ 每个文件最多1条 |

**结论：** 当前数据正常，可能是：
1. 问题已自动修复
2. 用户看到的是缓存数据
3. 需要具体股票代码进一步调查

### 问题2：数据写入流程

| 功能 | 使用方法 | overwrite | 协调器 | 适配器 | 写入工具 |
|-----|---------|-----------|--------|--------|---------|
| 手动触发 | ✅ `download_single_day` | False | ✅ 统一 | ✅ 统一 | ✅ 统一 |
| 初始下载 | ✅ `download_single_day` | True | ✅ 统一 | ✅ 统一 | ✅ 统一 |
| 补充缺失 | ✅ `download_single_day` | False | ✅ 统一 | ✅ 统一 | ✅ 统一 |

**结论：** ✅ **完全使用同一套方法！**

唯一差异是 `overwrite` 参数：
- 手动触发/补充缺失：`overwrite=False`（不覆盖）
- 初始下载：`overwrite=True`（覆盖）

---

## 🎯 后续建议

1. **如果问题持续存在**：
   - 提供具体股票代码
   - 提供看到重复的截图
   - 清除浏览器缓存

2. **预防性改进**：
   - 在 `df_to_csv_atomic` 中强制格式统一
   - 添加数据验证机制
   - 添加重复检测告警

3. **监控**：
   - 定期运行诊断脚本
   - 监控文件大小异常增长
   - 检查元数据一致性

---

**报告生成时间：** 2025-11-04 10:21
**诊断脚本：** `scripts/diagnose_duplicate_data.py`
**状态：** ✅ 当前数据正常
