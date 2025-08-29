# 项目目录结构

## 目录结构
```
/gp/trad
├── autogen/                # 自动化策略生成模块
│   ├── autogen_service.py  # 自动化生成服务
│   ├── evaluator.py        # 策略评估器
│   ├── generated_strategy.py # 生成的策略
│   ├── generator.py        # 策略生成器
│   ├── monitor.py          # 进化监控器
│   ├── run_autogen.py      # 自动化生成运行入口
│   ├── search_space.json   # 搜索空间定义
│   └── search_space.py     # 搜索空间
├── backtest/               # 回测引擎
├── config/                 # 统一配置管理模块
│   ├── config_manager.py   # 配置管理器 (Singleton)
│   ├── adjustment_rules.json # 调整规则
│   ├── gating_rules.json   # 门控规则
│   └── ...
├── core/                   # 核心抽象与组件
│   ├── execution/          # 交易执行核心模块
│   ├── strategies/         # 策略核心组件
│   ├── evaluation/         # 评估模块
│   ├── system_status.py    # 系统状态管理
│   └── ...
├── data/                   # 数据处理模块
│   ├── loader/             # 数据加载器
│   ├── sources/            # 数据源适配器
│   ├── data_processor.py   # 数据清洗与特征工程
│   ├── data_cache.py       # 数据缓存
│   └── ...
├── execution/              # 执行模块 (模拟) - 根目录执行相关文件
├── indicators/             # 技术指标模块
├── services/               # 外部服务接口
├── strategies/             # 策略模块
│   ├── risk/               # 风险管理模块
│   ├── market_env_components/ # 市场环境组件
│   ├── capital/            # 资金管理模块
│   ├── ai_traders/         # AI交易员
│   ├── market_env_judge.py # 市场环境判断
│   ├── evolutionary_optimizer.py # 进化优化器
│   ├── hyperparameter_optimizer.py # 超参数优化器
│   ├── stock_selector.py   # 选股官
│   └── ...
├── tests/                  # 测试模块
├── ui/                     # 用户界面 (Streamlit)
├── utils/                  # 通用工具函数
├── app.py                  # 项目统一入口 (Web/CLI)
├── quant_cli.py            # 命令行接口
├── docker-compose.yml      # Docker Compose配置
├── requirements.txt        # 依赖包列表
└── README.md               # 项目说明
```

## 手动配置

如果不使用Docker，请按照以下步骤配置环境：

### 1. 创建虚拟环境
```bash
# 使用Anaconda
conda create -n stock_trading python=3.9
conda activate stock_trading
# 安装依赖
pip install -r requirements.txt
```

### 2. 配置数据库
- 安装MongoDB并启动服务（默认端口27017）
- 安装Redis并启动服务（默认端口6379）

### 3. 配置API密钥
在`.env`文件中配置Tushare API密钥：
```
TUSHARE_TOKEN=your_tushare_token
```

# 数据采集与预处理

## 概述

数据采集与预处理是量化交易系统的核心基础模块，负责从多个数据源获取原始数据，并通过清洗、标准化、特征工程等步骤，为后续的策略分析和决策提供高质量的数据支持。

本模块采用分层架构设计，包含数据加载、数据映射、数据清洗、特征计算和数据缓存等核心组件，支持多数据源接入、数据质量控制和高效的数据处理流程。

## 核心组件

### 1. 数据加载器 (DataLoader)
- **文件**: `data/loader/data_loader.py`
- **职责**: 统一的数据获取入口，支持股票、指数、财务数据等多种数据类型
- **功能**:
  - 多数据源支持（Tushare、AkShare、Baostock等）
  - 数据源优先级管理
  - 缓存机制集成
  - 分钟级数据支持

### 2. 数据源管理器 (DataSourceManager)
- **文件**: `data/loader/data_source_manager.py`
- **职责**: 管理不同数据源的加载器实例和优先级配置
- **功能**:
  - 动态加载器实例化
  - 数据源优先级配置
  - 系统状态集成

### 3. 数据映射器 (DataSourceMapper)
- **文件**: `data/data_mapper.py`
- **职责**: 将不同数据源的字段映射到统一标准格式
- **功能**:
  - 字段映射定义（AkShare、Tushare、Baostock等）
  - 日期字段标准化
  - 字段类型转换

