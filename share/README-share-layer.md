<!--
文件路径: share/README-share-layer.md
文件名: README-share-layer.md
文件职责: 说明共享层的边界、设计原则、迁移纪律与验证方式
-->

# 共享层 (Share Layer)

## 概述

共享层是系统架构中的特殊层级，专门用于解决循环依赖问题并提供跨模块共享组件。它位于所有业务模块之下，为整个系统提供稳定的基础设施。

## 设计原则

### 1. 零依赖原则
- **不依赖任何业务模块**：share层不能导入zcore、zservices、zui、zinfra中的任何模块
- **只依赖标准库和第三方库**：确保share层的独立性和稳定性
- **向上依赖**：其他所有层都可以安全依赖share层

### 2. 稳定性原则
- **接口稳定**：share层的接口变更需要全系统评估
- **向后兼容**：新版本必须保持向后兼容性
- **版本管理**：重要变更需要版本号管理

### 3. 抽象优先原则
- **接口隔离**：通过抽象接口解耦模块依赖
- **依赖倒置**：高层模块依赖抽象，不依赖具体实现
- **契约优先**：先定义契约，再实现功能

## 目录结构

```
share/
├── __init__.py              # 共享层入口
├── README-share-layer.md   # 本文档
├── interfaces/             # 抽象接口定义
│   └── __init__.py
├── types/                  # 基础类型和枚举
│   └── __init__.py
├── constants/              # 系统常量
│   └── __init__.py
├── exceptions/             # 通用异常类型
│   └── __init__.py
├── utils/                  # 通用工具函数
│   └── __init__.py
├── contracts/              # 数据契约定义
│   └── __init__.py
└── di/                     # 依赖注入基础抽象
    └── __init__.py
```

## 各子模块说明

### interfaces/ - 抽象接口定义
- **用途**：定义跨模块共享的抽象接口
- **内容**：核心接口、服务接口、工厂接口、管理器接口
- **原则**：只定义抽象，不提供实现
- **当前正式治理口径（2026-04-10）**：
  - `share/interfaces/__init__.py` 当前仍是正式聚合入口之一。
  - 大部分接口仍有正式消费者，当前不做粗暴删减。
  - 当前已从聚合入口收口、不得回流的零正式消费者导出：
    - `ILogger`
    - `IServiceContainer`（已物理删除 `share/interfaces/i_service_container.py`）
    - `IServiceFactoryAdapter`（已从 `share/interfaces/i_service_factory.py` 物理删除）
    - `IUnifiedServiceRegistry`（share 侧旧定义已物理删除；正式运行态注册表只保留 `zservices/interfaces/i_unified_service_registry.py`）
    - `ValidationLevel`
  - 人话：这些名字现在要么只保留底层兼容文件、要么已经物理退役；总之都不再鼓励新人从 `share.interfaces` 一把抓进来，避免把历史兼容壳误当正式标准。
  - 新增接口前必须先检索仓内是否已有同语义接口，禁止再造平行接口文件。
  - 若已有单一正式接口源（如 `i_gap_analysis_service.py`、`i_ui_component.py`、`i_model_evaluator.py`），后续必须继续复用，不得在别处再建第二套共享接口真值源。

### types/ - 基础类型和枚举
- **用途**：定义系统中的基础数据类型
- **内容**：枚举类型、数据结构、类型别名、泛型定义
- **原则**：类型安全、不可变性优先
- **当前正式治理口径（2026-04-10）**：
  - `share/types/__init__.py` 是统一导入入口，但只应暴露当前正式常用类型。
  - 正式推荐入口：
    - 通用常用类型：`share.types`
    - UI 类型：`share/types/ui_types.py`
    - 数据类型：`share/types/business/data_types.py`
    - 系统服务类型：`share/types/system/service_types.py`
    - 验证结果：`share/types/validation_types.py`
  - 当前兼容保留但不建议扩张：
    - `share/types/system_types.py`
  - 当前收口后的高层业务枚举入口：
    - `share/types/business_types.py`：只保留 `StrategyStatus / StrategyType / TraderType`
  - 人话：`business_types.py` 现在已经瘦成正式高层枚举入口；`system_types.py` 仍属于兼容壳。以后新增共享类型，不要继续往兼容壳里堆，应该放到语义更明确的正式子模块里。
  - 本轮已收口：
    - `share.types` 顶层不再暴露 `DataContract / EntityContract / FieldContract`
    - 这些 contract 类型仍保留在 `share/types/contracts/`，但不再是顶层正式推荐入口

