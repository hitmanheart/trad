#!/usr/bin/env python3
"""
策略注册表模块

作为所有策略（人工/自动生成）的中央档案库，统一管理策略的元数据、版本、状态
以及环境亲和度。支持策略的生命周期管理，从注册到退役的完整流程。

主要功能：
1. 策略注册与发现
2. 状态生命周期管理
3. 环境亲和度追踪
4. 版本控制
5. 与两级优化引擎集成
"""

import json
import os
import uuid

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class StrategyStatus(Enum):
    """策略生命周期状态"""

    PENDING_VALIDATION = "PENDING_VALIDATION"  # 待验证
    ACTIVE = "ACTIVE"  # 活跃使用中
    PAUSED = "PAUSED"  # 暂停使用
    RETIRED = "RETIRED"  # 已退役
    FAILED = "FAILED"  # 验证失败


class StrategyType(Enum):
    """策略类型"""

    STANDARD = "standard"  # 标准策略
    GENERATED = "generated"  # 自动生成策略
    EXPERT = "expert"  # 环境专家策略
    CUSTOM = "custom"  # 自定义策略


@dataclass
class StrategyMetadata:
    """策略元数据结构"""

    strategy_id: str
    name: str
    description: str
    type: str
    module: str
    class_name: str
    parameters: Dict[str, Any]
    performance_metrics: Optional[Dict[str, float]] = None
    env_affinity: Optional[Dict[str, float]] = None  # 环境亲和度
    created_at: str = ""
    updated_at: str = ""
    version: int = 1
    author: str = "autogen"
    status: str = StrategyStatus.PENDING_VALIDATION.value
    tags: List[str] = None

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = self.created_at
        if self.tags is None:
            self.tags = []


