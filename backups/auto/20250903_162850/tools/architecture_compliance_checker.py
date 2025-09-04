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
return {}


                    # 解析关键技术组件
tech_stack["required_services"].append("mongodb")

                        # Redis检测
                        if re.search(r"Redis|redis", tech_stack_text, re.IGNORECASE):
tech_stack["cache"].append("Redis")
tech_stack["required_services"].append("redis")

return tech_stack

                            def suggest_cache_implementation_alignment(self) -> List[str]:
"""基于README提供缓存实现的对齐建议（非强制）"""
                                    with open(data_cache_path, encoding="utf-8") as f:

suggestions.append(
)
                                            if "mongo" not in content.lower():
suggestions.append(
"🔎 建议：trad_data/data_cache.py 可进一步利用MongoDB作为持久层，支持复杂查询与增量管理"
)

return suggestions

                                                def check_config_compliance(self) -> List[str]:
"""检查配置文件是否符合技术栈"""
                                                        with open(compose_path, encoding="utf-8") as f:


                                                            # 检查MongoDB服务
violations.append("❌ docker-compose.yml 缺少MongoDB服务定义")

                                                                # 检查Redis服务
                                                                if "redis" not in services:
violations.append("❌ docker-compose.yml 缺少Redis服务定义")

                                                                    # 检查config.json
                                                                        with open(config_path, encoding="utf-8") as f:

                                                                            # 检查MongoDB配置
violations.append("❌ config.json 缺少MongoDB配置")

                                                                                # 检查Redis配置
                                                                                if "redis" not in config:
violations.append("❌ config.json 缺少Redis配置")

return violations

                                                                                    def check_directory_structure_compliance(self) -> List[str]:
"""检查目录结构是否符合README定义"""
violations.append("❌ 缺少 trad_data/cache 目录")

return violations

                                                                                            def check_unused_directories(self) -> List[str]:
"""检查未使用的目录"""
warnings.append("⚠️ 顶级cache/目录可能与trad_data/cache/重复，建议清理")

                                                                                                    # 检查data_cache目录（可能是遗留的）
                                                                                                    if data_cache.exists():
warnings.append("⚠️ data_cache/目录可能是遗留目录，建议清理")

return warnings

                                                                                                        def run_guidance_check(self) -> Dict[str, any]:
"""运行架构设计参考检查（输出建议而非强制违规）"""
print("🔍 开始架构设计参考检查...")

print(f"📋 README参考技术栈: {tech_stack}")

"recommendations": self._generate_recommendations(cache_suggestions, cleanup_warnings),



                                                                                                            def _generate_recommendations(self, suggestions: List[str], warnings: List[str]) -> List[str]:
"""生成改进建议（非强制）"""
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
