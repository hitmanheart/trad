import os

from collections import defaultdict


def find_duplicate_directories(root_dir):
    """
    遍历指定根目录，找出所有重名的目录。

    Args:
        root_dir (str): 要遍历的根目录路径。

    Returns:
        dict: 一个字典，键是重名目录的名称，值是包含这些目录完整路径的列表。
    """
    dir_map = defaultdict(list)
    for dirpath, dirnames, _ in os.walk(root_dir):
        for dirname in dirnames:
            full_path = os.path.join(dirpath, dirname)
            dir_map[dirname].append(full_path)

    duplicate_dirs = {name: paths for name, paths in dir_map.items() if len(paths) > 1}
    return duplicate_dirs


if __name__ == "__main__":
    # 在项目根目录下执行搜索
    project_root = os.path.dirname(os.path.abspath(__file__))
    duplicates = find_duplicate_directories(project_root)

    if duplicates:
        print(f"找到 {len(duplicates)} 组重名目录：\n")
        for dirname, paths in duplicates.items():
            print(f"目录名: {dirname}")
            for path in paths:
                print(f"  - {path}")
            print()
    else:
        print("没有找到重名目录。")
