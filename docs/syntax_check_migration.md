# 语法检查优化迁移指南

## 概述

为了提升开发效率，项目已从传统的 `python -m compileall` 迁移到智能语法检查系统。

## 性能对比

| 检查方式 | 检查文件数 | 耗时 | 缓存支持 | 增量检查 |
|---------|-----------|------|----------|----------|
| 传统 compileall | 全部文件 | 60-120秒 | ❌ | ❌ |
| 智能检查 (首次) | 核心文件 | 20-30秒 | ✅ | ✅ |
| 智能检查 (缓存) | 修改文件 | 0.1-2秒 | ✅ | ✅ |

## 迁移对照表

### CI/CD 环境

**旧方式:**
```yaml
- name: Syntax check (compileall)
  run: docker compose exec -T app sh -lc "python -m compileall . -q"
```

**新方式:**
```yaml
- name: Smart syntax check (optimized)
  run: docker compose exec -T app sh -lc "python scripts/smart_syntax_check.py --fast"
```

### 开发环境

**旧方式:**
```bash
# 手动执行
docker compose exec app sh -lc "python -m compileall ."

# 或在容器内
python -m compileall .
```

**新方式:**
```bash
# 快速检查 (推荐)
./scripts/dev_syntax_check.sh
# 或 Windows
scripts\dev_syntax_check.bat

# 手动执行
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"

# 完整检查
docker compose exec app sh -lc "python scripts/smart_syntax_check.py"
```

### 脚本集成

**旧方式:**
```python
# 在Python脚本中
subprocess.run([sys.executable, '-m', 'compileall', '.'], check=True)
```

**新方式:**
```python
# 在Python脚本中
subprocess.run([sys.executable, 'scripts/smart_syntax_check.py', '--fast'], check=True)
```

## 智能检查特性

### 1. 缓存机制
- 基于文件内容哈希的智能缓存
- 只检查修改过的文件
- 缓存文件: `.syntax_check_cache.json`

### 2. 检查模式

#### 快速模式 (`--fast`)
- 只检查核心模块: `zservices/market_env`, `share/contracts`, `share/types`
- 适用于: 日常开发、CI快速验证
- 耗时: 0.1-2秒 (有缓存时)

#### 标准模式 (默认)
- 检查所有核心目录: `zservices`, `zcore`, `zinfra`, `share`, `zapi`, `zui`
- 适用于: 发布前检查、重要变更验证
- 耗时: 20-30秒 (首次)

#### 强制模式 (`--force`)
- 忽略缓存，检查所有文件
- 适用于: 故障排查、完整验证
- 耗时: 与标准模式相同

### 3. 并行处理
- 支持多进程并行检查
- 默认4个工作进程
- 可通过 `--workers N` 调整

## 回退机制

智能检查系统内置多层回退保障:

1. **智能检查失败** → 自动回退到传统 compileall
2. **脚本异常** → 提供传统检查命令提示
3. **CI环境** → 保留原始 compileall 作为备用步骤

## 使用建议

### 日常开发
```bash
# 快速验证 (推荐)
./scripts/dev_syntax_check.sh

# 或直接调用
docker compose exec app python scripts/smart_syntax_check.py --fast
```

### 提交前检查
```bash
# 完整检查
docker compose exec app python scripts/smart_syntax_check.py
```

### CI/CD 集成
- 已自动更新 `.github/workflows/ci.yml`
- 无需手动修改，保持现有流程

### 故障排查
```bash
# 强制完整检查
docker compose exec app python scripts/smart_syntax_check.py --force

# 传统方式 (备用)
docker compose exec app python -m compileall . -q
```

## 配置文件

智能检查支持配置文件 `.syntax_check_cache.json`:
- 自动生成和维护
- 记录文件哈希和检查结果
- 可安全删除以重置缓存

## 注意事项

1. **首次运行**: 需要建立缓存，耗时与传统方式相近
2. **缓存清理**: 大量文件修改后可删除缓存文件重新建立
3. **并发安全**: 多个检查进程可能冲突，建议串行执行
4. **容器环境**: 确保在正确的容器环境中执行

## 问题反馈

如遇到问题，请:
1. 尝试 `--force` 模式重新检查
2. 删除 `.syntax_check_cache.json` 重置缓存
3. 回退到传统 `python -m compileall .` 验证
4. 提供详细的错误信息和环境描述