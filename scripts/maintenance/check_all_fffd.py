import glob
import os


def find_files_with_fffd(directory):
    """查找包含U+FFFD字符的所有文件"""
    files_with_fffd = []
    all_files = glob.glob(os.path.join(directory, "**", "*"), recursive=True)
    # 过滤出文件（排除目录）
    all_files = [f for f in all_files if os.path.isfile(f)]

    print(f"Total files: {len(all_files)}")

    for i, file_path in enumerate(all_files):
        if i % 500 == 0:
            print(f"Checked {i}/{len(all_files)} files")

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
