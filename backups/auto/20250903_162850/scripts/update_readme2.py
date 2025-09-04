#!/usr/bin/env python3
"""
自动更新readme2.md中的项目目录结构
"""

import os
import subprocess

from pathlib import Path


def get_directory_structure(root_path, exclude_dirs=None):
"""
    pass
获取目录结构

Args:
root_path: 项目根路径

Returns:
目录结构的字符串表示
"""
            if exclude_dirs is None:

                def _walk_directory(path, prefix="", is_last=True):
"""递归遍历目录"""
                        # 获取目录中的所有项目
return [f"{prefix}└── [权限被拒绝]"]

                            # 过滤掉要排除的目录

                                    # 目录

                                    # 递归处理子目录
                                else:
                                    # 文件
                                    # 添加文件大小信息
                                    try:
                                        def _walk_directory(directory: str):
"""遍历目录并生成文件信息"""
                                            for root, dirs, files in os.walk(directory):
                                                for file in files:
                                                    file_path = os.path.join(root, file)
                                                    size = os.path.getsize(file_path)
                                                    size_str = f"{size / 1024:.2f} KB" if size < 1024 * 1024 else f"{size / (1024 * 1024):.2f} MB"
yield {
"path": file_path,
"size": size_str,
}
                                                except (OSError, FileNotFoundError):

return entries

                                                    def format_file_size(size):
"""格式化文件大小"""
                                                        for unit in ["B", "KB", "MB", "GB"]:
                                                            if size < 1024.0:
                                                                return f"{size:.1f}{unit}" if unit != "B" else f"{int(size)}{unit}"
                                                                size /= 1024.0
return f"{size:.1f}TB"

                                                                # 开始构建目录结构
return "\n".join(structure)


                                                                def update_readme2_structure():
"""更新readme2.md中的目录结构"""
                                                                        with open(readme2_path, encoding="utf-8") as f:
                                                                            except FileNotFoundError:
print(f"错误: 找不到文件 {readme2_path}")
return False

                                                                                # 替换目录结构部分

print("错误: 找不到目录结构开始标记")
return False

print("错误: 找不到目录结构结束标记")
return False

                                                                                        # 构建新的内容

                                                                                        # 写入更新后的内容
                                                                                        try:
                                                                                            with open(readme2_path, "w", encoding="utf-8") as f:
print("readme2.md中的目录结构已成功更新")
return True
                                                                                                except Exception as e:
print(f"错误: 更新文件失败 - {e}")
return False


                                                                                                    def setup_cron_job():
"""设置定时任务（仅适用于Unix系统）"""
                                                                                                        try:
                                                                                                            # 获取当前脚本路径

                                                                                                            # 创建cron命令
print("定时任务已存在")
return

                                                                                                                # 添加新任务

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
