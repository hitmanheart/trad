#!/usr/bin/env python3
"""批量修复 share.types.data_types 导入路径

将所有 `from share.types import` 修改为 `from share.types import`
"""

import os
import re
from pathlib import Path

# 项目根目录
ROOT_DIR = Path(__file__).parent.parent

# 需要修复的导入模式
IMPORT_PATTERN = r'^from share\.types\.data_types import (.+)$'

# 跳过的目录和文件
SKIP_DIRS = {'.git', '__pycache__', '.pytest_cache', 'venv', 'env', '.venv'}
SKIP_FILES = {'fix_data_types_imports.py'}


def fix_file(file_path: Path) -> bool:
    """修复单个文件的导入路径

    Args:
        file_path: 文件路径

    Returns:
        是否进行了修改
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    modified = False
    new_lines = []

    i = 0
    while i < len(lines):
        line = lines[i]
        match = re.match(IMPORT_PATTERN, line)

        if match:
            # 匹配到需要修复的导入
            imports = match.group(1).strip()

            # 检查是否是多行导入
            if imports.endswith('('):
                # 多行导入,收集所有行直到找到闭括号
                import_lines = [line]
                i += 1
                while i < len(lines):
                    import_lines.append(lines[i])
                    if ')' in lines[i]:
                        i += 1
                        break
                    i += 1

                # 合并多行导入
                full_import = ''.join(import_lines)
                # 提取导入的类型列表
                match_multiline = re.search(r'import\s*\((.*?)\)', full_import, re.DOTALL)
                if match_multiline:
                    imports = match_multiline.group(1)
                    # 清理空白和注释
                    import_items = []
                    for item in imports.split('\n'):
                        item = item.strip()
                        if item and not item.startswith('#'):
                            # 移除行尾注释
                            if '#' in item:
                                item = item.split('#')[0].strip()
                            if item.endswith(','):
                                item = item[:-1].strip()
                            if item:
                                import_items.append(item)

                    imports = ', '.join(import_items)

                # 替换为新的导入语句
                new_line = f'from share.types import {imports}\n'
                new_lines.append(new_line)
                modified = True
            else:
                # 单行导入,直接替换
                new_line = f'from share.types import {imports}\n'
                new_lines.append(new_line)
                modified = True
                i += 1
        else:
            new_lines.append(line)
            i += 1

    if modified:
        with open(file_path, 'w', encoding='utf-8') as f:
            f.writelines(new_lines)
        return True

    return False


def main():
    """主函数"""
    print("开始批量修复导入路径...")
    print(f"项目根目录: {ROOT_DIR}")
    print()

    total_files = 0
    modified_files = []

    # 遍历所有Python文件
    for root, dirs, files in os.walk(ROOT_DIR):
        # 跳过特定目录
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]

        for file in files:
            if file.endswith('.py') and file not in SKIP_FILES:
                file_path = Path(root) / file
                try:
                    if fix_file(file_path):
                        rel_path = file_path.relative_to(ROOT_DIR)
                        modified_files.append(str(rel_path))
                        print(f"✓ 修复: {rel_path}")
                    total_files += 1
                except Exception as e:
                    rel_path = file_path.relative_to(ROOT_DIR)
                    print(f"✗ 错误: {rel_path} - {e}")

    print()
    print(f"扫描文件数: {total_files}")
    print(f"修改文件数: {len(modified_files)}")
    print()

    if modified_files:
        print("修改的文件列表:")
        for file_path_str in sorted(modified_files):
            print(f"  - {file_path_str}")


if __name__ == '__main__':
    main()
