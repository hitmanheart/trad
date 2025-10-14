# 安全提交使用指南

## 🎯 快速开始

### 方法 1: 使用快捷脚本（最简单）

**Windows:**
```powershell
# 完整 AI 提交流程（推荐）
.\commit.ps1

# 其他选项
.\commit.ps1 --analyze              # 只分析变更
.\commit.ps1 --check                # 只执行安全检查
.\commit.ps1 -m "feat: 新功能"      # 使用指定的提交信息
```

**Linux/Mac/WSL:**
```bash
# 赋予执行权限（首次）
chmod +x commit.sh

# 完整 AI 提交流程（推荐）
./commit.sh

# 其他选项
./commit.sh --analyze              # 只分析变更
./commit.sh --check                # 只执行安全检查
./commit.sh -m "feat: 新功能"      # 使用指定的提交信息
```

### 方法 2: 直接使用 Docker 命令

```bash
# 完整 AI 提交流程
docker compose exec app sh -lc "python scripts/ai/aicommit.py"

# 带选项
docker compose exec app sh -lc "python scripts/ai/aicommit.py --analyze"
docker compose exec app sh -lc "python scripts/ai/aicommit.py --check"
docker compose exec app sh -lc "python scripts/ai/aicommit.py -m 'feat: 新功能'"
```

---

## 🛡️ 安全检查说明

### 自动执行的检查

使用上述任何方法提交时，会自动执行以下检查：

1. ✅ **Git 配置检查**
   - core.autocrlf = false
   - core.quotepath = false
   - i18n.commitencoding = utf-8

2. ✅ **编码检查**
   - 文件是否为 UTF-8
   - 是否包含 BOM
   - 是否包含 U+FFFD 替换字符

3. ✅ **暂存区验证**
   - 检查暂存区文件列表
   - 验证文件内容完整性

4. ✅ **AI 提交信息生成**（可选）
   - 分析代码变更
   - 生成符合规范的提交信息

### 检查失败时

如果检查失败，会看到类似的输出：

```
❌ 安全检查失败:
   - tests/core/test_file.py 包含 U+FFFD 替换字符

💡 解决方法：
   1. 从 Git 恢复文件: git checkout -- tests/core/test_file.py
   2. 或手动修复编码问题
   3. 参考: invalid_syntax_fix_plan.md
```

---

## 📋 完整命令参考

### aicommit.py 参数说明

| 参数 | 说明 | 示例 |
|-----|------|------|
| 无参数 | 完整 AI 提交流程 | `./commit.sh` |
| `--analyze` | 只分析变更 | `./commit.sh --analyze` |
| `--generate` | 只生成提交信息 | `./commit.sh --generate` |
| `--check` | 只执行安全检查 | `./commit.sh --check` |
| `-m "msg"` | 指定提交信息 | `./commit.sh -m "feat: 新功能"` |
| `--force` | 跳过安全检查 | `./commit.sh --force` ⚠️ |
| `--skip-analysis` | 跳过变更分析 | `./commit.sh --skip-analysis` |
| `--skip-safety` | 跳过安全检查 | `./commit.sh --skip-safety` ⚠️ |
| `--verbose` | 详细输出 | `./commit.sh --verbose` |

---

## ⚠️ 重要说明

### ✅ 推荐方式

```bash
# 方式 1: 使用快捷脚本（最简单）
./commit.sh

# 方式 2: 使用 Docker 命令
docker compose exec app sh -lc "python scripts/ai/aicommit.py"
```

### ❌ 不推荐方式

```bash
# 不推荐：直接 git commit（跳过了所有检查）
git commit -m "feat: 新功能"  # ❌ 不安全
```

**为什么不推荐？**
- 跳过编码检查
- 跳过 U+FFFD 检测
- 可能导致损坏的文件进入仓库

### 🔄 如果必须使用传统方式

如果团队成员习惯使用 `git commit`，请安装 pre-commit hook：

```bash
# 在容器内执行
docker compose exec app sh -lc "pip install pre-commit && pre-commit install"

# 然后可以正常使用
git commit -m "feat: 新功能"  # ✅ 会自动触发 pre-commit 检查
```

---

## 🔍 故障排查

### 问题 1: Docker 未运行

```
❌ Docker 未运行，请先启动 Docker Desktop
```

**解决**：
1. 启动 Docker Desktop
2. 等待启动完成
3. 重新执行提交命令

### 问题 2: 容器未运行

```
⚠️ 容器未运行，正在启动...
```

**说明**：脚本会自动启动容器，等待几秒即可

### 问题 3: 编码检查失败

```
❌ tests/core/test_file.py 包含 U+FFFD 替换字符
```

**解决**：
1. 查看 `invalid_syntax_fix_plan.md`
2. 从 Git 恢复或手动修复文件
3. 重新 `git add` 并提交

### 问题 4: AI 提交信息生成失败

```
❌ 未能生成提交信息
```

**解决**：
```bash
# 手动指定提交信息
./commit.sh -m "feat: 你的提交信息"
```

---

## 📚 更多信息

- **编码问题根因分析**: `invalid_syntax_root_cause_analysis.md`
- **完整修复计划**: `invalid_syntax_fix_plan.md`
- **风险缓解方案**: `ENCODING_RISK_MITIGATION_PLAN.md`
- **IDE 编码检查结果**: `IDE_ENCODING_CHECK_RESULT.md`

---

## ✅ 最佳实践

1. ✅ **始终使用快捷脚本或容器命令提交**
2. ✅ **不要跳过安全检查（除非明确知道原因）**
3. ✅ **确保 IDE 配置为 UTF-8 (无BOM)**
4. ✅ **定期运行编码审计**: `python scripts/audit_repository_encoding.py`
5. ✅ **遇到编码错误时参考修复文档**

---

**记住**：使用 `./commit.sh` 或容器命令提交是最安全的方式，可以避免所有编码问题！
