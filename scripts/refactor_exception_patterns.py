#!/usr/bin/env python3
"""
异常重构模式识别
自动识别代码中的异常处理模式并进行重构

"""

import importlib
from pathlib import Path
from typing import Any

# 动态导入避免静态分析错误
try:
    exception_refactor_module = importlib.import_module("core.exception_refactor")
    ExceptionPatternAnalyzer = exception_refactor_module.ExceptionPatternAnalyzer
    from core.logging.log_config import get_logger

    imports_available = True
except ImportError:
    # 如果无法导入，使用模拟类
    class ExceptionPatternAnalyzer:  # type: ignore
        def analyze_file(self, file_path: str) -> list[Any]:
            return []

    def get_logger(name: str):
        import logging

        return logging.getLogger(name)

    imports_available = False

logger = get_logger(__name__)


class ExceptionPatternRefactor:
    """异常重构模式识别"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.analyzer: Any = ExceptionPatternAnalyzer()
        self.refactored_files = []

    def refactor_file(self, file_path: Path) -> bool:
        """重构一个文件中的异常处理模式"""
        try:
            # 确保file_path是Path对象
            if isinstance(file_path, str):
                file_path = Path(file_path)

            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            # 分析异常处理模式
            patterns = self.analyzer.analyze_file(str(file_path))
            if not patterns:
                return False

            logger.info(f"在文件 {file_path} 中找到 {len(patterns)} 个异常处理模式")

            # 应用重构
            new_content = self._apply_refactoring(content, patterns, file_path)

            if new_content != content:
                # 备份原文件
                backup_path = file_path.with_suffix(file_path.suffix + ".backup")
                with open(backup_path, "w", encoding="utf-8") as f:
                    f.write(content)

                # 更新重构后的内容
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(new_content)

                self.refactored_files.append(str(file_path))
                logger.info(f"已重构文件 {file_path}")
                return True

        except Exception as e:
            import traceback

            logger.error(f"重构文件 {file_path} 时出错: {e}")
            logger.error(f"错误详情: {traceback.format_exc()}")

        return False

    def _apply_refactoring(self, content: str, patterns: list[Any], file_path: Path) -> str:
        """应用重构到文件内容"""
        lines = content.split("\n")
        new_lines = lines.copy()

        # 按行号倒序排列，避免行号偏移问题
        patterns_sorted = sorted(patterns, key=lambda p: p.line_start, reverse=True)

        for pattern in patterns_sorted:
            if pattern.pattern_type == "init_pattern":
                new_lines = self._refactor_init_pattern(new_lines, pattern, file_path)
            elif pattern.pattern_type == "data_operation_pattern":
                new_lines = self._refactor_data_pattern(new_lines, pattern, file_path)
            elif pattern.pattern_type == "strategy_operation_pattern":
                new_lines = self._refactor_strategy_pattern(new_lines, pattern, file_path)

        return "\n".join(new_lines)

    def _refactor_init_pattern(self, lines: list[str], pattern: Any, file_path: Path) -> list[str]:
        """重构初始化模式的异常处理"""
        # 检查是否已使用异常处理装饰器
        if self._has_exception_handler_import(lines):
            return self._replace_with_context_manager(lines, pattern)
        else:
            return self._add_import_and_replace(lines, pattern, file_path)

    def _refactor_data_pattern(self, lines: list[str], pattern: Any, file_path: Path) -> list[str]:
        """重构数据操作模式的异常处理"""
        if self._has_exception_handler_import(lines):
            return self._replace_with_data_decorator(lines, pattern)
        else:
            return self._add_import_and_replace_data(lines, pattern, file_path)

    def _refactor_strategy_pattern(
        self, lines: list[str], pattern: Any, file_path: Path
    ) -> list[str]:
        """重构策略操作模式的异常处理"""
        if self._has_exception_handler_import(lines):
            return self._replace_with_strategy_decorator(lines, pattern)
        else:
            return self._add_import_and_replace_strategy(lines, pattern, file_path)

    def _has_exception_handler_import(self, lines: list[str]) -> bool:
        """检查是否已导入异常处理装饰器"""
        for line in lines:
            if "from core.exception_handlers import" in line:
                return True
        return False

    def _add_exception_handler_import(self, lines: list[str]) -> list[str]:
        """添加异常处理装饰器导入"""
        # 找到合适的导入位置
        import_index = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                import_index = i + 1
            elif line.strip() == "" and import_index > 0:
                break

        # 添加导入语句
        import_lines = [
            "from core.exception_handlers import (",
            "    exception_context,",
            "    data_exception_handler,",
            "    strategy_exception_handler,",
            "    ExceptionHandlingStrategy,",
            ")",
        ]

        return lines[:import_index] + import_lines + [""] + lines[import_index:]

    def _replace_with_context_manager(self, lines: list[str], pattern: Any) -> list[str]:
        """使用上下文管理器替代try-except块"""
        start_line = pattern.line_start - 1  # 转换为0索引
        end_line = pattern.line_end - 1

        # 获取try块中的业务逻辑
        try_content = []
        in_try_block = False

        for i in range(start_line, end_line + 1):
            line = lines[i].strip()
            if line.startswith("try:"):
                in_try_block = True
                continue
            elif line.startswith("except"):
                break
            elif in_try_block and line and not line.startswith("#"):
                try_content.append(lines[i])

        # 生成新代码
        indent = self._get_line_indent(lines[start_line])
        new_code = [
            f'{indent}with exception_context("generic_operation", '
            f'"{self._get_module_name(pattern.file_path)}", "default") as ctx:',
            f'{indent}    ctx.add_context("operation", "initialization")',
        ]

        # 添加业务逻辑，保持缩进
        for line in try_content:
            new_code.append(f"    {line}")

        # 替换原有代码
        return lines[:start_line] + new_code + lines[end_line + 1 :]

    def _replace_with_data_decorator(self, lines: list[str], pattern: Any) -> list[str]:
        """使用数据装饰器替代try-except块"""
        # 找到try-except块所在函数的起始位置
        func_start = self._find_function_start(lines, pattern.line_start - 1)
        if func_start == -1:
            return lines

        # 添加装饰器
        indent = self._get_line_indent(lines[func_start])
        decorator = (
            f'{indent}@data_exception_handler("data_operation", '
            f"strategy=ExceptionHandlingStrategy.FALLBACK, fallback_value=None)"
        )

        # 移除try-except块，保留业务逻辑
        new_lines = lines.copy()
        new_lines.insert(func_start, decorator)

        return self._remove_try_except_keep_logic(new_lines, pattern)

    def _replace_with_strategy_decorator(self, lines: list[str], pattern: Any) -> list[str]:
        """使用策略装饰器替代try-except块"""
        # 找到try-except块所在函数的起始位置
        func_start = self._find_function_start(lines, pattern.line_start - 1)
        if func_start == -1:
            return lines

        # 添加装饰器
        indent = self._get_line_indent(lines[func_start])
        decorator = (
            f'{indent}@strategy_exception_handler("strategy_operation", '
            f"strategy=ExceptionHandlingStrategy.FALLBACK)"
        )

        # 移除try-except块，保留业务逻辑
        new_lines = lines.copy()
        new_lines.insert(func_start, decorator)

        return self._remove_try_except_keep_logic(new_lines, pattern)

    def _add_import_and_replace(self, lines: list[str], pattern: Any, file_path: Path) -> list[str]:
        """添加导入并替换异常处理"""
        # 添加导入
        lines_with_import = self._add_exception_handler_import(lines)

        # 应用重构
        return self._replace_with_context_manager(lines_with_import, pattern)

    def _add_import_and_replace_data(
        self, lines: list[str], pattern: Any, file_path: Path
    ) -> list[str]:
        """添加导入并替换数据异常处理"""
        # 添加导入
        lines_with_import = self._add_exception_handler_import(lines)

        # 应用重构
        return self._replace_with_data_decorator(lines_with_import, pattern)

    def _add_import_and_replace_strategy(
        self, lines: list[str], pattern: Any, file_path: Path
    ) -> list[str]:
        """添加导入并替换策略异常处理"""
        # 添加导入
        lines_with_import = self._add_exception_handler_import(lines)

        # 应用重构
        return self._replace_with_strategy_decorator(lines_with_import, pattern)

    def _find_function_start(self, lines: list[str], start_from: int) -> int:
        """找到函数起始位置"""
        for i in range(start_from, -1, -1):
            line = lines[i].strip()
            if line.startswith("def ") or line.startswith("async def "):
                return i
        return -1

    def _get_line_indent(self, line: str) -> str:
        """获取行缩进"""
        return line[: len(line) - len(line.lstrip())]

    def _get_module_name(self, file_path: str) -> str:
        """从文件路径获取模块名称"""
        path = Path(file_path)
        if "trad_data" in path.parts:
            return "data_module"
        elif "strategies" in path.parts:
            return "strategy_module"
        elif "core" in path.parts:
            return "core_module"
        else:
            return "generic_module"

    def _remove_try_except_keep_logic(self, lines: list[str], pattern: Any) -> list[str]:
        """移除try-except块但保留业务逻辑"""
        start_line = pattern.line_start - 1
        end_line = pattern.line_end - 1

        # 获取try块中的业务逻辑
        business_logic = []
        in_try_block = False

        for i in range(start_line, end_line + 1):
            line = lines[i]
            stripped = line.strip()

            if stripped.startswith("try:"):
                in_try_block = True
                continue
            elif stripped.startswith("except"):
                break
            elif in_try_block and stripped and not stripped.startswith("#"):
                # 减少一级缩进
                dedented_line = self._dedent_line(line)
                business_logic.append(dedented_line)

        # 替换原有代码
        return lines[:start_line] + business_logic + lines[end_line + 1 :]

    def _dedent_line(self, line: str) -> str:
        """减少一级缩进"""
        if line.startswith("        "):  # 8个空格
            return line[4:]  # 减少4个空格
        elif line.startswith("    "):  # 4个空格
            return line[4:]  # 减少4个空格
        elif line.startswith("\t\t"):  # 2个tab
            return line[1:]  # 减少1个tab
        elif line.startswith("\t"):  # 1个tab
            return line[1:]  # 减少1个tab
        return line

    def refactor_project(self, target_files: list[str] | None = None) -> dict[str, int]:
        """重构整个项目的异常处理模式"""
        if target_files is None:
            # 默认重构已指定的文件
            target_files = [
                "trad_data/data_mapper.py",
                "strategies/strategy_manager.py",
                "core/base/unified_base_manager.py",
                "core/position_sizing/sizer_engines.py",
                "trad_data/sources/baostock/baostock_loader.py",
            ]

        results = {"total_files": len(target_files), "refactored_files": 0, "failed_files": 0}

        for file_path in target_files:
            # 确保file_path是字符串
            if isinstance(file_path, Path):
                file_path = str(file_path)

            full_path = self.project_root / file_path
            if full_path.exists():
                if self.refactor_file(full_path):
                    results["refactored_files"] += 1
                else:
                    results["failed_files"] += 1
            else:
                logger.warning(f"文件不存在: {full_path}")
                results["failed_files"] += 1

        return results

    def generate_refactor_report(self) -> str:
        """生成重构报告"""
        report = ["# 异常处理模式重构报告\n"]
        report.append(f"重构时间: {__import__('datetime').datetime.now()}\n")
        report.append(f"已重构文件数量: {len(self.refactored_files)}\n")

        if self.refactored_files:
            report.append("## 已重构文件列表\n")
            for file_path in self.refactored_files:
                report.append(f"- {file_path}")
            report.append("\n")

        report.append("## 重构内容")
        report.append("- 将传统的try-except模式替换为统一的异常处理装饰器")
        report.append("- 添加了适当的异常处理装饰器")
        report.append("- 使用了统一的异常处理策略")
        report.append("- 统一了异常处理的策略和报告")

        return "\n".join(report)


def main():
    """主函数"""
    logger.info("开始异常处理模式重构...")

    refactor = ExceptionPatternRefactor()

    # 执行重构
    results = refactor.refactor_project()

    logger.info(f"重构完成: {results}")

    # 生成报告
    report = refactor.generate_refactor_report()

    # 保存报告
    report_path = Path("refactor_report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)

    logger.info(f"重构报告已保存: {report_path}")

    return results


if __name__ == "__main__":
    main()
