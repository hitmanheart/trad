# 日期格式统一修复方案

**问题确认时间**: 2025-10-20
**问题类型**: 元数据日期格式混用
**影响范围**: 3个元数据文件

---

## 📊 问题诊断

### 元数据文件日期格式统计

| 元数据文件 | 总计 | YYYYMMDD格式 | YYYY-MM-DD格式 | null | 问题严重度 |
|-----------|------|-------------|---------------|------|----------|
| **stock.meta.json** | 5260 | 1970 (37.5%) | 3288 (62.5%) | 2 | 🔴 **严重** |
| **index_daily.meta.json** | 5 | 5 (100%) | 0 (0%) | 0 | 🟡 **中等** |
| **fund_data.meta.json** | 0 | - | - | - | 🟡 **空索引** |
| **stock_technical.meta.json** | ❓ | ❓ | ❓ | ❓ | ❓ **待检查** |

**发现**:
1. ✅ **stock.meta.json 混用两种格式** - 37.5% vs 62.5%
2. ✅ **index_daily.meta.json 全部YYYYMMDD格式** - 需要统一转换
3. ⚠️ **fund_data.meta.json symbol_index为空** - 可能元数据构建失败
4. ❓ **stock_technical.meta.json** - 未检查（可能也有问题）

---

## 🎯 用户建议方案（推荐）

### 方案：删除重建

**核心思路**:
- 🗑️ 删除不一致的元数据文件
- 🔄 保留CSV数据文件（无需重新下载）
- 🔧 运行一次下载任务，触发元数据重建

**优势**:
- ✅ 彻底解决格式不一致
- ✅ 无需编写复杂的迁移脚本
- ✅ 元数据扫描逻辑会自动统一格式
- ✅ CSV数据无损（无需重新下载）

---

## 📋 实施步骤

### Step 1: 备份现有元数据（安全起见）

```bash
# 创建备份目录
mkdir -p trad_data/unified/metadata_backup_20251020

# 备份所有元数据文件
cp trad_data/unified/metadata/*.meta.json trad_data/unified/metadata_backup_20251020/

# 确认备份成功
ls -lh trad_data/unified/metadata_backup_20251020/
```

**预期输出**:
```
fund_data.meta.json       1.2M
index_daily.meta.json     1.7K
stock.meta.json           1.4M
stock_technical.meta.json 681K
```

---

### Step 2: 删除不一致的元数据文件

```bash
# 删除问题元数据
rm trad_data/unified/metadata/stock.meta.json
rm trad_data/unified/metadata/index_daily.meta.json
rm trad_data/unified/metadata/fund_data.meta.json
rm trad_data/unified/metadata/stock_technical.meta.json

# 确认删除成功
ls trad_data/unified/metadata/
# 应该只剩下备份目录
```

---

### Step 3: 触发元数据重建

**方式A: 运行下载任务（推荐）**

```bash
# 运行统一下载任务（会自动刷新元数据）
python -m zservices.jobs.unified_data_download_job
```

**工作原理**:
1. 下载任务完成后（即使无缺口）
2. 自动调用 `manager.refresh_cache()`
3. 扫描所有CSV文件
4. 提取start_date/end_date（统一转换为YYYY-MM-DD格式）
5. 导出到metadata.json

---

**方式B: 手动刷新元数据（更快）**

```bash
# 创建临时脚本
cat > /tmp/rebuild_metadata.py << 'EOF'
#!/usr/bin/env python3
"""手动重建元数据"""

from trad_data.metadata.manager_factory import MetaManagerFactory

data_types = ["stock", "index_daily", "fund_data", "stock_technical"]

for data_type in data_types:
    print(f"\n🔄 重建 {data_type} 元数据...")

    manager = MetaManagerFactory.get_manager(data_type)
    if manager is None:
        print(f"❌ 未找到 {data_type} 的元数据管理器")
        continue

    # 强制刷新缓存（重新扫描CSV文件）
    manager.refresh_cache()

    # 导出到metadata.json
    manager.export_metadata()

    print(f"✅ {data_type} 元数据已重建")

print("\n✅ 所有元数据重建完成！")
EOF

# 执行脚本
python /tmp/rebuild_metadata.py
```

**预期输出**:
```
🔄 重建 stock 元数据...
扫描目录: trad_data/unified/raw/stock/daily
扫描文件数: 5260
✅ stock 元数据已重建

🔄 重建 index_daily 元数据...
扫描目录: trad_data/unified/raw/index/daily
扫描文件数: 7
✅ index_daily 元数据已重建

...
```

---

### Step 4: 验证日期格式统一

```bash
# 检查stock元数据的日期格式
python -c "
import json
import re

with open('trad_data/unified/metadata/stock.meta.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

symbol_index = data.get('symbol_index', {})

# 检查前10个样本
for symbol, info in list(symbol_index.items())[:10]:
    start_date = info.get('start_date')
    end_date = info.get('end_date')

    # 验证格式
    if re.match(r'^\d{4}-\d{2}-\d{2}$', str(start_date)):
        status = '✅'
    else:
        status = '❌'

    print(f'{status} {symbol}: {start_date} ~ {end_date}')
"
```

