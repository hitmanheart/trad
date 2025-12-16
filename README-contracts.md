# Contracts 目录架构说明

**版本**: 1.0
**更新日期**: 2025-10-18
**适用范围**: 整个 trad 项目

---

## 📋 目录

1. [概述](#概述)
2. [目录结构](#目录结构)
3. [各层级 Contracts 详解](#各层级-contracts-详解)
4. [使用规范](#使用规范)
5. [命名约定](#命名约定)
6. [快速索引](#快速索引)

---

## 概述

本项目采用**分层 Contracts 架构**，将不同作用域和职责的契约/接口定义分散在不同目录中。

### 设计原则

- ✅ **单一职责原则**: 每个 contracts 目录有明确的职责
- ✅ **接口隔离原则**: 全局契约与局部契约分离
- ✅ **依赖倒置原则**: 依赖抽象而非具体实现
- ✅ **高内聚低耦合**: 相关接口聚合，模块间松耦合

### 为什么不统一管理？

与 `share/types/` 不同，contracts 有**不同的作用域**：
- **全局契约**: 跨模块共享的业务接口 → `share/contracts/`
- **局部契约**: 模块内部接口 → `{module}/contracts/`
- **类型契约**: 数据类型规范 → `share/types/contracts/`

**统一管理会违反接口隔离原则，增加不必要的耦合。**

---

## 目录结构

```
trad/
├── share/
│   ├── contracts/              # 🌐 全局业务契约层
│   │   ├── evaluation_contracts.py
│   │   ├── market_env_contracts.py
│   │   └── ...                 # 22个业务契约文件
│   │
│   └── types/
│       └── contracts/          # 📦 类型契约层
│           ├── data_contracts.py
│           └── field_contracts.py
│
├── zinfra/
│   └── web_performance/
│       └── contracts/          # 🔧 基础设施契约层（局部）
│           ├── i_cache_manager.py
│           ├── i_optimizer.py
│           └── ...             # 6个性能接口文件
│
└── tests/
    ├── contracts/              # 🧪 契约测试层
    │   └── test_*_contract.py  # 44个测试文件
    │
    └── migration/
        └── contracts/          # 🔄 迁移测试层
            └── test_*_migration_contract.py
```

---

## 各层级 Contracts 详解

### 🌐 全局业务契约层 (`share/contracts/`)

**定位**: 跨模块共享的业务领域接口定义

**适用场景**:
- ✅ 业务领域的抽象接口（评估器、训练器、分析器等）
- ✅ 多个模块需要依赖的公共契约
- ✅ 定义系统核心业务能力

**文件数量**: 22个

**主要契约**:
```python
# 评估相关
evaluation_contracts.py          # 评估器接口
rl_evaluation_contracts.py       # 强化学习评估接口

# 数据管理
data_management_components_contract.py  # 数据管理组件
data_operation_service_contract.py      # 数据操作服务

# 市场环境
market_env_contracts.py          # 市场环境接口

# 训练相关
training_contracts.py            # 训练器接口
training_orchestrator_schema.py  # 训练编排Schema

# 分析器
opponent_analyzer_contract.py   # 对手分析器
fund_behavior_analysis_contract.py  # 资金行为分析

# UI组件
ui_components.py                 # UI组件契约
progress_renderer_contract.py   # 进度渲染器
```

**导入示例**:
```python
from share.contracts.evaluation_contracts import IEvaluator
from share.contracts.market_env_contracts import IMarketEnvironment
from share.contracts.training_contracts import ITrainer
```

**何时添加新契约**:
- ✅ 定义新的业务领域接口时
- ✅ 多个模块需要实现同一抽象时
- ❌ 仅供单个模块内部使用的接口（应放在模块内部）

---

### 📦 类型契约层 (`share/types/contracts/`)

**定位**: 数据类型的契约和字段规范

**适用场景**:
- ✅ 数据模型的约束定义
- ✅ 字段级别的契约（必填、格式、范围等）
- ✅ 运行时类型验证

**文件数量**: 3个

**主要契约**:
```python
data_contracts.py    # 数据契约定义
field_contracts.py   # 字段契约定义
```

**导入示例**:
```python
from share.types.contracts.data_contracts import DataContract
from share.types.contracts.field_contracts import FieldContract
```

**与 `share/contracts/` 的区别**:
- `share/contracts/`: 业务行为的抽象接口（方法签名）
- `share/types/contracts/`: 数据结构的约束规范（字段规则）

---

### 🔧 基础设施契约层 (`{module}/contracts/`)

**定位**: 模块内部的接口定义（不对外暴露）

**示例**: `zinfra/web_performance/contracts/`

**适用场景**:
- ✅ 模块内部组件的抽象接口
- ✅ 模块内部的插件化设计
- ✅ 便于模块内部的测试和扩展
- ❌ 不应被其他模块直接导入

**文件数量**: 6个（以 web_performance 为例）

**主要接口**:
```python
i_cache_manager.py           # 缓存管理器接口
i_optimizer.py               # 优化器接口
i_performance_monitor.py     # 性能监控器接口
i_refresh_manager.py         # 刷新管理器接口
i_web_performance_manager.py # 性能管理器接口
```

**导入示例** (仅限模块内部):
```python
# ✅ 在 zinfra/web_performance/ 内部使用
from .contracts.i_cache_manager import ICacheManager

# ✅ 相对导入
from ..contracts.i_optimizer import IOptimizer

# ❌ 不建议在其他模块直接导入
from zinfra.web_performance.contracts.i_cache_manager import ICacheManager
```

**命名约定**:
- 文件名: `i_{interface_name}.py` （小写，`i_` 前缀）
- 接口名: `I{InterfaceName}` （驼峰，`I` 前缀）

**何时创建模块级 contracts/**:
- ✅ 模块内部需要接口隔离时
- ✅ 模块内部组件需要可替换时
- ✅ 便于模块内部单元测试时
- ❌ 接口需要跨模块共享时（应放在 `share/contracts/`）

---

### 🧪 契约测试层 (`tests/contracts/`)

**定位**: 验证契约实现的正确性

**适用场景**:
- ✅ 测试接口实现是否符合契约
- ✅ 测试不同实现的兼容性
- ✅ 确保契约的一致性

**文件数量**: 44个

**测试示例**:
```python
test_evaluation_contracts.py              # 评估契约测试
test_market_environment_contracts.py      # 市场环境契约测试
test_training_contracts.py                # 训练契约测试
test_ui_component_unified_architecture.py # UI组件架构测试
```

**命名约定**:
- 文件名: `test_{contract_name}_contract.py`
- 测试类: `Test{ContractName}Contract`

---

### 🔄 迁移测试层 (`tests/migration/contracts/`)

**定位**: 验证向后兼容性和迁移正确性

**适用场景**:
- ✅ 测试契约变更后的兼容性
- ✅ 测试数据迁移的正确性
- ✅ 确保升级路径的平滑

**文件数量**: 4个

**测试示例**:
```python
test_cache_manager_migration_contract.py    # 缓存管理器迁移测试
test_data_manager_migration_contract.py     # 数据管理器迁移测试
test_service_registry_migration_contract.py # 服务注册表迁移测试
```

---

## 使用规范

### 1. 选择正确的 Contracts 目录

**决策树**:

```
需要定义新接口？
│
├─ 是否跨模块共享？
│  │
│  ├─ 是 → 是否业务逻辑接口？
│  │  │
│  │  ├─ 是 → share/contracts/
│  │  └─ 否 → 是否类型约束？
│  │     │
│  │     ├─ 是 → share/types/contracts/
│  │     └─ 否 → 评估是否应该跨模块
│  │
│  └─ 否 → {module}/contracts/
│
└─ 是测试？
   │
   ├─ 契约测试 → tests/contracts/
   └─ 迁移测试 → tests/migration/contracts/
```

### 2. 导入规范

**全局契约导入** (推荐):
```python
# ✅ 从 share.contracts 导入
from share.contracts.evaluation_contracts import IEvaluator

# ✅ 从 share.types.contracts 导入
from share.types.contracts.data_contracts import DataContract
```

**模块契约导入** (模块内部):
```python
# ✅ 相对导入（推荐）
from ..contracts.i_cache_manager import ICacheManager

# ✅ 绝对导入（可接受，但仅限模块内部）
from zinfra.web_performance.contracts.i_optimizer import IOptimizer

# ❌ 跨模块导入（违反封装原则）
# 不要在其他模块中导入模块级 contracts
```

### 3. 文件添加规范

**添加全局契约** (`share/contracts/`):
1. 文件名: `{domain}_{concept}_contract.py`
2. 接口名: `I{ConceptName}` 或保持原有风格
3. 添加到 `share/contracts/__init__.py` 导出列表
4. 更新本文档的快速索引

**添加模块契约** (`{module}/contracts/`):
1. 文件名: `i_{interface_name}.py`
2. 接口名: `I{InterfaceName}`
3. 添加到 `{module}/contracts/__init__.py` 导出列表
4. 更新模块的 README（如果有）

**添加测试契约** (`tests/contracts/`):
1. 文件名: `test_{contract_name}_contract.py`
2. 测试类名: `Test{ContractName}Contract`

---

## 命名约定

### 全局业务契约 (`share/contracts/`)

**文件命名**:
```python
{domain}_{concept}_contract.py
# 例子:
evaluation_contracts.py
market_env_contracts.py
training_contracts.py
data_operation_service_contract.py
```

**接口命名** (混合风格，保持原有约定):
```python
# 风格1: I 前缀（推荐新接口使用）
IEvaluator
IMarketEnvironment
ITrainer

# 风格2: 无前缀（部分历史接口）
EvaluationMode
TrainingOrchestrator
```

### 类型契约 (`share/types/contracts/`)

**文件命名**:
```python
{type}_contracts.py
# 例子:
data_contracts.py
field_contracts.py
```

**类命名**:
```python
DataContract
FieldContract
```

### 模块契约 (`{module}/contracts/`)

**文件命名** (统一使用 `i_` 前缀):
```python
i_{interface_name}.py
# 例子:
i_cache_manager.py
i_optimizer.py
i_performance_monitor.py
```

**接口命名** (统一使用 `I` 前缀):
```python
ICacheManager
IOptimizer
IPerformanceMonitor
```

### 测试契约 (`tests/contracts/`)

**文件命名**:
```python
test_{contract_name}_contract.py
# 例子:
test_evaluation_contracts.py
test_market_environment_contracts.py
```

**测试类命名**:
```python
Test{ContractName}Contract
# 例子:
TestEvaluationContract
TestMarketEnvironmentContract
```

---

## 快速索引

### 业务契约快速查找 (`share/contracts/`)

**评估相关**:
- `evaluation_contracts.py` - 评估器接口
- `rl_evaluation_contracts.py` - 强化学习评估
- `evaluation_mode_interface_contract.py` - 评估模式接口

**数据管理**:
- `data_management_components_contract.py` - 数据管理组件
- `data_operation_service_contract.py` - 数据操作服务
- `data_persistence_contract.py` - 数据持久化

**市场与环境**:
- `market_env_contracts.py` - 市场环境接口

**训练相关**:
- `training_contracts.py` - 训练器接口
- `training_orchestrator_schema.py` - 训练编排
- `rl_environment_contracts.py` - 强化学习环境

**分析器**:
- `opponent_analyzer_contract.py` - 对手分析
- `fund_behavior_analysis_contract.py` - 资金行为分析
- `coverage_analysis_contract.py` - 覆盖率分析

**奖励机制**:
- `reward_function_contracts.py` - 奖励函数

**UI与进度**:
- `ui_components.py` - UI组件
- `progress_renderer_contract.py` - 进度渲染

**其他**:
- `symbol_service_contracts.py` - 符号服务
- `refactor_contracts.py` - 重构相关
- `unified_evaluator_schema.py` - 统一评估器Schema
- `evolution_monitoring_contracts.py` - 演化监控

### 类型契约快速查找 (`share/types/contracts/`)

- `data_contracts.py` - 数据契约定义
- `field_contracts.py` - 字段契约定义

### 基础设施契约快速查找

**Web性能** (`zinfra/web_performance/contracts/`):
- `i_cache_manager.py` - 缓存管理器
- `i_optimizer.py` - 优化器
- `i_performance_monitor.py` - 性能监控器
- `i_refresh_manager.py` - 刷新管理器
- `i_web_performance_manager.py` - 性能管理器总接口

---

## 常见问题 FAQ

### Q1: 为什么不把所有 contracts 放在一个目录？

**A**:
- 不同作用域的契约混在一起会增加耦合
- 模块内部接口不应暴露到全局命名空间
- 分层管理符合接口隔离原则，便于模块独立演化

### Q2: 什么时候应该放在 `share/contracts/`？

**A**:
- ✅ 多个模块需要实现的业务接口
- ✅ 定义系统核心能力的抽象
- ✅ 需要依赖注入的业务组件接口
- ❌ 仅供单个模块使用的内部接口

### Q3: 什么时候应该创建模块级 `contracts/`？

**A**:
- ✅ 模块内部需要接口隔离
- ✅ 模块内部组件需要可替换
- ✅ 便于模块内部单元测试
- ✅ 模块有清晰的插件化架构

### Q4: 可以在其他模块导入 `{module}/contracts/` 吗？

**A**:
- ❌ **不推荐**，这违反了模块封装原则
- 如果需要跨模块共享，应该将接口提升到 `share/contracts/`
- 或者通过模块的公共API暴露（不直接暴露内部契约）

### Q5: 命名风格不统一怎么办？

**A**:
- 全局契约: 保持历史兼容，新接口使用 `I` 前缀
- 模块契约: 统一使用 `i_` 前缀文件名 + `I` 前缀接口名
- 逐步迁移，不强制一次性修改所有历史代码

### Q6: 如何查找某个业务领域的契约？

**A**:
- 参考本文档的[快速索引](#快速索引)
- 使用IDE全局搜索功能
- 检查 `share/contracts/__init__.py` 的导出列表

---

## 维护指南

### 文档更新

当添加新的 contracts 文件时，请同步更新本文档的：
1. [快速索引](#快速索引) 部分
2. 相应层级的主要契约列表
3. 文件数量统计

### 代码审查检查点

在 Code Review 时，检查以下几点：
- ✅ 新契约是否放在正确的目录层级？
- ✅ 命名是否符合约定？
- ✅ 是否添加到对应的 `__init__.py`？
- ✅ 是否有充分的文档注释？
- ✅ 模块级契约是否被其他模块不当导入？

---

## 相关文档

- `share/types/README.md` - 类型系统说明
- `CONTRACTS_ARCHITECTURE_ANALYSIS.md` - Contracts 架构详细分析报告
- `share/contracts/__init__.py` - 全局契约导出列表
- `share/types/contracts/__init__.py` - 类型契约导出列表

---

**最后更新**: 2025-10-18
**维护者**: Development Team
**反馈**: 如有疑问或建议，请提交 Issue
