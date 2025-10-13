import glob
import re


def targeted_fix():
    """针对性修复剩余的语法错误"""
    
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
    
    for filepath in files:
        try:
            with open(filepath, encoding='utf-8') as f:
                content = f.read()
            
            original_content = content
            
            # 1. 修复未闭合的docstring
            content = re.sub(r'([^"]*?)""""', r'\1"""', content)
            
            # 2. 修复多余的引号和括号
            content = re.sub(r'"""工具类"""\):', '"""工具类"""', content)
            content = re.sub(r'"""工具类"""\):""', '"""工具类"""', content)
            content = re.sub(r'"""工具类""", "UNKNOWN"\)""', '"""工具类"""', content)
            
            # 3. 修复括号不匹配问题
            lines = content.split('\n')
            fixed_lines = []
            
            for line in lines:
                # 移除多余的右括号
                if line.strip() == '}' and 'def ' not in ''.join(fixed_lines[-5:]):
                    continue
                if line.strip() == ')' and not any(char in ''.join(fixed_lines[-3:]) for char in ['(', 'def ', 'if ', 'for ', 'while ']):
                    continue
                
                fixed_lines.append(line)
            
            content = '\n'.join(fixed_lines)
            
            # 4. 修复特定的语法错误模式
            content = re.sub(r'提供.*?验证.*?""""', lambda m: m.group(0)[:-4] + '"""', content)
            
            # 5. 清理多余的空行
            content = re.sub(r'\n\s*\n\s*\n', '\n\n', content)
            
            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print(f"Fixed: {filepath}")
            
        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    targeted_fix()
    print("Targeted fix completed")
