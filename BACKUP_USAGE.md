# 项目备份使用指南

## 备份功能概述

本项目提供了完整的备份解决方案，可以创建项目全量备份，自动排除不需要备份的临时文件、缓存文件、下载数据等。

## 快速开始

### 1. 创建备份

```bash
# 在项目根目录运行
python create_backup.py
```

脚本会自动：
- 扫描项目所有文件
- 排除不需要备份的文件类型
- 创建ZIP压缩包
- 保存在 `backups/` 目录

### 2. 验证备份

```bash
# 验证最新备份
python verify_backup.py

# 验证指定备份文件
python verify_backup.py backups/project_backup_YYYYMMDD_HHMMSS.zip
```

## 排除规则

### 排除的目录
- `__pycache__` - Python缓存目录
- `.git` - Git版本控制目录
- `.pytest_cache` - pytest缓存
- `.benchmarks` - 基准测试缓存
- `.mypy_cache` - mypy类型检查缓存
- `docker_data` - Docker数据目录
- `data` - 下载的股票数据
- `trad_data` - 交易数据
- `news` - 新闻数据
- `logs` - 日志文件
- `tmp`/`temp` - 临时目录
- `.venv`/`venv`/`env` - Python虚拟环境
- `node_modules` - Node.js依赖
- `.trae` - IDE配置

### 排除的文件类型
- `*.pyc`, `*.pyo` - Python字节码
- `*.tmp`, `*.log` - 临时和日志文件
- `*.csv`, `*.json` - 数据文件
- `*.sqlite`, `*.db` - 数据库文件
- `.env*` - 环境配置文件
- `*.bak`, `*.swp`, `*~` - 临时编辑文件
- `.coverage`, `htmlcov` - 测试覆盖率报告

## 备份文件结构

```
backups/
├── project_backup_20250903_003020.zip  # 备份文件
└── ...  # 其他历史备份
```

## 恢复备份

### 方法1：手动解压
```bash
unzip backups/project_backup_YYYYMMDD_HHMMSS.zip -d /path/to/restore/
```

### 方法2：使用Python
```python
import zipfile

with zipfile.ZipFile('backups/project_backup_YYYYMMDD_HHMMSS.zip', 'r') as zipf:
    zipf.extractall('/path/to/restore/')
```

## 自动化备份

可以设置定时任务自动创建备份：

### Linux/Mac (crontab)
```bash
# 每天凌晨2点创建备份
0 2 * * * cd /path/to/project && python create_backup.py
```

### Windows (任务计划程序)
创建一个任务，每天运行：
```batch
cd /d G:\gp\trad
python create_backup.py
```

## 备份策略建议

1. **定期备份**：建议每周创建一次完整备份
2. **版本保留**：保留最近4-6周的备份
3. **异地存储**：重要备份建议存储到云端或外部存储
4. **备份验证**：每次备份后运行验证脚本

## 故障排除

### 备份文件过大
- 检查是否意外包含了大数据文件
- 查看 `verify_backup.py` 的报告确认包含的文件
- 调整 `create_backup.py` 中的排除规则

### 备份失败
- 检查磁盘空间是否充足
- 确认有足够的文件权限
- 查看控制台输出的错误信息

### 恢复后项目无法运行
- 确认Python环境配置正确
- 检查依赖包是否安装：`pip install -r requirements.txt`
- 确认Docker服务正常运行

## 自定义排除规则

编辑 `create_backup.py` 中的 `exclude_patterns` 变量：

```python
self.exclude_patterns = {
    'dirs': {..., 'your_custom_dir'},
    'files': {..., '*.your_extension'}
}
```

## 技术细节

- 使用Python标准库 `zipfile` 创建ZIP压缩包
- 采用 `ZIP_DEFLATED` 压缩算法，压缩率约60-70%
- 支持Unicode文件名
- 保留文件权限和时间戳
- 最大支持4GB ZIP文件（ZIP64扩展）
