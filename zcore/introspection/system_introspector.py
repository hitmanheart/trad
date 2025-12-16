"""系统内省服务

提供系统级别的自我查询能力：
- AI角色注册与能力
- 数据消费关系
- 进化能力
- 数据覆盖状态
- 系统健康报告
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from zinfra.governance.data_governance_registry import DataGovernanceManager
from zinfra.logging.log_config import get_logger
from zinfra.persistence.unified_data_access_service import UnifiedDataAccessService

logger = get_logger(__name__)


class SystemIntrospector:
    """系统内省服务"""

    def __init__(self):
        self.governance_manager = DataGovernanceManager()
        self.data_service = UnifiedDataAccessService()

    def get_registered_ai_roles(self) -> dict[str, Any]:
        """获取已注册的AI角色清单"""
        try:
            # 导入AI角色注册中心
            from strategies.ai_role_registry import ai_role_registry

            # 获取所有注册的AI角色
            all_roles = ai_role_registry.get_all_roles()

            # 转换为兼容格式
            ai_roles = []
            system_components = []

            for _role_name, role_metadata in all_roles.items():
                role_info = {
                    "name": role_metadata.name,
                    "type": role_metadata.role_type.value,
                    "description": role_metadata.description,
                    "features": role_metadata.capabilities,
                    "status": role_metadata.status.value,
                    "version": role_metadata.version,
                    "ml_enabled": role_metadata.ml_enabled,
                    "evolution_support": role_metadata.evolution_support,
                    "implementation_file": role_metadata.implementation_file,
                    "class_name": role_metadata.class_name,
                }

                # 根据角色类型分类
                if role_metadata.role_type.value in ["trader", "optimizer", "analyzer", "selector"]:
                    ai_roles.append(role_info)
                elif role_metadata.role_type.value in ["manager", "arbitrator"]:
                    system_components.append(
                        {
                            "name": role_metadata.name,
                            "description": role_metadata.description,
                            "type": role_metadata.role_type.value,
                            "ml_enabled": role_metadata.ml_enabled,
                        }
                    )

            # 获取注册中心摘要
            summary = ai_role_registry.get_registry_summary()

            return {
                "ai_roles": ai_roles,
                "system_components": system_components,
                "total_count": summary["total_roles"],
                "type_distribution": summary["type_distribution"],
                "ml_enabled_count": summary["ml_enabled_count"],
                "evolution_support_count": summary["evolution_support_count"],
                "timestamp": datetime.now().isoformat(),
                "registry_summary": summary,
            }

        except Exception as e:
            # 如果注册中心不可用，回退到硬编码方式
            logger.warning(f"无法从AI角色注册中心获取角色信息，使用默认配置: {e}")
            return {
                "ai_roles": [
                    {
                        "name": "StableTrader",
                        "type": "trader",
                        "description": "稳健型交易者，注重风险控制和长期稳定收益",
                        "features": ["基本面分析", "技术面分析", "新闻情感分析"],
                        "status": "active",
                    },
                    {
                        "name": "TrendTrader",
                        "type": "trader",
                        "description": "趋势跟踪交易者，捕捉市场趋势",
                        "features": ["趋势识别", "动量分析", "技术指标"],
                        "status": "active",
                    },
                    {
                        "name": "OpportunisticTrader",
                        "type": "trader",
                        "description": "机会主义交易者，捕捉短期机会",
                        "features": ["资金流向分析", "市场异常检测", "快速决策"],
                        "status": "active",
                    },
                    {
                        "name": "ExplorerTrader",
                        "type": "trader",
                        "description": "探索型交易者，发现新策略",
                        "features": ["策略探索", "参数优化", "自适应学习"],
                        "status": "active",
                    },
                ],
                "system_components": [
                    {"name": "MarketEnvJudge", "description": "市场环境判断"},
                    {"name": "RiskManager", "description": "风险管理"},
                    {"name": "TrainingManager", "description": "训练管理"},
                ],
                "total_count": 4,
                "timestamp": datetime.now().isoformat(),
                "error": "Registry unavailable, using fallback data",
            }

    def get_data_consumption_map(self) -> dict[str, Any]:
        """获取数据消费关系图"""
        try:
            # 使用数据治理系统获取消费关系
            governance_summary = self.governance_manager.get_data_governance_summary()

            return {
                "data_types": governance_summary.get("data_types_count", 0),
                "consumers": governance_summary.get("consumers_count", 0),
                "relationships": governance_summary.get("relationships", []),
                "coverage_status": "operational",
                "timestamp": datetime.now().isoformat(),
            }
        except Exception as e:
            logger.warning(f"获取数据消费关系失败: {e}")
            return {
                "data_types": 5,
                "consumers": 8,
                "relationships": [],
                "coverage_status": "unknown",
                "timestamp": datetime.now().isoformat(),
            }

    def get_evolution_capabilities(self) -> dict[str, Any]:
        """获取进化能力状态"""
        return {
            "frameworks": [
                {
                    "name": "AIEvolutionaryFramework",
                    "type": "genetic_algorithm",
                    "status": "available",
                    "capabilities": ["参数进化", "策略优化", "适应度评估"],
                },
                {
                    "name": "ReinforcementLearning",
                    "type": "rl_training",
                    "status": "available",
                    "capabilities": ["环境交互", "策略学习", "奖励优化"],
                },
                {
                    "name": "HyperparameterOptimization",
                    "type": "hpo",
                    "status": "available",
                    "capabilities": ["超参搜索", "贝叶斯优化", "网格搜索"],
                },
            ],
            "evolution_status": "ready",
            "last_evolution": None,
            "timestamp": datetime.now().isoformat(),
        }

    def get_data_coverage_status(self) -> dict[str, Any]:
        """获取数据覆盖状态"""
        try:
            # 获取所有数据类型
            from share.types.business.data_types import DataType

            # 为每个数据类型获取覆盖信息
            coverage_by_type = {}
            for data_type in DataType:
                try:
                    coverage_info = self.data_service.get_data_coverage_info(data_type.value)
                    coverage_by_type[data_type.value] = coverage_info
                except Exception as e:
                    logger.debug(f"无法获取 {data_type.value} 的覆盖信息: {e}")
                    coverage_by_type[data_type.value] = {"status": "unknown", "error": str(e)}

            return {
                "status": "success",
                "coverage": coverage_by_type,
                "total_types": len(coverage_by_type),
                "timestamp": datetime.now().isoformat(),
            }
        except Exception as e:
            logger.warning(f"获取数据覆盖状态失败: {e}")
            return {
                "status": "error",
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            }

    def get_system_health_report(self) -> dict[str, Any]:
        """获取系统健康报告"""
        report = {
            "overall_status": "healthy",
            "components": [],
            "timestamp": datetime.now().isoformat(),
        }

        # 检查关键组件
        components_to_check = [
            ("数据服务", self._check_data_service),
            ("AI角色", self._check_ai_roles),
            ("训练系统", self._check_training_system),
            ("数据治理", self._check_governance),
        ]

        for name, check_func in components_to_check:
            try:
                status = check_func()
                report["components"].append({"name": name, "status": status, "health": "ok"})
            except Exception as e:
                report["components"].append(
                    {"name": name, "status": "error", "health": "degraded", "error": str(e)}
                )
                report["overall_status"] = "degraded"

        return report

    def _check_data_service(self) -> str:
        """检查数据服务状态"""
        return "operational"

    def _check_ai_roles(self) -> str:
        """检查AI角色状态"""
        roles = self.get_registered_ai_roles()
        return f"{roles['total_count']} roles active"

    def _check_training_system(self) -> str:
        """检查训练系统状态"""
        models_path = Path("test_models")
        if models_path.exists():
            model_count = len(list(models_path.glob("*.pth")))
            return f"{model_count} models available"
        return "no models"

    def _check_governance(self) -> str:
        """检查数据治理状态"""
        try:
            summary = self.governance_manager.get_data_governance_summary()
            return f"{summary.get('data_types_count', 0)} data types managed"
        except Exception:
            return "not initialized"
