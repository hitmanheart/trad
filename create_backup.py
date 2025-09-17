#!/usr/bin/env python3
"""
项目备份脚本 - 严格按照backup.md排除清单
精确实现backup.md中定义的所有排除规则
"""

import datetime
import fnmatch
import os
import zipfile
from pathlib import Path


class StrictProjectBackup:
    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)

        # 从backup.md中提取的精确排除规则
        self.excluded_dirs = {
            # 版本控制
            ".git",
            ".svn",
            ".hg",
            # 报告和文档生成
            "htmlcov",
            "reports/coverage",
            "reports/data_quality",
            "hpo_results",
            # 自动备份和临时文件
            "backups/auto",
            # 缓存和临时数据
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "__pycache__",
            "cache",
            "logs",
            # 构建和分发产物
            "build",
            "dist",
            ".eggs",
            # 开发环境
            "venv",
            "env",
            "ENV",
            ".vscode",
            ".idea",
            # 用户指定的排除目录
            ".benchmarks",
            "_audit_out",
            "backups",
            "data_cache",
            "docker_data",
            "test_cache",
            "test_models",
            "tests",
            ".trae",
            "DOCS",
            "LOGS",
        }

        self.excluded_files = {
            # 特定文件
            "test_plot.png",
            "大型文件代码分析报告.md",
            "web_interface_evaluation_report.md",
            "get-pip.py",
            "trad_data/mock_data.csv",
            # 压缩包和大型文件
            "*.zip",
            "*.tar.gz",
            "*.tar.xz",
            "*.7z",
            "*.rar",
            # 测试结果和输出
            "*.test_result.txt",
            "*.test_output.txt",
            "*.debug_output.txt",
            # Python编译文件
            "*.pyc",
            "*.pyo",
            "*.pyd",
            "*$py.class",
            # 日志和缓存
            "*.log",
            "*.bak",
            "*.tmp",
            # 调试和临时脚本
            "debug_*.py",
            "temp_*.py",
            "quick_*.py",
            "final_*.py",
            "step_*.py",
            "verify_*.py",
            "diagnose_*.py",
            "check_*.txt",
            # 股票数据文件
            "*.csv",
            "*.json",
            "*.parquet",
            "*.feather",
            "*.h5",
            "*.hdf5",
            "*.db",
            "*.sqlite",
            "*.sqlite3",
        }

        # 排除的目录模式（用于通配符匹配）
        self.excluded_dir_patterns = {
            "*.egg-info",
        }

    def is_excluded_dir(self, dir_path: Path) -> bool:
        """精确判断目录是否应该被排除"""
        rel_path = str(dir_path.relative_to(self.project_root)).replace("\\", "/")

        # 检查精确匹配的目录
        if rel_path in self.excluded_dirs:
            return True

        # 检查父目录是否被排除
        for excluded_dir in self.excluded_dirs:
            if rel_path.startswith(excluded_dir + "/"):
                return True

        # 检查通配符模式
        for pattern in self.excluded_dir_patterns:
            if fnmatch.fnmatch(rel_path, pattern):
                return True

        return False

    def is_excluded_file(self, file_path: Path) -> bool:
        """精确判断文件是否应该被排除"""
        filename = file_path.name
        rel_path = str(file_path.relative_to(self.project_root)).replace("\\", "/")

        # 检查文件是否在被排除的目录中
        parent_dir = str(file_path.parent.relative_to(self.project_root)).replace("\\", "/")
        if parent_dir in self.excluded_dirs:
            return True

        # 检查父目录是否被排除
        for excluded_dir in self.excluded_dirs:
            if parent_dir.startswith(excluded_dir + "/"):
                return True

        # 检查精确匹配的文件
        if rel_path in {
            "test_plot.png",
            "大型文件代码分析报告.md",
            "web_interface_evaluation_report.md",
            "get-pip.py",
        }:
            return True

        # 检查文件名模式
        for pattern in self.excluded_files:
            if fnmatch.fnmatch(filename, pattern):
                return True

        return False

    def should_include_file(self, file_path: Path) -> bool:
        """判断文件是否应该包含在备份中 - 严格模式"""
        # 检查文件本身
        if self.is_excluded_file(file_path):
            return False

        # 检查文件所在目录的任何父目录
        current = file_path.parent
        while current != self.project_root:
            if self.is_excluded_dir(current):
                return False
            current = current.parent

        return True

    def should_include_directory(self, dir_path: Path) -> bool:
        """判断目录是否应该被包含 - 严格模式"""
        return not self.is_excluded_dir(dir_path)

    def get_files_to_backup(self) -> list[Path]:
        """获取需要备份的文件列表 - 严格排除"""
        files_to_backup = []

        for root, _dirs, files in os.walk(self.project_root):
            root_path = Path(root)

            # 跳过排除的目录
            if self.is_excluded_dir(root_path):
                # 清空子目录列表，防止遍历
                _dirs[:] = []
                continue

            # 过滤子目录
            _dirs[:] = [d for d in _dirs if self.should_include_directory(root_path / d)]

            # 添加文件
            for file in files:
                file_path = root_path / file
                if self.should_include_file(file_path):
                    files_to_backup.append(file_path)

        return files_to_backup

    def create_backup(self) -> str:
        """创建备份ZIP文件 - 严格按照backup.md"""
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_project_backup_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        files_to_backup = self.get_files_to_backup()

        if not files_to_backup:
            print("❌ 没有找到需要备份的文件")
            return ""

        print(f"📦 正在创建备份: {backup_filename}")
        print(f"📊 找到 {len(files_to_backup)} 个文件需要备份")

        try:
            with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                for file_path in files_to_backup:
                    arcname = file_path.relative_to(self.project_root)
                    zipf.write(file_path, arcname)
                    print(f"📄 添加: {arcname}")

            # 获取备份文件大小
            backup_size = backup_path.stat().st_size
            print(f"✅ 备份创建成功: {backup_path}")
            print(f"📏 备份大小: {backup_size / 1024:.2f} KB")

            return str(backup_path)

        except Exception as e:
            print(f"❌ 备份创建失败: {e}")
            return ""

    # 修复逻辑错误
    def show_backup_summary(self):
        """显示备份摘要"""
        files_to_backup = self.get_files_to_backup()

        if not files_to_backup:
            print("❌ 没有找到需要备份的文件")
            return

        # 按类型统计
        file_types = {}
        total_size = 0

        for file_path in files_to_backup:
            ext = file_path.suffix.lower()
            size = file_path.stat().st_size

            if ext not in file_types:
                file_types[ext] = {"count": 0, "size": 0}

            file_types[ext]["count"] += 1
            file_types[ext]["size"] += size
            total_size += size

        print("📊 备份文件摘要:")
        print("=" * 50)
        print(f"总文件数: {len(files_to_backup)}")
        print(f"总大小: {total_size / 1024:.2f} KB")

        print("\n按文件类型分布:")
        for ext, stats in sorted(file_types.items()):
            count = stats["count"]
            size = stats["size"]
            print(f"  {ext}: {count}个 ({size / 1024:.2f} KB)")

        # 计算排除的文件数
        all_files = []
        for root, _dirs, files in os.walk(self.project_root):
            for file in files:
                all_files.append(Path(root) / file)

        excluded_count = len(all_files) - len(files_to_backup)
        if excluded_count > 0:
            print(f"\n🚫 已排除文件数: {excluded_count}")
            print("排除规则严格按照backup.md执行")


def main():
    """主函数"""
    import sys

    project_root = Path(__file__).parent

    print("🚀 项目备份工具 - 严格按照backup.md排除清单")
    print("=" * 60)

    backup_tool = StrictProjectBackup(str(project_root))

    # 显示备份摘要
    backup_tool.show_backup_summary()

    # 检查命令行参数，支持非交互模式
    auto_backup = len(sys.argv) > 1 and sys.argv[1] == "--auto"

    if auto_backup:
        # 自动模式，直接创建备份
        print("\n🤖 自动模式: 正在创建备份...")
        backup_path = backup_tool.create_backup()
        if backup_path:
            print(f"\n✅ 备份完成: {backup_path}")
        else:
            print("❌ 备份创建失败")
    else:
        # 交互模式
        response = input("\n❓ 是否创建备份？(y/N): ").strip().lower()
        if response == "y":
            backup_path = backup_tool.create_backup()
            if backup_path:
                print(f"\n✅ 备份完成: {backup_path}")
        else:
            print("❌ 备份已取消")


if __name__ == "__main__":
    main()
