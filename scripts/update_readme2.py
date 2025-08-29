#!/usr/bin/env python3
"""
自动更新readme2.md中的项目目录结构
"""

import os
import subprocess

from pathlib import Path


def get_directory_structure(root_path, exclude_dirs=None):
    """
    获取目录结构

    Args:
        root_path: 项目根路径
        exclude_dirs: 要排除的目录列表

    Returns:
        目录结构的字符串表示
    """
    if exclude_dirs is None:
        exclude_dirs = {".git", "__pycache__", ".pytest_cache", ".vscode", ".idea", "node_modules"}

    def _walk_directory(path, prefix="", is_last=True):
        """递归遍历目录"""
        entries = []
        try:
            # 获取目录中的所有项目
            items = sorted(os.listdir(path))
        except PermissionError:
            return [f"{prefix}└── [权限被拒绝]"]

        # 过滤掉要排除的目录
        items = [item for item in items if item not in exclude_dirs]

        for i, item in enumerate(items):
            item_path = os.path.join(path, item)
            is_last_item = i == len(items) - 1

            if os.path.isdir(item_path):
                # 目录
                dir_prefix = "└── " if is_last_item else "├── "
                entries.append(f"{prefix}{dir_prefix}{item}/")

                # 递归处理子目录
                extension = "    " if is_last_item else "│   "
                sub_entries = _walk_directory(item_path, prefix + extension, is_last_item)
                entries.extend(sub_entries)
            else:
                # 文件
                file_prefix = "└── " if is_last_item else "├── "
                # 添加文件大小信息
                try:
                    size = os.path.getsize(item_path)
                    size_str = f" ({format_file_size(size)})"
                except (OSError, FileNotFoundError):
                    size_str = ""
                entries.append(f"{prefix}{file_prefix}{item}{size_str}")

        return entries

    def format_file_size(size):
        """格式化文件大小"""
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024.0:
                return f"{size:.1f}{unit}" if unit != "B" else f"{int(size)}{unit}"
            size /= 1024.0
        return f"{size:.1f}TB"

    # 开始构建目录结构
    structure = ["/gp/trad"]
    structure.extend(_walk_directory(root_path, "", True))
    return "\n".join(structure)


def update_readme2_structure():
    """更新readme2.md中的目录结构"""
    project_root = Path(__file__).parent.parent
    # readme2_path = project_root / "readme2.md"  # 未使用变量，注释掉

    # 获取当前目录结构
    dir_structure = get_directory_structure(str(project_root))

    # 读取readme2.md内容
    try:
        with open(readme2_path, encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        print(f"错误: 找不到文件 {readme2_path}")
        return False

    # 替换目录结构部分
    start_marker = "## 目录结构\n```"
    end_marker = "```"

    start_idx = content.find(start_marker)
    if start_idx == -1:
        print("错误: 找不到目录结构开始标记")
        return False

    end_idx = content.find(end_marker, start_idx + len(start_marker))
    if end_idx == -1:
        print("错误: 找不到目录结构结束标记")
        return False

    # 构建新的内容
    new_content = content[: start_idx + len(start_marker)] + "\n" + dir_structure + content[end_idx:]

    # 写入更新后的内容
    try:
        with open(readme2_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        print("readme2.md中的目录结构已成功更新")
        return True
    except Exception as e:
        print(f"错误: 更新文件失败 - {e}")
        return False


def setup_cron_job():
    """设置定时任务（仅适用于Unix系统）"""
    try:
        # 获取当前脚本路径
        script_path = os.path.abspath(__file__)
        project_root = Path(script_path).parent.parent
        readme2_path = project_root / "readme2.md"

        # 创建cron命令
        cron_command = f"0 2 * * * cd {project_root} && python {script_path}\n"

        # 获取当前cron任务
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        current_crontab = result.stdout

        # 检查是否已存在该任务
        if script_path in current_crontab:
            print("定时任务已存在")
            return

        # 添加新任务
        new_crontab = current_crontab + cron_command
        process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
        process.communicate(input=new_crontab)

        if process.returncode == 0:
            print("定时任务已成功设置，每天凌晨2点自动更新readme2.md")
        else:
            print("设置定时任务失败")
    except Exception as e:
        print(f"设置定时任务时出错: {e}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--setup-cron":
        # 设置定时任务
        setup_cron_job()
    else:
        # 更新目录结构
        update_readme2_structure()
