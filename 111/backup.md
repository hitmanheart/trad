#备份格式
ZIP文件

# 项目备份排除清单

## 📋 无需备份的目录和文件类型

### 🗂️ 数据类（可重新下载/生成）
```
trad_data/unified/          # 统一下载的股票数据
trad_data/cache/            # 数据缓存
trad_data/mock_data.csv     # 模拟数据
docker_data/data/           # Docker容器数据卷
```

### 📊 测试结果和输出
```
*.test_result.txt           # 测试结果文件
*.test_output.txt           # 测试输出文件
*.debug_output.txt          # 调试输出文件
backtest/output/            # 回测输出结果
backtest/result/            # 回测结果
reports/data_quality/        # 数据质量报告
hpo_results/                # 超参数优化结果
```

### 🔄 自动备份和临时文件
```
backups/auto/               # 自动备份目录
*.bak                       # 备份文件
*.bracket_bak               # 括号修复备份
*.missing_indent_bak        # 缩进修复备份
*.unexpected_indent_bak     # 缩进异常备份
```

### 🗃️ 缓存和临时数据
```
.pytest_cache/              # pytest缓存
.mypy_cache/               # mypy类型检查缓存
.ruff_cache/               # ruff代码检查缓存
__pycache__/               # Python字节码缓存
cache/                     # 通用缓存目录
logs/                      # 应用日志目录
*.log                      # 所有日志文件
debug_*.log                # 调试日志
test_*.log                 # 测试日志
```

### 🐍 Python编译文件
```
*.pyc                      # Python字节码文件
*.pyo                      # 优化字节码文件
*.pyd                      # Python扩展模块
*$py.class                 # Python类文件
```

### 📁 构建和分发产物
```
build/                     # 构建输出目录
dist/                      # 分发包目录
*.egg-info/                # Python包信息
.eggs/                     # eggs目录
```

### 🔧 开发环境
```
venv/                      # 虚拟环境目录
env/                       # 虚拟环境目录
ENV/                       # 虚拟环境目录
.env                       # 环境变量文件
.env.local                 # 本地环境变量
.vscode/                   # VSCode配置
.idea/                    # PyCharm配置
```

### 📊 大型报告和图表
```
test_plot.png              # 测试图表
大型文件代码分析报告.md    # 大型分析报告
web_interface_evaluation_report.md  # Web界面评估报告
```

### 🎯 特定临时文件模式
```
debug_*.py                 # 调试脚本
temp_*.py                  # 临时脚本
quick_*.py                 # 快速测试脚本
final_*.py                 # 最终验证脚本
step_*.py                  # 步骤脚本
verify_*.py                # 验证脚本
diagnose_*.py              # 诊断脚本
check_*.txt                # 检查文件
```

### 📦 压缩包和大型文件
```
*.zip                      # 压缩包
*.tar.gz                   # 压缩包
*.tar.xz                   # 压缩包
*.7z                       # 7z压缩包
*.rar                      # RAR压缩包
get-pip.py                 # pip安装文件
```

## 📋 备份策略建议

### ✅ 必须备份的内容
- 所有Python源代码文件 (`*.py`)
- 配置文件 (`*.json`, `*.yml`, `*.yaml`)
- 策略配置 (`config/`, `strategies/`)
- 核心框架代码
- Docker配置 (`Dockerfile`, `docker-compose.yml`)
- 依赖文件 (`requirements.txt`, `requirements-dev.txt`)
- 项目文档 (`README.md`, `*.md`)

### 🚫 明确排除的内容
使用.gitignore中的规则，再加上项目特定的数据目录

## 🛠️ 实用备份命令

### Windows (PowerShell)
```powershell
# 创建排除列表
$excludeList = @(
    "trad_data\unified",
    "backups\auto",
    "logs",
    "cache",
    "__pycache__",
    "*.log",
    "*.bak",
    "*.tmp",
    "build",
    "dist",
    "venv"
)

# 使用robocopy备份
robocopy g:\gp\trad g:\backup\trad /XD $excludeList /XF "*.pyc" "*.pyo" "*.log" /E
```

### Linux/Mac
```bash
# 创建备份脚本
cat > backup_exclude.txt << EOF
trad_data/unified/
backups/auto/
logs/
cache/
__pycache__/
*.pyc
*.pyo
*.log
*.bak
*.tmp
build/
dist/
venv/
EOF

# 使用rsync备份
rsync -av --exclude-from=backup_exclude.txt g:/gp/trad/ /backup/trad/
```

### 📊 备份大小估算
- **完整备份**：~5-10GB (包含所有数据)
- **代码+配置备份**：~50-100MB (排除数据后)
- **节省空间**：约98%的存储空间
