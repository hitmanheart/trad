# 新五层架构迁移指南 (New 5-Layer Migration Guide)

## 概述

本文档是新五层架构唯一权威指南**，为AI模型提供完整的迁移决策逻辑、操作流程和质量标准。
使用场景：未来在做目录或文件迁移时，只需参考本文档即可完成正确迁移。

```
zui (用户界面层)           ← 最上层
 ↓
zapi (API接口层)
 ↓
zservices (业务服务层)
 ↓
zcore (核心业务逻辑层)
 ↓
zinfra (基础设施层)        ← 最底层
 ↕
trad_data (独立数据层)     ← 与zinfra平级，专门负责数据存储和访问
 ↕
share (共享抽象层)        ← 零依赖层，为所有层提供抽象接口
```

## 共享层 (Share Layer) 架构说明

### 1. Share层定位和作用

**Share层**是系统架构中的特殊层级，专门用于解决循环依赖问题并提供跨模块共享组件。它位于所有业务模块之下，为整个系统提供稳定的基础设施。

#### 核心设计原则
- **零依赖原则**: share层不依赖任何业务模块（zcore、zservices、zui、zinfra）
- **向上依赖**: 所有其他层都可以安全依赖share层
- **抽象优先**: 通过抽象接口解耦模块依赖
- **稳定性保证**: 接口变更需要全系统评估

#### Share层目录结构
```
share/
├── __init__.py              # 共享层入口
├── README.md               # 详细文档
├── interfaces/             # 抽象接口定义
│   ├── __init__.py
│   ├── i_service_factory.py    # 服务工厂抽象接口
│   ├── i_data_service.py       # 数据服务抽象接口
│   └── i_config_manager.py     # 配置管理抽象接口
├── types/                  # 基础类型和枚举
│   ├── __init__.py
│   ├── data_types.py          # 数据类型定义
│   └── service_types.py       # 服务类型定义
├── constants/              # 系统常量
│   ├── __init__.py
│   └── system_constants.py    # 系统级常量
├── exceptions/             # 通用异常类型
│   ├── __init__.py
│   └── base_exceptions.py     # 基础异常定义
├── utils/                  # 通用工具函数
│   ├── __init__.py
│   └── type_utils.py          # 类型工具函数
├── contracts/              # 数据契约定义
│   ├── __init__.py
│   └── service_contracts.py   # 服务契约定义
└── di/                     # 依赖注入基础抽象
    ├── __init__.py
    └── container_interfaces.py # DI容器抽象接口
```

### 2. Share层与新5层架构的互访规则

#### 依赖方向规则
```
share ← zinfra ← zcore ← zservices ← zapi ← zui
  ↑      ↑        ↑        ↑         ↑      ↑
  └──────┴────────┴────────┴─────────┴──────┘
  所有层都可以依赖share层（向下依赖）
```

#### 具体互访规则

**1. Share → 其他层**: ❌ **严格禁止**
- Share层不能导入任何业务模块
- 只能依赖标准库和第三方库
- 确保Share层的独立性和稳定性

**2. 其他层 → Share**: ✅ **完全允许**
- 所有层都可以安全导入share层的接口和类型
- 推荐通过share层的抽象接口进行跨层通信
- 使用share层的类型定义确保类型一致性

**3. 循环依赖解决模式**:
```python
# ❌ 错误：直接循环依赖
# zinfra/di/service_factory.py
from zservices.data.data_service import DataService  # 违规

# ✅ 正确：通过share层抽象
# share/interfaces/i_service_factory.py
class IServiceFactoryAdapter(ABC):
    @abstractmethod
    def create_data_service(self) -> Optional[Any]: ...

# zinfra/di/service_factory.py
from share.interfaces import IServiceFactoryAdapter
from zinfra.adapters import get_service_factory_adapter

class ServiceFactory:
    def create_data_service(self):
        adapter = get_service_factory_adapter()
        return adapter.create_data_service()
```

### 3. 最佳实践和使用指南

#### 接口定义最佳实践
```python
# share/interfaces/i_data_service.py
from abc import ABC, abstractmethod
from typing import Protocol, TypeVar, Optional, Any

T = TypeVar('T')

class IDataService(Protocol[T]):
    """数据服务抽象接口"""

    def get_data(self, symbol: str) -> Optional[T]:
        """获取数据"""
        ...

    def save_data(self, symbol: str, data: T) -> bool:
        """保存数据"""
        ...
#### 直接导入实现
```python
# zservices/data/data_service.py
from share.interfaces.i_data_service import IDataService
from typing import Optional, Any