### 4. 数据处理器 (DataProcessor)
- **文件**: `data/data_processor.py`
- **职责**: 数据清洗、标准化和特征工程的核心处理模块
- **功能**:
  - 数据质量验证
  - 缺失值处理
  - 异常值检测与处理
  - 数据类型强制转换
  - 技术指标计算

### 5. 数据清洗器 (DataCleaner)
- **文件**: `data/clean_transform.py`
- **职责**: 专门负责数据清洗和转换操作
- **功能**:
  - 数据类型强制转换
  - 缺失值处理策略（均值、中位数、前向填充等）
  - 异常值处理（裁剪、移除）
  - 数据标准化

### 6. 数据缓存 (DataCache)
- **文件**: `data/data_cache.py`
- **职责**: 三级缓存架构（内存、Redis、MongoDB）实现高效数据访问
- **功能**:
  - 内存缓存（MemoryCache）
  - Redis缓存（RedisCache）
  - MongoDB持久化缓存（MongoCache）
  - 缓存键命名规范
  - TTL过期时间管理

## 标准字段池

系统采用标准字段池机制，统一管理所有数据字段的定义和使用：

- **文件**: `data/standard_fields.py`
- **核心字段分类**:
  - 价格字段（open, high, low, close等）
  - 成交量字段（volume, amount, turnover_rate等）
  - 财务字段（revenue, net_profit, roe等）
  - 技术指标字段（ma5, rsi, macd等）
  - 市场环境字段（market_cap, industry等）

## 数据质量控制

系统内置完善的数据质量控制机制，确保数据的准确性和可靠性：

### 1. 数据质量配置
- **配置文件**: `config/config.json` 中的 `data_quality` 部分
- **策略配置**: 支持严格模式（strict）和宽松模式（relaxed）
- **质量检查项**:
  - 缺失值处理策略
  - 异常值检测方法（Z-Score、IQR）
  - 数据类型检查
  - 重复数据检查

### 2. 数据质量报告
- **文件**: `data/quality_report.py`
- **功能**:
  - 数据质量指标统计
  - 缺失值和异常值报告
  - 处理前后数据对比
  - 报告生成与存储

## 使用示例

```python
from data.loader.data_loader import DataLoader
from data.data_processor import DataProcessor

# 初始化数据加载器
loader = DataLoader()
# 获取股票数据
stock_data = loader.load_stock_data('sh600519', '20180101', '20231231')
# 数据预处理
processor = DataProcessor()
processed_data = processor.process(stock_data)
```

## 数据源优先级配置

系统支持灵活的数据源优先级配置，可根据不同数据类型设置不同的数据源优先级：

```json
"data_sources": {
  "source_priority": {
    "stock_daily": ["akshare", "tushare", "baostock"],
    "index_daily": ["akshare", "tushare", "baostock"],
    "stock_minute": ["tushare", "akshare"],
    "index_minute": ["tushare", "akshare"]
  }
}
```

## 缓存配置

系统采用三级缓存架构，支持灵活的缓存配置：

```json
"cache": {
  "cache_dir": "./data/cache",
  "expire_days": {
    "stock": 7,
    "index": 14,
    "financial": 30,
    "news": 3,
    "policy": 5
  },
  "max_cache_size_mb": 1000,
  "memory_cache_capacity": 100
}
```

## 分钟级数据配置与使用（重要）

- 配置文件路径：config/minute_data_config.json（相对路径）
- 若文件不存在，DataLoader 将使用内置默认配置（启用标志为 False；支持频率包含 30min），可在代码中通过 _load_minute_config 打桩以便测试
- 启用示例：
  ```json
  {
    "minute_data_settings": {
      "enabled": true,
      "default_frequency": "30min",
      "supported_frequencies": ["5min", "15min", "30min", "60min"]
    }
  }
  ```
- 数据源优先级（指数分钟）：Tushare > AkShare（Baostock 不提供分钟级）。用户显式传入 source 时将按照指定源尝试，但内部仍按上述优先级进行可用性判断与委托
- 建议：在无 Tushare Token 或权限不足时，默认走 AkShare 分支以保证可用性

## 扩展性设计

