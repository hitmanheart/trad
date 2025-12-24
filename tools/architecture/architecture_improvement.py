#!/usr/bin/env python3
"""
文件路径：tools/architecture/architecture_improvement.py
文件名：architecture_improvement.py
功能：基于架构报告与复杂度报告生成“改进计划/行动项/优先级”（落盘到 reports/improvement）。

注意：
- 本脚本会读取 reports/architecture 与 reports/complexity 的最新报告（按 mtime），并生成改进计划 JSON。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureImprovement:
    """架构改进优先级机制"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports"
        self.improvement_dir = self.reports_dir / "improvement"
        self.improvement_dir.mkdir(parents=True, exist_ok=True)

    def generate_improvement_plan(self) -> dict[str, Any]:
        """生成架构改进计划"""
        # 加载报告
        arch_report = self._load_latest_architecture_report()
        complexity_report = self._load_latest_complexity_report()

        if not arch_report and not complexity_report:
            print("⚠️ 无架构报告或复杂度报告,请先运行相关分析脚本")
            return {}

        # 生成改进计划
        plan = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "violation_fixes": self._generate_violation_fixes(arch_report),
            "complexity_improvements": self._generate_complexity_improvements(complexity_report),
            "refactoring_priorities": self._calculate_refactoring_priorities(
                arch_report, complexity_report,
            ),
            "action_items": [],
            "progress_tracking": self._load_progress_tracking(),
        }

        # 生成行动项
        plan["action_items"] = self._generate_action_items(plan)

        # 保存改进计划
        plan_file = self.improvement_dir / (
            f"improvement_plan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(plan_file, "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=2, ensure_ascii=False)

        print(f"📋 架构改进计划已生成: {plan_file}")
        return plan

    def _load_latest_architecture_report(self) -> dict[str, Any] | None:
        """加载最新的架构报告"""
        arch_dir = self.reports_dir / "architecture"
        if not arch_dir.exists():
            return None

        reports = list(arch_dir.glob("architecture_report_*.json"))
        if not reports:
            return None

        latest_report = max(reports, key=lambda x: x.stat().st_mtime)
        try:
            with open(latest_report, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"⚠️ 加载架构报告失败: {e}")
            return None

    def _load_latest_complexity_report(self) -> dict[str, Any] | None:
        """加载最新的复杂度报告"""
        complexity_dir = self.reports_dir / "complexity"
        if not complexity_dir.exists():
            return None

        reports = list(complexity_dir.glob("complexity_report_*.json"))
        if not reports:
            return None

        latest_report = max(reports, key=lambda x: x.stat().st_mtime)
        try:
            with open(latest_report, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"⚠️ 加载复杂度报告失败: {e}")
            return None

    def _generate_violation_fixes(self, arch_report: dict[str, Any] | None) -> list[dict[str, Any]]:
        """生成违规修复建议"""
        if not arch_report or not arch_report.get("import_linter", {}).get("violations"):
            return []

        fixes = []
        violations = arch_report["import_linter"]["violations"]

        # 按违规类型分组
        violation_groups = {}
        for violation in violations:
            contract = violation.get("contract", "Unknown")
            if contract not in violation_groups:
                violation_groups[contract] = []
            violation_groups[contract].append(violation)

        for contract, contract_violations in violation_groups.items():
            fix_suggestion = self._suggest_violation_fix(contract, contract_violations)
            if fix_suggestion:
                fixes.append(fix_suggestion)

        return fixes

    def _suggest_violation_fix(
        self, contract: str, violations: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """为特定违规类型建议修复方案"""
        fix = {
            "contract": contract,
            "violation_count": len(violations),
            "priority": (
                "high" if len(violations) > 10
                else "medium" if len(violations) > 5
                else "low"
            ),
            "suggestions": [],
            "estimated_effort": "unknown",
        }

        # 根据违规类型生成建议
        if "infra" in contract and "services" in contract:
            fix["suggestions"] = [
                "在 infra 层创建适配接口,避免直接依赖 services",
                "使用依赖注入容器管理服务依赖",
                "考虑将共享逻辑提取到 core 层",
            ]
            fix["estimated_effort"] = "medium"
        elif "core" in contract and "services" in contract:
            fix["suggestions"] = [
                "将服务实现移出 core 层",
                "在 core 层定义接口,在 services 层实现",
                "使用工厂模式解耦依赖关系",
            ]
            fix["estimated_effort"] = "high"
        else:
            fix["suggestions"] = [
                "检查导入关系是否合理",
                "考虑重新组织模块结构",
                "使用接口隔离原则",
            ]
            fix["estimated_effort"] = "low"

        return fix

    def _generate_complexity_improvements(
        self, complexity_report: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        """生成复杂度改进建议"""
        if not complexity_report:
            return []

        improvements = []

        # 高复杂度函数改进
        if complexity_report.get("cyclomatic_complexity", {}).get("high_complexity"):
            high_complexity = complexity_report["cyclomatic_complexity"]["high_complexity"]
            improvements.append(
                {
                    "type": "cyclomatic_complexity",
                    "count": len(high_complexity),
                    "priority": "high",
                    "suggestion": "重构高圈复杂度函数,分解为更小的函数",
                    "targets": high_complexity[:10],  # 显示前10个
                    "estimated_effort": "high",
                },
            )

        # 高认知复杂度函数改进
        if complexity_report.get("cognitive_complexity", {}).get("high_cognitive"):
            high_cognitive = complexity_report["cognitive_complexity"]["high_cognitive"]
            improvements.append(
                {
                    "type": "cognitive_complexity",
                    "count": len(high_cognitive),
                    "priority": "high",
                    "suggestion": "简化高认知复杂度函数,减少嵌套层级",
                    "targets": high_cognitive[:10],
                    "estimated_effort": "medium",
                },
            )

        # 重复代码改进
        if complexity_report.get("duplicate_code", {}).get("total_duplicates", 0) > 10:
            duplicates = complexity_report["duplicate_code"]["total_duplicates"]
            improvements.append(
                {
                    "type": "duplicate_code",
                    "count": duplicates,
                    "priority": "medium",
                    "suggestion": "提取重复代码为共享函数或模块",
                    "estimated_effort": "medium",
                },
            )

        # 大函数改进
        if complexity_report.get("large_functions", {}).get("total_large", 0) > 20:
            large_functions = complexity_report["large_functions"]["total_large"]
            improvements.append(
                {
                    "type": "large_functions",
                    "count": large_functions,
                    "priority": "low",
                    "suggestion": "分解大函数和大类为更小的单元",
                    "estimated_effort": "low",
                },
            )

        return improvements

    def _calculate_refactoring_priorities(
        self, arch_report: dict[str, Any] | None, complexity_report: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        """计算重构优先级"""
        priorities = []

        # 收集需要重构的文件
        file_scores = {}

        # 对于架构违规评分
        if arch_report and arch_report.get("import_linter", {}).get("violations"):
            for violation in arch_report["import_linter"]["violations"]:
                import_info = violation.get("import", "")
                if " -> " in import_info:
                    file_path = import_info.split(" -> ")[0].replace(".", "/") + ".py"
                    if file_path not in file_scores:
                        file_scores[file_path] = {"score": 0, "reasons": []}
                    file_scores[file_path]["score"] += 10
                    file_scores[file_path]["reasons"].append("架构违规")

        # 对于复杂度评分
        if complexity_report:
            # 高复杂度函数
            if complexity_report.get("cyclomatic_complexity", {}).get("high_complexity"):
                for func in complexity_report["cyclomatic_complexity"]["high_complexity"]:
                    file_path = func.get("file", "")
                    if file_path not in file_scores:
                        file_scores[file_path] = {"score": 0, "reasons": []}
                    file_scores[file_path]["score"] += func.get("complexity", 0)
                    file_scores[file_path]["reasons"].append("高圈复杂度")

            # 大函数
            if complexity_report.get("large_functions", {}).get("large_functions"):
                for func in complexity_report["large_functions"]["large_functions"]:
                    file_path = func.get("file", "")
                    if file_path not in file_scores:
                        file_scores[file_path] = {"score": 0, "reasons": []}
                    file_scores[file_path]["score"] += func.get("line_count", 0) // 10
                    file_scores[file_path]["reasons"].append("大函数")

        # 排序生成优先级列表
        sorted_files = sorted(file_scores.items(), key=lambda x: x[1]["score"], reverse=True)

        for file_path, info in sorted_files[:20]:  # 取前20个
            priority = "high" if info["score"] > 50 else "medium" if info["score"] > 20 else "low"
            priorities.append(
                {
                    "file": file_path,
                    "score": info["score"],
                    "priority": priority,
                    "reasons": list(set(info["reasons"])),
                    "estimated_effort": self._estimate_refactoring_effort(info["score"]),
                },
            )

        return priorities

    def _estimate_refactoring_effort(self, score: int) -> str:
        """估算重构工作量"""
        if score > 100:
            return "very_high"
        if score > 50:
            return "high"
        if score > 20:
            return "medium"
        return "low"

    def _generate_action_items(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        """生成行动项"""
        action_items = []

        # 对于违规修复生成行动项
        for fix in plan.get("violation_fixes", []):
            if fix["priority"] in ["high", "medium"]:
                action_items.append(
                    {
                        "id": f"fix_violation_{len(action_items) + 1}",
                        "type": "violation_fix",
                        "title": f"修复 {fix['contract']} 违规",
                        "description": f"修复 {fix['violation_count']} 个架构违规",
                        "priority": fix["priority"],
                        "estimated_effort": fix["estimated_effort"],
                        "suggestions": fix["suggestions"],
                        "status": "pending",
                        "created_at": datetime.now().isoformat(),
                    },
                )

        # 对于复杂度改进生成行动项
        for improvement in plan.get("complexity_improvements", []):
            if improvement["priority"] in ["high", "medium"]:
                action_items.append(
                    {
                        "id": f"improve_complexity_{len(action_items) + 1}",
                        "type": "complexity_improvement",
                        "title": f"改进 {improvement['type']}",
                        "description": f"修复 {improvement['count']} 个{improvement['type']}问题",
                        "priority": improvement["priority"],
                        "estimated_effort": improvement["estimated_effort"],
                        "suggestion": improvement["suggestion"],
                        "status": "pending",
                        "created_at": datetime.now().isoformat(),
                    },
                )

        # 对于重构优先级生成行动项
        high_priority_files = [
            p for p in plan.get("refactoring_priorities", []) if p["priority"] == "high"
        ]
        for file_info in high_priority_files[:5]:  # 前5个高优先级文件
            action_items.append(
                {
                    "id": f"refactor_file_{len(action_items) + 1}",
                    "type": "file_refactoring",
                    "title": f"重构文件 {file_info['file']}",
                    "description": f"原因: {', '.join(file_info['reasons'])}",
                    "priority": file_info["priority"],
                    "estimated_effort": file_info["estimated_effort"],
                    "file": file_info["file"],
                    "score": file_info["score"],
                    "status": "pending",
                    "created_at": datetime.now().isoformat(),
                },
            )

        return action_items

    def _load_progress_tracking(self) -> dict[str, Any]:
        """加载进度跟踪信息"""
        progress_file = self.improvement_dir / "progress_tracking.json"
        if progress_file.exists():
            try:
                with open(progress_file, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"completed_items": [], "in_progress_items": [], "metrics_history": []}

    def update_progress(self, action_item_id: str, status: str, notes: str = ""):
        """更新行动项进度"""
        progress = self._load_progress_tracking()

        # 更新信息
        update_info = {
            "id": action_item_id,
            "status": status,
            "updated_at": datetime.now().isoformat(),
            "notes": notes,
        }

        if status == "completed":
            progress["completed_items"].append(update_info)
            # 从进行中移除
            progress["in_progress_items"] = [
                item for item in progress["in_progress_items"] if item["id"] != action_item_id
            ]
        elif status == "in_progress":
            # 检查是否已存在
            existing = next(
                (item for item in progress["in_progress_items"] if item["id"] == action_item_id),
                None,
            )
            if existing:
                existing.update(update_info)
            else:
                progress["in_progress_items"].append(update_info)

        # 保存进度
        progress_file = self.improvement_dir / "progress_tracking.json"
        with open(progress_file, "w", encoding="utf-8") as f:
            json.dump(progress, f, indent=2, ensure_ascii=False)

        print(f"✅ 已更新 {action_item_id} 状态为: {status}")


def main():
    """CLI 主入口"""
    parser = argparse.ArgumentParser(description="生成架构改进计划（reports/improvement）")
    parser.add_argument(
        "--project-root",
        default=".",
        help="项目根目录（默认：.）",
    )
    args = parser.parse_args()

    improvement = ArchitectureImprovement(project_root=str(args.project_root))
    plan = improvement.generate_improvement_plan()

    if not plan:
        return

    # 打印摘要
    print("\n=== 架构改进计划摘要 ===")
    violation_fixes = len(plan.get("violation_fixes", []))
    complexity_improvements = len(plan.get("complexity_improvements", []))
    action_items = len(plan.get("action_items", []))

    print(f"违规修复建议: {violation_fixes} 项")
    print(f"复杂度改进建议: {complexity_improvements} 项")
    print(f"生成行动项: {action_items} 项")

    # 显示高优先级行动项
    high_priority_actions = [
        item for item in plan.get("action_items", []) if item.get("priority") == "high"
    ]
    if high_priority_actions:
        print(f"\n高优先级行动项({len(high_priority_actions)} 项):")
        for action in high_priority_actions[:5]:
            print(f" - {action['title']} ({action['type']})")


if __name__ == "__main__":
    main()
