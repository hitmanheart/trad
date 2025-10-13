import os


def count_python_files_lines(directory):
    """统计目录中所有Python文件的行数，返回超过2000行的文件列表"""
    large_files = []

    for root, _dirs, files in os.walk(directory):
        for file in files:
            if file.endswith(".py"):
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, encoding="utf-8") as f:
                        lines = len(f.readlines())
                    if lines > 2000:
                        large_files.append((lines, filepath))
                except Exception as e:
                    print(f"无法读取文件 {filepath}: {e}")

    # 按行数降序排序
    large_files.sort(reverse=True)
    return large_files


def main():
    current_dir = os.getcwd()
    print(f"正在统计目录: {current_dir}")

    large_files = count_python_files_lines(current_dir)

    if large_files:
        print(f"\n找到 {len(large_files)} 个超过2000行的Python文件:")
        print("=" * 80)
        print(f"{'行数':<8} {'文件路径'}")
        print("-" * 80)
        for lines, filepath in large_files:
            print(f"{lines:<8} {filepath}")
        print("=" * 80)
    else:
        print("没有找到超过2000行的Python文件")


if __name__ == "__main__":
    main()
