# 迁移工具使用指南

本工具用于自动化处理代码库的渐进式迁移，支持接口重构、方法调用转换和兼容性检查。

## 功能特性

### 🔍 代码分析
- 自动扫描代码库，识别需要迁移的文件
- 检测接口使用情况和依赖关系
- 评估迁移复杂度和潜在问题

### 🔄 自动迁移
- 自动更新导入语句
- 转换方法调用语法
- 保持向后兼容性
- 支持批量处理

### ✅ 兼容性检查
- 验证接口签名一致性
- 检查方法行为契约
- 性能回归检测
- 自动修复常见问题

### 📦 回滚管理
- 创建多种类型备份
- 支持多种回滚策略
- 自动验证备份完整性
- 优雅回滚机制

## 安装和配置

### 依赖要求

```bash
pip install click pathlib ast typing dataclasses enum logging
```

### 项目结构

```
tools/migration/
├── __init__.py              # 模块初始化
├── cli.py                   # 命令行接口
├── migration_manager.py     # 迁移管理器
├── rollback_manager.py      # 回滚管理器
├── code_analyzer.py         # 代码分析器
├── import_updater.py        # 导入更新器
├── method_call_converter.py # 方法调用转换器
├── compatibility_checker.py # 兼容性检查器
└── README.md               # 使用文档
```

## 使用方法

### 命令行接口

#### 基本用法

```bash
# 查看帮助
python -m tools.migration.cli --help

# 指定项目根目录
python -m tools.migration.cli -p /path/to/project --verbose
```

#### 迁移操作

```bash
# 开始完整迁移
python -m tools.migration.cli migrate start

# 试运行模式（不实际修改文件）
python -m tools.migration.cli migrate start --dry-run

# 指定目标目录和排除模式
python -m tools.migration.cli migrate start \
    --target-dirs src \
    --target-dirs tests \
    --exclude "*.pyc" \
    --exclude "__pycache__"

# 自定义配置
python -m tools.migration.cli migrate start \
    --batch-size 20 \
    --auto-fix \
    --no-backup \
    --no-rollback

# 查看迁移状态
python -m tools.migration.cli migrate status

# 生成迁移报告
python -m tools.migration.cli migrate report --output migration_report.md
```

#### 代码分析

```bash
# 分析代码库
python -m tools.migration.cli analyze code

# 排除特定模式
python -m tools.migration.cli analyze code \
    --exclude "test_*" \
    --exclude "migrations/*"

# 保存分析结果
python -m tools.migration.cli analyze code --output analysis_result.json

# 兼容性检查
python -m tools.migration.cli analyze compatibility

# 包含性能检查
python -m tools.migration.cli analyze compatibility \
    --check-performance \
    --output compatibility_report.json
```

#### 回滚管理

```bash
# 创建回滚点
python -m tools.migration.cli rollback create-point "迁移前备份"

# 创建不同类型的备份
python -m tools.migration.cli rollback create-point "增量备份" --backup-type incremental

# 列出所有回滚点
python -m tools.migration.cli rollback list-points

# 回滚到指定点
python -m tools.migration.cli rollback restore rollback_20231201_143022

# 试运行回滚
python -m tools.migration.cli rollback restore rollback_20231201_143022 --dry-run

# 查看回滚状态
python -m tools.migration.cli rollback status
```

#### 配置和清理

```bash
# 查看默认配置
python -m tools.migration.cli config

# 使用配置文件
python -m tools.migration.cli config --config-file migration_config.json

# 清理临时文件
python -m tools.migration.cli cleanup
```

### 编程接口

#### 迁移管理器

```python
from tools.migration.migration_manager import MigrationManager, MigrationConfig

# 创建配置
config = MigrationConfig(
    project_root="/path/to/project",
    target_directories=["src", "tests"],
    exclude_patterns=["*.pyc", "__pycache__"],
    dry_run=False,
    create_backup=True,
    auto_fix_issues=True,
    rollback_on_failure=True,
    batch_size=10
)

# 创建管理器
manager = MigrationManager(config)

# 开始迁移
result = manager.start_migration()

if result.success:
    print("迁移成功!")
    print(f"处理文件: {result.progress.successful_files}")
else:
    print("迁移失败!")
    print(f"错误: {result.progress.error_message}")

# 生成报告
report = manager.generate_migration_report()
print(report)
```

#### 回滚管理器

```python
from tools.migration.rollback_manager import RollbackManager, RollbackConfig, BackupType

# 创建配置
config = RollbackConfig(
    strategy=RollbackStrategy.GRACEFUL,
    max_backup_count=10,
    backup_retention_days=30,
    auto_cleanup=True,
    verify_backup=True
)

# 创建管理器
manager = RollbackManager("/path/to/project", config)

# 创建回滚点
point_id = manager.create_rollback_point(
    "迁移前备份",
    BackupType.FULL
)

# 回滚
result = manager.rollback_to_point(point_id)

if result.success:
    print("回滚成功!")
else:
    print(f"回滚失败: {result.error_message}")
```

#### 代码分析器