class StrategyRegistry:
    """策略注册表核心类"""

    def __init__(self, registry_path: Optional[str] = None):
        """
        初始化策略注册表

        Args:
            registry_path: 注册表文件路径，默认使用项目配置
        """
        if registry_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self.registry_path = os.path.join(project_root, "config", "strategy_registry.json")
        else:
            self.registry_path = registry_path

        self._ensure_registry_exists()
        logger.info(f"策略注册表初始化完成: {self.registry_path}")

    def _ensure_registry_exists(self):
        """确保注册表文件存在"""
        if not os.path.exists(self.registry_path):
            os.makedirs(os.path.dirname(self.registry_path), exist_ok=True)
            initial_registry = {
                "strategies": {},
                "metadata": {"version": "1.0", "created_at": datetime.now().isoformat(), "total_strategies": 0},
            }
            self._save_registry(initial_registry)
            logger.info(f"创建新的策略注册表: {self.registry_path}")

    def _load_registry(self) -> Dict[str, Any]:
        """加载注册表数据"""
        try:
            with open(self.registry_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载注册表失败: {e}")
            return {"strategies": {}, "metadata": {"version": "1.0", "total_strategies": 0}}

    def _save_registry(self, registry_data: Dict[str, Any]):
        """保存注册表数据"""
        try:
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(registry_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"保存注册表失败: {e}")
            raise

    def register_strategy(self, metadata: StrategyMetadata) -> str:
        """
        注册新策略

        Args:
            metadata: 策略元数据

        Returns:
            策略ID
        """
        registry = self._load_registry()

        # 生成策略ID（如果未提供）
        if not metadata.strategy_id:
            metadata.strategy_id = f"gen_{str(uuid.uuid4())[:8]}"

        # 更新元数据
        metadata.updated_at = datetime.now().isoformat()

        # 添加到注册表
        registry["strategies"][metadata.strategy_id] = asdict(metadata)
        registry["metadata"]["total_strategies"] = len(registry["strategies"])
        registry["metadata"]["updated_at"] = datetime.now().isoformat()

        self._save_registry(registry)

        logger.info(f"策略注册成功: {metadata.strategy_id} ({metadata.name})")
        return metadata.strategy_id

    def get_strategy(self, strategy_id: str) -> Optional[StrategyMetadata]:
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
            logger.info(f"策略状态更新: {strategy_id} -> {status.value}")
            return True

        logger.warning(f"策略不存在: {strategy_id}")
        return False

    def list_strategies(
        self, status: Optional[StrategyStatus] = None, strategy_type: Optional[StrategyType] = None
    ) -> List[StrategyMetadata]:
        """列出策略列表"""
        registry = self._load_registry()
        strategies = []

        for strategy_data in registry["strategies"].values():
            if status and strategy_data["status"] != status.value:
                continue
            if strategy_type and strategy_data["type"] != strategy_type.value:
                continue
            strategies.append(StrategyMetadata(**strategy_data))

        return strategies

    def get_pending_strategies(self) -> List[StrategyMetadata]:
        """获取待验证的策略列表"""
        return self.list_strategies(status=StrategyStatus.PENDING_VALIDATION)

    def get_active_strategies(self) -> List[StrategyMetadata]:
        """获取活跃的策略列表"""
        return self.list_strategies(status=StrategyStatus.ACTIVE)

    def delete_strategy(self, strategy_id: str) -> bool:
        """删除策略（软删除，标记为RETIRED）"""
        return self.update_strategy_status(strategy_id, StrategyStatus.RETIRED)

    def register_generated_strategy(self, strategy_data: Dict[str, Any]) -> str:
        """
        注册自动生成的策略（简化接口）

        Args:
            strategy_data: 包含策略信息的数据字典

        Returns:
            策略ID
        """
        metadata = StrategyMetadata(
            strategy_id=strategy_data.get("strategy_id", ""),
            name=strategy_data.get("name", f"Generated_{datetime.now().strftime('%Y%m%d_%H%M%S')}"),
            description=strategy_data.get("description", "Auto-generated strategy"),
            type=StrategyType.GENERATED.value,
            module=strategy_data.get("module", "strategies.generated_strategy"),
            class_name=strategy_data.get("class_name", "GeneratedStrategy"),
            parameters=strategy_data.get("parameters", {}),
            performance_metrics=strategy_data.get("performance_metrics"),
            env_affinity=strategy_data.get("env_affinity"),
            author="autogen",
        )

        return self.register_strategy(metadata)


# 全局注册表实例
_registry_instance = None


def get_registry() -> StrategyRegistry:
    """获取全局策略注册表实例"""
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = StrategyRegistry()
    return _registry_instance


# 便捷的API函数
def register_strategy(metadata: StrategyMetadata) -> str:
    """注册策略（便捷API）"""
    return get_registry().register_strategy(metadata)


def get_strategy(strategy_id: str) -> Optional[StrategyMetadata]:
    """获取策略（便捷API）"""
    return get_registry().get_strategy(strategy_id)


def list_pending_strategies() -> List[StrategyMetadata]:
    """获取待验证策略（便捷API）"""
    return get_registry().get_pending_strategies()


def update_strategy_status(strategy_id: str, status: StrategyStatus) -> bool:
    """更新策略状态（便捷API）"""
    return get_registry().update_strategy_status(strategy_id, status)


if __name__ == "__main__":
    # 测试代码
    registry = get_registry()

    # 注册测试策略
    test_strategy = StrategyMetadata(
        name="TestStrategy",
        description="A test strategy for registry",
        type=StrategyType.STANDARD.value,
        module="strategies.test",
        class_name="TestStrategy",
        parameters={"param1": 10, "param2": 20},
        performance_metrics={"sharpe": 1.5, "max_drawdown": 0.1},
    )

    strategy_id = registry.register_strategy(test_strategy)
    print(f"注册测试策略: {strategy_id}")

    # 获取策略
    retrieved = registry.get_strategy(strategy_id)
    print(f"检索策略: {retrieved.name}")

    # 更新状态
    registry.update_strategy_status(strategy_id, StrategyStatus.ACTIVE)

    # 列出活跃策略
    active_strategies = registry.get_active_strategies()
    print(f"活跃策略数量: {len(active_strategies)}")