### constants/ - 系统常量
- **用途**：定义跨模块共享的常量
- **内容**：系统常量、配置常量、业务常量、格式常量
- **原则**：集中管理、类型安全

### exceptions/ - 通用异常类型
- **用途**：定义系统级异常类型
- **内容**：基础异常、业务异常、技术异常、集成异常
- **原则**：异常层次清晰、信息完整
- **当前正式治理口径（2026-07-13）**：
  - 唯一实现 SSOT 是 `share.exceptions.core_exceptions`；新生产代码不得从 `zinfra.exceptions` 导入。
  - `zinfra/exceptions.py` 已在确认仓内外消费者为零后退役；不得恢复该导入面。
  - 新代码必须使用 `BaseError`、`InfrastructureError` 或具体语义异常，绝不定义或替代 Python 内置 `BaseException`。
  - 验收：`tests/unit/share/test_exception_ssot.py` 必须证明异常只有 share 实现，且已退役路径不回流。

### utils/ - 通用工具函数
- **用途**：提供跨模块的工具函数
- **内容**：数据处理、字符串处理、时间处理、文件处理
- **原则**：纯函数优先、单一职责
- **当前 JSON 映射边界（2026-07-13）**：
  - `share.utils.json_mapping.as_json_dict()` 是“接受 `Mapping`、复制并将键规范为字符串；其他输入返回空字典”的共享实现。
  - `as_json_dict_from_dict()` 保留既有严格语义：只接受内建 `dict`，其他输入返回空字典；不得为减少文件数而静默放宽该边界。
  - 已确认配置、JSON 产物和内部 metadata 的键契约为字符串；这些调用方统一使用 `as_json_dict()`，不得再以 `dict(value)` 保留不符合 `JsonDict` 的键类型。
  - 需要领域 fail-fast 的逻辑继续留在本地，不能为减少文件数而改变边界语义。
  - 验收：`tests/unit/share/test_json_mapping.py` 覆盖共享契约；防回流测试禁止新增等价本地 `_json_dict` 实现。

### contracts/ - 数据契约定义
- **用途**：定义跨模块的数据契约
- **内容**：数据契约、服务契约、事件契约、配置契约
- **原则**：契约优先、版本管理
- **当前正式治理口径（2026-04-10）**：
  - `share/contracts/` 当前只保留正式共享契约；测试专用契约、历史重构草稿、重复类型定义已从正式目录退役。
  - 当前没有业务子目录；唯一 `__pycache__/` 是运行缓存，不属于正式源码。
  - RL 评估正式入口：`share/contracts/evaluation_contracts.py`
  - UI 类型正式入口：`share/types/ui_types.py`
  - GapAnalysis 正式接口入口：`share/interfaces/i_gap_analysis_service.py`
  - GapAnalysis 正式类型入口：`zservices/data/gap_analysis/types.py`
  - 若未来要给共享层加新契约，必须先更新 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 的正式口径，再写代码。

### （已退役）di/
- **说明**：历史上曾存在 `share/di`（全局注册表/兼容层），现已退役并删除，以避免形成第二套 DI 真值源（脑裂风险）。

## 循环依赖解决方案

### 问题背景
当前项目存在以下循环依赖问题：
1. **分层架构违规**：zinfra依赖zcore和zservices
2. **服务工厂循环依赖（已修复）**：历史上 zcore/zservices 依赖 zinfra.di.service_factory（该 shim 已删除），现 SSOT 为 zservices.governance.service_factory
3. **延迟导入伪装**：大量使用延迟导入掩盖循环依赖

### 解决策略

#### 第一阶段：建立共享层基础
1. **创建share目录结构**：建立完整的共享层架构
2. **定义抽象接口**：将被多个模块依赖的接口提升到share层
3. **迁移基础类型**：将通用的类型定义迁移到share层

