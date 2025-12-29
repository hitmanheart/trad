"""基于文件系统的模型持久化实现

使用PathManager管理路径, 支持模型文件和元数据的统一存储.
"""

import json
import pickle
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from config.path_manager import get_path_manager
from zinfra.logging.log_config import get_logger

from .i_model_persistence import IModelPersistence, ModelNotFoundError, ModelPersistenceError

logger = get_logger(__name__)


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
    ):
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

        logger.info(f"FileSystemModelPersistence初始化完成: {self.base_dir}")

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

    def _get_metadata_path(self, model_id: str) -> Path:
        """获取元数据文件路径"""
        return self.base_dir / "metadata" / f"{model_id}.json"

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

            logger.debug(f"模型 {model_id} 备份完成: {backup_dir}")

        except Exception as e:
            logger.warning(f"模型 {model_id} 备份失败: {e}")

    def _save_compressed_model(self, model: Any, model_path: Path) -> None:
        """保存压缩模型"""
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

        except Exception as e:
            # 清理临时文件
            if temp_pkl_path.exists():
                temp_pkl_path.unlink()
            raise ModelPersistenceError(f"压缩模型保存失败: {e}") from e

    def _load_compressed_model(self, model_path: Path, model_class: type | None = None) -> Any:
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
            if model_class and hasattr(model_class, "load"):
                # 对于支持load方法的模型类
                model = model_class.load(pkl_path.with_suffix(""))
            else:
                # 使用pickle反序列化
                with open(pkl_path, "rb") as f:
                    model = pickle.load(f)  # noqa: S301 # 加载内部保存的可信模型文件
            return model

        except Exception as e:
            raise ModelPersistenceError(f"压缩模型加载失败: {e}") from e
        finally:
            # 清理临时目录
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    def save_model(
        self,
        model: Any,
        model_id: str,
        metadata: dict[str, Any] | None = None,
        **kwargs,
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
            if metadata is None:
                metadata = {}

            # 添加系统元数据
            metadata.update(
                {
                    "model_id": model_id,
                    "created_at": datetime.now().isoformat(),
                    "compressed": self.compress_models,
                    "model_type": type(model).__name__,
                }
            )

            # 保存元数据
            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)

            logger.info(f"模型 {model_id} 保存成功")
            return model_id

        except Exception as e:
            logger.error(f"模型 {model_id} 保存失败: {e}")
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: str, model_class: type | None = None, **kwargs) -> Any:
        """加载模型"""
        try:
            model_path = self._get_model_path(model_id)

            if not model_path.exists():
                raise ModelNotFoundError(f"模型文件不存在: {model_path}")

            # 加载模型
            if self.compress_models:
                model = self._load_compressed_model(model_path, model_class)
            elif model_class and hasattr(model_class, "load"):
                model = model_class.load(model_path.with_suffix(""))
            else:
                with open(model_path, "rb") as f:
                    model = pickle.load(f)  # noqa: S301 # 加载内部保存的可信模型文件

            logger.info(f"模型 {model_id} 加载成功")
            return model

        except ModelNotFoundError:
            raise
        except Exception as e:
            logger.error(f"模型 {model_id} 加载失败: {e}")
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
                logger.info(f"模型 {model_id} 删除成功")
            else:
                logger.warning(f"模型 {model_id} 不存在")

            return deleted

        except Exception as e:
            logger.error(f"模型 {model_id} 删除失败: {e}")
            return False

    def exists(self, model_id: str) -> bool:
        """检查模型是否存在"""
        model_path = self._get_model_path(model_id)
        return model_path.exists()

    def list_models(
        self,
        filter_criteria: dict[str, Any] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """列出所有模型"""
        models: dict[str, dict[str, Any]] = {}
        metadata_dir = self.base_dir / "metadata"

        if not metadata_dir.exists():
            return models

        for metadata_file in metadata_dir.glob("*.json"):
            try:
                with open(metadata_file, encoding="utf-8") as f:
                    metadata = json.load(f)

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

            except Exception as e:
                logger.warning(f"读取模型元数据失败 {metadata_file}: {e}")

        return models

    def get_model_metadata(self, model_id: str) -> dict[str, Any]:
        """获取模型元数据"""
        metadata_path = self._get_metadata_path(model_id)

        if not metadata_path.exists():
            raise ModelNotFoundError(f"模型元数据不存在: {model_id}")

        try:
            with open(metadata_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"读取模型元数据失败 {model_id}: {e}")
            raise ModelPersistenceError(f"读取模型元数据失败: {e}") from e

    def get_metadata(self, model_id: str) -> dict[str, Any]:
        """获取模型元数据（IModelPersistence 接口实现）"""
        return self.get_model_metadata(model_id)

    def update_metadata(self, model_id: str, metadata: dict[str, Any]) -> None:
        """更新模型元数据（IModelPersistence 接口实现）"""
        metadata_path = self._get_metadata_path(model_id)
        if not metadata_path.exists():
            raise ModelNotFoundError(f"模型元数据不存在: {model_id}")

        try:
            current = self.get_model_metadata(model_id)
            current.update(metadata)
            current["updated_at"] = datetime.now().isoformat()
            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(current, f, ensure_ascii=False, indent=2)
        except ModelNotFoundError:
            raise
        except Exception as e:
            raise ModelPersistenceError(f"元数据更新失败: {e}") from e

    def get_model_versions(self, base_model_id: str) -> dict[str, dict[str, Any]]:
        """获取模型的所有版本（IModelPersistence 接口实现）"""
        versions: dict[str, dict[str, Any]] = {}
        metadata_dir = self.base_dir / "metadata"
        if not metadata_dir.exists():
            return versions

        pattern = f"{base_model_id}*.json"
        for metadata_file in metadata_dir.glob(pattern):
            model_id = metadata_file.stem
            try:
                versions[model_id] = self.get_model_metadata(model_id)
            except Exception as e:
                logger.warning(f"读取模型版本元数据失败 {metadata_file}: {e}")
        return versions

    def cleanup_old_versions(self, base_model_id: str, keep_count: int = 5) -> int:
        """清理旧版本模型（IModelPersistence 接口实现）"""
        versions = self.get_model_versions(base_model_id)
        if len(versions) <= keep_count:
            return 0

        def _sort_key(item: tuple[str, dict[str, Any]]) -> str:
            meta = item[1]
            # 优先使用 updated_at，其次 created_at；两者皆无则空串
            return str(meta.get("updated_at") or meta.get("created_at") or "")

        sorted_versions = sorted(versions.items(), key=_sort_key, reverse=True)
        deleted_count = 0
        for model_id, _ in sorted_versions[keep_count:]:
            try:
                if self.delete_model(model_id):
                    deleted_count += 1
            except Exception as e:
                logger.warning(f"清理模型版本 {model_id} 失败: {e}")
        return deleted_count
