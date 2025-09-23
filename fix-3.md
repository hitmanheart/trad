# 股票符号格式统一工作文档 (fix-3.md)

## 项目概述

**目标**: 将系统中所有股票符号字段统一为 `symbol` 格式，消除 `ts_code`、`stock_code`、`code` 等不一致命名
**策略**: 渐进式5阶段统一，不保留兼容层，直接切换
**时间窗口**: 系统未上线，有充足改造时间
**数据处理**: 删除旧格式相关下载数据，重新下载

## 调研结果汇总

### 影响面统计
- **总文件数**: 82个文件需要修改
- **核心文件**: 28个P0优先级文件
- **格式分布**: 
  - `symbol`: ~70% (主流格式)
  - `ts_code`: ~15% (主要在Tushare数据源)
  - `stock_code`: ~10% (主要在UI层)
  - `code`: ~5% (零散使用)

### 关键调用链
1. **数据源层**: TushareLoader(`ts_code`) → BaostockLoader → 格式转换
2. **数据管理层**: UnifiedDataManager → DataOperationService → 业务服务
3. **UI层**: data_management_page.py → backtest_training_page.py → 用户交互
4. **存储层**: 数据文件、缓存、数据库记录

### 高风险破坏性变更点
- `trad_data/loader/tushare_loader.py` (数据源接口)
- `core/data/unified_data_manager.py` (数据管理核心)
- `ui/pages/data_management_page.py` (UI输入输出)
- `core/interfaces/data_operation_service.py` (服务接口)

## 统一标准定义

### 字段命名标准
```python
# 统一使用 symbol 字段
symbol: str  # 股票代码，格式如 "000001.SZ", "600000.SH"

# 禁用字段 (需要全部替换)
ts_code: str     # Tushare格式 → 替换为 symbol
stock_code: str  # 旧命名 → 替换为 symbol  
code: str        # 模糊命名 → 替换为 symbol
```

### 格式转换规则
```python
# Tushare ts_code → symbol 转换
def ts_code_to_symbol(ts_code: str) -> str:
    """将Tushare格式转换为标准symbol格式"""
    # 示例: "000001.SZ" → "000001.SZ" (已是标准格式)
    # 示例: "600000.SH" → "600000.SH" (已是标准格式)
    return ts_code

# 反向转换 (数据源调用时)
def symbol_to_ts_code(symbol: str) -> str:
    """将标准symbol转换为Tushare格式"""
    return symbol  # 格式一致，直接返回
```

## 5阶段实施计划

### 阶段1: 数据源层统一 (P0 - 高风险)
**目标**: 统一数据源接口，确保输出格式一致

**修改文件**:
- `trad_data/loader/tushare_loader.py`
- `trad_data/loader/baostock_loader.py` 
- `trad_data/sources/base_data_source.py`

**工作内容**:
1. 修改TushareLoader接口，内部使用ts_code，对外统一返回symbol
2. 修改BaostockLoader接口，确保输出symbol格式
3. 更新基础数据源抽象类，统一symbol字段定义
4. 添加格式转换工具函数

**验证标准**:
- [ ] 所有数据源load方法返回DataFrame包含symbol列
- [ ] 不再有ts_code、stock_code列对外暴露
- [ ] 单元测试覆盖格式转换逻辑
- [ ] 集成测试验证数据源输出一致性

**测试命令**:
```bash
docker compose exec app sh -lc "pytest tests/trad_data/test_loaders.py -v"
docker compose exec app sh -lc "pytest tests/integration/test_data_sources.py -v"
```

### 阶段2: 数据加载器层统一 (P0 - 高风险)
**目标**: 统一数据管理和操作服务接口

**修改文件**:
- `core/data/unified_data_manager.py`
- `core/interfaces/data_operation_service.py`
- `core/services/data_download_service.py`
- `infra/adapters/data_adapter.py`

**工作内容**:
1. 修改UnifiedDataManager所有方法参数从stock_code改为symbol
2. 更新IDataOperationService接口定义，统一使用symbol
3. 修改数据下载服务，确保symbol参数传递
4. 更新数据适配器，处理symbol格式

**验证标准**:
- [ ] 所有公共方法参数使用symbol而非其他命名
- [ ] 接口契约测试通过，确保调用方兼容
- [ ] 数据流转测试，验证symbol正确传递
- [ ] Mock测试覆盖异常分支

**测试命令**:
```bash
docker compose exec app sh -lc "pytest tests/core/data/ -v"
docker compose exec app sh -lc "pytest tests/contracts/test_data_interfaces.py -v"
```

### 阶段3: 业务服务层统一 (P1 - 中风险)
**目标**: 统一训练、回测、策略相关服务

**修改文件**:
- `strategies/ai_traders/unified_training_coordinator.py`
- `backtest/engine/backtest_engine.py`
- `core/strategies/strategy_manager.py`
- `core/execution/signal_generator.py`

**工作内容**:
1. 修改训练协调器，使用symbol参数
2. 更新回测引擎，确保symbol格式一致
3. 修改策略管理器，统一股票标识
4. 更新信号生成器，使用symbol字段

**验证标准**:
- [ ] 训练流程使用symbol参数，无ts_code残留
- [ ] 回测引擎正确处理symbol格式股票
- [ ] 策略执行链路symbol传递无误
- [ ] E2E测试覆盖完整业务流程

**测试命令**:
```bash
docker compose exec app sh -lc "pytest tests/strategies/ -v"
docker compose exec app sh -lc "pytest tests/backtest/ -v"
docker compose exec app sh -lc "pytest tests/e2e/test_training_pipeline.py -v"
```

