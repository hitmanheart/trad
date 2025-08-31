#!/usr/bin/env python3
"""
架构符合性检查工具
确保开发实现符合README.md定义的技术栈和架构设计
防止随意脑裂开发
"""

import json
import re

from pathlib import Path
from typing import Dict, List

import yaml


class ArchitectureGuidanceChecker:
    """架构设计参考检查器 - 基于README提供设计建议，而非强制约束"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.readme_path = self.project_root / "README.md"
        self.suggestions = []
        self.optimizations = []

    def extract_tech_stack_from_readme(self) -> Dict[str, List[str]]:
        """从README.md提取技术栈定义"""
        with open(self.readme_path, encoding="utf-8") as f:
            content = f.read()

        # 提取技术栈部分
        tech_stack_section = re.search(r"## 技术栈(.*?)(?=##|$)", content, re.DOTALL)
        if not tech_stack_section:
            return {}

        tech_stack_text = tech_stack_section.group(1)

        # 解析关键技术组件
        tech_stack = {"databases": [], "cache": [], "required_services": []}

        # MongoDB检测
        if re.search(r"MongoDB|mongo", tech_stack_text, re.IGNORECASE):
            tech_stack["databases"].append("MongoDB")
            tech_stack["required_services"].append("mongodb")

        # Redis检测
        if re.search(r"Redis|redis", tech_stack_text, re.IGNORECASE):
            tech_stack["cache"].append("Redis")
            tech_stack["required_services"].append("redis")

        return tech_stack

    def suggest_cache_implementation_alignment(self) -> List[str]:
        """基于README提供缓存实现的对齐建议（非强制）"""
        suggestions = []

        data_cache_path = self.project_root / "trad_data" / "data_cache.py"
        if data_cache_path.exists():
            with open(data_cache_path, encoding="utf-8") as f:
                content = f.read()

            if "redis" not in content.lower():
                suggestions.append(
                    "🔎 建议：trad_data/data_cache.py 可考虑增加Redis缓存层，以提升热点访问性能（参考README技术栈）"
                )
            if "mongo" not in content.lower():
                suggestions.append(
                    "🔎 建议：trad_data/data_cache.py 可进一步利用MongoDB作为持久层，支持复杂查询与增量管理"
                )

        return suggestions

    def check_config_compliance(self) -> List[str]:
        """检查配置文件是否符合技术栈"""
        violations = []

        # 检查docker-compose.yml
        compose_path = self.project_root / "docker-compose.yml"
        if compose_path.exists():
            with open(compose_path, encoding="utf-8") as f:
                compose_content = yaml.safe_load(f)

            services = compose_content.get("services", {})

            # 检查MongoDB服务
            if "mongo" not in services:
                violations.append("❌ docker-compose.yml 缺少MongoDB服务定义")

            # 检查Redis服务
            if "redis" not in services:
                violations.append("❌ docker-compose.yml 缺少Redis服务定义")

        # 检查config.json
        config_path = self.project_root / "config" / "config.json"
        if config_path.exists():
            with open(config_path, encoding="utf-8") as f:
                config = json.load(f)

            # 检查MongoDB配置
            if "mongodb" not in config:
                violations.append("❌ config.json 缺少MongoDB配置")

            # 检查Redis配置
            if "redis" not in config:
                violations.append("❌ config.json 缺少Redis配置")

        return violations

    def check_directory_structure_compliance(self) -> List[str]:
        """检查目录结构是否符合README定义"""
        violations = []

        # 检查必要的缓存目录
        cache_dir = self.project_root / "trad_data" / "cache"
        if not cache_dir.exists():
            violations.append("❌ 缺少 trad_data/cache 目录")

        return violations

    def check_unused_directories(self) -> List[str]:
        """检查未使用的目录"""
        warnings = []

        # 检查顶级cache目录（可能是重复的）
        top_cache = self.project_root / "cache"
        if top_cache.exists():
            warnings.append("⚠️ 顶级cache/目录可能与trad_data/cache/重复，建议清理")

        # 检查data_cache目录（可能是遗留的）
        data_cache = self.project_root / "data_cache"
        if data_cache.exists():
            warnings.append("⚠️ data_cache/目录可能是遗留目录，建议清理")

        return warnings

    def run_guidance_check(self) -> Dict[str, any]:
        """运行架构设计参考检查（输出建议而非强制违规）"""
        print("🔍 开始架构设计参考检查...")

        tech_stack = self.extract_tech_stack_from_readme()
        print(f"📋 README参考技术栈: {tech_stack}")

        cache_suggestions = self.suggest_cache_implementation_alignment()
        config_violations = self.check_config_compliance()
        structure_violations = self.check_directory_structure_compliance()
        cleanup_warnings = self.check_unused_directories()

        result = {
            "tech_stack": tech_stack,
            "suggestions": cache_suggestions,
            "notes": config_violations + structure_violations,
            "warnings": cleanup_warnings,
            "recommendations": self._generate_recommendations(cache_suggestions, cleanup_warnings),
        }

        return result

    def _generate_recommendations(self, suggestions: List[str], warnings: List[str]) -> List[str]:
        """生成改进建议（非强制）"""
        recommendations = []

        if suggestions:
            recommendations.append("💡 设计改进建议:")
            recommendations.extend([f"   {s}" for s in suggestions])

        if warnings:
            recommendations.append("📋 清理/整理建议:")
            recommendations.extend([f"   {w}" for w in warnings])

        recommendations.append("✅ 建议在每次开发前运行此检查工具，作为架构对齐的参考")
        recommendations.append("📝 README为设计参考，允许讨论与优化，但请在PR中说明偏差原因与收益")

        return recommendations


def main():
    """主函数"""
    checker = ArchitectureGuidanceChecker(".")
    result = checker.run_guidance_check()

    print("\n" + "=" * 60)
    print("📊 架构设计参考检查报告")
    print("=" * 60)

    if result["suggestions"]:
        print(f"\n💡 发现 {len(result['suggestions'])} 条设计建议:")
        for s in result["suggestions"]:
            print(f"  {s}")

    if result["notes"]:
        print(f"\n📝 发现 {len(result['notes'])} 条注意事项（配置/结构）:")
        for n in result["notes"]:
            print(f"  {n}")

    if result["warnings"]:
        print(f"\n⚠️ 发现 {len(result['warnings'])} 条清理建议:")
        for w in result["warnings"]:
            print(f"  {w}")

    print("\n📋 建议总览:")
    for rec in result["recommendations"]:
        print(f"  {rec}")

    return 0


if __name__ == "__main__":
    exit(main())
