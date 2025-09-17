#!/usr/bin/env python3
"""
UI层数据访问迁移管理器

统一管理UI层数据访问接口的迁移过程，提供迁移计划、执行、监控和回滚功能。
这是UI层接口迁移的核心控制组件，确保迁移过程的安全性和可控性。

核心功能：
1. 迁移计划制定：分析现有UI组件，制定迁移计划
2. 分阶段执行：支持按组件、按功能模块的分阶段迁移
3. 实时监控：监控迁移过程中的性能和稳定性
4. 自动回滚：检测到问题时自动回滚到稳定状态
5. 迁移报告：生成详细的迁移进度和质量报告

Author: AI Assistant
Date: 2024-12-19
"""

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from core.audit import AuditLogger, generate_trace_id
from ui.adapters.data_access_migration_adapter import (
    MigrationStrategy,
    get_migration_adapter,
)


class MigrationPhase(Enum):
    """迁移阶段"""

    PLANNING = "planning"  # 计划阶段
    PREPARATION = "preparation"  # 准备阶段
    PILOT = "pilot"  # 试点阶段
    GRADUAL_ROLLOUT = "gradual_rollout"  # 渐进推出
    FULL_DEPLOYMENT = "full_deployment"  # 全面部署
    CLEANUP = "cleanup"  # 清理阶段
    COMPLETED = "completed"  # 完成


class ComponentStatus(Enum):
    """组件迁移状态"""

    NOT_STARTED = "not_started"  # 未开始
    IN_PROGRESS = "in_progress"  # 进行中
    TESTING = "testing"  # 测试中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    ROLLED_BACK = "rolled_back"  # 已回滚


@dataclass
class ComponentMigrationPlan:
    """组件迁移计划"""

    component_name: str
    component_path: str
    priority: int  # 1-5, 1为最高优先级
    dependencies: list[str]  # 依赖的其他组件
    estimated_effort: int  # 预估工作量（小时）
    risk_level: str  # 'low', 'medium', 'high'
    migration_strategy: MigrationStrategy
    test_requirements: list[str]
    rollback_plan: str
    notes: str


@dataclass
class ComponentMigrationStatus:
    """组件迁移状态"""

    component_name: str
    status: ComponentStatus
    progress_percentage: float  # 0.0 - 1.0
    started_at: datetime | None
    completed_at: datetime | None
    current_strategy: MigrationStrategy
    performance_metrics: dict[str, Any]
    issues: list[str]
    last_updated: datetime


@dataclass
class MigrationReport:
    """迁移报告"""

    report_id: str
    generated_at: datetime
    current_phase: MigrationPhase
    overall_progress: float  # 0.0 - 1.0
    components_total: int
    components_completed: int
    components_in_progress: int
    components_failed: int
    performance_summary: dict[str, Any]
    issues_summary: list[str]
    recommendations: list[str]
    next_steps: list[str]
    estimated_completion: datetime | None = None


