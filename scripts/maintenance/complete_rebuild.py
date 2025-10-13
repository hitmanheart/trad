import glob
import re


def complete_rebuild():
    """完整重建有问题的文件"""
    
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
    
    for filepath in files:
        try:
            with open(filepath, encoding='utf-8') as f:
                content = f.read()
            
            original_content = content
            
            # 1. 彻底清理所有四引号和相关问题
            content = re.sub(r'"""工具类""".*?"""', '"""工具类"""', content, flags=re.DOTALL)
            content = re.sub(r'"""工具类"""".*?', '"""工具类"""', content)
            content = re.sub(r'"""工具类"""\{.*?\}', '"""工具类"""', content)
            content = re.sub(r'"""工具类"""\].*?\)', '"""工具类"""', content)
            content = re.sub(r'"""工具类""",.*?".*?".*?\].*?"', '"""工具类"""', content)
            
            # 2. 修复所有未闭合的docstring
            content = re.sub(r'([^"]*?)""""', r'\1"""', content)
            content = re.sub(r'"""([^"]*?)"([^"]*?)"([^"]*?)"', r'"""\1\2\3"""', content)
            
            # 3. 移除所有错误的语法结构
            lines = content.split('\n')
            cleaned_lines = []
            
            i = 0
            while i < len(lines):
                line = lines[i].strip()
                
                # 跳过明显错误的行
                if (line.startswith('"""工具类"""{') or 
                    line.startswith('"""工具类"""]') or
                    line.startswith('"""工具类""",') or
                    '""") or session_id not in self._active_sessions:""' in line or
                    line == ')' and i > 0 and not any(char in ''.join(cleaned_lines[-3:]) for char in ['(', 'def ', 'if ', 'for ', 'while ']) or
                    line == '}' and 'def ' not in ''.join(cleaned_lines[-5:])):
                    i += 1
                    continue
                
                # 修复常见的错误模式
                if '"""工具类"""' in line and len(line) > 15:
                    line = '"""工具类"""'
                
                cleaned_lines.append(lines[i])
                i += 1
            
            content = '\n'.join(cleaned_lines)
            
            # 4. 修复import语句前的docstring问题
            content = re.sub(r'"""([^"]*?)\n\s*from\s+\.', r'"""\1"""\nfrom .', content)
            
            # 5. 最终清理
            content = re.sub(r'\n\s*\n\s*\n', '\n\n', content)
            content = re.sub(r'"""工具类""".*?"""工具类"""', '"""工具类"""', content, flags=re.DOTALL)
            
            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print(f"Rebuilt: {filepath}")
            
        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    complete_rebuild()
    print("Complete rebuild completed")
