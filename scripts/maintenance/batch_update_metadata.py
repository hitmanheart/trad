#!/usr/bin/env python
"""批量更新元数据管理器继承LifecycleHooksMixin

自动化处理：
1. 添加import LifecycleHooksMixin
2. 修改class继承列表
3. 删除5个空的生命周期钩子方法
"""

import re
from pathlib import Path

# 元数据管理器文件列表
METADATA_FILES = [
    "trad_data/metadata/dragon_tiger_list_meta_manager.py",
    "trad_data/metadata/fund_data_meta_manager.py",
    "trad_data/metadata/institutional_flow_meta_manager.py",
    "trad_data/metadata/news_data_meta_manager.py",
    "trad_data/metadata/policy_data_meta_manager.py",
    "trad_data/metadata/share_capital_data_meta_manager.py",
    "trad_data/metadata/stock_daily_data_meta_manager.py",
    "trad_data/metadata/stock_data_meta_manager.py",
    "trad_data/metadata/stock_fundamental_data_meta_manager.py",
    "trad_data/metadata/stock_minute_data_meta_manager.py",
    "trad_data/metadata/stock_technical_data_meta_manager.py",
]


def update_metadata_file(filepath: Path) -> tuple[bool, str]:
    """更新单个元数据管理器文件

    Returns:
        (success, message)
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            content = f.read()

        original_content = content

        # Step 1: 添加LifecycleHooksMixin导入
        if "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin" not in content:
            # 找到from trad_data 或 from zinfra 导入位置
            import_pattern = r"(from trad_data\..*?import.*?\n|from zinfra\..*?import.*?\n)"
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
        # 匹配 class XXXDataMetaManager(...): 模式
        class_pattern = r"class\s+(\w+MetaManager)\s*\((.*?)\):"

        def replace_class_declaration(match):
            class_name = match.group(1)
            bases = match.group(2).strip()

            # 如果已经包含LifecycleHooksMixin，不修改
            if "LifecycleHooksMixin" in bases:
                return match.group(0)

            # 在第一个基类前添加LifecycleHooksMixin
            new_bases = f"LifecycleHooksMixin, {bases}"
            return f"class {class_name}({new_bases}):"

        content = re.sub(class_pattern, replace_class_declaration, content, count=1)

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

    print("=== 开始更新元数据管理器继承LifecycleHooksMixin ===\n")

    success_count = 0
    skip_count = 0
    error_count = 0

    for filepath_str in METADATA_FILES:
        filepath = project_root / filepath_str

        if not filepath.exists():
            print(f"❌ 文件不存在: {filepath_str}")
            error_count += 1
            continue

        success, message = update_metadata_file(filepath)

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
    print(f"总计: {len(METADATA_FILES)}")


if __name__ == "__main__":
    main()
