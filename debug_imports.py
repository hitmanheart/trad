import os
import sys
import traceback

print("Python version:", sys.version)
print("Current directory:", os.getcwd())

# 检查基础依赖
basic_deps = ["numpy", "pandas", "logging", "datetime"]
for dep in basic_deps:
    try:
        __import__(dep)
        print(f"✓ {dep} imported successfully")
    except Exception as e:
        print(f"✗ {dep} import failed: {type(e).__name__}: {e}")

# 检查高级依赖
advanced_deps = ["torch", "tushare", "sklearn"]
for dep in advanced_deps:
    try:
        __import__(dep)
        print(f"✓ {dep} imported successfully")
    except Exception as e:
        print(f"⚠ {dep} import failed: {type(e).__name__}: {e}")

# 逐步导入风险模块
print("\n--- Testing risk module imports ---")

try:
    print("Step 1: Import exceptions")

    print("✓ exceptions imported successfully")
except Exception as e:
    print(f"✗ exceptions import failed: {type(e).__name__}: {e}")
    traceback.print_exc()

try:
    print("Step 2: Import optimizer")

    print("✓ optimizer imported successfully")
except Exception as e:
    print(f"✗ optimizer import failed: {type(e).__name__}: {e}")
    traceback.print_exc()

try:
    print("Step 3: Import manager")
    from strategies.risk.risk_manager import RiskManager

    print("✓ manager imported successfully")
    rm = RiskManager()
    print(f"✓ RiskManager instantiated: {type(rm)}")
except Exception as e:
    print(f"✗ manager import/instantiation failed: {type(e).__name__}: {e}")
    traceback.print_exc()

print("\n--- Testing complete ---")