1. **插件化数据源**: 支持通过实现标准接口轻松添加新的数据源
2. **可配置处理策略**: 通过配置文件灵活调整数据处理策略
3. **模块化架构**: 各组件职责清晰，便于独立扩展和维护
4. **标准化接口**: 所有数据处理模块遵循统一的接口规范

# 数据处理流程

数据处理流程是系统的核心数据流转路径，确保从原始数据到最终分析结果的完整链路：

## 1. 数据加载阶段
- 原始数据通过`data_loader.py`加载
- 支持多种数据源（Tushare、AkShare、Baostock等）
- 数据源优先级管理，自动故障切换

## 2. 数据预处理阶段
- 数据传入`data_processor.py`进行清洗、标准化和特征工程
- 缺失值处理和异常值检测
- 数据类型强制转换
- 技术指标计算

## 3. 数据分发阶段
- 处理后的数据按需分发到各个分析模块
- 支持实时和批量数据分发

## 4. 数据存储阶段
- 结果数据存储到MongoDB
- 热点数据缓存到Redis
- 支持高效的数据检索和访问

## 5. 质量监控阶段
- 自动生成数据质量报告
- 异常数据告警机制
- 数据处理性能监控

# UI展示

为了方便监控数据状态和系统运行情况，Web UI提供了一个专门的"数据看板"页面，展示以下信息：

## 基础股票池信息
- **股票总数**: 当前股票池中的股票总数
- **数据覆盖范围**: 每只股票的数据覆盖时间范围（最早日期 - 最新日期）

## 数据更新日志
- **更新记录**: 显示最近的更新任务记录，包括：
  - 更新的股票列表
  - 数据类型（日线、分钟线、财务数据等）
  - 时间范围
  - 更新状态（成功/失败）
  - 更新时间戳

## 系统状态监控
- **数据加载状态**: 实时显示数据加载进度和状态
- **缓存命中率**: 显示各级缓存的命中率统计
- **系统性能指标**: CPU、内存使用情况等系统资源监控

## 策略运行状态
- **策略执行情况**: 各策略的执行状态和性能指标
- **风险控制状态**: 风险管理模块的运行状态
- **交易执行状态**: 模拟交易的执行情况

这样的设计确保了数据获取的自动化和智能化，为后续的量化策略研究和回测提供了坚实、可靠的数据基础，同时方便用户实时监控系统运行状态。

# 技术栈

系统采用现代化的技术栈，确保高性能、可扩展性和易维护性：

## 核心语言
- **Python 3.9+**: 作为主要开发语言，提供丰富的生态系统和良好的性能

## 数据处理
- **Pandas**: 数据分析和处理的核心库
- **NumPy**: 数值计算基础库
- **SciPy**: 科学计算库，用于统计分析和数学运算

## 机器学习
- **Scikit-learn**: 传统机器学习算法库
- **XGBoost**: 高性能梯度提升框架
- **LightGBM**: 轻量级梯度提升框架

## 深度学习
- **PyTorch**: 深度学习框架，用于构建和训练神经网络
- **TensorFlow**: Google开发的深度学习框架
- **Stable Baselines3**: 强化学习算法库，用于策略训练

## 数据可视化
- **Matplotlib**: 基础绘图库
- **Seaborn**: 统计数据可视化库
- **Plotly**: 交互式图表库

## Web框架
- **Streamlit**: 用于快速构建数据应用的Web框架

## 数据库
- **MongoDB**: 文档数据库，用于存储结构化和非结构化数据
- **Redis**: 内存数据库，用于缓存和高速数据访问

## 容器化
- **Docker**: 容器化平台，确保环境一致性
- **Docker Compose**: 多容器应用编排工具

## 版本控制
- **Git**: 分布式版本控制系统

# AI智能体角色矩阵

系统采用AI角色协作机制，每个角色专注特定功能，通过统一的协议和数据结构进行高效的数据交换和决策协调。

## 核心AI智能体矩阵

系统由以下专业的AI智能体组成，每个智能体都有明确的任务：

