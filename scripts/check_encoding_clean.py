#!/usr/bin/env python3
"""编码检查脚本
检查项目中所有文件的编码是否为UTF-8，并提供修复建议。
与.github/workflows/encoding-check.yml 集成使用。
"""

import argparse
import sys
from pathlib import Path

import chardet


class EncodingChecker:
    """编码检查器"""

    def __init__(self, fix_mode: bool = False, verbose: bool = False):
        self.fix_mode = fix_mode
        self.verbose = verbose
        self.issues_found = []
        self.files_checked = 0
        self.files_fixed = 0

        # 需要检查的文件扩展名
        self.check_extensions = {
            ".py", ".pyx", ".pyi",  # Python files
            ".js", ".ts", ".jsx", ".tsx",  # JavaScript/TypeScript
            ".html", ".htm", ".xml",  # Markup
            ".css", ".scss", ".sass",  # Stylesheets
            ".json", ".yaml", ".yml",  # Config files
            ".md", ".rst", ".txt",  # Documentation
            ".sql",  # Database
            ".sh", ".bash",  # Shell scripts
        }

        # 排除的目录和文件模式
        self.exclude_patterns = [
            ".git", "__pycache__", ".pytest_cache", "node_modules",
            ".benchmarks", "vendor", "models/trained", "models/test",
            ".coverage", ".mypy_cache", ".ruff_cache",
            "backups", "artifacts",
        ]

    def should_check_file(self, file_path: Path) -> bool:
        """判断是否需要检查文件"""
        # 检查文件扩展名
        if file_path.suffix not in self.check_extensions:
            return False

        # 检查是否在排除目录中
        for pattern in self.exclude_patterns:
            if pattern in str(file_path):
                return False

        return True

    def detect_encoding(self, file_path: Path) -> tuple[str | None, float]:
        """检测文件编码"""
        try:
            with open(file_path, "rb") as f:
                raw_data = f.read()
                if not raw_data:
                    return "utf-8", 1.0  # 空文件默认为UTF-8

                result = chardet.detect(raw_data)
                return result["encoding"], result["confidence"]
        except Exception as e:
            if self.verbose:
                print(f"检测编码失败 {file_path}: {e}")
            return None, 0.0

    def has_bom(self, file_path: Path) -> bool:
        """检查文件是否有BOM标记"""
        try:
            with open(file_path, "rb") as f:
                first_bytes = f.read(3)
                return first_bytes == b"\xef\xbb\xbf"
        except Exception:
            return False

    def has_encoding_declaration(self, file_path: Path) -> bool:
        """检查Python文件是否有编码声明"""
        if file_path.suffix not in [".py", ".pyx", ".pyi"]:
            return True  # 非Python文件不需要编码声明

        try:
            # 严格使用UTF-8编码读取文件
            with open(file_path, encoding="utf-8") as f:
                first_line = f.readline().strip()
                second_line = f.readline().strip()

                # 检查前两行是否有编码声明
                encoding_patterns = [
                    "# -*- coding: utf-8 -*-",
                    "# coding: utf-8",
                    "# coding=utf-8",
                ]

                for pattern in encoding_patterns:
                    if pattern in first_line or pattern in second_line:
                        return True

                return False
        except UnicodeDecodeError as e:
            print(f"编码错误在文件 {file_path}: {e}")
            return False
        except Exception:
            return False

    def remove_bom(self, file_path: Path) -> bool:
        """移除BOM标记"""
        try:
            with open(file_path, "rb") as f:
                content = f.read()

            if content.startswith(b"\xef\xbb\xbf"):
                content = content[3:]  # 移除BOM
                with open(file_path, "wb") as f:
                    f.write(content)
                return True
            return False
        except Exception as e:
            if self.verbose:
                print(f"移除BOM失败 {file_path}: {e}")
            return False

    def add_encoding_declaration(self, file_path: Path) -> bool:
        """为Python文件添加编码声明"""
        try:
            # 严格使用UTF-8编码读取文件
            with open(file_path, encoding="utf-8") as f:
                lines = f.readlines()
        except UnicodeDecodeError as e:
            print(f"编码错误在文件 {file_path}: {e}")
            return False

            # 检查第一行是否是shebang
            has_shebang = lines and lines[0].startswith("#!")

            encoding_line = "# -*- coding: utf-8 -*-\n"

            if has_shebang:
                # 在shebang后插入编码声明
                lines.insert(1, encoding_line)
            else:
                # 在文件开头插入编码声明
                lines.insert(0, encoding_line)

            with open(file_path, "w", encoding="utf-8", newline="\n") as f:
                f.writelines(lines)

            return True
        except Exception as e:
            if self.verbose:
                print(f"添加编码声明失败 {file_path}: {e}")
            return False

    def check_file(self, file_path: Path) -> dict:
        """检查单个文件"""
        self.files_checked += 1

        result = {
            "file": str(file_path),
            "issues": [],
            "fixed": [],
        }

        # 检测编码
        detected_encoding, confidence = self.detect_encoding(file_path)

        if detected_encoding is None:
            result["issues"].append("无法检测文件编码")
            return result

        # 检查是否为UTF-8编码
        if detected_encoding.lower() not in ["utf-8", "ascii"]:
            issue = f"非UTF-8编码: {detected_encoding} (置信度: {confidence:.2f})"
            result["issues"].append(issue)

            if self.fix_mode:
                # 尝试转换为UTF-8
                if self.convert_to_utf8(file_path, detected_encoding):
                    result["fixed"].append("转换为UTF-8编码")
                    self.files_fixed += 1

        # 检查BOM标记
        if self.has_bom(file_path):
            result["issues"].append("包含BOM标记")

            if self.fix_mode:
                if self.remove_bom(file_path):
                    result["fixed"].append("移除BOM标记")
                    self.files_fixed += 1

        # 检查Python文件的编码声明
        if file_path.suffix in [".py", ".pyx", ".pyi"]:
            if not self.has_encoding_declaration(file_path):
                result["issues"].append("缺少编码声明")

                if self.fix_mode:
                    if self.add_encoding_declaration(file_path):
                        result["fixed"].append("添加编码声明")
                        self.files_fixed += 1

        if result["issues"]:
            self.issues_found.append(result)

        return result

    def convert_to_utf8(self, file_path: Path, source_encoding: str) -> bool:
        """将文件转换为UTF-8编码"""
        try:
            # 严格使用指定编码读取文件
            with open(file_path, encoding=source_encoding) as f:
                content = f.read()
        except UnicodeDecodeError as e:
            if self.verbose:
                print(f"编码错误 {file_path}: {e}")
            return False

        try:
            with open(file_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)

            return True
        except Exception as e:
            if self.verbose:
                print(f"转换编码失败 {file_path}: {e}")
            return False

    def check_directory(self, directory: Path) -> None:
        """检查目录中的所有文件"""
        for file_path in directory.rglob("*"):
            if file_path.is_file() and self.should_check_file(file_path):
                result = self.check_file(file_path)

                if self.verbose and (result["issues"] or result["fixed"]):
                    print(f"\n文件: {file_path}")
                    if result["issues"]:
                        print(f"  问题: {', '.join(result['issues'])}")
                    if result["fixed"]:
                        print(f"  已修复: {', '.join(result['fixed'])}")

    def print_summary(self) -> None:
        """打印检查结果摘要"""
        print("\n=== 编码检查结果 ===")
        print(f"检查文件数: {self.files_checked}")
        print(f"发现问题文件数: {len(self.issues_found)}")

        if self.fix_mode:
            print(f"修复文件数: {self.files_fixed}")

        if self.issues_found:
            print("\n问题详情:")
            for issue in self.issues_found:
                print(f"  {issue['file']}: {', '.join(issue['issues'])}")
                if issue["fixed"]:
                    print(f"    已修复: {', '.join(issue['fixed'])}")

    def run(self, target_path: str) -> int:
        """运行编码检查"""
        target = Path(target_path)

        if not target.exists():
            print(f"错误: 路径不存在 {target_path}")
            return 1

        print(f"开始检查: {target_path}")
        print(f"修复模式: {'开启' if self.fix_mode else '关闭'}")

        if target.is_file():
            self.check_file(target)
        else:
            self.check_directory(target)

        self.print_summary()

        # 如果发现问题且不是修复模式，返回非零退出码
        if self.issues_found and not self.fix_mode:
            return 1

        return 0


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="检查文件编码是否为UTF-8")
    parser.add_argument("path", nargs="?", default=".", help="要检查的文件或目录路径")
    parser.add_argument("--fix", action="store_true", help="自动修复发现的问题")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")

    args = parser.parse_args()

    checker = EncodingChecker(fix_mode=args.fix, verbose=args.verbose)
    exit_code = checker.run(args.path)

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
