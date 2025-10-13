#!/usr/bin/env python3
"""⚠️  重要文件警告 ⚠️
本文件是项目核心备份脚本，属于项目重要文件，严禁删除或清理！
任何清理、重构或维护操作都不得删除此文件！

项目备份脚本 - 完整项目重建备份工具
确保备份所有必要文件以重建项目，同时排除不必要文件实现最小化备份
"""

import datetime
import fnmatch
import os
import zipfile
from pathlib import Path


class ProjectBackup:
    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.backup_dir = self.project_root / "backup"
        self.backup_dir.mkdir(exist_ok=True)

        # 严格排除的目录 - 不属于项目核心的目录
        self.excluded_dirs = {
            # 版本控制
            ".git", ".svn", ".hg",
            # 缓存和临时数据
            ".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__",
            "cache", "logs", ".trae",
            # 构建和分发产物
            "build", "dist", ".eggs",
            # 开发环境
            "venv", "env", "ENV", ".vscode", ".idea",
            # 报告和生成文档
            "htmlcov", "reports", "hpo_results",
            # 自动备份和临时文件
            "backup", "backups",
            # 数据缓存和测试产物
            "data_cache", "test_cache", "test_models", "runtime_data",
            # 基准测试和审计输出
            ".benchmarks", "_audit_out",
            # Docker数据
            "docker_data",
            # 文档生成目录
            "DOCS", "LOGS",
            # 变异测试产物
            "mutants",
            # 666目录（非项目目录）
            "666",
        }

        # 严格排除的文件模式 - 不属于项目的文件
        self.excluded_files = {
            # 日志和备份文件
            "*.log", "*.bak", "*.tmp",
            # 压缩包和大型文件
            "*.zip", "*.tar.gz", "*.tar.xz", "*.7z", "*.rar",
            # Python编译文件
            "*.pyc", "*.pyo", "*.pyd", "*$py.class",
            # 测试结果和输出
            "*.test_result.txt", "*.test_output.txt", "*.debug_output.txt",
            # 调试和临时脚本
            "debug_*.py", "temp_*.py", "quick_*.py", "final_*.py",
            "step_*.py", "verify_*.py", "diagnose_*.py",
            "direct_fix.py", "manual_fix.py", "simple_fix.py", "test_debug.py",
            # 检查文件
            "check_*.txt", "_lint.out",
            # 数据文件（运行时生成的数据，非配置）
            "*.csv", "*.parquet", "*.feather", "*.h5", "*.hdf5",
            "*.db", "*.sqlite", "*.sqlite3",
            # 特定的大型报告文件
            "大型文件代码分析报告.md", "web_interface_evaluation_report.md",
            "test_plot.png", "get-pip.py",
            # 模拟数据
            "mock_data.csv",
        }

        # 需要保留的重要配置文件（即使匹配排除模式）
        self.important_config_files = {
            "config/*.json",  # 配置目录下的JSON文件
            "pyproject.toml", "requirements.txt", "setup.cfg",
            ".env.example", ".editorconfig", ".coveragerc",
            "mypy.ini", "pytest.ini",
            "Dockerfile", "docker-compose.yml",
        }

    def is_excluded_dir(self, dir_path: Path) -> bool:
        """判断目录是否应该被排除"""
        dir_name = dir_path.name
        return dir_name in self.excluded_dirs

    def is_excluded_file(self, file_path: Path) -> bool:
        """判断文件是否应该被排除"""
        filename = file_path.name

        # 检查是否是重要配置文件
        relative_path = file_path.relative_to(self.project_root)
        for pattern in self.important_config_files:
            if fnmatch.fnmatch(str(relative_path), pattern):
                return False

        # 检查排除模式
        for pattern in self.excluded_files:
            if fnmatch.fnmatch(filename, pattern):
                return True

        return False

    def should_include_file(self, file_path: Path) -> bool:
        """判断文件是否应该包含在备份中"""
        # 检查文件本身
        if self.is_excluded_file(file_path):
            return False

        # 检查文件所在目录的任何父目录
        current = file_path.parent
        while current != self.project_root and current != current.parent:
            if self.is_excluded_dir(current):
                return False
            current = current.parent

        return True

    def should_include_directory(self, dir_path: Path) -> bool:
        """判断目录是否应该被包含"""
        return not self.is_excluded_dir(dir_path)

    def get_files_to_backup(self) -> list[Path]:
        """获取需要备份的文件列表"""
        files_to_backup = []

        for root, dirs, files in os.walk(self.project_root):
            root_path = Path(root)

            # 跳过排除的目录
            if self.is_excluded_dir(root_path):
                dirs[:] = []  # 清空子目录列表，防止遍历
                continue

            # 过滤子目录
            dirs[:] = [d for d in dirs if self.should_include_directory(root_path / d)]

            # 添加文件
            for file in files:
                file_path = root_path / file
                if self.should_include_file(file_path):
                    files_to_backup.append(file_path)

        return files_to_backup

    def create_backup(self) -> str:
        """创建备份ZIP文件"""
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_{timestamp}.zip"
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
            print(f"📏 备份大小: {backup_size / 1024 / 1024:.2f} MB")

            return str(backup_path)

        except Exception as e:
            print(f"❌ 备份创建失败: {e}")
            return ""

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
            ext = file_path.suffix.lower() or "无扩展名"
            try:
                size = file_path.stat().st_size
            except (OSError, FileNotFoundError):
                size = 0

            if ext not in file_types:
                file_types[ext] = {"count": 0, "size": 0}

            file_types[ext]["count"] += 1
            file_types[ext]["size"] += size
            total_size += size

        print("📊 备份文件摘要:")
        print("=" * 60)
        print(f"总文件数: {len(files_to_backup)}")
        print(f"总大小: {total_size / 1024 / 1024:.2f} MB")

        print("\n📁 按文件类型分类:")
        for ext, stats in sorted(file_types.items(), key=lambda x: x[1]["size"], reverse=True):
            count = stats["count"]
            size = stats["size"]
            print(f"  {ext:15}: {count:4}个 ({size / 1024:.2f} KB)")

        # 计算排除的文件数
        try:
            all_files = []
            for root, _dirs, files in os.walk(self.project_root):
                for file in files:
                    all_files.append(Path(root) / file)

            excluded_count = len(all_files) - len(files_to_backup)
            if excluded_count > 0:
                print(f"\n🚫 已排除文件数: {excluded_count}")
                print("✨ 排除规则确保备份最小化且包含所有必要文件")
        except Exception:
            pass


def main():
    """主函数"""
    import sys

    project_root = Path(__file__).parent

    print("🚀 项目完整备份工具")
    print("=" * 60)
    print("📋 功能: 备份所有必要文件以重建项目，排除不必要文件实现最小化")
    print("📂 备份位置: backup/ 目录")

    backup_tool = ProjectBackup(str(project_root))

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
                print("❌ 备份创建失败")
        else:
            print("🔄 备份已取消")


if __name__ == "__main__":
    main()
