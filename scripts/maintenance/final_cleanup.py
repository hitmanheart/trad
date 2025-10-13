import glob
import re


def final_cleanup():
    """最终清理所有语法问题"""
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)

    for filepath in files:
        try:
            with open(filepath, encoding="utf-8") as f:
                content = f.read()

            original_content = content

            # 1. 修复docstring问题
            content = re.sub(r'"""类"""([^"]*?)"""类"""', r'"""\1"""', content)
            content = re.sub(r'"""类"""', '"""工具类"""', content)

            # 2. 修复中文标点符号
            content = content.replace("，", ", ")
            content = content.replace("。", ". ")
            content = content.replace("：", ": ")
            content = content.replace("；", "; ")
            content = content.replace("？", "?")
            content = content.replace("！", "!")

            # 3. 修复缩进问题
            lines = content.split("\n")
            fixed_lines = []

            for i, line in enumerate(lines):
                # 检查try语句后的缩进
                if line.strip() == "try:" and i + 1 < len(lines):
                    fixed_lines.append(line)
                    # 确保下一行有正确的缩进
                    next_line = lines[i + 1]
                    if next_line and not next_line.startswith("    ") and next_line.strip():
                        next_line = "    " + next_line.lstrip()
                        lines[i + 1] = next_line
                else:
                    fixed_lines.append(line)

            content = "\n".join(fixed_lines)

            # 4. 修复常见的语法错误
            content = re.sub(r"except ImportError:\s*#", "except ImportError:\n    #", content)

            # 5. 清理多余的空行
            content = re.sub(r"\n\s*\n\s*\n", "\n\n", content)

            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, "w", encoding="utf-8", newline="\n") as f:
                    f.write(content)
                print(f"Cleaned: {filepath}")

        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    final_cleanup()
    print("Final cleanup completed")
