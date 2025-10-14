"""迁移工具命令行接口

提供用户友好的迁移操作界面，支持完整的迁移流程管理。

主要功能：
1. 迁移流程管理
2. 回滚点管理
3. 状态查询
4. 配置管理
5. 报告生成
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import click

from .code_analyzer import CodeAnalyzer
from .compatibility_checker import CompatibilityChecker
from .migration_manager import MigrationConfig, MigrationManager
from .rollback_manager import BackupType, RollbackConfig, RollbackManager


@click.group()
@click.option("--project-root", "-p", default=".", help="项目根目录路径")
@click.option("--verbose", "-v", is_flag=True, help="详细输出")
@click.pass_context
def cli(ctx, project_root: str, verbose: bool):
    """迁移工具命令行接口"""
    ctx.ensure_object(dict)
    ctx.obj["project_root"] = Path(project_root).resolve()
    ctx.obj["verbose"] = verbose

    # 设置日志级别
    import logging

    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(asctime)s - %(levelname)s - %(message)s")


@cli.group()
@click.pass_context
def migrate(ctx):
    """迁移相关命令"""


@migrate.command()
@click.option("--target-dirs", "-t", multiple=True, help="目标目录（可多个）")
@click.option("--exclude", "-e", multiple=True, help="排除模式（可多个）")
@click.option("--dry-run", "-d", is_flag=True, help="试运行模式")
@click.option("--no-backup", is_flag=True, help="不创建备份")
@click.option("--batch-size", "-b", default=10, help="批处理大小")
@click.option("--auto-fix", is_flag=True, help="自动修复兼容性问题")
@click.option("--no-rollback", is_flag=True, help="失败时不自动回滚")
@click.pass_context
def start(ctx, target_dirs, exclude, dry_run, no_backup, batch_size, auto_fix, no_rollback):
    """开始迁移过程"""
    project_root = ctx.obj["project_root"]

    click.echo(f"🚀 开始迁移项目: {project_root}")

    # 创建迁移配置
    config = MigrationConfig(
        project_root=str(project_root),
        target_directories=list(target_dirs) if target_dirs else None,
        exclude_patterns=list(exclude) if exclude else None,
        dry_run=dry_run,
        create_backup=not no_backup,
        auto_fix_issues=auto_fix,
        rollback_on_failure=not no_rollback,
        batch_size=batch_size,
    )

    # 显示配置
    if ctx.obj["verbose"]:
        click.echo("📋 迁移配置:")
        click.echo(f"  - 试运行: {dry_run}")
        click.echo(f"  - 创建备份: {not no_backup}")
        click.echo(f"  - 自动修复: {auto_fix}")
        click.echo(f"  - 自动回滚: {not no_rollback}")
        click.echo(f"  - 批处理大小: {batch_size}")

    # 创建迁移管理器
    manager = MigrationManager(config)

    try:
        # 开始迁移
        result = manager.start_migration()

        if result.success:
            click.echo("✅ 迁移完成!")

            # 显示统计信息
            progress = result.progress
            click.echo("📊 统计信息:")
            click.echo(f"  - 总文件数: {progress.total_files}")
            click.echo(f"  - 成功处理: {progress.successful_files}")
            click.echo(f"  - 处理失败: {progress.failed_files}")

            if progress.start_time and progress.end_time:
                duration = progress.end_time - progress.start_time
                click.echo(f"  - 耗时: {duration}")
        else:
            click.echo("❌ 迁移失败!")
            if result.progress.error_message:
                click.echo(f"错误信息: {result.progress.error_message}")

            sys.exit(1)

    except KeyboardInterrupt:
        click.echo("\n⚠️  迁移被用户中断")
        sys.exit(1)
    except Exception as e:
        click.echo(f"❌ 迁移过程中出现异常: {e}")
        sys.exit(1)


@migrate.command()
@click.pass_context
def status(ctx):
    """查看迁移状态"""
    project_root = ctx.obj["project_root"]

    config = MigrationConfig(project_root=str(project_root))
    manager = MigrationManager(config)

    # 尝试加载状态
    if manager.load_state():
        status_info = manager.get_migration_status()

        click.echo("📊 迁移状态:")
        click.echo(f"  - 状态: {status_info['status']}")
        click.echo(f"  - 当前步骤: {status_info['step']}")

        progress = status_info["progress"]
        click.echo(f"  - 进度: {progress['processed_files']}/{progress['total_files']}")

        if progress["total_files"] > 0:
            percentage = progress["processed_files"] / progress["total_files"] * 100
            click.echo(f"  - 完成度: {percentage:.1f}%")

        if status_info["start_time"]:
            click.echo(f"  - 开始时间: {status_info['start_time']}")

        if status_info["error_message"]:
            click.echo(f"  - 错误信息: {status_info['error_message']}")
    else:
        click.echo("ℹ️  没有找到迁移状态信息")


@migrate.command()
@click.option("--output", "-o", help="输出文件路径")
@click.pass_context
def report(ctx, output):
    """生成迁移报告"""
    project_root = ctx.obj["project_root"]

    config = MigrationConfig(project_root=str(project_root))
    manager = MigrationManager(config)

    if manager.load_state():
        report_content = manager.generate_migration_report()

        if output:
            output_path = Path(output)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(report_content)
            click.echo(f"📄 报告已保存到: {output_path}")
        else:
            click.echo(report_content)
    else:
        click.echo("❌ 无法生成报告，没有找到迁移状态")


@cli.group()
@click.pass_context
def analyze(ctx):
    """代码分析相关命令"""


@analyze.command()
@click.option("--exclude", "-e", multiple=True, help="排除模式（可多个）")
@click.option("--output", "-o", help="输出文件路径")
@click.pass_context
def code(ctx, exclude, output):
    """分析代码库"""
    project_root = ctx.obj["project_root"]

    click.echo(f"🔍 分析代码库: {project_root}")

    analyzer = CodeAnalyzer(str(project_root))

    try:
        result = analyzer.analyze_codebase(
            exclude_patterns=list(exclude) if exclude else None,
        )

        # 显示分析结果
        click.echo("📊 分析结果:")
        click.echo(f"  - 需要迁移的文件: {len(result.files_to_migrate)}")
        click.echo(f"  - 需要更新的导入: {len(result.imports_to_update)}")
        click.echo(f"  - 需要转换的方法调用: {len(result.method_calls_to_convert)}")
        click.echo(f"  - 复杂度分数: {result.complexity_score}/100")

        if result.potential_issues:
            click.echo(f"  - 潜在问题: {len(result.potential_issues)}")

            if ctx.obj["verbose"]:
                click.echo("⚠️  潜在问题列表:")
                for issue in result.potential_issues[:10]:  # 只显示前10个
                    click.echo(f"    - {issue}")

        # 保存结果
        if output:
            output_path = Path(output)
            analysis_data = {
                "files_to_migrate": result.files_to_migrate,
                "imports_to_update": [
                    {
                        "file_path": imp.file_path,
                        "line_number": imp.line_number,
                        "import_statement": imp.import_statement,
                        "module_name": imp.module_name,
                        "imported_names": imp.imported_names,
                    }
                    for imp in result.imports_to_update
                ],
                "method_calls_to_convert": [
                    {
                        "file_path": call.file_path,
                        "line_number": call.line_number,
                        "method_name": call.method_name,
                        "object_name": call.object_name,
                        "arguments": call.arguments,
                    }
                    for call in result.method_calls_to_convert
                ],
                "complexity_score": result.complexity_score,
                "potential_issues": result.potential_issues,
            }

            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(analysis_data, f, indent=2, ensure_ascii=False)

            click.echo(f"📄 分析结果已保存到: {output_path}")

    except Exception as e:
        click.echo(f"❌ 代码分析失败: {e}")
        sys.exit(1)


@analyze.command()
@click.option("--check-performance", is_flag=True, help="检查性能回归")
@click.option("--output", "-o", help="输出文件路径")
@click.pass_context
def compatibility(ctx, check_performance, output):
    """检查兼容性"""
    project_root = ctx.obj["project_root"]

    click.echo(f"🔍 检查兼容性: {project_root}")

    checker = CompatibilityChecker(str(project_root))

    try:
        report = checker.check_compatibility(check_performance=check_performance)

        # 显示检查结果
        click.echo("📊 兼容性检查结果:")
        click.echo(f"  - 检查项: {report.total_checks}")
        click.echo(f"  - 通过: {report.passed_checks}")
        click.echo(f"  - 成功率: {report.passed_checks / report.total_checks * 100:.1f}%")

        error_count = len([i for i in report.issues if i.severity == "error"])
        warning_count = len([i for i in report.issues if i.severity == "warning"])

        click.echo(f"  - 错误: {error_count}")
        click.echo(f"  - 警告: {warning_count}")

        if ctx.obj["verbose"] and report.issues:
            click.echo("⚠️  问题列表:")
            for issue in report.issues[:10]:  # 只显示前10个
                severity_icon = "❌" if issue.severity == "error" else "⚠️"
                click.echo(f"    {severity_icon} {issue.description}")

        # 保存结果
        if output:
            output_path = Path(output)
            report_data = {
                "total_checks": report.total_checks,
                "passed_checks": report.passed_checks,
                "issues": [
                    {
                        "type": issue.issue_type,
                        "severity": issue.severity,
                        "description": issue.description,
                        "file_path": issue.file_path,
                        "line_number": issue.line_number,
                        "suggestion": issue.suggestion,
                    }
                    for issue in report.issues
                ],
                "performance_metrics": report.performance_metrics,
                "generated_at": datetime.now().isoformat(),
            }

            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(report_data, f, indent=2, ensure_ascii=False)

            click.echo(f"📄 兼容性报告已保存到: {output_path}")

    except Exception as e:
        click.echo(f"❌ 兼容性检查失败: {e}")
        sys.exit(1)


@cli.group()
@click.pass_context
def rollback(ctx):
    """回滚相关命令"""


@rollback.command()
@click.argument("description")
@click.option(
    "--backup-type",
    "-t",
    type=click.Choice(["full", "incremental", "differential", "snapshot"]),
    default="full",
    help="备份类型",
)
@click.pass_context
def create_point(ctx, description, backup_type):
    """创建回滚点"""
    project_root = ctx.obj["project_root"]

    click.echo(f"📦 创建回滚点: {description}")

    config = RollbackConfig()
    manager = RollbackManager(str(project_root), config)

    try:
        backup_type_enum = BackupType(backup_type)
        point_id = manager.create_rollback_point(description, backup_type_enum)

        click.echo(f"✅ 回滚点创建成功: {point_id}")

    except Exception as e:
        click.echo(f"❌ 创建回滚点失败: {e}")
        sys.exit(1)


@rollback.command()
@click.argument("point_id")
@click.option("--dry-run", "-d", is_flag=True, help="试运行模式")
@click.option("--no-verify", is_flag=True, help="跳过备份验证")
@click.pass_context
def restore(ctx, point_id, dry_run, no_verify):
    """回滚到指定点"""
    project_root = ctx.obj["project_root"]

    click.echo(f"🔄 回滚到点: {point_id}")

    if not dry_run:
        if not click.confirm("确定要执行回滚操作吗？这将覆盖当前文件。"):
            click.echo("操作已取消")
            return

    config = RollbackConfig()
    manager = RollbackManager(str(project_root), config)

    try:
        result = manager.rollback_to_point(
            point_id,
            verify_before=not no_verify,
            dry_run=dry_run,
        )

        if result.success:
            click.echo("✅ 回滚成功!")

            if result.restored_files:
                click.echo(f"📁 恢复文件数: {len(result.restored_files)}")

            if result.end_time:
                duration = result.end_time - result.start_time
                click.echo(f"⏱️  耗时: {duration}")
        else:
            click.echo("❌ 回滚失败!")
            if result.error_message:
                click.echo(f"错误信息: {result.error_message}")
            sys.exit(1)

    except Exception as e:
        click.echo(f"❌ 回滚过程中出现异常: {e}")
        sys.exit(1)


@rollback.command()
@click.pass_context
def list_points(ctx):
    """列出所有回滚点"""
    project_root = ctx.obj["project_root"]

    config = RollbackConfig()
    manager = RollbackManager(str(project_root), config)

    points = manager.list_rollback_points()

    if not points:
        click.echo("ℹ️  没有找到回滚点")
        return

    click.echo("📋 回滚点列表:")
    click.echo()

    for point in points:
        current_marker = " (当前)" if point["is_current"] else ""
        click.echo(f"🔖 {point['point_id']}{current_marker}")
        click.echo(f"   描述: {point['description']}")
        click.echo(f"   创建时间: {point['created_at']}")
        click.echo(f"   备份类型: {point['backup_type']}")
        click.echo(f"   文件数: {point['file_count']}")
        click.echo(f"   大小: {point['backup_size']} 字节")
        click.echo()


@rollback.command()
@click.pass_context
def rollback_status(ctx):
    """查看回滚状态"""
    project_root = ctx.obj["project_root"]

    config = RollbackConfig()
    manager = RollbackManager(str(project_root), config)

    status_info = manager.get_rollback_status()

    click.echo("📊 回滚状态:")
    click.echo(f"  - 状态: {status_info['status']}")
    click.echo(f"  - 当前回滚点: {status_info['current_point'] or '无'}")
    click.echo(f"  - 总回滚点数: {status_info['total_points']}")


@cli.command()
@click.option("--config-file", "-c", help="配置文件路径")
@click.pass_context
def config(ctx, config_file):
    """配置管理"""
    if config_file:
        config_path = Path(config_file)
        if config_path.exists():
            with open(config_path, encoding="utf-8") as f:
                config_data = json.load(f)
            click.echo(f"📋 配置文件内容: {config_path}")
            click.echo(json.dumps(config_data, indent=2, ensure_ascii=False))
        else:
            click.echo(f"❌ 配置文件不存在: {config_path}")
    else:
        # 显示默认配置
        migration_config = MigrationConfig(project_root=str(ctx.obj["project_root"]))
        rollback_config = RollbackConfig()

        click.echo("📋 默认配置:")
        click.echo("迁移配置:")
        click.echo(json.dumps(migration_config.__dict__, indent=2, ensure_ascii=False, default=str))
        click.echo()
        click.echo("回滚配置:")
        click.echo(json.dumps(rollback_config.__dict__, indent=2, ensure_ascii=False, default=str))


@cli.command()
@click.pass_context
def cleanup(ctx):
    """清理临时文件"""
    project_root = ctx.obj["project_root"]

    click.echo("🧹 清理临时文件...")

    # 清理迁移临时文件
    config = MigrationConfig(project_root=str(project_root))
    migration_manager = MigrationManager(config)
    migration_manager.cleanup()

    # 清理回滚临时文件（通过配置自动清理）
    rollback_config = RollbackConfig(auto_cleanup=True)
    RollbackManager(str(project_root), rollback_config)

    click.echo("✅ 清理完成")


if __name__ == "__main__":
    cli()
