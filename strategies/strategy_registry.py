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
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from share.types.business_types import StrategyStatus, StrategyType
from zinfra.logging import get_logger

logger = get_logger(__name__)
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
    parameters: dict[str, Any] | None = None  # 策略参数
    performance_metrics: dict[str, Any] | None = None  # 性能指标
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

    def _load_registry(self) -> dict[str, Any]:
        """加载注册表数据"""
        try:
            with open(self.registry_path, encoding="utf-8") as f:
                return json.load(f)
        except STRATEGY_REGISTRY_READ_EXCEPTIONS as e:
            logger.error("加载注册表失败: %s", e)
            return {"strategies": {}, "metadata": {"version": "1.0", "total_strategies": 0}}

    def _save_registry(self, registry_data: dict[str, Any]):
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
        registry["strategies"][metadata.strategy_id] = asdict(metadata)
        registry["metadata"]["total_strategies"] = len(registry["strategies"])
        registry["metadata"]["updated_at"] = datetime.now().isoformat()

        self._save_registry(registry)
        logger.info("策略注册成功: %s (%s)", metadata.strategy_id, metadata.name)
        return metadata.strategy_id

    def get_strategy(self, strategy_id: str) -> StrategyMetadata | None:
        """获取策略元数据"""
        registry = self._load_registry()
        strategy_data = registry["strategies"].get(strategy_id)
        if strategy_data:
            return StrategyMetadata(**strategy_data)
        return None

    def update_strategy_status(self, strategy_id: str, status: StrategyStatus) -> bool:
        """更新策略状态"""
        registry = self._load_registry()
        if strategy_id in registry["strategies"]:
            registry["strategies"][strategy_id]["status"] = status.value
            registry["strategies"][strategy_id]["updated_at"] = datetime.now().isoformat()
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
        strategies = []
        for strategy_data in registry["strategies"].values():
            if status and strategy_data["status"] != status.value:
                continue
            if strategy_type and strategy_data["type"] != strategy_type.value:
                continue
            strategies.append(StrategyMetadata(**strategy_data))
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

    def register_generated_strategy(self, strategy_data: dict[str, Any]) -> str:
        """注册自动生成的策略，简化接口
        Args:
            strategy_data: 包含策略信息的参数字典
        Returns:
            策略ID
        """
        metadata = StrategyMetadata(
            strategy_id="",  # 由 register_strategy 生成
            name=strategy_data.get("name", "自动生成策略"),
            description=strategy_data.get("description", ""),
            type=StrategyType.GENERATED.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
            parameters=strategy_data.get("parameters"),
            tags=strategy_data.get("tags"),
        )
        return self.register_strategy(metadata)


# 全局注册表实例
_registry_instance: StrategyRegistry | None = None


def get_registry() -> StrategyRegistry:
    """获取全局策略注册表实例"""
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = StrategyRegistry()
    return _registry_instance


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
