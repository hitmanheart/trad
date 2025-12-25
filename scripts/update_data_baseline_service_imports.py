#!/usr/bin/env python3
"""更新data_baseline_service导入路径的脚本"""

import os
import re


def update_file_imports(file_path: str) -> bool:
    """更新单个文件中的导入语句"""
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        print(f"跳过非UTF-8文件: {file_path}")
        return False
    original_content = content
    # 更新导入路径
    content = re.sub(
        r"from services\.data_baseline_service import",
        "from zservices.data.data_baseline_service import",
        content,
    )
    content = re.sub(
        r"import services\.data_baseline_service",
        "import zservices.data.data_baseline_service",
        content,
    )
    if content != original_content:
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"已更新: {file_path}")
        return True
    return False


def find_affected_files(root_dir: str) -> list:
    """查找包含data_baseline_service导入的文件"""
    affected_files = []
    for root, dirs, files in os.walk(root_dir):
        # 跳过一些目录
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and d not in ["__pycache__", "node_modules"]
        ]
        for file in files:
            if file.endswith(".py"):
                file_path = os.path.join(root, file)
                try:
                    with open(file_path, encoding="utf-8") as f:
                        content = f.read()
                    if (
                        "from zservices.data.data_baseline_service import" in content
                        or "import zservices.data.data_baseline_service" in content
                    ):
                        affected_files.append(file_path)
                except UnicodeDecodeError:
                    continue
                except Exception as e:
                    print(f"读取文件失败 {file_path}: {e}")
                    continue
    return affected_files


def main():
    """主函数"""
    root_dir = "."
    print("正在查找包含data_baseline_service导入的文件...")
    affected_files = find_affected_files(root_dir)
    print(f"找到 {len(affected_files)} 个需要更新的文件")
    updated_count = 0
    for file_path in affected_files:
        if update_file_imports(file_path):
            updated_count += 1
    print(f"\n更新完成!共更新 {updated_count} 个文件")


if __name__ == "__main__":
    main()