```python
from tools.migration.code_analyzer import CodeAnalyzer

# 创建分析器
analyzer = CodeAnalyzer("/path/to/project")

# 分析代码库
result = analyzer.analyze_codebase(
    exclude_patterns=["test_*", "migrations/*"]
)

print(f"需要迁移的文件: {len(result.files_to_migrate)}")
print(f"复杂度分数: {result.complexity_score}")
print(f"潜在问题: {len(result.potential_issues)}")

# 分析单个文件
file_result = analyzer.analyze_file("/path/to/file.py")
print(f"导入语句: {len(file_result.imports)}")
print(f"方法调用: {len(file_result.method_calls)}")
```

#### 兼容性检查器

```python
from tools.migration.compatibility_checker import CompatibilityChecker

# 创建检查器
checker = CompatibilityChecker("/path/to/project")

# 检查兼容性
report = checker.check_compatibility(check_performance=True)

print(f"检查项: {report.total_checks}")
print(f"通过: {report.passed_checks}")
print(f"成功率: {report.passed_checks/report.total_checks*100:.1f}%")

# 显示问题
for issue in report.issues:
    print(f"{issue.severity}: {issue.description}")
```

## 配置文件

### 迁移配置 (migration_config.json)

```json
{
  "project_root": "/path/to/project",
  "target_directories": ["src", "tests"],
  "exclude_patterns": ["*.pyc", "__pycache__", "migrations/*"],
  "dry_run": false,
  "create_backup": true,
  "check_performance": false,
  "auto_fix_issues": true,
  "rollback_on_failure": true,
  "max_retries": 3,
  "batch_size": 10
}
```

### 回滚配置 (rollback_config.json)

```json
{
  "strategy": "graceful",
  "max_backup_count": 10,
  "backup_retention_days": 30,
  "auto_cleanup": true,
  "verify_backup": true,
  "parallel_restore": false,
  "restore_timeout": 300,
  "enable_monitoring": true,
  "alert_on_failure": true,
  "dry_run_first": true
}
```

## 迁移流程

### 1. 准备阶段

```bash
# 分析代码库
python -m tools.migration.cli analyze code --output analysis.json

# 检查兼容性
python -m tools.migration.cli analyze compatibility --output compatibility.json

# 创建回滚点
python -m tools.migration.cli rollback create-point "迁移前完整备份"
```

### 2. 试运行

```bash
# 试运行迁移
python -m tools.migration.cli migrate start --dry-run --verbose
```

### 3. 正式迁移

```bash
# 开始迁移
python -m tools.migration.cli migrate start --auto-fix

# 监控状态
python -m tools.migration.cli migrate status
```

### 4. 验证和报告

```bash
# 生成报告
python -m tools.migration.cli migrate report --output final_report.md

# 运行测试验证
pytest tests/migration/
```

### 5. 清理

```bash
# 清理临时文件
python -m tools.migration.cli cleanup
```

## 故障排除

### 常见问题

#### 1. 语法错误

```bash
# 检查Python语法
python -m compileall .

# 修复导入错误
python -m tools.migration.cli analyze compatibility --auto-fix
```

#### 2. 迁移失败

```bash
# 查看详细错误
python -m tools.migration.cli migrate status --verbose

# 回滚到安全点
python -m tools.migration.cli rollback restore <point_id>
```

#### 3. 性能问题

```bash
# 减少批处理大小
python -m tools.migration.cli migrate start --batch-size 5

# 排除大文件
python -m tools.migration.cli migrate start --exclude "large_files/*"
```

### 日志和调试

```bash
# 启用详细日志
python -m tools.migration.cli --verbose migrate start

# 查看迁移状态文件
cat .migration_state.json

# 检查备份完整性
python -m tools.migration.cli rollback list-points
```

## 最佳实践

### 1. 迁移前准备
- 创建完整备份
- 运行完整测试套件
- 分析代码复杂度
- 制定回滚计划

### 2. 迁移过程
- 使用试运行模式验证
- 分批处理大型项目
- 监控迁移进度
- 及时处理错误

### 3. 迁移后验证
- 运行所有测试
- 检查性能指标
- 验证功能完整性
- 生成迁移报告

### 4. 维护和清理
- 定期清理旧备份
- 更新文档
- 监控系统健康
- 收集反馈改进

## 扩展和定制

### 添加新的转换规则

```python
# 在 method_call_converter.py 中添加
CONVERSION_RULES = {
    'INewInterface': {
        'old_method': 'new_method',
        'deprecated_func': 'modern_func'
    }
}
```

### 自定义兼容性检查

```python
# 在 compatibility_checker.py 中添加
def check_custom_compatibility(self, file_path: str) -> List[CompatibilityIssue]:
    # 自定义检查逻辑
    pass
```

### 集成CI/CD

```yaml
# .github/workflows/migration.yml
name: Migration Check
on: [push, pull_request]
jobs:
  migration-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Setup Python
        uses: actions/setup-python@v2
        with:
          python-version: '3.9'
      - name: Install dependencies
        run: pip install -r requirements.txt
      - name: Run migration analysis
        run: python -m tools.migration.cli analyze code
      - name: Check compatibility
        run: python -m tools.migration.cli analyze compatibility
```

## 支持和贡献

如有问题或建议，请：
1. 查看日志文件排查问题
2. 运行诊断命令获取详细信息
3. 提交Issue或Pull Request
4. 参考测试用例了解预期行为

---

**注意**: 在生产环境使用前，请务必在测试环境充分验证迁移工具的行为。
