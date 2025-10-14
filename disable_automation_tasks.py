#!/usr/bin/env python3
"""
禁用可能触发批量修复的自动化任务
"""

import json
import os
import shutil
import subprocess
from pathlib import Path


class AutomationTaskDisabler:
    """自动化任务禁用器"""

    def __init__(self):
        self.backup_dir = Path("backups/automation_backup")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.disabled_tasks = []
        self.analysis_results = {}

    def analyze_pre_commit_hooks(self) -> dict:
        """分析pre-commit钩子"""
        print("🔍 分析pre-commit钩子...")

        results = {
            'config_file': '.pre-commit-config.yaml',
            'hooks_found': [],
            'risky_hooks': [],
            'custom_scripts': []
        }

        config_file = Path('.pre-commit-config.yaml')
        if config_file.exists():
            try:
                import yaml
                with open(config_file, encoding='utf-8') as f:
                    config = yaml.safe_load(f)

                if 'repos' in config:
                    for repo in config['repos']:
                        if 'hooks' in repo:
                            for hook in repo['hooks']:
                                hook_info = {
                                    'id': hook.get('id', 'unknown'),
                                    'repo': repo.get('repo', 'unknown'),
                                    'args': hook.get('args', []),
                                    'files': hook.get('files', ''),
                                    'exclude': hook.get('exclude', '')
                                }
                                results['hooks_found'].append(hook_info)

                                # 识别可能有风险的钩子
                                risky_patterns = [
                                    'fix', 'format', 'encoding', 'utf8', 'syntax',
                                    'trailing-whitespace', 'end-of-file-fixer',
                                    'mixed-line-ending'
                                ]

                                if any(pattern in hook_info['id'].lower() for pattern in risky_patterns):
                                    results['risky_hooks'].append(hook_info)

                                # 识别自定义脚本
                                if 'local' in repo.get('repo', ''):
                                    results['custom_scripts'].append(hook_info)

            except Exception as e:
                results['error'] = f"解析配置文件失败: {e}"
        else:
            results['error'] = "未找到.pre-commit-config.yaml文件"

        self.analysis_results['pre_commit'] = results
        return results

    def analyze_git_hooks(self) -> dict:
        """分析Git钩子"""
        print("🔍 分析Git钩子...")

        results = {
            'hooks_dir': '.git/hooks',
            'active_hooks': [],
            'hook_contents': {}
        }

        hooks_dir = Path('.git/hooks')
        if hooks_dir.exists():
            for hook_file in hooks_dir.iterdir():
                if hook_file.is_file() and not hook_file.name.endswith('.sample'):
                    results['active_hooks'].append(hook_file.name)

                    try:
                        with open(hook_file, encoding='utf-8') as f:
                            content = f.read()
                            results['hook_contents'][hook_file.name] = {
                                'size': len(content),
                                'lines': len(content.split('\n')),
                                'contains_python': 'python' in content.lower(),
                                'contains_fix': 'fix' in content.lower(),
                                'executable': os.access(hook_file, os.X_OK)
                            }
                    except Exception as e:
                        results['hook_contents'][hook_file.name] = {'error': str(e)}

        self.analysis_results['git_hooks'] = results
        return results

    def analyze_vscode_settings(self) -> dict:
        """分析VSCode设置"""
        print("🔍 分析VSCode设置...")

        results = {
            'settings_file': '.vscode/settings.json',
            'auto_format': False,
            'format_on_save': False,
            'risky_settings': []
        }

        settings_file = Path('.vscode/settings.json')
        if settings_file.exists():
            try:
                with open(settings_file, encoding='utf-8') as f:
                    settings = json.load(f)

                # 检查自动格式化设置
                risky_keys = [
                    'editor.formatOnSave',
                    'editor.formatOnPaste',
                    'editor.codeActionsOnSave',
                    'python.formatting.provider',
                    'files.encoding',
                    'files.eol'
                ]

                for key in risky_keys:
                    if key in settings:
                        results['risky_settings'].append({
                            'key': key,
                            'value': settings[key]
                        })

                        if key == 'editor.formatOnSave' and settings[key]:
                            results['format_on_save'] = True

                        if 'format' in key.lower():
                            results['auto_format'] = True

            except Exception as e:
                results['error'] = f"解析VSCode设置失败: {e}"

        self.analysis_results['vscode'] = results
        return results

    def analyze_scheduled_tasks(self) -> dict:
        """分析Windows计划任务"""
        print("🔍 分析Windows计划任务...")

        results = {
            'python_tasks': [],
            'fix_tasks': [],
            'maintenance_tasks': []
        }

        try:
            # 查询所有任务
            cmd = ['schtasks', '/query', '/fo', 'csv', '/v']
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0:
                lines = result.stdout.strip().split('\n')
                if len(lines) > 1:  # 有标题行
                    for line in lines[1:]:
                        if 'python' in line.lower() or 'fix' in line.lower() or 'maintenance' in line.lower():
                            task_info = line.split(',')
                            if len(task_info) > 0:
                                task_name = task_info[0].strip('"')

                                if 'python' in line.lower():
                                    results['python_tasks'].append(task_name)
                                if 'fix' in line.lower():
                                    results['fix_tasks'].append(task_name)
                                if 'maintenance' in line.lower():
                                    results['maintenance_tasks'].append(task_name)

        except Exception as e:
            results['error'] = f"查询计划任务失败: {e}"

        self.analysis_results['scheduled_tasks'] = results
        return results

    def create_backup(self, file_path: Path, backup_name: str):
        """创建备份文件"""
        if file_path.exists():
            backup_path = self.backup_dir / backup_name
            shutil.copy2(file_path, backup_path)
            print(f"   ✅ 已备份: {file_path} -> {backup_path}")
            return backup_path
        return None

    def disable_pre_commit_hooks(self, hook_ids: list[str] = None) -> dict:
        """禁用pre-commit钩子"""
        print("🚫 禁用pre-commit钩子...")

        results = {'disabled': [], 'errors': []}

        config_file = Path('.pre-commit-config.yaml')
        if not config_file.exists():
            results['errors'].append("未找到.pre-commit-config.yaml文件")
            return results

        # 备份原始配置
        backup_path = self.create_backup(config_file, 'pre-commit-config.yaml.backup')

        try:
            import yaml
            with open(config_file, encoding='utf-8') as f:
                config = yaml.safe_load(f)

            # 如果没有指定要禁用的钩子，禁用所有风险钩子
            if hook_ids is None:
                risky_hooks = self.analysis_results.get('pre_commit', {}).get('risky_hooks', [])
                hook_ids = [hook['id'] for hook in risky_hooks]

            # 禁用指定的钩子
            if 'repos' in config:
                for repo in config['repos']:
                    if 'hooks' in repo:
                        for hook in repo['hooks']:
                            if hook.get('id') in hook_ids:
                                # 添加stages: [manual]来禁用自动执行
                                hook['stages'] = ['manual']
                                results['disabled'].append(hook.get('id'))
                                print(f"   🚫 已禁用钩子: {hook.get('id')}")

            # 写回配置文件
            with open(config_file, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, default_flow_style=False, allow_unicode=True)

            self.disabled_tasks.extend(results['disabled'])

        except Exception as e:
            results['errors'].append(f"禁用pre-commit钩子失败: {e}")

        return results

    def disable_vscode_auto_format(self) -> dict:
        """禁用VSCode自动格式化"""
        print("🚫 禁用VSCode自动格式化...")

        results = {'disabled': [], 'errors': []}

        settings_file = Path('.vscode/settings.json')
        if not settings_file.exists():
            results['errors'].append("未找到.vscode/settings.json文件")
            return results

        # 备份原始设置
        backup_path = self.create_backup(settings_file, 'vscode-settings.json.backup')

        try:
            with open(settings_file, encoding='utf-8') as f:
                settings = json.load(f)

            # 禁用自动格式化相关设置
            format_settings = {
                'editor.formatOnSave': False,
                'editor.formatOnPaste': False,
                'editor.formatOnType': False
            }

            for key, value in format_settings.items():
                if key in settings and settings[key] != value:
                    settings[key] = value
                    results['disabled'].append(f"{key}: {value}")
                    print(f"   🚫 已禁用: {key}")

            # 写回设置文件
            with open(settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2, ensure_ascii=False)

            self.disabled_tasks.extend(results['disabled'])

        except Exception as e:
            results['errors'].append(f"禁用VSCode自动格式化失败: {e}")

        return results

    def create_safe_pre_commit_config(self) -> dict:
        """创建安全的pre-commit配置"""
        print("🛡️ 创建安全的pre-commit配置...")

        safe_config = {
            'repos': [
                {
                    'repo': 'https://github.com/pre-commit/pre-commit-hooks',
                    'rev': 'v4.4.0',
                    'hooks': [
                        {
                            'id': 'check-merge-conflict',
                            'stages': ['commit']
                        },
                        {
                            'id': 'check-added-large-files',
                            'stages': ['commit']
                        },
                        # 注意：移除了可能修改文件的钩子
                        # - end-of-file-fixer
                        # - trailing-whitespace
                        # - mixed-line-ending
                    ]
                },
                {
                    'repo': 'local',
                    'hooks': [
                        {
                            'id': 'utf8-encoding-check-only',
                            'name': 'UTF-8 Encoding Check (Read-only)',
                            'entry': 'python scripts/hooks/check_utf8_readonly.py',
                            'language': 'system',
                            'files': r'\.py$',
                            'stages': ['commit']
                        }
                    ]
                }
            ]
        }

        config_file = Path('.pre-commit-config-safe.yaml')

        try:
            import yaml
            with open(config_file, 'w', encoding='utf-8') as f:
                yaml.dump(safe_config, f, default_flow_style=False, allow_unicode=True)

            print(f"   ✅ 已创建安全配置: {config_file}")
            return {'success': True, 'file': str(config_file)}

        except Exception as e:
            return {'success': False, 'error': str(e)}

    def generate_disable_report(self) -> str:
        """生成禁用报告"""
        report_lines = [
            "# 自动化任务禁用报告",
            f"生成时间: {os.popen('date /t & time /t').read().strip()}",
            "",
            "## 分析结果",
            ""
        ]

        # Pre-commit分析
        if 'pre_commit' in self.analysis_results:
            pc_results = self.analysis_results['pre_commit']
            report_lines.extend([
                "### Pre-commit钩子",
                f"- 总钩子数: {len(pc_results.get('hooks_found', []))}",
                f"- 风险钩子数: {len(pc_results.get('risky_hooks', []))}",
                f"- 自定义脚本数: {len(pc_results.get('custom_scripts', []))}",
                ""
            ])

            if pc_results.get('risky_hooks'):
                report_lines.append("风险钩子列表:")
                for hook in pc_results['risky_hooks']:
                    report_lines.append(f"- {hook['id']} ({hook['repo']})")
                report_lines.append("")

        # VSCode分析
        if 'vscode' in self.analysis_results:
            vs_results = self.analysis_results['vscode']
            report_lines.extend([
                "### VSCode设置",
                f"- 自动格式化: {vs_results.get('auto_format', False)}",
                f"- 保存时格式化: {vs_results.get('format_on_save', False)}",
                f"- 风险设置数: {len(vs_results.get('risky_settings', []))}",
                ""
            ])

        # 禁用操作
        if self.disabled_tasks:
            report_lines.extend([
                "## 已禁用的任务",
                ""
            ])
            for task in self.disabled_tasks:
                report_lines.append(f"- {task}")
            report_lines.append("")

        # 建议
        report_lines.extend([
            "## 建议",
            "",
            "1. 定期检查备份文件的完整性",
            "2. 团队成员需要同步更新配置",
            "3. 考虑使用只读检查替代修改型钩子",
            "4. 建立手动代码质量检查流程",
            ""
        ])

        return "\n".join(report_lines)


