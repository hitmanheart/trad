#!/usr/bin/env python3
"""
AST Codemod 工具:批量更新 core.data 到 infra.persistence 的导入路径
遵循 Phase 3.4 规范,确保导入路径的系统性迁移
"""

import argparse
import ast
import logging
import os
import sys
from pathlib import Path

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class ImportPathUpdater(ast.NodeTransformer):
    """AST节点转换器,用于更新导入路径"""

    def __init__(self):
        self.changes_made = False
        self.import_mapping = {
            # 核心映射:core.data -> infra.persistence
            "core.data.catalog_service": "infra.persistence.catalog_service",
            "core.data.data_integrity_service": "infra.persistence.data_integrity_service",
            "core.data.data_validation_framework": "infra.persistence.data_validation_framework",
            "core.data.unified_data_access_service":
                "infra.persistence.unified_data_access_service",
            "core.data.cache_strategy_manager": "infra.persistence.cache_strategy_manager",
            "core.data.data_service_coordinator": "infra.persistence.data_service_coordinator",
            "core.data.data_orchestrator": "infra.persistence.data_orchestrator",
            "core.data.catalog_refresh_service": "infra.persistence.catalog_refresh_service",
            "core.data.event_aware_cache_manager": "infra.persistence.event_aware_cache_manager",
            "core.data.data_consistency_manager": "infra.persistence.data_consistency_manager",
            "core.data.orchestration_globals": "infra.persistence.orchestration_globals",
            "core.data.data_service_registry": "infra.persistence.data_service_registry",
            # 特殊映射:保留在core的模块
            "core.data.structures": "core.data.structures",  # 数据结构保留
            "core.data.data_types": "core.data.data_types",  # 数据类型保留
            "core.data.market_data": "core.data.market_data",  # 市场数据保留
            "core.data.standard_fields": "core.data.standard_fields",  # 标准字段保留
            # 服务层映射:core.data.services -> services
            "core.data.unified_data_downloader": "services.unified_data_downloader",
            "core.data.data_update_scheduler": "services.data_update_scheduler",
        }

    def visit_Import(self, node: ast.Import) -> ast.Import:
        """处理 import xxx 语句"""
        new_names = []
        for alias in node.names:
            old_name = alias.name
            new_name = self._get_new_import_path(old_name)
            if new_name != old_name:
                self.changes_made = True
                logger.info(f"更新导入: {old_name} -> {new_name}")
                alias.name = new_name
            new_names.append(alias)
        node.names = new_names
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.ImportFrom:
        """处理 from xxx import yyy 语句"""
        if node.module:
            old_module = node.module
            new_module = self._get_new_import_path(old_module)
            if new_module != old_module:
                self.changes_made = True
                logger.info(f"更新from导入: from {old_module} -> from {new_module}")
                node.module = new_module
        return node

    def _get_new_import_path(self, old_path: str) -> str:
        """获取新的导入路径"""
        # 精确匹配
        if old_path in self.import_mapping:
            return self.import_mapping[old_path]

        # 前缀匹配
        for old_prefix, new_prefix in self.import_mapping.items():
            if old_path.startswith(old_prefix + "."):
                suffix = old_path[len(old_prefix) :]
                return new_prefix + suffix

        return old_path


def update_file_imports(file_path: Path) -> tuple[bool, str]:
    """更新单个文件的导入路径"""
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
            return False, "无法解码文件编码"

        # 解析AST
        try:
            tree = ast.parse(content)
        except SyntaxError as e:
            return False, f"语法错误: {e}"

        # 应用转换
        updater = ImportPathUpdater()
        new_tree = updater.visit(tree)

        if updater.changes_made:
            # 生成新代码 - 使用ast.unparse替代astor
            try:
                # Python 3.9+ 支持ast.unparse
                new_content = ast.unparse(new_tree)
            except AttributeError:
                # 降级到简单的字符串替换方法
                logger.warning(f"使用字符串替换方法处理 {file_path}")
                new_content = content
                for old_path, new_path in updater.import_mapping.items():
                    if old_path != new_path:
                        new_content = new_content.replace(f"from {old_path}", f"from {new_path}")
                        new_content = new_content.replace(
                            f"import {old_path}", f"import {new_path}"
                        )

            # 写回文件
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(new_content)

            return True, "已更新"
        else:
            return False, "无需更新"

    except Exception as e:
        return False, f"处理失败: {e}"


def find_python_files(root_dir: Path, exclude_patterns: set[str] | None = None) -> list[Path]:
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

                if any(
                    pattern in content
                    for pattern in ["from infra.persistence.", "import infra.persistence."]
                ):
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
