#!/usr/bin/env python3
"""
UTF-8编码保护机制实现
确保所有文件操作都使用正确的编码参数
"""

import ast
import glob
from pathlib import Path


class UTF8ProtectionAnalyzer:
    """UTF-8编码保护分析器"""

    def __init__(self):
        self.issues = []
        self.fixed_files = []

    def analyze_file(self, file_path: Path) -> dict:
        """分析单个文件的编码使用情况"""
        try:
            with open(file_path, encoding='utf-8') as f:
                content = f.read()

            # 解析AST
            tree = ast.parse(content, filename=str(file_path))

            issues = []

            # 查找所有的open()调用
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if (isinstance(node.func, ast.Name) and node.func.id == 'open') or \
                       (isinstance(node.func, ast.Attribute) and node.func.attr == 'open'):

                        # 检查是否指定了encoding参数
                        has_encoding = False
                        has_newline = False

                        for keyword in node.keywords:
                            if keyword.arg == 'encoding':
                                has_encoding = True
                                # 检查是否是utf-8
                                if isinstance(keyword.value, ast.Constant):
                                    if keyword.value.value != 'utf-8':
                                        issues.append({
                                            'line': node.lineno,
                                            'type': 'wrong_encoding',
                                            'encoding': keyword.value.value
                                        })
                            elif keyword.arg == 'newline':
                                has_newline = True

                        if not has_encoding:
                            issues.append({
                                'line': node.lineno,
                                'type': 'missing_encoding'
                            })

                        # 对于写入操作，检查newline参数
                        if len(node.args) > 1:
                            if isinstance(node.args[1], ast.Constant):
                                mode = node.args[1].value
                                if 'w' in mode and not has_newline:
                                    issues.append({
                                        'line': node.lineno,
                                        'type': 'missing_newline',
                                        'mode': mode
                                    })

            return {
                'file': file_path,
                'issues': issues,
                'has_issues': len(issues) > 0
            }

        except Exception as e:
            return {
                'file': file_path,
                'error': str(e),
                'has_issues': True
            }

    def scan_project(self, exclude_dirs: list[str] = None) -> dict:
        """扫描整个项目"""
        if exclude_dirs is None:
            exclude_dirs = ['.git', '__pycache__', '.pytest_cache', 'node_modules', '888']

        print("🔍 扫描项目中的文件编码使用情况...")

        all_files = []
        for pattern in ['**/*.py']:
            all_files.extend(glob.glob(pattern, recursive=True))

        # 过滤排除的目录
        filtered_files = []
        for file_path in all_files:
            path_parts = Path(file_path).parts
            if not any(excluded in path_parts for excluded in exclude_dirs):
                filtered_files.append(Path(file_path))

        print(f"   找到 {len(filtered_files)} 个Python文件")

        results = {
            'total_files': len(filtered_files),
            'files_with_issues': 0,
            'total_issues': 0,
            'issue_types': {},
            'problematic_files': []
        }

        for file_path in filtered_files:
            analysis = self.analyze_file(file_path)

            if analysis.get('has_issues', False):
                results['files_with_issues'] += 1
                results['problematic_files'].append(analysis)

                if 'issues' in analysis:
                    results['total_issues'] += len(analysis['issues'])

                    for issue in analysis['issues']:
                        issue_type = issue['type']
                        results['issue_types'][issue_type] = results['issue_types'].get(issue_type, 0) + 1

        return results

    def generate_protection_recommendations(self, scan_results: dict) -> list[str]:
        """生成保护建议"""
        recommendations = []

        if scan_results['files_with_issues'] > 0:
            recommendations.append("🚨 发现编码安全问题，需要立即修复")

            # 按问题类型给出建议
            for issue_type, count in scan_results['issue_types'].items():
                if issue_type == 'missing_encoding':
                    recommendations.append(f"   📝 {count} 处缺少encoding参数，建议添加encoding='utf-8'")
                elif issue_type == 'wrong_encoding':
                    recommendations.append(f"   ⚠️ {count} 处使用了非UTF-8编码，建议统一为utf-8")
                elif issue_type == 'missing_newline':
                    recommendations.append(f"   📄 {count} 处写入操作缺少newline参数，建议添加newline=''")

        # 通用建议
        recommendations.extend([
            "",
            "🛡️ 编码保护最佳实践:",
            "   1. 所有文件操作必须明确指定encoding='utf-8'",
            "   2. 写入操作应指定newline=''以保持原始行尾",
            "   3. 使用上下文管理器(with语句)确保文件正确关闭",
            "   4. 在脚本开头添加# -*- coding: utf-8 -*-",
            "   5. 设置IDE默认编码为UTF-8"
        ])

        return recommendations

    def create_protection_template(self) -> str:
        """创建编码保护模板"""
        template = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件操作编码保护模板