### 阶段4: UI层统一 (P1 - 中风险)
**目标**: 统一用户界面股票输入和显示

**修改文件**:
- `ui/pages/data_management_page.py`
- `ui/pages/backtest_training_page.py`
- `ui/pages/data_status_display.py`
- `ui/components/stock_selector.py`

**工作内容**:
1. 修改数据管理页面，输入框使用symbol
2. 更新回测训练页面，股票选择使用symbol
3. 修改数据状态显示，展示symbol格式
4. 更新股票选择组件，统一symbol处理

**验证标准**:
- [ ] 所有用户输入框接受symbol格式
- [ ] 页面显示统一使用symbol
- [ ] 用户交互流程symbol传递正确
- [ ] UI测试覆盖股票选择和显示

**测试命令**:
```bash
docker compose exec app sh -lc "pytest tests/ui/ -v"
docker compose exec app sh -lc "streamlit run app.py" # 手动验证UI
```

### 阶段5: 测试用例统一和数据清理 (P2 - 低风险)
**目标**: 清理测试用例和旧数据

**修改文件**:
- `tests/` 目录下所有测试文件
- `data/` 目录下旧格式数据文件
- `data_cache/` 缓存文件

**工作内容**:
1. 更新所有测试用例，使用symbol格式
2. 清理包含ts_code、stock_code的测试数据
3. 删除旧格式下载数据文件
4. 更新测试fixtures，统一symbol格式

**验证标准**:
- [ ] 所有测试用例通过，无格式不一致错误
- [ ] 测试数据统一使用symbol格式
- [ ] 旧格式数据文件已清理
- [ ] CI/CD流程正常运行

**测试命令**:
```bash
docker compose exec app sh -lc "pytest -v --cov=. --cov-report=html"
docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"
docker compose exec app sh -lc "mypy --strict ."
```

## 质量闸门标准

### 每阶段必须通过的检查
1. **语法检查**: `ruff check --select E,F,B,I,UP` 0错误
2. **类型检查**: `mypy --strict` 0错误  
3. **单元测试**: `pytest` 全部通过，覆盖率≥85%
4. **契约测试**: 接口兼容性验证通过
5. **集成测试**: 跨模块调用正常
6. **E2E测试**: 端到端流程验证

### 变异测试要求
- **击杀率**: ≥60%
- **核心路径**: 分支覆盖≥70%
- **异常处理**: 包含异常分支测试

### 提交检查清单
- [ ] 是否触及契约/字段变更？
- [ ] 新增测试覆盖哪些场景？
- [ ] 是否影响其他链路？
- [ ] 审计字段是否正确记录？

## 风险控制措施

### 数据安全
- 项目已备份，无需回滚机制
- 旧格式数据将被删除，重新下载
- 关键配置文件版本控制

### 服务连续性
- 系统未上线，可接受短暂中断
- 分阶段验证，降低整体风险
- 每阶段完成后进行完整测试

### 循环依赖检测
```bash
docker compose exec app sh -lc "import-linter --config .import-linter.toml"
```

## 契约定义更新

### 数据接口契约 (/contracts/data_interfaces.py)
```python
from typing import List, Optional
from pydantic import BaseModel

class StockDataRequest(BaseModel):
    symbol: str  # 统一使用symbol字段
    start_date: Optional[str] = None
    end_date: Optional[str] = None

class StockDataResponse(BaseModel):
    symbol: str  # 统一返回symbol字段
    data: List[dict]
    count: int
```

### I/O对齐矩阵
| 模块 | 输入字段 | 输出字段 | 类型 | 约束 |
|------|----------|----------|------|------|
| TushareLoader | symbol | symbol | str | 必填，格式验证 |
| UnifiedDataManager | symbol | symbol | str | 必填，存在性验证 |
| UI Pages | symbol | symbol | str | 必填，用户输入验证 |

## 执行检查点

### 开始前检查
- [ ] Docker环境正常运行
- [ ] 项目备份已完成
- [ ] CI/CD流程配置正确
- [ ] 测试环境数据准备就绪

### 每阶段完成检查
- [ ] 代码语法检查通过
- [ ] 单元测试全部通过
- [ ] 集成测试验证通过
- [ ] 手动功能验证通过
- [ ] 性能指标无退化

### 最终验收检查
- [ ] 全系统symbol格式统一
- [ ] 所有测试用例通过
- [ ] CI/CD流程绿色
- [ ] 用户界面功能正常
- [ ] 数据流转端到端验证

## 注意事项

1. **严格按阶段执行**: 每阶段完成并验证后才能进入下一阶段
2. **避免脚本批量修改**: 遵循分批修复策略，手工修改核心逻辑
3. **保持接口一致性**: 确保调用方和实现方同步更新
4. **测试先行**: 每个修改都要有对应的测试用例
5. **文档同步更新**: README和相关文档及时更新

## 完成标志

当以下条件全部满足时，股票符号格式统一工作完成：
- [ ] 系统中不再存在ts_code、stock_code、code字段
- [ ] 所有模块统一使用symbol字段
- [ ] 全部测试用例通过
- [ ] CI/CD流程正常
- [ ] 用户功能验证通过
- [ ] README文档已更新symbol标准说明

---
**创建时间**: 2024-01-XX  
**最后更新**: 2024-01-XX  
**负责人**: 开发团队  
**状态**: 待执行