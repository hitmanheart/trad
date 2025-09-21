# Git提交策略指南

## 概述

本文档定义了项目的Git提交策略，确保版本控制系统中只包含必要的项目文件，排除临时文件、缓存文件、敏感数据和大型数据文件。

本策略与[BACKUP_USAGE.md](file:///G:/gp/trad/BACKUP_USAGE.md)中的备份策略保持一致，确保Git仓库和备份内容的一致性。

## 文件包含原则

### 应该包含的文件
1. **源代码文件**
   - Python源文件 (.py)
   - 配置文件 (.yaml, .yml, .toml, .ini, .conf, .sql)
   - 脚本文件 (.sh, .bat)
   - 文档文件 (.md, .txt)
   - Web资源文件 (.html, .css, .js)

2. **项目配置文件**
   - 依赖声明 (requirements.txt)
   - 项目配置 (pyproject.toml, setup.py)
   - Docker配置 (Dockerfile)
   - 环境示例 (.env.example)

3. **重要文档**
   - README.md
   - LICENSE
   - CHANGELOG.md
   - CONTRIBUTING.md
   - 设计文档和使用指南

### 应该排除的文件
1. **编译和缓存文件**
   - Python字节码 ([.pyc](file://g:\gp\trad\__pycache__\app.cpython-311.pyc), .pyo, .pyd)
   - 缓存目录 ([__pycache__](file:///G:/gp/trad/__pycache__/__init__.py), .pytest_cache, .mypy_cache等)

2. **临时和日志文件**
   - 日志文件 (*.log)
   - 临时文件 (*.tmp, *.bak, *.swp等)
   - PID文件 (*.pid)

3. **环境和敏感数据**
   - 虚拟环境 (venv, .venv, env)
   - 环境配置 (.env, .env.local等)
   - 私钥和证书文件

4. **数据文件**
   - 数据库文件 (*.sqlite, *.db)
   - 数据文件 (*.csv, *.json, *.dat等)
   - 大型二进制文件 (*.pkl, *.npy, *.h5等)

5. **开发工具文件**
   - IDE配置 (.vscode, .idea)
   - 系统文件 (.DS_Store, Thumbs.db)

## 目录包含原则

### 应该包含的目录
- `config/` - 配置文件目录
- `docs/` - 文档目录
- `scripts/` - 脚本目录
- `examples/` - 示例代码目录
- `templates/` - 模板文件目录
- `trad_data/unified/` - 统一数据格式定义
- `trad_data/metadata/` - 元数据定义
- `news/config/` - 新闻配置目录

### 应该排除的目录
- `data/` - 下载的数据
- `trad_data/` - 交易数据（除特定子目录外）
- `news/` - 新闻数据（除特定子目录外）
- `logs/` - 日志文件
- `tmp/`, `temp/` - 临时目录
- `backups/` - 备份文件
- `docker_data/` - Docker数据

### 特殊处理的子目录
即使在包含目录中，以下子目录也应该排除：
- `trad_data/unified/raw/` - 原始数据
- `trad_data/unified/processed/` - 处理后的数据
- `trad_data/unified/archive/` - 归档数据

## JSON文件处理策略

与备份策略一致，JSON文件默认不包含在Git中，仅通过白名单机制包含关键配置文件：

### 包含的JSON文件（白名单）
- `*config*.json` - 配置文件
- `*mapping*.json` - 映射文件
- `*definition*.json` - 定义文件
- `*schema*.json` - 模式文件
- `*template*.json` - 模板文件
- 特定命名的配置文件（如field_mapping.json、project_config.json等）

## 最佳实践

### 提交前检查
1. 确认没有敏感信息被提交
2. 检查是否有大型文件被意外包含
3. 验证.gitignore规则是否正确应用

### 分支管理
1. 主分支（main/master）保持稳定
2. 功能开发使用特性分支
3. 定期同步主分支更改

### 提交信息规范
1. 使用清晰、简洁的提交信息
2. 遵循约定式提交格式
3. 关联相关的问题或任务

## 与备份策略的一致性

Git提交策略与备份策略保持高度一致：

1. **相同的排除原则**：都排除临时文件、缓存文件、数据文件
2. **相同的包含原则**：都包含源代码、配置文件、文档
3. **相同的目录策略**：对特定目录的包含/排除规则一致
4. **相同的JSON处理**：都采用白名单机制处理JSON配置文件

这种一致性确保了：
- Git仓库只包含必要的项目文件
- 备份包含所有需要恢复项目的文件
- 两者都不会包含敏感或不必要的数据
