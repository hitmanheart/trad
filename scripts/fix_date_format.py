#!/usr/bin/env python3
"""
统一元数据日期格式

将所有YYYYMMDD格式转换为YYYY-MM-DD格式
"""

import json
import re
from pathlib import Path
from datetime import datetime


def normalize_date_format(date_str):
    """统一日期格式为YYYY-MM-DD

    Args:
        date_str: 输入日期（YYYYMMDD或YYYY-MM-DD或null）

    Returns:
        YYYY-MM-DD格式的日期，或None
    """
    if not date_str or date_str == "null":
        return None

    date_str = str(date_str).strip()

    # 如果是YYYYMMDD格式，转换为YYYY-MM-DD
    if len(date_str) == 8 and date_str.isdigit():
        return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

    # 如果已经是YYYY-MM-DD格式，直接返回
    if re.match(r'^\d{4}-\d{2}-\d{2}$', date_str):
        return date_str

    # 其他格式，记录警告
    print(f"    ⚠️  未知日期格式: {date_str}")
    return date_str


def fix_metadata_file(filepath):
    """修正单个元数据文件的日期格式

    Args:
        filepath: 元数据文件路径

    Returns:
        修正统计信息
    """
    print(f"\n📝 处理: {filepath.name}")

    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)

    symbol_index = data.get('symbol_index', {})
    if not symbol_index:
        print(f"  ⚠️  未找到symbol_index")
        return {'skipped': True}

    total = len(symbol_index)
    fixed = 0
    already_ok = 0

    for symbol, info in symbol_index.items():
        start_date = info.get('start_date')
        end_date = info.get('end_date')

        # 检查是否需要修正
        start_needs_fix = start_date and len(str(start_date)) == 8
        end_needs_fix = end_date and len(str(end_date)) == 8

        if start_needs_fix or end_needs_fix:
            if start_needs_fix:
                info['start_date'] = normalize_date_format(start_date)
            if end_needs_fix:
                info['end_date'] = normalize_date_format(end_date)
            fixed += 1
        else:
            already_ok += 1

    # 更新last_updated时间
    data['last_updated'] = datetime.now().isoformat()

    # 保存修正后的文件
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"  ✅ 完成: 总计{total}, 修正{fixed}, 已正常{already_ok}")

    return {
        'total': total,
        'fixed': fixed,
        'already_ok': already_ok,
    }


def main():
    """主函数"""
    print("=" * 80)
    print("元数据日期格式统一工具")
    print("=" * 80)

    metadata_dir = Path("trad_data/unified/metadata")

    metadata_files = list(metadata_dir.glob("*.meta.json"))

    if not metadata_files:
        print("\n❌ 未找到元数据文件")
        return

    print(f"\n找到 {len(metadata_files)} 个元数据文件")

    total_stats = {
        'total': 0,
        'fixed': 0,
        'already_ok': 0,
    }

    for filepath in metadata_files:
        stats = fix_metadata_file(filepath)

        if not stats.get('skipped'):
            total_stats['total'] += stats.get('total', 0)
            total_stats['fixed'] += stats.get('fixed', 0)
            total_stats['already_ok'] += stats.get('already_ok', 0)

    print("\n" + "=" * 80)
    print("修正完成！总体统计：")
    print("=" * 80)
    print(f"总计标的数: {total_stats['total']}")
    print(f"修正: {total_stats['fixed']}")
    print(f"已正常: {total_stats['already_ok']}")
    print()
    print("✅ 所有元数据日期格式已统一为YYYY-MM-DD")


if __name__ == "__main__":
    main()
