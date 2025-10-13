import glob


def fix_file(filepath):
    try:
        with open(filepath, encoding='utf-8') as f:
            content = f.read()
        
        # 使用字符编码避免语法问题
        pattern = chr(34) + chr(34) + chr(34) + chr(34)  # """"
        replacement = chr(34) + chr(34) + chr(34)  # """
        
        if pattern in content:
            print(f"Fixing: {filepath}")
            new_content = content.replace(pattern, replacement)
            with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                f.write(new_content)
            return True
    except Exception as e:
        print(f"Error: {e}")
    return False

# 修复 zinfra/persistence 目录
files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
fixed_count = 0

for file in files:
    if fix_file(file):
        fixed_count += 1

print(f"Fixed {fixed_count} files")
