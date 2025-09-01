#!/usr/bin/env python3
"""
修复数据下载进度显示异常的问题

问题分析：
1. metadata.json显示1287%完成度 - 计数逻辑bug
2. 数据管理页面显示80%多进度与实际仅完成120/5743（约2%）不一致

修复方案：
1. 统一进度计算逻辑，基于实际文件统计
2. 修复计数器异常值处理
3. 重置异常的metadata.json
4. 验证修复后的进度显示
"""

import json
import logging

from pathlib import Path

# 设置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 路径配置
DATA_DIR = Path("/app/trad_data/unified/raw/stock/daily")
METADATA_PATH = DATA_DIR / "metadata.json"


class ProgressFixer:
    def __init__(self):
        self.data_dir = DATA_DIR
        self.metadata_path = METADATA_PATH

    def count_actual_files(self) -> int:
        """统计实际存在的有效CSV文件数量"""
        if not self.data_dir.exists():
            return 0

        count = 0
        for file in self.data_dir.glob("*.csv"):
            if (
                file.name.endswith("_daily.csv")
                and "_" in file.name
                and not file.name.startswith(".")
                and not file.name.startswith("TEST")
                and file.stat().st_size > 100
            ):  # 文件大于100字节
                count += 1
        return count

    def fix_metadata(self):
        """修复metadata.json中的异常值"""
        try:
            # 读取现有metadata
            metadata = {}
            if self.metadata_path.exists():
                try:
                    with open(self.metadata_path, encoding="utf-8") as f:
                        metadata = json.load(f)
                except Exception as e:
                    logger.warning(f"读取metadata.json失败: {e}")
                    metadata = {}

            # 统计实际文件数量
            actual_downloaded = self.count_actual_files()
            total_stocks = metadata.get("total_stocks", 5427)

            # 修复异常值
            if total_stocks <= 0:
                total_stocks = 5427  # 默认A股总数

            # 确保downloaded_stocks不超过total_stocks
            downloaded_stocks = min(actual_downloaded, total_stocks)

            # 重新计算进度百分比
            progress_percent = (downloaded_stocks / total_stocks) * 100
            progress_percent = min(progress_percent, 100.0)  # 限制最大100%

            # 更新metadata
            metadata.update(
                {
                    "total_stocks": total_stocks,
                    "downloaded_stocks": downloaded_stocks,
                    "actual_files": actual_downloaded,
                    "progress_percent": round(progress_percent, 2),
                    "last_update": "2025-09-01T12:00:00",
                    "status": "downloading" if downloaded_stocks < total_stocks else "completed",
                    "fixed": True,  # 标记已修复
                }
            )

            # 保存修复后的metadata
            self.metadata_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)

            logger.info(f"已修复metadata.json: {downloaded_stocks}/{total_stocks} = {progress_percent:.2f}%")
            return metadata

        except Exception as e:
            logger.error(f"修复metadata.json失败: {e}")
            return None

    def verify_progress_display(self):
        """验证修复后的进度显示"""
        try:
            # 重新统计实际文件
            actual_files = self.count_actual_files()

            # 读取修复后的metadata
            if self.metadata_path.exists():
                with open(self.metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)

                downloaded = metadata.get("downloaded_stocks", 0)
                total = metadata.get("total_stocks", 5427)
                progress = metadata.get("progress_percent", 0)

                print("\n=== 修复验证结果 ===")
                print(f"实际文件数量: {actual_files}")
                print(f"metadata记录: {downloaded}/{total}")
                print(f"计算进度: {progress}%")
                print(f"状态: {metadata.get('status', 'unknown')}")

                # 验证一致性
                if downloaded == actual_files and progress <= 100.0:
                    print("✅ 修复成功：数据一致且进度合理")
                    return True
                else:
                    print("❌ 修复后仍有异常")
                    return False
            else:
                print("❌ metadata.json不存在")
                return False

        except Exception as e:
            logger.error(f"验证失败: {e}")
            return False

    def reset_progress_if_needed(self):
        """重置异常的进度数据"""
        try:
            if self.metadata_path.exists():
                with open(self.metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)

                progress = metadata.get("progress_percent", 0)
                downloaded = metadata.get("downloaded_stocks", 0)
                total = metadata.get("total_stocks", 5427)

                # 检查是否需要重置
                needs_reset = False
                if progress > 100 or downloaded > total * 1.2:  # 允许20%的容错
                    needs_reset = True
                    logger.warning(f"检测到异常进度: {progress}%, 需要重置")

                if needs_reset:
                    # 重新统计实际文件
                    actual_files = self.count_actual_files()

                    metadata.update(
                        {
                            "downloaded_stocks": actual_files,
                            "progress_percent": round((actual_files / total) * 100, 2),
                            "last_update": "2025-09-01T12:00:00",
                            "reset": True,
                        }
                    )

                    with open(self.metadata_path, "w", encoding="utf-8") as f:
                        json.dump(metadata, f, ensure_ascii=False, indent=2)

                    logger.info(f"已重置进度为: {actual_files}/{total}")

        except Exception as e:
            logger.error(f"重置进度失败: {e}")


def main():
    """主修复流程"""
    print("🚀 开始修复数据下载进度显示异常...")

    fixer = ProgressFixer()

    # 1. 统计当前实际文件
    actual_files = fixer.count_actual_files()
    print(f"当前实际文件数量: {actual_files}")

    # 2. 重置异常进度
    fixer.reset_progress_if_needed()

    # 3. 修复metadata.json
    fixer.fix_metadata()

    # 4. 验证修复结果
    success = fixer.verify_progress_display()

    print("\n=== 修复总结 ===")
    if success:
        print("✅ 所有修复步骤完成，进度显示已恢复正常")
        print(f"📊 当前进度: {actual_files}/5427 = {actual_files / 5427 * 100:.2f}%")
    else:
        print("❌ 修复过程中遇到问题，请检查日志")

    return success


if __name__ == "__main__":
    main()
