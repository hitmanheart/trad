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
        tech_stack: dict[str, list[str]] = {
            "required_services": [],
            "cache": [],
            "database": [],
        }
        try:
            with open(self.readme_path, encoding="utf-8") as f:
                content = f.read()
                # Use a broad regex pattern to find technology stack sections
                tech_stack_match = re.search(
                    r"技术栈.*?(.*?)架构",
                    content,
                    re.DOTALL | re.IGNORECASE,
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
        except (OSError, UnicodeDecodeError, AttributeError, re.error) as e:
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
                            "Suggestion: trad_data/data_cache.py can introduce Redis to implement "
                            "distributed caching, improving cache flexibility and scalability.",
                        )
                    if "mongo" not in content.lower():
                        suggestions.append(
                            "Suggestion: trad_data/data_cache.py can further integrate MongoDB "
                            "as an alternative, providing more diverse query and management "
                            "functions.",
                        )
            except (OSError, UnicodeDecodeError) as e:
                suggestions.append(f"Warning: Unable to read trad_data/data_cache.py: {e}")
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
                        violations.append(
                            "Error: docker-compose.yml missing MongoDB service definition"
                        )
                    if "redis" in tech_stack["required_services"] and "redis" not in services:
                        violations.append(
                            "Error: docker-compose.yml missing Redis service definition"
                        )
            except (OSError, UnicodeDecodeError, AttributeError, yaml.YAMLError) as e:
                violations.append(f"Warning: Unable to parse docker-compose.yml: {e}")
        else:
            violations.append("Error: docker-compose.yml file not found")

        config_path = self.project_root / "config" / "config.json"
        if config_path.exists():
            try:
                with open(config_path, encoding="utf-8") as f:
                    config_data = json.load(f)
                    if "mongodb" in tech_stack["database"] and "mongo" not in config_data:
                        violations.append("Error: config.json missing MongoDB configuration")
                    if "redis" in tech_stack["cache"] and "redis" not in config_data:
                        violations.append("Error: config.json missing Redis configuration")
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as e:
                violations.append(f"Warning: Unable to parse config.json: {e}")
        else:
            violations.append("Error: config/config.json file not found")

        return violations

    def check_directory_structure_compliance(self) -> list[str]:
        """Check if directory structure complies with README"""
        violations = []
        required_dirs = ["trad_data/cache"]
        for rel_dir in required_dirs:
            if not (self.project_root / rel_dir).exists():
                violations.append(f"Error: Missing directory: {rel_dir}")
        return violations

    def check_unused_directories(self) -> list[str]:
        """Check for unused directories"""
        warnings = []
        if (self.project_root / "cache").exists():
            warnings.append(
                "Warning: Top-level cache/ directory may be deprecated, consider cleaning up"
            )
        if (self.project_root / "data_cache").exists():
            warnings.append(
                "Warning: Top-level data_cache/ directory may be deprecated, consider cleaning up"
            )
        return warnings

    def run_guidance_check(self) -> dict[str, list[str]]:
        """Run architecture design compliance check"""
        print("Starting architecture design compliance check...")
        tech_stack = self.extract_tech_stack_from_readme()
        print(f"Extracted tech stack from README: {tech_stack}")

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
            recommendations.append("Design improvement suggestions:")
            recommendations.extend([f"   - {s}" for s in suggestions])
        if warnings:
            recommendations.append("Cleanup/maintenance suggestions:")
            recommendations.extend([f"   - {w}" for w in warnings])

        if not recommendations:
            recommendations.append(
                "Architecture design complies with specifications, no improvement suggestions."
            )

        recommendations.append(
            "\nNote: README is the design basis, but discussions and explanations of differences "
            "and improvements are allowed in PRs."
        )
        return recommendations


def main() -> int:
    """Main entry point"""
    try:
        project_root = Path(__file__).parent.parent.resolve()
        checker = ArchitectureGuidanceChecker(str(project_root))
        result = checker.run_guidance_check()

        print("\n" + "=" * 60)
        print("Architecture Design Compliance Check Report")
        print("=" * 60)

        if result["violations"]:
            print(f"\nFound {len(result['violations'])} mandatory specification violations")
            for v in result["violations"]:
                print(f"  - {v}")
        else:
            print("\nNo mandatory specification violations found.")

        if result["recommendations"]:
            print("\nImprovement suggestions:")
            for rec in result["recommendations"]:
                print(rec)

        return 0 if not result["violations"] else 1

    except FileNotFoundError as e:
        print(f"\nError: {e}")
        return 1
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        print(f"\nUnknown error occurred: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
