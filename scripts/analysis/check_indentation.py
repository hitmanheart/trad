import ast
import os


def check_indentation(file_path):
    """检查Python文件的缩进是否正确
    """
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()

        # 使用AST检查语法
        ast.parse(content)
        return True, "语法正确"
    except IndentationError as e:
        return False, f"缩进错误: {e}"
    except SyntaxError as e:
        return False, f"语法错误: {e}"
    except Exception as e:
        return False, f"检查时出错: {e}"


def check_directory_indentation(directory_path, max_files=20):
    """检查目录下Python文件的缩进
    """
    problematic_files = []
    checked_files = 0

    for root, dirs, files in os.walk(directory_path):
        # 跳过一些不需要检查的目录
        dirs[:] = [d for d in dirs if d not in [".git", "__pycache__", "venv", "env", ".venv"]]

        for file in files:
            if file.endswith(".py") and checked_files < max_files:
                file_path = os.path.join(root, file)
                is_valid, message = check_indentation(file_path)
                if not is_valid:
                    problematic_files.append((file_path, message))
                checked_files += 1

    return problematic_files


if __name__ == "__main__":
    # 检查核心目录
    directories_to_check = [
        r"g:\gp\trad\core",
        r"g:\gp\trad\services",
        r"g:\gp\trad\strategies",
        r"g:\gp\trad\trad_data",
    ]

    all_problematic_files = []

    for directory in directories_to_check:
        if os.path.exists(directory):
            print(f"检查目录 {directory} 中的文件缩进...")
            problematic_files = check_directory_indentation(directory, max_files=10)
            all_problematic_files.extend(problematic_files)

    if all_problematic_files:
        print(f"\n发现 {len(all_problematic_files)} 个文件存在缩进或语法问题:")
        for file_path, message in all_problematic_files:
            print(f"  - {file_path}: {message}")
    else:
        print("\n检查的文件中没有发现缩进或语法问题")
