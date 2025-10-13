#!/usr/bin/env python3
"""批量检查项目中所有Python文件的编码格式"""

import os
from pathlib import Path


def check_bom(file_path):
    """检查文件是否包含BOM"""
    with open(file_path, "rb") as f:
        first_bytes = f.read(3)
        return first_bytes.startswith(b"\xef\xbb\xbf")

def check_encoding(file_path):
    """检查文件编码"""
    has_bom = check_bom(file_path)

    # 严格使用UTF-8编码检查文件
    try:
        with open(file_path, encoding="utf-8") as f:
            _ = f.read()  # 读取文件内容但不存储到变量中，因为我们只关心是否能成功读取
        utf8_status = "正常"
    except UnicodeDecodeError as e:
        utf8_status = f"编码错误: {e} - 请确保文件使用UTF-8编码"

    return {
        "file": file_path,
        "has_bom": has_bom,
        "utf8_status": utf8_status,
    }

def scan_directory(directory):
    """扫描目录下的所有Python文件"""
    py_files = []
    for root, _dirs, files in os.walk(directory):
        for file in files:
            if file.endswith(".py"):
                py_files.append(Path(root) / file)
    return py_files

def main():
    project_root = Path(__file__).parent

    print("扫描项目中所有Python文件的编码格式...")
    print("=" * 80)

    # 扫描整个项目
    all_py_files = scan_directory(project_root)

    print(f"找到 {len(all_py_files)} 个Python文件")
    print("=" * 80)

    # 检查每个文件
    problematic_files = []
    bom_files = []

    for i, file_path in enumerate(all_py_files, 1):
        result = check_encoding(file_path)

        # 显示进度
        if i % 50 == 0 or i == len(all_py_files):
            print(f"进度: {i}/{len(all_py_files)}")

        # 记录有问题的文件
        if "非UTF-8" in result["utf8_status"] or "无法识别" in result["utf8_status"]:
            problematic_files.append(result)
            print(f"❌ {result['file']}")
            print(f"   编码状态: {result['utf8_status']}")
        elif result["has_bom"]:
            bom_files.append(result)
            print(f"⚠️  {result['file']}")
            print("   编码状态: UTF-8 with BOM")
        else:
            # 只显示有问题的文件，正常文件不显示
            pass

    print("=" * 80)
    print("\n检查结果汇总:")
    print(f"✅ 正常UTF-8文件: {len(all_py_files) - len(problematic_files) - len(bom_files)}")
    print(f"⚠️  UTF-8 with BOM文件: {len(bom_files)}")
    print(f"❌ 非UTF-8编码文件: {len(problematic_files)}")

    if bom_files:
        print("\n包含BOM的文件:")
        for file in bom_files:
            print(f"  - {file['file']}")

    if problematic_files:
        print("\n非UTF-8编码的文件:")
        for file in problematic_files:
            print(f"  - {file['file']}: {file['utf8_status']}")

    if not problematic_files and not bom_files:
        print("\n🎉 所有文件都使用UTF-8编码（无BOM）！")

if __name__ == "__main__":
    main()
