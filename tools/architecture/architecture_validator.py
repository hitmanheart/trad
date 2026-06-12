#!/usr/bin/env python3
"""
Architecture Validation Tool

This tool validates the project's architecture constraints and provides
detailed reports on compliance with architectural principles.
"""

import ast
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


@dataclass
class DependencyViolation:
    """Represents a dependency violation"""

    source_module: str
    target_module: str
    violation_type: str
    file_path: str
    line_number: int
    description: str


@dataclass
class ArchitectureMetrics:
    """Architecture health metrics"""

    total_modules: int
    total_dependencies: int
    circular_dependencies: int
    layer_violations: int
    share_layer_violations: int
    coupling_score: float
    abstraction_score: float


class LayerDefinition:
    """Defines the architectural layers and their constraints"""

    LAYERS = {
        "zui": 0,  # UI Layer (highest)
        "zservices": 1,  # Service Layer
        "zcore": 2,  # Core Layer
        "zinfra": 3,  # Infrastructure Layer
        "share": 4,  # Shared Layer (lowest, zero dependencies)
    }

    @classmethod
    def get_layer(cls, module_name: str) -> str | None:
        """Get the layer for a given module"""
        for layer in cls.LAYERS:
            if module_name.startswith(layer):
                return layer
        return None

    @classmethod
    def can_depend_on(cls, source_layer: str, target_layer: str) -> bool:
        """Check if source layer can depend on target layer"""
        if source_layer not in cls.LAYERS or target_layer not in cls.LAYERS:
            return True  # Allow dependencies to external modules

        return cls.LAYERS[source_layer] <= cls.LAYERS[target_layer]


class DependencyAnalyzer:
    """Analyzes module dependencies"""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.dependencies: dict[str, set[str]] = defaultdict(set)
        self.violations: list[DependencyViolation] = []

    def analyze_file(self, file_path: Path) -> None:
        """Analyze dependencies in a single Python file"""
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content)
            module_name = self._get_module_name(file_path)

            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    self._process_import(node, module_name, file_path)

        except (OSError, SyntaxError, UnicodeDecodeError, ValueError) as e:
            print(f"Error analyzing {file_path}: {e}")

    def _get_module_name(self, file_path: Path) -> str:
        """Convert file path to module name"""
        rel_path = file_path.relative_to(self.project_root)
        parts = list(rel_path.parts[:-1])  # Remove filename

        if rel_path.name != "__init__.py":
            parts.append(rel_path.stem)

        return ".".join(parts) if parts else ""

    def _process_import(self, node: ast.AST, source_module: str, file_path: Path) -> None:
        """Process an import statement"""
        if isinstance(node, ast.Import):
            for alias in node.names:
                self._add_dependency(source_module, alias.name, file_path, node.lineno)

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                self._add_dependency(source_module, node.module, file_path, node.lineno)

    def _add_dependency(self, source: str, target: str, file_path: Path, line_no: int) -> None:
        """Add a dependency and check for violations"""
        # Skip standard library and third-party imports
        if not self._is_project_module(target):
            return

        self.dependencies[source].add(target)

        # Check for layer violations
        source_layer = LayerDefinition.get_layer(source)
        target_layer = LayerDefinition.get_layer(target)

        if source_layer and target_layer:
            if not LayerDefinition.can_depend_on(source_layer, target_layer):
                self.violations.append(
                    DependencyViolation(
                        source_module=source,
                        target_module=target,
                        violation_type="layer_violation",
                        file_path=str(file_path),
                        line_number=line_no,
                        description=f"Layer {source_layer} cannot depend on {target_layer}",
                    )
                )

        # Check for Share layer violations
        if source.startswith("share.") and self._is_business_module(target):
            self.violations.append(
                DependencyViolation(
                    source_module=source,
                    target_module=target,
                    violation_type="share_violation",
                    file_path=str(file_path),
                    line_number=line_no,
                    description="Share layer cannot depend on business modules",
                )
            )

    def _is_project_module(self, module_name: str) -> bool:
        """Check if module is part of the project"""
        project_modules = [
            "zui",
            "zservices",
            "zcore",
            "zinfra",
            "share",
            "strategies",
            "indicators",
            "models",
            "tests",
        ]
        return any(module_name.startswith(mod) for mod in project_modules)

    def _is_business_module(self, module_name: str) -> bool:
        """Check if module is a business module"""
        business_modules = ["zui", "zservices", "zcore", "zinfra"]
        return any(module_name.startswith(mod) for mod in business_modules)

    def find_circular_dependencies(self) -> list[list[str]]:
        """Find circular dependencies using DFS"""
        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node: str, path: list[str]) -> None:
            if node in rec_stack:
                # Found a cycle
                cycle_start = path.index(node)
                cycle = path[cycle_start:] + [node]
                cycles.append(cycle)
                return

            if node in visited:
                return

            visited.add(node)
            rec_stack.add(node)

            for neighbor in self.dependencies.get(node, []):
                dfs(neighbor, path + [node])

            rec_stack.remove(node)

        for module in self.dependencies:
            if module not in visited:
                dfs(module, [])

        return cycles


