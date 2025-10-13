import re


def fix_remaining_issues():
    filepath = "zinfra/persistence/unified_data_manager_core.py"
    
    with open(filepath, encoding='utf-8') as f:
        content = f.read()
    
    # 修复各种语法问题
    fixes = [
        # 修复未闭合的docstring
        (r'"""([^"]*)\?"""([^"])', r'"""\1"""'),
        (r'"""([^"]*)\?""""', r'"""\1"""'),
        # 修复乱码字符
        (r'\?', ''),
        # 修复缺失的引号
        (r'"""([^"]*)"([^"]*)"([^"]*)"([^"]*)"', r'"""\1\2\3\4"""'),
        # 修复其他问题
        (r'认配', '默认配置'),
        (r'访 ', '访问'),
        (r'实例\?', '实例或'),
        (r'分 线', '分钟线'),
        (r'基础信息\?', '基础信息)'),
    ]
    
    for pattern, replacement in fixes:
        content = re.sub(pattern, replacement, content)
    
    # 特殊处理：确保所有docstring正确闭合
    lines = content.split('\n')
    fixed_lines = []
    in_docstring = False
    quote_count = 0
    
    for line in lines:
        # 计算引号数量
        triple_quotes = line.count('"""')
        
        if triple_quotes > 0:
            if triple_quotes % 2 == 1:  # 奇数个三引号
                in_docstring = not in_docstring
        
        # 修复明显的语法错误
        if '""""' in line:
            line = line.replace('""""', '"""')
        
        fixed_lines.append(line)
    
    fixed_content = '\n'.join(fixed_lines)
    
    with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
        f.write(fixed_content)
    
    print("Fixed remaining syntax issues")

if __name__ == "__main__":
    fix_remaining_issues()
