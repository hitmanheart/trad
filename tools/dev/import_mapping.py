"""导入路径映射 - 用于系统性修复core模块导入路径"""

# 基础设施层(zinfra) 映射
ZINFRA_MAPPINGS = {
    # 基础设施
    "from zinfra.base.": "from zinfra.base.",
    "from zinfra.di.": "from zinfra.di.",
    "from zinfra.cache": "from zinfra.cache",
    "from zinfra.config.": "from zinfra.config.",
    "from zinfra.persistence.": "from zinfra.persistence.",
    "from zinfra.external.implementations.": "from zinfra.external.implementations.",
    "from zinfra.external.adapters.": "from zinfra.external.adapters.",
    "from zinfra.di.registry": "from zinfra.di.registry",
    "from zinfra.di.service_locator": "from zinfra.di.service_locator",
    # 异常处理
    "from zinfra.base.exception_handlers": "from zinfra.base.exception_handlers",
    "from zinfra.base.exception_handling.": "from zinfra.base.exception_handling.",
    # 审计和日志
    "from zinfra.base.audit": "from zinfra.base.audit",
    "from zinfra.base.logging.": "from zinfra.base.logging.",
}

# 核心业务(zcore) 映射
ZCORE_MAPPINGS = {
    # 领域内核
    "from zcore.domain.kernel.": "from zcore.domain.kernel.",
    "from zcore.domain.kernel.exceptions": "from zcore.domain.kernel.exceptions",
    "from zcore.domain.kernel.enums": "from zcore.domain.kernel.enums",
    # 算法模块
    "from zcore.algorithms.strategies.": "from zcore.algorithms.strategies.",
    "from zcore.algorithms.indicators.": "from zcore.indicators.",
    "from zcore.algorithms.position_sizing.": "from zcore.position_sizing.",
    "from zcore.algorithms.indicators.technical_indicators": (
        "from zcore.indicators.technical_indicators"
    ),
    # 规则引擎
    # market_state: SSOT 收敛到 zcore.market_state；zcore.rules.market_state 已清零删除
    "from zcore.rules.market_state.market_env_judge": "from zcore.domain.market_env_judge",
    "from zcore.rules.market_state.": "from zcore.market_state.",
    "from zcore.rules.": "from zcore.rules.",
    # 接口定义
    "from zcore.interfaces": "from zcore.interfaces",
}

# 应用服务层(zservices) 映射
ZSERVICES_MAPPINGS = {
    # 编排服务
    # 统一入口：bootstrap SSOT 收敛到 zservices.bootstrap；orchestration/bootstrap 已清零删除
    "from zservices.orchestration.bootstrap": "from zservices.bootstrap",
    # 统一入口：commands SSOT 收敛到 zservices.commands；orchestration/commands 已清零删除
    "from zservices.orchestration.commands.": "from zservices.commands.",
    # 统一入口：events SSOT 收敛到 zservices.events；orchestration/events 已清零删除
    "from zservices.orchestration.events": "from zservices.events",
    # 统一入口：facade SSOT 收敛到 zservices.facade；orchestration/facade 已清零删除
    "from zservices.orchestration.facade": "from zservices.facade",
    # 监控服务
    "from zservices.monitoring.": "from zservices.monitoring.",
    "from zservices.monitoring.performance.": "from zservices.monitoring.performance.",
    # 工具服务
    "from zservices.utilities.decorators.": "from zinfra.utils.decorators.",
    "from zservices.utilities.mapping.": "from zcore.mapping.",
    "from zservices.utils.mapping.": "from zcore.mapping.",
    "from zservices.utilities.utils": "from zservices.utils",
    # 数据服务
    "from zservices.data.data_manager_factory": "from zservices.data.data_manager_factory",
    "from zinfra.persistence.unified_data_manager": "from zinfra.persistence.unified_data_manager",
    "from zservices.data.data_source_helper": "from zservices.data.data_source_helper",
    "from zservices.data.services.": "from zservices.data.services.",
    "from zservices.system.system_status": "from zservices.system.system_status",
}

# 特殊映射 - 需要特别处理的导入
SPECIAL_MAPPINGS = {
    # 信号转换器
    "from zcore.algorithms.strategies.signal_converter": "from zcore.algorithms.strategies.signal_converter",  # noqa: E501
    # 决策相关
    "from zcore.algorithms.strategies.decision.": "from zcore.algorithms.strategies.decision.",
    "from zcore.algorithms.strategies.planning.": "from zcore.algorithms.strategies.planning.",
    "from zcore.algorithms.strategies.policy.": "from zcore.algorithms.strategies.policy.",
    # 训练相关
    "from zservices.strategy.training.": "from zservices.strategy.training.",
    # 服务接口
    "from zcore.interfaces.service_interfaces.": "from zcore.interfaces.service_interfaces.",
}

# 合并所有映射
ALL_MAPPINGS = {
    **ZINFRA_MAPPINGS,
    **ZCORE_MAPPINGS,
    **ZSERVICES_MAPPINGS,
    **SPECIAL_MAPPINGS,
}


def get_new_import_path(old_import: str) -> str:
    """根据映射表获取新的导入路径"""
    for old_pattern, new_pattern in ALL_MAPPINGS.items():
        if old_import.startswith(old_pattern):
            return old_import.replace(old_pattern, new_pattern, 1)
    # 如果没有找到映射,返回原路径(可能需要手动处理)
    return old_import


def print_mapping_summary():
    """打印映射摘要"""
    print("=== 导入路径映射摘要 ===")
    print(f"基础设施层映射: {len(ZINFRA_MAPPINGS)} 条")
    print(f"核心业务层映射: {len(ZCORE_MAPPINGS)} 条")
    print(f"应用服务层映射: {len(ZSERVICES_MAPPINGS)} 条")
    print(f"特殊映射: {len(SPECIAL_MAPPINGS)} 条")
    print(f"总计: {len(ALL_MAPPINGS)} 条映射规则")


if __name__ == "__main__":
    print_mapping_summary()
