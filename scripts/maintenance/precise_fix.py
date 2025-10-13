import glob
import re


def precise_fix():
    """精确修复语法问题，避免过度替换"""
    
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
    
    for filepath in files:
        try:
            with open(filepath, encoding='utf-8') as f:
                content = f.read()
            
            original_content = content
            
            # 1. 首先修复四引号问题
            content = content.replace('""""', '"""')
            
            # 2. 修复明显的重复字符问题
            content = re.sub(r'工具 工具 工具.*?"工具.*?工具"工具', '"""工具类"""', content)
            content = re.sub(r'工具"工具"工具"工具', '"""工具类"""', content)
            
            # 3. 修复其他重复模式
            content = re.sub(r'(\w)\1{3,}', r'\1', content)  # 移除重复字符
            
            # 4. 修复常见的乱码问题（更精确的替换）
            specific_fixes = [
                (r'获取默默认配置置', '获取默认配置'),
                (r'认配', '默认配置'),
                (r'管理\?', '管理器'),
                (r'工\?', '工具'),
                (r'缓存\?', '缓存'),
                (r'验证\?', '验证'),
                (r'适配\?', '适配器'),
                (r'监控\?', '监控器'),
                (r'状\?', '状态'),
                (r'阈\?', '阈值'),
                (r'记\?', '记录'),
                (r'文\?', '文件'),
                (r'异常\?', '异常'),
                (r'一致\?', '一致性'),
                (r'范\?', '范围'),
                (r'比\?', '比例'),
                (r'次\?', '次数'),
                (r'毫秒\?', '毫秒'),
            ]
            
            for pattern, replacement in specific_fixes:
                content = re.sub(pattern, replacement, content)
            
            # 5. 修复docstring结构
            lines = content.split('\n')
            fixed_lines = []
            
            for line in lines:
                # 如果行包含未闭合的docstring，尝试修复
                if '"""' in line and line.count('"""') == 1:
                    # 检查是否是开始的docstring
                    if line.strip().startswith('"""') and not line.strip().endswith('"""'):
                        # 如果行很短且看起来像是简单的docstring，直接闭合
                        if len(line.strip()) < 50 and not any(char in line for char in ['{', '}', '(', ')', '[', ']']):
                            line = line.rstrip() + '"""'
                
                fixed_lines.append(line)
            
            content = '\n'.join(fixed_lines)
            
            # 6. 最后清理：移除明显的语法错误
            # 修复中文标点在代码中的问题
            content = re.sub(r'"""([^"]*?)、([^"]*?)"""', r'"""\1, \2"""', content)
            
            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print(f"Fixed: {filepath}")
            
        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    precise_fix()
    print("Precise fix completed")
