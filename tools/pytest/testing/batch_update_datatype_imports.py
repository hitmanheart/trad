#!/usr/bin/env python3
"""批量更新DataType导入路径脚本

将所有文件中的DataType导入路径统一更新为 share.types.data_types
"""

import re
from pathlib import Path
from typing import Any


class DataTypeImportUpdater:
    """DataType导入路径更新器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.old_patterns = [
            r"from trad_data\.data_type_definitions import DataType",
            r"from zinfra\.config\.data_type_config_manager import DataType",
        ]
        self.new_import = "from share.types import DataType"
        self.updated_files: list[str] = []
        self.errors: list[dict[str, str]] = []

    def should_skip_file(self, file_path: Path) -> bool:
        """判断是否应该跳过文件"""
        skip_dirs = {
            ".git",
            "__pycache__",
            ".pytest_cache",
            "node_modules",
            "venv",
            ".venv",
            "env",
            ".env",
            "build",
            "dist",
            ".benchmarks",
            "data_cache",
            "runtime_data",
            "backup",
        }

        # 跳过特定目录
        for part in file_path.parts:
            if part in skip_dirs:
                return True

        # 跳过脚本自身
        if file_path.name in ["batch_update_datatype_imports.py", "datatype_migration_test.py"]:
            return True

        return False

    def update_file_imports(self, file_path: Path) -> bool:
        """更新单个文件的导入"""
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            # original_content = content  # 注释掉未使用的变量
            updated = False

            # 替换所有旧的导入模式
            for pattern in self.old_patterns:
                if re.search(pattern, content):
                    content = re.sub(pattern, self.new_import, content)
                    updated = True

            # 如果有更新，写回文件
            if updated:
                with open(file_path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(content)
                self.updated_files.append(str(file_path))
                print(f"[ok] 已更新: {file_path}")
                return True

            return False

        except (OSError, UnicodeError, re.error) as e:
            self.errors.append({"file": str(file_path), "error": str(e)})
            print(f"[fail] 更新失败: {file_path} - {e}")
            return False

    def batch_update(self) -> dict[str, Any]:
        """批量更新所有文件"""
        print("=== 开始批量更新DataType导入路径 ===")

        total_files = 0
        updated_count = 0

        # 遍历所有Python文件
        for py_file in self.project_root.rglob("*.py"):
            if self.should_skip_file(py_file):
                continue

            total_files += 1

            # 检查文件是否包含需要更新的导入
            try:
                with open(py_file, encoding="utf-8") as f:
                    content = f.read()

                needs_update = any(re.search(pattern, content) for pattern in self.old_patterns)

                if needs_update:
                    if self.update_file_imports(py_file):
                        updated_count += 1

            except (OSError, UnicodeError, re.error) as e:
                self.errors.append({"file": str(py_file), "error": f"读取文件失败: {e}"})

        result = {
            "total_files_checked": total_files,
            "updated_files_count": updated_count,
            "updated_files": self.updated_files,
            "errors": self.errors,
        }

        print("\n=== 更新完成 ===")
        print(f"检查文件数: {total_files}")
        print(f"更新文件数: {updated_count}")
        print(f"错误数: {len(self.errors)}")

        if self.errors:
            print("\n错误详情:")
            for error in self.errors:
                print(f"  - {error['file']}: {error['error']}")

        return result

    def verify_updates(self) -> dict[str, Any]:
        """验证更新结果"""
        print("\n=== 验证更新结果 ===")

        remaining_old_imports = 0
        new_imports = 0
        verification_errors: list[dict[str, str]] = []

        for py_file in self.project_root.rglob("*.py"):
            if self.should_skip_file(py_file):
                continue

            try:
                with open(py_file, encoding="utf-8") as f:
                    content = f.read()

                # 检查是否还有旧的导入
                for pattern in self.old_patterns:
                    if re.search(pattern, content):
                        remaining_old_imports += 1
                        print(f"[warn]️  仍有旧导入: {py_file}")
                        break

                # 检查新导入
                if self.new_import in content:
                    new_imports += 1

            except (OSError, UnicodeError, re.error) as e:
                verification_errors.append({"file": str(py_file), "error": str(e)})

        result = {
            "remaining_old_imports": remaining_old_imports,
            "new_imports": new_imports,
            "verification_errors": verification_errors,
        }

        print(f"剩余旧导入: {remaining_old_imports}")
        print(f"新导入数量: {new_imports}")
        print(f"验证错误: {len(verification_errors)}")

        if remaining_old_imports == 0:
            print("[ok] 所有旧导入已成功更新")
        else:
            print("[fail] 仍有旧导入需要处理")

        return result


def main() -> None:
    """主函数"""
    import sys

    if len(sys.argv) < 2:
        print("用法: python batch_update_datatype_imports.py <command> [project_root]")
        print("命令:")
        print("  update  - 批量更新导入路径")
        print("  verify  - 验证更新结果")
        sys.exit(1)

    command = sys.argv[1]
    project_root = sys.argv[2] if len(sys.argv) > 2 else "."

    updater = DataTypeImportUpdater(project_root)

    if command == "update":
        result = updater.batch_update()

        # 保存结果
        import json

        with open("datatype_import_update_result.json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print("\n结果已保存到 datatype_import_update_result.json")

    elif command == "verify":
        result = updater.verify_updates()

        # 保存验证结果
        import json

        with open("datatype_import_verification.json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print("\n验证结果已保存到 datatype_import_verification.json")

    else:
        print(f"未知命令: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
