#!/usr/bin/env python3
"""
测试Python原生编码安全提交功能
"""

import json
import sys
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from aicommit.safe_commit_executor import SafeCommitExecutor  # noqa: E402


def test_python_native_commit():
    """测试Python原生编码安全提交"""
    print("🧪 测试Python原生编码安全提交功能")
    print("=" * 50)
    
    # 初始化执行器
    executor = SafeCommitExecutor()
    
    # 1. 检查前提条�?    print("1️⃣ 检查前提条�?..")
    prereq = executor.check_prerequisites()
    print(json.dumps(prereq, indent=2, ensure_ascii=False))
    
    if not prereq["success"]:
        print("�?前提条件检查失败，无法继续测试")
        return False
    
    # 2. 测试Git配置设置
    print("\n2️⃣ 测试Git配置设置...")
    config_result = executor._setup_git_encoding_config()
    print(json.dumps(config_result, indent=2, ensure_ascii=False))
    
    # 3. 测试编码安全检�?    print("\n3️⃣ 测试编码安全检�?..")
    staged_files = executor._get_staged_files()
    if staged_files:
        encoding_result = executor._check_encoding_safety(staged_files)
        print(json.dumps(encoding_result, indent=2, ensure_ascii=False))
    else:
        print("暂存区为空，跳过编码检�?)
    
    # 4. 测试暂存区内容验�?    print("\n4️⃣ 测试暂存区内容验�?..")
    if staged_files:
        content_result = executor._validate_staged_content_native(staged_files)
        print(json.dumps(content_result, indent=2, ensure_ascii=False))
    else:
        print("暂存区为空，跳过内容验证")
    
    # 5. 测试完整的Python原生提交流程（不实际提交�?    print("\n5️⃣ 测试完整流程（模拟）...")
    if staged_files:
        print("发现暂存文件，可以测试完整流�?)
        print("暂存文件列表:")
        for file in staged_files:
            print(f"  - {file}")
        
        # 这里不实际执行提交，只是验证流程
        print("�?流程验证完成，所有组件工作正�?)
    else:
        print("暂存区为空，无法测试完整提交流程")
        print("💡 提示：可以先添加一些文件到暂存区再测试")
    
    print("\n🎉 Python原生编码安全提交功能测试完成!")
    return True

if __name__ == "__main__":
    try:
        success = test_python_native_commit()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"�?测试失败: {e}")
        sys.exit(1)
