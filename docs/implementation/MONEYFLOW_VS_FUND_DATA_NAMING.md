# moneyflow vs fund_data 命名关系说明

**说明时间：** 2025-11-07 02:00
**目的：** 澄清 moneyflow 和 fund_data 的关系

---

## ?? 命名关系

### 用户视角（UI层）

**用户看到的：**
```
数据类型选择框：
? 个股资金流 / Stock Moneyflow
```

**用户理解：**
- 我选择的是 **moneyflow**（资金流数据）

---

### 系统内部（代码层）

**数据类型枚举：**
```python
# share/types/business/data_types.py
class DataType:
    FUND_DATA = "fund_data"      # ← 内部类型名
    MONEYFLOW = "moneyflow"       # ← 另一个内部类型名（未使用）
```

**UI到内部的映射：**
```python
# zui/pages/data_management_page_modules/simplified_download_tab.py:208
DATA_TYPE_LABELS = {
    DataType.FUND_FLOW_BUNDLE: "个股资金流 / Stock Moneyflow",  # ← UI显示
}
```

**配置中的命名：**
```python
# config/data_download_config.py:63-67
DataType.FUND_FLOW_BUNDLE: {
    "api": "moneyflow",  # ← Tushare API 名称
    "desc": "个股资金流数据"
}
```

---

## ?? 为什么这样命名？

### 历史原因

1. **内部类型名**：`FUND_DATA`（基金/资金数据的统称）
2. **Tushare API**：`moneyflow`（具体的资金流向接口）
3. **UI显示**：`个股资金流 / Stock Moneyflow`（用户友好名称）

### 映射关系

```
用户选择：个股资金流 / Stock Moneyflow
    ↓
内部类型：DataType.FUND_FLOW_BUNDLE
    ↓
API调用：pro.moneyflow(trade_date)
    ↓
数据内容：个股资金流向（小单/中单/大单/超大单）
```

---

## ? 为什么我一直说 fund_data？

**原因：我在看代码中的内部类型名**

**代码中的实际名称：**
- 配置键：`"fund_data"` ?
- 枚举值：`DataType.FUND_FLOW_BUNDLE` ?
- 日志输出：`dt_key="fund_data"` ?
- 文件路径：`raw/fund/moneyflow/` ??（目录名用的是fund，文件名用的是moneyflow）

**您说的是：**
- UI 显示：`个股资金流 / Stock Moneyflow` ?
- 您的理解：`moneyflow`（完全正确）?

---

## ?? 统一说法

### 以后我应该这样说：

**对用户说：**
- ? "moneyflow 数据"（您熟悉的名称）
- ? "个股资金流数据"（业务名称）

**解释技术细节时：**
- ? "moneyflow（内部类型名 fund_data）"
- ? 先用您的名称，再说明内部映射

### 完整映射表

| 层级 | 名称 | 说明 |
|------|------|------|
| **用户UI** | 个股资金流 / Stock Moneyflow | UI显示 |
| **用户理解** | moneyflow | 业务名称 |
| **代码枚举** | DataType.FUND_FLOW_BUNDLE | Python代码 |
| **配置键** | "fund_data" | 配置字典键 |
| **Tushare API** | pro.moneyflow() | API方法名 |
| **文件目录** | raw/fund/moneyflow/ | 存储路径 |
| **文件名** | {symbol}_moneyflow.csv | 文件命名 |

---

## ?? 我的问题

**混淆原因：**
- 我一直在看代码中的 `dt_key="fund_data"`
- 没有意识到这会让您困惑

**正确做法：**
- ? 用您的语言：**moneyflow**
- ? 解释技术细节时：**moneyflow（内部类型名fund_data）**

---

**非常抱歉造成混淆！以后我会用 "moneyflow" 来称呼这个数据类型。** ??

---

## ? 当前状态

**修复完成：**
1. ? moneyflow 配置已移到正确分组
2. ? 服务已重启
3. ? 失败任务已清理

**您现在可以重新测试 moneyflow 数据下载了！**
