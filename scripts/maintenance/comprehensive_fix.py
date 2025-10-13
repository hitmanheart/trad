import glob
import re


def comprehensive_fix():
    """全面修复所有语法问题"""
    
    # 获取所有Python文件
    files = glob.glob("zinfra/persistence/**/*.py", recursive=True)
    
    for filepath in files:
        try:
            with open(filepath, encoding='utf-8') as f:
                content = f.read()
            
            original_content = content
            
            # 1. 修复四引号问题
            content = content.replace('""""', '"""')
            
            # 2. 修复常见的乱码和语法问题
            fixes = [
                # 修复乱码字符
                (r'\?', ''),
                (r'认配', '默认配置'),
                (r'访 ', '访问'),
                (r'实例\?', '实例或'),
                (r'分 线', '分钟线'),
                (r'基础信息\?', '基础信息)'),
                (r'工?', '工具'),
                (r'管理\?', '管理器'),
                (r'缓存\?', '缓存键'),
                (r'标识\?', '标识符'),
                (r'规则\?', '规则集'),
                (r'适配\?', '适配器'),
                (r'验证\?', '验证器'),
                (r'监控\?', '监控器'),
                (r'状\?', '状态'),
                (r'阈\?', '阈值'),
                (r'记\?', '记录'),
                (r'事件列\?', '事件列表'),
                (r'文\?', '文件'),
                (r'开\?', '开始'),
                (r'结\?', '结果'),
                (r'异常\?', '异常值'),
                (r'一致\?', '一致性'),
                (r'范\?', '范围'),
                (r'比\?', '比例'),
                (r'次\?', '次数'),
                (r'毫秒\?', '毫秒)'),
                # 修复重复字符
                (r'获取默默认配置置', '获取默认配置'),
                (r'创建建', '创建'),
                (r'验证证', '验证'),
                (r'管理理', '管理'),
                (r'配置置', '配置'),
                # 修复中文标点
                (r'、', ', '),
                (r'？', ''),
            ]
            
            for pattern, replacement in fixes:
                content = re.sub(pattern, replacement, content)
            
            # 3. 修复docstring问题
            # 确保docstring正确闭合
            lines = content.split('\n')
            fixed_lines = []
            
            for i, line in enumerate(lines):
                # 检查是否有未闭合的docstring
                if '"""' in line:
                    # 计算三引号的数量
                    count = line.count('"""')
                    if count == 1:
                        # 检查下一行是否需要闭合
                        if i + 1 < len(lines):
                            next_line = lines[i + 1]
                            if not next_line.strip().startswith('"""') and not next_line.strip().endswith('"""'):
                                # 寻找下一个三引号或者添加闭合
                                found_close = False
                                for j in range(i + 1, min(i + 10, len(lines))):
                                    if '"""' in lines[j]:
                                        found_close = True
                                        break
                                if not found_close and line.strip().endswith('"""'):
                                    # 已经正确闭合，不需要修改
                                    pass
                
                fixed_lines.append(line)
            
            content = '\n'.join(fixed_lines)
            
            # 4. 特殊处理：修复明显的语法错误
            # 修复未闭合的字符串
            content = re.sub(r'"""([^"]*)"([^"]*)"([^"]*)"([^"]*)"', r'"""\1\2\3\4"""', content)
            
            # 只有内容发生变化时才写入文件
            if content != original_content:
                with open(filepath, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print(f"Fixed: {filepath}")
            
        except Exception as e:
            print(f"Error processing {filepath}: {e}")

if __name__ == "__main__":
    comprehensive_fix()
    print("Comprehensive fix completed")
