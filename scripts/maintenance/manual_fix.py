import glob
import re


def manual_fix():
    """手动修复具体的语法错误"""
    
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
    
    for filepath in files:
        try:
            with open(filepath, encoding='utf-8') as f:
                content = f.read()
            
            original_content = content
            
            # 1. 修复 """工具类"""" 问题 - 移除多余的引号
            content = re.sub(r'"""工具类""""', '"""工具类"""', content)
            
            # 2. 修复其他类似的四引号问题
            content = re.sub(r'([^"]*?)""""', r'\1"""', content)
            
            # 3. 修复特定的语法错误
            content = re.sub(r'"""工具类""", "high", "low", "close"\]""', '"""工具类"""', content)
            
            # 4. 修复import语法错误
            lines = content.split('\n')
            fixed_lines = []
            
            for i, line in enumerate(lines):
                # 检查import语句前是否有未闭合的docstring
                if 'from .' in line and i > 0:
                    prev_lines = fixed_lines[-5:]
                    # 如果前面有未闭合的docstring，添加闭合
                    for j in range(len(prev_lines) - 1, -1, -1):
                        if '"""' in prev_lines[j] and prev_lines[j].count('"""') % 2 == 1:
                            fixed_lines[len(fixed_lines) - len(prev_lines) + j] += '"""'
                            break
                
                fixed_lines.append(line)
            
            content = '\n'.join(fixed_lines)
            
            # 5. 最后的清理
            content = re.sub(r'\n\s*\n\s*\n', '\n\n', content)
            
            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print(f"Fixed: {filepath}")
            
        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    manual_fix()
    print("Manual fix completed")