| 智能体角色 | 核心职责 | 关键能力与演进 |
| :--- | :--- | :--- |
| **数据加载器** | **数据基础**: 负责摄取、清洗并提供所有必要的市场和另类数据。 | - **能力**: 高吞吐量数据管道、数据验证、标准化和特征工程。 <br> - **演进**: 迈向实时数据流，并集成更多样化的另类数据源（如卫星图像、供应链数据）。 |
|
 **市场环境判断器** | **宏观策略师**: 分析整体市场环境，以确定当前的市场模式（如牛市、熊市、震荡市）。合并了前 `板块轮动分析器` 的职责。 | - **能力**: 市场模式分类、波动率预测、板块趋势分析、跨市场相关性分析。 <br> - **演进**: 融合更复杂的宏观经济模型和领先指标。 |
|
 **新闻与政策分析器** | **信息官**: 扫描和解读新闻、政策公告和社交媒体情绪，以量化其潜在的市场影响。 | - **能力**: 用于情感分析、主题建模和影响评分的先进自然语言处理技术。 <br> - **演进**: 从基于关键词的分析转向更深层次的语义理解和因果推断。 |
|
 **资金行为分析器** | **资金流跟踪器**: 监控资金流向、机构持仓和散户情绪，以识别市场驱动力。 | - **能力**: 大额订单跟踪、基金持仓分析和情绪指数计算。 <br> - **演进**: 预测资金动向及其对资产价格的影响。 |
|
 **风险管理器** | **首席风险官**: 在整个交易生命周期中建立并执行风险管理框架。 | - **能力**: 动态风险参数调整、多层次风险评估（投资组合、资产）、压力测试和头寸规模确定。 <br> - **演进**: 利用强化学习根据绩效和市场波动性优化风险参数。 |
|
 **选股器** | **阿尔法猎手**: 基于多因子模型识别潜在的交易机会，并从各种分析智能体获取输入。 | - **能力**: 基于因子的筛选、量化建模以及生成带有初步头寸目标的排名股票列表。 <br> - **演进**: 演变为一个"元学习器"，根据市场环境动态加权不同的阿尔法因子。 |
|
 **执行优化器** | **交易执行专家**: 管理订单的整个生命周期，以最小化市场影响并实现最佳执行。由 `OrderExecutor` 实现。 | - **能力**: 智能订单路由、VWAP/TWAP 执行算法、流动性感知的订单拆分和交易后分析。 <br> - **演进**: 根据市场微观结构和订单簿动态实时调整执行策略。 |
|
 **绩效分析师** | **教练**: 持续评估交易策略和智能体的表现，为自我优化提供反馈。职责目前是分散的，但将进行集中化。 | - **能力**: 计算关键绩效指标（夏普比率、索提诺比率等）、归因分析和反馈循环集成。 <br> - **演进**: 识别策略衰退并提出模型改进建议。 |
|
 **双层仲裁器** | **中央协调器**: 核心决策中心，负责协调整个流程、解决冲突并做出最终的交易决策。 | - **能力**: 两级仲裁：宏观/中观层面（市场与机会评估）和微观层面（选股与风险批准）。<br>- **策略协同**: 解决不同策略间的风险预算分配和权重冲突。<br>- **组合优化**: 实现快速的组合优化算法（如均值-方差、风险平价）。<br>- **极端市场应对**: 在市场极端情况下（如高波动率或大幅回撤）触发预设的防守模式。 <br> - **演进**: 开发更复杂的冲突解决和资源分配机制。 |

## 交易员角色体系
[统一约定]所有交易员均继承自 `BaseTrader`，遵循统一的决策流程模板，具体策略则通过各自的实现来体现，确保了架构的一致性与扩展性。

BaseTrader（基础交易员）
- **定位**: 所有交易员的抽象基类，提供统一的决策模板和风控接口。
- **核心能力**:
  - 采用模板方法模式，固化决策流程（如：前置风控 → 核心决策 → 后置验证）。
  - 提供统一的日志记录与指标上报接口。
  - 内置异常回退机制，确保系统在极端情况下的稳定性。
- **文件**: `strategies/base_trader.py`

StableTrader（稳健型交易员）
- **定位**: 专注低风险、稳定回报的交易策略。
- **核心能力**: 基于强化学习（如PPO、SAC）的稳健型策略，重视风险控制和资本保全。
- **选股偏好**: 低波动率、高流动性、价值指标稳定、股息率高的股票。
- **文件**: `strategies/trader_stable.py`

