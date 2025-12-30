#!/usr/bin/env python3
"""
Fresh Import Analysis Script
使用子进程分析各个模块的真实导入成本，避免模块缓存影响
"""

import subprocess


def measure_fresh_import(module_name: str) -> float:
    """使用子进程测量模块的真实导入时间"""
    script = f"""
import time
start = time.time()
try:
    import {module_name}
    print(f"{{time.time() - start:.4f}}")
except Exception as e:
    print(f"ERROR: {{e}}")
    print("0.0000")
"""

    try:
        result = subprocess.run(
            ["docker", "compose", "exec", "app", "sh", "-lc", f"cd /app && python -c '{script}'"],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode == 0:
            output = result.stdout.strip()
            if output.startswith("ERROR"):
                print(f"Failed to import {module_name}: {output}")
                return 0.0
            try:
                return float(output)
            except ValueError:
                print(f"Invalid output for {module_name}: {output}")
                return 0.0
        else:
            print(f"Command failed for {module_name}: {result.stderr}")
            return 0.0
    except subprocess.TimeoutExpired:
        print(f"Timeout importing {module_name}")
        return 0.0
    except Exception as e:
        print(f"Error measuring {module_name}: {e}")
        return 0.0


def analyze_critical_modules() -> dict[str, float]:
    """分析关键模块的导入成本"""
    critical_modules = [
        "share.types.data_types",
        "zinfra.config.unified_data_type_manager",
        "pandas",
        "numpy",
        "streamlit",
        "zcore.interfaces",
        "zcore.domain",
        "zcore.utils",
    ]

    results = {}
    print("=== Critical Modules Fresh Import Analysis ===")
    print("(Each import runs in a fresh subprocess)")

    for module in critical_modules:
        print(f"Analyzing {module}...", end=" ", flush=True)
        import_time = measure_fresh_import(module)
        results[module] = import_time
        print(f"{import_time:.4f}s")

    return results


def test_unified_manager_optimization():
    """测试UnifiedDataTypeManager的优化效果"""
    print("\n=== UnifiedDataTypeManager Optimization Test ===")

    # 测试完整的使用流程
    script = """
import time

# 测试导入时间
start = time.time()
from zinfra.config.unified_data_type_manager import UnifiedDataTypeManager
import_time = time.time() - start

# 测试实例化时间
start = time.time()
manager = UnifiedDataTypeManager()
init_time = time.time() - start

# 测试首次访问时间（触发懒加载）
start = time.time()
try:
    core_types = manager.get_all_core_types()
    first_access_time = time.time() - start
    first_access_success = True
except Exception as e:
    first_access_time = time.time() - start
    first_access_success = False
    print(f"First access error: {e}")

# 测试二次访问时间（缓存）
start = time.time()
try:
    core_types = manager.get_all_core_types()
    second_access_time = time.time() - start
    second_access_success = True
except Exception as e:
    second_access_time = time.time() - start
    second_access_success = False
    print(f"Second access error: {e}")

print(f"IMPORT:{import_time:.4f}")
print(f"INIT:{init_time:.4f}")
print(f"FIRST:{first_access_time:.4f}")
print(f"SECOND:{second_access_time:.4f}")
print(f"TOTAL:{import_time + init_time + first_access_time:.4f}")
"""

    try:
        result = subprocess.run(
            ["docker", "compose", "exec", "app", "sh", "-lc", f"cd /app && python -c '{script}'"],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            metrics: dict[str, float] = {}
            prefixes = ["IMPORT:", "INIT:", "FIRST:", "SECOND:", "TOTAL:"]
            for line in lines:
                if ":" in line and any(prefix in line for prefix in prefixes):
                    key, value = line.split(":", 1)
                    try:
                        metrics[key] = float(value)
                    except ValueError:
                        print(f"Invalid metric line: {line}")

            print("UnifiedDataTypeManager Performance:")
            for key, value in metrics.items():
                print(f"  {key}: {value:.4f}s")

            return metrics
        else:
            print(f"Test failed: {result.stderr}")
            return {}
    except Exception as e:
        print(f"Error running test: {e}")
        return {}


def generate_final_recommendations(
    results: dict[str, float], manager_metrics: dict[str, float]
) -> list[str]:
    """生成最终优化建议"""
    recommendations = []

    print("\n=== Final Analysis & Recommendations ===")

    # 分析最耗时的模块
    sorted_results = sorted(results.items(), key=lambda x: x[1], reverse=True)

    print("Import time ranking:")
    for i, (module, time_cost) in enumerate(sorted_results, 1):
        print(f"  {i}. {module}: {time_cost:.4f}s")

    # 生成具体建议
    top_heavy = sorted_results[:3]
    for module, time_cost in top_heavy:
        if time_cost > 1.0:
            if "zcore.kernel.types" in module:
                recommendations.append(
                    f"🎯 Priority: Implement lazy loading for {module} (saves {time_cost:.2f}s)"
                )
            elif "pandas" in module:
                recommendations.append(
                    f"📊 Consider: Conditional pandas import only when needed "
                    f"(saves {time_cost:.2f}s)"
                )
            elif "streamlit" in module:
                recommendations.append(
                    f"🖥️ Consider: Move streamlit to UI-only modules (saves {time_cost:.2f}s)"
                )
            else:
                recommendations.append(
                    f"⚡ Optimize: {module} import chain (saves {time_cost:.2f}s)"
                )

    # 分析UnifiedDataTypeManager优化效果
    if manager_metrics:
        total_time = manager_metrics.get("TOTAL", 0)
        import_time = manager_metrics.get("IMPORT", 0)
        lazy_time = manager_metrics.get("FIRST", 0)

        print("\nUnifiedDataTypeManager Analysis:")
        print(f"  Total startup cost: {total_time:.4f}s")
        print(f"  Import cost: {import_time:.4f}s ({import_time / total_time * 100:.1f}%)")
        print(f"  Lazy loading cost: {lazy_time:.4f}s ({lazy_time / total_time * 100:.1f}%)")

        if import_time > lazy_time * 10:
            recommendations.append(
                f"✅ UnifiedDataTypeManager lazy loading is effective "
                f"(import: {import_time:.2f}s vs lazy: {lazy_time:.2f}s)"
            )
        else:
            recommendations.append("⚠️ UnifiedDataTypeManager may need further optimization")

    return recommendations


def main():
    """主函数"""
    print("Starting fresh import cost analysis...")
    print("Each module will be imported in a separate subprocess to avoid caching effects.")

    # 分析关键模块
    results = analyze_critical_modules()

    # 测试UnifiedDataTypeManager优化
    manager_metrics = test_unified_manager_optimization()

    # 生成最终建议
    recommendations = generate_final_recommendations(results, manager_metrics)

    # 输出总结
    print("\n" + "=" * 60)
    print("FINAL RECOMMENDATIONS")
    print("=" * 60)

    if recommendations:
        for i, rec in enumerate(recommendations, 1):
            print(f"{i}. {rec}")
    else:
        print("✅ All modules are performing well. No immediate optimizations needed.")

    # 计算潜在节省
    total_heavy_time = sum(time_cost for time_cost in results.values() if time_cost > 1.0)
    if total_heavy_time > 0:
        print(f"\n💡 Potential startup time savings: {total_heavy_time:.2f}s")

    print("\n🎉 Analysis complete!")


if __name__ == "__main__":
    main()
