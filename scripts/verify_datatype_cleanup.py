#!/usr/bin/env python3
"""验证 DataType 文件清理"""

import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

print("=" * 80)
print("DataType 文件清理验证")
print("=" * 80)

# 1. 验证新文件可用
print("\n1. 验证新 DataType 文件:")
try:
    from share.types import DataType

    types_count = len(DataType.get_all_types())
    print("   ✅ share.types.data_types 导入正常")
    print(f"   📊 数据类型数量: {types_count} 种")
except Exception as e:
    print(f"   ❌ 导入失败: {e}")
    sys.exit(1)

# 2. 验证旧文件已删除
print("\n2. 验证旧 DataType 文件:")
# 使用 importlib.util.find_spec 来检查模块是否存在，而不是直接导入
spec = importlib.util.find_spec("trad_data.data_type_definitions")
if spec is not None:
    print("   ❌ 旧文件仍可导入（未删除）")
    sys.exit(1)
else:
    print("   ✅ 旧文件已成功删除")

# 3. 验证临时脚本已删除
print("\n3. 验证临时脚本:")
scripts_to_check = [
    Path("/app/scripts/final_enhanced_cleanup_check.py"),
    Path("/app/scripts/testing/datatype_migration_test.py"),
]

all_deleted = True
for script in scripts_to_check:
    if script.exists():
        print(f"   ❌ {script.name} 仍存在")
        all_deleted = False
    else:
        print(f"   ✅ {script.name} 已删除")

# 4. 列出当前数据类型
print("\n4. 当前数据类型:")
core_types = [
    t for t in DataType.get_all_types() if t not in ["stock", "market_data", "financial_data"]
]
print(f"   核心数据类型: {len(core_types)} 种")
for t in sorted(core_types):
    print(f"      - {t}")

print("\n" + "=" * 80)
if all_deleted:
    print("✅ 所有文件清理完成！")
else:
    print("⚠️  部分文件未删除")
print("=" * 80)
