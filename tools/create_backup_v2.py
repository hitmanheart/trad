#!/usr/bin/env python3
"""改进版项目备份工具（仅 code 模式）
以 Git 跟踪文件为 SSOT，生成代码/配置备份包并可按需附带关键模型。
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
        include_key_models: bool = False,
    ):
        self.project_root = Path(project_root).resolve()
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)
        self.mode = "code"  # 仅保留 code 模式
        # Optional: include untracked .env for local restore convenience.
        # Intentionally opt-in because it may contain secrets.
        self.include_dotenv = bool(include_dotenv)
        self.include_key_models = bool(include_key_models)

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

    def _read_json_if_exists(self, path: Path) -> dict[str, Any]:
        if not path.exists() or path.is_dir():
            return {}
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return obj if isinstance(obj, dict) else {}

    def _resolve_project_path(self, raw_path: str | Path | None) -> Path | None:
        raw = str(raw_path or "").strip()
        if not raw:
            return None
        if raw.startswith("/app/"):
            path = self.project_root / raw.removeprefix("/app/")
        else:
            path = Path(raw)
            if path.is_absolute():
                try:
                    path = path.resolve()
                except Exception:
                    path = path.absolute()
                try:
                    path.relative_to(self.project_root)
                except Exception:
                    return None
                return path
            path = self.project_root / path
        try:
            path = path.resolve()
        except Exception:
            path = path.absolute()
        try:
            path.relative_to(self.project_root)
        except Exception:
            return None
        return path

    def _project_path_key(self, raw_path: str | Path | None) -> str:
        resolved = self._resolve_project_path(raw_path)
        if resolved is None:
            return ""
        try:
            rel = resolved.relative_to(self.project_root)
        except Exception:
            return ""
        return rel.as_posix()

    def _append_existing_file(
        self,
        out_files: list[Path],
        seen: set[Path],
        candidate: Path | None,
        *,
        group_entries: list[str] | None = None,
    ) -> None:
        if candidate is None or not candidate.exists() or candidate.is_dir():
            return
        try:
            candidate = candidate.resolve()
        except Exception:
            candidate = candidate.absolute()
        try:
            rel = candidate.relative_to(self.project_root)
        except Exception:
            return
        if candidate not in seen:
            out_files.append(candidate)
            seen.add(candidate)
        if group_entries is not None:
            rel_s = str(rel)
            if rel_s not in group_entries:
                group_entries.append(rel_s)

    def _collect_rl_incumbent_files(self) -> tuple[list[Path], dict[str, Any]]:
        registry_path = self.project_root / "runtime_data" / "trader_rl_incumbent_registry.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"registry": [], "traders": {}}
        self._append_existing_file(files, seen, registry_path, group_entries=groups["registry"])

        registry = self._read_json_if_exists(registry_path)
        incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
        for trader_type, node in sorted(incumbents.items()):
            node = node if isinstance(node, dict) else {}
            trader_group: list[str] = []
            artifact_id = str(node.get("artifact_id") or "").strip()
            manifest_path = self._resolve_project_path(node.get("manifest_path"))
            model_path = self._resolve_project_path(f"models/models/{artifact_id}.zip") if artifact_id else None
            metadata_path = self._resolve_project_path(f"models/metadata/{artifact_id}.json") if artifact_id else None
            self._append_existing_file(files, seen, model_path, group_entries=trader_group)
            self._append_existing_file(files, seen, metadata_path, group_entries=trader_group)
            self._append_existing_file(files, seen, manifest_path, group_entries=trader_group)
            groups["traders"][str(trader_type)] = {
                "artifact_id": artifact_id,
                "paths": trader_group,
            }

        return files, groups

    def _collect_market_env_files(self) -> tuple[list[Path], dict[str, Any]]:
        pointer_path = self.project_root / "runtime_data" / "market_env_daily_facts_last.json"
        weight_policy_path = self.project_root / "runtime_data" / "market_env_trader_weight_policy_last.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"paths": []}
        self._append_existing_file(files, seen, pointer_path, group_entries=groups["paths"])
        self._append_existing_file(files, seen, weight_policy_path, group_entries=groups["paths"])

        pointer = self._read_json_if_exists(pointer_path)
        model_version_id = str(pointer.get("model_version_id") or "").strip()
        if model_version_id:
            self._append_existing_file(
                files,
                seen,
                self._resolve_project_path(f"models/registry/models/{model_version_id}.pkl"),
                group_entries=groups["paths"],
            )

        return files, {
            "model_version_id": model_version_id,
            "paths": groups["paths"],
        }

    def _collect_sector_env_files(self) -> tuple[list[Path], dict[str, Any]]:
        pointer_path = self.project_root / "runtime_data" / "sector_env_model_last.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"paths": []}
        self._append_existing_file(files, seen, pointer_path, group_entries=groups["paths"])

        pointer = self._read_json_if_exists(pointer_path)
        artifact_path = self._resolve_project_path(pointer.get("artifact_path"))
        model_version_id = str(pointer.get("model_version_id") or "").strip()
        self._append_existing_file(files, seen, artifact_path, group_entries=groups["paths"])

        return files, {
            "model_version_id": model_version_id,
            "paths": groups["paths"],
        }

    def _collect_supervised_selection_files(self) -> tuple[list[Path], dict[str, Any]]:
        model_dir = self.project_root / "models" / "stock_selection_supervised"
        manifest_dir = self.project_root / "runtime_data" / "stock_selection_supervised"
        history_path = self.project_root / "runtime_data" / "moe_training_history.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"traders": {}, "manifests": [], "history": []}

        manifest_payloads: list[tuple[Path, dict[str, Any]]] = []
        if manifest_dir.exists() and manifest_dir.is_dir():
            for path in sorted(manifest_dir.glob("*_supervised_manifest__*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                payload = self._read_json_if_exists(path)
                manifest_payloads.append((path, payload))

        manifest_by_model_path: dict[str, Path] = {}
        for manifest_path, payload in manifest_payloads:
            models = payload.get("models")
            if not isinstance(models, list):
                continue
            for node in models:
                if not isinstance(node, dict):
                    continue
                model_key = self._project_path_key(node.get("model_path"))
                if not model_key:
                    continue
                manifest_by_model_path.setdefault(model_key, manifest_path)

        for trader_type in ("stable", "trend", "opportunistic", "explorer"):
            trader_group: list[str] = []
            model_path: Path | None = None
            if model_dir.exists() and model_dir.is_dir():
                candidates = sorted(model_dir.glob(f"{trader_type}__*.pkl"), key=lambda p: p.stat().st_mtime, reverse=True)
                if candidates:
                    model_path = candidates[0]
            self._append_existing_file(files, seen, model_path, group_entries=trader_group)
            manifest_path = (
                manifest_by_model_path.get(self._project_path_key(model_path))
                if model_path is not None
                else None
            )
            self._append_existing_file(files, seen, manifest_path, group_entries=groups["manifests"])
            groups["traders"][trader_type] = {
                "model_path": str(model_path.relative_to(self.project_root)) if model_path is not None and model_path.exists() else "",
                "paths": trader_group,
            }

        self._append_existing_file(files, seen, history_path, group_entries=groups["history"])
        return files, groups

    def _collect_lgbm_ranker_selection_files(self) -> tuple[list[Path], dict[str, Any]]:
        model_dir = self.project_root / "models" / "stock_selection_lgbm_ranker"
        manifest_dir = self.project_root / "runtime_data" / "stock_selection_lgbm_ranker"
        history_path = self.project_root / "runtime_data" / "moe_training_history.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"traders": {}, "manifests": [], "history": []}

        manifest_payloads: list[tuple[Path, dict[str, Any]]] = []
        if manifest_dir.exists() and manifest_dir.is_dir():
            for path in sorted(
                manifest_dir.glob("*_lgbm_ranker_manifest__*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            ):
                payload = self._read_json_if_exists(path)
                manifest_payloads.append((path, payload))

        manifest_by_model_path: dict[str, Path] = {}
        for manifest_path, payload in manifest_payloads:
            models = payload.get("models")
            if not isinstance(models, list):
                continue
            for node in models:
                if not isinstance(node, dict):
                    continue
                model_key = self._project_path_key(node.get("model_path"))
                if not model_key:
                    continue
                manifest_by_model_path.setdefault(model_key, manifest_path)

        for trader_type in ("stable", "trend", "opportunistic", "explorer"):
            trader_group: list[str] = []
            model_path: Path | None = None
            if model_dir.exists() and model_dir.is_dir():
                candidates = sorted(model_dir.glob(f"{trader_type}__*.pkl"), key=lambda p: p.stat().st_mtime, reverse=True)
                if candidates:
                    model_path = candidates[0]
            self._append_existing_file(files, seen, model_path, group_entries=trader_group)
            manifest_path = (
                manifest_by_model_path.get(self._project_path_key(model_path))
                if model_path is not None
                else None
            )
            self._append_existing_file(files, seen, manifest_path, group_entries=groups["manifests"])
            groups["traders"][trader_type] = {
                "model_path": str(model_path.relative_to(self.project_root)) if model_path is not None and model_path.exists() else "",
                "paths": trader_group,
            }

        self._append_existing_file(files, seen, history_path, group_entries=groups["history"])
        return files, groups

    def collect_key_model_files(self) -> tuple[list[Path], dict[str, Any]]:
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {}

        rl_files, rl_group = self._collect_rl_incumbent_files()
        for item in rl_files:
            self._append_existing_file(files, seen, item)
        groups["rl_incumbents"] = rl_group

        market_files, market_group = self._collect_market_env_files()
        for item in market_files:
            self._append_existing_file(files, seen, item)
        groups["market_env"] = market_group

        sector_files, sector_group = self._collect_sector_env_files()
        for item in sector_files:
            self._append_existing_file(files, seen, item)
        groups["sector_env"] = sector_group

        supervised_files, supervised_group = self._collect_supervised_selection_files()
        for item in supervised_files:
            self._append_existing_file(files, seen, item)
        groups["stock_selection_supervised"] = supervised_group

        lgbm_files, lgbm_group = self._collect_lgbm_ranker_selection_files()
        for item in lgbm_files:
            self._append_existing_file(files, seen, item)
        groups["stock_selection_lgbm_ranker"] = lgbm_group

        return files, groups

    def create_backup_manifest(
        self,
        files: list[Path],
        *,
        key_model_groups: dict[str, Any] | None = None,
        key_model_files: list[Path] | None = None,
    ) -> dict[str, Any]:
        """创建备份清单"""
        by_ext: dict[str, int] = {}
        for fp in files:
            ext = fp.suffix.lower() or "<no-ext>"
            by_ext[ext] = by_ext.get(ext, 0) + 1

        key_model_files = list(key_model_files or [])
        return {
            "backup_date": datetime.datetime.now().isoformat(),
            "backup_mode": self.mode,
            "project_root": str(self.project_root),
            "total_files": len(files),
            "total_size_mb": sum(f.stat().st_size for f in files) / 1024 / 1024,
            "files_by_type": by_ext,
            "include_dotenv": bool(self.include_dotenv),
            "include_key_models": bool(self.include_key_models),
            "key_model_files_count": int(len(key_model_files)),
            "key_model_total_size_mb": (
                sum(f.stat().st_size for f in key_model_files if f.exists()) / 1024 / 1024 if key_model_files else 0.0
            ),
            "key_model_groups": dict(key_model_groups or {}),
        }

    def create_backup(self) -> str:
        """创建备份包并返回路径"""
        files_to_backup = self._get_git_tracked_files()
        dotenv = self._maybe_get_dotenv_file()
        if dotenv is not None:
            files_to_backup.append(dotenv)
            files_to_backup.sort(key=lambda p: str(p.relative_to(self.project_root)))
        key_model_files: list[Path] = []
        key_model_groups: dict[str, Any] = {}
        if self.include_key_models:
            key_model_files, key_model_groups = self.collect_key_model_files()
            existing = {p.resolve() for p in files_to_backup}
            for path in key_model_files:
                resolved = path.resolve()
                if resolved in existing:
                    continue
                files_to_backup.append(path)
                existing.add(resolved)
            files_to_backup.sort(key=lambda p: str(p.relative_to(self.project_root)))
        if not files_to_backup:
            print("❌ 没有文件需要备份")
            return ""

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_{self.mode}_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        manifest = self.create_backup_manifest(
            files_to_backup,
            key_model_groups=key_model_groups,
            key_model_files=key_model_files,
        )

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
        if self.include_key_models:
            print("- 本次已附带关键模型：正式冠军 RL + 当前 market_env + 当前 sector_env + 当前 supervised / LGBM 选股模型")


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
    parser.add_argument(
        "--include-key-models",
        action="store_true",
        help="可选：额外打包当前正式冠军 RL 模型，以及当前 market_env / sector_env / supervised / LGBM 选股关键产物",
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
        include_key_models=bool(args.include_key_models),
    )

    if not args.auto:
        if args.include_dotenv:
            answer = input(
                "⚠️ include-dotenv 会将 .env 打包进备份（可能包含密钥）。确认继续? [y/N]: "
            ).strip().lower()
            if answer != "y":
                print("备份已取消")
                return
        if args.include_key_models:
            answer = input(
                "⚠️ include-key-models 会把当前关键训练模型一并打包。确认继续? [y/N]: "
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
