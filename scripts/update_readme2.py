#!/usr/bin/env python3
"""
自动更新readme2.md中的项目目录结构
"""

import subprocess
import sys
from pathlib import Path

# --- 配置 --- #
ROOT_PATH = Path(__file__).parent.parent
README_PATH = ROOT_PATH / "readme2.md"
EXCLUDE_DIRS = {
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "build",
    "dist",
    "*.egg-info",
    "node_modules",
    ".venv",
    "venv",
    "docs",
    "backups",
}
EXCLUDE_FILES = {".DS_Store"}
STRUCTURE_START_MARKER = "<!-- DIRECTORY_STRUCTURE_START -->"
STRUCTURE_END_MARKER = "<!-- DIRECTORY_STRUCTURE_END -->"


def get_directory_structure(root_path: Path, exclude_dirs: set, exclude_files: set) -> str:
    """
    生成目录结构的字符串表示。

    Args:
        root_path: 要遍历的根路径。
        exclude_dirs: 要排除的目录名称集合。
        exclude_files: 要排除的文件名称集合。

    Returns:
        格式化后的目录树字符串。
    """
    lines = []

    def _walk(path: Path, prefix: str = ""):
        # 获取目录下所有条目，并进行排序
        try:
            items = sorted(list(path.iterdir()), key=lambda p: (p.is_file(), p.name.lower()))
        except PermissionError:
            lines.append(f"{prefix}└── [权限被拒绝]")
            return

        # 过滤掉需要排除的目录和文件
        items = [
            item
            for item in items
            if item.name not in exclude_dirs and item.name not in exclude_files
        ]

        for i, item in enumerate(items):
            is_last = i == len(items) - 1
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{item.name}")

            if item.is_dir():
                new_prefix = prefix + ("    " if is_last else "│   ")
                _walk(item, new_prefix)

    lines.append(f"{root_path.name}/")
    _walk(root_path)
    return "\n".join(lines)


def update_readme_structure(readme_path: Path, structure: str) -> bool:
    """
    更新README文件中的目录结构部分。

    Args:
        readme_path: README文件的路径。
        structure: 新的目录结构字符串。

    Returns:
        如果更新成功，返回True，否则返回False。
    """
    try:
        with open(readme_path, encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        print(f"错误: 找不到文件 {readme_path}")
        return False

    start_index = content.find(STRUCTURE_START_MARKER)
    end_index = content.find(STRUCTURE_END_MARKER)

    if start_index == -1:
        print(f"错误: 在文件中找不到开始标记: {STRUCTURE_START_MARKER}")
        return False
    if end_index == -1:
        print(f"错误: 在文件中找不到结束标记: {STRUCTURE_END_MARKER}")
        return False

    new_content = (
        content[: start_index + len(STRUCTURE_START_MARKER)]
        + "\n```\n"
        + structure
        + "\n```\n"
        + content[end_index:]
    )

    try:
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"{readme_path.name} 中的目录结构已成功更新。")
        return True
    except Exception as e:
        print(f"错误: 更新文件失败 - {e}")
        return False


def setup_cron_job():
    """
    设置一个cron定时任务来每天运行此脚本（仅适用于Linux/macOS）。
    """
    if sys.platform == "win32":
        print("定时任务设置仅在Linux/macOS上受支持。请在Windows上使用任务计划程序。")
        return

    try:
        script_path = Path(__file__).resolve()
        cron_command = f"0 2 * * * {sys.executable} {script_path}\n"

        # 检查任务是否已存在
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=True)
        if cron_command in result.stdout:
            print("定时任务已存在，无需重复设置。")
            return

        # 添加新任务
        new_crontab = result.stdout + cron_command
        subprocess.run(["crontab", "-"], input=new_crontab, text=True, check=True)
        print("定时任务已成功设置，每天凌晨2点自动更新目录结构。")

    except FileNotFoundError:
        print("错误: 'crontab' 命令未找到。请确保您在Linux/macOS环境中，并且cron服务已安装。")
    except subprocess.CalledProcessError as e:
        print(f"执行crontab命令失败: {e.stderr}")
    except Exception as e:
        print(f"设置定时任务时出错: {e}")


def main():
    """
    主函数，处理命令行参数并执行相应操作。
    """
    if "--setup-cron" in sys.argv:
        print("正在设置定时任务...")
        setup_cron_job()
    else:
        print("正在生成目录结构...")
        structure = get_directory_structure(ROOT_PATH, EXCLUDE_DIRS, EXCLUDE_FILES)
        print("目录结构生成完毕。")
        print("正在更新 readme2.md...")
        update_readme_structure(README_PATH, structure)


if __name__ == "__main__":
    main()
