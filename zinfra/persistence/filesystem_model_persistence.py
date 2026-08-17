"""基于文件系统的模型持久化实现

使用PathManager管理路径, 支持模型文件和元数据的统一存储.
"""

import json
import pickle
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime
from importlib import import_module
from json import JSONDecodeError
from pathlib import Path
from typing import Protocol, cast

from config.path_manager import get_path_manager
from share.utils.json_mapping import as_json_dict
from zinfra.logging.log_config import get_logger

from .i_model_persistence import IModelPersistence, JsonDict, ModelListing, ModelNotFoundError, ModelPersistenceError

logger = get_logger(__name__)


class _SB3AlgoClassLike(Protocol):
    @classmethod
    def load(cls, path: str | Path, *, device: str) -> object: ...


class FileSystemModelPersistence(IModelPersistence):
    """基于文件系统的模型持久化实现

    特点:
    - 使用PathManager统一管理路径
    - 支持模型文件压缩存储
    - 元数据与模型文件分离存储
    - 支持版本管理和自动清理
    - 支持多种模型格式（pickle、zip、自定义）
    """

    def __init__(
        self,
        base_dir: str | Path | None = None,
        compress_models: bool = True,
        auto_backup: bool = True,
    ) -> None:
        """初始化文件系统持久化器
        Args:
            base_dir: 基础目录（可选） 默认使用PathManager配置
            compress_models: 是否压缩模型文件
            auto_backup: 是否自动备份
        """
        self.path_manager = get_path_manager()

        if base_dir:
            self.base_dir = Path(base_dir)
        else:
            self.base_dir = self.path_manager.get_model_dir()

        self.compress_models = compress_models
        self.auto_backup = auto_backup

        # 确保目录结构存在
        self._ensure_directory_structure()

        logger.info("FileSystemModelPersistence初始化完成: %s", self.base_dir)

    def _ensure_directory_structure(self):
        """确保目录结构存在"""
        directories = [
            self.base_dir,
            self.base_dir / "models",
            self.base_dir / "metadata",
            self.base_dir / "backups" if self.auto_backup else None,
        ]

        for directory in directories:
            if directory:
                directory.mkdir(parents=True, exist_ok=True)

    def _get_model_path(self, model_id: str) -> Path:
        """获取模型文件路径"""
        if self.compress_models:
            return self.base_dir / "models" / f"{model_id}.zip"
        return self.base_dir / "models" / f"{model_id}.pkl"

    def get_model_path(self, model_id: str) -> Path:
        """获取模型文件路径，供外部只读消费者定位工件。"""
        return self._get_model_path(model_id)

    def _get_metadata_path(self, model_id: str) -> Path:
        """获取元数据文件路径"""
        return self.base_dir / "metadata" / f"{model_id}.json"

    def get_metadata_path(self, model_id: str) -> Path:
        """获取模型元数据文件路径，供外部只读消费者定位工件。"""
        return self._get_metadata_path(model_id)

    def _get_backup_path(self, model_id: str) -> Path:
        """获取备份路径"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return self.base_dir / "backups" / f"{model_id}_{timestamp}"

    def _create_backup(self, model_id: str) -> None:
        """创建模型备份"""
        if not self.auto_backup:
            return

        model_path = self._get_model_path(model_id)
        metadata_path = self._get_metadata_path(model_id)

        if not model_path.exists():
            return

        backup_dir = self._get_backup_path(model_id)
        backup_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 备份模型文件
            if model_path.exists():
                shutil.copy2(model_path, backup_dir / model_path.name)

            # 备份元数据文件
            if metadata_path.exists():
                shutil.copy2(metadata_path, backup_dir / metadata_path.name)

            logger.debug("模型 %s 备份完成: %s", model_id, backup_dir)

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("模型 %s 备份失败: %s", model_id, e)

    def _save_compressed_model(self, model: object, model_path: Path) -> None:
        """保存压缩模型"""
        # stable-baselines3 的模型序列化是"原生 .zip"，强行 pickle 会导致加载失败。
        # 因此对 SB3 模型：直接保存其原生 zip 到目标路径（不再二次压缩）。
        try:
            from stable_baselines3.common.base_class import BaseAlgorithm

            if isinstance(model, BaseAlgorithm):
                tmp_dir = model_path.parent / f"tmp_{model_path.stem}"
                tmp_dir.mkdir(parents=True, exist_ok=True)
                tmp_base = tmp_dir / model_path.stem
                try:
                    model.save(tmp_base)
                    candidate = tmp_base.with_suffix(".zip")
                    if not candidate.exists() and tmp_base.exists():
                        candidate = tmp_base
                    if not candidate.exists():
                        raise ModelPersistenceError("SB3 save() did not produce an output file")
                    shutil.move(str(candidate), str(model_path))
                    return
                finally:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            # SB3 不可用/或不是 SB3 模型：走 pickle 兼容路径
            pass

        temp_pkl_path = model_path.with_suffix(".tmp.pkl")

        try:
            # 先保存为pickle文件
            with open(temp_pkl_path, "wb") as f:
                if hasattr(model, "save"):
                    # 对于支持save方法的模型（如stable-baselines3）
                    model.save(temp_pkl_path.with_suffix(""))
                    # 重命名为.pkl
                    saved_path = temp_pkl_path.with_suffix("")
                    if saved_path.exists():
                        saved_path.rename(temp_pkl_path)
                    else:
                        # 如果没有生成文件, 使用pickle
                        pickle.dump(model, f)
                else:
                    # 使用pickle序列化
                    pickle.dump(model, f)

            # 压缩为zip文件
            with zipfile.ZipFile(model_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                zipf.write(temp_pkl_path, temp_pkl_path.name)

            # 清理临时文件
            temp_pkl_path.unlink()

        except (OSError, pickle.PickleError, zipfile.BadZipFile, RuntimeError, TypeError, ValueError, AttributeError) as e:
            # 清理临时文件
            if temp_pkl_path.exists():
                temp_pkl_path.unlink()
            raise ModelPersistenceError(f"压缩模型保存失败: {e}") from e

    def _load_compressed_model(self, model_path: Path, model_class: type | None = None) -> object:
        """加载压缩模型"""
        temp_dir = model_path.parent / f"temp_{model_path.stem}"

        try:
            # 解压
            with zipfile.ZipFile(model_path, "r") as zipf:
                zipf.extractall(temp_dir)

            # 查找模型文件
            pkl_files = list(temp_dir.glob("*.pkl")) + list(temp_dir.glob("*.tmp.pkl"))
            if not pkl_files:
                raise ModelPersistenceError("压缩文件中未找到模型文件")

            pkl_path = pkl_files[0]

            # 加载模型
            # 兼容旧实现：SB3 的原生 zip 可能被错误地当作 .pkl 再二次压缩，
            # 导致 pickle.load 报 "persistent id" 之类错误。
            try:
                head4 = pkl_path.read_bytes()[:4]
            except (OSError, RuntimeError, TypeError, ValueError):
                head4 = b""

            if head4 == b"PK\x03\x04":
                algo_name = None
                try:
                    meta = self.get_model_metadata(model_path.stem)
                    if isinstance(meta, dict):
                        algo_name = meta.get("algo")
                except (ModelPersistenceError, ModelNotFoundError, OSError, JSONDecodeError, RuntimeError, TypeError, ValueError, KeyError):
                    algo_name = None

                if not algo_name:
                    raise ModelPersistenceError(
                        "SB3 zip payload detected but metadata.algo missing; cannot load",
                    )
                return _load_sb3_model_from_bytes(pkl_path.read_bytes(), str(algo_name))

            if model_class and hasattr(model_class, "load"):
                # 对于支持load方法的模型类
                load_model = cast(Callable[..., object], model_class.load)
                return load_model(pkl_path.with_suffix(""))

            # 使用pickle反序列化
            with open(pkl_path, "rb") as f:
                return pickle.load(f)  # noqa: S301 # 加载内部保存的可信模型文件

        except (OSError, pickle.PickleError, zipfile.BadZipFile, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            raise ModelPersistenceError(f"压缩模型加载失败: {e}") from e
        finally:
            # 清理临时目录
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    def save_model(
        self,
        model: object,
        model_id: str,
        metadata: JsonDict | None = None,
        **kwargs: object,
    ) -> str:
        """保存模型"""
        try:
            # 创建备份（如果模型已存在）
            if self.exists(model_id):
                self._create_backup(model_id)

            model_path = self._get_model_path(model_id)
            metadata_path = self._get_metadata_path(model_id)

            # 保存模型
            if self.compress_models:
                self._save_compressed_model(model, model_path)
            elif hasattr(model, "save"):
                model.save(model_path.with_suffix(""))
            else:
                with open(model_path, "wb") as f:
                    pickle.dump(model, f)

            # 准备元数据
            metadata_to_save: JsonDict = dict(metadata or {})

            # 添加系统元数据
            metadata_to_save.update(
                {
                    "model_id": model_id,
                    "created_at": datetime.now().isoformat(),
                    "compressed": self.compress_models,
                    "model_type": type(model).__name__,
                }
            )

            # 保存元数据
            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata_to_save, f, ensure_ascii=False, indent=2)

            logger.info("模型 %s 保存成功", model_id)
            return model_id

        except (OSError, pickle.PickleError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("模型 %s 保存失败: %s", model_id, e)
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: str, model_class: type | None = None, **kwargs: object) -> object:
        """加载模型"""
        try:
            model_path = self._get_model_path(model_id)

            if not model_path.exists():
                raise ModelNotFoundError(f"模型文件不存在: {model_path}")

            # 新格式（SB3）：模型文件本身就是 SB3 的 zip（不包含 *.pkl/*.tmp.pkl payload）。
            if self.compress_models and model_path.suffix == ".zip":
                try:
                    with zipfile.ZipFile(model_path, "r") as zf:
                        names = zf.namelist()
                    has_pickled_payload = any(
                        n.endswith(".pkl") or n.endswith(".tmp.pkl") for n in names
                    )
                    if not has_pickled_payload:
                        meta = self.get_model_metadata(model_id)
                        algo_name = meta.get("algo") if isinstance(meta, dict) else None
                        if not algo_name:
                            raise ModelPersistenceError(
                                "SB3 zip detected but metadata.algo missing; cannot load",
                            )
                        model = _load_sb3_model_from_path(model_path, str(algo_name))
                        logger.info("模型 %s 加载成功", model_id)
                        return model
                except zipfile.BadZipFile:
                    # 非 zip 文件：继续走旧分支
                    pass

            # 加载模型
            if self.compress_models:
                model = self._load_compressed_model(model_path, model_class)
            elif model_class and hasattr(model_class, "load"):
                load_model = cast(Callable[..., object], model_class.load)
                model = load_model(model_path.with_suffix(""))
            else:
                with open(model_path, "rb") as f:
                    model = pickle.load(f)  # noqa: S301 # 加载内部保存的可信模型文件

            logger.info("模型 %s 加载成功", model_id)
            return model

        except ModelNotFoundError:
            raise
        except (OSError, pickle.PickleError, zipfile.BadZipFile, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("模型 %s 加载失败: %s", model_id, e)
            raise ModelPersistenceError(f"模型加载失败: {e}") from e

    def delete_model(self, model_id: str) -> bool:
        """删除模型"""
        try:
            model_path = self._get_model_path(model_id)
            metadata_path = self._get_metadata_path(model_id)

            deleted = False

            # 删除模型文件
            if model_path.exists():
                model_path.unlink()
                deleted = True

            # 删除元数据文件
            if metadata_path.exists():
                metadata_path.unlink()
                deleted = True

            if deleted:
                logger.info("模型 %s 删除成功", model_id)
            else:
                logger.warning("模型 %s 不存在", model_id)

            return deleted

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("模型 %s 删除失败: %s", model_id, e)
            return False

    def exists(self, model_id: str) -> bool:
        """检查模型是否存在"""
        model_path = self._get_model_path(model_id)
        return model_path.exists()

    def list_models(
        self,
        filter_criteria: JsonDict | None = None,
    ) -> ModelListing:
        """列出所有模型"""
        models: ModelListing = {}
        metadata_dir = self.base_dir / "metadata"

        if not metadata_dir.exists():
            return models

        for metadata_file in metadata_dir.glob("*.json"):
            try:
                with open(metadata_file, encoding="utf-8") as f:
                    metadata = as_json_dict(json.load(f))

                model_id = metadata_file.stem
                model_path = self._get_model_path(model_id)

                # 应用过滤条件
                if filter_criteria:
                    match = True
                    for key, value in filter_criteria.items():
                        if key in metadata and metadata[key] != value:
                            match = False
                            break
                    if not match:
                        continue

                models[model_id] = {
                    "metadata": metadata,
                    "exists": model_path.exists(),
                    "size": model_path.stat().st_size if model_path.exists() else 0,
                }

            except (OSError, JSONDecodeError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.warning("读取模型元数据失败 %s: %s", metadata_file, e)

        return models

    def get_model_metadata(self, model_id: str) -> JsonDict:
        """获取模型元数据"""
        metadata_path = self._get_metadata_path(model_id)

        if not metadata_path.exists():
            raise ModelNotFoundError(f"模型元数据不存在: {model_id}")

        try:
            with open(metadata_path, encoding="utf-8") as f:
                return as_json_dict(json.load(f))
        except (OSError, JSONDecodeError, RuntimeError, TypeError, ValueError) as e:
            logger.error("读取模型元数据失败 %s: %s", model_id, e)
            raise ModelPersistenceError(f"读取模型元数据失败: {e}") from e

    def get_metadata(self, model_id: str) -> JsonDict:
        """获取模型元数据（IModelPersistence 接口实现）"""
        return self.get_model_metadata(model_id)

    def update_metadata(self, model_id: str, metadata: JsonDict) -> None:
        """更新模型元数据（IModelPersistence 接口实现）"""
        metadata_path = self._get_metadata_path(model_id)
        if not metadata_path.exists():
            raise ModelNotFoundError(f"模型元数据不存在: {model_id}")

        temp_path: Path | None = None
        try:
            current = self.get_model_metadata(model_id)
            current.update(metadata)
            current["updated_at"] = datetime.now().isoformat()
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=metadata_path.parent,
                prefix=f".{metadata_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                json.dump(current, f, ensure_ascii=False, indent=2)
                temp_path = Path(f.name)
            temp_path.replace(metadata_path)
        except ModelNotFoundError:
            raise
        except (ModelPersistenceError, OSError, JSONDecodeError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            raise ModelPersistenceError(f"元数据更新失败: {e}") from e
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def get_model_versions(self, base_model_id: str) -> ModelListing:
        """获取模型的所有版本（IModelPersistence 接口实现）"""
        versions: ModelListing = {}
        metadata_dir = self.base_dir / "metadata"
        if not metadata_dir.exists():
            return versions

        pattern = f"{base_model_id}*.json"
        for metadata_file in metadata_dir.glob(pattern):
            model_id = metadata_file.stem
            try:
                versions[model_id] = self.get_model_metadata(model_id)
            except (ModelPersistenceError, ModelNotFoundError, OSError, JSONDecodeError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.warning("读取模型版本元数据失败 %s: %s", metadata_file, e)
        return versions

    def cleanup_old_versions(self, base_model_id: str, keep_count: int = 5) -> int:
        """清理旧版本模型（IModelPersistence 接口实现）"""
        versions = self.get_model_versions(base_model_id)
        if len(versions) <= keep_count:
            return 0

        def _sort_key(item: tuple[str, JsonDict]) -> str:
            meta = item[1]
            # 优先使用 updated_at，其次 created_at；两者皆无则空串
            return str(meta.get("updated_at") or meta.get("created_at") or "")

        sorted_versions = sorted(versions.items(), key=_sort_key, reverse=True)
        deleted_count = 0
        for model_id, _ in sorted_versions[keep_count:]:
            try:
                if self.delete_model(model_id):
                    deleted_count += 1
            except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                logger.warning("清理模型版本 %s 失败: %s", model_id, e)
        return deleted_count


def _resolve_sb3_algo_class(algo_name: str) -> _SB3AlgoClassLike:
    """将元数据中的 algo 字段映射到 stable-baselines3 的算法类。"""
    name = str(algo_name).upper()
    sb3 = import_module("stable_baselines3")

    mapping = {
        "PPO": cast(_SB3AlgoClassLike, sb3.PPO),
        "A2C": cast(_SB3AlgoClassLike, sb3.A2C),
        "DQN": cast(_SB3AlgoClassLike, sb3.DQN),
    }
    if name not in mapping:
        raise ModelPersistenceError(f"unsupported SB3 algo: {algo_name!r}")
    return mapping[name]


def _load_sb3_model_from_path(model_zip_path: Path, algo_name: str) -> object:
    """从磁盘上的 SB3 zip 直接加载模型。"""
    algo_cls = _resolve_sb3_algo_class(algo_name)
    # 固定 device=cpu，避免本地 GPU/驱动差异导致加载失败
    return algo_cls.load(model_zip_path, device="cpu")


def _load_sb3_model_from_bytes(zip_bytes: bytes, algo_name: str) -> object:
    """从内存中的 SB3 zip bytes 加载模型（兼容历史的二次压缩格式）。"""
    algo_cls = _resolve_sb3_algo_class(algo_name)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "model.zip"
        p.write_bytes(zip_bytes)
        return algo_cls.load(p, device="cpu")
