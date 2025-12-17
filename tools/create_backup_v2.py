#!/usr/bin/env python3
"""改进版项目备份工具

支持三种备份模式:
- code: 仅代码和配置 (以 Git 跟踪文件为准)
- data: 代码 + 核心数据文件
- full: 完整系统备份 (代码 + 数据 + 模型 + MongoDB)

Usage:
    python create_backup_v2.py --mode code    # 代码备份
    python create_backup_v2.py --mode data    # 数据备份
    python create_backup_v2.py --mode full    # 完整备份
"""

from __future__ import annotations

import argparse
import datetime
import fnmatch
import json
import os
import subprocess
import zipfile
from pathlib import Path


class ProjectBackupV2:
    """改进版项目备份工具"""

    def __init__(self, project_root: str, mode: str = "code"):
        """初始化备份工具

        Args:
            project_root: 项目根目录
            mode: 备份模式 (code/data/full)
        """
        self.project_root = Path(project_root).resolve()
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)
        self.mode = mode

        # 基础排除规则 (所有模式共用)
        self.excluded_dir_names: set[str] = {
            ".git", ".svn", ".hg",
            ".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__",
            "venv", "env", "ENV", ".vscode", ".idea",
            "build", "dist", ".eggs",
            "_audit_out",
        }

        self.excluded_relative_dirs: set[Path] = {
            Path("logs"),
            Path("backups"),
            Path("backup"),
            Path("reports"),
        }

        # 基础排除文件 (所有模式共用)
        self.excluded_files: set[str] = {
            "*.log", "*.bak", "*.tmp",
            "*.pyc", "*.pyo", "*.pyd",
        }

        # 根据模式调整排除规则
        self._configure_by_mode()

        # 重要配置文件 (始终保留)
        self.important_config_files: set[str] = {
            "config/*.json",
            "pyproject.toml", "requirements.txt", "setup.cfg",
            ".env.example", ".editorconfig", ".coveragerc",
            "mypy.ini", "pytest.ini",
            "Dockerfile", "docker-compose.yml",
        }

    def _configure_by_mode(self):
        """根据备份模式配置排除规则"""
        if self.mode == "code":
            # 代码模式: 严格按 Git 跟踪文件清单备份（见 get_files_to_backup），不使用排除规则。
            return

        elif self.mode == "data":
            # 数据模式: 保留核心数据，排除缓存和模型
            self.excluded_dir_names.update({
                "test_models", "data_cache",
            })
            self.excluded_relative_dirs.update({
                Path("docker_data/data/trad_data/unified/cache"),
            })
            # 不排除 *.csv, *.db - 保留核心数据

        elif self.mode == "full":
            # 完整模式: 仅排除缓存
            self.excluded_relative_dirs.update({
                Path("docker_data/data/trad_data/unified/cache"),
            })
            # 保留数据和模型

    def is_excluded_dir(self, dir_path: Path) -> bool:
        """判断目录是否排除"""
        if dir_path == self.project_root:
            return False

        try:
            relative_path = dir_path.relative_to(self.project_root)
        except ValueError:
            return True

        if relative_path in self.excluded_relative_dirs:
            return True

        if any(part in self.excluded_dir_names for part in relative_path.parts):
            return True

        return False

    def is_excluded_file(self, file_path: Path) -> bool:
        """判断文件是否排除"""
        relative_path = file_path.relative_to(self.project_root)

        # 重要配置文件始终保留
        for pattern in self.important_config_files:
            if fnmatch.fnmatch(str(relative_path), pattern):
                return False

        # 检查是否匹配排除模式
        filename = file_path.name
        for pattern in self.excluded_files:
            if fnmatch.fnmatch(filename, pattern):
                return True

        return False

    def _get_git_tracked_files(self) -> list[Path]:
        """获取 Git 跟踪文件列表（作为 code 模式的 SSOT）。"""
        try:
            result = subprocess.run(
                ["git", "ls-files", "-z"],
                cwd=self.project_root,
                capture_output=True,
                check=True,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("code 模式需要在 Git 仓库中运行且可执行 `git ls-files`") from exc

        raw = result.stdout or b""
        rel_paths = [p for p in raw.split(b"\x00") if p]

        files: list[Path] = []
        missing: list[str] = []
        for rel_b in rel_paths:
            rel = rel_b.decode("utf-8", errors="surrogateescape")
            file_path = self.project_root / rel
            if not file_path.exists():
                missing.append(rel)
                continue
            files.append(file_path)

        if missing:
            preview = ", ".join(missing[:10])
            raise RuntimeError(
                "Git 跟踪文件在工作区缺失，无法创建一致的 code 备份: "
                f"missing={len(missing)} ({preview})"
            )

        files.sort(key=lambda p: str(p.relative_to(self.project_root)))
        return files

    def get_files_to_backup(self) -> list[Path]:
        """获取需要备份的文件列表"""
        if self.mode == "code":
            return self._get_git_tracked_files()

        files_to_backup: list[Path] = []

        for root, dirs, files in os.walk(self.project_root):
            root_path = Path(root)

            if self.is_excluded_dir(root_path):
                dirs[:] = []
                continue

            dirs[:] = [d for d in dirs if not self.is_excluded_dir(root_path / d)]

            for filename in files:
                file_path = root_path / filename
                if not self.is_excluded_file(file_path):
                    files_to_backup.append(file_path)

        files_to_backup.sort(key=lambda p: str(p.relative_to(self.project_root)))
        return files_to_backup

    def backup_mongodb(self) -> Path | None:
        """备份MongoDB数据

        Returns:
            备份目录路径，失败返回None
        """
        if self.mode not in ("data", "full"):
            return None

        print("正在备份MongoDB...")
        dump_dir = self.backup_dir / "mongodb_dump"

        try:
            # 使用docker exec执行mongodump
            result = subprocess.run(
                [
                    "docker", "exec", "trad_mongodb",
                    "mongodump", "--out", "/dump"
                ],
                capture_output=True,
                text=True,
                timeout=300,  # 5分钟超时
            )

            if result.returncode == 0:
                # 从容器复制dump到本地
                subprocess.run(
                    [
                        "docker", "cp",
                        "trad_mongodb:/dump",
                        str(dump_dir)
                    ],
                    check=True
                )
                print(f"✅ MongoDB备份成功: {dump_dir}")
                return dump_dir
            else:
                print(f"⚠️ MongoDB备份失败: {result.stderr}")
                return None

        except subprocess.TimeoutExpired:
            print("⚠️ MongoDB备份超时")
            return None
        except Exception as e:
            print(f"⚠️ MongoDB备份异常: {e}")
            return None

    def create_backup_manifest(self, files: list[Path]) -> dict:
        """创建备份清单

        Args:
            files: 备份的文件列表

        Returns:
            备份清单字典
        """
        manifest = {
            "backup_date": datetime.datetime.now().isoformat(),
            "backup_mode": self.mode,
            "project_root": str(self.project_root),
            "total_files": len(files),
            "total_size_mb": sum(f.stat().st_size for f in files) / 1024 / 1024,
            "files_by_type": {},
        }

        # 统计各类型文件
        by_ext: dict[str, int] = {}
        for file_path in files:
            ext = file_path.suffix.lower() or "<no-ext>"
            by_ext[ext] = by_ext.get(ext, 0) + 1

        manifest["files_by_type"] = by_ext
        return manifest

    def create_backup(self) -> str:
        """创建备份包

        Returns:
            备份文件路径
        """
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_{self.mode}_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        print(f"开始创建备份: {backup_filename}")
        print(f"备份模式: {self.mode}")
        print("-" * 60)

        # 1. 备份MongoDB (如果需要)
        mongodb_dump = None
        if self.mode in ("data", "full"):
            mongodb_dump = self.backup_mongodb()

        # 2. 获取文件列表
        files_to_backup = self.get_files_to_backup()
        if not files_to_backup:
            print("❌ 没有文件需要备份")
            return ""

        # 3. 创建备份清单
        manifest = self.create_backup_manifest(files_to_backup)

        # 4. 创建ZIP包
        print(f"正在打包 {len(files_to_backup)} 个文件...")
        try:
            with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as archive:
                # 添加文件
                for file_path in files_to_backup:
                    archive.write(
                        file_path,
                        file_path.relative_to(self.project_root)
                    )

                # 添加MongoDB dump (如果有)
                if mongodb_dump and mongodb_dump.exists():
                    for mongo_file in mongodb_dump.rglob("*"):
                        if mongo_file.is_file():
                            archive.write(
                                mongo_file,
                                Path("mongodb_dump") / mongo_file.relative_to(mongodb_dump)
                            )

                # 添加备份清单
                archive.writestr("BACKUP_MANIFEST.json", json.dumps(manifest, indent=2))

            size_mb = backup_path.stat().st_size / 1024 / 1024
            print("-" * 60)
            print("✅ 备份完成!")
            print(f"   文件: {backup_path}")
            print(f"   大小: {size_mb:.2f} MB")
            print(f"   模式: {self.mode}")
            print(f"   文件数: {len(files_to_backup)}")

            # 打印恢复提示
            self._print_restore_instructions(backup_path)

            return str(backup_path)

        except Exception as exc:
            print(f"❌ 备份失败: {exc}")
            return ""

    def _print_restore_instructions(self, backup_path: Path):
        """打印恢复说明"""
        print("\n" + "=" * 60)
        print("恢复说明:")
        print("=" * 60)

        if self.mode == "code":
            print(f"""
1. 解压备份包:
   unzip {backup_path.name} -d /new/location

2. 安装依赖:
   pip install -r requirements.txt

3. 配置环境变量:
   cp .env.example .env
   # 手动编辑 .env 填充敏感信息

4. 启动系统:
   docker-compose up -d

⚠️ 注意: 需要重新下载数据和训练模型
""")

        elif self.mode == "data":
            print(f"""
1. 解压备份包:
   unzip {backup_path.name} -d /new/location

2. 安装依赖:
   pip install -r requirements.txt

3. 配置环境变量:
   cp .env.example .env
   # 手动编辑 .env 填充敏感信息

4. 恢复MongoDB:
   docker-compose up -d
   docker cp mongodb_dump trad_mongodb:/dump
   docker exec trad_mongodb mongorestore /dump

5. 启动系统:
   python app.py

⚠️ 注意: 需要重新训练AI模型
""")

        elif self.mode == "full":
            print(f"""
1. 解压备份包:
   unzip {backup_path.name} -d /new/location

2. 安装依赖:
   pip install -r requirements.txt

3. 配置环境变量:
   cp .env.example .env
   # 手动编辑 .env 填充敏感信息

4. 恢复MongoDB:
   docker-compose up -d
   docker cp mongodb_dump trad_mongodb:/dump
   docker exec trad_mongodb mongorestore /dump

5. 启动系统:
   python app.py

✅ 完整恢复 - 系统应立即可用
""")


def main():
    """CLI入口"""
    parser = argparse.ArgumentParser(description="改进版项目备份工具")
    parser.add_argument(
        "--mode",
        choices=["code", "data", "full"],
        default="code",
        help="备份模式: code(仅代码) | data(代码+数据) | full(完整系统)"
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="自动模式，不询问确认"
    )

    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    print("=" * 60)
    print("改进版项目备份工具 V2.0")
    print("=" * 60)
    print(f"项目根目录: {project_root}")
    print(f"备份位置: {project_root / 'backups'}")
    print(f"备份模式: {args.mode}")
    print()

    backup_tool = ProjectBackupV2(str(project_root), mode=args.mode)

    if not args.auto:
        answer = input(f"确认创建 {args.mode} 模式备份? [y/N]: ").strip().lower()
        if answer != "y":
            print("备份已取消")
            return

    backup_tool.create_backup()


if __name__ == "__main__":
    main()