class DataService(IDataService):
    """数据服务实现"""

    def get_data(self, symbol: str) -> Optional[Any]:
        # 具体实现
        return self._fetch_data(symbol)

# 使用方式
# zcore/rules/some_rule.py
from share.interfaces.i_data_service import IDataService
from zinfra.di.bootstrap import get_container

data_service: IDataService = get_container().resolve("data_service")
result = data_service.get_data("000001.SZ")
```

    def save_data(self, symbol: str, data: Any) -> bool:
        try:
            from zservices.data.data_service import DataService
            service = DataService()
            return service.save_data(symbol, data)
        except ImportError:
            return False
```

#### 服务工厂模式（SSOT）
```python
# 使用统一服务工厂
from zservices.governance.service_factory import get_service_factory

# 获取服务实例
factory = get_service_factory()
# 典型：创建统一下载器适配器（供 UI/调度器复用）
downloader = factory.create_unified_data_downloader_adapter()

# 典型：创建数据操作服务适配器
data_ops = factory.create_data_operation_service_adapter()
```

## 迁移决策树 (AI模型必读)

### 1. 文件迁移决策流程

```
文件迁移决策
├── 分析文件功能职责
│   ├── UI相关 → zui/
│   ├── API相关 → zapi/
│   ├── 业务服务 → zservices/
│   ├── 核心逻辑 → zcore/
│   └── 基础设施 → zinfra/
├── 检查依赖关系
│   ├── 向上依赖 → 需要重构或拆分
│   ├── 平级依赖 → 通过接口抽象
│   └── 向下依赖 → 正常迁移
└── 确定迁移策略
    ├── 直接迁移 → 保持原有结构
    ├── 拆分迁移 → 按职责分离到不同层
    └── 重构迁移 → 需要架构调整
```

### 2. 层级职责判断标准

#### zui/ (用户界面层)
- **包含内容**: Streamlit页面、UI组件、用户交互逻辑
- **判断标准**:
  - 包含streamlit相关代码
  - 直接处理用户输入输出
  - 页面渲染和展示逻辑
- **依赖规则**: 可依赖所有下层，禁止被下层依赖

#### zapi/ (API接口层)
- **包含内容**: REST API、GraphQL、外部接口适配
- **判断标准**:
  - 处理HTTP请求响应
  - API路由定义
  - 外部系统接口适配
- **依赖规则**: 可依赖zservices/zcore/zinfra，禁止被下层依赖

#### zservices/ (服务层)
- **包含内容**: 业务服务、应用服务、编排逻辑、后台任务调度
- **判断标准**:
  - 实现具体业务逻辑
  - 服务编排和协调
  - 业务规则实现
  - 数据处理和转换
- **依赖规则**: 可依赖zcore/zinfra，禁止依赖zui/zapi

#### zcore/ (核心层)
- **包含内容**: 领域模型、核心算法、业务规则
- **判断标准**:
  - 纯业务逻辑，无技术实现
  - 领域对象和值对象
  - 核心算法实现
- **依赖规则**: 只能依赖zinfra的接口，不能依赖具体实现

#### zinfra/ (基础设施层)
- **包含内容**: 数据访问、外部服务、技术实现、适配器模式实现
- **判断标准**:
  - 数据库访问代码
  - 文件系统操作
  - 外部API调用
  - 缓存、消息队列等技术组件
  - 适配器实现（连接share层抽象与具体实现）
- **依赖规则**: 零向上依赖，只能依赖share层和外部库

#### share/ (共享抽象层)
- **包含内容**: 抽象接口、基础类型、系统常量、通用异常
- **判断标准**:
  - 抽象接口定义（Protocol、ABC）
  - 基础数据类型和枚举
  - 系统级常量定义
  - 通用异常类型
  - 纯工具函数（无业务逻辑）
- **依赖规则**: 零业务依赖，只能依赖标准库和第三方库

### 3. 特殊情况处理

#### 混合职责文件处理
```
混合职责文件
├── 分析主要职责 → 确定主要归属层
├── 提取次要职责 → 创建新文件到对应层
├── 建立接口抽象 → 通过依赖注入连接
└── 重构调用关系 → 确保单向依赖
```

#### 循环依赖处理
```
发现循环依赖
├── 分析依赖链 → 找出循环点
├── 提取共同接口 → 下沉到share层
├── 直接导入模式 → 通过share层抽象解耦
├── DI容器注册 → 运行时解析依赖
└── 验证单向性 → 确保层级关系正确
```