TrendTrader（趋势型交易员）
- **定位**: 基于价格趋势进行交易的专业交易员。
- **核心能力**: 采用趋势跟踪策略，擅长捕捉中长期趋势机会。
- **选股偏好**: 价格动量强、成交量活跃、趋势明确的股票。
- **文件**: `strategies/trader_trend.py`

OpportunisticTrader（机会型交易员）
- **定位**: 寻找高盈亏比交易机会的机会主义者。
- **核心能力**: 专注事件驱动和短期爆发机会，综合多维度数据进行决策。
- **选股偏好**: 受新闻情感驱动、有事件催化、波动率激增的股票。
- **文件**: `strategies/trader_opportunistic.py`

HookTrader（钩子策略交易员）
- **定位**: 执行特定、简单但有效的规则或"钩子"策略。
- **核心能力**: 实现可插拔的、基于特定条件触发的交易逻辑。
- **文件**: `strategies/hook_trader.py`

## 决策支持角色

StockSelector（选股官）
- **定位**: 根据不同交易员的风格偏好，提供定制化的股票池服务。
- **核心能力**: 多维度股票筛选（基本面、技术面、市场情绪等），为每类交易员维护和动态调整专属股票池。
- **文件**: `strategies/stock_selector.py`

DoubleLayerArbitrator（双层仲裁器）
- **定位**: 系统的中央协调器，负责协调整个流程、解决冲突并做出最终的交易决策。
- **核心能力**:
  - **AI 智能体矩阵核心**: 作为系统的"中枢神经"，协调包括数据、分析、风控、执行在内的所有 AI 智能体的工作流。
  - **统一决策与执行**: 整合来自不同交易员和专家策略的意图，通过内置的 `Planner` 和 `Gate` 机制，形成最终的、无冲突的交易计划。
  - **集成功能**: 集成 `RebalancePolicy` 和 `Planner` 的功能。
  - **风险控制**: 内置 `Gate` 守门护栏机制，对交易信号进行三态（PASS/WARN/BLOCK）决策。
- **文件**: `strategies/double_layer_arbitration.py`

*   **Strategy Selector（策略选择器）**
- **定位**: 负责离线评估各类策略的历史表现，并为仲裁器提供决策依据。
- **核心能力**: 在多市场环境下进行策略性能评估，基于统计显著性进行策略比较。
- **文件**: `strategies/strategy_evaluator_selector.py`

## 信号处理与交易执行

SignalConverter（信号翻译官）
- **定位**: **[新设计]** 负责将策略层生成的抽象信号（如 `target_position`）转换为理想化的、无资金约束的交易订单列表。
- **核心能力**:
  - **关注点分离**: 只负责信号到订单的"翻译"，不关心现金、持仓等执行约束。
  - 对生成的订单进行排序（如卖单优先），为后续执行做准备。
- **文件**: `core/signal_to_order.py`

Planner（交易计划生成器）
- **定位**: 将理想的资产权重或信号转换为具体的交易计划。
- **核心能力**: 现金预算管理、资金分配、交易成本估算等。
- **集成方式**: 其核心逻辑内嵌于 `DoubleLayerArbitrator` 中。
- **文件**: `strategies/planner.py`

RebalancePolicy（再平衡策略）
- **定位**: 管理投资组合的动态再平衡逻辑。
- **核心能力**: 实现如"无人区"策略（No-Trade Band），避免频繁小额交易。
- **集成方式**: 其核心逻辑内嵌于 `DoubleLayerArbitrator` 中。
- **文件**: `strategies/rebalance_policy.py`

PaperTradingVenue（模拟交易所/执行者）
- **定位**: **[新设计]** 模拟真实的证券交易所，是所有交易订单的最终执行者。
- **核心能力**:
  - **真实约束校验**: 负责处理所有与现实世界相关的交易约束，如现金是否足够、T+1交易规则、涨跌停限制、最小交易单位等。
  - **智能资金管理**: 在执行批量订单时，采用"先卖后买"的逻辑，确保资金的有效利用。
  - **订单生命周期管理**: 模拟订单的创建、部分成交、完全成交或失败的全过程。
- **文件**: `core/execution/paper_trading.py`

## 风险管理角色

