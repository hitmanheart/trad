#!/usr/bin/env python3
"""改进版项目备份工具（仅 code 模式）
以 Git 跟踪文件为 SSOT，生成代码/配置备份包并附带清单。
Usage:
    python create_backup_v2.py --mode code --auto
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any


class ProjectBackupV2:
    """单一 code 模式备份工具"""

    def __init__(
        self,
        project_root: str,
        mode: str = "code",
        *,
        include_dotenv: bool = False,
    ):
        self.project_root = Path(project_root).resolve()
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)
        self.mode = "code"  # 仅保留 code 模式
        # Optional: include untracked .env for local restore convenience.
        # Intentionally opt-in because it may contain secrets.
        self.include_dotenv = bool(include_dotenv)

    def _get_porcelain_status(self) -> dict[str, str]:
        try:
            result = subprocess.run(
                ["git", "status", "--porcelain=v1"],
                cwd=self.project_root,
                capture_output=True,
                check=True,
            )
        except Exception:
            return {}

        status: dict[str, str] = {}
        for raw_line in (result.stdout or b"").splitlines():
            line = raw_line.decode("utf-8", errors="surrogateescape")
            if len(line) < 4:
                continue

            xy = line[:2]
            path_part = line[3:]
            if " -> " in path_part and (xy[0] in {"R", "C"} or xy[1] in {"R", "C"}):
                old_path, new_path = path_part.split(" -> ", 1)
                status[old_path] = xy
                status[new_path] = xy
                continue

            status[path_part] = xy

        return status

    def _get_git_tracked_files(self) -> list[Path]:
        """获取 Git 跟踪文件列表（作为备份源）。"""
        try:
            result = subprocess.run(
                ["git", "ls-files", "-z"],
                cwd=self.project_root,
                capture_output=True,
                check=True,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("code 模式需要在 Git 仓库中运行且可执行 git ls-files") from exc

        status = self._get_porcelain_status()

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
            deleted = [p for p in missing if "D" in status.get(p, "")]
            preview = ", ".join(missing[:10])
            deleted_preview = ", ".join(deleted[:10])
            deleted_part = f" deleted={len(deleted)} ({deleted_preview})" if deleted else ""
            raise RuntimeError(
                "Tracked files are missing in the working tree; cannot build a consistent backup: "
                f"missing={len(missing)} ({preview}){deleted_part}. "
                "This tool never restores files. If the missing files were intentionally deleted, "
                "remove them via Git (git rm) and commit, then rerun backup."
            )

        files.sort(key=lambda p: str(p.relative_to(self.project_root)))
        return files

    def _maybe_get_dotenv_file(self) -> Path | None:
        dotenv = self.project_root / ".env"
        if not self.include_dotenv:
            return None
        if not dotenv.exists():
            return None
        if dotenv.is_dir():
            return None
        return dotenv

    def create_backup_manifest(self, files: list[Path]) -> dict[str, Any]:
        """创建备份清单"""
        by_ext: dict[str, int] = {}
        for fp in files:
            ext = fp.suffix.lower() or "<no-ext>"
            by_ext[ext] = by_ext.get(ext, 0) + 1

        return {
            "backup_date": datetime.datetime.now().isoformat(),
            "backup_mode": self.mode,
            "project_root": str(self.project_root),
            "total_files": len(files),
            "total_size_mb": sum(f.stat().st_size for f in files) / 1024 / 1024,
            "files_by_type": by_ext,
            "include_dotenv": bool(self.include_dotenv),
        }

    def create_backup(self) -> str:
        """创建备份包并返回路径"""
        files_to_backup = self._get_git_tracked_files()
        dotenv = self._maybe_get_dotenv_file()
        if dotenv is not None:
            files_to_backup.append(dotenv)
            files_to_backup.sort(key=lambda p: str(p.relative_to(self.project_root)))
        if not files_to_backup:
            print("❌ 没有文件需要备份")
            return ""

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_{self.mode}_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        manifest = self.create_backup_manifest(files_to_backup)

        print(f"开始创建备份: {backup_filename}")
        try:
            with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for file_path in files_to_backup:
                    archive.write(file_path, file_path.relative_to(self.project_root))
                archive.writestr("BACKUP_MANIFEST.json", json.dumps(manifest, indent=2))
        except Exception as exc:  # noqa: BLE001
            print(f"❌ 备份失败: {exc}")
            return ""

        size_mb = backup_path.stat().st_size / 1024 / 1024
        print(f"✅ 备份完成: {backup_path} ({size_mb:.2f} MB)")
        self._print_restore_instructions(backup_path)
        return str(backup_path)

    def _print_restore_instructions(self, backup_path: Path) -> None:
        print("\n" + "=" * 60)
        print("恢复说明:")
        print("=" * 60)
        print(
            f"""
1. 解压备份包:
   unzip {backup_path.name} -d /new/location

2. 安装依赖:
   pip install -r requirements.txt

3. 配置环境变量:
   cp .env.example .env
   # 手动编辑 .env 填充敏感信息

4. 启动系统:
   docker compose build
   docker compose up -d

⚠️ 数据/模型需按业务流程单独恢复或重新下载。
"""
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="改进版项目备份工具（仅 code 模式）")
    parser.add_argument(
        "--mode",
        choices=["code"],
        default="code",
        help="备份模式: code (仅代码/配置，按 Git 跟踪文件)",
    )
    parser.add_argument("--auto", action="store_true", help="自动模式，不询问确认")
    parser.add_argument(
        "--include-dotenv",
        action="store_true",
        help="可选：将未跟踪的 .env 一并打包（可能包含敏感信息；仅建议本地私有备份）",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    print("=" * 60)
    print("改进版项目备份工具 V2.0 (code)")
    print("=" * 60)
    print(f"项目根目录: {project_root}")
    print(f"备份位置: {project_root / 'backups'}")
    print(f"备份模式: {args.mode}")
    print()

    backup_tool = ProjectBackupV2(
        str(project_root),
        include_dotenv=bool(args.include_dotenv),
    )

    if not args.auto:
        if args.include_dotenv:
            answer = input(
                "⚠️ include-dotenv 会将 .env 打包进备份（可能包含密钥）。确认继续? [y/N]: "
            ).strip().lower()
            if answer != "y":
                print("备份已取消")
                return
        answer = input(f"确认创建 {args.mode} 模式备份? [y/N]: ").strip().lower()
        if answer != "y":
            print("备份已取消")
            return

    backup_tool.create_backup()


if __name__ == "__main__":
    main()
