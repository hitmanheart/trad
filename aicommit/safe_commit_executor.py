#!/usr/bin/env python3
"""Safe Commit Executor
Integrate safe_commit.ps1 functionality, provide Python interface for safe commit execution
"""

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any


class SafeCommitExecutor:
    """Safe Commit Executor"""

    def __init__(self, project_root: str | None = None):
        """Initialize executor"""
        self.logger = logging.getLogger(__name__)
        self.project_root = Path(project_root) if project_root else Path.cwd()
        self.safe_commit_script = self.project_root / "safe_commit.ps1"
        self.check_encoding_script = self.project_root / "scripts" / "check_encoding_clean.py"

    def check_prerequisites(self) -> dict[str, Any]:
        """Check execution prerequisites"""
        result: dict[str, Any] = {
            "success": True,
            "errors": [],
            "warnings": [],
            "git_config": {},
            "staged_files": [],
        }

        try:
            # Check Git configuration
            git_config = self._check_git_config()
            result["git_config"] = git_config

            # Check staging area
            staged_files = self._get_staged_files()
            result["staged_files"] = staged_files

            if not staged_files:
                result["errors"].append("Staging area is empty, no files to commit")
                result["success"] = False
                return result

            # Check encoding
            encoding_issues = self._check_file_encoding(staged_files)
            if encoding_issues:
                result["errors"].extend(encoding_issues)
                result["success"] = False

            # Check script file existence
            if not self.safe_commit_script.exists():
                result["warnings"].append(
                    f"safe_commit.ps1 script not found: {self.safe_commit_script}"
                )

            if not self.check_encoding_script.exists():
                result["warnings"].append(
                    f"check_encoding_clean.py script not found: {self.check_encoding_script}",
                )

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["errors"].append(f"Prerequisite check failed: {e}")
            result["success"] = False

        return result

    def _check_git_config(self) -> dict[str, str]:
        """Check Git configuration"""
        config_keys = [
            "core.autocrlf",
            "core.safecrlf",
            "core.quotepath",
            "i18n.commitencoding",
            "i18n.logoutputencoding",
        ]

        config = {}
        for key in config_keys:
            try:
                result = subprocess.run(
                    ["git", "config", key],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                config[key] = result.stdout.strip() if result.returncode == 0 else "Not set"
            except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
                config[key] = f"Check failed: {e}"

        return config

    def _get_staged_files(self) -> list[str]:
        """Get staged files list"""
        try:
            result = subprocess.run(
                ["git", "diff", "--cached", "--name-only"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            if result.returncode == 0:
                return [f.strip() for f in result.stdout.split("\n") if f.strip()]
            return []

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            self.logger.error("Failed to get staged files: %s", e)
            return []

    def _check_file_encoding(self, files: list[str]) -> list[str]:
        """Check file encoding"""
        issues: list[str] = []

        # Only check Python files
        python_files = [f for f in files if f.endswith(".py")]

        if not python_files:
            return issues

        if not self.check_encoding_script.exists():
            issues.append("Encoding check script not found, skipping encoding check")
            return issues

        for file_path in python_files:
            try:
                result = subprocess.run(
                    [sys.executable, str(self.check_encoding_script), file_path],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=str(self.project_root),
                )

                if result.returncode != 0:
                    issues.append(
                        f"File encoding check failed: {file_path} - {result.stderr.strip()}"
                    )

            except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
                issues.append(f"Error checking file encoding: {file_path} - {e}")

        return issues

    def setup_git_config(self) -> bool:
        """Set safe Git configuration"""
        try:
            configs = [
                ("core.autocrlf", "false"),
                ("core.safecrlf", "false"),
                ("core.quotepath", "false"),
                ("i18n.commitencoding", "utf-8"),
                ("i18n.logoutputencoding", "utf-8"),
            ]

            for key, value in configs:
                result = subprocess.run(
                    ["git", "config", key, value],
                    check=False,
                    capture_output=True,
                    text=True,
                )

                if result.returncode != 0:
                    self.logger.error("Failed to set Git config: %s=%s", key, value)
                    return False

            self.logger.info("Git configuration setup completed")
            return True

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            self.logger.error("Failed to set Git configuration: %s", e)
            return False

    def execute_commit(self, message: str, force: bool = False) -> dict[str, Any]:
        """Execute safe commit"""
        result: dict[str, Any] = {
            "success": False,
            "message": "",
            "commit_hash": "",
            "errors": [],
            "warnings": [],
        }

        try:
            # Check prerequisites
            if not force:
                prereq_check = self.check_prerequisites()
                if not prereq_check["success"]:
                    result["errors"] = prereq_check["errors"]
                    result["warnings"] = prereq_check["warnings"]
                    return result

                if prereq_check["warnings"]:
                    result["warnings"] = prereq_check["warnings"]

            # Set Git configuration
            if not self.setup_git_config():
                result["errors"].append("Failed to set Git configuration")
                return result

            # Execute commit
            commit_result = subprocess.run(
                ["git", "commit", "-m", message],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            if commit_result.returncode == 0:
                result["success"] = True
                result["message"] = "提交成功"

                # 获取提交哈希
                hash_result = subprocess.run(
                    ["git", "rev-parse", "HEAD"],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )

                if hash_result.returncode == 0:
                    result["commit_hash"] = hash_result.stdout.strip()

                self.logger.info("提交成功: %s", result["commit_hash"])

            else:
                result["errors"].append(f"Git提交失败: {commit_result.stderr.strip()}")

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["errors"].append(f"执行提交时出错: {e}")

        return result

    def execute_with_powershell(self, message: str) -> dict[str, Any]:
        """使用PowerShell脚本执行提交"""
        result: dict[str, Any] = {
            "success": False,
            "message": "",
            "errors": [],
            "warnings": [],
        }

        if not self.safe_commit_script.exists():
            result["errors"].append(f"safe_commit.ps1脚本不存在: {self.safe_commit_script}")
            return result

        try:
            # 执行PowerShell脚本
            ps_result = subprocess.run(
                [
                    "powershell",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(self.safe_commit_script),
                    message,
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=str(self.project_root),
            )

            if ps_result.returncode == 0:
                result["success"] = True
                result["message"] = "PowerShell脚本执行成功"
                self.logger.info("PowerShell安全提交脚本执行成功")
            else:
                result["errors"].append(f"PowerShell脚本执行失败: {ps_result.stderr.strip()}")

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["errors"].append(f"执行PowerShell脚本时出错: {e}")

        return result

    def execute_with_python_native(self, message: str) -> dict[str, Any]:
        """使用Python原生方法执行编码安全提交"""
        result: dict[str, Any] = {
            "success": False,
            "message": "",
            "errors": [],
            "warnings": [],
            "steps_completed": [],
        }

        try:
            # 步骤1：优化Git配置
            config_result = self._setup_git_encoding_config()
            if not config_result["success"]:
                result["errors"].extend(config_result["errors"])
                return result
            result["steps_completed"].append("Git配置优化")

            # 步骤2：检查暂存区
            staged_files = self._get_staged_files()
            if not staged_files:
                result["errors"].append("暂存区为空，没有文件可提交")
                return result
            result["steps_completed"].append("暂存区检查")

            # 步骤3：编码安全检查
            encoding_result = self._check_encoding_safety(staged_files)
            if not encoding_result["success"]:
                result["errors"].extend(encoding_result["errors"])
                result["warnings"].extend(encoding_result["warnings"])
                # 编码问题不阻断提交，但给出警告
            result["steps_completed"].append("编码安全检查")

            # 步骤4：暂存区内容验证
            content_result = self._validate_staged_content_native(staged_files)
            if not content_result["success"]:
                result["warnings"].extend(content_result["warnings"])
                # 内容验证问题给出警告，不阻断提交
            result["steps_completed"].append("暂存区内容验证")

            # 步骤5：执行安全提交
            commit_result = self._execute_git_commit_native(message)
            if commit_result["success"]:
                result["success"] = True
                result["message"] = f"提交成功: {message}"
                result["steps_completed"].append("Git提交执行")
                self.logger.info("Python原生安全提交成功: %s", message)
            else:
                result["errors"].extend(commit_result["errors"])

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["errors"].append(f"Python原生提交执行失败: {e}")
            self.logger.error("Python原生提交执行失败: %s", e)

        return result

    def _setup_git_encoding_config(self) -> dict[str, Any]:
        """设置Git编码配置"""
        result: dict[str, Any] = {"success": True, "errors": [], "configs_set": []}

        # Git编码配置项
        git_configs = {
            "core.autocrlf": "false",
            "core.safecrlf": "false",
            "core.quotepath": "false",
            "i18n.commitencoding": "utf-8",
            "i18n.logoutputencoding": "utf-8",
        }

        try:
            for config_key, config_value in git_configs.items():
                cmd_result = subprocess.run(
                    ["git", "config", config_key, config_value],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=str(self.project_root),
                )

                if cmd_result.returncode == 0:
                    result["configs_set"].append(f"{config_key}={config_value}")
                    self.logger.debug("Git配置设置成功: %s=%s", config_key, config_value)
                else:
                    error_msg = (
                        f"设置Git配置失败: {config_key}={config_value}, "
                        f"错误: {cmd_result.stderr.strip()}"
                    )
                    result["errors"].append(error_msg)
                    self.logger.warning(error_msg)

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["success"] = False
            result["errors"].append(f"设置Git配置时出错: {e}")

        return result

    def _check_encoding_safety(self, staged_files: list[str]) -> dict[str, Any]:
        """检查文件编码安全性"""
        result: dict[str, Any] = {
            "success": True,
            "errors": [],
            "warnings": [],
            "files_checked": 0,
            "encoding_issues": [],
        }

        # 只检查Python文件
        python_files = [f for f in staged_files if f.endswith(".py")]
        result["files_checked"] = len(python_files)

        for file_path in python_files:
            try:
                # 检查文件是否存在
                full_path = self.project_root / file_path
                if not full_path.exists():
                    continue

                # 尝试以UTF-8读取文件
                with open(full_path, encoding="utf-8") as f:
                    content = f.read()

                # 检查是否包含BOM
                if content.startswith("\ufeff"):
                    result["warnings"].append(f"文件包含BOM标记: {file_path}")

                # 检查是否包含可疑的编码字符
                if self._contains_encoding_issues(content):
                    result["encoding_issues"].append(file_path)
                    result["warnings"].append(f"文件可能存在编码问题: {file_path}")

            except UnicodeDecodeError:
                result["encoding_issues"].append(file_path)
                result["errors"].append(f"文件编码不是UTF-8: {file_path}")
            except OSError as e:
                result["warnings"].append(f"检查文件编码时出错: {file_path}, 错误: {e}")

        return result

    def _contains_encoding_issues(self, content: str) -> bool:
        """检查内容是否包含编码问题"""
        # 检查常见的编码问题模式
        problematic_patterns = [
            "锟斤拷",  # 经典乱码
            "鈥",  # 常见乱码字符
            "符",  # Unicode替换字符
            "烫烫烫",  # 内存未初始化标志
            "屯屯屯",  # 另一种内存标志
        ]

        return any(pattern in content for pattern in problematic_patterns)

    def _validate_staged_content_native(self, staged_files: list[str]) -> dict[str, Any]:
        """验证暂存区内容（Python原生实现）"""
        result: dict[str, Any] = {
            "success": True,
            "warnings": [],
            "non_ascii_files": [],
            "files_checked": len(staged_files),
        }

        for file_path in staged_files:
            try:
                # 获取暂存区的文件内容
                git_result = subprocess.run(
                    ["git", "show", f":{file_path}"],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=str(self.project_root),
                )

                if git_result.returncode != 0:
                    result["warnings"].append(f"无法读取暂存区文件: {file_path}")
                    continue

                # 检查是否包含非ASCII字符
                content = git_result.stdout
                if any(ord(char) > 127 for char in content):
                    result["non_ascii_files"].append(file_path)
                    if file_path.endswith(".py"):
                        result["warnings"].append(f"Python文件包含非ASCII字符: {file_path}")

            except UnicodeDecodeError:
                result["warnings"].append(f"暂存区文件编码问题: {file_path}")
            except (OSError, subprocess.SubprocessError) as e:
                result["warnings"].append(f"验证暂存区文件失败: {file_path}, 错误: {e}")

        return result

    def _execute_git_commit_native(self, message: str) -> dict[str, Any]:
        """执行Git提交（Python原生实现）"""
        result: dict[str, Any] = {"success": False, "errors": [], "commit_hash": ""}

        try:
            # 确保提交信息是UTF-8编码
            safe_message = message.encode("utf-8").decode("utf-8")

            # 执行git commit命令
            commit_result = subprocess.run(
                ["git", "commit", "-m", safe_message],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=str(self.project_root),
            )

            if commit_result.returncode == 0:
                result["success"] = True

                # 尝试获取提交哈希
                try:
                    hash_result = subprocess.run(
                        ["git", "rev-parse", "HEAD"],
                        check=False,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        cwd=str(self.project_root),
                    )
                    if hash_result.returncode == 0:
                        result["commit_hash"] = hash_result.stdout.strip()[:8]
                except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
                    pass  # 获取哈希失败不影响提交成功

                self.logger.info("Git提交成功: %s", safe_message)
            else:
                error_output = commit_result.stderr.strip()
                result["errors"].append(f"Git提交失败: {error_output}")
                self.logger.error("Git提交失败: %s", error_output)

        except (OSError, subprocess.SubprocessError, UnicodeError) as e:
            result["errors"].append(f"执行Git提交时出错: {e}")
            self.logger.error("执行Git提交时出错: %s", e)

        return result

    def validate_staged_content(self) -> dict[str, Any]:
        """验证暂存区内容"""
        result: dict[str, Any] = {
            "success": True,
            "files_checked": 0,
            "encoding_issues": [],
            "content_issues": [],
        }

        try:
            staged_files = self._get_staged_files()
            result["files_checked"] = len(staged_files)

            # 检查每个暂存文件的内容
            for file_path in staged_files:
                # 获取暂存区内容
                git_result = subprocess.run(
                    ["git", "show", f":{file_path}"],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )

                if git_result.returncode != 0:
                    result["content_issues"].append(f"无法读取暂存区文件: {file_path}")
                    continue

                # 检查是否包含中文乱码
                content = git_result.stdout
                if self._contains_garbled_chinese(content):
                    result["encoding_issues"].append(f"暂存区文件包含中文乱码: {file_path}")

            if result["encoding_issues"] or result["content_issues"]:
                result["success"] = False

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            result["success"] = False
            result["content_issues"].append(f"验证暂存区内容失败: {e}")

        return result

    def _contains_garbled_chinese(self, content: str) -> bool:
        """检查内容是否包含中文乱码字符"""
        # 更严格的乱码检测模式
        garbled_patterns = [
            "鈥",  # 典型的UTF-8乱码字符
            "烫烫烫",  # 微软编译器产生的乱码
            "屯屯屯",  # 微软编译器产生的乱码
            "锟斤拷",  # 经典UTF-8乱码
        ]

        # 检查明显的乱码模式
        for pattern in garbled_patterns:
            if pattern in content:
                return True

        # 检查异常字符组合（使用正则表达式）
        import re

        # 检查连续的异常字符组合
        if re.search(r"[^\x00-\x7F\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]{3,}", content):
            return True

        return False


def main() -> None:
    """测试函数"""
    logging.basicConfig(level=logging.INFO)

    executor = SafeCommitExecutor()

    # 检查前提条件
    prereq = executor.check_prerequisites()
    logging.getLogger(__name__).info(
        "前提条件检查:\n%s",
        json.dumps(prereq, indent=2, ensure_ascii=False),
    )

    # 验证暂存区内容
    validation = executor.validate_staged_content()
    logging.getLogger(__name__).info(
        "暂存区内容验证:\n%s",
        json.dumps(validation, indent=2, ensure_ascii=False),
    )


if __name__ == "__main__":
    main()