RiskManager（风险管理器）
- **定位**: 提供全局的、贯穿交易前后的投资组合风险管理服务。
- **核心能力**: 投资组合风险评估与控制、交易后风险检查、流动性风险管理等。
- **文件**: `strategies/risk/risk_manager.py`

Gate（守门护栏）
- **定位**: 实现硬性的风险红线和鲁棒性检查，是交易信号的最后一道防线。
- **核心能力**: 对信号进行PASS（通过）、WARN（降级通过）或BLOCK（阻止）的三态决策。
- **集成方式**: 与 `DoubleLayerArbitrator` 深度集成。
- **文件**: `core/gate.py` (注意: 此为设计文档路径，具体实现可能内嵌于仲裁器中)

## 分析与判断角色

MarketEnvJudge（市场环境判断）
- **定位**: 实时分析和判断当前市场的宏观状态（如牛市、熊市、震荡市）。
- **核心能力**: 为交易员和选股官提供决策所需的市场环境背景。
- **文件**: `strategies/market_env_judge.py`

NewsPolicyAnalyzer（新闻政策分析官）
- **定位**: 负责分析宏观新闻和行业政策对市场及个股的潜在影响。
- **核心能力**: 关键字识别、新闻情感分析、政策关联性判断。
- **文件**: `strategies/news_policy_analyzer.py`

FundamentalAnalyzer（基本面分析官）
- **定位**: 负责对上市公司进行深度基本面分析。
- **核心能力**: 分析财务指标、股东结构、估值水平等。
- **文件**: `strategies/fundamental_analyzer.py`

## 训练与优化角色

TrainingManager（训练管理器）
- **定位**: 统一管理和调度所有AI角色的模型训练流程。
- **核心能力**: 并行训练调度、资源分配、模型版本管理。
- **文件**: `strategies/training_manager.py`

EvolutionaryOptimizer（AI进化框架）
- **定位**: 支持策略的持续学习和进化优化。
- **核心能力**: 基于遗传算法或其它进化算法进行参数寻优。
- **文件**: `strategies/evolutionary_optimizer.py`

HyperparameterOptimizer（超参数优化器）
- **定位**: 提供自动化的模型超参数寻优工具。
- **核心能力**: 支持网格搜索、随机搜索、贝叶斯优化等多种采样器。
- **文件**: `strategies/hyperparameter_optimizer.py`

## 协作机制与回测引擎

各AI角色通过标准化的数据契约进行通信。由 `DoubleLayerArbitrator` 作为中央协调器，调度大部分决策流程。

BacktestEngine（回测引擎）
- **定位**: 整个交易系统的"演练场"，负责驱动历史数据，模拟和编排上述所有角色的协作流程，以评估策略的历史表现。
- **核心交互**: 在回测过程中，`BacktestEngine` 会调用 `PaperTradingVenue` 作为其核心的交易执行方，从而统一回测与未来模拟交易的环境。
- **文件**: `backtest/engine/backtest_engine.py`

## 手动配置

如果不使用Docker，请按照以下步骤配置环境：

### 1. 创建虚拟环境
```bash
# 使用Anaconda
conda create -n stock_trading python=3.9
conda activate stock_trading
# 安装依赖
pip install -r requirements.txt
```

### 2. 配置数据库
- 安装MongoDB并启动服务（默认端口27017）
- 安装Redis并启动服务（默认端口6379）

### 3. 配置API密钥
在`.env`文件中配置Tushare API密钥：
```
TUSHARE_TOKEN=your_tushare_token
```

## 自动更新机制

为了确保readme2.md中的目录结构与项目实际结构保持同步，我们提供了自动更新机制：

### 1. 手动更新
运行以下脚本可手动更新目录结构：
```bash
# Windows
scripts\update_readme2.bat

# Linux/MacOS 或直接运行Python脚本
python scripts/update_readme2.py
```

### 2. 定时自动更新
在Linux/MacOS系统中，可以通过cron设置定时任务实现自动更新：
```bash
# 设置每天凌晨2点自动更新
python scripts/update_readme2.py --setup-cron
```

### 3. 开发阶段更新
在项目开发过程中，建议在重要结构调整后手动运行更新脚本，确保文档与代码保持一致。
