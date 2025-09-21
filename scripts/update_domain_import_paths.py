#!/usr/bin/env python3
"""
批量更新domain层导入路径脚本

将以下导入路径进行更新:
- core.interfaces -> domain.interfaces
- core.base -> domain.base
- core.strategies -> domain.strategies
"""

import re
from pathlib import Path


def update_imports_in_file(file_path: Path) -> bool:
    """更新单个文件中的导入路径"""
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()

        original_content = content

        # 定义路径映射规则
        path_mappings = {
            # core.interfaces -> domain.interfaces
            r"from core\.interfaces\.": "from domain.interfaces.",
            r"import core\.interfaces\.": "import domain.interfaces.",
            r"core\.interfaces\.": "domain.interfaces.",
            # core.base -> domain.base
            r"from core\.base\.": "from domain.base.",
            r"import core\.base\.": "import domain.base.",
            r"core\.base\.": "domain.base.",
            # core.strategies -> domain.strategies
            r"from core\.strategies\.": "from domain.strategies.",
            r"import core\.strategies\.": "import domain.strategies.",
            r"core\.strategies\.": "domain.strategies.",
        }

        # 应用所有映射规则
        for pattern, replacement in path_mappings.items():
            content = re.sub(pattern, replacement, content)

        # 如果内容有变化,写回文件
        if content != original_content:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"Updated: {file_path}")
            return True

        return False

    except Exception as e:
        print(f"Error processing {file_path}: {e}")
        return False


def main():
    """主函数"""
    project_root = Path(".")

    # 文件类型过滤
    file_extensions = {".py", ".md"}

    # 排除的目录
    exclude_dirs = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        "node_modules",
        ".trae",
        ".vscode",
        "venv",
        "env",
        ".env",
    }

    updated_files = []

    # 遍历所有文件
    for file_path in project_root.rglob("*"):
        # 跳过目录
        if file_path.is_dir():
            continue

        # 跳过排除的目录
        if any(exclude_dir in file_path.parts for exclude_dir in exclude_dirs):
            continue

        # 只处理指定类型的文件
        if file_path.suffix not in file_extensions:
            continue

        # 更新文件
        if update_imports_in_file(file_path):
            updated_files.append(str(file_path))

    print(f"\n总共更新了 {len(updated_files)} 个文件:")
    for file_path in updated_files:
        print(f"  - {file_path}")


if __name__ == "__main__":
    main()