#### 第二阶段：重构循环依赖
1. **依赖注入收敛**：
   - 主 DI（SSOT）为 `zinfra.di.container.Container`
   - 如需跨层契约，仅在 `share.interfaces` 中放置抽象接口/协议；禁止恢复 `share.di` 全局注册表

2. **接口提升**：
   - 将跨模块共享的接口提升到share.interfaces
   - 各模块实现share层定义的接口
   - 通过依赖注入获取具体实现

3. **工具函数共享**：
   - 将通用工具函数迁移到share.utils
   - 避免模块间的直接依赖

#### 第三阶段：消除延迟导入
1. **识别延迟导入**：找出所有使用延迟导入的地方
2. **依赖注入替换**：用依赖注入替换延迟导入
3. **接口抽象**：通过抽象接口解耦具体依赖

## 使用指南

### 当前四层接口速记（给新人 / 新 AI）

- `share.interfaces`
  - 用途：跨层共享抽象接口正式入口
  - 当前纪律：优先复用已有 `i_*.py`；不要把已退役的顶层导出再挂回 `__init__.py`
- `zservices.interfaces`
  - 用途：服务层当前仍在使用的最小接口面
  - 当前口径：只保留运行态服务注册表接口 + 数据验证最小接口
- `zinfra.interfaces`
  - 用途：基础设施层当前正式底层接口
  - 当前口径：目录、下载、完整性、数据管理、数据操作为正式接口；`zinfra/interfaces/i_cache_manager.py` 已退役删除，缓存契约统一从 `share.interfaces.i_cache_manager` 导入
- `zcore.interfaces`
  - 用途：核心层少量正式接口入口
  - 当前口径：策略接口仍保留；指标接口 shim 已退役删除，正式入口为 `zcore.kernel.interfaces.indicator_calculator`
- 人话：
  - 以后要找“正式接口从哪里接”，先看 `docs/architecture/PROJECT_CONTRACTS.md` 的 `0.2 ~ 0.5`，再看这份速记；不要凭目录名猜标准。

### 添加新的共享组件

1. **评估必要性**：确认组件确实需要跨模块共享
2. **选择合适的子模块**：根据组件类型选择interfaces、types、utils等
3. **定义抽象接口**：优先定义抽象接口，而非具体实现
4. **更新文档**：在相应的__init__.py中添加导出和文档

### 迁移现有组件

1. **依赖分析**：分析组件的依赖关系
2. **抽象提取**：提取抽象接口到share层
3. **实现保留**：具体实现保留在原模块
4. **依赖重构**：更新其他模块的依赖关系

### 避免反模式

1. **不要在share层实现具体业务逻辑**
2. **不要在share层依赖业务模块**
3. **不要绕过抽象接口直接依赖实现**
4. **不要在share层使用延迟导入**

## 架构验证

### 静态检查
使用import-linter验证架构约束：
```toml
[tool.importlinter]
root_package = "."

[[tool.importlinter.contracts]]
name = "Share layer independence"
type = "independence"
modules = ["share"]

[[tool.importlinter.contracts]]
name = "Layered architecture"
type = "layers"
layers = [
    "zui",
    "zservices",
    "zcore",
    "zinfra",
    "share"
]
```

### 动态检查
- 单元测试验证接口契约
- 集成测试验证依赖注入
- 契约测试验证跨模块接口

## 迁移计划

### 短期目标（1-2周）
- [x] 建立share目录结构
- [ ] 迁移核心接口定义
- [ ] 重构DI容器依赖

### 中期目标（1个月）
- [ ] 迁移通用工具函数
- [ ] 消除主要循环依赖
- [ ] 更新架构文档

### 长期目标（2-3个月）
- [ ] 消除所有延迟导入
- [ ] 完善契约测试
- [ ] 建立架构治理流程

## 注意事项

1. **渐进式迁移**：避免大规模重构，采用渐进式迁移策略
2. **向后兼容**：确保迁移过程中的向后兼容性
3. **测试覆盖**：每次迁移都要有对应的测试覆盖
4. **文档同步**：及时更新相关文档和架构图

## 相关文档

- [项目架构文档](../README.md#架构设计)
- [循环依赖分析报告](../docs/circular_dependency_analysis.md)
- [迁移指南](../docs/share_layer_migration_guide.md)
- [架构治理规范](../docs/architecture_governance.md)
