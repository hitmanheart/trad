#!/usr/bin/env python3

from pathlib import Path


def main():
    # 模拟我们的项目根目录和文件路径
    project_root = Path("g:/gp/trad")
    file_path = Path("g:/gp/trad/news/config/ml_config.py")

    # 计算相对路径
    relative_path = file_path.relative_to(project_root)
    print(f"文件相对路径: {relative_path}")
    print(f"文件相对路径字符串: {str(relative_path)}")

    # 我们的包含目录列表
    include_dirs = {
        "config",
        "docs",
        "scripts",
        "examples",
        "templates",
        "trad_data/unified",
        "trad_data/metadata",
        "news/config",
    }

    # 检查是否匹配
    for include_dir in include_dirs:
        if str(relative_path).startswith(include_dir):
            print(f"匹配包含目录: {include_dir}")
            break
    else:
        print("没有匹配的包含目录")


if __name__ == "__main__":
    main()
