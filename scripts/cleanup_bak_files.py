#!/usr/bin/env python3
"""
BAK文件清理工具
安全清理AtomicFileWriter生成的.bak备份文件

使用场景：
- 定期清理过期的BAK文件，避免文件数量过多
- 保留最近的BAK文件作为安全备份
- 支持批量清理和选择性清理
"""

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


class BakFileCleanup:
    """BAK文件清理器"""

    def __init__(self, base_dir: str = "/app/trad_data/unified/raw/stock/daily"):
        self.base_dir = Path(base_dir)
        self.logger = self._setup_logger()

    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger("bak_cleanup")
        logger.setLevel(logging.INFO)

        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        return logger

    def find_bak_files(self, pattern: str = "*.bak") -> list[Path]:
        """查找所有BAK文件

        Args:
            pattern: 文件匹配模式

        Returns:
            BAK文件路径列表
        """
        if not self.base_dir.exists():
            self.logger.warning(f"目录不存在: {self.base_dir}")
            return []

        bak_files = list(self.base_dir.glob(pattern))
        self.logger.info(f"找到 {len(bak_files)} 个BAK文件")
        return bak_files

    def get_file_age_days(self, file_path: Path) -> int:
        """获取文件年龄（天数）

        Args:
            file_path: 文件路径

        Returns:
            文件年龄（天数）
        """
        try:
            file_time = datetime.fromtimestamp(file_path.stat().st_mtime)
            age = (datetime.now() - file_time).days
            return age
        except Exception as e:
            self.logger.error(f"获取文件时间失败 {file_path}: {e}")
            return 0

    def cleanup_old_bak_files(
        self, max_age_days: int = 7, dry_run: bool = True, keep_recent: int = 1
    ) -> int:
        """清理过期的BAK文件

        Args:
            max_age_days: 最大保留天数
            dry_run: 是否为试运行（不实际删除）
            keep_recent: 每个股票保留最近的BAK文件数量

        Returns:
            清理的文件数量
        """
        bak_files = self.find_bak_files()
        if not bak_files:
            return 0

        # 按股票代码分组
        stock_bak_files = {}
        for bak_file in bak_files:
            # 提取股票代码（假设文件名格式为 {symbol}_daily.csv.bak）
            name_parts = bak_file.name.split("_")
            if len(name_parts) >= 2:
                symbol = name_parts[0]
                if symbol not in stock_bak_files:
                    stock_bak_files[symbol] = []
                stock_bak_files[symbol].append(bak_file)

        deleted_count = 0

        for _symbol, files in stock_bak_files.items():
            # 按修改时间排序（最新的在前）
            files.sort(key=lambda f: f.stat().st_mtime, reverse=True)

            # 保留最近的文件
            files_to_check = files[keep_recent:] if keep_recent > 0 else files

            for bak_file in files_to_check:
                age_days = self.get_file_age_days(bak_file)

                if age_days > max_age_days:
                    if dry_run:
                        self.logger.info(f"[试运行] 将删除: {bak_file} (年龄: {age_days}天)")
                    else:
                        try:
                            bak_file.unlink()
                            self.logger.info(f"已删除: {bak_file} (年龄: {age_days}天)")
                            deleted_count += 1
                        except Exception as e:
                            self.logger.error(f"删除失败 {bak_file}: {e}")
                else:
                    self.logger.debug(f"保留: {bak_file} (年龄: {age_days}天)")

        return deleted_count

    def cleanup_all_bak_files(self, dry_run: bool = True) -> int:
        """清理所有BAK文件

        Args:
            dry_run: 是否为试运行

        Returns:
            清理的文件数量
        """
        bak_files = self.find_bak_files()
        deleted_count = 0

        for bak_file in bak_files:
            if dry_run:
                self.logger.info(f"[试运行] 将删除: {bak_file}")
            else:
                try:
                    bak_file.unlink()
                    self.logger.info(f"已删除: {bak_file}")
                    deleted_count += 1
                except Exception as e:
                    self.logger.error(f"删除失败 {bak_file}: {e}")

        return deleted_count

    def show_bak_files_summary(self):
        """显示BAK文件摘要"""
        bak_files = self.find_bak_files()

        if not bak_files:
            print("📋 没有找到BAK文件")
            return

        print(f"📋 BAK文件摘要 (共 {len(bak_files)} 个文件)")
        print("=" * 60)

        total_size = 0
        age_groups = {"1天内": 0, "1-7天": 0, "7-30天": 0, "30天以上": 0}

        for bak_file in bak_files:
            size = bak_file.stat().st_size
            total_size += size
            age_days = self.get_file_age_days(bak_file)

            if age_days <= 1:
                age_groups["1天内"] += 1
            elif age_days <= 7:
                age_groups["1-7天"] += 1
            elif age_days <= 30:
                age_groups["7-30天"] += 1
            else:
                age_groups["30天以上"] += 1

        print(f"总大小: {total_size / 1024:.2f} KB")
        print("\n按年龄分布:")
        for age_range, count in age_groups.items():
            print(f"  {age_range}: {count} 个文件")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="BAK文件清理工具")
    parser.add_argument(
        "--base-dir", default="G:/gp/trad/trad_data/unified/raw/stock/daily", help="基础目录路径"
    )
    parser.add_argument("--max-age", type=int, default=7, help="最大保留天数（默认7天）")
    parser.add_argument(
        "--keep-recent", type=int, default=1, help="每个股票保留最近的BAK文件数量（默认1个）"
    )
    parser.add_argument(
        "--action",
        choices=["summary", "cleanup-old", "cleanup-all"],
        default="summary",
        help="执行的操作",
    )
    parser.add_argument("--dry-run", action="store_true", help="试运行模式（不实际删除文件）")
    parser.add_argument("--force", action="store_true", help="强制执行（非试运行模式）")

    args = parser.parse_args()

    # 安全检查：默认为试运行模式
    if not args.force and not args.dry_run:
        args.dry_run = True
        print("⚠️  默认启用试运行模式，使用 --force 参数进行实际删除")

    cleanup = BakFileCleanup(args.base_dir)

    if args.action == "summary":
        cleanup.show_bak_files_summary()
    elif args.action == "cleanup-old":
        deleted = cleanup.cleanup_old_bak_files(
            max_age_days=args.max_age, dry_run=args.dry_run, keep_recent=args.keep_recent
        )
        if args.dry_run:
            print(f"\n📊 试运行结果: 将清理 {deleted} 个BAK文件")
        else:
            print(f"\n✅ 清理完成: 删除了 {deleted} 个BAK文件")
    elif args.action == "cleanup-all":
        if not args.force:
            print("❌ 清理所有BAK文件需要使用 --force 参数")
            return

        deleted = cleanup.cleanup_all_bak_files(dry_run=args.dry_run)
        if args.dry_run:
            print(f"\n📊 试运行结果: 将清理 {deleted} 个BAK文件")
        else:
            print(f"\n✅ 清理完成: 删除了 {deleted} 个BAK文件")


if __name__ == "__main__":
    main()
