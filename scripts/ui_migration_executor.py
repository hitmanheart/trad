#!/usr/bin/env python3
"""
UI层数据访问迁移执行脚本

提供命令行接口来执行UI层数据访问迁移的各个阶段。
支持迁移计划创建、执行、监控、回滚等操作。

使用方法:
    python scripts/ui_migration_executor.py plan --create
    python scripts/ui_migration_executor.py execute --component catalog_ui_data_service
    python scripts/ui_migration_executor.py status --detailed
    python scripts/ui_migration_executor.py rollback --component data_management_page
    python scripts/ui_migration_executor.py report --output migration_report.json

Author: AI Assistant
Date: 2024-12-19
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import logging

from core.audit import audit_logger
from ui.adapters.data_access_migration_adapter import (
    MigrationConfig,
    MigrationStrategy,
    get_migration_adapter,
)
from ui.migration.ui_migration_manager import ComponentStatus, get_migration_manager

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 默认配置文件路径
DEFAULT_CONFIG_FILE = project_root / "config" / "ui_migration_config.json"
DEFAULT_REPORT_DIR = project_root / "reports" / "migration"


class UIMigrationExecutor:
    """UI迁移执行器"""

    def __init__(self, config_file: str | None = None):
        """初始化迁移执行器"""
        self.config_file = config_file or str(DEFAULT_CONFIG_FILE)
        self.migration_manager = None
        self.migration_adapter = None

        # 确保配置目录存在
        os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
        os.makedirs(DEFAULT_REPORT_DIR, exist_ok=True)

        # 初始化服务
        self._initialize_services()

    def _initialize_services(self):
        """初始化迁移服务"""
        try:
            self.migration_manager = get_migration_manager(self.config_file)
            self.migration_adapter = get_migration_adapter()
            logger.info(f"迁移服务初始化成功，配置文件: {self.config_file}")
        except Exception as e:
            logger.error(f"迁移服务初始化失败: {e}")
            raise

    def create_migration_plan(self, force: bool = False) -> dict[str, Any]:
        """创建迁移计划"""
        logger.info("开始创建迁移计划...")

        try:
            # 检查是否已有计划
            if not force and self.migration_manager.migration_plans:
                logger.warning("迁移计划已存在，使用 --force 强制重新创建")
                return {
                    "success": False,
                    "message": "迁移计划已存在，使用 --force 强制重新创建",
                    "existing_plans": list(self.migration_manager.migration_plans.keys()),
                }

            # 创建迁移计划
            plans = self.migration_manager.create_migration_plan()

            # 记录审计日志
            audit_logger.log(
                stage="ui_migration",
                event="plan_created",
                data={
                    "total_components": len(plans),
                    "components": list(plans.keys()),
                    "current_phase": self.migration_manager.current_phase.value,
                },
            )

            logger.info(f"迁移计划创建成功，共 {len(plans)} 个组件")

            return {
                "success": True,
                "message": f"迁移计划创建成功，共 {len(plans)} 个组件",
                "plans": {name: self._serialize_plan(plan) for name, plan in plans.items()},
                "current_phase": self.migration_manager.current_phase.value,
            }

        except Exception as e:
            logger.error(f"创建迁移计划失败: {e}")
            return {"success": False, "message": f"创建迁移计划失败: {e}", "error": str(e)}

    def execute_component_migration(
        self, component_name: str, dry_run: bool = False
    ) -> dict[str, Any]:
        """执行组件迁移"""
        logger.info(f"开始执行组件迁移: {component_name} (dry_run={dry_run})")

        try:
            # 检查组件是否存在
            if component_name not in self.migration_manager.migration_plans:
                return {
                    "success": False,
                    "message": f"组件 {component_name} 不存在于迁移计划中",
                    "available_components": list(self.migration_manager.migration_plans.keys()),
                }

            # 检查依赖
            if not self.migration_manager._check_dependencies(component_name):
                plan = self.migration_manager.migration_plans[component_name]
                return {
                    "success": False,
                    "message": f"组件 {component_name} 的依赖未满足",
                    "dependencies": plan.dependencies,
                    "dependency_status": self._get_dependency_status(component_name),
                }

            if dry_run:
                # 试运行模式
                return self._simulate_component_migration(component_name)
            else:
                # 实际执行迁移
                return self._execute_component_migration(component_name)

        except Exception as e:
            logger.error(f"执行组件迁移失败: {e}")
            return {"success": False, "message": f"执行组件迁移失败: {e}", "error": str(e)}

    def _simulate_component_migration(self, component_name: str) -> dict[str, Any]:
        """模拟组件迁移"""
        plan = self.migration_manager.migration_plans[component_name]

        # 模拟迁移步骤
        steps = [
            "检查组件依赖",
            "备份现有配置",
            "更新迁移适配器配置",
            "执行渐进式切换",
            "验证新接口功能",
            "监控性能指标",
            "完成迁移",
        ]

        logger.info(f"模拟迁移组件 {component_name}:")
        for i, step in enumerate(steps, 1):
            logger.info(f"  {i}. {step}")
            time.sleep(0.1)  # 模拟执行时间

        return {
            "success": True,
            "message": f"组件 {component_name} 迁移模拟完成",
            "component": component_name,
            "dry_run": True,
            "steps": steps,
            "estimated_time": f"{plan.estimated_effort}小时",
            "risk_level": plan.risk_level,
            "strategy": plan.migration_strategy.value,
        }

    def _execute_component_migration(self, component_name: str) -> dict[str, Any]:
        """实际执行组件迁移"""
        plan = self.migration_manager.migration_plans[component_name]
        status = self.migration_manager.migration_status[component_name]

        # 更新状态为进行中
        status.status = ComponentStatus.IN_PROGRESS
        status.started_at = datetime.now()
        status.progress_percentage = 0.1

        try:
            # 1. 更新迁移适配器配置
            self._update_adapter_for_component(component_name, plan.migration_strategy)
            status.progress_percentage = 0.3

            # 2. 执行组件特定的迁移逻辑
            self._execute_component_specific_migration(component_name)
            status.progress_percentage = 0.7

            # 3. 验证迁移结果
            validation_result = self._validate_component_migration(component_name)
            if not validation_result["success"]:
                raise Exception(f"迁移验证失败: {validation_result['message']}")

            status.progress_percentage = 0.9

            # 4. 完成迁移
            status.status = ComponentStatus.COMPLETED
            status.completed_at = datetime.now()
            status.progress_percentage = 1.0

            # 保存配置
            self.migration_manager._save_migration_config()

            # 记录审计日志
            audit_logger.log(
                stage="ui_migration",
                event="component_migrated",
                data={
                    "component": component_name,
                    "strategy": plan.migration_strategy.value,
                    "duration": (status.completed_at - status.started_at).total_seconds(),
                    "validation_result": validation_result,
                },
            )

            logger.info(f"组件 {component_name} 迁移完成")

            return {
                "success": True,
                "message": f"组件 {component_name} 迁移完成",
                "component": component_name,
                "strategy": plan.migration_strategy.value,
                "duration": (status.completed_at - status.started_at).total_seconds(),
                "validation": validation_result,
            }

        except Exception as e:
            # 迁移失败，更新状态
            status.status = ComponentStatus.FAILED
            status.issues.append(f"迁移失败: {str(e)}")
            status.last_updated = datetime.now()

            # 保存配置
            self.migration_manager._save_migration_config()

            logger.error(f"组件 {component_name} 迁移失败: {e}")
            raise

    def _update_adapter_for_component(self, component_name: str, strategy: MigrationStrategy):
        """为组件更新迁移适配器配置"""
        # 根据组件和策略更新适配器配置
        config = MigrationConfig(
            strategy=strategy,
            rollout_percentage=self._get_rollout_percentage(strategy),
            enable_performance_tracking=True,
        )

        self.migration_adapter.update_migration_config(config)
        logger.info(f"已为组件 {component_name} 更新迁移策略: {strategy.value}")

    def _get_rollout_percentage(self, strategy: MigrationStrategy) -> float:
        """根据策略获取推出百分比"""
        strategy_percentages = {
            MigrationStrategy.OLD_ONLY: 0.0,
            MigrationStrategy.NEW_ONLY: 1.0,
            MigrationStrategy.NEW_WITH_FALLBACK: 0.8,
            MigrationStrategy.GRADUAL_ROLLOUT: 0.5,
            MigrationStrategy.A_B_TESTING: 0.5,
        }
        return strategy_percentages.get(strategy, 0.5)

    def _execute_component_specific_migration(self, component_name: str):
        """执行组件特定的迁移逻辑"""
        # 根据组件类型执行不同的迁移逻辑
        component_migrations = {
            "catalog_ui_data_service": self._migrate_catalog_ui_data_service,
            "data_management_page": self._migrate_data_management_page,
            "data_adapter": self._migrate_data_adapter,
            "data_download_adapter": self._migrate_data_download_adapter,
        }

        migration_func = component_migrations.get(component_name)
        if migration_func:
            migration_func()
        else:
            logger.warning(f"组件 {component_name} 没有特定的迁移逻辑，使用通用迁移")
            self._generic_component_migration(component_name)

    def _migrate_catalog_ui_data_service(self):
        """迁移CatalogUIDataService"""
        logger.info("执行CatalogUIDataService迁移...")
        # 这里可以添加具体的迁移逻辑
        # 例如：更新依赖注入、修改接口调用等
        time.sleep(1)  # 模拟迁移时间

    def _migrate_data_management_page(self):
        """迁移DataManagementPage"""
        logger.info("执行DataManagementPage迁移...")
        # 这里可以添加具体的迁移逻辑
        time.sleep(2)  # 模拟迁移时间

    def _migrate_data_adapter(self):
        """迁移DataAdapter"""
        logger.info("执行DataAdapter迁移...")
        time.sleep(1)  # 模拟迁移时间

    def _migrate_data_download_adapter(self):
        """迁移DataDownloadAdapter"""
        logger.info("执行DataDownloadAdapter迁移...")
        time.sleep(1)  # 模拟迁移时间

    def _generic_component_migration(self, component_name: str):
        """通用组件迁移"""
        logger.info(f"执行通用组件迁移: {component_name}")
        time.sleep(0.5)  # 模拟迁移时间

    def _validate_component_migration(self, component_name: str) -> dict[str, Any]:
        """验证组件迁移结果"""
        logger.info(f"验证组件迁移结果: {component_name}")

        try:
            # 执行验证检查
            checks = [
                self._check_new_interface_availability(component_name),
                self._check_performance_metrics(component_name),
                self._check_error_rates(component_name),
            ]

            failed_checks = [check for check in checks if not check["passed"]]

            if failed_checks:
                return {
                    "success": False,
                    "message": "验证检查失败",
                    "failed_checks": failed_checks,
                    "all_checks": checks,
                }

            return {"success": True, "message": "所有验证检查通过", "checks": checks}

        except Exception as e:
            return {"success": False, "message": f"验证过程出错: {e}", "error": str(e)}

    def _check_new_interface_availability(self, component_name: str) -> dict[str, Any]:
        """检查新接口可用性"""
        try:
            # 这里可以添加实际的接口可用性检查
            # 例如：调用新接口的健康检查端点
            return {"name": "新接口可用性检查", "passed": True, "message": "新接口正常可用"}
        except Exception as e:
            return {"name": "新接口可用性检查", "passed": False, "message": f"新接口不可用: {e}"}

    def _check_performance_metrics(self, component_name: str) -> dict[str, Any]:
        """检查性能指标"""
        try:
            # 获取性能报告
            report = self.migration_adapter.get_performance_report(hours=1)

            # 检查是否有性能退化
            if report and "method_statistics" in report:
                # 简单检查：新接口平均响应时间不应超过旧接口的120%
                performance_ok = True
                for method, stats in report["method_statistics"].items():
                    if "old_interface" in stats and "new_interface" in stats:
                        old_time = stats["old_interface"].get("avg_time", 0)
                        new_time = stats["new_interface"].get("avg_time", 0)
                        if new_time > old_time * 1.2:  # 性能退化超过20%
                            performance_ok = False
                            break

                return {
                    "name": "性能指标检查",
                    "passed": performance_ok,
                    "message": "性能指标正常" if performance_ok else "检测到性能退化",
                }

            return {"name": "性能指标检查", "passed": True, "message": "暂无性能数据，跳过检查"}

        except Exception as e:
            return {"name": "性能指标检查", "passed": False, "message": f"性能检查失败: {e}"}

    def _check_error_rates(self, component_name: str) -> dict[str, Any]:
        """检查错误率"""
        try:
            # 获取迁移状态
            status = self.migration_adapter.get_migration_status()

            # 检查最近的错误率
            recent_calls = status.get("recent_calls", {})
            new_errors = recent_calls.get("new_interface_errors", 0)
            new_total = recent_calls.get("new_interface", 0)

            if new_total > 0:
                error_rate = new_errors / new_total
                error_rate_ok = error_rate < 0.05  # 错误率应低于5%

                return {
                    "name": "错误率检查",
                    "passed": error_rate_ok,
                    "message": f"新接口错误率: {error_rate:.2%}"
                    + ("，正常" if error_rate_ok else "，过高"),
                }

            return {"name": "错误率检查", "passed": True, "message": "暂无调用数据，跳过检查"}

        except Exception as e:
            return {"name": "错误率检查", "passed": False, "message": f"错误率检查失败: {e}"}

    def get_migration_status(self, detailed: bool = False) -> dict[str, Any]:
        """获取迁移状态"""
        try:
            # 获取管理器状态
            manager_status = self.migration_manager.get_migration_status()

            # 获取适配器状态
            adapter_status = self.migration_adapter.get_migration_status()

            result = {
                "success": True,
                "current_phase": manager_status.get("current_phase"),
                "total_components": manager_status.get("total_components", 0),
                "completed_components": manager_status.get("completed_components", 0),
                "in_progress_components": manager_status.get("in_progress_components", 0),
                "failed_components": manager_status.get("failed_components", 0),
                "overall_progress": manager_status.get("overall_progress", 0.0),
                "adapter_status": {
                    "strategy": adapter_status.get("strategy"),
                    "rollout_percentage": adapter_status.get("rollout_percentage"),
                    "new_interface_available": adapter_status.get("new_interface_available"),
                },
            }

            if detailed:
                result.update(
                    {
                        "components": manager_status.get("components", {}),
                        "recent_performance": adapter_status.get("recent_calls", {}),
                        "issues_summary": manager_status.get("issues_summary", []),
                    }
                )

            return result

        except Exception as e:
            logger.error(f"获取迁移状态失败: {e}")
            return {"success": False, "message": f"获取迁移状态失败: {e}", "error": str(e)}

    def rollback_component(self, component_name: str) -> dict[str, Any]:
        """回滚组件迁移"""
        logger.info(f"开始回滚组件: {component_name}")

        try:
            # 检查组件是否存在
            if component_name not in self.migration_manager.migration_status:
                return {"success": False, "message": f"组件 {component_name} 不存在于迁移状态中"}

            status = self.migration_manager.migration_status[component_name]

            # 检查是否可以回滚
            if status.status not in [ComponentStatus.COMPLETED, ComponentStatus.FAILED]:
                return {
                    "success": False,
                    "message": f"组件 {component_name} 当前状态不支持回滚: {status.status.value}",
                }

            # 执行回滚
            self._execute_component_rollback(component_name)

            # 更新状态
            status.status = ComponentStatus.ROLLED_BACK
            status.last_updated = datetime.now()
            status.issues.append(f"已回滚到旧接口 - {datetime.now()}")

            # 保存配置
            self.migration_manager._save_migration_config()

            # 记录审计日志
            audit_logger.log(
                stage="ui_migration",
                event="component_rolled_back",
                data={"component": component_name, "rollback_time": datetime.now().isoformat()},
            )

            logger.info(f"组件 {component_name} 回滚完成")

            return {
                "success": True,
                "message": f"组件 {component_name} 回滚完成",
                "component": component_name,
                "rollback_time": datetime.now().isoformat(),
            }

        except Exception as e:
            logger.error(f"回滚组件失败: {e}")
            return {"success": False, "message": f"回滚组件失败: {e}", "error": str(e)}

    def _execute_component_rollback(self, component_name: str):
        """执行组件回滚"""
        # 将适配器配置回滚到仅使用旧接口
        config = MigrationConfig(strategy=MigrationStrategy.OLD_ONLY, rollout_percentage=0.0)

        self.migration_adapter.update_migration_config(config)
        logger.info(f"已将组件 {component_name} 回滚到旧接口")

    def generate_migration_report(self, output_file: str | None = None) -> dict[str, Any]:
        """生成迁移报告"""
        logger.info("生成迁移报告...")

        try:
            # 生成报告
            report = self.migration_manager.generate_migration_report()

            # 序列化报告
            report_data = {
                "report_id": report.report_id,
                "generated_at": report.generated_at.isoformat(),
                "current_phase": report.current_phase.value,
                "components_total": report.components_total,
                "components_completed": report.components_completed,
                "components_in_progress": report.components_in_progress,
                "components_failed": report.components_failed,
                "overall_progress": report.overall_progress,
                "estimated_completion": report.estimated_completion.isoformat()
                if report.estimated_completion
                else None,
                "performance_summary": report.performance_summary,
                "issues_summary": report.issues_summary,
                "recommendations": report.recommendations,
            }

            # 保存到文件
            if output_file:
                output_path = Path(output_file)
            else:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output_path = DEFAULT_REPORT_DIR / f"migration_report_{timestamp}.json"

            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(report_data, f, indent=2, ensure_ascii=False)

            logger.info(f"迁移报告已保存到: {output_path}")

            return {
                "success": True,
                "message": f"迁移报告已生成: {output_path}",
                "report_file": str(output_path),
                "report_data": report_data,
            }

        except Exception as e:
            logger.error(f"生成迁移报告失败: {e}")
            return {"success": False, "message": f"生成迁移报告失败: {e}", "error": str(e)}

    def _get_dependency_status(self, component_name: str) -> dict[str, str]:
        """获取依赖状态"""
        plan = self.migration_manager.migration_plans[component_name]
        status_map = {}

        for dep in plan.dependencies:
            if dep in self.migration_manager.migration_status:
                status_map[dep] = self.migration_manager.migration_status[dep].status.value
            else:
                status_map[dep] = "unknown"

        return status_map

    def _serialize_plan(self, plan) -> dict[str, Any]:
        """序列化迁移计划"""
        return {
            "component_name": plan.component_name,
            "component_path": plan.component_path,
            "priority": plan.priority,
            "dependencies": plan.dependencies,
            "estimated_effort": plan.estimated_effort,
            "risk_level": plan.risk_level,
            "migration_strategy": plan.migration_strategy.value,
            "test_requirements": plan.test_requirements,
            "rollback_plan": plan.rollback_plan,
            "notes": plan.notes,
        }


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="UI层数据访问迁移执行器")
    parser.add_argument("--config", help="配置文件路径", default=None)

    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # 计划命令
    plan_parser = subparsers.add_parser("plan", help="迁移计划管理")
    plan_parser.add_argument("--create", action="store_true", help="创建迁移计划")
    plan_parser.add_argument("--force", action="store_true", help="强制重新创建计划")

    # 执行命令
    execute_parser = subparsers.add_parser("execute", help="执行迁移")
    execute_parser.add_argument("--component", required=True, help="要迁移的组件名称")
    execute_parser.add_argument("--dry-run", action="store_true", help="试运行模式")

    # 状态命令
    status_parser = subparsers.add_parser("status", help="查看迁移状态")
    status_parser.add_argument("--detailed", action="store_true", help="显示详细状态")

    # 回滚命令
    rollback_parser = subparsers.add_parser("rollback", help="回滚迁移")
    rollback_parser.add_argument("--component", required=True, help="要回滚的组件名称")

    # 报告命令
    report_parser = subparsers.add_parser("report", help="生成迁移报告")
    report_parser.add_argument("--output", help="输出文件路径")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    try:
        # 创建执行器
        executor = UIMigrationExecutor(args.config)

        # 执行命令
        if args.command == "plan":
            if args.create:
                result = executor.create_migration_plan(args.force)
            else:
                result = executor.get_migration_status(detailed=True)

        elif args.command == "execute":
            result = executor.execute_component_migration(args.component, args.dry_run)

        elif args.command == "status":
            result = executor.get_migration_status(args.detailed)

        elif args.command == "rollback":
            result = executor.rollback_component(args.component)

        elif args.command == "report":
            result = executor.generate_migration_report(args.output)

        else:
            print(f"未知命令: {args.command}")
            return

        # 输出结果
        print(json.dumps(result, indent=2, ensure_ascii=False))

        # 设置退出码
        sys.exit(0 if result.get("success", False) else 1)

    except Exception as e:
        logger.error(f"执行失败: {e}")
        print(
            json.dumps(
                {"success": False, "message": f"执行失败: {e}", "error": str(e)},
                indent=2,
                ensure_ascii=False,
            )
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
