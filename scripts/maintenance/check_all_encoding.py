import glob
import os


def find_files_with_encoding_issues(directory):
    """查找存在编码问题的Python文件"""
    files_with_encoding_issues = []
    all_py_files = glob.glob(os.path.join(directory, "**", "*.py"), recursive=True)

    print(f"Total .py files: {len(all_py_files)}")

    # 检查所有文件
    for i, file_path in enumerate(all_py_files):
        if i % 500 == 0:
            print(f"Checked {i}/{len(all_py_files)} files")

        try:
            with open(file_path, encoding="utf-8") as file:
                file.read()  # Just check if file can be read, don't store content
        except UnicodeDecodeError as e:
            files_with_encoding_issues.append((file_path, str(e)))
        except Exception:
            # 忽略其他错误
            pass

    return files_with_encoding_issues


if __name__ == "__main__":
    directory = "g:/gp/trad"
    files_with_encoding_issues = find_files_with_encoding_issues(directory)

    print(f"\nFiles with encoding issues: {len(files_with_encoding_issues)}")
    if files_with_encoding_issues:
        print("Files:")
        for file, error in files_with_encoding_issues[:20]:  # 只显示前20个
            print(f"  {file}: {error}")

        if len(files_with_encoding_issues) > 20:
            print(f"  ... and {len(files_with_encoding_issues) - 20} more files")
    else:
        print("No encoding issues found.")
