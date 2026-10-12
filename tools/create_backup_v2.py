#!/usr/bin/env python3
"""改进版项目备份工具（仅 code 模式）
以 Git 跟踪文件为 SSOT，生成代码/配置备份包并可按需附带关键模型。
Usage:
    python create_backup_v2.py
    python create_backup_v2.py --code-only --confirm
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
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
        # 当前正式口径：
        # - `include_key_models=True` 时，自动连带包含 `.env`
        # - `include_dotenv` 保留为兼容旧参数，不再建议单独使用
        self.include_dotenv = bool(include_dotenv or include_key_models)
        self.include_key_models = bool(include_key_models)
        self.skipped_deleted_tracked_files: list[str] = []
        self.plan_hash_mismatches: list[dict[str, str]] = []
        self.plan_parse_errors: int = 0

    def _get_porcelain_status(self) -> dict[str, str]:
        try:
            result = subprocess.run(
                ["git", "status", "--porcelain=v1"],
                cwd=self.project_root,
                capture_output=True,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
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
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("code 模式需要在 Git 仓库中运行且可执行 git ls-files") from exc

        status = self._get_porcelain_status()

        raw = result.stdout or b""
        rel_paths = [p for p in raw.split(b"\x00") if p]

        files: list[Path] = []
        missing: list[str] = []
        skipped_deleted: list[str] = []
        for rel_b in rel_paths:
            rel = rel_b.decode("utf-8", errors="surrogateescape")
            file_path = self.project_root / rel
            if not file_path.exists():
                if "D" in status.get(rel, ""):
                    skipped_deleted.append(rel)
                    continue
                missing.append(rel)
                continue
            files.append(file_path)

        self.skipped_deleted_tracked_files = skipped_deleted
        if missing:
            preview = ", ".join(missing[:10])
            raise RuntimeError(
                "Tracked files are missing in the working tree; cannot build a consistent backup: "
                f"missing={len(missing)} ({preview}). "
                "This tool never restores files. If the missing files were intentionally deleted, "
                "remove them via Git (git rm) and commit, then rerun backup."
            )

        if skipped_deleted:
            preview = ", ".join(skipped_deleted[:10])
            print(f"⚠️ 跳过已被 Git 标记删除的跟踪文件: count={len(skipped_deleted)} ({preview})")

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
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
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
                except (OSError, RuntimeError):
                    path = path.absolute()
                try:
                    path.relative_to(self.project_root)
                except ValueError:
                    return None
                return path
            path = self.project_root / path
        try:
            path = path.resolve()
        except (OSError, RuntimeError):
            path = path.absolute()
        try:
            path.relative_to(self.project_root)
        except ValueError:
            return None
        return path

    def _project_path_key(self, raw_path: str | Path | None) -> str:
        resolved = self._resolve_project_path(raw_path)
        if resolved is None:
            return ""
        try:
            rel = resolved.relative_to(self.project_root)
        except ValueError:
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
        except (OSError, RuntimeError):
            candidate = candidate.absolute()
        try:
            rel = candidate.relative_to(self.project_root)
        except ValueError:
            return
        if candidate not in seen:
            out_files.append(candidate)
            seen.add(candidate)
        if group_entries is not None:
            rel_s = rel.as_posix()
            if rel_s not in group_entries:
                group_entries.append(rel_s)

    def _collect_formal_state_files(self) -> tuple[list[Path], dict[str, Any]]:
        """Collect formal accounting state and plans needed to explain executions."""
        self.plan_hash_mismatches = []
        self.plan_parse_errors = 0
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {
            "accounting": [],
            "current_plan": [],
            "referenced_plans": [],
            "missing_referenced_plans": [],
            "missing_required_files": [],
        }
        accounting_dir = self.project_root / "runtime_data" / "accounting"
        for required_name in ("account_epoch.json", "account_events.jsonl", "account_snapshot_last.json"):
            required_path = accounting_dir / required_name
            if not required_path.exists() or not required_path.is_file():
                groups["missing_required_files"].append(str(required_path.relative_to(self.project_root)).replace("\\", "/"))
        if accounting_dir.exists():
            for path in sorted(accounting_dir.rglob("*")):
                if path.is_file():
                    self._append_existing_file(files, seen, path, group_entries=groups["accounting"])

        plan_root = self.project_root / "reports" / "trader_plans"
        current_candidates = list(plan_root.glob("*/trading_plan_final.json")) if plan_root.exists() else []
        current_plan = max(current_candidates, key=lambda p: p.stat().st_mtime, default=None)
        self._append_existing_file(files, seen, current_plan, group_entries=groups["current_plan"])

        events_path = accounting_dir / "account_events.jsonl"
        referenced: dict[str, str] = {}
        if events_path.exists():
            try:
                for line in events_path.read_text(encoding="utf-8").splitlines():
                    try:
                        event = json.loads(line)
                    except (json.JSONDecodeError, TypeError):
                        self.plan_parse_errors += 1
                        continue
                    payload = event.get("payload", {}) if isinstance(event, dict) else {}
                    if not isinstance(payload, dict):
                        continue
                    raw_path = str(payload.get("source_plan_path") or "").strip()
                    if raw_path:
                        referenced[raw_path] = str(payload.get("source_plan_sha256") or "").strip()
            except (OSError, UnicodeDecodeError):
                pass
        for raw_path, expected_sha256 in sorted(referenced.items()):
            path = self._resolve_project_path(raw_path)
            rel = self._project_path_key(raw_path)
            if path is None or not path.exists() or path.is_dir():
                groups["missing_referenced_plans"].append({"path": rel or raw_path, "sha256": expected_sha256})
                continue
            self._append_existing_file(files, seen, path, group_entries=groups["referenced_plans"])
            if expected_sha256:
                actual_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
                if actual_sha256 != expected_sha256:
                    self.plan_hash_mismatches.append(
                        {"path": rel, "expected": expected_sha256, "actual": actual_sha256}
                    )
        groups["referenced_plan_sha256"] = referenced
        groups["plan_hash_mismatches"] = list(self.plan_hash_mismatches)
        groups["plan_parse_errors"] = self.plan_parse_errors
        return files, groups

    def _collect_rl_incumbent_files(self) -> tuple[list[Path], dict[str, Any]]:
        registry_path = self.project_root / "runtime_data" / "trader_rl_incumbent_registry.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"registry": [], "traders": {}}
        self._append_existing_file(files, seen, registry_path, group_entries=groups["registry"])

        registry = self._read_json_if_exists(registry_path)
        incumbents_raw = registry.get("incumbents")
        incumbents = incumbents_raw if isinstance(incumbents_raw, dict) else {}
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
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {"paths": []}
        self._append_existing_file(files, seen, pointer_path, group_entries=groups["paths"])
        self._append_existing_file(
            files,
            seen,
            self.project_root / "models" / "registry" / "versions.json",
            group_entries=groups["paths"],
        )

        pointer = self._read_json_if_exists(pointer_path)
        model_version_id = str(pointer.get("model_version_id") or "").strip()
        model_version_ids_by_trader: dict[str, str] = {}
        model_version_id_mismatches: dict[str, dict[str, str]] = {}
        if model_version_id:
            self._append_existing_file(
                files,
                seen,
                self._resolve_project_path(f"models/registry/models/{model_version_id}.pkl"),
                group_entries=groups["paths"],
            )

        registry = self._read_json_if_exists(self.project_root / "runtime_data" / "stock_selector_registry__global.json")
        current = registry.get("current") if isinstance(registry.get("current"), dict) else {}
        metadata = current.get("metadata") if isinstance(current, dict) else {}
        config = current.get("config") if isinstance(current, dict) else {}
        config_ids = config.get("lgbm_ranker_market_env_model_version_ids") if isinstance(config, dict) else {}
        metadata_ids = metadata.get("market_env_model_version_id_by_trader") if isinstance(metadata, dict) else {}
        raw_ids = config_ids if isinstance(config_ids, dict) and config_ids else metadata_ids
        if isinstance(config_ids, dict) and isinstance(metadata_ids, dict):
            for trader_type in sorted(set(config_ids) | set(metadata_ids)):
                config_id = str(config_ids.get(trader_type) or "").strip()
                metadata_id = str(metadata_ids.get(trader_type) or "").strip()
                if config_id and metadata_id and config_id != metadata_id:
                    model_version_id_mismatches[str(trader_type)] = {
                        "config": config_id,
                        "metadata": metadata_id,
                    }
        if isinstance(raw_ids, dict):
            for trader_type, raw_id in sorted(raw_ids.items()):
                version_id = str(raw_id or "").strip()
                if not version_id:
                    continue
                model_version_ids_by_trader[str(trader_type)] = version_id
                self._append_existing_file(
                    files,
                    seen,
                    self._resolve_project_path(f"models/registry/models/{version_id}.pkl"),
                    group_entries=groups["paths"],
                )

        return files, {
            "model_version_id": model_version_id,
            "model_version_id_by_trader": model_version_ids_by_trader,
            "model_version_id_mismatches": model_version_id_mismatches,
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

    def _collect_lgbm_ranker_selection_files(self) -> tuple[list[Path], dict[str, Any]]:
        registry_path = self.project_root / "runtime_data" / "stock_selector_registry__global.json"
        auto_promotion_last_path = self.project_root / "runtime_data" / "stock_selector_auto_promotion_last.json"
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {
            "traders": {},
            "manifests": [],
            "history": [],
            "registry": [],
            "auto_promotion": [],
            "style_fit": {"status": "shadow_research_only", "manifest": [], "models": []},
        }

        self._append_existing_file(files, seen, registry_path, group_entries=groups["registry"])
        self._append_existing_file(
            files,
            seen,
            auto_promotion_last_path,
            group_entries=groups["auto_promotion"],
        )

        current = self._read_json_if_exists(registry_path)
        current_node = current.get("current") if isinstance(current.get("current"), dict) else {}
        metadata = current_node.get("metadata") if isinstance(current_node, dict) else {}
        matrix = metadata.get("selector_model_matrix_by_trader") if isinstance(metadata, dict) else {}
        if not isinstance(matrix, dict):
            matrix = {}
        for trader_type in ("stable", "trend", "opportunistic", "explorer"):
            trader_group: list[str] = []
            node = matrix.get(trader_type) if isinstance(matrix.get(trader_type), dict) else {}
            model_path = self._resolve_project_path(node.get("model_path"))
            self._append_existing_file(files, seen, model_path, group_entries=trader_group)
            selected_manifest_path = self._resolve_project_path(node.get("manifest_path"))
            self._append_existing_file(files, seen, selected_manifest_path, group_entries=groups["manifests"])
            groups["traders"][trader_type] = {
                "model_path": (
                    model_path.relative_to(self.project_root).as_posix()
                    if model_path is not None and model_path.exists()
                    else ""
                ),
                "paths": trader_group,
            }

        style_manifest_path = self._resolve_project_path(
            metadata.get("style_fit_shadow_artifact_path") if isinstance(metadata, dict) else None
        )
        style_payload = self._read_json_if_exists(style_manifest_path) if style_manifest_path else {}
        self._append_existing_file(files, seen, style_manifest_path, group_entries=groups["style_fit"]["manifest"])
        style_models = style_payload.get("models") if isinstance(style_payload, dict) else []
        if isinstance(style_models, list):
            for node in style_models:
                if isinstance(node, dict):
                    self._append_existing_file(
                        files,
                        seen,
                        self._resolve_project_path(node.get("model_path")),
                        group_entries=groups["style_fit"]["models"],
                    )

        return files, groups

    def collect_key_model_files(self) -> tuple[list[Path], dict[str, Any]]:
        files: list[Path] = []
        seen: set[Path] = set()
        groups: dict[str, Any] = {}

        formal_files, formal_group = self._collect_formal_state_files()
        for item in formal_files:
            self._append_existing_file(files, seen, item)
        groups["formal_state"] = formal_group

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
            "skipped_deleted_tracked_files_count": int(len(self.skipped_deleted_tracked_files)),
            "skipped_deleted_tracked_files": list(self.skipped_deleted_tracked_files),
            "key_model_files_count": int(len(key_model_files)),
            "key_model_total_size_mb": (
                sum(f.stat().st_size for f in key_model_files if f.exists()) / 1024 / 1024 if key_model_files else 0.0
            ),
            "key_model_groups": dict(key_model_groups or {}),
            "backup_status": (
                "incomplete"
                if (key_model_groups or {}).get("formal_state", {}).get("missing_referenced_plans")
                or (key_model_groups or {}).get("formal_state", {}).get("plan_hash_mismatches")
                or (key_model_groups or {}).get("formal_state", {}).get("missing_required_files")
                or (key_model_groups or {}).get("formal_state", {}).get("plan_parse_errors")
                else "complete"
            ),
            "layer_file_counts": {
                "code_rebuild": max(
                    0,
                    len(files)
                    - len(key_model_files)
                    - (1 if self.include_dotenv and any(fp.name == ".env" for fp in files) else 0),
                ),
                "formal_state": len((key_model_groups or {}).get("formal_state", {}).get("accounting", []))
                + len((key_model_groups or {}).get("formal_state", {}).get("current_plan", []))
                + len((key_model_groups or {}).get("formal_state", {}).get("referenced_plans", [])),
                "key_models_and_manifests": len(key_model_files),
                "secrets": 1 if self.include_dotenv and any(fp.name == ".env" for fp in files) else 0,
            },
            "file_checksums": {
                str(fp.relative_to(self.project_root)).replace("\\", "/"): hashlib.sha256(fp.read_bytes()).hexdigest()
                for fp in files
            },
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
                archive.writestr(
                    "RESTORE.md",
                    "# Restore\n\n"
                    "1. Extract this ZIP into the project root.\n"
                    "2. Review BACKUP_MANIFEST.json and verify file_checksums.\n"
                    "3. Rebuild with `docker compose build` and start with `docker compose up -d`.\n"
                    "4. Re-download market data through the project collector; it is intentionally not in this archive.\n",
                )
        except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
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
   # 本包已包含 .env；已有 .env 时保留并先按清单校验，不要覆盖。
   # 仅当备份没有 .env 时，才从 .env.example 复制并补齐密钥。

4. 启动系统:
   docker compose build
   docker compose up -d

⚠️ 数据/模型需按业务流程单独恢复或重新下载。
"""
        )
        if self.include_key_models:
            print("- 本次已附带四层恢复材料：代码重建材料 + 正式账户/计划 + registry current 绑定模型 + .env")
        if self.include_dotenv:
            print("- 本次已附带本地 .env：恢复时可按需直接使用，但请注意其中可能包含敏感密钥")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="改进版项目备份工具（仅 code 模式）")
    parser.add_argument(
        "--mode",
        choices=["code"],
        default="code",
        help="备份模式: code (仅代码/配置，按 Git 跟踪文件)",
    )
    parser.add_argument(
        "--auto",
        dest="auto",
        action="store_true",
        default=True,
        help="自动模式（默认开启，不询问确认）",
    )
    parser.add_argument(
        "--confirm",
        dest="auto",
        action="store_false",
        help="改为交互确认模式",
    )
    parser.add_argument(
        "--include-dotenv",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--include-key-models",
        dest="include_key_models",
        action="store_true",
        default=True,
        help="完整备份（默认开启）：额外打包当前正式冠军 RL 模型，以及当前 market_env / sector_env / 正式 LGBM 选股关键产物；同时自动包含本地 .env",
    )
    parser.add_argument(
        "--code-only",
        dest="include_key_models",
        action="store_false",
        help="仅备份 Git 跟踪代码/配置，不打包关键模型，也不自动带 .env",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    print("=" * 60)
    print("改进版项目备份工具 V2.0 (code)")
    print("=" * 60)
    print(f"项目根目录: {project_root}")
    print(f"备份位置: {project_root / 'backups'}")
    print(f"备份模式: {args.mode}")
    print(f"自动模式: {'是' if bool(args.auto) else '否'}")
    print(f"完整备份: {'是' if bool(args.include_key_models) else '否（code-only）'}")
    print()

    backup_tool = ProjectBackupV2(
        str(project_root),
        include_dotenv=bool(args.include_dotenv),
        include_key_models=bool(args.include_key_models),
    )

    if not bool(args.auto):
        if args.include_key_models:
            answer = input(
                "⚠️ 当前是完整备份口径，会连带将关键模型与 .env 打包进备份（可能包含密钥）。确认继续? [y/N]: "
            ).strip().lower()
            if answer != "y":
                print("备份已取消")
                return
        elif args.include_dotenv:
            answer = input(
                "⚠️ include-dotenv 是兼容旧参数；当前正式推荐改用 --include-key-models。继续仅打包 .env? [y/N]: "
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
