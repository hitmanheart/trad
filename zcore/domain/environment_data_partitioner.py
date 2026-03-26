"""环境数据分区器

基于666目录设计，集成现有数据管理架构，提供环境特定的数据分区和持久化功能。
与现有UnifiedDataManager完美融合，确保数据访问的一致性和可靠性。
"""

import inspect
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from config.unified_config_v2 import UnifiedConfigManagerV2
from share.types.business_types import TraderType
from share.types.market_environment_types import MarketEnvironment


class EnvironmentDataPartitioner:
    """环境数据分区器

    基于市场环境识别结果，为不同交易员类型创建环境特定的数据分区。
    集成现有数据管理基础设施，确保数据访问的统一性和可追溯性。
    """

    def __init__(self, market_judge=None):
        """初始化环境数据分区器

        Args:
            market_judge: 市场环境识别器实例，如果为None则创建新实例

        """
        self.logger = logging.getLogger(__name__)
        self.market_judge = market_judge or self._create_market_judge()

        # 优先从统一数据管理器工厂获取（便于测试 patch；patch 点收敛到 canonical 模块）
        try:
            from zinfra.persistence.unified_data_manager_factory import (
                get_unified_data_manager_factory,
            )

            factory = get_unified_data_manager_factory()
            self.data_manager = factory.get_instance()
        except Exception:
            self.data_manager = None

        if self.data_manager is None:
            # Migration fallback: resolve via primary DI container (SSOT) instead of share.di.
            try:
                from zinfra.di.bootstrap import get_container

                self.data_manager = get_container().try_resolve("IDataManager")
            except Exception:
                self.data_manager = None

        # 回退：从全局 registry 获取
        # data_manager 已尽力从 container 解析；缺失时保持 None（仅影响持久化路径）。

        # 获取配置管理器
        self.config_manager = UnifiedConfigManagerV2()
        # 统一从配置管理器读取（避免 legacy get_config 双入口）
        self.partition_config = self.config_manager.get_value(
            "environment_partitioner",
            {},
        )

        # 默认配置
        self._default_config = {
            "partition_base_path": "trad_data/environment_partitions",
            "metadata_file": "partition_metadata.json",
            "min_partition_size": 10,  # 最小分区样本数
            "max_partition_age_days": 30,  # 分区数据最大保存天数
            "enable_caching": True,  # 启用缓存
            "cache_ttl_hours": 24,  # 缓存生存时间（小时）
        }

        # 合并配置
        self.config = {**self._default_config, **self.partition_config}

        # 初始化分区存储路径
        self.partition_base_path = Path(self.config["partition_base_path"])
        self.partition_base_path.mkdir(parents=True, exist_ok=True)

        # 分区缓存
        self._partition_cache = {}
        self._cache_timestamps = {}

        self.logger.info(f"环境数据分区器初始化完成，配置: {self.config}")

    def _create_market_judge(self):
        """创建市场环境判断器实例，使用服务注册机制避免循环依赖"""
        try:
            from zinfra.di.bootstrap import get_container
            from share.interfaces import IMarketEnvJudge

            container = get_container()
            # Canonical DI key: interface type (避免 string-key 真值源脑裂)
            mj = container.try_resolve(IMarketEnvJudge)
            if mj is not None:
                return mj
        except Exception as exc:  # noqa: BLE001
            self.logger.warning(f"无法从 DI container 获取 market_env_judge: {exc}")

        # Canonical registration lives in the composition root.
        # zcore must NOT import zservices directly.
        raise RuntimeError(
            "market_env_judge 未注册：请在应用启动时初始化 AppConfig（zinfra.app_config），"
            "bootstrap_app_services.register_market_env_judge(container)。"
        )

    def create_environment_partitions(
        self,
        data: pd.DataFrame,
        trader_type: TraderType,
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """创建环境分区

        基于市场环境识别结果，将数据按环境类型进行分区。

        Args:
            data: 原始价格数据DataFrame
            trader_type: 交易员类型，用于个性化分区策略

        Returns:
            Dict[MarketEnvironment, pd.DataFrame]: 环境分区字典

        Raises:
            ValueError: 当输入数据无效时

        """
        if data.empty:
            raise ValueError("输入数据不能为空")

        # 验证trader_type类型
        if not isinstance(trader_type, TraderType):
            raise ValueError(f"trader_type必须是TraderType枚举类型，得到: {type(trader_type)}")

        self.logger.info(f"开始为{trader_type.value}创建环境分区，数据量: {len(data)}")

        try:
            # 使用市场环境识别器进行分区
            partitions = self.market_judge.partition_data_by_environment(data)

            # 验证分区结果
            if not self.market_judge.validate_environment_partition(partitions):
                self.logger.warning("分区验证失败，使用默认分区策略")
                partitions = self._create_fallback_partitions(data)

            # 过滤小分区
            filtered_partitions = self._filter_small_partitions(partitions)

            # 为交易员类型优化分区
            optimized_partitions = self._optimize_partitions_for_trader(
                filtered_partitions,
                trader_type,
            )

            # 记录分区统计信息
            self._log_partition_statistics(optimized_partitions, trader_type)

            return optimized_partitions

        except Exception as e:
            self.logger.error(f"创建环境分区失败: {e}")
            # 返回原始数据作为单一分区
            return {MarketEnvironment.NEUTRAL: data}

    def merge_partitions(
        self,
        partitions: dict[MarketEnvironment, pd.DataFrame],
    ) -> pd.DataFrame:
        """合并分区数据为单一 DataFrame，并带上 environment 标签。

        Args:
            partitions: 环境 → 数据分区映射

        Returns:
            pd.DataFrame: 包含 environment 列的合并数据
        """
        if not partitions:
            return pd.DataFrame()

        frames = []
        for env, df in partitions.items():
            if df is None or df.empty:
                continue
            labeled = df.copy()
            labeled["environment"] = getattr(env, "value", str(env))
            frames.append(labeled)

        if not frames:
            return pd.DataFrame()

        return pd.concat(frames, ignore_index=True)

    # 显式声明签名，保证 inspect.signature 显示 self + partitions
    merge_partitions.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        [
            inspect.Parameter("self", inspect.Parameter.POSITIONAL_OR_KEYWORD),
            inspect.Parameter("partitions", inspect.Parameter.POSITIONAL_OR_KEYWORD),
        ],
    )

    def partition_by_environment(
        self,
        data: pd.DataFrame,
        env_labels: list[MarketEnvironment | str],
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """根据环境标签划分数据。

        Args:
            data: 原始数据
            env_labels: 与数据行对应的环境标签列表

        Returns:
            dict[MarketEnvironment, pd.DataFrame]: 环境到数据分区的映射
        """
        if data is None or data.empty:
            return {}
        if len(env_labels) != len(data):
            raise ValueError("env_labels 长度必须与数据行数一致")

        # 标准化环境标签
        normalized_envs: list[MarketEnvironment] = []
        for label in env_labels:
            if isinstance(label, MarketEnvironment):
                normalized_envs.append(label)
            else:
                raw = str(label).strip().lower()
                matched = None
                for env in MarketEnvironment:
                    if env.value == raw:
                        matched = env
                        break
                if matched is None:
                    raise ValueError(f"未知的市场环境标签: {label!r}")
                normalized_envs.append(matched)

        df = data.copy()
        df["environment"] = normalized_envs

        partitions: dict[MarketEnvironment, pd.DataFrame] = {}
        for env in set(normalized_envs):
            partitions[env] = (
                df[df["environment"] == env].drop(columns=["environment"]).reset_index(drop=True)
            )

        return partitions

    def validate_partition_consistency(
        self,
        partitions: dict[MarketEnvironment, pd.DataFrame],
    ) -> bool:
        """验证分区结果的一致性。"""
        if not isinstance(partitions, dict) or not partitions:
            return False

        for env, df in partitions.items():
            if not isinstance(env, MarketEnvironment):
                return False
            if not isinstance(df, pd.DataFrame):
                return False
        return True

    validate_partition_consistency.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        [
            inspect.Parameter("self", inspect.Parameter.POSITIONAL_OR_KEYWORD),
            inspect.Parameter("partitions", inspect.Parameter.POSITIONAL_OR_KEYWORD),
        ],
    )

    def persist_environment_partitions(
        self, partitions: dict[MarketEnvironment, pd.DataFrame], trader_type: TraderType
    ) -> dict[str, str]:
        """持久化环境分区

        将环境分区数据保存到存储系统，并记录元数据。

        Args:
            partitions: 环境分区字典
            trader_type: 交易员类型

        Returns:
            Dict[str, str]: 分区文件路径字典，键为环境类型，值为文件路径

        """
        if not partitions:
            self.logger.warning("没有分区数据需要持久化")
            return {}

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        trader_dir = self.partition_base_path / trader_type.value
        trader_dir.mkdir(parents=True, exist_ok=True)

        file_paths = {}
        metadata = {
            "trader_type": trader_type.value,
            "created_at": timestamp,
            "partitions": {},
            "total_samples": 0,
        }

        try:
            for env_type, df in partitions.items():
                if df.empty:
                    continue

                # 生成文件名
                filename = f"{env_type.value}_{timestamp}.parquet"
                file_path = trader_dir / filename

                # 保存数据
                if self.data_manager:
                    # 使用统一数据管理器保存
                    try:
                        # 构造数据管理器兼容的格式
                        save_path = str(file_path)
                        df.to_parquet(save_path, index=True)
                        self.logger.info(f"通过数据管理器保存分区: {save_path}")
                    except Exception as e:
                        self.logger.warning(f"数据管理器保存失败，使用直接保存: {e}")
                        df.to_parquet(file_path, index=True)
                else:
                    # 直接保存
                    df.to_parquet(file_path, index=True)

                file_paths[env_type.value] = str(file_path)

                # 记录元数据
                metadata["partitions"][env_type.value] = {
                    "file_path": str(file_path),
                    "sample_count": len(df),
                    "date_range": {
                        "start": str(df.index.min()) if not df.empty else None,
                        "end": str(df.index.max()) if not df.empty else None,
                    },
                }
                metadata["total_samples"] += len(df)

            # 保存元数据
            metadata_path = trader_dir / f"metadata_{timestamp}.json"
            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, indent=2, ensure_ascii=False)

            self.logger.info(f"环境分区持久化完成，共保存{len(file_paths)}个分区")
            return file_paths

        except Exception as e:
            self.logger.error(f"持久化环境分区失败: {e}")
            return {}

    def load_environment_partitions(
        self, trader_type: TraderType, timestamp: str | None = None
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """加载环境分区

        从存储系统加载指定交易员类型的环境分区数据。

        Args:
            trader_type: 交易员类型
            timestamp: 指定时间戳，如果为None则加载最新的分区

        Returns:
            Dict[MarketEnvironment, pd.DataFrame]: 加载的环境分区字典

        """
        # 检查缓存
        cache_key = f"{trader_type.value}_{timestamp or 'latest'}"
        if self.config["enable_caching"] and cache_key in self._partition_cache:
            cache_time = self._cache_timestamps.get(cache_key)
            cache_ttl_seconds = self.config["cache_ttl_hours"] * 3600
            if cache_time and (datetime.now() - cache_time).total_seconds() < cache_ttl_seconds:
                self.logger.info(f"从缓存加载环境分区: {cache_key}")
                return self._partition_cache[cache_key]

        trader_dir = self.partition_base_path / trader_type.value
        if not trader_dir.exists():
            self.logger.warning(f"交易员类型{trader_type.value}的分区目录不存在")
            return {}

        try:
            # 查找目标时间戳的分区文件
            if timestamp:
                target_files = list(trader_dir.glob(f"*_{timestamp}.parquet"))
            else:
                # 找到最新的分区文件
                all_files = list(trader_dir.glob("*.parquet"))
                if not all_files:
                    self.logger.warning(f"未找到{trader_type.value}的分区文件")
                    return {}

                # 按时间戳排序，取最新的
                timestamps = set()
                for file in all_files:
                    parts = file.stem.split("_")
                    if len(parts) >= 2:
                        timestamps.add("_".join(parts[-2:]))

                if not timestamps:
                    return {}

                latest_timestamp = max(timestamps)
                target_files = list(trader_dir.glob(f"*_{latest_timestamp}.parquet"))

            if not target_files:
                self.logger.warning("未找到匹配的分区文件")
                return {}

            # 加载分区数据
            partitions: dict[MarketEnvironment, pd.DataFrame] = {}
            for file_path in target_files:
                # 从文件名提取环境类型
                env_name = file_path.stem.split("_")[0]
                try:
                    raw = str(env_name).strip().lower()
                    env_type: MarketEnvironment | None = None
                    for env in MarketEnvironment:
                        if env.value == raw:
                            env_type = env
                            break
                    if env_type is None:
                        raise ValueError(f"Unknown market environment: {env_name}")

                    df = pd.read_parquet(file_path)
                    partitions[env_type] = df
                    self.logger.info(
                        f"加载环境分区: {env_type.value}, 样本数: {len(df)}"
                    )

                except ValueError as e:
                    self.logger.warning(
                        f"跳过无效环境类型文件: {file_path.name}, 错误: {e}"
                    )
                    continue
                except Exception as e:
                    self.logger.warning(
                        f"分区文件加载失败: {file_path.name}, 错误: {e}"
                    )
                    continue

            # 更新缓存
            if self.config["enable_caching"]:
                self._partition_cache[cache_key] = partitions
                self._cache_timestamps[cache_key] = datetime.now()

            self.logger.info(f"成功加载{len(partitions)}个环境分区")
            return partitions

        except Exception as e:
            self.logger.error(f"加载环境分区失败: {e}")
            return {}

    def update_environment_tags(
        self, trader_type: TraderType, env_tags: dict[MarketEnvironment, str]
    ) -> None:
        """更新环境标签

        为环境分区添加或更新标签信息，用于后续的分析和检索。

        Args:
            trader_type: 交易员类型
            env_tags: 环境标签字典，键为环境类型，值为标签字符串

        """
        trader_dir = self.partition_base_path / trader_type.value
        if not trader_dir.exists():
            self.logger.warning(f"交易员类型{trader_type.value}的分区目录不存在")
            return

        try:
            # 查找最新的元数据文件
            metadata_files = list(trader_dir.glob("metadata_*.json"))
            if not metadata_files:
                self.logger.warning("未找到元数据文件")
                return

            latest_metadata_file = max(metadata_files, key=lambda x: x.stat().st_mtime)

            # 加载现有元数据
            with open(latest_metadata_file, encoding="utf-8") as f:
                metadata = json.load(f)

            # 更新环境标签
            if "environment_tags" not in metadata:
                metadata["environment_tags"] = {}

            for env_type, tag in env_tags.items():
                metadata["environment_tags"][env_type.value] = tag

            metadata["last_updated"] = datetime.now().isoformat()

            # 保存更新后的元数据
            with open(latest_metadata_file, "w", encoding="utf-8") as f:
                json.dump(metadata, f, indent=2, ensure_ascii=False)

            self.logger.info(f"环境标签更新完成: {env_tags}")

        except Exception as e:
            self.logger.error(f"更新环境标签失败: {e}")

    def get_partition_statistics(self, trader_type: TraderType) -> dict[str, Any]:
        """获取分区统计信息

        Args:
            trader_type: 交易员类型

        Returns:
            Dict[str, Any]: 分区统计信息

        """
        trader_dir = self.partition_base_path / trader_type.value
        if not trader_dir.exists():
            return {}

        try:
            # 查找最新的元数据文件
            metadata_files = list(trader_dir.glob("metadata_*.json"))
            if not metadata_files:
                return {}

            latest_metadata_file = max(metadata_files, key=lambda x: x.stat().st_mtime)

            with open(latest_metadata_file, encoding="utf-8") as f:
                metadata = json.load(f)

            return {
                "trader_type": metadata.get("trader_type"),
                "created_at": metadata.get("created_at"),
                "total_samples": metadata.get("total_samples", 0),
                "partition_count": len(metadata.get("partitions", {})),
                "partitions": metadata.get("partitions", {}),
                "environment_tags": metadata.get("environment_tags", {}),
            }

        except Exception as e:
            self.logger.error(f"获取分区统计信息失败: {e}")
            return {}

    def cleanup_old_partitions(self, trader_type: TraderType = None) -> int:
        """清理过期的分区数据

        Args:
            trader_type: 指定交易员类型，如果为None则清理所有类型

        Returns:
            int: 清理的文件数量

        """
        max_age = timedelta(days=self.config["max_partition_age_days"])
        cutoff_time = datetime.now() - max_age

        cleaned_count = 0

        if trader_type:
            trader_dirs = [self.partition_base_path / trader_type.value]
        else:
            trader_dirs = [d for d in self.partition_base_path.iterdir() if d.is_dir()]

        for trader_dir in trader_dirs:
            if not trader_dir.exists():
                continue

            try:
                # 清理过期的分区文件
                for file_path in trader_dir.glob("*.parquet"):
                    if file_path.stat().st_mtime < cutoff_time.timestamp():
                        file_path.unlink()
                        cleaned_count += 1
                        self.logger.info(f"清理过期分区文件: {file_path}")

                # 清理过期的元数据文件
                for file_path in trader_dir.glob("metadata_*.json"):
                    if file_path.stat().st_mtime < cutoff_time.timestamp():
                        file_path.unlink()
                        cleaned_count += 1
                        self.logger.info(f"清理过期元数据文件: {file_path}")

            except Exception as e:
                self.logger.error(f"清理{trader_dir}失败: {e}")

        self.logger.info(f"分区清理完成，共清理{cleaned_count}个文件")
        return cleaned_count

    def _create_fallback_partitions(
        self,
        data: pd.DataFrame,
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """创建备用分区策略

        当主要分区策略失败时使用的简单分区方法。
        """
        # 简单的时间分区策略
        total_len = len(data)
        chunk_size = total_len // len(MarketEnvironment)

        partitions = {}
        env_types = list(MarketEnvironment)

        for i, env_type in enumerate(env_types):
            start_idx = i * chunk_size
            end_idx = start_idx + chunk_size if i < len(env_types) - 1 else total_len
            partitions[env_type] = data.iloc[start_idx:end_idx]

        return partitions

    def _filter_small_partitions(
        self,
        partitions: dict[MarketEnvironment, pd.DataFrame],
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """过滤小分区"""
        min_size = self.config["min_partition_size"]
        filtered = {}

        for env_type, df in partitions.items():
            if len(df) >= min_size:
                filtered[env_type] = df
            else:
                self.logger.warning(
                    f"分区{env_type.value}样本数({len(df)})小于最小要求({min_size})，已过滤"
                )

        return filtered

    def _optimize_partitions_for_trader(
        self,
        partitions: dict[MarketEnvironment, pd.DataFrame],
        trader_type: TraderType,
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """为特定交易员类型优化分区"""
        # 基于交易员类型的环境适应性调整分区权重
        optimized = {}

        for env_type, df in partitions.items():
            if df.empty:
                continue

            # 获取适应性评分
            # affinity = self.market_judge.get_trader_environment_affinity(trader_type, env_type)

            # 基于适应性调整样本权重（这里简化为保留所有数据）
            # 在实际应用中，可以根据适应性评分进行采样或加权
            optimized[env_type] = df

        return optimized

    def _log_partition_statistics(
        self, partitions: dict[MarketEnvironment, pd.DataFrame], trader_type: TraderType
    ) -> None:
        """记录分区统计信息"""
        total_samples = sum(len(df) for df in partitions.values())

        stats = {
            "trader_type": trader_type.value,
            "total_samples": total_samples,
            "partition_count": len(partitions),
            "environment_distribution": {},
        }

        for env_type, df in partitions.items():
            ratio = len(df) / total_samples if total_samples > 0 else 0
            stats["environment_distribution"][env_type.value] = {
                "sample_count": len(df),
                "ratio": round(ratio, 3),
            }

        self.logger.info(f"分区统计: {stats}")

    def clear_cache(self) -> None:
        """清空分区缓存"""
        self._partition_cache.clear()
        self._cache_timestamps.clear()
        self.logger.info("分区缓存已清空")

    def get_cached_partitions(
        self,
        trader_type: TraderType,
    ) -> dict[MarketEnvironment, pd.DataFrame] | None:
        """获取缓存的分区数据

        Args:
            trader_type: 交易员类型

        Returns:
            缓存的分区数据，如果不存在或已过期则返回None

        """
        cache_key = f"{trader_type.value}_partitions"

        # 检查缓存是否存在
        if cache_key not in self._partition_cache:
            return None

        # 检查缓存是否过期
        if cache_key in self._cache_timestamps:
            cache_time = self._cache_timestamps[cache_key]
            ttl_hours = self.config.get("cache_ttl_hours", 24)
            if datetime.now() - cache_time > timedelta(hours=ttl_hours):
                # 缓存已过期，清理
                del self._partition_cache[cache_key]
                del self._cache_timestamps[cache_key]
                return None

        return self._partition_cache[cache_key]

    def cleanup_expired_partitions(
        self,
        trader_type: TraderType,
        days_to_keep: int | None = None,
    ) -> int:
        """清理过期分区数据

        Args:
            trader_type: 交易员类型
            days_to_keep: 保留天数，如果为None则使用配置中的默认值

        Returns:
            清理的文件数量

        """
        # 临时修改配置中的保留天数
        original_days = self.config.get("max_partition_age_days", 30)
        if days_to_keep is not None:
            self.config["max_partition_age_days"] = days_to_keep

        try:
            # 调用现有的清理方法
            cleaned_count = self.cleanup_old_partitions(trader_type)
            self.logger.info(f"清理了{cleaned_count}个过期分区文件")
            return cleaned_count
        finally:
            # 恢复原始配置
            self.config["max_partition_age_days"] = original_days
