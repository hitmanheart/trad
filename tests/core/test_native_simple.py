#!/usr/bin/env python3
"""
简化的Python原生编码安全提交功能测试
"""

import sys
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from aicommit.safe_commit_executor import SafeCommitExecutor  # noqa: E402


def main():
    print("🧪 测试Python原生编码安全提交功能")
    print("=" * 50)

    executor = SafeCommitExecutor()

    # 1. 检查前提条�?    print("1️⃣ 检查前提条�?..")
    prereq = executor.check_prerequisites()
    success_icon = "�? if prereq["success"] else "�?
    print(f"前提条件检�? {success_icon}")

    if not prereq["success"]:
        print("前提条件不满足，测试结束")
        return False

    staged_files = prereq.get("staged_files", [])
    print(f"发现 {len(staged_files)} 个暂存文�?)

    if not staged_files:
        print("暂存区为空，无法测试完整流程")
        return True

    # 2. 测试Git配置设置
    print("\n2️⃣ 测试Git配置设置...")
    config_result = executor._setup_git_encoding_config()
    config_icon = "�? if config_result["success"] else "�?
    print(f"Git配置设置: {config_icon}")

    # 3. 测试编码安全检�?    print("\n3️⃣ 测试编码安全检�?..")
    encoding_result = executor._check_encoding_safety(staged_files)
    encoding_icon = "�? if encoding_result["success"] else "�?
    print(f"编码安全检�? {encoding_icon}")

    # 4. 测试暂存区内容验�?    print("\n4️⃣ 测试暂存区内容验�?..")
    content_result = executor._validate_staged_content_native(staged_files)
    content_icon = "�? if content_result["success"] else "�?
    print(f"内容验证: {content_icon}")

    # 5. 总结
    print("\n🎉 Python原生编码安全提交功能测试完成!")
    all_passed = all([
        prereq["success"],
        config_result["success"],
        encoding_result["success"],
        content_result["success"]
    ])

    if all_passed:
        print("�?所有组件工作正常，可以安全使用")
    else:
        print("⚠️ 部分组件存在问题，需要进一步检�?)

    return all_passed

if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"�?测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