#### Share层迁移策略
```
Share层内容识别
├── 抽象接口 → 被多个层依赖的接口定义
├── 基础类型 → 跨层共享的数据类型
├── 系统常量 → 全局使用的常量定义
├── 通用异常 → 系统级异常类型
└── 工具函数 → 纯函数，无业务逻辑
```

## 详细映射表 (基于实际分析)


## 数据交互模式 (基于现有代码实现)

### 1. 依赖注入模式 (基于Share层直接导入)
**代码位置**: `share/interfaces/`, `zinfra/di/`, `zservices/`
```python
# 1. 定义抽象接口 (share层)
# share/interfaces/i_data_service.py
from typing import Protocol, Optional, Any

class IDataService(Protocol):
    """数据服务抽象接口"""
    def get_data(self, symbol: str) -> Optional[Any]: ...
    def process_data(self, data: Any) -> Any: ...

# 2. 具体实现 (zservices层)
# zservices/data/data_service.py
from share.interfaces.i_data_service import IDataService

class DataService(IDataService):
    def get_data(self, symbol: str) -> Optional[Any]:
        # 具体业务实现
        return self._fetch_from_source(symbol)

    def process_data(self, data: Any) -> Any:
        # 数据处理逻辑
        return self._transform_data(data)

# 3. 服务注册 (zinfra层)
# zinfra/di/service_registry.py
from share.interfaces.i_data_service import IDataService
from zservices.data.data_service import DataService

def register_services():
    container.register(IDataService, DataService)

# 4. 使用服务 (任意层)
# zcore/rules/some_rule.py
from share.interfaces.i_data_service import IDataService
from zinfra.di.bootstrap import get_container

def process_rule():
    data_service: IDataService = get_container().resolve("data_service")
    return data_service.get_data("000001.SZ")
```

### 2. 事件驱动模式 (保持现有实现)
**代码位置**: `zservices/events/`, `README.md` 中的 DataUpdateNotifier
```python
# 事件发布和订阅
from zservices.events import EventQueue

event_bus = EventBus()
event_bus.subscribe("data_updated", handler_function)
event_bus.publish("data_updated", {"symbol": "000001.SZ"})
```

### 3. 接口抽象模式 (Share层直接导入)
**代码位置**: `share/interfaces/`, 原 `zinfra/interfaces/`
```python
# share/interfaces/i_data_orchestrator.py
from typing import Protocol, TypeVar, Optional

T = TypeVar('T')

class IDataOrchestrator(Protocol[T]):
    """数据编排器抽象接口"""

    def orchestrate_data(self, request: T) -> Optional[T]:
        """编排数据处理流程"""
        ...

# 具体实现 (zservices层)
# zservices/data/data_orchestrator.py
from share.interfaces.i_data_orchestrator import IDataOrchestrator

class DataOrchestrator(IDataOrchestrator):
    def orchestrate_data(self, request):
        # 实现接口方法
        return self._process_request(request)

# 使用方式 (任意层)
# zcore/rules/orchestration_rule.py
from share.interfaces.i_data_orchestrator import IDataOrchestrator
from zinfra.di.bootstrap import get_container

def apply_orchestration():
    orchestrator: IDataOrchestrator = get_container().resolve("data_orchestrator")
    return orchestrator.orchestrate_data(request_data)
```

### 4. trad_data 直接访问模式 (保持现状)
**代码位置**: 80+ 个文件中的直接导入
```python
# 各层直接访问trad_data（无需桥接器）
from trad_data.loader.data_loader import DataLoader
from trad_data.data_type_definitions import DataType
from zservices.data.core.metadata_manager import MetadataManager  # unified metadata SSOT
```

### 5. Share层类型定义模式 (新增)
**代码位置**: `share/types/`, `share/constants/`
```python
# share/types/data_types.py
from enum import Enum
from typing import TypeAlias, Union, Protocol, TypeVar

T = TypeVar('T')

class ServiceType(Enum):
    """服务类型枚举"""
    DATA_SERVICE = "data_service"
    VALIDATION_SERVICE = "validation_service"
    DOWNLOADER_SERVICE = "downloader_service"

class IDataProcessor(Protocol[T]):
    """数据处理器接口"""
    def process(self, data: T) -> T: ...

# 类型别名定义
ServiceInstance: TypeAlias = Union[Any, None]
ConfigDict: TypeAlias = dict[str, Any]

# share/constants/system_constants.py
class SystemConstants:
    """系统级常量"""
    DEFAULT_TIMEOUT = 30
    MAX_RETRY_ATTEMPTS = 3
    CACHE_TTL_SECONDS = 3600

# 使用方式 (任意层)
# zcore/rules/data_rule.py
from share.types.data_types import ServiceType, IDataProcessor
from zinfra.di.bootstrap import get_container

def process_stock_data():
    processor: IDataProcessor = get_container().resolve("stock_processor")
    return processor.process(stock_data)
```

