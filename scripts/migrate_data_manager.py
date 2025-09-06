"""数据管理器迁移脚本

帮助现有代码从BacktestDataManager迁移到新的统一数据管理器接口。
提供自动化的代码替换和验证功能。
"""

import os
import re
import shutil

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple


class DataManagerMigrator:
    """数据管理器迁移工具"""

    def __init__(self, project_root: str = "."):
        """
        初始化迁移工具

        Args:
            project_root: 项目根目录
        """
        self.project_root = Path(project_root)
        self.backup_dir = self.project_root / "_migration_backup"

        # 迁移规则
        self.import_replacements = [
            # 导入语句替换
            (
                r"from backtest\.data_handling\.data_manager import BacktestDataManager",
                "from core.data_manager_adapter import create_backtest_data_manager as BacktestDataManager",
            ),
            (
                r"from backtest\.data_handling\.data_manager import.*BacktestDataManager",
                "from core.data_manager_adapter import BacktestDataManagerAdapter as BacktestDataManager",
            ),
            # 直接导入
            (
                r"import.*backtest\.data_handling\.data_manager.*",
                "from core.data_manager_adapter import BacktestDataManagerAdapter",
            ),
        ]

        self.instantiation_replacements = [
            # 实例化替换
            (r"BacktestDataManager\(([^)]*)\)", r"create_backtest_data_manager(\1)"),
            (r"data_manager = BacktestDataManager\(([^)]*)\)", r"data_manager = create_backtest_data_manager(\1)"),
        ]

        # 需要检查的文件扩展名
        self.target_extensions = [".py"]

        # 排除的目录
        self.exclude_dirs = {"__pycache__", ".git", "_migration_backup", "_audit_out", "cache", "data", "logs"}

    def scan_usage(self) -> Dict[str, List[Tuple[int, str]]]:
        """
        扫描BacktestDataManager的使用情况

        Returns:
            {文件路径: [(行号, 内容)]} 字典
        """
        usage_patterns = [r"BacktestDataManager", r"from.*backtest.*data_manager", r"import.*BacktestDataManager"]

        results = {}

        for py_file in self._get_python_files():
            matches = []
            try:
                with open(py_file, "r", encoding="utf-8") as f:
                    for line_num, line in enumerate(f, 1):
                        for pattern in usage_patterns:
                            if re.search(pattern, line, re.IGNORECASE):
                                matches.append((line_num, line.strip()))
                                break

                if matches:
                    results[str(py_file)] = matches

            except Exception as e:
                print(f"扫描文件失败 {py_file}: {e}")

        return results

    def create_backup(self) -> bool:
        """
        创建项目备份

        Returns:
            是否备份成功
        """
        try:
            if self.backup_dir.exists():
                shutil.rmtree(self.backup_dir)

            # 创建备份目录
            self.backup_dir.mkdir(parents=True)

            # 备份Python文件
            for py_file in self._get_python_files():
                relative_path = py_file.relative_to(self.project_root)
                backup_file = self.backup_dir / relative_path
                backup_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(py_file, backup_file)

            print(f"备份完成：{self.backup_dir}")
            return True

        except Exception as e:
            print(f"备份失败: {e}")
            return False

    def migrate_file(self, file_path: Path) -> Tuple[bool, List[str]]:
        """
        迁移单个文件

        Args:
            file_path: 文件路径

        Returns:
            (是否成功, 变更列表)
        """
        changes = []

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            original_content = content

            # 应用导入替换
            for pattern, replacement in self.import_replacements:
                new_content = re.sub(pattern, replacement, content, flags=re.MULTILINE)
                if new_content != content:
                    changes.append(f"导入替换: {pattern} -> {replacement}")
                    content = new_content

            # 应用实例化替换
            for pattern, replacement in self.instantiation_replacements:
                new_content = re.sub(pattern, replacement, content, flags=re.MULTILINE)
                if new_content != content:
                    changes.append(f"实例化替换: {pattern} -> {replacement}")
                    content = new_content

            # 如果有变更，写入文件
            if content != original_content:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(content)
                return True, changes
            else:
                return True, []

        except Exception as e:
            return False, [f"迁移失败: {e}"]

    def migrate_all(self) -> Dict[str, Tuple[bool, List[str]]]:
        """
        迁移所有文件

        Returns:
            {文件路径: (是否成功, 变更列表)} 字典
        """
        # 先扫描使用情况
        usage = self.scan_usage()

        if not usage:
            print("未发现需要迁移的文件")
            return {}

        print(f"发现 {len(usage)} 个文件需要迁移")

        # 创建备份
        if not self.create_backup():
            print("备份失败，停止迁移")
            return {}

        # 执行迁移
        results = {}
        for file_path in usage.keys():
            success, changes = self.migrate_file(Path(file_path))
            results[file_path] = (success, changes)

            if success and changes:
                print(f"✓ 迁移成功: {file_path}")
                for change in changes:
                    print(f"  - {change}")
            elif success:
                print(f"- 无需变更: {file_path}")
            else:
                print(f"✗ 迁移失败: {file_path}")
                for error in changes:
                    print(f"  - {error}")

        return results

    def generate_migration_report(self, results: Dict[str, Tuple[bool, List[str]]]) -> str:
        """
        生成迁移报告

        Args:
            results: 迁移结果

        Returns:
            报告内容
        """
        report_lines = [
            "# 数据管理器迁移报告",
            f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "## 迁移概要",
            f"总文件数: {len(results)}",
            f"成功迁移: {sum(1 for success, _ in results.values() if success)}",
            f"迁移失败: {sum(1 for success, _ in results.values() if not success)}",
            "",
            "## 详细结果",
        ]

        for file_path, (success, changes) in results.items():
            status = "✓" if success else "✗"
            report_lines.append(f"### {status} {file_path}")

            if changes:
                for change in changes:
                    report_lines.append(f"- {change}")
            else:
                report_lines.append("- 无变更")

            report_lines.append("")

        return "\n".join(report_lines)

    def rollback(self) -> bool:
        """
        回滚迁移

        Returns:
            是否回滚成功
        """
        if not self.backup_dir.exists():
            print("未找到备份目录，无法回滚")
            return False

        try:
            # 恢复备份的文件
            for backup_file in self.backup_dir.rglob("*.py"):
                relative_path = backup_file.relative_to(self.backup_dir)
                target_file = self.project_root / relative_path

                if target_file.exists():
                    shutil.copy2(backup_file, target_file)

            print("回滚完成")
            return True

        except Exception as e:
            print(f"回滚失败: {e}")
            return False

    def _get_python_files(self) -> List[Path]:
        """
        获取所有Python文件

        Returns:
            Python文件路径列表
        """
        python_files = []

        for root, dirs, files in os.walk(self.project_root):
            # 排除指定目录
            dirs[:] = [d for d in dirs if d not in self.exclude_dirs]

            for file in files:
                if any(file.endswith(ext) for ext in self.target_extensions):
                    python_files.append(Path(root) / file)

        return python_files


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="数据管理器迁移工具")
    parser.add_argument("--scan", action="store_true", help="仅扫描使用情况")
    parser.add_argument("--migrate", action="store_true", help="执行迁移")
    parser.add_argument("--rollback", action="store_true", help="回滚迁移")
    parser.add_argument("--project-root", default=".", help="项目根目录")

    args = parser.parse_args()

    migrator = DataManagerMigrator(args.project_root)

    if args.scan:
        print("扫描BacktestDataManager使用情况...")
        usage = migrator.scan_usage()

        if usage:
            print(f"\n发现 {len(usage)} 个文件使用了BacktestDataManager:")
            for file_path, matches in usage.items():
                print(f"\n{file_path}:")
                for line_num, line in matches:
                    print(f"  {line_num}: {line}")
        else:
            print("未发现BacktestDataManager的使用")

    elif args.migrate:
        print("开始迁移...")
        results = migrator.migrate_all()

        # 生成报告
        report = migrator.generate_migration_report(results)
        report_file = Path(args.project_root) / "migration_report.md"

        with open(report_file, "w", encoding="utf-8") as f:
            f.write(report)

        print(f"\n迁移完成，报告已保存到: {report_file}")

    elif args.rollback:
        print("开始回滚...")
        if migrator.rollback():
            print("回滚成功")
        else:
            print("回滚失败")

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