"""

import os
from pathlib import Path
from typing import Union


def safe_read_file(file_path: Union[str, Path], encoding: str = 'utf-8') -> str:
    """安全读取文件"""
    with open(file_path, 'r', encoding=encoding) as f:
        return f.read()


def safe_write_file(file_path: Union[str, Path], content: str,
                   encoding: str = 'utf-8', newline: str = '') -> None:
    """安全写入文件，保持原始行尾"""
    with open(file_path, 'w', encoding=encoding, newline=newline) as f:
        f.write(content)


def safe_append_file(file_path: Union[str, Path], content: str,
                    encoding: str = 'utf-8', newline: str = '') -> None:
    """安全追加文件"""
    with open(file_path, 'a', encoding=encoding, newline=newline) as f:
        f.write(content)


# 使用示例:
if __name__ == "__main__":
    # 正确的文件操作方式
    content = safe_read_file("example.py")
    safe_write_file("output.py", content)

    print("✅ 文件操作完成，编码安全")
'''
        return template


def create_git_attributes_file():
    """创建.gitattributes文件确保行尾一致性"""
    gitattributes_content = '''# 确保所有文本文件使用LF行尾
* text=auto eol=lf

# Python文件强制使用LF
*.py text eol=lf

# 配置文件使用LF
*.json text eol=lf
*.yaml text eol=lf
*.yml text eol=lf
*.toml text eol=lf
*.cfg text eol=lf
*.ini text eol=lf

# Markdown文件使用LF
*.md text eol=lf

# Shell脚本使用LF
*.sh text eol=lf
*.bash text eol=lf

# 二进制文件不进行行尾转换
*.png binary
*.jpg binary
*.jpeg binary
*.gif binary
*.ico binary
*.pdf binary
*.zip binary
*.tar.gz binary
*.whl binary
*.egg binary

# Windows批处理文件使用CRLF
*.bat text eol=crlf
*.cmd text eol=crlf
*.ps1 text eol=crlf
'''

    gitattributes_path = Path('.gitattributes')

    if gitattributes_path.exists():
        print("⚠️ .gitattributes 文件已存在")
        with open(gitattributes_path, encoding='utf-8') as f:
            existing_content = f.read()

        if 'eol=lf' in existing_content:
            print("   ✅ 已包含行尾设置")
            return False
        else:
            print("   📝 需要更新行尾设置")

    with open(gitattributes_path, 'w', encoding='utf-8', newline='') as f:
        f.write(gitattributes_content)

    print("✅ .gitattributes 文件已创建/更新")
    return True


def main():
    """主函数"""
    print("🛡️ UTF-8编码保护机制实现")
    print("=" * 50)

    # 1. 扫描项目
    analyzer = UTF8ProtectionAnalyzer()
    results = analyzer.scan_project()

    # 2. 显示扫描结果
    print("\n📊 扫描结果:")
    print(f"   总文件数: {results['total_files']}")
    print(f"   有问题的文件: {results['files_with_issues']}")
    print(f"   总问题数: {results['total_issues']}")

    if results['issue_types']:
        print("\n   问题类型分布:")
        for issue_type, count in results['issue_types'].items():
            type_name = {
                'missing_encoding': '缺少encoding参数',
                'wrong_encoding': '错误的encoding',
                'missing_newline': '缺少newline参数'
            }.get(issue_type, issue_type)
            print(f"     {type_name}: {count}")

    # 3. 生成建议
    recommendations = analyzer.generate_protection_recommendations(results)
    print("\n💡 保护建议:")
    for rec in recommendations:
        print(rec)

    # 4. 创建保护模板
    template = analyzer.create_protection_template()
    template_path = Path('scripts/utf8_protection_template.py')
    template_path.parent.mkdir(exist_ok=True)

    with open(template_path, 'w', encoding='utf-8', newline='') as f:
        f.write(template)
    print(f"\n📄 编码保护模板已创建: {template_path}")

    # 5. 创建.gitattributes
    gitattributes_created = create_git_attributes_file()

    # 6. 显示最严重的问题文件
    if results['problematic_files']:
        print("\n🚨 最需要修复的文件 (前10个):")
        sorted_files = sorted(results['problematic_files'],
                            key=lambda x: len(x.get('issues', [])), reverse=True)

        for i, file_info in enumerate(sorted_files[:10], 1):
            file_path = file_info['file']
            issue_count = len(file_info.get('issues', []))
            print(f"   {i:2}. {file_path} ({issue_count} 个问题)")

    print("\n✅ UTF-8编码保护分析完成")

    if results['files_with_issues'] > 0:
        print(f"\n⚠️ 建议立即修复 {results['files_with_issues']} 个有问题的文件")
        print("   可以使用生成的模板作为参考")

    return results


if __name__ == "__main__":
    main()