## AI模型迁移操作指南

### 迁移前必读检查清单
- [ ] 仔细阅读本决策树
- [ ] 分析目标文件的实际职责
- [ ] 检查现有依赖关系
- [ ] 确定正确的目标层级
- [ ] 识别潜在的循环依赖

### 迁移执行步骤

#### 步骤1: 文件职责分析
```python
# 分析文件主要功能
def analyze_file_responsibility(file_path):
    """
    分析文件主要职责，返回建议的目标层级
    - 检查导入语句
    - 分析类和函数定义
    - 识别主要功能模式
    """
    pass
```

#### 步骤2: 依赖关系检查
```python
# 检查依赖关系
def check_dependencies(file_path):
    """
    检测文件的依赖关系，识别潜在问题
    - 向上依赖检测
    - 循环依赖识别
    - 接口抽象需求分析
    """
    pass
```

#### 步骤3: 迁移策略确定
1. **直接迁移**: 职责单一，依赖关系清晰
2. **拆分迁移**: 混合职责，需要按层级分离
3. **重构迁移**: 存在架构问题，需要重新设计

#### 步骤4: 执行迁移
1. 创建目标目录结构
2. 移动或复制文件
3. 更新导入语句
4. 建立接口抽象（如需要）
5. 更新调用关系

#### 步骤5: 验证和测试
- [ ] 运行import-linter检查
- [ ] 执行完整测试套件
- [ ] 验证功能正确性
- [ ] 确认性能无退化

### 迁移验证清单
- [ ] 文件职责单一且明确
- [ ] 依赖关系符合层级约束
- [ ] 接口抽象正确实现
- [ ] 测试覆盖率满足要求
- [ ] 向后兼容性保持
- [ ] 无循环依赖
- [ ] 性能无退化

## 自动化工具支持

### 迁移辅助脚本
```python
# 批量更新导入路径
import re
import os

def update_imports(file_path, old_import, new_import):
    """批量更新导入语句"""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    updated_content = re.sub(
        rf'from {re.escape(old_import)}',
        f'from {new_import}',
        content
    )

    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(updated_content)

# 依赖关系分析
def analyze_dependencies(root_dir):
    """分析项目依赖关系，生成依赖图"""
    # 实现逻辑...
    pass
```

### 质量检查工具
```bash
# 架构合规性检查
docker compose exec app sh -lc "import-linter --config pyproject.toml"

# 代码质量检查
docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"
docker compose exec app sh -lc "mypy --strict ."

# 测试覆盖率检查
docker compose exec app sh -lc "pytest -q --cov=. --cov-branch"
```

## 监控指标和成功标准

### 迁移进度指标
- **文件迁移率**: 已迁移文件数 / 总文件数
- **导入更新率**: 已更新导入语句数 / 总导入语句数
- **测试通过率**: 通过测试数 / 总测试数

### 质量指标
- **循环依赖检测**: 使用 `import-linter` 检测，必须为0
- **代码覆盖率**: 保持 ≥85% 的覆盖率
- **性能指标**: 确保性能不退化
- **架构合规性**: 所有文件符合层级约束

### 成功标准
#### 功能完整性
- [ ] 所有现有功能正常工作
- [ ] 新架构支持所有业务场景
- [ ] 数据访问功能完整

#### 架构清晰性
- [ ] 层级关系清晰，无循环依赖
- [ ] 职责分离明确
- [ ] 接口设计合理

#### 可维护性
- [ ] 代码结构清晰
- [ ] 文档完整
- [ ] 测试覆盖充分

## 风险控制和回滚策略

### 风险识别
1. **功能破坏风险**: 迁移过程中可能影响现有功能
2. **性能退化风险**: 新架构可能影响系统性能
3. **依赖混乱风险**: 不当迁移可能导致依赖关系混乱

