import glob
import os


def find_files_with_fffd(directory):
    """查找包含U+FFFD字符的Python文件"""
    files_with_fffd = []
    all_py_files = glob.glob(os.path.join(directory, "**", "*.py"), recursive=True)

    print(f"Total .py files: {len(all_py_files)}")

    for i, file_path in enumerate(all_py_files):
        if i % 100 == 0:
            print(f"Checked {i}/{len(all_py_files)} files")

        try:
            with open(file_path, "rb") as file:
                content = file.read()
                if b"\xef\xbf\xbd" in content:  # U+FFFD的UTF-8编码
                    files_with_fffd.append(file_path)
        except Exception:
            # 忽略无法读取的文件
            pass

    return files_with_fffd


if __name__ == "__main__":
    directory = "g:/gp/trad"
    files_with_fffd = find_files_with_fffd(directory)

    print(f"\nFiles with U+FFFD: {len(files_with_fffd)}")
    if files_with_fffd:
        print("Files:")
        for file in files_with_fffd[:20]:  # 只显示前20个
            print(f"  {file}")

        if len(files_with_fffd) > 20:
            print(f"  ... and {len(files_with_fffd) - 20} more files")
    else:
        print("No files with U+FFFD found.")
