#!/usr/bin/env python3
"""
数据状态检查脚本
"""

from datetime import datetime
from pathlib import Path


def check_data_status():
    """检查当前数据状态"""
    print("=== 数据状态检查 ===")
    
    # 检查数据目录结构
    data_dir = Path('/app/trad_data')
    print(f"数据根目录存在: {data_dir.exists()}")
    
    if not data_dir.exists():
        print("数据目录不存在，需要先创建")
        return
    
    # 检查股票数据
    stock_dirs = [
        data_dir / 'unified' / 'raw' / 'stock' / 'daily',
        Path('/app/data/stock_data'),
        Path('/app/data/raw_data/stock')
    ]
    
    print("\n=== 股票数据检查 ===")
    for stock_dir in stock_dirs:
        print(f"检查目录: {stock_dir}")
        if stock_dir.exists():
            csv_files = list(stock_dir.glob('*.csv'))
            print(f"  - 存在: 是, CSV文件数量: {len(csv_files)}")
            if csv_files:
                print("  - 示例文件:")
                for f in csv_files[:3]:
                    print(f"    * {f.name}")
                    # 检查文件大小和修改时间
                    stat = f.stat()
                    size_mb = stat.st_size / (1024 * 1024)
                    mtime = datetime.fromtimestamp(stat.st_mtime)
                    print(f"      大小: {size_mb:.2f}MB, 修改时间: {mtime}")
        else:
            print("  - 存在: 否")
    
    # 检查其他数据类型
    print("\n=== 其他数据检查 ===")
    other_dirs = [
        ('基金数据', data_dir / 'fund_data'),
        ('指数数据', data_dir / 'index_data'),
        ('新闻数据', data_dir / 'news_data'),
        ('财务数据', data_dir / 'financial_data')
    ]
    
    for name, dir_path in other_dirs:
        if dir_path.exists():
            files = list(dir_path.rglob('*.*'))
            print(f"{name}: 存在, 文件数量: {len(files)}")
        else:
            print(f"{name}: 不存在")
    
    print("\n=== 数据下载建议 ===")
    print("1. 如果没有股票数据，建议先运行数据下载功能")
    print("2. 可以通过Web界面的数据管理页面进行下载")
    print("3. 或者使用命令行工具进行批量下载")

if __name__ == '__main__':
    check_data_status()