def main():
    """主函数"""
    print("🚫 自动化任务禁用工具")
    print("=" * 50)

    disabler = AutomationTaskDisabler()

    # 1. 分析现有自动化任务
    print("\n📊 分析现有自动化任务...")

    pre_commit_results = disabler.analyze_pre_commit_hooks()
    git_hooks_results = disabler.analyze_git_hooks()
    vscode_results = disabler.analyze_vscode_settings()
    scheduled_results = disabler.analyze_scheduled_tasks()

    # 2. 显示分析结果
    print("\n📈 分析结果:")
    print(f"   Pre-commit钩子: {len(pre_commit_results.get('hooks_found', []))} 个")
    print(f"   风险钩子: {len(pre_commit_results.get('risky_hooks', []))} 个")
    print(f"   Git钩子: {len(git_hooks_results.get('active_hooks', []))} 个")
    print(f"   VSCode风险设置: {len(vscode_results.get('risky_settings', []))} 个")
    print(f"   计划任务: {len(scheduled_results.get('python_tasks', []))} 个Python任务")

    # 3. 显示风险钩子详情
    if pre_commit_results.get('risky_hooks'):
        print("\n⚠️ 发现的风险钩子:")
        for hook in pre_commit_results['risky_hooks']:
            print(f"   - {hook['id']}: {hook.get('repo', 'unknown')}")

    # 4. 询问是否禁用
    print("\n🤔 建议的禁用操作:")
    print("   1. 禁用风险pre-commit钩子")
    print("   2. 禁用VSCode自动格式化")
    print("   3. 创建安全的pre-commit配置")

    # 自动执行建议的操作
    print("\n🚫 执行禁用操作...")

    # 禁用风险钩子
    if pre_commit_results.get('risky_hooks'):
        disable_results = disabler.disable_pre_commit_hooks()
        if disable_results['disabled']:
            print(f"   ✅ 已禁用 {len(disable_results['disabled'])} 个钩子")
        if disable_results['errors']:
            print(f"   ❌ 禁用失败: {disable_results['errors']}")

    # 禁用VSCode自动格式化
    if vscode_results.get('format_on_save') or vscode_results.get('auto_format'):
        vscode_disable_results = disabler.disable_vscode_auto_format()
        if vscode_disable_results['disabled']:
            print("   ✅ 已禁用VSCode自动格式化")

    # 创建安全配置
    safe_config_results = disabler.create_safe_pre_commit_config()
    if safe_config_results.get('success'):
        print("   ✅ 已创建安全配置文件")

    # 5. 生成报告
    report = disabler.generate_disable_report()
    report_file = Path("automation_disable_report.md")

    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)

    print(f"\n📄 已生成禁用报告: {report_file}")

    # 6. 最终建议
    print("\n💡 后续建议:")
    print("   1. 检查备份文件是否完整")
    print("   2. 通知团队成员配置变更")
    print("   3. 手动运行代码质量检查")
    print("   4. 监控是否还有其他自动化任务触发")

    print("\n✅ 自动化任务禁用完成")

    return {
        'analysis': disabler.analysis_results,
        'disabled_tasks': disabler.disabled_tasks,
        'backup_dir': str(disabler.backup_dir)
    }


if __name__ == "__main__":
    main()
