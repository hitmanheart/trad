#!/usr/bin/env python3
"""策略注册表模块
作为各种策略，人工/自动生成，其中央档案馆和管理器，追踪策略的生命周期和表现，
以及不同市场环境下的适应度。主要功能包括：
1. 策略注册和查询
2. 生命周期管理
3. 环境适应度追踪
4. 版本管理
5. 支持两级传播和演化
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import cache

from share.types.business_types import StrategyStatus, StrategyType
from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]
STRATEGY_REGISTRY_READ_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
STRATEGY_REGISTRY_WRITE_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
)


def _json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _json_dict_or_none(value: object) -> JsonDict | None:
    return dict(value) if isinstance(value, Mapping) else None


def _float_map_or_none(value: object) -> dict[str, float] | None:
    if not isinstance(value, Mapping):
        return None
    out: dict[str, float] = {}
    for key, item in value.items():
        try:
            out[str(key)] = float(item)
        except STRATEGY_REGISTRY_READ_EXCEPTIONS:
            continue
    return out


def _string_list_or_none(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    return [str(item) for item in value]


def _strategy_map(registry: Mapping[str, object]) -> dict[str, JsonDict]:
    raw = registry.get("strategies")
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): dict(value) for key, value in raw.items() if isinstance(value, Mapping)}


def _strategy_metadata_from_payload(payload: Mapping[str, object]) -> StrategyMetadata:
    return StrategyMetadata(
        strategy_id=str(payload.get("strategy_id", "") or ""),
        name=str(payload.get("name", "") or ""),
        description=str(payload.get("description", "") or ""),
        type=str(payload.get("type", "") or ""),
        status=str(payload.get("status", "") or ""),
        created_at=str(payload.get("created_at", "") or ""),
        updated_at=str(payload.get("updated_at", "") or ""),
        version=str(payload.get("version", "") or ""),
        tags=_string_list_or_none(payload.get("tags")),
        parameters=_json_dict_or_none(payload.get("parameters")),
        performance_metrics=_json_dict_or_none(payload.get("performance_metrics")),
        environment_affinity=_float_map_or_none(payload.get("environment_affinity")),
    )


# 注意：StrategyStatus 和 StrategyType 已迁移到 share.types.business_types
# 此处保留注释以说明迁移情况


@dataclass
class StrategyMetadata:
    """策略元数据结构"""

    strategy_id: str  # 策略唯一标识
    name: str  # 策略名称
    description: str  # 策略描述
    type: str  # 策略类型
    status: str  # 策略状态
    created_at: str  # 创建时间
    updated_at: str  # 更新时间
    version: str  # 版本号
    tags: list[str] | None = None  # 标签列表
    parameters: JsonDict | None = None  # 策略参数
    performance_metrics: JsonDict | None = None  # 性能指标
    environment_affinity: dict[str, float] | None = None  # 环境适应度


class StrategyRegistry:
    """策略注册表核心类"""

    _instance = None

    def __init__(self, registry_path: str | None = None):
        self.registry_path = registry_path or os.path.join(
            os.path.dirname(__file__),
            "strategy_registry.json",
        )
        self._strategies: dict[str, StrategyMetadata] = {}
        self._ensure_registry_exists()
        self._load_registry()

    def _ensure_registry_exists(self):
        """确保注册表文件存在"""
        if not os.path.exists(self.registry_path):
            os.makedirs(os.path.dirname(self.registry_path), exist_ok=True)
            registry_data = {
                "metadata": {
                    "version": "1.0",
                    "total_strategies": 0,
                    "created_at": datetime.now().isoformat(),
                    "updated_at": datetime.now().isoformat(),
                },
                "strategies": {},
            }
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(registry_data, f, indent=2, ensure_ascii=False)

    def _load_registry(self) -> JsonDict:
        """加载注册表数据"""
        try:
            with open(self.registry_path, encoding="utf-8") as f:
                return _json_dict(json.load(f))
        except STRATEGY_REGISTRY_READ_EXCEPTIONS as e:
            logger.error("加载注册表失败: %s", e)
            return {"strategies": {}, "metadata": {"version": "1.0", "total_strategies": 0}}

    def _save_registry(self, registry_data: Mapping[str, object]) -> None:
        """保存注册表数据"""
        try:
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(registry_data, f, indent=2, ensure_ascii=False)
        except STRATEGY_REGISTRY_WRITE_EXCEPTIONS as e:
            logger.error("保存注册表失败: %s", e)
            raise

    def register_strategy(self, metadata: StrategyMetadata) -> str:
        """注册新策略
        Args:
            metadata: 策略元数据
        Returns:
            策略ID
        """
        registry = self._load_registry()

        if not hasattr(metadata, "strategy_id") or not metadata.strategy_id:
            metadata.strategy_id = f"gen_{str(uuid.uuid4())[:8]}"

        metadata.updated_at = datetime.now().isoformat()
        strategies = _strategy_map(registry)
        registry_metadata = _json_dict(registry.get("metadata"))
        strategies[metadata.strategy_id] = asdict(metadata)
        registry_metadata["total_strategies"] = len(strategies)
        registry_metadata["updated_at"] = datetime.now().isoformat()
        registry["strategies"] = strategies
        registry["metadata"] = registry_metadata

        self._save_registry(registry)
        logger.info("策略注册成功: %s (%s)", metadata.strategy_id, metadata.name)
        return metadata.strategy_id

    def get_strategy(self, strategy_id: str) -> StrategyMetadata | None:
        """获取策略元数据"""
        registry = self._load_registry()
        strategy_data = _strategy_map(registry).get(strategy_id)
        if strategy_data:
            return _strategy_metadata_from_payload(strategy_data)
        return None

    def update_strategy_status(self, strategy_id: str, status: StrategyStatus) -> bool:
        """更新策略状态"""
        registry = self._load_registry()
        strategies = _strategy_map(registry)
        if strategy_id in strategies:
            strategies[strategy_id]["status"] = status.value
            strategies[strategy_id]["updated_at"] = datetime.now().isoformat()
            registry["strategies"] = strategies
            self._save_registry(registry)
            logger.info("策略状态更新: %s -> %s", strategy_id, status.value)
            return True
        logger.warning("策略不存在: %s", strategy_id)
        return False

    def list_strategies(
        self,
        status: StrategyStatus | None = None,
        strategy_type: StrategyType | None = None,
    ) -> list[StrategyMetadata]:
        """查询策略列表"""
        registry = self._load_registry()
        strategies: list[StrategyMetadata] = []
        for strategy_data in _strategy_map(registry).values():
            if status and str(strategy_data.get("status", "")) != status.value:
                continue
            if strategy_type and str(strategy_data.get("type", "")) != strategy_type.value:
                continue
            strategies.append(_strategy_metadata_from_payload(strategy_data))
        return strategies

    def get_pending_strategies(self) -> list[StrategyMetadata]:
        """获取待审核策略列表"""
        return self.list_strategies(status=StrategyStatus.PENDING)

    def get_active_strategies(self) -> list[StrategyMetadata]:
        """获取活跃策略列表"""
        return self.list_strategies(status=StrategyStatus.ACTIVE)

    def delete_strategy(self, strategy_id: str) -> bool:
        """删除策略，软删除，标记为RETIRED"""
        return self.update_strategy_status(strategy_id, StrategyStatus.RETIRED)

    def register_generated_strategy(self, strategy_data: Mapping[str, object]) -> str:
        """注册自动生成的策略，简化接口
        Args:
            strategy_data: 包含策略信息的参数字典
        Returns:
            策略ID
        """
        metadata = StrategyMetadata(
            strategy_id="",  # 由 register_strategy 生成
            name=str(strategy_data.get("name", "自动生成策略") or "自动生成策略"),
            description=str(strategy_data.get("description", "") or ""),
            type=StrategyType.GENERATED.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
            parameters=_json_dict(strategy_data.get("parameters")),
            tags=_string_list_or_none(strategy_data.get("tags")),
        )
        return self.register_strategy(metadata)


@cache
def get_registry() -> StrategyRegistry:
    """获取全局策略注册表实例"""
    return StrategyRegistry()


# 便捷API函数
def register_strategy(metadata: StrategyMetadata) -> str:
    """注册策略，便捷API"""
    return get_registry().register_strategy(metadata)


def get_strategy(strategy_id: str) -> StrategyMetadata | None:
    """获取策略，便捷API"""
    return get_registry().get_strategy(strategy_id)


def list_pending_strategies() -> list[StrategyMetadata]:
    """获取待审核策略，便捷API"""
    return get_registry().get_pending_strategies()


def update_strategy_status(strategy_id: str, status: StrategyStatus) -> bool:
    """更新策略状态，便捷API"""
    return get_registry().update_strategy_status(strategy_id, status)


if __name__ == "__main__":
    # 测试代码
    test_metadata = StrategyMetadata(
        strategy_id="",
        name="测试策略",
        description="这是一个测试策略",
        type=StrategyType.EXPERIMENTAL.value,
        status=StrategyStatus.PENDING.value,
        created_at=datetime.now().isoformat(),
        updated_at=datetime.now().isoformat(),
        version="1.0",
        tags=["test", "experimental"],
        parameters={"param1": 1, "param2": "test"},
    )

    strategy_id = register_strategy(test_metadata)
    logger.info("注册测试策略: %s", strategy_id)

    strategy = get_strategy(strategy_id)
    if strategy:
        logger.info("获取策略信息: %s", asdict(strategy))

    update_strategy_status(strategy_id, StrategyStatus.ACTIVE)
    logger.info("更新策略状态为: %s", StrategyStatus.ACTIVE.value)

    pending_strategies = list_pending_strategies()
    logger.info("待审核策略数量: %s", len(pending_strategies))
