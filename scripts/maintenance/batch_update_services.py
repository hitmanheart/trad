#!/usr/bin/env python
"""批量更新服务组件继承LifecycleHooksMixin

自动化处理：
1. 添加import LifecycleHooksMixin
2. 修改class继承列表
3. 删除5个空的生命周期钩子方法
"""

import re
from pathlib import Path

# 服务组件文件列表
SERVICE_FILES = [
    "zservices/data/data_operation_service.py",
    "zservices/data/gap_analysis_service.py",
    "zinfra/base/unified_base_manager.py",
    "zinfra/persistence/unified_data_manager.py",
    "zcore/training/reward_mechanism.py",
    "ADD_TO_STOCK_POOL_MANAGER.py",  # 也包括这个文件
]


def update_service_file(filepath: Path) -> tuple[bool, str]:
    """更新单个服务文件

    Returns:
        (success, message)
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            content = f.read()

        original_content = content

        # Step 1: 添加LifecycleHooksMixin导入
        if "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin" not in content:
            # 对于ADD_TO_STOCK_POOL_MANAGER.py，直接在文件开头添加
            if filepath.name == "ADD_TO_STOCK_POOL_MANAGER.py":
                # 查找第一个import或from语句
                first_import_match = re.search(r"^(from|import)\s+", content, re.MULTILINE)
                if first_import_match:
                    insert_pos = first_import_match.start()
                    content = (
                        content[:insert_pos]
                        + "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin\n"
                        + content[insert_pos:]
                    )
                else:
                    # 如果没有import，在第一行添加
                    content = (
                        "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin\n"
                        + content
                    )
            else:
                # 对于其他文件，找到合适的导入位置
                import_pattern = (
                    r"(from zinfra\..*?import.*?\n|from zcore\..*?import.*?\n|"
                    r"from zservices\..*?import.*?\n)"
                )
                matches = list(re.finditer(import_pattern, content))

                if matches:
                    # 在最后一个相关导入后添加
                    last_match = matches[-1]
                    insert_pos = last_match.end()
                    content = (
                        content[:insert_pos]
                        + "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin\n"
                        + content[insert_pos:]
                    )

        # Step 2: 修改class声明，添加LifecycleHooksMixin
        # 匹配各种class声明模式
        class_patterns = [
            r"class\s+(\w+)\s*\((.*?UnifiedBaseManager.*?)\):",
            r"class\s+(\w+)\s*\((.*?ServiceBase.*?)\):",
            r"class\s+(\w+)\s*\((.*?ABC.*?)\):",
            r"class\s+(\w+)\s*\((.*?)\):",  # 通用模式
        ]

        def replace_class_declaration(match):
            class_name = match.group(1)
            bases = match.group(2).strip()

            # 跳过没有基类的情况
            if not bases:
                return match.group(0)

            # 如果已经包含LifecycleHooksMixin，不修改
            if "LifecycleHooksMixin" in bases:
                return match.group(0)

            # 在第一个基类前添加LifecycleHooksMixin
            new_bases = f"LifecycleHooksMixin, {bases}"
            return f"class {class_name}({new_bases}):"

        for pattern in class_patterns:
            content = re.sub(
                pattern, replace_class_declaration, content, count=1
            )  # 只替换第一个匹配

        # Step 3: 删除5个空的生命周期钩子方法
        lifecycle_methods = [
            "_pre_initialize",
            "_post_initialize",
            "_pre_start",
            "_post_start",
            "_pre_stop",
        ]

        for method in lifecycle_methods:
            # 匹配空方法定义 (包括文档字符串但只有pass)
            pattern = rf'    def {method}\(self\) -> None:\n        """.*?"""\n        pass\n\n'
            content = re.sub(pattern, "", content, flags=re.DOTALL)

            # 也匹配没有文档字符串的版本
            pattern = rf"    def {method}\(self\) -> None:\n        pass\n\n"
            content = re.sub(pattern, "", content)

        # Step 4: 写回文件
        if content != original_content:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            return True, "Updated successfully"
        else:
            return False, "No changes needed"

    except Exception as e:
        return False, f"Error: {e}"


def main():
    """主函数"""
    project_root = Path("G:/gp/trad")

    print("=== 开始更新服务组件继承LifecycleHooksMixin ===\n")

    success_count = 0
    skip_count = 0
    error_count = 0

    for filepath_str in SERVICE_FILES:
        filepath = project_root / filepath_str

        if not filepath.exists():
            print(f"❌ 文件不存在: {filepath_str}")
            error_count += 1
            continue

        success, message = update_service_file(filepath)

        if success:
            print(f"✅ {filepath_str}: {message}")
            success_count += 1
        elif "No changes" in message:
            print(f"⏭️  {filepath_str}: {message}")
            skip_count += 1
        else:
            print(f"❌ {filepath_str}: {message}")
            error_count += 1

    print("\n=== 更新完成 ===")
    print(f"成功: {success_count}")
    print(f"跳过: {skip_count}")
    print(f"失败: {error_count}")
    print(f"总计: {len(SERVICE_FILES)}")


if __name__ == "__main__":
    main()
