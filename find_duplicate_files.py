import os

from collections import defaultdict


def find_duplicate_files(root_dir):
    """
    遍历指定根目录，找出所有重名的文件。

    Args:
        root_dir (str): 要遍历的根目录路径。

    Returns:
        dict: 一个字典，键是重名文件的名称，值是包含这些文件完整路径的列表。
    """
    file_map = defaultdict(list)
    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            full_path = os.path.join(dirpath, filename)
            file_map[filename].append(full_path)

    duplicate_files = {name: paths for name, paths in file_map.items() if len(paths) > 1}
    return duplicate_files


if __name__ == "__main__":
    # 在项目根目录下执行搜索
    project_root = os.path.dirname(os.path.abspath(__file__))
    duplicates = find_duplicate_files(project_root)

    if duplicates:
        print(f"找到 {len(duplicates)} 组重名文件：\n")
        for filename, paths in duplicates.items():
            print(f"文件名: {filename}")
            for path in paths:
                print(f"  - {path}")
            print()
    else:
        print("没有找到重名文件。")
