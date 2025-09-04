# 项目备份工具使用指南

## 概述

本项目提供了两个备份脚本，用于创建项目的ZIP压缩包备份，同时排除临时文件、缓存文件、下载的股票数据文件、模拟的新闻类和LOG类文件。

## 可用的备份脚本

### 1. `backup_project.py`（推荐使用）

这是新创建的备份脚本，提供了更完善的功能和更好的用户体验。

**主要功能：**
- 排除所有不需要备份的文件和目录
- 显示备份进度和文件统计
- 自动生成带时间戳的备份文件名
- 更友好的错误处理

**使用方法：**

```bash
# 在项目根目录下运行
python backup_project.py
```

### 2. `create_project_backup.py`（原有脚本）

这是项目中原有的备份脚本。

**使用方法：**

```bash
# 在项目根目录下运行
python create_project_backup.py
```

## 备份文件位置

备份文件会保存在项目根目录的父目录中（默认为`G:\gp\`），文件名为：

```
trad_project_backup_YYYYMMDD_HHMMSS.zip
```

其中`YYYYMMDD_HHMMSS`是备份创建的时间戳（年、月、日、时、分、秒）。

## 排除的内容

以下类型的文件和目录不会被包含在备份中：

### 临时文件和缓存
- `.benchmarks`
- `.trae`
- `_audit_out`
- `.git`
- `.pytest_cache`
- `.mypy_cache`
- `__pycache__`
- `*.pyc`, `*.pyo`, `*.pyd`等编译文件
- `*.log`, `*.bak`, `*.swp`等临时文件

### 数据文件
- `data`（股票数据）
- `docker_data`
- `trad_data/sources`（数据源）
- `trad_data/unified/raw`（原始数据）

### 模拟数据和模型
- `news/examples`（新闻示例）
- `news/ml`（机器学习相关）
- `models/news_weights`（新闻权重模型）
- `models/policy_impact`（政策影响模型）

### 测试和输出
- `reports`（报告）
- `hpo_results`（超参数优化结果）
- `fund_events`
- `execution`
- `tools`
- `pages`

### 其他
- 备份文件本身（`trad_project_backup_*.zip`）
- 第三方数据文件（如`vader_lexicon.zip`）

## 备份文件大小

备份文件的大小会根据项目内容而变化，通常在10-50MB之间。

## 注意事项

1. 请定期执行备份以防止数据丢失
2. 建议将备份文件复制到安全的位置（如外部硬盘或云存储）
3. 如需修改排除规则，请编辑脚本中的`exclude_patterns`变量

## 恢复备份

要从备份恢复项目，可以使用任何标准的ZIP解压工具打开备份文件，然后将内容提取到适当的位置。
