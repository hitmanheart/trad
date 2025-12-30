#!/usr/bin/env python3
"""修复元数据的日期字段

问题：元数据的symbol_index中，start_date和end_date字段为null
解决：扫描实际CSV文件，提取日期范围，更新元数据

使用方法：
    python scripts/fix_metadata_dates.py
"""

import csv
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, Tuple, TypedDict


def extract_date_range_from_csv(csv_path: Path) -> Optional[Tuple[str, str]]:
    """从CSV文件中提取日期范围

    Args:
        csv_path: CSV文件路径

    Returns:
        (start_date, end_date) 元组，格式YYYY-MM-DD，失败返回None
    """
    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        if not rows:
            return None

        # 获取第一个和最后一个日期
        first_row = rows[0]
        last_row = rows[-1]

        start_date_str = first_row.get('date', '').strip()
        end_date_str = last_row.get('date', '').strip()

        if not start_date_str or not end_date_str:
            return None

        # 转换YYYYMMDD格式为YYYY-MM-DD
        def format_date(date_str):
            if len(date_str) == 8 and date_str.isdigit():  # YYYYMMDD
                return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
            else:
                return date_str

        start_date = format_date(start_date_str)
        end_date = format_date(end_date_str)

        return start_date, end_date

    except Exception as e:
        print(f"⚠️ 读取CSV文件失败 {csv_path.name}: {e}")
        return None


def fix_metadata_file(metadata_path: Path, data_dir: Path) -> dict:
    """修复单个元数据文件

    Args:
        metadata_path: 元数据文件路径
        data_dir: 数据目录路径

    Returns:
        修复统计信息
    """
    print(f"\n📝 处理元数据文件: {metadata_path.name}")

    # 读取元数据
    with open(metadata_path, 'r', encoding='utf-8') as f:
        metadata = json.load(f)

    symbol_index = metadata.get('symbol_index', {})
    if not symbol_index:
        print("⚠️  未找到symbol_index，跳过")
        return {'skipped': 1}

    stats = {
        'total': len(symbol_index),
        'updated': 0,
        'failed': 0,
        'already_ok': 0,
    }

    # 遍历symbol_index，更新日期字段
    for symbol, info in symbol_index.items():
        try:
            # 检查是否需要更新
            if info.get('start_date') and info.get('end_date'):
                stats['already_ok'] += 1
                continue

            # 查找对应的CSV文件
            csv_pattern = f"{symbol}_*.csv"
            csv_files = list(data_dir.glob(csv_pattern))

            if not csv_files:
                print(f"⚠️  未找到CSV文件: {csv_pattern}")
                stats['failed'] += 1
                continue

            # 提取日期范围
            csv_path = csv_files[0]
            date_range = extract_date_range_from_csv(csv_path)

            if not date_range:
                print(f"⚠️  无法提取日期范围: {csv_path.name}")
                stats['failed'] += 1
                continue

            start_date, end_date = date_range

            # 更新元数据
            info['start_date'] = start_date
            info['end_date'] = end_date
            info['last_updated'] = datetime.now().isoformat()

            # 计算记录数（从文件大小估算）
            if csv_path.exists():
                file_size_kb = csv_path.stat().st_size / 1024
                info['file_size_kb'] = round(file_size_kb, 2)

                # 估算记录数（平均每行约80字节）
                estimated_records = int(file_size_kb * 1024 / 80)
                info['record_count'] = estimated_records

            stats['updated'] += 1

            if stats['updated'] % 100 == 0:
                print(f"   已更新 {stats['updated']} 个标的...")

        except Exception as e:
            print(f"❌ 处理 {symbol} 失败: {e}")
            stats['failed'] += 1

    # 保存更新后的元数据
    with open(metadata_path, 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 元数据已更新: {metadata_path.name}")
    print(f"   总计: {stats['total']}, 更新: {stats['updated']}, 已正常: {stats['already_ok']}, 失败: {stats['failed']}")

    return stats


def main():
    """主函数"""
    print("=" * 80)
    print("元数据日期字段修复工具")
    print("=" * 80)

    # 数据根目录
    base_dir = Path("G:/gp/trad/trad_data/unified")
    metadata_dir = base_dir / "metadata"

    # 需要修复的元数据文件列表
    class MetadataConfig(TypedDict):
        metadata_file: str
        data_dir: Path

    metadata_configs: list[MetadataConfig] = [
        {
            'metadata_file': 'stock.meta.json',
            'data_dir': base_dir / 'raw/stock/daily',
        },
        {
            'metadata_file': 'fund_data.meta.json',
            'data_dir': base_dir / 'raw/fund/flow',
        },
        {
            'metadata_file': 'index_daily.meta.json',
            'data_dir': base_dir / 'raw/index/daily',
        },
        {
            'metadata_file': 'stock_technical.meta.json',
            'data_dir': base_dir / 'raw/stock/technical',
        },
    ]

    total_stats = {
        'total': 0,
        'updated': 0,
        'failed': 0,
        'already_ok': 0,
    }

    # 处理每个元数据文件
    for config in metadata_configs:
        metadata_path = metadata_dir / config['metadata_file']
        data_dir = config['data_dir']

        if not metadata_path.exists():
            print(f"\n⚠️  元数据文件不存在: {metadata_path}")
            continue

        if not data_dir.exists():
            print(f"\n⚠️  数据目录不存在: {data_dir}")
            continue

        stats = fix_metadata_file(metadata_path, data_dir)

        # 累加统计
        for key in total_stats:
            total_stats[key] += stats.get(key, 0)

    # 打印总体统计
    print("\n" + "=" * 80)
    print("修复完成！总体统计：")
    print("=" * 80)
    print(f"总计标的数: {total_stats['total']}")
    print(f"成功更新: {total_stats['updated']}")
    print(f"已正常: {total_stats['already_ok']}")
    print(f"失败: {total_stats['failed']}")
    print("\n💡 提示：请重新运行缺口分析，验证问题是否已解决。")


if __name__ == "__main__":
    main()