**预期输出（全部✅）**:
```
✅ 000001.SZ: 2000-05-25 ~ 2025-10-17
✅ 000002.SZ: 1991-01-29 ~ 2025-10-17
✅ 000006.SZ: 1992-04-27 ~ 2025-10-17
...
```

---

### Step 5: 验证元数据完整性

```bash
# 检查元数据文件大小
ls -lh trad_data/unified/metadata/

# 检查symbol_index数量
python -c "
import json

files = [
    ('stock', 'trad_data/unified/metadata/stock.meta.json'),
    ('index_daily', 'trad_data/unified/metadata/index_daily.meta.json'),
    ('fund_data', 'trad_data/unified/metadata/fund_data.meta.json'),
    ('stock_technical', 'trad_data/unified/metadata/stock_technical.meta.json'),
]

for name, path in files:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        symbol_count = len(data.get('symbol_index', {}))
        last_updated = data.get('last_updated', 'unknown')

        print(f'{name:20} | 标的数:{symbol_count:5} | 更新时间:{last_updated}')
    except FileNotFoundError:
        print(f'{name:20} | ❌ 文件不存在')
"
```

**预期输出**:
```
stock                | 标的数: 5260 | 更新时间:2025-10-20T15:30:00
index_daily          | 标的数:    7 | 更新时间:2025-10-20T15:30:00
fund_data            | 标的数: 5000 | 更新时间:2025-10-20T15:30:00
stock_technical      | 标的数: 5260 | 更新时间:2025-10-20T15:30:00
```

---

## ✅ 验收标准

### 1. 日期格式统一

```bash
# 所有start_date/end_date必须符合YYYY-MM-DD格式
python -c "
import json, re

with open('trad_data/unified/metadata/stock.meta.json', 'r') as f:
    data = json.load(f)

total = len(data['symbol_index'])
valid = sum(1 for info in data['symbol_index'].values()
            if re.match(r'^\d{4}-\d{2}-\d{2}$', str(info.get('start_date', ''))))

print(f'YYYY-MM-DD格式: {valid}/{total} ({valid/total*100:.1f}%)')
assert valid == total, '日期格式不统一！'
print('✅ 日期格式验证通过')
"
```

### 2. 元数据数量正确

```bash
# stock元数据应有5260个标的
python -c "
import json

with open('trad_data/unified/metadata/stock.meta.json', 'r') as f:
    data = json.load(f)

count = len(data['symbol_index'])
assert count == 5260, f'stock标的数不符: {count}'
print(f'✅ stock标的数正确: {count}')
"
```

### 3. start_date/end_date非null

```bash
# 所有标的必须有start_date和end_date
python -c "
import json

with open('trad_data/unified/metadata/stock.meta.json', 'r') as f:
    data = json.load(f)

null_dates = [
    symbol for symbol, info in data['symbol_index'].items()
    if info.get('start_date') is None or info.get('end_date') is None
]

if null_dates:
    print(f'❌ 发现{len(null_dates)}个标的日期为null')
    for symbol in null_dates[:10]:
        print(f'   - {symbol}')
    raise AssertionError('存在null日期')
else:
    print('✅ 所有标的日期字段正常')
"
```

---

## 🔧 代码修正（确保未来格式统一）

**文件**: `trad_data/metadata/data_meta_manager.py`

**问题代码定位**: `_calculate_metadata()` 方法中的日期提取逻辑

**修正方案**:

```python
# 在 _calculate_metadata() 中统一日期格式转换

def _normalize_date_format(self, date_str: str) -> str:
    """统一日期格式为YYYY-MM-DD

    Args:
        date_str: 输入日期（YYYYMMDD或YYYY-MM-DD）

    Returns:
        YYYY-MM-DD格式的日期
    """
    if not date_str or date_str == "null":
        return None

    # 去除空格
    date_str = str(date_str).strip()

    # 如果是YYYYMMDD格式，转换为YYYY-MM-DD
    if len(date_str) == 8 and date_str.isdigit():
        return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

    # 如果已经是YYYY-MM-DD格式，直接返回
    if len(date_str) == 10 and date_str[4] == '-' and date_str[7] == '-':
        return date_str

    # 其他格式，记录警告并返回原值
    self.logger.warning(f"未知日期格式: {date_str}")
    return date_str

# 在提取日期时调用
symbol_info = {
    "start_date": self._normalize_date_format(first_row.get("date")),
    "end_date": self._normalize_date_format(last_row.get("date")),
    ...
}
```

---

## 📝 总结

### 问题根源
- 不同批次下载使用了不同的日期解析逻辑
- CSV文件的date字段本身可能混用两种格式
- 元数据扫描时未统一转换

### 解决方案
1. ✅ **短期**: 删除元数据 + 重建（用户建议）
2. ✅ **长期**: 修改代码，强制统一格式转换

### 预计耗时
- 备份: 1分钟
- 删除: 1分钟
- 重建元数据: 5-10分钟（扫描5260个文件）
- 验证: 2分钟

**总计**: 约15分钟

---

**创建时间**: 2025-10-20
**版本**: v1.0
**状态**: 待执行
