#!/usr/bin/env python3
"""
批量更新导入路径脚本
将旧的目录结构导入路径更新为新的四层架构路径
"""

import re
from pathlib import Path

# 定义路径映射规则
PATH_MAPPINGS = [
    # UI层迁移到presentation/web
    (r"from ui\.", "from presentation.web."),
    (r"import ui\.", "import presentation.web."),
    # core/services迁移到application/services
    (r"from core\.services\.", "from application.services."),
    (r"import core\.services\.", "import application.services."),
    # core/commands迁移到application/use_cases
    (r"from core\.commands\.", "from application.use_cases."),
    (r"import core\.commands\.", "import application.use_cases."),
    # core/facade迁移到application/services/facades
    (r"from core\.facade\.", "from application.services.facades."),
    (r"import core\.facade\.", "import application.services.facades."),
]


def update_file_imports(file_path):
    """更新单个文件的导入路径"""
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()

        original_content = content

        # 应用所有路径映射规则
        for old_pattern, new_pattern in PATH_MAPPINGS:
            content = re.sub(old_pattern, new_pattern, content)

        # 如果内容有变化,写回文件
        if content != original_content:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"✓ 已更新: {file_path}")
            return True

        return False

    except Exception as e:
        print(f"✗ 更新失败 {file_path}: {e}")
        return False


def main():
    """主函数"""
    project_root = Path(__file__).parent.parent

    # 需要更新的文件类型
    file_patterns = [
        "**/*.py",
    ]

    # 排除的目录
    exclude_dirs = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        "node_modules",
        ".venv",
        "venv",
        "env",
        ".env",
    }

    updated_files = []

    print("开始批量更新导入路径...")
    print(f"项目根目录: {project_root}")
    print("-" * 50)

    for pattern in file_patterns:
        for file_path in project_root.glob(pattern):
            # 跳过排除的目录
            if any(exclude_dir in file_path.parts for exclude_dir in exclude_dirs):
                continue

            # 跳过非文件
            if not file_path.is_file():
                continue

            if update_file_imports(file_path):
                updated_files.append(str(file_path))

    print("-" * 50)
    print(f"更新完成!共更新了 {len(updated_files)} 个文件")

    if updated_files:
        print("\n已更新的文件列表:")
        for file_path in updated_files:
            print(f"  - {file_path}")


if __name__ == "__main__":
    main()
