#!/usr/bin/env python3
"""全项目BAK文件清理工具
用于清理整个项目中的所有.bak文件

使用场景：
- 清理开发过程中产生的所有BAK备份文件
- 节省磁盘空间
- 保持项目目录整洁
"""

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


class ProjectBakFileCleanup:
    """全项目BAK文件清理器"""

    def __init__(self, base_dir: str = None):
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).parent.parent
        self.logger = self._setup_logger()

        # 排除的目录（不清理这些目录中的.bak文件）
        self.exclude_dirs = {
            ".git", "__pycache__", "node_modules", ".pytest_cache",
            ".mypy_cache", ".ruff_cache", "venv", "env", ".venv",
        }

    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger("project_bak_cleanup")
        logger.setLevel(logging.INFO)

        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        return logger

    def find_all_bak_files(self) -> list[Path]:
        """查找项目中所有的BAK文件
        
        Returns:
            BAK文件路径列表

        """
        if not self.base_dir.exists():
            self.logger.warning(f"目录不存在 {self.base_dir}")
            return []

        bak_files = []

        # 递归查找所有.bak文件
        for pattern in ["**/*.bak", "**/*.bak2", "**/*.bak3", "**/*.bak4", "**/*.final_bak"]:
            for bak_file in self.base_dir.glob(pattern):
                # 检查是否在排除目录中
                if not any(exclude_dir in bak_file.parts for exclude_dir in self.exclude_dirs):
                    bak_files.append(bak_file)

        # 去重并排序
        bak_files = sorted(list(set(bak_files)))
        self.logger.info(f"找到 {len(bak_files)} 个BAK文件")
        return bak_files

    def get_file_age_days(self, file_path: Path) -> int:
        """获取文件年龄，天数
        
        Args:
            file_path: 文件路径
            
        Returns:
            文件年龄，天数

        """
        try:
            file_time = datetime.fromtimestamp(file_path.stat().st_mtime)
            age = (datetime.now() - file_time).days
            return age
        except Exception as e:
            self.logger.error(f"获取文件时间失败 {file_path}: {e}")
            return 0

    def show_bak_files_summary(self):
        """显示BAK文件概要"""
        bak_files = self.find_all_bak_files()

        if not bak_files:
            print("✅ 项目中暂未找到任何BAK文件")
            return

        print(f"📊 项目BAK文件概要 (共 {len(bak_files)} 个文件)")
        print("=" * 80)

        total_size = 0
        age_groups = {"1天内": 0, "1-7天": 0, "7-30天": 0, "30天以上": 0}
        type_groups = {}

        for bak_file in bak_files:
            size = bak_file.stat().st_size
            total_size += size
            age_days = self.get_file_age_days(bak_file)

            # 按年龄分组
            if age_days <= 1:
                age_groups["1天内"] += 1
            elif age_days <= 7:
                age_groups["1-7天"] += 1
            elif age_days <= 30:
                age_groups["7-30天"] += 1
            else:
                age_groups["30天以上"] += 1

            # 按类型分组
            if bak_file.name.endswith(".final_bak"):
                file_type = ".final_bak"
            elif bak_file.name.endswith(".bak4"):
                file_type = ".bak4"
            elif bak_file.name.endswith(".bak3"):
                file_type = ".bak3"
            elif bak_file.name.endswith(".bak2"):
                file_type = ".bak2"
            else:
                file_type = ".bak"

            type_groups[file_type] = type_groups.get(file_type, 0) + 1

        print(f"📁 总大小: {total_size / (1024*1024):.2f} MB")
        print(f"📂 分布在 {len(set(f.parent for f in bak_files))} 个目录中")

        print("\n📅 按年龄分布:")
        for age_range, count in age_groups.items():
            print(f"  {age_range}: {count} 个文件")

        print("\n📋 按类型分布:")
        for file_type, count in sorted(type_groups.items()):
            print(f"  {file_type}: {count} 个文件")

        # 显示前10个最大的文件
        largest_files = sorted(bak_files, key=lambda f: f.stat().st_size, reverse=True)[:10]
        if largest_files:
            print("\n📈 最大的10个BAK文件:")
            for i, bak_file in enumerate(largest_files, 1):
                size_mb = bak_file.stat().st_size / (1024*1024)
                rel_path = bak_file.relative_to(self.base_dir)
                print(f"  {i:2d}. {rel_path} ({size_mb:.2f} MB)")

    def cleanup_all_bak_files(self, dry_run: bool = True) -> int:
        """清理所有BAK文件
        
        Args:
            dry_run: 是否为试运行
            
        Returns:
            清理的文件数量

        """
        bak_files = self.find_all_bak_files()
        deleted_count = 0
        total_size_freed = 0

        if not bak_files:
            self.logger.info("没有找到需要清理的BAK文件")
            return 0

        for bak_file in bak_files:
            file_size = bak_file.stat().st_size
            rel_path = bak_file.relative_to(self.base_dir)

            if dry_run:
                self.logger.info(f"[试运行] 将删除 {rel_path} ({file_size/1024:.1f} KB)")
                total_size_freed += file_size
                deleted_count += 1
            else:
                try:
                    bak_file.unlink()
                    self.logger.info(f"已删除 {rel_path} ({file_size/1024:.1f} KB)")
                    total_size_freed += file_size
                    deleted_count += 1
                except Exception as e:
                    self.logger.error(f"删除失败 {rel_path}: {e}")

        if dry_run:
            print("\n📊 试运行结果:")
            print(f"  将清理 {deleted_count} 个BAK文件")
            print(f"  将释放 {total_size_freed/(1024*1024):.2f} MB 磁盘空间")
        else:
            print("\n✅ 清理完成:")
            print(f"  删除了 {deleted_count} 个BAK文件")
            print(f"  释放了 {total_size_freed/(1024*1024):.2f} MB 磁盘空间")

        return deleted_count


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="全项目BAK文件清理工具")
    parser.add_argument(
        "--base-dir",
        default=None,
        help="项目根目录路径，默认为脚本所在目录的父目录",
    )
    parser.add_argument(
        "--action",
        choices=["summary", "cleanup"],
        default="summary",
        help="执行的操作: summary=显示概要, cleanup=清理文件",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="试运行模式，不实际删除文件",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制执行，忽略试运行模式",
    )

    args = parser.parse_args()

    # 安全检查，默认为试运行模式
    if args.action == "cleanup" and not args.force and not args.dry_run:
        args.dry_run = True
        print("⚠️  默认开启试运行模式，使用 --force 参数来实际删除")

    cleanup = ProjectBakFileCleanup(args.base_dir)

    if args.action == "summary":
        cleanup.show_bak_files_summary()
    elif args.action == "cleanup":
        if not args.force and not args.dry_run:
            print("⚠️  清理所有BAK文件需要使用 --force 参数或 --dry-run 参数")
            return

        deleted = cleanup.cleanup_all_bak_files(dry_run=args.dry_run)

        if deleted == 0:
            print("✅ 没有找到需要清理的BAK文件")


if __name__ == "__main__":
    main()
