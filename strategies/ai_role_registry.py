"""AI角色注册中心

统一管理系统中所有AI角色的注册、发现和元数据管理。
解决AI角色分散、难以发现、缺乏元数据等问题。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class AIRoleType(Enum):
    """AI角色类型枚举"""

    TRADER = "trader"  # 交易员
    ANALYZER = "analyzer"  # 分析师
    SELECTOR = "selector"  # 选择器
    MANAGER = "manager"  # 管理器
    ARBITRATOR = "arbitrator"  # 仲裁者
    OPTIMIZER = "optimizer"  # 优化器


class AIRoleStatus(Enum):
    """AI角色状态枚举"""

    ACTIVE = "active"  # 活跃
    INACTIVE = "inactive"  # 非活跃
    DEPRECATED = "deprecated"  # 已废弃
    EXPERIMENTAL = "experimental"  # 实验性


@dataclass
class AIRoleMetadata:
    """AI角色元数据"""

    name: str  # 角色名称
    role_type: AIRoleType  # 角色类型
    description: str  # 角色描述
    implementation_file: str  # 实现文件路径
    class_name: str  # 类名
    version: str = "1.0.0"  # 版本号
    status: AIRoleStatus = AIRoleStatus.ACTIVE  # 状态
    capabilities: list[str] = field(default_factory=list)  # 能力列表
    data_requirements: list[str] = field(default_factory=list)  # 数据需求
    evolution_support: bool = False  # 是否支持进化
    ml_enabled: bool = False  # 是否启用机器学习
    dependencies: list[str] = field(default_factory=list)  # 依赖项
    created_at: datetime = field(default_factory=datetime.now)  # 创建时间
    updated_at: datetime = field(default_factory=datetime.now)  # 更新时间
    tags: list[str] = field(default_factory=list)  # 标签
    config_schema: dict[str, Any] | None = None  # 配置模式

    def __post_init__(self):
        """后处理：确保类型正确"""
        if isinstance(self.role_type, str):
            self.role_type = AIRoleType(self.role_type)
        if isinstance(self.status, str):
            self.status = AIRoleStatus(self.status)


class AIRoleRegistry:
    """AI角色注册中心

    提供AI角色的统一注册、发现、管理功能。
    支持角色元数据管理、版本控制、依赖关系等。
    """

    _instance: AIRoleRegistry | None = None
    _roles: dict[str, AIRoleMetadata] = {}

    def __new__(cls) -> AIRoleRegistry:
        """单例模式"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化注册中心"""
        if not hasattr(self, "_initialized"):
            self._initialized = True
            self._load_builtin_roles()
            logger.info("AI角色注册中心已初始化")

    def register(self, metadata: AIRoleMetadata) -> bool:
        """注册AI角色

        Args:
            metadata: AI角色元数据

        Returns:
            bool: 注册是否成功
        """
        try:
            # 验证元数据
            if not self._validate_metadata(metadata):
                return False

            # 检查是否已存在
            if metadata.name in self._roles:
                logger.warning(f"AI角色 {metadata.name} 已存在，将覆盖")

            # 更新时间戳
            metadata.updated_at = datetime.now()

            # 注册角色
            self._roles[metadata.name] = metadata
            logger.info(f"AI角色 {metadata.name} 注册成功")
            return True

        except Exception as e:
            logger.error(f"注册AI角色 {metadata.name} 失败: {e}")
            return False

    def unregister(self, name: str) -> bool:
        """注销AI角色

        Args:
            name: 角色名称

        Returns:
            bool: 注销是否成功
        """
        try:
            if name in self._roles:
                del self._roles[name]
                logger.info(f"AI角色 {name} 已注销")
                return True
            else:
                logger.warning(f"AI角色 {name} 不存在")
                return False
        except Exception as e:
            logger.error(f"注销AI角色 {name} 失败: {e}")
            return False

    def get_role(self, name: str) -> AIRoleMetadata | None:
        """获取AI角色元数据

        Args:
            name: 角色名称

        Returns:
            Optional[AIRoleMetadata]: 角色元数据，不存在则返回None
        """
        return self._roles.get(name)

    def get_all_roles(self) -> dict[str, AIRoleMetadata]:
        """获取所有AI角色

        Returns:
            Dict[str, AIRoleMetadata]: 所有角色的元数据
        """
        return self._roles.copy()

    def get_roles_by_type(self, role_type: AIRoleType | str) -> list[AIRoleMetadata]:
        """按类型获取AI角色

        Args:
            role_type: 角色类型

        Returns:
            List[AIRoleMetadata]: 指定类型的角色列表
        """
        if isinstance(role_type, str):
            role_type = AIRoleType(role_type)

        return [role for role in self._roles.values() if role.role_type == role_type]

    def get_roles_by_status(self, status: AIRoleStatus | str) -> list[AIRoleMetadata]:
        """按状态获取AI角色

        Args:
            status: 角色状态

        Returns:
            List[AIRoleMetadata]: 指定状态的角色列表
        """
        if isinstance(status, str):
            status = AIRoleStatus(status)

        return [role for role in self._roles.values() if role.status == status]

    def search_roles(self, **criteria) -> list[AIRoleMetadata]:
        """搜索AI角色

        Args:
            **criteria: 搜索条件（支持name, role_type, status, capabilities, tags等）

        Returns:
            List[AIRoleMetadata]: 匹配的角色列表
        """
        results = []

        for role in self._roles.values():
            match = True

            # 检查各种条件
            for key, value in criteria.items():
                if key == "name" and value.lower() not in role.name.lower():
                    match = False
                    break
                elif key == "role_type" and role.role_type != value:
                    match = False
                    break
                elif key == "status" and role.status != value:
                    match = False
                    break
                elif key == "capabilities" and not any(cap in role.capabilities for cap in value):
                    match = False
                    break
                elif key == "tags" and not any(tag in role.tags for tag in value):
                    match = False
                    break
                elif key == "ml_enabled" and role.ml_enabled != value:
                    match = False
                    break
                elif key == "evolution_support" and role.evolution_support != value:
                    match = False
                    break

            if match:
                results.append(role)

        return results

    def get_registry_summary(self) -> dict[str, Any]:
        """获取注册中心摘要

        Returns:
            Dict[str, Any]: 注册中心统计信息
        """
        total_roles = len(self._roles)
        type_counts = {}
        status_counts = {}

        for role in self._roles.values():
            # 统计类型
            type_name = role.role_type.value
            type_counts[type_name] = type_counts.get(type_name, 0) + 1

            # 统计状态
            status_name = role.status.value
            status_counts[status_name] = status_counts.get(status_name, 0) + 1

        ml_enabled_count = len([r for r in self._roles.values() if r.ml_enabled])
        evolution_count = len([r for r in self._roles.values() if r.evolution_support])
        last_updated = max([r.updated_at for r in self._roles.values()]) if self._roles else None

        return {
            "total_roles": total_roles,
            "type_distribution": type_counts,
            "status_distribution": status_counts,
            "ml_enabled_count": ml_enabled_count,
            "evolution_support_count": evolution_count,
            "last_updated": last_updated,
        }

    def _validate_metadata(self, metadata: AIRoleMetadata) -> bool:
        """验证AI角色元数据

        Args:
            metadata: 角色元数据

        Returns:
            bool: 验证是否通过
        """
        try:
            # 必填字段检查
            if not metadata.name or not metadata.name.strip():
                logger.error("角色名称不能为空")
                return False

            if not metadata.description or not metadata.description.strip():
                logger.error("角色描述不能为空")
                return False

            if not metadata.implementation_file or not metadata.implementation_file.strip():
                logger.error("实现文件路径不能为空")
                return False

            if not metadata.class_name or not metadata.class_name.strip():
                logger.error("类名不能为空")
                return False

            # 类型检查
            if not isinstance(metadata.role_type, AIRoleType):
                logger.error("角色类型必须是AIRoleType枚举")
                return False

            if not isinstance(metadata.status, AIRoleStatus):
                logger.error("角色状态必须是AIRoleStatus枚举")
                return False

            return True

        except Exception as e:
            logger.error(f"验证元数据失败: {e}")
            return False

    def _load_builtin_roles(self):
        """加载内置AI角色"""
        try:
            # 注册现有的AI角色
            builtin_roles = [
                # 交易员角色
                AIRoleMetadata(
                    name="StableTrader",
                    role_type=AIRoleType.TRADER,
                    description="稳健型交易者，注重风险控制和长期稳定收益",
                    implementation_file="strategies/ai_traders/trader_stable.py",
                    class_name="StableTrader",
                    capabilities=["基本面分析", "技术面分析", "新闻情感分析"],
                    data_requirements=["股票数据", "财务数据", "新闻数据"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["稳健", "风控", "长期"],
                ),
                AIRoleMetadata(
                    name="TrendTrader",
                    role_type=AIRoleType.TRADER,
                    description="趋势跟踪交易者，捕捉市场趋势",
                    implementation_file="strategies/ai_traders/trader_trend.py",
                    class_name="TrendTrader",
                    capabilities=["趋势识别", "动量分析", "技术指标"],
                    data_requirements=["股票数据", "技术指标"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["趋势", "动量", "技术分析"],
                ),
                AIRoleMetadata(
                    name="OpportunisticTrader",
                    role_type=AIRoleType.TRADER,
                    description="机会主义交易者，捕捉短期机会",
                    implementation_file="strategies/ai_traders/trader_opportunistic.py",
                    class_name="OpportunisticTrader",
                    capabilities=["资金流向分析", "市场异常检测", "快速决策"],
                    data_requirements=["资金流数据", "市场数据"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["短期", "机会", "快速"],
                ),
                AIRoleMetadata(
                    name="ExplorerTrader",
                    role_type=AIRoleType.TRADER,
                    description="探索型交易者，发现新策略",
                    implementation_file="strategies/ai_traders/trader_explorer.py",
                    class_name="ExplorerTrader",
                    capabilities=["策略探索", "参数优化", "自适应学习"],
                    data_requirements=["全市场数据"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["探索", "创新", "自适应"],
                ),
                # 优化器角色
                AIRoleMetadata(
                    name="GeneticOptimizer",
                    role_type=AIRoleType.OPTIMIZER,
                    description="遗传算法优化器，通过基因交叉和变异优化交易策略",
                    implementation_file="strategies/ai_traders/genetic_trader.py",
                    class_name="GeneticOptimizer",
                    capabilities=["遗传算法", "策略优化", "参数进化"],
                    data_requirements=["历史数据", "策略参数"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["遗传算法", "优化", "进化"],
                ),
                # 分析师角色
                AIRoleMetadata(
                    name="FundamentalAnalyzer",
                    role_type=AIRoleType.ANALYZER,
                    description="基本面分析师，提供财务指标分析和估值评估",
                    implementation_file="strategies/fundamental_analyzer.py",
                    class_name="FundamentalAnalyzer",
                    capabilities=["财务分析", "估值评估", "成长性分析", "盈利能力分析"],
                    data_requirements=["财务数据", "股东数据", "行业数据"],
                    evolution_support=False,
                    ml_enabled=False,
                    tags=["基本面", "财务", "估值"],
                ),
                AIRoleMetadata(
                    name="OpponentAnalyzer",
                    role_type=AIRoleType.ANALYZER,
                    description="对手盘分析师，识别主力行为和市场阶段",
                    implementation_file="strategies/opponent_analyzer.py",
                    class_name="OpponentAnalyzer",
                    capabilities=["主力行为识别", "阶段判断", "资金流分析"],
                    data_requirements=["资金流数据", "技术指标", "持仓数据"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["对手盘", "主力", "资金流"],
                ),
                # 选择器角色
                AIRoleMetadata(
                    name="StockSelector",
                    role_type=AIRoleType.SELECTOR,
                    description="股票选择器，基于多维度分析选择投资标的",
                    implementation_file="strategies/stock_selector.py",
                    class_name="StockSelector",
                    capabilities=["多因子选股", "风险评估", "组合构建"],
                    data_requirements=["股票数据", "财务数据", "市场数据"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["选股", "多因子", "组合"],
                ),
                # 仲裁者角色
                AIRoleMetadata(
                    name="StrategyArbiter",
                    role_type=AIRoleType.ARBITRATOR,
                    description="策略仲裁者，协调多个策略的决策冲突",
                    implementation_file="strategies/strategy_arbiter.py",
                    class_name="StrategyArbiter",
                    capabilities=["决策仲裁", "策略协调", "冲突解决"],
                    data_requirements=["策略信号", "市场状态"],
                    evolution_support=False,
                    ml_enabled=False,
                    tags=["仲裁", "协调", "决策"],
                ),
                AIRoleMetadata(
                    name="TeamDecisionCoordinator",
                    role_type=AIRoleType.ARBITRATOR,
                    description="双层仲裁官目标态（canonical team pipeline 协调器）",
                    implementation_file="zservices/trading/trading_plan_generation_service.py",
                    class_name="TeamDecisionCoordinator",
                    capabilities=["团队信号融合", "证据驱动权重", "确定性可回放"],
                    data_requirements=["选股快照", "离线评估证据", "本地行情"],
                    evolution_support=False,
                    ml_enabled=False,
                    tags=["双层", "仲裁", "team_pipeline"],
                ),
                # 管理器角色
                AIRoleMetadata(
                    name="MarketEnvJudge",
                    role_type=AIRoleType.MANAGER,
                    description="市场环境判断器，识别当前市场状态和环境",
                    implementation_file="zservices/market_env/market_env_factory.py",
                    class_name="MarketEnvJudge",
                    capabilities=["市场状态识别", "环境分析", "趋势判断"],
                    data_requirements=["市场数据", "宏观数据", "情绪指标"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["市场环境", "状态识别", "趋势"],
                ),
                AIRoleMetadata(
                    name="RiskManager",
                    role_type=AIRoleType.MANAGER,
                    description="风险管理器，监控和控制投资组合风险",
                    implementation_file="strategies/risk/risk_manager.py",
                    class_name="RiskManager",
                    capabilities=["风险监控", "止损控制", "仓位管理"],
                    data_requirements=["持仓数据", "市场数据", "风险指标"],
                    evolution_support=True,
                    ml_enabled=True,
                    tags=["风险管理", "止损", "仓位"],
                ),
            ]

            # 批量注册内置角色
            for role in builtin_roles:
                self.register(role)

            logger.info(f"已加载 {len(builtin_roles)} 个内置AI角色")

        except Exception as e:
            logger.error(f"加载内置AI角色失败: {e}")


# 全局注册中心实例
ai_role_registry = AIRoleRegistry()


# 便捷函数
def register_ai_role(metadata: AIRoleMetadata) -> bool:
    """注册AI角色的便捷函数"""
    return ai_role_registry.register(metadata)


def get_ai_role(name: str) -> AIRoleMetadata | None:
    """获取AI角色的便捷函数"""
    return ai_role_registry.get_role(name)


def get_all_ai_roles() -> dict[str, AIRoleMetadata]:
    """获取所有AI角色的便捷函数"""
    return ai_role_registry.get_all_roles()


def search_ai_roles(**criteria) -> list[AIRoleMetadata]:
    """搜索AI角色的便捷函数"""
    return ai_role_registry.search_roles(**criteria)


if __name__ == "__main__":
    # 测试代码
    registry = AIRoleRegistry()

    # 打印注册中心摘要
    summary = registry.get_registry_summary()
    print("AI角色注册中心摘要:")
    print(f"总角色数: {summary['total_roles']}")
    print(f"类型分布: {summary['type_distribution']}")
    print(f"状态分布: {summary['status_distribution']}")
    print(f"支持ML的角色数: {summary['ml_enabled_count']}")
    print(f"支持进化的角色数: {summary['evolution_support_count']}")

    # 测试搜索功能
    print("\n搜索交易员角色:")
    traders = registry.get_roles_by_type(AIRoleType.TRADER)
    for trader in traders:
        print(f"- {trader.name}: {trader.description}")

    print("\n搜索支持ML的角色:")
    ml_roles = registry.search_roles(ml_enabled=True)
    for role in ml_roles:
        print(f"- {role.name} ({role.role_type.value}): {role.capabilities}")