class ArchitectureValidator:
    """Main architecture validation class"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root).resolve()
        self.analyzer = DependencyAnalyzer(self.project_root)

    def validate(self) -> ArchitectureMetrics:
        """Run complete architecture validation"""
        print("[inspect] Analyzing project architecture...")

        # Analyze all Python files
        python_files = list(self.project_root.rglob("*.py"))
        for file_path in python_files:
            if self._should_analyze_file(file_path):
                self.analyzer.analyze_file(file_path)

        # Find circular dependencies
        cycles = self.analyzer.find_circular_dependencies()

        # Calculate metrics
        metrics = self._calculate_metrics(cycles)

        # Generate report
        self._generate_report(metrics, cycles)

        return metrics

    def _should_analyze_file(self, file_path: Path) -> bool:
        """Check if file should be analyzed"""
        # Skip certain directories
        skip_dirs = {
            ".git",
            "__pycache__",
            ".pytest_cache",
            "node_modules",
            "venv",
            ".venv",
            "env",
            ".env",
        }

        for part in file_path.parts:
            if part in skip_dirs:
                return False

        return True

    def _calculate_metrics(self, cycles: list[list[str]]) -> ArchitectureMetrics:
        """Calculate architecture health metrics"""
        total_modules = len(self.analyzer.dependencies)
        total_deps = sum(len(deps) for deps in self.analyzer.dependencies.values())

        layer_violations = sum(
            1 for v in self.analyzer.violations if v.violation_type == "layer_violation"
        )
        share_violations = sum(
            1 for v in self.analyzer.violations if v.violation_type == "share_violation"
        )

        # Calculate coupling score (lower is better)
        coupling_score = total_deps / max(total_modules, 1)

        # Calculate abstraction score (placeholder - would need interface analysis)
        abstraction_score = 0.8  # Placeholder

        return ArchitectureMetrics(
            total_modules=total_modules,
            total_dependencies=total_deps,
            circular_dependencies=len(cycles),
            layer_violations=layer_violations,
            share_layer_violations=share_violations,
            coupling_score=coupling_score,
            abstraction_score=abstraction_score,
        )

    def _generate_report(self, metrics: ArchitectureMetrics, cycles: list[list[str]]) -> None:
        """Generate architecture validation report"""
        print("\n" + "=" * 60)
        print("[build]️  ARCHITECTURE VALIDATION REPORT")
        print("=" * 60)

        # Overall health
        health_score = self._calculate_health_score(metrics)
        health_status = (
            "[green] HEALTHY"
            if health_score >= 0.8
            else "[yellow] NEEDS ATTENTION"
            if health_score >= 0.6
            else "[red] CRITICAL"
        )

        print(f"\n[stats] Overall Health: {health_status} ({health_score:.2f}/1.00)")

        # Metrics summary
        print("\n[trend] Architecture Metrics:")
        print(f"   • Total Modules: {metrics.total_modules}")
        print(f"   • Total Dependencies: {metrics.total_dependencies}")
        print(f"   • Circular Dependencies: {metrics.circular_dependencies}")
        print(f"   • Layer Violations: {metrics.layer_violations}")
        print(f"   • Share Layer Violations: {metrics.share_layer_violations}")
        print(f"   • Coupling Score: {metrics.coupling_score:.2f}")
        print(f"   • Abstraction Score: {metrics.abstraction_score:.2f}")

        # Violations detail
        if self.analyzer.violations:
            print(f"\n[alert] Architecture Violations ({len(self.analyzer.violations)}):")
            for violation in self.analyzer.violations[:10]:  # Show first 10
                print(
                    f"   • {violation.violation_type.upper()}: "
                    f"{violation.source_module} -> {violation.target_module}"
                )
                print(f"     File: {violation.file_path}:{violation.line_number}")
                print(f"     Reason: {violation.description}")

        # Circular dependencies
        if cycles:
            print(f"\n[refresh] Circular Dependencies ({len(cycles)}):")
            for i, cycle in enumerate(cycles[:5], 1):  # Show first 5
                print(f"   {i}. {' -> '.join(cycle)}")

        # Recommendations
        print("\n[idea] Recommendations:")
        if metrics.circular_dependencies > 0:
            print("   • Resolve circular dependencies using dependency injection")
        if metrics.layer_violations > 0:
            print("   • Fix layer violations by moving code or using interfaces")
        if metrics.share_layer_violations > 0:
            print("   • Remove business logic dependencies from Share layer")
        if metrics.coupling_score > 5.0:
            print("   • Reduce coupling by introducing more abstractions")

        print("\n" + "=" * 60)

    def _calculate_health_score(self, metrics: ArchitectureMetrics) -> float:
        """Calculate overall architecture health score"""
        score = 1.0

        # Penalize violations
        if metrics.circular_dependencies > 0:
            score -= 0.3
        if metrics.layer_violations > 0:
            score -= 0.2
        if metrics.share_layer_violations > 0:
            score -= 0.2

        # Penalize high coupling
        if metrics.coupling_score > 10:
            score -= 0.2
        elif metrics.coupling_score > 5:
            score -= 0.1

        return max(0.0, score)

    def export_metrics(self, output_file: str) -> None:
        """Export metrics to JSON file"""
        cycles = self.analyzer.find_circular_dependencies()
        metrics = self._calculate_metrics(cycles)

        data = {
            "timestamp": str(Path().cwd()),
            "metrics": {
                "total_modules": metrics.total_modules,
                "total_dependencies": metrics.total_dependencies,
                "circular_dependencies": metrics.circular_dependencies,
                "layer_violations": metrics.layer_violations,
                "share_layer_violations": metrics.share_layer_violations,
                "coupling_score": metrics.coupling_score,
                "abstraction_score": metrics.abstraction_score,
            },
            "violations": [
                {
                    "source": v.source_module,
                    "target": v.target_module,
                    "type": v.violation_type,
                    "file": v.file_path,
                    "line": v.line_number,
                    "description": v.description,
                }
                for v in self.analyzer.violations
            ],
            "circular_dependencies": cycles,
        }

        with open(output_file, "w") as f:
            json.dump(data, f, indent=2)

        print(f"[file] Metrics exported to {output_file}")


def main() -> None:
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description="Validate project architecture")
    parser.add_argument("--project-root", default=".", help="Project root directory")
    parser.add_argument("--export", help="Export metrics to JSON file")
    parser.add_argument(
        "--fail-on-violations", action="store_true", help="Exit with error code if violations found"
    )

    args = parser.parse_args()

    validator = ArchitectureValidator(args.project_root)
    metrics = validator.validate()

    if args.export:
        validator.export_metrics(args.export)

    # Exit with error if violations found and --fail-on-violations is set
    if args.fail_on_violations:
        has_violations = (
            metrics.circular_dependencies > 0
            or metrics.layer_violations > 0
            or metrics.share_layer_violations > 0
        )
        if has_violations:
            print("\n[fail] Architecture validation failed!")
            sys.exit(1)

    print("\n[ok] Architecture validation completed!")


if __name__ == "__main__":
    main()
