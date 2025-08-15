# 更新日志

## [2025.8.12] - 项目入口重构
### 新增
- **app.py**: 新的统一项目入口，支持Web界面和CLI两种模式
  - 默认启动Web界面：`python app.py` 或 `python app.py --web`
  - CLI模式：`python app.py --cli --mode [backtest|training|auto|all]`
  - 支持完整的命令行参数解析和帮助信息

### 重构
- **main.py → quant_cli.py**: 将原始CLI工具重命名，更准确反映其职责
- **所有启动脚本**: 统一通过app.py启动，包括：
  - start_app.bat
  - start_dashboard.bat
  - new_fix_and_run.bat
  - simple_start.bat
  - start_with_encoding.bat
  - start_dashboard.ps1
  - Dockerfile

### 优化
- 采用**渐进式迁移策略**，保持向后兼容性
- dashboard.py仍可直接运行，但推荐使用app.py
- 修复check_syntax.py和temp_check.py硬编码路径问题
- 使用相对路径支持多机器切换

### 架构改进
- **职责分离**: app.py(入口) → dashboard.py(Web) / quant_cli.py(CLI)
- **统一管理**: 所有启动方式收敛到app.py
- **易于维护**: 清晰的项目结构和入口点

### 向后兼容
- 原有启动方式仍可使用
- dashboard.py可直接运行
- 所有现有功能保持不变

### 使用指南
```bash
# Web界面（推荐）
python app.py --web

# CLI回测
python app.py --cli --mode backtest

# CLI训练
python app.py --cli --mode training

# 查看帮助
python app.py --help
```