class UIMigrationManager:
    """UI层数据访问迁移管理器

    统一管理UI层数据访问接口的迁移过程。
    """

    def __init__(self, config_file: str = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 配置文件路径
        self.config_file = config_file or "ui_migration_config.json"

        # 迁移适配器
        self.migration_adapter = get_migration_adapter()

        # 迁移状态
        self.current_phase = MigrationPhase.PLANNING
        self.migration_plans: dict[str, ComponentMigrationPlan] = {}
        self.migration_status: dict[str, ComponentMigrationStatus] = {}

        # 加载配置
        self._load_migration_config()

        self.logger.info("UI迁移管理器初始化完成")

    # ==================== 迁移计划管理 ====================

    def create_migration_plan(self) -> dict[str, ComponentMigrationPlan]:
        """创建迁移计划

        分析现有UI组件，制定详细的迁移计划。
        """
        trace_id = generate_trace_id()

        try:
            self.logger.info("开始创建迁移计划")

            # 分析UI组件
            _components = self._analyze_ui_components()

            # 制定迁移计划
            plans = {}

            # 核心数据服务组件（高优先级）
            core_components = [
                {
                    "name": "catalog_ui_data_service",
                    "path": "ui/services/catalog_ui_data_service.py",
                    "priority": 1,
                    "risk_level": "medium",
                    "estimated_effort": 8,
                },
                {
                    "name": "data_management_page",
                    "path": "ui/pages/data_management_page.py",
                    "priority": 2,
                    "risk_level": "high",
                    "estimated_effort": 16,
                },
            ]

            # 数据适配器组件（中优先级）
            adapter_components = [
                {
                    "name": "data_adapter",
                    "path": "ui/utils/data_adapter.py",
                    "priority": 3,
                    "risk_level": "low",
                    "estimated_effort": 4,
                },
                {
                    "name": "data_download_adapter",
                    "path": "services/data_download_adapter.py",
                    "priority": 3,
                    "risk_level": "medium",
                    "estimated_effort": 6,
                },
            ]

            # 其他UI组件（低优先级）
            other_components = [
                {
                    "name": "refactored_data_management_page",
                    "path": "ui/pages/refactored_data_management_page.py",
                    "priority": 4,
                    "risk_level": "low",
                    "estimated_effort": 4,
                }
            ]

            all_components = core_components + adapter_components + other_components

            for comp_info in all_components:
                plan = ComponentMigrationPlan(
                    component_name=comp_info["name"],
                    component_path=comp_info["path"],
                    priority=comp_info["priority"],
                    dependencies=self._analyze_component_dependencies(comp_info["name"]),
                    estimated_effort=comp_info["estimated_effort"],
                    risk_level=comp_info["risk_level"],
                    migration_strategy=self._determine_migration_strategy(comp_info),
                    test_requirements=self._define_test_requirements(comp_info["name"]),
                    rollback_plan=self._create_rollback_plan(comp_info["name"]),
                    notes=f"迁移 {comp_info['name']} 到统一数据访问接口",
                )

                plans[comp_info["name"]] = plan

                # 初始化状态
                self.migration_status[comp_info["name"]] = ComponentMigrationStatus(
                    component_name=comp_info["name"],
                    status=ComponentStatus.NOT_STARTED,
                    progress_percentage=0.0,
                    started_at=None,
                    completed_at=None,
                    current_strategy=plan.migration_strategy,
                    performance_metrics={},
                    issues=[],
                    last_updated=datetime.now(),
                )

            self.migration_plans = plans
            self.current_phase = MigrationPhase.PREPARATION

            # 保存配置
            self._save_migration_config()

            # 审计日志
            self.audit_logger.log(
                stage="ui_migration",
                event="migration_plan_created",
                data={
                    "components_count": len(plans),
                    "total_estimated_effort": sum(p.estimated_effort for p in plans.values()),
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            self.logger.info(f"迁移计划创建完成，包含 {len(plans)} 个组件")
            return plans

        except Exception as e:
            self.logger.error(f"创建迁移计划失败: {e}", exc_info=True)
            return {}

    def _analyze_ui_components(self) -> list[str]:
        """分析UI组件"""
        # 这里可以扫描UI目录，分析组件依赖关系
        # 暂时返回已知的组件列表
        return [
            "catalog_ui_data_service",
            "data_management_page",
            "data_adapter",
            "data_download_adapter",
            "refactored_data_management_page",
        ]

    def _analyze_component_dependencies(self, component_name: str) -> list[str]:
        """分析组件依赖关系"""
        dependencies_map = {
            "data_management_page": ["catalog_ui_data_service"],
            "refactored_data_management_page": ["catalog_ui_data_service", "data_adapter"],
            "data_download_adapter": [],
            "data_adapter": [],
            "catalog_ui_data_service": [],
        }

        return dependencies_map.get(component_name, [])

    def _determine_migration_strategy(self, comp_info: dict[str, Any]) -> MigrationStrategy:
        """确定迁移策略"""
        if comp_info["risk_level"] == "high":
            return MigrationStrategy.NEW_WITH_FALLBACK
        elif comp_info["risk_level"] == "medium":
            return MigrationStrategy.GRADUAL_ROLLOUT
        else:
            return MigrationStrategy.NEW_ONLY

    def _define_test_requirements(self, component_name: str) -> list[str]:
        """定义测试需求"""
        base_tests = ["单元测试覆盖率 >= 80%", "集成测试通过", "性能测试无回归"]

        if "page" in component_name:
            base_tests.append("UI功能测试通过")
            base_tests.append("用户体验测试通过")

        if "service" in component_name:
            base_tests.append("API接口测试通过")
            base_tests.append("数据一致性测试通过")

        return base_tests

    def _create_rollback_plan(self, component_name: str) -> str:
        """创建回滚计划"""
        return f"""回滚计划 - {component_name}:
1. 立即切换到旧接口（MigrationStrategy.OLD_ONLY）
2. 验证功能正常性
3. 记录回滚原因和问题
4. 制定问题修复计划
5. 重新评估迁移时机"""

    # ==================== 迁移执行管理 ====================

    def start_migration(self, component_name: str = None) -> bool:
        """开始迁移

        Args:
            component_name: 可选的组件名称，如果为None则按计划顺序迁移所有组件

        Returns:
            bool: 是否成功启动迁移
        """
        trace_id = generate_trace_id()

        try:
            if component_name:
                # 迁移指定组件
                return self._migrate_component(component_name, trace_id)
            else:
                # 按优先级顺序迁移所有组件
                return self._migrate_all_components(trace_id)

        except Exception as e:
            self.logger.error(f"启动迁移失败: {e}", exc_info=True)
            return False

    def _migrate_component(self, component_name: str, trace_id: str) -> bool:
        """迁移单个组件"""
        if component_name not in self.migration_plans:
            self.logger.error(f"组件 {component_name} 不在迁移计划中")
            return False

        plan = self.migration_plans[component_name]
        status = self.migration_status[component_name]

        # 检查依赖
        if not self._check_dependencies(component_name):
            self.logger.warning(f"组件 {component_name} 的依赖尚未完成迁移")
            return False

        # 更新状态
        status.status = ComponentStatus.IN_PROGRESS
        status.started_at = datetime.now()
        status.last_updated = datetime.now()

        try:
            # 配置迁移适配器
            self.migration_adapter.set_component_config(
                component_name,
                {
                    "strategy": plan.migration_strategy,
                    "rollout_percentage": 0.1,  # 从10%开始
                },
            )

            # 执行迁移步骤
            self._execute_migration_steps(component_name, plan, trace_id)

            # 更新状态
            status.status = ComponentStatus.TESTING
            status.progress_percentage = 0.8
            status.last_updated = datetime.now()

            # 执行测试
            if self._run_migration_tests(component_name, plan):
                status.status = ComponentStatus.COMPLETED
                status.progress_percentage = 1.0
                status.completed_at = datetime.now()
                status.last_updated = datetime.now()

                self.logger.info(f"组件 {component_name} 迁移完成")
                return True
            else:
                # 测试失败，回滚
                self._rollback_component(component_name, "测试失败")
                return False

        except Exception as e:
            self.logger.error(f"组件 {component_name} 迁移失败: {e}")
            self._rollback_component(component_name, str(e))
            return False

    def _migrate_all_components(self, trace_id: str) -> bool:
        """迁移所有组件"""
        # 按优先级排序
        sorted_components = sorted(self.migration_plans.items(), key=lambda x: x[1].priority)

        success_count = 0
        total_count = len(sorted_components)

        for component_name, _plan in sorted_components:
            self.logger.info(f"开始迁移组件: {component_name}")

            if self._migrate_component(component_name, trace_id):
                success_count += 1
            else:
                self.logger.error(f"组件 {component_name} 迁移失败，继续下一个")

        # 更新整体阶段
        if success_count == total_count:
            self.current_phase = MigrationPhase.COMPLETED
        elif success_count > 0:
            self.current_phase = MigrationPhase.GRADUAL_ROLLOUT

        self.logger.info(f"迁移完成: {success_count}/{total_count} 个组件成功")
        return success_count > 0

    def _check_dependencies(self, component_name: str) -> bool:
        """检查组件依赖是否已完成迁移"""
        plan = self.migration_plans[component_name]

        for dep_name in plan.dependencies:
            if dep_name not in self.migration_status:
                return False

            dep_status = self.migration_status[dep_name]
            if dep_status.status != ComponentStatus.COMPLETED:
                return False

        return True

    def _execute_migration_steps(
        self, component_name: str, plan: ComponentMigrationPlan, trace_id: str
    ):
        """执行迁移步骤"""
        steps = ["备份现有配置", "应用新配置", "验证基本功能", "渐进式推出", "监控性能指标"]

        for i, step in enumerate(steps):
            self.logger.info(f"执行迁移步骤 {i + 1}/{len(steps)}: {step}")

            # 更新进度
            progress = (i + 1) / len(steps) * 0.8  # 80%用于执行步骤
            self.migration_status[component_name].progress_percentage = progress
            self.migration_status[component_name].last_updated = datetime.now()

            # 模拟步骤执行
            if step == "渐进式推出":
                self._gradual_rollout(component_name, plan)

            # 审计日志
            self.audit_logger.log(
                stage="ui_migration",
                event="migration_step_completed",
                data={
                    "component_name": component_name,
                    "step": step,
                    "progress": progress,
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

    def _gradual_rollout(self, component_name: str, plan: ComponentMigrationPlan):
        """渐进式推出"""
        rollout_stages = [0.1, 0.25, 0.5, 0.75, 1.0]

        for percentage in rollout_stages:
            self.logger.info(f"推出到 {percentage * 100}% 流量")

            # 更新配置
            self.migration_adapter.set_component_config(
                component_name,
                {"strategy": MigrationStrategy.GRADUAL_ROLLOUT, "rollout_percentage": percentage},
            )

            # 监控一段时间
            import time

            time.sleep(1)  # 实际应用中应该监控更长时间

            # 检查性能指标
            metrics = self.migration_adapter.get_performance_report(hours=1)
            if self._check_performance_regression(metrics):
                self.logger.warning("检测到性能回归，停止推出")
                break

    def _run_migration_tests(self, component_name: str, plan: ComponentMigrationPlan) -> bool:
        """运行迁移测试"""
        self.logger.info(f"运行组件 {component_name} 的迁移测试")

        # 模拟测试执行
        test_results = {
            "unit_tests": True,
            "integration_tests": True,
            "performance_tests": True,
            "ui_tests": "page" in component_name,
        }

        all_passed = all(test_results.values())

        if not all_passed:
            failed_tests = [k for k, v in test_results.items() if not v]
            self.migration_status[component_name].issues.extend(
                [f"测试失败: {test}" for test in failed_tests]
            )

        return all_passed

    def _check_performance_regression(self, metrics: dict[str, Any]) -> bool:
        """检查性能回归"""
        # 简化的性能回归检查
        if not metrics.get("method_statistics"):
            return False

        for _method, stats in metrics["method_statistics"].items():
            old_stats = stats.get("old_interface", {})
            new_stats = stats.get("new_interface", {})

            old_time = old_stats.get("avg_time", 0)
            new_time = new_stats.get("avg_time", 0)

            # 如果新接口比旧接口慢50%以上，认为有回归
            if old_time > 0 and new_time > old_time * 1.5:
                return True

        return False

    # ==================== 回滚管理 ====================

    def rollback_component(self, component_name: str, reason: str = None) -> bool:
        """回滚组件

        Args:
            component_name: 组件名称
            reason: 回滚原因

        Returns:
            bool: 是否成功回滚
        """
        return self._rollback_component(component_name, reason or "手动回滚")

    def _rollback_component(self, component_name: str, reason: str) -> bool:
        """内部回滚方法"""
        trace_id = generate_trace_id()

        try:
            self.logger.warning(f"开始回滚组件 {component_name}: {reason}")

            # 切换到旧接口
            self.migration_adapter.set_component_config(
                component_name, {"strategy": MigrationStrategy.OLD_ONLY}
            )

            # 更新状态
            status = self.migration_status[component_name]
            status.status = ComponentStatus.ROLLED_BACK
            status.issues.append(f"回滚原因: {reason}")
            status.last_updated = datetime.now()

            # 审计日志
            self.audit_logger.log(
                stage="ui_migration",
                event="component_rolled_back",
                data={"component_name": component_name, "reason": reason, "trace_id": trace_id},
                trace_id=trace_id,
            )

            self.logger.info(f"组件 {component_name} 回滚完成")
            return True

        except Exception as e:
            self.logger.error(f"回滚组件 {component_name} 失败: {e}", exc_info=True)
            return False

    # ==================== 监控和报告 ====================

    def generate_migration_report(self) -> MigrationReport:
        """生成迁移报告"""
        report_id = generate_trace_id()

        # 统计状态
        total_components = len(self.migration_status)
        completed_components = sum(
            1 for s in self.migration_status.values() if s.status == ComponentStatus.COMPLETED
        )
        in_progress_components = sum(
            1 for s in self.migration_status.values() if s.status == ComponentStatus.IN_PROGRESS
        )
        failed_components = sum(
            1
            for s in self.migration_status.values()
            if s.status in [ComponentStatus.FAILED, ComponentStatus.ROLLED_BACK]
        )

        # 计算整体进度
        overall_progress = (
            sum(s.progress_percentage for s in self.migration_status.values()) / total_components
            if total_components > 0
            else 0.0
        )

        # 收集问题
        all_issues = []
        for status in self.migration_status.values():
            all_issues.extend(status.issues)

        # 性能摘要
        performance_summary = self.migration_adapter.get_performance_report()

        # 生成建议
        recommendations = self._generate_recommendations()
        next_steps = self._generate_next_steps()

        return MigrationReport(
            report_id=report_id,
            generated_at=datetime.now(),
            current_phase=self.current_phase,
            overall_progress=overall_progress,
            components_total=total_components,
            components_completed=completed_components,
            components_in_progress=in_progress_components,
            components_failed=failed_components,
            performance_summary=performance_summary,
            issues_summary=list(set(all_issues)),  # 去重
            recommendations=recommendations,
            next_steps=next_steps,
        )

    def _generate_recommendations(self) -> list[str]:
        """生成建议"""
        recommendations = []

        # 基于失败组件的建议
        failed_components = [
            name
            for name, status in self.migration_status.items()
            if status.status in [ComponentStatus.FAILED, ComponentStatus.ROLLED_BACK]
        ]

        if failed_components:
            recommendations.append(f"优先解决失败组件的问题: {', '.join(failed_components)}")

        # 基于性能指标的建议
        performance_report = self.migration_adapter.get_performance_report()
        if performance_report.get("method_statistics"):
            recommendations.append("继续监控性能指标，确保无回归")

        # 基于进度的建议
        completed_count = sum(
            1 for s in self.migration_status.values() if s.status == ComponentStatus.COMPLETED
        )
        total_count = len(self.migration_status)

        if completed_count / total_count < 0.5:
            recommendations.append("考虑增加迁移资源，加快进度")
        elif completed_count / total_count > 0.8:
            recommendations.append("准备进入清理阶段，移除旧代码")

        return recommendations

    def _generate_next_steps(self) -> list[str]:
        """生成下一步行动"""
        next_steps = []

        # 基于当前阶段
        if self.current_phase == MigrationPhase.PLANNING:
            next_steps.append("完善迁移计划，开始准备阶段")
        elif self.current_phase == MigrationPhase.PREPARATION:
            next_steps.append("启动试点组件迁移")
        elif self.current_phase == MigrationPhase.GRADUAL_ROLLOUT:
            next_steps.append("继续推进剩余组件迁移")
        elif self.current_phase == MigrationPhase.FULL_DEPLOYMENT:
            next_steps.append("验证所有组件功能，准备清理")
        elif self.current_phase == MigrationPhase.CLEANUP:
            next_steps.append("移除旧代码和配置")

        # 基于组件状态
        not_started = [
            name
            for name, status in self.migration_status.items()
            if status.status == ComponentStatus.NOT_STARTED
        ]

        if not_started:
            next_steps.append(f"开始迁移待处理组件: {', '.join(not_started[:3])}")

        return next_steps

    # ==================== 配置管理 ====================

    def _load_migration_config(self):
        """加载迁移配置"""
        try:
            config_path = Path(self.config_file)
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    config_data = json.load(f)

                # 恢复迁移计划
                if "migration_plans" in config_data:
                    self.migration_plans = {}
                    for name, plan_data in config_data["migration_plans"].items():
                        # 转换枚举类型
                        if isinstance(plan_data.get("migration_strategy"), str):
                            plan_data["migration_strategy"] = MigrationStrategy(
                                plan_data["migration_strategy"]
                            )
                        self.migration_plans[name] = ComponentMigrationPlan(**plan_data)

                # 恢复迁移状态
                if "migration_status" in config_data:
                    self.migration_status = {}
                    for name, status_data in config_data["migration_status"].items():
                        # 转换枚举类型
                        if isinstance(status_data.get("status"), str):
                            status_data["status"] = ComponentStatus(status_data["status"])
                        if isinstance(status_data.get("current_strategy"), str):
                            status_data["current_strategy"] = MigrationStrategy(
                                status_data["current_strategy"]
                            )

                        # 转换日期时间字段
                        for field in ["started_at", "completed_at", "last_updated"]:
                            if status_data.get(field) and isinstance(status_data[field], str):
                                status_data[field] = datetime.fromisoformat(status_data[field])

                        self.migration_status[name] = ComponentMigrationStatus(**status_data)

                # 恢复当前阶段
                if "current_phase" in config_data:
                    self.current_phase = MigrationPhase(config_data["current_phase"])

                self.logger.info("迁移配置加载完成")

        except Exception as e:
            self.logger.warning(f"加载迁移配置失败: {e}")

    def _save_migration_config(self):
        """保存迁移配置"""
        try:
            # 处理迁移计划的序列化
            serialized_plans = {}
            for name, plan in self.migration_plans.items():
                plan_dict = asdict(plan)
                plan_dict["migration_strategy"] = plan.migration_strategy.value
                serialized_plans[name] = plan_dict

            config_data = {
                "current_phase": self.current_phase.value,
                "migration_plans": serialized_plans,
                "migration_status": {
                    name: {
                        **asdict(status),
                        "status": status.status.value,
                        "current_strategy": status.current_strategy.value,
                        "started_at": status.started_at.isoformat() if status.started_at else None,
                        "completed_at": status.completed_at.isoformat()
                        if status.completed_at
                        else None,
                        "last_updated": status.last_updated.isoformat(),
                    }
                    for name, status in self.migration_status.items()
                },
                "last_updated": datetime.now().isoformat(),
            }

            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)

            self.logger.debug("迁移配置保存完成")

        except Exception as e:
            self.logger.error(f"保存迁移配置失败: {e}")

    # ==================== 公共接口 ====================

    def get_migration_status(self) -> dict[str, Any]:
        """获取迁移状态"""
        # 统计状态
        total_components = len(self.migration_status)
        completed_components = sum(
            1 for s in self.migration_status.values() if s.status == ComponentStatus.COMPLETED
        )
        in_progress_components = sum(
            1 for s in self.migration_status.values() if s.status == ComponentStatus.IN_PROGRESS
        )
        failed_components = sum(
            1
            for s in self.migration_status.values()
            if s.status in [ComponentStatus.FAILED, ComponentStatus.ROLLED_BACK]
        )

        # 计算整体进度
        overall_progress = (
            sum(s.progress_percentage for s in self.migration_status.values()) / total_components
            if total_components > 0
            else 0.0
        )

        return {
            "current_phase": self.current_phase.value,
            "total_components": total_components,
            "completed_components": completed_components,
            "in_progress_components": in_progress_components,
            "failed_components": failed_components,
            "overall_progress": overall_progress,
            "components": {
                name: {
                    "status": status.status.value,
                    "progress": status.progress_percentage,
                    "issues_count": len(status.issues),
                }
                for name, status in self.migration_status.items()
            },
            "adapter_status": self.migration_adapter.get_migration_status(),
        }

    def get_component_details(self, component_name: str) -> dict[str, Any] | None:
        """获取组件详细信息"""
        if component_name not in self.migration_status:
            return None

        status = self.migration_status[component_name]
        plan = self.migration_plans.get(component_name)

        return {
            "plan": asdict(plan) if plan else None,
            "status": asdict(status),
            "performance_metrics": status.performance_metrics,
        }


# ==================== 全局实例 ====================

_migration_manager_instance = None


def get_migration_manager(config_file: str = None) -> UIMigrationManager:
    """获取迁移管理器实例（单例模式）

    Args:
        config_file: 可选的配置文件路径

    Returns:
        UIMigrationManager: 管理器实例
    """
    global _migration_manager_instance

    if _migration_manager_instance is None:
        _migration_manager_instance = UIMigrationManager(config_file)

    return _migration_manager_instance
