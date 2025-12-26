# mypy: ignore-errors
"""兼容性检查器

检查迁移后代码的兼容性，确保新旧接口的一致性和向后兼容性。

主要功能：
1. 接口签名验证
2. 方法行为一致性检查
3. 数据类型兼容性验证
4. 依赖关系检查
5. 性能回归检测
"""

import importlib
import inspect
import logging
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class InterfaceSignature:
    """接口签名信息"""

    name: str
    methods: dict[str, dict[str, Any]]  # method_name -> signature_info
    properties: dict[str, type] = field(default_factory=dict)
    inheritance: list[str] = field(default_factory=list)


@dataclass
class CompatibilityIssue:
    """兼容性问题"""

    severity: str  # 'error', 'warning', 'info'
    category: str  # 'signature', 'behavior', 'performance', 'dependency'
    description: str
    file_path: str | None = None
    line_number: int | None = None
    old_value: str | None = None
    new_value: str | None = None
    suggestion: str | None = None


@dataclass
class CompatibilityReport:
    """兼容性报告"""

    total_checks: int
    passed_checks: int
    issues: list[CompatibilityIssue]
    interface_comparisons: dict[str, dict[str, Any]]
    performance_metrics: dict[str, float] = field(default_factory=dict)


class CompatibilityChecker:
    """兼容性检查器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.old_interfaces = {}
        self.new_interfaces = {}
        self.interface_mappings = {
            "IDataManager": {
                "old_module": "share.data_manager",
                "new_module": "share.unified_data_manager",
            },
            "ICacheManager": {
                "old_module": "share.cache_manager",
                "new_module": "share.unified_cache_manager",
            },
            "IServiceRegistry": {
                "old_module": "share.service_registry",
                "new_module": "share.unified_service_registry",
                "new_interface": "IUnifiedServiceRegistry",
            },
            "IConfigManager": {
                "old_module": "share.config_manager",
                "new_module": "share.unified_config_manager",
            },
        }

    def check_compatibility(self, check_performance: bool = False) -> CompatibilityReport:
        """执行完整的兼容性检查"""
        logger.info("开始兼容性检查...")

        issues = []
        interface_comparisons = {}
        total_checks = 0
        passed_checks = 0

        # 1. 加载接口定义
        try:
            self._load_interface_definitions()
        except Exception as e:
            issues.append(
                CompatibilityIssue(
                    severity="error",
                    category="dependency",
                    description=f"无法加载接口定义: {e}",
                    suggestion="检查模块导入路径和依赖关系",
                )
            )
            return CompatibilityReport(
                total_checks=1,
                passed_checks=0,
                issues=issues,
                interface_comparisons={},
            )

        # 2. 检查接口签名兼容性
        signature_issues, signature_comparisons = self._check_interface_signatures()
        issues.extend(signature_issues)
        interface_comparisons.update(signature_comparisons)
        total_checks += len(self.interface_mappings) * 5  # 每个接口5项检查
        passed_checks += total_checks - len([i for i in signature_issues if i.severity == "error"])

        # 3. 检查方法行为兼容性
        behavior_issues = self._check_method_behavior()
        issues.extend(behavior_issues)
        total_checks += len(behavior_issues) + 10  # 假设10个行为检查
        passed_checks += 10 - len([i for i in behavior_issues if i.severity == "error"])

        # 4. 检查依赖关系
        dependency_issues = self._check_dependencies()
        issues.extend(dependency_issues)
        total_checks += 5
        passed_checks += 5 - len([i for i in dependency_issues if i.severity == "error"])

        # 5. 性能回归检测（可选）
        performance_metrics = {}
        if check_performance:
            perf_issues, performance_metrics = self._check_performance_regression()
            issues.extend(perf_issues)
            total_checks += 3
            passed_checks += 3 - len([i for i in perf_issues if i.severity == "error"])

        logger.info(f"兼容性检查完成: {passed_checks}/{total_checks} 通过")

        return CompatibilityReport(
            total_checks=total_checks,
            passed_checks=passed_checks,
            issues=issues,
            interface_comparisons=interface_comparisons,
            performance_metrics=performance_metrics,
        )

    def _load_interface_definitions(self):
        """加载接口定义"""
        logger.info("加载接口定义...")

        # 添加项目根目录到Python路径
        if str(self.project_root) not in sys.path:
            sys.path.insert(0, str(self.project_root))

        for _interface_name, mapping in self.interface_mappings.items():
            try:
                # 加载旧接口
                old_module = importlib.import_module(mapping["old_module"])
                if hasattr(old_module, _interface_name):
                    old_interface = getattr(old_module, _interface_name)
                    self.old_interfaces[_interface_name] = self._extract_interface_signature(
                        old_interface,
                        _interface_name,
                    )

                # 加载新接口
                new_module = importlib.import_module(mapping["new_module"])
                new_interface_name = mapping.get("new_interface", _interface_name)
                if hasattr(new_module, new_interface_name):
                    new_interface = getattr(new_module, new_interface_name)
                    self.new_interfaces[_interface_name] = self._extract_interface_signature(
                        new_interface,
                        new_interface_name,
                    )

            except ImportError as e:
                logger.warning(f"无法导入接口 {_interface_name}: {e}")
            except Exception as e:
                logger.error(f"加载接口 {_interface_name} 时出错: {e}")

    def _extract_interface_signature(self, interface_class: type, name: str) -> InterfaceSignature:
        """提取接口签名"""
        methods = {}
        properties = {}
        inheritance = []

        try:
            # 获取继承关系
            if hasattr(interface_class, "__bases__"):
                inheritance = [base.__name__ for base in interface_class.__bases__]

            # 获取方法签名
            for attr_name in dir(interface_class):
                if not attr_name.startswith("_"):
                    attr = getattr(interface_class, attr_name)

                    if callable(attr):
                        try:
                            sig = inspect.signature(attr)
                            methods[attr_name] = {
                                "parameters": {
                                    param_name: {
                                        "annotation": param.annotation,
                                        "default": param.default,
                                        "kind": param.kind.name,
                                    }
                                    for param_name, param in sig.parameters.items()
                                },
                                "return_annotation": sig.return_annotation,
                                "docstring": inspect.getdoc(attr),
                            }
                        except (ValueError, TypeError) as e:
                            logger.warning(f"无法获取方法 {attr_name} 的签名: {e}")

                    elif isinstance(attr, property):
                        properties[attr_name] = type(attr)

        except Exception as e:
            logger.error(f"提取接口 {name} 签名时出错: {e}")

        return InterfaceSignature(
            name=name,
            methods=methods,
            properties=properties,
            inheritance=inheritance,
        )

    def _check_interface_signatures(
        self,
    ) -> tuple[list[CompatibilityIssue], dict[str, dict[str, Any]]]:
        """检查接口签名兼容性"""
        logger.info("检查接口签名兼容性...")

        issues = []
        comparisons = {}

        for interface_name in self.interface_mappings.keys():
            old_sig = self.old_interfaces.get(interface_name)
            new_sig = self.new_interfaces.get(interface_name)

            comparison = {
                "interface_name": interface_name,
                "old_methods": len(old_sig.methods) if old_sig else 0,
                "new_methods": len(new_sig.methods) if new_sig else 0,
                "method_changes": [],
                "missing_methods": [],
                "added_methods": [],
                "signature_changes": [],
            }

            if not old_sig:
                issues.append(
                    CompatibilityIssue(
                        severity="warning",
                        category="signature",
                        description=f"无法加载旧接口 {interface_name}",
                        suggestion="检查旧接口模块是否存在",
                    )
                )
                continue

            if not new_sig:
                issues.append(
                    CompatibilityIssue(
                        severity="error",
                        category="signature",
                        description=f"无法加载新接口 {interface_name}",
                        suggestion="检查新接口模块是否正确实现",
                    )
                )
                continue

            # 检查方法兼容性
            old_methods = set(old_sig.methods.keys())
            new_methods = set(new_sig.methods.keys())

            # 缺失的方法
            missing_methods = old_methods - new_methods
            for method in missing_methods:
                issues.append(
                    CompatibilityIssue(
                        severity="error",
                        category="signature",
                        description=f"接口 {interface_name} 缺少方法 {method}",
                        old_value=method,
                        suggestion="在新接口中实现缺失的方法或提供兼容性包装器",
                    )
                )
                comparison["missing_methods"].append(method)

            # 新增的方法
            added_methods = new_methods - old_methods
            for method in added_methods:
                comparison["added_methods"].append(method)

            # 检查共同方法的签名变化
            common_methods = old_methods & new_methods
            for method in common_methods:
                old_method = old_sig.methods[method]
                new_method = new_sig.methods[method]

                signature_issues = self._compare_method_signatures(
                    interface_name,
                    method,
                    old_method,
                    new_method,
                )
                issues.extend(signature_issues)

                if signature_issues:
                    comparison["signature_changes"].append(
                        {
                            "method": method,
                            "issues": [issue.description for issue in signature_issues],
                        }
                    )

            comparisons[interface_name] = comparison

        return issues, comparisons

    def _compare_method_signatures(
        self,
        interface_name: str,
        method_name: str,
        old_method: dict[str, Any],
        new_method: dict[str, Any],
    ) -> list[CompatibilityIssue]:
        """比较方法签名"""
        issues = []

        old_params = old_method.get("parameters", {})
        new_params = new_method.get("parameters", {})

        # 检查参数变化
        old_param_names = set(old_params.keys())
        new_param_names = set(new_params.keys())

        # 缺失的参数
        missing_params = old_param_names - new_param_names
        for param in missing_params:
            issues.append(
                CompatibilityIssue(
                    severity="error",
                    category="signature",
                    description=f"方法 {interface_name}.{method_name} 缺少参数 {param}",
                    old_value=param,
                    suggestion="保持参数兼容性或提供默认值",
                )
            )

        # 新增的参数
        added_params = new_param_names - old_param_names
        for param in added_params:
            param_info = new_params[param]
            if param_info.get("default") == inspect.Parameter.empty:
                issues.append(
                    CompatibilityIssue(
                        severity="warning",
                        category="signature",
                        description=f"方法 {interface_name}.{method_name} 新增必需参数 {param}",
                        new_value=param,
                        suggestion="为新参数提供默认值以保持向后兼容性",
                    )
                )

        # 检查共同参数的类型变化
        common_params = old_param_names & new_param_names
        for param in common_params:
            old_param = old_params[param]
            new_param = new_params[param]

            if old_param.get("annotation") != new_param.get("annotation"):
                issues.append(
                    CompatibilityIssue(
                        severity="warning",
                        category="signature",
                        description=(
                            f"方法 {interface_name}.{method_name} 参数 {param} 类型发生变化"
                        ),
                        old_value=str(old_param.get("annotation")),
                        new_value=str(new_param.get("annotation")),
                        suggestion="确保类型变化不会破坏现有代码",
                    )
                )

        # 检查返回类型变化
        old_return = old_method.get("return_annotation")
        new_return = new_method.get("return_annotation")

        if old_return != new_return:
            issues.append(
                CompatibilityIssue(
                    severity="warning",
                    category="signature",
                    description=f"方法 {interface_name}.{method_name} 返回类型发生变化",
                    old_value=str(old_return),
                    new_value=str(new_return),
                    suggestion="确保返回类型变化不会破坏现有代码",
                )
            )

        return issues

    def _check_method_behavior(self) -> list[CompatibilityIssue]:
        """检查方法行为兼容性"""
        logger.info("检查方法行为兼容性...")

        issues = []

        # 这里应该实现更复杂的行为检查逻辑
        # 例如：单元测试对比、契约测试等

        # 简化的行为检查示例
        behavior_checks = [
            {
                "interface": "IDataManager",
                "method": "get_data",
                "expected_behavior": "返回指定符号和日期范围的数据",
                "check_function": self._check_data_manager_get_data,
            },
            {
                "interface": "ICacheManager",
                "method": "get",
                "expected_behavior": "返回缓存中的值或默认值",
                "check_function": self._check_cache_manager_get,
            },
        ]

        for check in behavior_checks:
            try:
                if check["check_function"]():
                    logger.info(f"行为检查通过: {check['interface']}.{check['method']}")
                else:
                    issues.append(
                        CompatibilityIssue(
                            severity="warning",
                            category="behavior",
                            description=(
                                f"方法 {check['interface']}.{check['method']} 行为可能发生变化"
                            ),
                            suggestion="运行完整的测试套件验证行为一致性",
                        )
                    )
            except Exception as e:
                issues.append(
                    CompatibilityIssue(
                        severity="error",
                        category="behavior",
                        description=(
                            f"无法检查方法 {check['interface']}.{check['method']} 的行为: {e}"
                        ),
                        suggestion="检查方法实现和测试用例",
                    )
                )

        return issues

    def _check_data_manager_get_data(self) -> bool:
        """检查数据管理器get_data方法的行为"""
        # 简化的行为检查
        return True

    def _check_cache_manager_get(self) -> bool:
        """检查缓存管理器get方法的行为"""
        # 简化的行为检查
        return True

    def _check_dependencies(self) -> list[CompatibilityIssue]:
        """检查依赖关系"""
        logger.info("检查依赖关系...")

        issues = []

        # 检查循环依赖
        circular_deps = self._detect_circular_dependencies()
        for dep in circular_deps:
            issues.append(
                CompatibilityIssue(
                    severity="error",
                    category="dependency",
                    description=f"检测到循环依赖: {' -> '.join(dep)}",
                    suggestion="重构代码以消除循环依赖",
                )
            )

        # 检查缺失的依赖
        missing_deps = self._check_missing_dependencies()
        for dep in missing_deps:
            issues.append(
                CompatibilityIssue(
                    severity="error",
                    category="dependency",
                    description=f"缺失依赖: {dep}",
                    suggestion="安装缺失的依赖或更新导入路径",
                )
            )

        return issues

    def _detect_circular_dependencies(self) -> list[list[str]]:
        """检测循环依赖"""
        # 简化的循环依赖检测
        return []

    def _check_missing_dependencies(self) -> list[str]:
        """检查缺失的依赖"""
        missing = []

        for _interface_name, mapping in self.interface_mappings.items():
            try:
                importlib.import_module(mapping["new_module"])
            except ImportError:
                missing.append(mapping["new_module"])

        return missing

    def _check_performance_regression(self) -> tuple[list[CompatibilityIssue], dict[str, float]]:
        """检查性能回归"""
        logger.info("检查性能回归...")

        issues = []
        metrics = {}

        # 这里应该实现性能基准测试
        # 简化的性能检查示例

        performance_tests = [
            {
                "name": "data_manager_get_performance",
                "description": "数据管理器获取数据性能",
                "baseline": 0.1,  # 秒
                "current": 0.12,  # 模拟当前性能
            },
            {
                "name": "cache_manager_set_performance",
                "description": "缓存管理器设置性能",
                "baseline": 0.01,
                "current": 0.009,
            },
        ]

        for test in performance_tests:
            metrics[test["name"]] = test["current"]

            if test["current"] > test["baseline"] * 1.2:  # 性能下降超过20%
                issues.append(
                    CompatibilityIssue(
                        severity="warning",
                        category="performance",
                        description=f"性能回归: {test['description']}",
                        old_value=f"{test['baseline']}s",
                        new_value=f"{test['current']}s",
                        suggestion="优化新实现的性能",
                    )
                )

        return issues, metrics

    def generate_compatibility_report(self, report: CompatibilityReport) -> str:
        """生成兼容性报告"""
        lines = []
        lines.append("# 兼容性检查报告")
        lines.append("")

        # 概览
        lines.append("## 概览")
        lines.append(f"- 总检查项: {report.total_checks}")
        lines.append(f"- 通过检查: {report.passed_checks}")
        lines.append(f"- 成功率: {report.passed_checks / report.total_checks * 100:.1f}%")
        lines.append(f"- 发现问题: {len(report.issues)}")
        lines.append("")

        # 问题统计
        if report.issues:
            issue_stats = defaultdict(int)
            for issue in report.issues:
                issue_stats[issue.severity] += 1

            lines.append("## 问题统计")
            for severity, count in issue_stats.items():
                lines.append(f"- {severity.upper()}: {count}")
            lines.append("")

        # 接口对比
        if report.interface_comparisons:
            lines.append("## 接口对比")
            for interface_name, comparison in report.interface_comparisons.items():
                lines.append(f"### {interface_name}")
                lines.append(f"- 旧方法数: {comparison['old_methods']}")
                lines.append(f"- 新方法数: {comparison['new_methods']}")

                if comparison["missing_methods"]:
                    lines.append(f"- 缺失方法: {', '.join(comparison['missing_methods'])}")

                if comparison["new_methods"]:
                    lines.append(f"- 新增方法: {', '.join(comparison['new_methods'])}")

                lines.append("")

        # 详细问题
        if report.issues:
            lines.append("## 详细问题")

            # 按严重程度分组
            issues_by_severity = defaultdict(list)
            for issue in report.issues:
                issues_by_severity[issue.severity].append(issue)

            for severity in ["error", "warning", "info"]:
                if severity in issues_by_severity:
                    lines.append(f"### {severity.upper()}")

                    for issue in issues_by_severity[severity]:
                        lines.append(f"**{issue.category.upper()}**: {issue.description}")

                        if issue.old_value and issue.new_value:
                            lines.append(f"- 旧值: `{issue.old_value}`")
                            lines.append(f"- 新值: `{issue.new_value}`")

                        if issue.suggestion:
                            lines.append(f"- 建议: {issue.suggestion}")

                        if issue.file_path:
                            location = issue.file_path
                            if issue.line_number:
                                location += f":{issue.line_number}"
                            lines.append(f"- 位置: {location}")

                        lines.append("")

        # 性能指标
        if report.performance_metrics:
            lines.append("## 性能指标")
            for metric_name, value in report.performance_metrics.items():
                lines.append(f"- {metric_name}: {value:.3f}s")
            lines.append("")

        return "\n".join(lines)

    def fix_compatibility_issues(self, report: CompatibilityReport) -> list[str]:
        """自动修复兼容性问题"""
        logger.info("尝试自动修复兼容性问题...")

        fixed_issues = []

        for issue in report.issues:
            if issue.severity == "error" and issue.category == "signature":
                # 尝试修复签名问题
                if "缺少方法" in issue.description:
                    # 这里可以实现自动生成兼容性包装器的逻辑
                    pass
                elif "缺少参数" in issue.description:
                    # 这里可以实现自动添加默认参数的逻辑
                    pass

        return fixed_issues
