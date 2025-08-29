import os
import sys

# 将项目根目录添加到 sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

print("--- sys.path from conftest.py ---")
for p in sys.path:
    print(p)
print("--- current working directory ---")
print(os.getcwd())
print("---------------------------------")
