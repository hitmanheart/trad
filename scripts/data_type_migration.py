#!/usr/bin/env python3
"""数据类型迁移工具
用于将"fund" 类型迁移至"fund_data"

使用方法:
    python scripts/data_type_migration.py --validate  # 验证模式
    python scripts/data_type_migration.py --migrate   # 迁移模式
    python scripts/data_type_migration.py --rollback  # 回滚模式
"""

import argparse
import json
import re
import shutil
from datetime import datetime
from pathlib import Path


class DataTypeMigrationTool:
    """数据类型迁移工具"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.backup_dir = (
            self.project_root / "backups" / "migration" / datetime.now().strftime("%Y%m%d_%H%M%S")
        )
        self.migration_log = []

        # 需要迁移的文件模式
        self.target_patterns = ["**/*.py", "**/*.json", "**/*.yaml", "**/*.yml"]

        # 排除的目录
        self.exclude_dirs = {
            ".git",
            "__pycache__",
            ".pytest_cache",
            "node_modules",
            ".tox",
            "venv",
            "env",
            "backups",
            "temp",
            "test_cache",
        }

    def validate_migration(self) -> dict[str, list[str]]:
        """验证迁移影响范围"""
        print("📊 开始验证迁移影响...")

        results = {
            "fund_usage": [],
            "fund_data_usage": [],
            "potential_conflicts": [],
            "safe_to_migrate": [],
        }

        for pattern in self.target_patterns:
            for file_path in self.project_root.glob(pattern):
                if self._should_skip_file(file_path):
                    continue

                try:
                    content = file_path.read_text(encoding="utf-8")

                    # 检查"fund" 单词使用
                    fund_matches = re.findall(r'["\']fund["\'][^_a-zA-Z]', content)
                    if fund_matches:
                        results["fund_usage"].append(str(file_path))

                    # 检查"fund_data" 单词使用
                    fund_data_matches = re.findall(r"fund_data", content)
                    if fund_data_matches:
                        results["fund_data_usage"].append(str(file_path))

                    # 检查潜在冲突
                    if fund_matches and fund_data_matches:
                        results["potential_conflicts"].append(str(file_path))
                    elif fund_matches:
                        results["safe_to_migrate"].append(str(file_path))

                except Exception as e:
                    print(f"⚠️  读取文件失败: {file_path} - {e}")

        self._print_validation_results(results)
        return results

    def migrate_files(self, dry_run: bool = False) -> bool:
        """执行迁移"""
        print(f"📊 开始迁移(dry_run={dry_run})...")

        if not dry_run:
            self.backup_dir.mkdir(parents=True, exist_ok=True)

        success_count = 0
        error_count = 0

        validation_results = self.validate_migration()
        safe_files = validation_results["safe_to_migrate"]

        for file_path_str in safe_files:
            file_path = Path(file_path_str)
            try:
                if self._migrate_single_file(file_path, dry_run):
                    success_count += 1
                else:
                    error_count += 1
            except Exception as e:
                print(f"❌ 迁移失败: {file_path} - {e}")
                error_count += 1

        print(f"\n✅ 迁移完成: 成功 {success_count} 个文件, 失败 {error_count} 个文件")

        if not dry_run and success_count > 0:
            self._save_migration_log()

        return error_count == 0

    def _migrate_single_file(self, file_path: Path, dry_run: bool) -> bool:
        """迁移单个文件"""
        try:
            content = file_path.read_text(encoding="utf-8")
            original_content = content

            # 执行替换
            if file_path.suffix == ".py":
                # Python 文件中的字符串替换
                content = re.sub(r'(["\'])fund(["\'])([^_a-zA-Z])', r"\1fund_data\2\3", content)
            elif file_path.suffix in [".json", ".yaml", ".yml"]:
                # 配置文件中的类型替换
                content = re.sub(r'(["\'])fund(["\'])\s*:', r"\1fund_data\2:", content)

            # 初始化备份路径变量
            backup_path = None
            if content != original_content:
                if not dry_run:
                    # 备份文件
                    backup_path = self.backup_dir / file_path.relative_to(self.project_root)
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file_path, backup_path)

                    # 保存新内容
                    file_path.write_text(content, encoding="utf-8")

                self.migration_log.append(
                    {
                        "file": str(file_path),
                        "timestamp": datetime.now().isoformat(),
                        "backup": str(backup_path) if backup_path and not dry_run else None,
                    },
                )

                print(f"✅{'[DRY-RUN] ' if dry_run else ''}迁移: {file_path}")
                return True

            return True

        except Exception as e:
            print(f"❌ 处理文件失败: {file_path} - {e}")
            return False

    def rollback_migration(self, migration_log_path: str | None = None) -> bool:
        """回滚迁移"""
        print("📊 开始回滚迁移...")

        if migration_log_path:
            log_path = Path(migration_log_path)
        else:
            # 查找最新的迁移日志
            log_files = list(
                (self.project_root / "backups" / "migration").glob("*/migration_log.json"),
            )
            if not log_files:
                print("❌ 未找到迁移日志文件")
                return False
            log_path = max(log_files, key=lambda p: p.stat().st_mtime)

        try:
            with open(log_path, encoding="utf-8") as f:
                migration_log = json.load(f)

            success_count = 0
            for entry in migration_log:
                backup_path = Path(entry["backup"])
                original_path = Path(entry["file"])

                if backup_path.exists():
                    shutil.copy2(backup_path, original_path)
                    success_count += 1
                    print(f"✅ 回滚: {original_path}")
                else:
                    print(f"⚠️  备份文件不存在 {backup_path}")

            print(f"\n✅ 回滚完成: {success_count} 个文件")
            return True

        except Exception as e:
            print(f"❌ 回滚失败: {e}")
            return False

    def _should_skip_file(self, file_path: Path) -> bool:
        """判断是否跳过文件"""
        # 跳过排除目录中的文件
        for part in file_path.parts:
            if part in self.exclude_dirs:
                return True

        # 跳过二进制文件
        if file_path.suffix in [".pyc", ".pyo", ".so", ".dll", ".exe"]:
            return True

        return False

    def _print_validation_results(self, results: dict[str, list[str]]):
        """打印验证结果"""
        print("\n📊 验证结果:")
        print(f"  使用 'fund' 类型的文件: {len(results['fund_usage'])} 个")
        print(f"  使用 'fund_data' 类型的文件: {len(results['fund_data_usage'])} 个")
        print(f"  存在潜在冲突的文件: {len(results['potential_conflicts'])} 个")
        print(f"  可安全迁移的文件: {len(results['safe_to_migrate'])} 个")

        if results["potential_conflicts"]:
            print("\n⚠️  需要额外检查的冲突文件:")
            for file_path in results["potential_conflicts"][:10]:  # 只显示前10个
                print(f"    {file_path}")
            if len(results["potential_conflicts"]) > 10:
                print(f"    ... 还有 {len(results['potential_conflicts']) - 10} 个文件")

    def _save_migration_log(self):
        """保存迁移日志"""
        log_path = self.backup_dir / "migration_log.json"
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(self.migration_log, f, indent=2, ensure_ascii=False)
        print(f"📊 迁移日志已保存至 {log_path}")


def main():
    parser = argparse.ArgumentParser(description="数据类型迁移工具")
    parser.add_argument("--validate", action="store_true", help="验证迁移影响范围")
    parser.add_argument("--migrate", action="store_true", help="执行迁移")
    parser.add_argument("--rollback", action="store_true", help="回滚迁移")
    parser.add_argument("--dry-run", action="store_true", help="试运行模式")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--log-path", help="回滚时指定迁移日志路径")

    args = parser.parse_args()

    tool = DataTypeMigrationTool(args.project_root)

    if args.validate:
        tool.validate_migration()
    elif args.migrate:
        tool.migrate_files(dry_run=args.dry_run)
    elif args.rollback:
        tool.rollback_migration(args.log_path)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
