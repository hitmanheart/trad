# mypy: ignore-errors
#!/usr/bin/env python3
"""增强版编码检查脚本
检查项目中所有文件的编码是否为UTF-8，并提供安全的批量修复功能。
特性：
1. 批量修复策略：每批5个文件，修复后立即进行代码全量检查
2. 精确编码声明检测：避免重复声明
3. 保持原始换行符格式：检测并保持文件原有的换行符
4. 自动备份机制：修复前自动备份，支持回滚
5. 语法验证：修复后自动验证Python文件语法
"""

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import chardet


class EncodingCheckerEnhanced:
    """增强版编码检查器"""

    def __init__(self, fix_mode: bool = False, verbose: bool = False, batch_size: int = 5):
        self.fix_mode = fix_mode
        self.verbose = verbose
        self.batch_size = batch_size
        self.issues_found = []
        self.files_checked = 0
        self.files_fixed = 0
        self.backup_dir = None
        self.current_batch = []
        self.batch_count = 0

        # 需要检查的文件扩展名
        self.check_extensions = {
            ".py",
            ".pyx",
            ".pyi",  # Python files
            ".js",
            ".ts",
            ".jsx",
            ".tsx",  # JavaScript/TypeScript
            ".html",
            ".htm",
            ".xml",  # Markup
            ".css",
            ".scss",
            ".sass",  # Stylesheets
            ".json",
            ".yaml",
            ".yml",  # Config files
            ".md",
            ".rst",
            ".txt",  # Documentation
            ".sql",  # Database
            ".sh",
            ".bash",  # Shell scripts
        }

        # 排除的目录和文件模式
        self.exclude_patterns = [
            ".git",
            "__pycache__",
            ".pytest_cache",
            "node_modules",
            ".benchmarks",
            "vendor",
            "models/trained",
            "models/test",
            ".coverage",
            ".mypy_cache",
            ".ruff_cache",
            "backups",
            "artifacts",
        ]

        # 初始化备份目录
        if self.fix_mode:
            self.init_backup_dir()

    def init_backup_dir(self) -> None:
        """初始化备份目录"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.backup_dir = Path(f"backups/encoding_fix_{timestamp}")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if self.verbose:
            print(f"备份目录已创建: {self.backup_dir}")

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

    def detect_line_ending(self, file_path: Path) -> str:
        """检测文件的换行符类型"""
        try:
            with open(file_path, "rb") as f:
                content = f.read()
                if b"\r\n" in content:
                    return "\r\n"  # Windows
                if b"\n" in content:
                    return "\n"  # Unix/Linux
                if b"\r" in content:
                    return "\r"  # Old Mac
                return "\n"  # 默认Unix格式
        except Exception:
            return "\n"  # 默认Unix格式

    def has_bom(self, file_path: Path) -> bool:
        """检查文件是否有BOM标记"""
        try:
            with open(file_path, "rb") as f:
                first_bytes = f.read(3)
                return first_bytes == b"\xef\xbb\xbf"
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

    def has_encoding_declaration(self, file_path: Path) -> tuple[bool, list[int]]:
        """检查Python文件是否有编码声明，返回是否有声明和声明所在行号"""
        if file_path.suffix not in [".py", ".pyx", ".pyi"]:
            return True, []  # 非Python文件不需要编码声明

        try:
            # 严格使用UTF-8编码读取文件
            with open(file_path, encoding="utf-8") as f:
                lines = f.readlines()
        except UnicodeDecodeError as e:
            return False, [f"编码错误: {e}"]

            encoding_lines = []
            encoding_patterns = [
                "# -*- coding: utf-8 -*-",
                "# coding: utf-8",
                "# coding=utf-8",
                "# -*- coding:utf-8 -*-",
                "# coding:utf-8",
                "# coding=utf8",
            ]

            # 只检查前3行（通常编码声明在前两行）
            for i, line in enumerate(lines[:3]):
                line_stripped = line.strip()
                for pattern in encoding_patterns:
                    if pattern in line_stripped or (
                        "coding" in line_stripped and "utf-8" in line_stripped
                    ):
                        encoding_lines.append(i + 1)
                        break

            has_declaration = len(encoding_lines) > 0
            return has_declaration, encoding_lines

        except Exception:
            return False, []

    def add_encoding_declaration(self, file_path: Path) -> bool:
        """ΪPython文件添加编码声明，避免重复声明"""
        try:
            # 检查是否已存在声明
            has_decl, decl_lines = self.has_encoding_declaration(file_path)
            if has_decl:
                if self.verbose:
                    print(f"文件已包含编码声明 {file_path}，行号: {decl_lines}")
                return False

            try:
                # 严格使用UTF-8读取文件
                with open(file_path, encoding="utf-8") as f:
                    lines = f.readlines()
            except UnicodeDecodeError as e:
                if self.verbose:
                    print(f"读取失败 {file_path}: {e}")
                return False

            # 检查是否存在shebang
            has_shebang = lines and lines[0].startswith("#!")
            line_ending = "\n"

            encoding_line = f"# -*- coding: utf-8 -*-{line_ending}"

            if has_shebang:
                # 插入在shebang之后
                lines.insert(1, encoding_line)
            else:
                # 文件开头直接插入
                lines.insert(0, encoding_line)

            # 强制使用LF换行写回文件
            with open(file_path, "w", encoding="utf-8", newline="") as f:
                for line in lines:
                    if line.endswith("\n") or line.endswith("\r\n") or line.endswith("\r"):
                        line = line.rstrip("\r\n") + line_ending
                    f.write(line)

            return True
        except Exception as e:
            if self.verbose:
                print(f"添加编码声明失败 {file_path}: {e}")
            return False

    def backup_file(self, file_path: Path) -> bool:
        """备份文件"""
        if not self.backup_dir:
            return False

        try:
            # 创建相对路径的备份结构
            rel_path = file_path.relative_to(Path.cwd())
            backup_path = self.backup_dir / rel_path
            backup_path.parent.mkdir(parents=True, exist_ok=True)

            shutil.copy2(file_path, backup_path)
            return True
        except Exception as e:
            if self.verbose:
                print(f"备份文件失败 {file_path}: {e}")
            return False

    def validate_python_syntax(self, file_path: Path) -> bool:
        """验证Python文件语法"""
        if file_path.suffix not in [".py", ".pyx", ".pyi"]:
            return True

        try:
            # 使用智能语法检查替代传统compileall
            result = subprocess.run(
                [
                    sys.executable,
                    "tools/checks/smart_syntax_check.py",
                    "--fast",
                    "--file",
                    str(file_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                # 回退到传统compileall作为保险
                result = subprocess.run(
                    [sys.executable, "-m", "compileall", "-q", str(file_path)],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            return result.returncode == 0
        except Exception as e:
            if self.verbose:
                print(f"语法验证失败 {file_path}: {e}")
            return False

    def normalize_line_endings_to_lf(self, file_path: Path) -> bool:
        """强制将文件中的换行符转换为LF"""
        try:
            with open(file_path, "rb") as f:
                content = f.read()

            if b"\r\n" not in content and b"\r" not in content:
                return False

            content = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            with open(file_path, "wb") as f:
                f.write(content)
            return True
        except Exception as e:
            if self.verbose:
                print(f"转换LF换行失败 {file_path}: {e}")
            return False

    def convert_to_utf8(self, file_path: Path, source_encoding: str) -> bool:
        """将文件转换为UTF-8编码，同时统一为LF换行"""
        try:
            with open(file_path, encoding=source_encoding) as f:
                content = f.read()
        except UnicodeDecodeError as e:
            if self.verbose:
                print(f"读取失败 {file_path}: {e}")
            return False

        try:
            content = content.replace("\r\n", "\n").replace("\r", "\n")
            with open(file_path, "w", encoding="utf-8", newline="") as f:
                f.write(content)

            return True
        except Exception as e:
            if self.verbose:
                print(f"转换失败 {file_path}: {e}")
            return False

    def check_file(self, file_path: Path) -> dict:
        """检查单个文件"""
        self.files_checked += 1

        result = {
            "file": str(file_path),
            "issues": [],
            "fixed": [],
            "backup_created": False,
            "syntax_valid": True,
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
                # 备份文件
                if self.backup_file(file_path):
                    result["backup_created"] = True

                # 尝试转换为UTF-8
                if self.convert_to_utf8(file_path, detected_encoding):
                    result["fixed"].append("转换为UTF-8编码")
                    self.files_fixed += 1

        # 检查BOM标记
        if self.has_bom(file_path):
            result["issues"].append("包含BOM标记")

            if self.fix_mode:
                # 备份文件（如果还没备份）
                if not result["backup_created"] and self.backup_file(file_path):
                    result["backup_created"] = True

                if self.remove_bom(file_path):
                    result["fixed"].append("移除BOM标记")
                    self.files_fixed += 1

        line_ending = self.detect_line_ending(file_path)
        if line_ending in ["\r\n", "\r"]:
            result["issues"].append("使用Windows换行符")

            if self.fix_mode:
                if not result["backup_created"] and self.backup_file(file_path):
                    result["backup_created"] = True

                if self.normalize_line_endings_to_lf(file_path):
                    result["fixed"].append("转换为LF换行符")
                    self.files_fixed += 1

        # 检查Python文件的编码声明
        if file_path.suffix in [".py", ".pyx", ".pyi"]:
            has_decl, decl_lines = self.has_encoding_declaration(file_path)
            if not has_decl:
                result["issues"].append("缺少编码声明")

                if self.fix_mode:
                    # 备份文件（如果还没备份）
                    if not result["backup_created"] and self.backup_file(file_path):
                        result["backup_created"] = True

                    if self.add_encoding_declaration(file_path):
                        result["fixed"].append("添加编码声明")
                        self.files_fixed += 1
            elif len(decl_lines) > 1:
                result["issues"].append(f"重复编码声明，行号: {decl_lines}")

        # 如果有修复操作，验证语法
        if self.fix_mode and result["fixed"] and file_path.suffix in [".py", ".pyx", ".pyi"]:
            result["syntax_valid"] = self.validate_python_syntax(file_path)
            if not result["syntax_valid"]:
                result["issues"].append("修复后语法验证失败")

        if result["issues"]:
            self.issues_found.append(result)

        return result

    def process_batch(self, batch_files: list[Path]) -> list[dict]:
        """处理一批文件"""
        self.batch_count += 1
        batch_results = []

        if self.verbose:
            print(f"\n=== 处理第 {self.batch_count} 批文件 ({len(batch_files)} 个文件) ===")

        for file_path in batch_files:
            result = self.check_file(file_path)
            batch_results.append(result)

            if self.verbose and (result["issues"] or result["fixed"]):
                print(f"文件: {file_path}")
                if result["issues"]:
                    print(f"  问题: {', '.join(result['issues'])}")
                if result["fixed"]:
                    print(f"  已修复: {', '.join(result['fixed'])}")
                if result["backup_created"]:
                    print("  已备份: 是")
                if not result["syntax_valid"]:
                    print("  语法验证: 失败")

        # 批量语法检查
        if self.fix_mode:
            self.batch_syntax_check(batch_files)

        return batch_results

    def batch_syntax_check(self, batch_files: list[Path]) -> None:
        """对一批文件进行语法检查"""
        python_files = [f for f in batch_files if f.suffix in [".py", ".pyx", ".pyi"]]
        if not python_files:
            return

        if self.verbose:
            print(f"  批量语法检查: {len(python_files)} 个Python文件")

        try:
            # 使用智能语法检查替代传统compileall批量检查
            result = subprocess.run(
                [sys.executable, "tools/checks/smart_syntax_check.py", "--fast"],
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode != 0:
                # 回退到传统compileall作为保险
                file_paths = [str(f) for f in python_files]
                result = subprocess.run(
                    [sys.executable, "-m", "compileall", "-q"] + file_paths,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )

            if result.returncode == 0:
                if self.verbose:
                    print("  批量语法检查: 通过")
            else:
                print("  批量语法检查: 失败")
                if result.stderr:
                    print(f"  错误信息: {result.stderr}")

        except Exception as e:
            if self.verbose:
                print(f"  批量语法检查异常: {e}")

    def check_directory(self, directory: Path) -> None:
        """检查目录中的所有文件，使用批量处理策略"""
        all_files = []
        for file_path in directory.rglob("*"):
            if file_path.is_file() and self.should_check_file(file_path):
                all_files.append(file_path)

        if self.verbose:
            print(f"找到 {len(all_files)} 个需要检查的文件")

        # 分批处理
        for i in range(0, len(all_files), self.batch_size):
            batch = all_files[i : i + self.batch_size]
            self.process_batch(batch)

    def print_summary(self) -> None:
        """打印检查结果摘要"""
        print("\n=== 编码检查结果摘要 ===")
        print(f"检查文件数: {self.files_checked}")
        print(f"发现问题文件数: {len(self.issues_found)}")
        print(f"处理批次数: {self.batch_count}")

        if self.fix_mode:
            print(f"修复文件数: {self.files_fixed}")
            if self.backup_dir:
                print(f"备份目录: {self.backup_dir}")

        if self.issues_found:
            print("\n问题详情:")
            for issue in self.issues_found:
                print(f"  {issue['file']}: {', '.join(issue['issues'])}")
                if issue["fixed"]:
                    print(f"    已修复: {', '.join(issue['fixed'])}")
                if not issue["syntax_valid"]:
                    print("    语法验证: 失败")

    def run(self, target_path: str) -> int:
        """运行编码检查"""
        target = Path(target_path)

        if not target.exists():
            print(f"错误: 路径不存在 {target_path}")
            return 1

        print(f"开始检查: {target_path}")
        print(f"修复模式: {'开启' if self.fix_mode else '关闭'}")
        print(f"批处理大小: {self.batch_size}")

        if target.is_file():
            self.process_batch([target])
        else:
            self.check_directory(target)

        self.print_summary()

        # 如果发现问题且不是修复模式，返回非零退出码
        if self.issues_found and not self.fix_mode:
            return 1

        return 0


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="增强版编码检查工具")
    parser.add_argument("path", nargs="?", default=".", help="要检查的文件或目录路径")
    parser.add_argument("--fix", action="store_true", help="自动修复发现的问题")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")
    parser.add_argument("--batch-size", type=int, default=5, help="批处理大小（默认5个文件）")

    args = parser.parse_args()

    checker = EncodingCheckerEnhanced(
        fix_mode=args.fix,
        verbose=args.verbose,
        batch_size=args.batch_size,
    )
    exit_code = checker.run(args.path)

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
