#!/usr/bin/env python3
"""防止备份文件生成的配置脚本

该脚本用于配置项目环境，防止自动生成备份文件。
包括设置环境变量、配置编辑器、检查现有备份文件等功能。
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class BackupPreventionManager:
    """备份文件防止管理器"""

    def __init__(self, project_root: Path = None):
        self.project_root = project_root or Path.cwd()
        self.env_file = self.project_root / ".env"
        self.env_example_file = self.project_root / ".env.example"

    def set_environment_variables(self) -> bool:
        """设置防止备份的环境变量"""
        try:
            # 设置当前会话的环境变量
            os.environ["DISABLE_AUTO_BACKUP"] = "true"
            os.environ["EDITOR_BACKUP_DISABLED"] = "true"
            os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

            logger.info("✅ 环境变量设置成功")
            return True
        except Exception as e:
            logger.error(f"❌ 设置环境变量失败: {e}")
            return False

    def update_env_file(self) -> bool:
        """更新.env文件"""
        try:
            env_vars = {
                "DISABLE_AUTO_BACKUP": "true",
                "EDITOR_BACKUP_DISABLED": "true",
                "PYTHONDONTWRITEBYTECODE": "1",
            }

            # 读取现有.env文件
            existing_vars = {}
            if self.env_file.exists():
                with open(self.env_file, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            key, value = line.split("=", 1)
                            existing_vars[key.strip()] = value.strip()

            # 合并变量
            existing_vars.update(env_vars)

            # 写入.env文件
            with open(self.env_file, "w", encoding="utf-8") as f:
                f.write("# 项目环境变量配置\n")
                f.write("# 防止备份文件生成\n")
                for key, value in existing_vars.items():
                    f.write(f"{key}={value}\n")

            logger.info(f"✅ 更新.env文件成功: {self.env_file}")
            return True
        except Exception as e:
            logger.error(f"❌ 更新.env文件失败: {e}")
            return False

    def check_editor_configs(self) -> dict[str, Any]:
        """检查编辑器配置文件"""
        configs = {}

        # 检查.editorconfig
        editorconfig_file = self.project_root / ".editorconfig"
        if editorconfig_file.exists():
            try:
                with open(editorconfig_file, encoding="utf-8") as f:
                    content = f.read()
                    configs[".editorconfig"] = {
                        "exists": True,
                        "has_backup_disable": "backup = false" in content,
                        "has_swap_disable": "swap = false" in content,
                    }
            except Exception as e:
                configs[".editorconfig"] = {"exists": True, "error": str(e)}
        else:
            configs[".editorconfig"] = {"exists": False}

        # 检查VSCode配置
        vscode_settings = self.project_root / ".vscode" / "settings.json"
        if vscode_settings.exists():
            try:
                with open(vscode_settings, encoding="utf-8") as f:
                    settings = json.load(f)
                    configs[".vscode/settings.json"] = {
                        "exists": True,
                        "backup_disabled": settings.get("files.hotExit", "") == "off",
                    }
            except Exception as e:
                configs[".vscode/settings.json"] = {"exists": True, "error": str(e)}
        else:
            configs[".vscode/settings.json"] = {"exists": False}

        return configs

    def scan_backup_files(self) -> list[Path]:
        """扫描现有的备份文件"""
        backup_patterns = [
            "*.bak",
            "*.backup",
            "*.bak[0-9]",
            "*.bak[0-9][0-9]",
            "*.final_bak",
            "*~",
        ]
        backup_files = []

        for pattern in backup_patterns:
            backup_files.extend(self.project_root.rglob(pattern))

        return backup_files

    def generate_report(self) -> dict[str, Any]:
        """生成防备份配置报告"""
        report = {
            "timestamp": str(Path.cwd()),
            "project_root": str(self.project_root),
            "environment_variables": {
                "DISABLE_AUTO_BACKUP": os.getenv("DISABLE_AUTO_BACKUP"),
                "EDITOR_BACKUP_DISABLED": os.getenv("EDITOR_BACKUP_DISABLED"),
                "PYTHONDONTWRITEBYTECODE": os.getenv("PYTHONDONTWRITEBYTECODE"),
            },
            "editor_configs": self.check_editor_configs(),
            "backup_files_found": len(self.scan_backup_files()),
            "env_file_exists": self.env_file.exists(),
        }

        return report

    def run_full_setup(self) -> bool:
        """运行完整的防备份设置"""
        logger.info("🚀 开始配置防备份文件生成...")

        success = True

        # 1. 设置环境变量
        if not self.set_environment_variables():
            success = False

        # 2. 更新.env文件
        if not self.update_env_file():
            success = False

        # 3. 生成报告
        report = self.generate_report()
        logger.info("📊 配置报告:")
        for key, value in report.items():
            logger.info(f"  {key}: {value}")

        # 4. 检查备份文件
        backup_files = self.scan_backup_files()
        if backup_files:
            logger.warning(f"⚠️  发现 {len(backup_files)} 个备份文件，建议清理")
            for file in backup_files[:5]:  # 只显示前5个
                logger.warning(f"    {file}")
            if len(backup_files) > 5:
                logger.warning(f"    ... 还有 {len(backup_files) - 5} 个文件")

        if success:
            logger.info("✅ 防备份配置完成")
        else:
            logger.error("❌ 部分配置失败")

        return success


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="防止备份文件生成的配置脚本")
    parser.add_argument("--project-root", type=Path, help="项目根目录")
    parser.add_argument("--check-only", action="store_true", help="仅检查当前状态")
    parser.add_argument("--report", action="store_true", help="生成详细报告")

    args = parser.parse_args()

    manager = BackupPreventionManager(args.project_root)

    if args.check_only or args.report:
        report = manager.generate_report()
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        success = manager.run_full_setup()
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