### 回滚策略
1. **版本控制**: 每个迁移步骤都要提交到版本控制
2. **分支策略**: 在独立分支进行迁移，测试通过后合并
3. **快速回滚**: 保持原有目录结构，支持快速回退
4. **备份机制**: 重要文件迁移前创建备份

### 测试策略
1. **单元测试**: 每个迁移的模块都要有对应测试
2. **集成测试**: 验证模块间的集成功能
3. **端到端测试**: 验证完整业务流程
4. **性能测试**: 确保性能不退化
5. **回归测试**: 确保现有功能不受影响

## 长期维护和治理

### 架构治理
1. **定期检查**: 每月检查架构合规性
2. **持续优化**: 基于使用反馈优化架构
3. **知识传承**: 建立架构知识库
4. **代码审查**: 在代码审查中检查架构合规性

## 最佳实践和反模式

### ✅ 推荐做法

#### 1. Share层抽象接口优先
```python
# ✅ 正确：使用share层抽象接口
from share.interfaces.i_data_service import IDataService
from zinfra.di.bootstrap import get_container

# 通过服务定位器获取实现
data_service: IDataService = get_container().resolve("data_service")
result = data_service.get_data("000001.SZ")
```

#### 2. 直接导入模式解耦
```python
# ✅ 正确：直接导入share层接口，通过DI获取实现
# zcore/rules/some_rule.py
from share.interfaces.i_data_service import IDataService
from zinfra.di.bootstrap import get_container

class SomeRule:
    def __init__(self):
        self.data_service: IDataService = get_container().resolve("data_service")

    def execute(self):
        return self.data_service.process_data(raw_data)
```

#### 3. 类型安全的接口定义
```python
# ✅ 正确：使用Protocol和泛型确保类型安全
from typing import Protocol, TypeVar, Generic

T = TypeVar('T')

class IDataProcessor(Protocol[T]):
    def process(self, data: T) -> T: ...
```

### ❌ 反模式和禁止做法

#### 1. 直接跨层依赖
```python
# ❌ 错误：zcore直接依赖zservices
from zservices.data.data_service import DataService  # 违反分层原则

# ✅ 正确：通过share层抽象
from share.interfaces.i_data_service import IDataService
from zinfra.di.bootstrap import get_container

data_service: IDataService = get_container().resolve("data_service")
```

#### 2. 循环依赖
```python
# ❌ 错误：创建循环依赖
# zinfra/di/service_factory.py
from zservices.data.data_service import DataService  # 循环依赖

# ✅ 正确：使用share层抽象
from share.interfaces.i_data_service import IDataService
```

#### 3. 硬编码服务创建
```python
# ❌ 错误：硬编码服务实例化
def get_data_service():
    return DataService()  # 紧耦合

# ✅ 正确：通过DI容器
def get_data_service():
    return get_container().resolve("data_service")
```

### 🔧 迁移检查清单

#### Share层迁移验证
- [ ] 所有抽象接口已迁移到 `share/interfaces/`
- [ ] 类型定义已迁移到 `share/types/`
- [ ] 系统常量已迁移到 `share/constants/`
- [ ] Share层无任何向上依赖（不依赖其他层）
- [ ] 所有层都可以依赖Share层

#### 直接导入模式验证
- [ ] 移除所有适配器相关代码
- [ ] 使用 `from share.interfaces.xxx import IXxx` 直接导入
- [ ] 通过 `get_container().resolve()/try_resolve()` 获取服务实例
- [ ] 接口和实现分离清晰

#### 循环依赖检测
```bash
# 运行循环依赖检测
docker compose exec app sh -lc "make lint-imports"

# 检查结果应为：
# ✅ 所有架构合同通过
# ✅ 无循环依赖检测到
```

#### 类型检查验证
```bash
# 运行严格类型检查
docker compose exec app sh -lc "mypy --strict ."

# 确保：
# ✅ 0 errors found
# ✅ 所有接口类型正确
```

## 重要提醒

1. **唯一参考**: 本文档是新五层架构迁移的唯一权威参考
2. **严格遵循**: 所有AI模型必须严格遵循本文档的决策逻辑
3. **一致性保证**: 任何偏离都可能导致架构不一致
4. **用户确认**: 遇到特殊情况时，优先咨询用户确认
5. **可追溯性**: 每个迁移决策都应有明确的理由和记录

---

**使用说明**: 未来在做旧目录或旧文件迁移时，只需要加一句"迁移参考new5layer_migration_guide.md"，AI模型就知道如何正确执行迁移操作。
