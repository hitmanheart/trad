"""Architecture Compliance Checker
Checks if the project structure aligns with design guidelines from README.
"""

import json
import re
from pathlib import Path

import yaml


class ArchitectureGuidanceChecker:
    """Architecture Design Compliance Checker - Based on README design
    recommendations and constraints
    """

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.readme_path = self.project_root / "README.md"
        if not self.readme_path.exists():
            raise FileNotFoundError(f"README.md not found at {self.readme_path}")

    def extract_tech_stack_from_readme(self) -> dict[str, list[str]]:
        """Extract technology stack from README.md"""
        tech_stack = {"required_services": [], "cache": [], "database": []}
        try:
            with open(self.readme_path, encoding="utf-8") as f:
                content = f.read()
                # Use a broad regex pattern to find technology stack sections
                tech_stack_match = re.search(
                    r"技术栈.*?(.*?)架构", content, re.DOTALL | re.IGNORECASE,
                )
                if not tech_stack_match:
                    return tech_stack

                tech_stack_text = tech_stack_match.group(1)

                if re.search(r"MongoDB|Mongo", tech_stack_text, re.IGNORECASE):
                    tech_stack["database"].append("MongoDB")
                    tech_stack["required_services"].append("mongodb")

                if re.search(r"Redis", tech_stack_text, re.IGNORECASE):
                    tech_stack["cache"].append("Redis")
                    tech_stack["required_services"].append("redis")
        except Exception as e:
            print(f"Error reading or parsing README.md: {e}")
        return tech_stack

    def suggest_cache_implementation_alignment(self) -> list[str]:
        """Suggest alignment with README's caching implementation guidelines"""
        suggestions = []
        data_cache_path = self.project_root / "trad_data" / "data_cache.py"
        if data_cache_path.exists():
            try:
                with open(data_cache_path, encoding="utf-8") as f:
                    content = f.read()
                    if "redis" not in content.lower():
                        suggestions.append(
                            "建议: trad_data/data_cache.py 可以引入 Redis 来实现分布式缓存，"
                            "提升缓存的灵活性和扩展性。",
                        )
                    if "mongo" not in content.lower():
                        suggestions.append(
                            "建议: trad_data/data_cache.py 可以进一步整合 MongoDB 作为备选，"
                            "提供更多样化的查询和管理功能。",
                        )
            except Exception as e:
                suggestions.append(f"警告: 无法读取 trad_data/data_cache.py: {e}")
        return suggestions

    def check_config_compliance(self, tech_stack: dict[str, list[str]]) -> list[str]:
        """Check if configuration complies with tech stack"""
        violations = []
        compose_path = self.project_root / "docker-compose.yml"
        if compose_path.exists():
            try:
                with open(compose_path, encoding="utf-8") as f:
                    compose_data = yaml.safe_load(f)
                    services = compose_data.get("services", {})
                    if "mongodb" in tech_stack["required_services"] and "mongo" not in services:
                        violations.append("错误: docker-compose.yml 缺少 MongoDB 服务定义")
                    if "redis" in tech_stack["required_services"] and "redis" not in services:
                        violations.append("错误: docker-compose.yml 缺少 Redis 服务定义")
            except Exception as e:
                violations.append(f"警告: 无法解析 docker-compose.yml: {e}")
        else:
            violations.append("错误: 未找到 docker-compose.yml 文件")

        config_path = self.project_root / "config" / "config.json"
        if config_path.exists():
            try:
                with open(config_path, encoding="utf-8") as f:
                    config_data = json.load(f)
                    if "mongodb" in tech_stack["database"] and "mongo" not in config_data:
                        violations.append("错误: config.json 缺少 MongoDB 配置")
                    if "redis" in tech_stack["cache"] and "redis" not in config_data:
                        violations.append("错误: config.json 缺少 Redis 配置")
            except Exception as e:
                violations.append(f"警告: 无法解析 config.json: {e}")
        else:
            violations.append("错误: 未找到 config/config.json 文件")

        return violations

    def check_directory_structure_compliance(self) -> list[str]:
        """Check if directory structure complies with README"""
        violations = []
        required_dirs = ["trad_data/cache"]
        for rel_dir in required_dirs:
            if not (self.project_root / rel_dir).exists():
                violations.append(f"错误: 缺少目录: {rel_dir}")
        return violations

    def check_unused_directories(self) -> list[str]:
        """Check for unused directories"""
        warnings = []
        if (self.project_root / "cache").exists():
            warnings.append("警告: 顶级 cache/ 目录可能已废弃，建议清理")
        if (self.project_root / "data_cache").exists():
            warnings.append("警告: 顶级 data_cache/ 目录可能已废弃，建议清理")
        return warnings

    def run_guidance_check(self) -> dict[str, list[str]]:
        """Run architecture design compliance check"""
        print("开始架构设计合规检查...")
        tech_stack = self.extract_tech_stack_from_readme()
        print(f"从 README 提取技术栈: {tech_stack}")

        config_violations = self.check_config_compliance(tech_stack)
        dir_violations = self.check_directory_structure_compliance()

        cache_suggestions = self.suggest_cache_implementation_alignment()
        cleanup_warnings = self.check_unused_directories()

        return {
            "violations": config_violations + dir_violations,
            "suggestions": cache_suggestions,
            "warnings": cleanup_warnings,
            "recommendations": self._generate_recommendations(cache_suggestions, cleanup_warnings),
        }

    def _generate_recommendations(self, suggestions: list[str], warnings: list[str]) -> list[str]:
        """Generate improvement recommendations"""
        recommendations = []
        if suggestions:
            recommendations.append("设计改进建议:")
            recommendations.extend([f"   - {s}" for s in suggestions])
        if warnings:
            recommendations.append("清理/维护建议:")
            recommendations.extend([f"   - {w}" for w in warnings])

        if not recommendations:
            recommendations.append("架构设计符合规范，无改进建议。")

        recommendations.append("\n注: README为设计依据，但允许讨论和在PR中说明差异和改进方案。")
        return recommendations


def main():
    """Main entry point"""
    try:
        project_root = Path(__file__).parent.parent.resolve()
        checker = ArchitectureGuidanceChecker(str(project_root))
        result = checker.run_guidance_check()

        print("\n" + "=" * 60)
        print("架构设计合规检查报告")
        print("=" * 60)

        if result["violations"]:
            print(f"\n发现 {len(result['violations'])} 项强制规范违反")
            for v in result["violations"]:
                print(f"  - {v}")
        else:
            print("\n未发现强制规范违反。")

        if result["recommendations"]:
            print("\n建议改进:")
            for rec in result["recommendations"]:
                print(rec)

        return 0 if not result["violations"] else 1

    except FileNotFoundError as e:
        print(f"\n错误: {e}")
        return 1
    except Exception as e:
        print(f"\n发生未知错误: {e}")
        return 1


if __name__ == "__main__":
    exit(main())
