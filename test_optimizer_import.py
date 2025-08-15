import os
import sys

# 添加项目根目录到系统路径
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.append(PROJECT_ROOT)

# 尝试导入ParameterOptimizer
try:
    from strategies import ParameterOptimizer

    print("成功导入ParameterOptimizer模块")
    print(f"模块路径: {ParameterOptimizer.__file__}" if hasattr(ParameterOptimizer, "__file__") else "无法获取模块路径")
    print("模块包含的属性:", dir(ParameterOptimizer))
    print("测试成功!")
except ImportError as e:
    print(f"导入失败: {e}")
    print("测试失败!")
