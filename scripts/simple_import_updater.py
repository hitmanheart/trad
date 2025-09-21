#!/usr/bin/env python3
"""
简化的导入路径更新工具:批量更新 core.data 到 infra.persistence 的导入路径
使用字符串替换方法,避免AST复杂性
"""

import argparse
import logging
import os
import re
import sys
from pathlib import Path

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# 导入路径映射
IMPORT_MAPPING = {
    # 核心映射:core.data -> infra.persistence
    "core.data.catalog_service": "infra.persistence.catalog_service",
    "core.data.data_integrity_service": "infra.persistence.data_integrity_service",
    "core.data.data_validation_framework": "infra.persistence.data_validation_framework",
    "core.data.unified_data_access_service": "infra.persistence.unified_data_access_service",
    "core.data.cache_strategy_manager": "infra.persistence.cache_strategy_manager",
    "core.data.data_service_coordinator": "infra.persistence.data_service_coordinator",
    "core.data.data_orchestrator": "infra.persistence.data_orchestrator",
    "core.data.catalog_refresh_service": "infra.persistence.catalog_refresh_service",
    "core.data.event_aware_cache_manager": "infra.persistence.event_aware_cache_manager",
    "core.data.data_consistency_manager": "infra.persistence.data_consistency_manager",
    "core.data.orchestration_globals": "infra.persistence.orchestration_globals",
    "core.data.data_service_registry": "infra.persistence.data_service_registry",
    # 服务层映射:core.data.services -> services
    "core.data.unified_data_downloader": "services.unified_data_downloader",
    "core.data.data_update_scheduler": "services.data_update_scheduler",
}


def update_file_imports(file_path: Path) -> tuple[bool, str]:
    """更新单个文件的导入路径"""
    try:
        # 尝试多种编码格式
        content = None
        used_encoding = None
        for encoding in ["utf-8", "gbk", "gb2312", "latin1"]:
            try:
                with open(file_path, encoding=encoding) as f:
                    content = f.read()
                used_encoding = encoding
                break
            except UnicodeDecodeError:
                continue

        if content is None:
            return False, "无法解码文件编码"

        changes_made = False

        # 使用正则表达式进行精确替换
        for old_path, new_path in IMPORT_MAPPING.items():
            if old_path == new_path:
                continue

            # 替换 from xxx import yyy 格式
            pattern1 = rf"\bfrom\s+{re.escape(old_path)}\b"
            replacement1 = f"from {new_path}"
            if re.search(pattern1, content):
                content = re.sub(pattern1, replacement1, content)
                changes_made = True
                logger.info(f"更新from导入: {old_path} -> {new_path}")

            # 替换 import xxx 格式
            pattern2 = rf"\bimport\s+{re.escape(old_path)}\b"
            replacement2 = f"import {new_path}"
            if re.search(pattern2, content):
                content = re.sub(pattern2, replacement2, content)
                changes_made = True
                logger.info(f"更新import: {old_path} -> {new_path}")

        if changes_made:
            # 写回文件,使用原编码
            with open(file_path, "w", encoding=used_encoding or "utf-8") as f:
                f.write(content)
            return True, "已更新"
        else:
            return False, "无需更新"

    except Exception as e:
        return False, f"处理失败: {e}"


def find_python_files(root_dir: Path, exclude_patterns: set[str] = None) -> list[Path]:
    """查找所有Python文件"""
    if exclude_patterns is None:
        exclude_patterns = {
            "__pycache__",
            ".git",
            ".pytest_cache",
            "venv",
            "env",
            ".venv",
            "node_modules",
            "build",
            "dist",
            ".tox",
        }

    python_files = []
    for root, dirs, files in os.walk(root_dir):
        # 过滤目录
        dirs[:] = [d for d in dirs if d not in exclude_patterns]

        for file in files:
            if file.endswith(".py"):
                file_path = Path(root) / file
                python_files.append(file_path)

    return python_files


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="批量更新core.data导入路径到infra.persistence")
    parser.add_argument("--root", type=str, default=".", help="项目根目录")
    parser.add_argument("--dry-run", action="store_true", help="仅预览,不实际修改")
    parser.add_argument("--verbose", action="store_true", help="详细输出")

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    root_dir = Path(args.root).resolve()
    if not root_dir.exists():
        logger.error(f"目录不存在: {root_dir}")
        sys.exit(1)

    logger.info(f"开始扫描目录: {root_dir}")

    # 查找所有Python文件
    python_files = find_python_files(root_dir)
    logger.info(f"找到 {len(python_files)} 个Python文件")

    # 统计信息
    updated_files = []
    failed_files = []

    # 处理每个文件
    for file_path in python_files:
        relative_path = file_path.relative_to(root_dir)

        if args.dry_run:
            # 预览模式:只检查不修改
            try:
                # 尝试多种编码格式
                content = None
                for encoding in ["utf-8", "gbk", "gb2312", "latin1"]:
                    try:
                        with open(file_path, encoding=encoding) as f:
                            content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue

                if content is None:
                    logger.error(f"编码错误 {relative_path}: 无法解码文件")
                    failed_files.append((str(relative_path), "无法解码文件编码"))
                    continue

                # 检查是否包含需要更新的导入
                needs_update = False
                for old_path in IMPORT_MAPPING.keys():
                    if f"from {old_path}" in content or f"import {old_path}" in content:
                        needs_update = True
                        break

                if needs_update:
                    logger.info(f"需要更新: {relative_path}")
                    updated_files.append(str(relative_path))

            except Exception as e:
                logger.error(f"检查失败 {relative_path}: {e}")
                failed_files.append((str(relative_path), str(e)))
        else:
            # 实际更新
            success, message = update_file_imports(file_path)
            if success:
                logger.info(f"✓ {relative_path}: {message}")
                updated_files.append(str(relative_path))
            elif "处理失败" in message:
                logger.error(f"✗ {relative_path}: {message}")
                failed_files.append((str(relative_path), message))
            # 无需更新的文件不记录

    # 输出统计结果
    logger.info("\n=== 处理完成 ===")
    logger.info(f"总文件数: {len(python_files)}")
    logger.info(f"{'需要更新' if args.dry_run else '已更新'}: {len(updated_files)}")
    logger.info(f"失败: {len(failed_files)}")

    if updated_files:
        logger.info(f"\n{'需要更新的文件' if args.dry_run else '已更新的文件'}:")
        for file in updated_files:
            logger.info(f"  - {file}")

    if failed_files:
        logger.error("\n失败的文件:")
        for file, error in failed_files:
            logger.error(f"  - {file}: {error}")

    if failed_files:
        sys.exit(1)


if __name__ == "__main__":
    main()
