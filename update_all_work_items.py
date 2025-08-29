#!/usr/bin/env python3

"""
脚本用于修复README.md文件中的所有工作项编号格式，
将工作项编号格式从"1)、2)、3)"修改为"x.x"格式
"""

import re


def update_work_item_numbers():
    """更新README文件中的所有工作项编号格式"""
    readme_path = "README.md"

    try:
        # 读取README文件内容
        with open(readme_path, encoding='utf-8') as f:
            content = f.read()

        # 定义要替换的模式和替换函数
        def replace_pattern(match):
            # 获取匹配的数字
            number = match.group(1)
            # 获取上下文信息来判断这是哪个层级的编号
            full_match = match.group(0)
            # 简单的上下文判断，通过查看前面的文本
            return f"{number}."

        # 替换所有形如"1) "的编号格式为"1. "
        # 但需要避免替换已经正确格式化的编号（如1.1, 2.2等）
        # 使用正则表达式进行更精确的匹配和替换

        # 先处理形如"1)  [✅ 已完成]"的模式
        pattern1 = r'(\d+)\)  \['
        content = re.sub(pattern1, r'\1.  [', content)

        # 处理形如"1) 容错架构升级："的模式
        pattern2 = r'(\d+)\) ([^\[])'
        content = re.sub(pattern2, r'\1. \2', content)

        # 处理形如"1）✅ 数据溯源与版本化:"的模式（中文括号）
        pattern3 = r'(\d+）)'
        content = re.sub(pattern3, r'\1 ', content)
        # 然后将中文括号替换为英文括号加点
        content = content.replace('1） ', '1. ')
        content = content.replace('2） ', '2. ')
        content = content.replace('3） ', '3. ')
        content = content.replace('4） ', '4. ')
        content = content.replace('5） ', '5. ')
        content = content.replace('6） ', '6. ')
        content = content.replace('7） ', '7. ')

        # 处理"后续开发方向"部分的编号格式
        # 匹配"## 后续开发方向"后的数字编号
        def replace_development_direction(match):
            lines = match.group(0).split('\n')
            result = [lines[0]]  # 保留标题行
            for i, line in enumerate(lines[1:], 1):
                if line.strip() and re.match(r'^\d+\.', line.strip()):
                    # 将"1. "格式替换为"12.1. "格式（作为第12章的子章节）
                    line = re.sub(r'^(\d+)\.', f'12.{i}.', line)
                result.append(line)
            return '\n'.join(result)
        
        content = re.sub(r'## 后续开发方向[\s\S]*?(?=\n## |$)', replace_development_direction, content)

        # 处理"代码规范与调试"部分的编号格式
        def replace_code_spec(match):
            lines = match.group(0).split('\n')
            result = []
            section_counter = 1
            for line in lines:
                if line.strip() and re.match(r'^(\d+)\.', line.strip()):
                    # 将"1. "格式替换为"13.1. "格式
                    line = re.sub(r'^(\d+)\.', f'13.{section_counter}.', line)
                    section_counter += 1
                result.append(line)
            return '\n'.join(result)
        
        content = re.sub(r'### 代码规范[\s\S]*?(?=\n## |$)', replace_code_spec, content)
        
        def replace_debug_methods(match):
            lines = match.group(0).split('\n')
            result = []
            section_counter = 1
            for line in lines:
                if line.strip() and re.match(r'^(\d+)\.', line.strip()):
                    # 将"1. "格式替换为"13.1. "格式
                    line = re.sub(r'^(\d+)\.', f'13.{section_counter}.', line)
                    section_counter += 1
                result.append(line)
            return '\n'.join(result)
        
        content = re.sub(r'### 调试工具与方法[\s\S]*?(?=\n## |$)', replace_debug_methods, content)

        # 处理"环境配置与依赖"部分的编号格式
        def replace_env_config(match):
            lines = match.group(0).split('\n')
            result = []
            section_counter = 1
            for line in lines:
                if line.strip() and re.match(r'^(\d+)\.\s+\*\*', line.strip()):
                    # 将"1.  **"格式替换为"14.1.  **"格式
                    line = re.sub(r'^(\d+)\.', f'14.{section_counter}.', line)
                    section_counter += 1
                result.append(line)
            return '\n'.join(result)
        
        content = re.sub(r'### 分钟级数据配置[\s\S]*?(?=\n## |$)', replace_env_config, content)

        # 处理"附录：系统流程与接口标准化原则"部分的编号格式
        def replace_appendix(match):
            # 将"A.1"替换为"15.1"
            return match.group(0).replace('A.1', '15.1')
        
        content = re.sub(r'### A\.1 核心接口标准化[\s\S]*?(?=\n## |$)', replace_appendix, content)

        # 处理"随手记"部分的编号格式
        def replace_notes(match):
            # 将"1."替换为"16.1."
            return match.group(0).replace('1.', '16.1.')
        
        content = re.sub(r'## 随手记[\s\S]*?(?=\n## |$)', replace_notes, content)

        # 写回文件
        with open(readme_path, 'w', encoding='utf-8') as f:
            f.write(content)

        print("README文件中的工作项编号格式已成功更新！")

    except FileNotFoundError:
        print(f"错误：找不到文件 {readme_path}")
    except Exception as e:
        print(f"更新过程中发生错误：{e}")

if __name__ == "__main__":
    update_work_item_numbers()
