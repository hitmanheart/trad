# QUANT系统 - 具有自进化能力的智能炒股分析决策系统

## 项目概述
本系统是一个集成了数据获取、处理、分析、策略回测、模拟交易和AI辅助功能于一体的综合性量化交易研究框架。旨在为策略研究员、数据分析师和个人投资者提供一个高效、灵活、可扩展的工具集，以支持从数据到决策的全流程。

## 开发环境设置
本项目采用 **Docker** 作为统一的开发和运行环境，确保在不同机器上获得一致的体验。

- **Docker 驱动**：所有开发、测试、运行任务均在 Docker 容器内执行。
- **服务依赖**：项目所需的 MongoDB 和 Redis 服务也通过 Docker Compose 进行管理。
- **服务启动**：项目依赖的服务通过 Docker Compose 进行管理。

### 快速启动
```bash
# 启动所有服务 (MongoDB, Redis, and the main application)
docker compose up -d
```

### 分钟级数据配置与使用（重要）
- 配置文件路径：config/minute_data_config.json（相对路径）
- 若文件不存在，DataLoader 将使用内置默认配置（启用标志为 False；支持频率包含 30min），可在代码中通过 _load_minute_config 打桩以便测试
- 启用示例：
  {
    "minute_data_settings": {
      "enabled": true,
      "default_frequency": "30min",
      "supported_frequencies": ["5min", "15min", "30min", "60min"]
    }
  }
- 数据源优先级（指数分钟）：Tushare > AkShare（Baostock 不提供分钟级）。用户显式传入 source 时将按照指定源尝试，但内部仍按上述优先级进行可用性判断与委托
- 建议：在无 Tushare Token 或权限不足时，默认走 AkShare 分支以保证可用性

### 数据源函数与字段映射对照表

为便于开发者快速了解不同数据源的API使用情况，以下为主要数据获取函数与字段映射：

#### Tushare 数据源
| 数据类型 | API方法 | 主要输出字段 | 映射后标准字段 |
|---------|---------|-------------|----------------|
| 股票日线 | `pro.daily()` | ts_code, trade_date, open, high, low, close, vol, amount | date, symbol, open, high, low, close, volume, amount |
| 指数日线 | `TushareLoader.load_index_daily()` | ts_code, trade_date, open, high, low, close, vol, amount | date, symbol, open, high, low, close, volume, amount |
| 分钟级K线 | `pro.minute_bar(freq='30min')` | ts_code, trade_time, open, high, low, close, vol, amount | date, symbol, open, high, low, close, volume, amount |

#### AkShare 数据源
| 数据类型 | API方法 | 主要输出字段 | 映射后标准字段 |
|---------|---------|-------------|----------------|
| 股票日线 | `ak.stock_zh_a_daily()` | 日期, 开盘, 收盘, 最高, 最低, 成交量, 成交额 | date, open, close, high, low, volume, amount |
| 指数日线 | `ak.index_zh_a_daily()` | 日期, 开盘, 收盘, 最高, 最低, 成交量, 成交额 | date, open, close, high, low, volume, amount |
| 股票分钟 | `ak.stock_zh_a_hist_min_em(period='30')` | 时间, 开盘, 收盘, 最高, 最低, 成交量, 成交额 | date, open, close, high, low, volume, amount |
| 指数分钟 | `ak.index_zh_a_hist_min_em(period='30')` | 时间, 开盘, 收盘, 最高, 最低, 成交量, 成交额 | date, open, close, high, low, volume, amount |

#### 重要说明
- 所有数据源的输出均通过 `DataSourceMapper` 映射到统一的标准字段格式
- 分钟级数据默认优先使用 Tushare `minute_bar` 接口，无权限时回退到 AkShare
- 字段映射定义位于：`data/data_mapper.py` 和 `data/sources/tushare/tushare_mapper.py`

### 项目结构特点
- 所有 `.bat` 脚本均通过 Docker 执行，无需本地 Python 环境。
- 支持 Windows (.bat) 和 Linux (.sh) 双平台
- 错误提示明确，缺少虚拟环境时自动引导用户运行 `setup_env.bat`

## 核心功能
1. **多策略集成**：稳健型、机会型和高频交易策略的有机结合
2. **风险控制**：动态风险评估、多级风险预算和自适应止损机制，已完成风险控制模块整合优化
3. **智能分析**：多维度市场分析、行业热点识别和个股基本面分析
4. **自进化机制**：基于强化学习和遗传算法的持续优化能力
5. **市场环境感知**：实时分析市场情绪、资金流向和行业热点
6. **模拟交易**：高仿真交易环境，验证决策有效性
7. **可视化分析**：交易信号、策略表现和资金流向的直观展示
8. **决策支持**：基于AI模型的买卖点推荐和仓位建议
9. **自动学习**：持续从历史数据和交易结果中学习优化
10. **容错机制**：系统级异常处理，确保在模型训练失败时仍能提供基础决策支持
11. **分钟级数据支持**：支持30min等频率的指数分钟级数据加载，含数据源优先级机制
12. **动态风险参数调整**：基于强化学习的风险参数优化与协同机制

## 自优化循环
本系统包含一个自优化循环，可以根据历史审计日志自动分析交易表现，并动态调整策略参数。

### 运行方式
通过以下命令在 Docker 容器内执行自优化脚本：

```bash
# 运行自优化流程
docker compose exec app python scripts/run_optimization.py
```

该脚本会：
1.  **分析反馈**：读取 `logs/audit` 目录下的审计日志，分析再平衡等操作的性能。
2.  **调整参数**：根据分析结果（如“过度反应”或“反应不足”），动态修改 `config/adjustment_rules.json` 中的策略参数。
3.  **持久化规则**：将更新后的规则保存回文件，供后续交易决策使用。



# 项目待办项

根据最小依赖、最少BUG、最大收获和重要性原则，结合架构优化和避免重复开发的需求，后续开发建议优先级排序如下：

### 策略与信号优化
- ✅ 优化 `filter_junk_stocks` 方法：重构了过滤逻辑，提升了性能和可读性，并补充了单元测试。

0 - 工程基础稳固 🚨

0.1 ✅ 自动化交易会话机制

工作项：
3.1.1.  ✅ 会话ID生成: 设计并实现一个全局唯一的ID生成机制（如 `trace_id` 或 `run_id`），用于标识每一次独立的自动化运行
2. ✅ 会话上下文: 定义会话上下文（`TradingSession`），包含会话ID、启动时间、触发类型（定时/手动）、决策频率（日频/15分钟）等关键信息
3. ✅ 上下文传递: 将会话上下文注入到整个决策链路中，从数据加载、信号生成、风险控制到最终的执行记录，确保所有环节的日志和数据都能通过会话ID关联
4. 🚧 状态管理: [可选，二期实现] 基于会话实现简单的状态管理，记录关键步骤的成功/失败状态，为后续的断点续传或失败重试提供基础（已通过日志记录初步实现）

验收标准：
- ✅ 系统能够为每次自动化运行生成并使用唯一的会话ID
- ✅ 所有相关的日志（Info/Warning/Error）都必须包含当前会话的ID
- ✅ 可以通过会话ID，从日志系统中筛选出某次特定运行的完整链路日志
- ✅ 代码实现简洁，对现有逻辑的侵入性低，主要通过上下文传递实现

0.2 ✅ 数据缓存系统完善

工作项：
3.2.1.  ✅ 完善 data/data_cache.py 核心方法实现（get、put、invalidate、清理策略）
2. ✅ 内存MemoryCache + Redis + MongoDB 三层缓存架构，支持TTL过期时间与容量限制
3. ✅ 缓存键命名规范（MD5散列键），避免冲突
4. ✅ 命中率监控与基准测试，CacheMetrics 提供性能指标统计
5. ✅ 异常场景处理（缓存服务不可用时的降级策略）
6. ✅ 为DataCache补齐简单KV接口（get/set/delete/clear_kv），保持原有API兼容
7. ✅ 预置业务适配层（StockDataCache、NewsDataCache、UnifiedBusinessCache）
8）   ✅ 过期清理逻辑、MongoCache初始化参数、MemoryCache TTL支持已修复
9）   ✅ 业务缓存默认策略已修正：prefer="kv"，dual_write="kv_then_legacy"

验收标准：
- ✅ 基础架构就位，DataSourceManager的KV调用点正常工作，所有缓存测试通过

【存储设计（Memory + Redis + MongoDB 三级架构）】
- 架构：L0 MemoryCache（内存层，支持TTL） -> L1 Redis（热点缓存） -> L2 MongoDB（结构化持久层）；本地仍保留传统缓存接口做降级回退。
- 接入点：DataCache 直接管理三层缓存实例（MemoryCache/RedisCache/MongoCache），优先从内存读，未命中则依次访问Redis、MongoDB，并自动回填上层。
- 配置来源：统一配置管理器已提供 mongo.host/port/db/username/password、redis.host/port/db/password，支持 .env 或 config/config.json，遵循"相对路径优先 + 本地虚拟环境"策略。
- 键名规范：业务适配层统一生成 KV 业务键（版本化 + 命名空间），最终写入层时附加前缀：trad:kv:{...}；避免跨项目冲突。
- TTL 策略：
  • 股票/指数：1 天；财务/元数据：7 天；新闻：3 天（可在 config 中覆盖）；
  • MemoryCache/Redis 默认 TTL=3600s（1 小时），MongoDB 可选TTL（可按业务传入覆盖）。
- MongoDB 存储模型：单集合 cache，字段 {key:string, value:bytes(pickle), expiry:epoch, updated_at:datetime}，索引：key 唯一、expiry TTL（expireAfterSeconds=0）   。
- 业务适配：UnifiedBusinessCache 聚合 StockDataCache/NewsDataCache，读：prefer="kv" 时先查 KV，miss 则走传统缓存并回填；写：支持 dual_write="kv_then_legacy"。
- 降级策略：当 Redis 或 MongoDB 不可用时打印告警并自动跳过层，保持系统可用；清理/统计指标对不可用层安全兼容。
- 依赖安装统一通过 `docker compose build` 管理，无需手动创建虚拟环境。

【关键约定】
- 绝不在代码中硬编码绝对路径（测试临时文件除外），所有路径通过配置或相对路径传入。
- 不在日志中输出敏感信息（如数据库密码）。
- 所有新增依赖已在 requirements.txt 声明：pymongo、redis。
- 执行前置：首次运行建议通过 tools/check_services.py 或 dashboard 健康检查确保 Mongo 与 Redis 正常。

________________________________________
0.3 统一配置管理【✅ 已完成】
目标：将散落在各处的 `config.json` 和硬编码配置，统一收归 `ConfigManager` 管理，实现单点入口、强类型访问和环境隔离。
工作项：
3.1.3.1.1.  	✅ `run_strategy.py` 严格模式下的本地 `config/config.json` 读取为统一配置入口。
3.1.2.  	✅ `quant_cli.py` 中 `load_service_config` 的本地读取为统一配置入口。
3.1.3.  	✅ `run_tushare_explorer.py` 接入统一配置。
4. .	✅ `data_provider.py` 接入统一配置。
5. .	✅ `risk_manager.py` 接入统一配置，并移除旧的 `config` 字典传参。
验收标准：✅ 所有核心模块均从 `ConfigManager` 获取配置，代码中无本地文件读取，单元测试通过。
________________________________________
0.4 数据质量基线治理【✅ 已完成】
目标：缺失值/异常值/重复/时间边界统一处理策略与实现；为 MarketEnvJudge/训练/回测输出"质量报告"。

工作项：
0.4.1.  ✅ 完善 data/clean_transform.py 和 data_processor.py 中的空实现方法；实现缺失值/异常值/去重/时间边界等算法。
0.4.2.  ✅ 统一缺失值处理策略（前向填充/插值/剔除等，支持 per-column 覆盖），通过 ConfigManager 配置化管理。
0.4.3.  ✅ 实现异常值检测与处理（zscore/IQR/分位数），支持 winsorize/clip/interpolate_ts 等处置方式，时间序列异常额外处理。
0.4.4.  ✅ 实现重复数据识别与去重（按 symbol/date，支持时间容忍秒数），时间边界检查（严格单调 + embargo_days），防止数据泄漏。
0.4.5.  ✅ 生成数据质量报告（缺失率、异常率、覆盖度、直方统计等），支持 JSON 格式，落地 data_cache/quality_reports/。
0.4.6.  ✅ 实现告警与不中断机制：出现严重问题时触发 WARN/ERROR 日志，进入保守回退策略（如缩窗口/低频退化），但保证产出可用数据。
0.4.7.  ⚠️ 在报告中写入性能指标（latency、内存占用），保证单批处理平均耗时 ≤150ms、1万行级别 ≤300ms。(注：性能部分尚未严格测试)
0.4.8.  ✅ 编写单测矩阵（pytest ≥12 条），覆盖缺失/异常/去重/时间边界/不同频率/性能等场景，确保 coverage ≥80%。
0.4.9.  ✅ 新增 config/data_quality.example.json，演示不同环境（dev/staging/prod）阈值覆盖；更新 README。
0.4.10. ✅ 质量报告可选支持 Streamlit 可视化（表格 + 分布直方），不依赖重量级库。

验收标准：
配置走 ConfigManager，不允许硬编码；切换环境变量可触发阈值差
________________________________________
0.5 工具链统一与静态检查治理（Docker 版）【✅ 已完成】
目标：保证开发/CI/CD 链路环境绝对一致，消除本地与远程的差异，避免低级错误中断。

工作项：
0.5.1.  ✅ 创建统一开发脚本: 创建统一开发脚本 `scripts/dev.sh`，在 Docker 容器内执行，集成代码格式化 (`ruff format`)、静态检查 (`ruff check --fix`) 和单元测试 (`pytest`)，作为本地开发和 CI 的唯一入口。
0.5.2.  ✅ 建立 Ruff 基线并增量改进: 已生成初始的 Ruff 问题基线 `ruff_baseline.txt`，CI 规则设定为不允许引入新的问题，现有问题则逐步修复。
0.5.3.  ✅ 统一本地与 CI 的检查环境: 将 `pre-commit` 的核心检查逻辑整合进 `scripts/dev.sh`，本地和 CI 都通过 Docker 调用此脚本，根除环境不一致的问题。
0.5.4.  ✅ 务实地引入 Mypy: 保留 Mypy，但初期仅针对关键接口进行检查，并配置为非阻塞的警告模式。

验收标准：
- 本地开发与 CI 均通过 `docker compose exec app sh scripts/dev.sh` 执行检查；
- Ruff 新增问题为 0（基线问题允许存在）；
- Mypy 作为警告存在，不阻塞合并；
- 最小回测样例能跑通。

________________________________________
0.6 基础交易员抽象完善 ✅

工作项：
0.6.1.  ✅ 强化决策模板: 重构 `BaseTrader` 以实现模板方法模式，引入 `_validate_data`, `_core_decision_logic`, `_pre_decision_hooks`, `_post_decision_hooks`, `_update_state`, `_log_metrics` 和 `_handle_error` 等钩子方法
0.6.2.  ✅ 精细化状态管理: 为 `BaseTrader` 引入 `TraderStatus` 枚举（`CREATED`, `INITIALIZED`, `RUNNING`, `STOPPED`, `ERROR`），并实现严格的状态转换逻辑
0.6.3.  ✅ 增强异常处理: 在 `core/exceptions.py` 中添加具体异常，并在 `BaseTrader` 中集成，以提供更清晰的错误反馈
0.6.4.  ✅ 实现示例交易员: 创建 `HookTrader` 作为 `BaseTrader` 的子类，演示如何利用钩子函数实现具体的交易逻辑和数据验证
0.6.5.  ✅ 完善单元测试: 为 `BaseTrader` 的状态管理、异常处理以及 `HookTrader` 的功能编写了全面的单元测试

验收标准：
- ✅ 子类在缺实现/异常时不崩溃，返回空决策并有 WARN
- ✅ 仅含最小必需列的数据能跑通最小回测样例；非单调时间自动修复一次且 WARN
- ✅ get_metrics() 可读到 fallbacks/errors/last_latency_ms
- ✅ 状态在首次决策后为 RUNNING，异常时转 ERROR；shutdown() 后为 STOPPED

________________________________________
0.7 AI 交易员架构重构 ✅

目标：将基于强化学习的AI交易员（`StableTrader`, `OpportunisticTrader`, `TrendTrader`, `ExplorerTrader`）统一重构，使其继承自新的 `BaseEnvTrader` 基类，实现统一的训练、预测、评估和模型管理流程。

核心设计：
1.  `BaseEnvTrader` 基类:
    -   职责: 提供AI交易员的通用接口和骨架实现，封装了与 `gym.Env` 环境交互、模型训练（`train`）、预测（`predict`）、信号生成（`generate_trading_signals`）、模型保存（`save_model`）和加载（`load_model`）的通用逻辑。
    -   核心方法:
        -   `_create_environment()`: 抽象方法，由子类实现，用于创建具体的 `gym.Env` 交易环境。
        -   `train()`: 训练模型。
        -   `predict()`: 使用模型进行预测。
        -   `generate_trading_signals()`: 生成交易信号。
        -   `save_model()` / `load_model()`: 统一的模型持久化和加载。
        -   `evaluate()`: 评估模型性能。

2.  AI 交易员子类:
    -   `StableTrader`: 使用 PPO 算法，追求稳定收益。
    -   `OpportunisticTrader`: 使用 A2C 算法，捕捉市场机会。
    -   `TrendTrader`: 结合 ConvLSTM 和 PPO/SAC，进行趋势判断。
    -   `ExplorerTrader`: 使用 SAC 算法，进行探索性交易。
    -   实现: 每个子类负责定义自己的 `TradingEnv`（交易环境）和模型结构，并实现 `_create_environment` 方法。

重构收益:
-   统一接口: 所有AI交易员遵循相同的设计范式，简化了调用和集成。
-   代码复用: 将通用逻辑上移至 `BaseEnvTrader`，减少了子类中的重复代码。
-   可扩展性: 新增AI交易员只需继承 `BaseEnvTrader` 并实现少量核心方法，开发效率更高。
-   可维护性: 结构更清晰，职责更明确，便于后续的维护和优化。

________________________________________
0.8 数据增量更新增强包【✅ 已完成基础版】
目标：提供可恢复的增量数据更新，支持断点续传、细粒度进度与定时调度，保障长任务"可观测、可恢复、可持续运行"。
工作项：
0.8.1.  	✅ 断点续传：在 DataSourceManager 中保存/恢复断点（按"股票 × 交易日区间"任务级），支持断点TTL（默认7天，可配置），软删除与覆盖写入。
0.8.2.  	✅ 进度可视化：SystemStatus 汇总数据加载/回测/训练进度；UI 主界面展示阶段性消息与百分比，训练/回测亦复用同一进度模型。
0.8.3.  	✅ 定时调度：引入 APScheduler 后台调度器，支持按天/周定时执行增量更新，亦支持手动触发与安全停机。
0.8.4. .	✅ 增量执行引擎：data/data_loader.py 启动增量更新线程，任务拆分并发执行，失败重试与幂等保护；执行完成自动清理断点并落盘状态。
0.8.5. .	✅ 统一日志与告警：关键阶段打印断点保存/恢复、任务跳过/继续、完成统计与异常重试信息。
验收标准：
- ✅ 手动/定时均可触发增量更新；
- ✅ 进度实时可见（系统状态页/控制台日志）；
- ✅ 运行中断后可在同一窗口恢复，无重复计算与数据污染。
已知限制：
- 断点粒度为"任务级"，未覆盖更细粒度（子日/分片），后续在性能与复杂度评估后再细化；
- TTL 与版本化：断点属 meta 数据，默认 TTL=7 天，跨版本升级需手动清理旧断点；
- 行情数据 KV 化未全覆盖：部分传统缓存路径尚未双写，待 L0.2 完成后统一；
- 端到端自检：待补充"增量→断点→恢复→完成"的 E2E 测试用例。

1. 容错架构升级：
- 管道就绪机制：引入 is_daily_pipeline_ready 与 is_fifteen_min_pipeline_ready 标志，用于指示"数据清洗与特征管道已就绪、可生成信号"
- 异常处理强化：训练失败时仅设置 pipeline_ready=True，不再设置错误的 transformer_trained 状态
- 信号回退策略：在 generate_15min_signals 中增加规则回退路径，当 transformer 模型不可用时基于 RSI、市场广度、波动率生成保守信号

2. 数据处理优化：
- 集中化处理：将15分钟数据的 ts_code 和 amount 缺省值处理逻辑集中到 data_processor.py，避免策略层重复代码和 pandas SettingWithCopyWarning
- 分钟级数据支持：数据源优先级按照 Tushare > AkShare 的顺序委托，支持30min等频率的指数分钟级数据加载
- 字段标准化：standard_fields.get_index_data_fields 现包含价格字段 + 成交量/成交额（volume/amount），不再拒绝分钟级指数的量能列

3. 质量保证与测试：
- 稳定性修复：修复了analyze_strategy_performance_correlation方法中的缩进错误和重复代码块
- 数据校验：确保方法检查必要的列是否存在，并返回有意义的错误信息
- 单元测试：新增 tests/test_data_loader.py 中 test_index_minute_30min_priority 与 test_index_minute_akshare_fallback，覆盖 Tushare 优先与 AkShare 回退路径

配置管理：
- 配置策略：config/minute_data_config.json 控制是否启用与默认 frequency（建议 30min），文件缺失时使用内置默认（enabled=false，包含支持频率清单）
- 兼容性说明：日线指数数据不要求 volume/amount，现有校验逻辑为"实际字段 ⊆ 期望字段"，因此不受影响

市场环境组件库 (strategies/market_env_components/)：
- analysis.py (7.1KB): 概念板块热度分析、趋势预测和市场环境类型概率分布分析模块。支持热度评分计算（涨跌幅+成交量权重）、MACD技术指标趋势判断、市场环境概率分布计算
- datasets.py (1.8KB): 数据集管理工具，为市场环境判断提供数据集创建和管理功能
- kmeans_utils.py (3.2KB): KMeans聚类工具库，为市场状态聚类分析提供支持，包含数据预处理和聚类结果分析功能


已完成的工作：
- 创建了 SectorRotationAnalyzer 类，实现了板块收益率计算、波动率计算、相对强度分析、热点捕捉与衰减机制
________________________________________
1. 主链路 L1（核心 SSOT 模块）
1.1 评估统一库 (SSOT-Evaluation) 【✅ 已完成】
目标：唯一评估指标与时间序列切分库，消除评估口径不一致。
工作项：
- ✅ 收益/风险/交易效率/市场相关性指标统一实现（Sharpe、Sortino、Calmar、Omega、信息比率、Beta、Alpha、最大回撤、CVaR、VaR、Turnover 等）。
- ✅ 标准化时间切分（Purged Walk-Forward、滚动窗口回测、扩张窗口回测），含 embargo 机制。
- ✅ 显著性检验（t-test、F 检验、Wilcoxon、相关性检验、分布检验等）。
- ✅ 动态权重多因子奖励机制（可配置权重）。
- ✅ Markdown/HTML 报告生成器，嵌图和指标可视化。
________________________________________
1.2 参数搜索入口 (SSOT-HPO) 【✅ 已完成】
目标：统一参数搜索接口，集中管理优化过程。
工作项：
- ✅ 基于 Optuna 的主搜索框架，支持 SQLite Study 持久化。
- ✅ 插件化采样器（进化优化、网格、随机搜索）。
- ✅ RL 超参数统一通过该入口优化。
- ✅ 集成评估统一库，确保指标一致性。
________________________________________
1.3 组合/风控口令 (SSOT-Risk) 【✅ 已完成】
目标：统一组合与风险控制接口，避免多头指挥。
工作项：
- ✅ 风险硬线检查（MDD、VaR/CVaR、单票集中度、波动率目标）。
- ✅ 自动调整机制（超限时等比缩放、剔除超限仓位）。
- ✅ 环境-阈值映射 (ETM)：唯一入口，动态缩放风险阈值（规则/轻量 ML/RL），默认规则模式。
- ✅ 总量约束：牛市 + 强板块叠加时放宽不超过 1.0 上限。
________________________________________
1.4 市场环境判断 (MarketEnvJudge) 【✅ 核心功能已完成】
目标：基于 ML 的市场环境识别，并为选股与交易员直接提供板块轮动与热点信息。

核心实现架构：
- ✅ 双模型架构：KMeans + TimeSeriesTransformer组合，提供robust的市场状态识别
- ✅ 双频率支持：同时支持日线和15分钟级别的环境判断，满足不同交易节奏需求
- ✅ 板块分析引擎：实现板块强弱分析、热点捕捉与衰减机制，生成热点板块及成分股清单
- ✅ 容错架构：引入pipeline_ready机制和信号回退策略，确保系统在异常情况下仍能提供可用输出
- ✅ 策略表现分析：支持策略表现与市场环境的相关性分析，为策略优化提供数据支撑
- ✅ 模型版本化：完整的模型保存/加载和版本化管理机制
- ✅ 时间边界强化：防数据泄漏机制确保模型训练的可靠性

技术特色：
- 🔧 管道就绪标志：is_daily_pipeline_ready / is_fifteen_min_pipeline_ready
- 🔙 智能回退策略：基于RSI、市场广度、Parkinson波动率的保守信号生成
- 📈 状态转换矩阵：动态计算市场状态转换概率
- 🎛️ 多维度特征：集成宏观经济、行业数据、概念板块热度等
- 📊 推送机制：向选股官和趋势型交易员推送热点与板块信息，支持15分钟+日频

市场环境状态识别：
- ✅ 环境定义：已定义趋势、震荡、高/低波动率等市场环境状态
- ✅ 实时识别：模型能稳定输出当前日期对应的环境状态标签，包含regime_tag、confidence、vol_state
- ✅ 分环境绩效：支持SSOT评估系统中的分Regime绩效切片分析

架构升级与优化：

1. 容错架构升级：
- 管道就绪机制：引入 is_daily_pipeline_ready 与 is_fifteen_min_pipeline_ready 标志，用于指示"数据清洗与特征管道已就绪、可生成信号"
- 异常处理强化：训练失败时仅设置 pipeline_ready=True，不再设置错误的 transformer_trained 状态
- 信号回退策略：在 generate_15min_signals 中增加规则回退路径，当 transformer 模型不可用时基于 RSI、市场广度、波动率生成保守信号

2. 数据处理优化：
- 集中化处理：将15分钟数据的 ts_code 和 amount 缺省值处理逻辑集中到 data_processor.py，避免策略层重复代码和 pandas SettingWithCopyWarning
- 分钟级数据支持：数据源优先级按照 Tushare > AkShare 的顺序委托，支持30min等频率的指数分钟级数据加载
- 字段标准化：standard_fields.get_index_data_fields 现包含价格字段 + 成交量/成交额（volume/amount），不再拒绝分钟级指数的量能列

3. 质量保证与测试：
- 稳定性修复：修复了analyze_strategy_performance_correlation方法中的缩进错误和重复代码块
- 数据校验：确保方法检查必要的列是否存在，并返回有意义的错误信息
- 单元测试：新增 tests/test_data_loader.py 中 test_index_minute_30min_priority 与 test_index_minute_akshare_fallback，覆盖 Tushare 优先与 AkShare 回退路径

配置管理：
- 配置策略：config/minute_data_config.json 控制是否启用与默认 frequency（建议 30min），文件缺失时使用内置默认（enabled=false，包含支持频率清单）
- 兼容性说明：日线指数数据不要求 volume/amount，现有校验逻辑为"实际字段 ⊆ 期望字段"，因此不受影响

市场环境组件库 (strategies/market_env_components/)：
- analysis.py (7.1KB): 概念板块热度分析、趋势预测和市场环境类型概率分布分析模块。支持热度评分计算（涨跌幅+成交量权重）、MACD技术指标趋势判断、市场环境概率分布计算
- datasets.py (1.8KB): 数据集管理工具，为市场环境判断提供数据集创建和管理功能
- kmeans_utils.py (3.2KB): KMeans聚类工具库，为市场状态聚类分析提供支持，包含数据预处理和聚类结果分析功能

已完成的工作：
- 创建了 SectorRotationAnalyzer 类，实现了板块收益率计算、波动率计算、相对强度分析、热点捕捉与衰减机制
________________________________________
2. 主链路 L2（端到端自动化 & 执行闭环）
2.0 合规与治理前置（L1 - 核心能力）【✅ 已完成】
目标：建立可信、可追溯、可审计的决策链路，为后续的"策略自进化"与"合规报告"打下坚实基础。
工作项：
1. ✅ 数据溯源与版本化:
    - ✅ 日志系统集成: 在日志（特别是决策和交易执行日志）中自动注入当前代码的 Git Commit Hash。
    - ✅ 数据缓存集成: 在缓存数据的元信息中，增加生成该缓存时代码的 Git Commit Hash。
    - ✅ 评估报告集成: 在 `ssot_evaluator.py` 生成的评估报告中，明确包含代码版本（Git Commit Hash）和报告生成时间。
2. ✅ 配置/模型版本管理:
    - ✅ 统一配置版本化: 在 `ConfigManager` 保存的配置文件中，自动加入 Git Commit Hash，确保每一份配置都能追溯到代码版本。
    - ✅ 模型版本化管理: 完成对 `trader_stable.py`、`trader_trend.py`、`trader_opportunistic.py`、`evolutionary_optimizer.py` 和 `hyperparameter_optimizer.py` 的改造，实现模型和参数文件的版本化管理，自动记录 Git Commit Hash 和时间戳。
3. ✅ 关键输入校验与预警: (已完成)
    - P0: 梳理与增强
        - [X] 梳理 `data` 目录下现有的数据质量检查工具 (`quality_report.py`, `outlier_detector.py`, `missing_value_handler.py`) 的功能与覆盖范围。
        - [X] 制定一套统一的数据校验接口规范，适用于不同类型的数据源（行情、财务、资金流等）。
    - P1: 集成与应用
        - [X] 将统一的校验机制集成到核心数据加载流程 `data_loader.py` 中。
        - [X] 建立初步的预警机制，在数据加载失败或质量存疑时，在日志中输出明确的 `[QUALITY_WARNING]` 或 `[QUALITY_ERROR]` 标记。
4. ✅ 决策可复现性增强: (已完成)
    - P0: 基础建设
        - [X] 引入专门的决策日志模块，用于结构化地记录每次决策的关键上下文（输入数据摘要、参数、模型版本、代码版本）。
        - [X] 全面检查并固定代码中所有随机数生成器的种子（`numpy`, `random`等），确保算法的确定性。
    - P1: 验证与追溯
        - [X] 建立一个可根据决策日志ID，精确复现某次历史决策过程的验证脚本。
________________________________________
2.1 执行感知仲裁（EAA 模式）【✅ 已完成并测试通过，集成到DoubleLayerArbitrator】
目标：将理想权重转换为可执行订单，集成到 DoubleLayerArbitrator 内部，并引入资金管理动态博弈能力。
工作项：
2.1.1. .	✅ 内嵌 RebalancePolicy（No-Trade Band、健康评分卖出、价值评分买入、资金管理动态博弈参数：根据信号强弱和风险状态动态调整仓位比例）。
2.1.2. .	✅ 内嵌 Planner（现金预算、买入裁剪、比例缩放、执行批次）。
2.1.3. .	✅ 生成纸面订单（pre_orders）与执行权重，事前通过 risk_manager 硬线检查。
已完成集成：
- RebalancePolicy 和 Planner 已集成到 DoubleLayerArbitrator 类中
- 交易信号生成流程已更新，包含再平衡检查和交易计划生成
________________________________________
2.2 核心交易系统重构 (模拟盘)
核心理念: 从"用回测验证策略"转向"为AI训练和进化打造高保真环境"。回测与模拟交易不再是两个独立的环节，而是统一的、事件驱动的执行核心在不同数据源（历史/实时）下的两种应用模式。这确保了从策略研究、AI训练到模拟交易全流程的逻辑一致性与环境统一性。

目标: 构建一个以事件驱动为核心、精确模拟市场规则的 `PaperTradingVenue`。它既是高精度回测的执行引擎，也是模拟交易的撮合场所，为AI策略的训练、评估和自进化提供统一、可信的沙盒环境。所有绩效评估，其成本、滑点、成交约束等，均必须以本模块的撮合结果为准绳。

架构设计原则:
*   回测 (Backtesting): 目标是验证策略有效性。使用静态历史数据流，以最快速度完成对策略的评估。
*   模拟执行 (Simulated Execution): 目标是验证策略实现与执行逻辑的正确性。必须采用事件驱动模式，模拟真实市场的动态数据流（未来可对接实时行情），精确模拟订单生命周期、交易规则和资金变化。
*   统一执行核心: `PaperTradingVenue` 作为统一的事件驱动执行核心，同时服务于高精度回测和模拟交易。`BacktestEngine` 将被改造，全面采用事件驱动模式，调用 `PaperTradingVenue` 进行撮合。

AI训练周期理念:
*   长期训练 (3-5年): 用于学习市场长期不变的规律（如价值回归、行业轮动），确保策略的稳健性和泛化能力。
*   短期训练 (5-20个交易日，每周学习): 用于模型快速适应近期的市场风格和波动特征。系统将支持基于短期数据进行每周的模型微调或重新训练。

工作项:
2.2.1.  ✅ 定义统一交易接口 (IExecution):
    *   在 `core/execution/i_execution.py` 中定义统一的交易接口 `IExecution`，支持事件驱动的交互模式，作为模拟盘与未来实盘的统一契约。
    *   接口应包含 `send_order`, `cancel_order`, `get_order_status`, `get_positions`, `get_account_balance` 等核心方法。
    *   验收标准: 接口定义清晰，有完整的文档注释。
    *   【口径声明】: 本接口是所有交易行为（回测、模拟、实盘）的统一抽象。
    *   【依赖/产出】: 消费：订单对象 `Order`；产出：成交回报 `Trade`、持仓快照 `Portfolio`。

2.2.2.  ✅ 重构 SimulationEngine 为 PaperTradingVenue:
    *   在 `core/execution/paper_trading.py` 中创建 `PaperTradingVenue` 类，实现 `IExecution` 接口。
    *   核心职责: 精确模拟A股市场的交易规则和订单撮合行为。
    *   集成A股交易规则:
        *   T+1 规则: 严格执行，当日买入的股票次日才能卖出。在持仓信息中增加可卖数量 `available_quantity` 字段。
        *   涨跌停限制: 生成订单时，价格不得高于涨停价或低于跌停价。
        *   最小交易单位: 确保所有买入订单数量为100股的整数倍。
    *   验收标准: `PaperTradingVenue` 完整实现接口；单元测试覆盖所有A股交易规则场景，确保交易行为合规。
    *   【口径声明】: 规则引擎约束对撮合先验与上线执行口径一致生效。
    *   【完成判定】: 单测覆盖 T+1/涨跌停/最小单位；违规下单被拒且写入审计理由。

2.2.3.  ✅ 实现可插拔的成本与滑点模型:
    *   在 `core/execution/fee_model.py` 和 `core/execution/slippage_model.py` 中设计并实现可插拔的成本和滑点模型。
    *   交易成本: 实现精确的成本模型，包含手续费（佣金，含最低收费）和印花税（仅卖出时收取）。
    *   滑点模型: 实现可配置的滑点模型，支持固定值、百分比或基于交易量和波动率的动态模型。
    *   验收标准: 回测及模拟交易的成交记录能精确反映所有成本和滑点影响。
    *   【口径声明】: 成本/滑点用于计算成本后收益，作为评估与训练奖励的一部分。
    *   【完成判定】: Backtest/Sim 报告使用的成本数据与 ExecLog 对齐；无"零成本/经验值"影子口径。

2.2.4.  ✅ 实现完整的订单生命周期与资金管理:
    *   在 `PaperTradingVenue` 中模拟订单的完整撮合过程，支持 `submitted`, `filled`, `partially_filled`, `cancelled` 等状态。
    *   精确管理账户资金，包括总资产、持仓市值、冻结金额和可用现金。下单时冻结资金，成交或取消后更新。
    *   验收标准: 订单状态流转符合预期，资金和持仓在订单生命周期各阶段计算准确无误。
    *   【口径声明】: 订单状态与资金冻结/解冻流程是奖励口径的一部分。
    *   【完成判定】: 不同状态转移均有审计记录；PnL 计算以撮合结果为准。

2.2.5.  ✅ 实现信号到订单的转换逻辑:
    *   开发一个独立的组件（如 `SignalToOrderConverter`），负责将策略层生成的 `target_position` 目标仓位，与当前持仓进行对比，生成具体的买卖订单列表 `Order`。
    *   实现状态: 该功能已在 `DoubleLayerArbitrator` 的 `generate_trading_signals` 方法中，通过内嵌的 `Planner` 实现。`Planner` 会根据 `RebalancePolicy` 的结果，将理想仓位转换为具体的订单请求列表 `OrderRequest`。
    *   验收标准: 能够根据调仓需求，正确生成原子性的订单列表。
    *   【口径声明】: Gate 三态与再平衡降级仅在仲裁链路生效，此处只负责把 `target_position` → 原子订单。
    *   【完成判定】: `ExecutionPlan` 经过 Gate/Risk 审核时能看到 PASS/WARN/BLOCK 与 `degrade_policy` 记录。

2.2.6.  ✅ (升级) 策略自动评估工作流 (Strategy Auto-Evaluation Pipeline):
2.2.7.  ✅ 回测引擎重构 (BacktestEngine):

    *   目标: 打造一个全新的、事件驱动的、高保真度的回测引擎，替代旧的基于 `vectorized backtesting` 的简单实现。
    *   核心特性:
        *   事件驱动架构: 基于队列 (Queue) 和事件循环 (Event Loop)，模拟真实交易环境中的时间流逝和信息流动（如 `MarketEvent`, `SignalEvent`, `OrderEvent`, `FillEvent`）。
        *   高保真度: 精确处理订单撮合、交易成本（滑点、佣金）、分红送股等市场微观结构细节。
        *   可扩展性: 允许轻松接入不同的数据源 (Data Handler)、策略 (Strategy)、组合管理器 (Portfolio Manager) 和执行处理器 (Execution Handler)。
        *   性能分析: 内置丰富的性能指标计算，如 Sharpe Ratio, Max Drawdown, Calmar Ratio 等，并支持与 `pyfolio` 集成生成可视化报告。
    *   验收标准: 新引擎能够复现至少一个历史策略的交易过程，且回测结果与旧引擎在核心指标上的一致性在预期误差范围内。
    *   实现状态: 已完成核心重构，将原有的向量化回测逻辑替换为事件驱动模型。修复了 `test_full_canary_workflow` 中的 `AssertionError`，确保了即使在没有交易信号的情况下，投资组合的历史状态也能被正确记录。所有相关测试已通过。
    *   核心理念: 将 `quant_cli.py` 中的 `evaluate` 命令升级为标准化的六阶段自动化评估流水线，实现从参数动态调整到策略验证、归因的完整闭环。
    *   流水线阶段:
        *   阶段零：✅ 动态参数自适应调整
            *   目标: 根据当前市场环境，动态调整策略参数。
            *   动作: 调用 `DynamicParameterAdjuster`。
            *   通过标准: 成功获取调整后的参数。
        *   阶段一：✅ 可行性快筛 (标准事件驱动回测)
            *   目标: 快速淘汰明显无效的策略。
            *   动作: 调用标准事件驱动回测 (`run_backtest_event_driven`)。
            *   通过标准: 总回报为正。
        *   阶段二：✅ 稳健性压力测试 (多场景)
            *   目标: 检验策略在不同市场阶段的一致性。
            *   动作: 调用滚动回测 (`run_rolling_backtest`)。
            *   通过标准: 滚动回测一致性评分 > 0.6 (可配置)。
        *   阶段三：✅ 潜力挖掘与参数寻优 (HPO)
            *   目标: 寻找策略的最佳参数组合。
            *   动作: 调用超参数优化模块 (`run_hyperparameter_optimization`)。
            *   通过标准: 找到一组优于基准参数的配置。
        *   阶段四：✅ 最终验证 (标准事件驱动回测)
            *   目标: 使用优化后的最佳参数进行最终的样本外验证。
            *   动作: 使用最优参数再次调用标准事件驱动回测。
            *   通过标准: 关键绩效指标（如Sharpe、Calmar）满足预设要求。
        *   阶段五：✅ 决策-性能归因分析 (SSOT评估)
            *   目标: 对策略决策进行归因分析，评估其有效性。
            *   动作: 调用 `PerformanceAnalyzer`。
            *   通过标准: 成功生成归因报告。
    *   验收标准: `quant_cli.py` 的 `evaluate` 命令能够自动按顺序执行上述流水线，并根据每阶段的结果决定是否进入下一阶段。

## 2.3 HPO -> 统一评估 -> 自动选择 -> 灰度上线主链路

目标: 建立一套从策略优化、评估、选择到上线的自动化、标准化流程，实现策略的快速迭代和闭环验证。

工作项:
2.3.1.  ✅ 策略抽象与融合:
    *   策略抽象: 定义统一的策略接口 `BaseStrategy`，所有策略需实现 `initialize` 和 `decide` 方法。`initialize` 负责加载模型和数据，`decide` 负责生成交易决策。
    *   策略与标的分离: 策略实现应保持纯粹，不直接依赖或硬编码特定的股票列表。标的（symbols）在 `StrategyManager` 中通过配置动态分配给策略实例。
    *   决策融合机制: `StrategyManager` 实现 `fuse_decisions` 方法，根据为每个策略分配的权重（`weight`）和负责的标的（`symbols`），对多个策略的 `target_position` 进行加权融合，生成最终的交易信号。
    *   验收标准: 所有策略遵循 `BaseStrategy` 接口。可通过配置文件灵活组合不同策略，并为每个策略分配不同的标的和权重。融合逻辑在单元测试中得到充分验证。
    *   [口径声明]: 融合后的绩效只消费 SSOT 输出（含成本后/分 Regime/稳定性画像）。
    *   [依赖/产出]: 消费：各策略的 `Decision`（含 `target_position`）、策略配置（权重、标的）；产出：融合后的 `Decision`。
    *   [完成判定]: `StrategyManager` 的融合逻辑有独立的单元测试覆盖，且 `README` 或报告出现固定短语："评价来源=SSOT"。

2.3.2.  ✅ 标准化回测与评估框架:
    *   建立标准化的回测流程，必须包含样本内(In-Sample)和样本外(Out-of-Sample)测试。
    *   实现 `BacktestReport` 报告生成器，输出详细的评估指标，并与基准策略（如沪深300）   进行对比。[修正]: 指标计算来源为 SSOT-Evaluation；本模块只消费/排序/展示，不自算。
    *   验收标准: 报告至少包含：年化收益率、夏普比率、最大回撤、Calmar比率、胜率、盈亏比、持仓周期，并包含与基准对比的图表。
    *   [口径声明]: [修正] 评估指标统一由 SSOT 计算；BacktestReport 仅做展示与汇总，不自带指标口径。
    *   [依赖/产出]: 消费：ExecLog（含成本/滑点先验）、基准数据；产出：可视化报告。
    *   [完成判定]: 报告中明确"指标口径=SSOT"，并显示与基准对比的图表。

2.3.3.  ✅ 超参数优化 (HPO) 与敏感性分析:
    *   [重构]: 重构 `HyperparameterOptimizer`，将其内部的独立评估逻辑完全替换为调用标准化的 `BacktestEngine`。
    *   [实现]: `objective` 函数负责接收参数、运行 `BacktestEngine`、并从 `standard_report.json` 中读取由 `SSOT-Evaluation` 统一计算的评估指标（如夏普比率、Calmar比率等）作为返回值，供 `Optuna` 进行优化。
    *   移除 `HyperparameterOptimizer` 内冗余的模拟回测、指标计算和市场状态调整等代码，实现评估逻辑的统一。
    *   建立参数敏感性分析工具，展示不同参数组合对策略表现的影响。
    *   验收标准: HPO 流程能正确调用 `BacktestEngine` 并使用其生成的报告进行参数寻优。能够生成参数敏感性分析报告，并自动选择最优参数。
    *   [口径声明]: HPO 的评分与早停标准只消费 SSOT 指标。
    *   [依赖/产出]: 消费：训练回放样本、SSOT 指标；产出：参数候选清单与敏感性曲线。
    *   [完成判定]: 最优参数的"胜出理由"来自 SSOT 指标，而非本模块自算。

________________________________________
3. 主链路 L3（质量与可靠性）
3.1 ✅ 核心功能测试与优化
工作项：
3.1.1.  单元测试覆盖率 65%→80%。
3.1.2.  稳定性与异常恢复机制。
3.1.3.  ✅ 集成测试修复与重构:
    - ✅ 修复了集成测试 (`test_optimization_integration.py`) 中因组件初始化时序问题导致的 `AssertionError`。
    - ✅ 通过将 `FeedbackAnalyzer`, `DynamicParameterAdjuster` 等组件的初始化逻辑从 `setUp` 移至各测试方法内部，确保了测试的独立性和稳定性。
    - ✅ 修复了服务层测试 (`test_strategy_generation_service.py`) 中因局部导入导致的 `AttributeError`。
    - ✅ 实现所有单元测试（178/178）   通过，为后续功能开发提供稳定基础。

3.2 绩效归因 [🔜 新增]
工作项：
3.2.1.  按策略/交易员/因子/风险动作进行收益归因。
3.2.2.  策略迭代机制：定期淘汰低效策略、提升高效策略权重。
3.2.3.  生成闭环优化输入。
________________________________________
4. 主链路 L4（策略生命周期管控中心） ⚠️
目标：建立一套从策略研究、评估、优化到部署的标准化、自动化、可追溯的管控流程，实现对"AI角色"这一核心策略资产的精细化管理与高效迭代。

工作项：
4.1 策略定义与输入源
    *   4.1.1 ✅ 股票池生成器 (StockSelector):
        *   目标: 根据不同AI交易员的风格偏好（如保守型、趋势型、机会型），结合规则筛选（剔除ST、低流动性等），动态生成具备特定风险收益特征的股票备选池。
        *   当前任务: ✅ 实现 `StockSelector` 的核心数据获取逻辑，替换原有的模拟数据。
            *   4.1.1.1 ✅ 实现基本面数据获取 (`_get_fundamental_data`)
            *   4.1.1.2 ✅ 实现技术面数据获取 (`_get_technical_data`)
            *   4.1.1.3 ✅ 实现事件驱动数据获取 (`_get_event_data`)
    *   4.1.2 统一数据输入:
        *   将板块热点、资金流等高频数据标准化，作为输入提供给策略。
    *   4.1.3 ✅ 选股官智能化升级 (MoE)
    *   目标: 将`StockSelector`从基于固定规则的系统，升级为具备动态决策能力的"混合专家模型 (Mixture of Experts, MoE)"，实现对不同市场环境和个股特性的自适应选股。
    *   核心架构:
        *   门控网络 (Gating Network) [4.1.3.1] ✅ 已完成:
            *   职责: 作为智能路由，根据市场宏观状态（如波动率、趋势强度）和个股微观特征（如估值、动量），动态地为每只股票分配最适合的"专家"，即AI交易员。
            *   实现: 训练一个分类或回归模型，其输出是不同交易员的权重或选择概率。
        *   专家网络 (Expert Network) [4.1.3.2] ✅ 已完成:
            *   职责: 每个专家（AI交易员）代表一种特定的交易风格或策略偏好（如价值、成长、趋势、套利），负责对自己"管辖"范围内的股票进行精细化决策。
            *   实现: 将现有交易员（如 `trader_stable.py`）重构为独立的、模型驱动的智能体，内置负责买卖点、仓位、风控的微型模型。
    *   自优化闭环:
        *   动态参数自适应 [4.1.3.2.2]: 引入在线学习或强化学习机制，使每个AI交易员能根据实盘反馈（收益、回撤）动态微调其内部模型参数。
        *   精细化风险管理 [4.1.3.2.3]: AI交易员需具备动态风险感知能力，将预测的短期波动率、下行风险等作为决策输入，实现个股级别的精细化风控。
        *   反馈与自优化循环 [4.1.3.3] [⚠️ 进行中]: 建立一个完整的反馈回路，将AI交易员的最终表现（经风险调整后的收益）反馈给门控网络，使其持续优化其"路由"分配策略，从而提升整个MoE系统的长期表现。

4.2 ✅ 股性分析增强 (第一阶段): 丰富因子库
    - 目标: 扩充技术指标库，为AI Agent提供更丰富的决策依据。
    - 实现:
      - 将所有技术指标重构为独立的、可插拔的模块，存放于 `indicators` 目录下。
      - 创建了 `IndicatorManager` (`indicators/manager.py`) 来动态加载和管理所有指标。
      - 更新 `data_processor.py`，使用 `IndicatorManager` 根据配置文件动态计算指标，取代了旧的硬编码方式。
    *   说明: 为MoE模型提供更丰富的"弹药"，从多个维度刻画股票的动态"性格"。
    *   任务:
        *   [ ] 扩展数据加载器: 在 `tushare_loader.py` 中增加财务指标（营收/净利润增长率、毛利率）和资金流数据的获取能力。
        *   [ ] 增强数据处理器: 增加计算衍生指标（换手率、量比、短期振幅）的功能。
        *   [ ] 设计数据健康度监控: 建立机制，优雅处理部分数据源获取失败的情况，确保核心流程不受影响。
        *   [ ] 创建数据健康度Web子页面: 在主UI下创建专门页面，用于展示数据获取状态和潜在问题。

4.3 ✅ 股性分析增强 (第二阶段): 建立动态画像
    *   说明: 基于第一阶段的丰富因子，建立能够感知市场情景的动态股性画像系统。
    *   任务:
        *   [ ] 设计情景化特征工程: 根据市场状态（如牛市、熊市、震荡市）对基础因子进行动态加权或组合。
        *   [ ] 探索非线性特征: 研究使用如多项式特征、交叉特征等方式，捕捉因子间的复杂关系。
        *   [ ] 预留扩展接口: 为未来接入新闻、研报、社交媒体等非结构化数据，并将其特征化的工作预留灵活的系统接口。

4.4 策略自动评估工作流
    *   4.4.1 阶段一：可行性快筛:
        *   活动: 对新策略/参数/模型版本进行快速的基础回测。
        *   评估指标: 使用 `SSOT-Evaluation` 计算基础指标（如Sharpe, MDD），剔除明显无效的候选者。
    *   4.4.2 阶段二：稳健性与一致性联测:
        *   活动: 执行全流程联测，模拟 `选股官 → ... → 策略仲裁官` 的完整链路。
        *   核心要求:
            *   调用 `core/execution/` 下的统一执行抽象层 (EAL)，确保回测与模拟/实盘的成本模型、撮合逻辑一致。
            *   加载历史执行报告，修正理想化的成交假设。
        *   评估指标: 评估整体收益、回撤、胜率、风险触线次数及执行可达性指标（滑点、成交率等）。
    *   4.4.3 ✅ 阶段三：潜力挖掘与训练优化:
        *   活动: 对通过前两阶段的策略进行超参数优化（HPO）。
        *   产出: 生成版本化的策略模型。
    *   4.4.4 阶段四：最终验证与候选入池:
        *   活动: 在独立的样本外数据上对优化后的策略进行最终验证。
        *   入池: 将策略的完整信息（代码、模型、参数、评估报告）存入"策略候选池"。

4.5 策略资产管理
    *   4.5.1 策略候选池与版本化:
        *   ✅ 将 HPO 找到的最佳参数组合保存到 `hpo_results/best_params.json`。
        *   ✅ 将每次 HPO 的研究过程（study）与试验结果（trials）保存到 `hpo_results` 目录。
        *   建立中央化的"策略候选池"，支持版本控制、元数据管理和状态追踪。
    *   验收标准: 能够通过唯一版本号查询、检出任何一个入池的策略。

4.6 管控与决策支持
    *   4.6.1 标准化决策支持报告:
        *   为评估工作流的每个阶段自动生成标准化的、可视化的决策报告。
    *   4.6.2 Web管控页面:
        *   提供一个Web UI来管理和监控整个L4中心。
        *   功能: 任务配置、调度管理、成果管理、报告查阅。
---
5. 侧翼 S1（洞察与可视化）
5.1 ✅ HPO 诊断与可视化
工作项：
1.  ✅ 基于 HPO 历史生成参数敏感性报告（热图、依赖图、收敛曲线）。
2.  ✅ 生成最优参数组合建议表，供研究员和策略员直接导入。
________________________________________
5.2 Risk Dashboard [📝 计划中]
工作项：
1.  核心 KPI（回撤、胜率、成交偏差、风险触线次数）监控。
2.  指标曲线展示（Sharpe、回撤曲线、胜率变化趋势）。
3.  告警机制（触线、滑点异常、成交率低于阈值）。
________________________________________
### 5.3 统一仓位 + 策略灰度 + 自动生成闭环系统 [🆕 全新框架]

目标: 基于现有系统架构，在不推翻既有模块的前提下，实现统一仓位定尺、策略灰度上线和策略自动生成三大功能的闭环系统。确保回撤不劣化、稳定性提升、可回滚。

核心原则: 最小侵入、模块对齐、提供完整验收与回滚机制。

工作项：

5.3.1. ✅ 系统现状基线调研
工作项：
5.3.1.1. ✅ 现有模块调研：完成对风控系统、仲裁系统、再平衡策略、策略管理、交易计划、市场环境、执行引擎、评估系统的全面调研。
5.3.1.2. ✅ 缺失模块识别：确定需新建统一仓位定尺器、策略注册表管理、账户分流机制、策略模板库、策略生成器、灰度决策引擎等模块。
验收标准：✅ 完成现有模块能力清单与架构gap分析。

5.3.2. ✅ 统一仓位定尺模块
工作项：
5.3.2.1. ✅ 统一仓位定尺器开发：
    - 目标文件：`core/position_sizing/sizer_engines.py` (已完成)
    - 功能设计：统一计算股数/金额，替代分散在各Trader中的sizing逻辑
    - 实现风险单位法 + 乘子体系 + Kelly-Lite收缩
    - 支持回撤节流 + 组合护栏
    - 核心接口：`propose_size(signal: Dict, account: Dict, market: Dict, env_policy: Dict) -> Dict`
    - 集成点：在`strategies/double_layer_arbitration.py`中的`generate_trading_signals`方法内插入调用
5.3.2.2. 环境策略映射器开发：
    - 目标文件：`strategies/capital/env_policy.py` (已重构)
    - 配置文件：`config/env_policy_config.yaml` (新建)
    - 功能设计：消费`strategies/market_env_judge.py`输出的{state_tag, confidence, state_prob_dict}
    - 建立可配置的映射机制，定义不同市场环境下的建议仓位水平
    - 环境-仓位映射架构基础：建立可配置的 `PositionEnvMapper` 模块
    - 核心接口：`plan_target_exposure(env_output: Dict, account: Dict) -> Dict`

5.3.3. 策略自动生成模块 (Auto-Gen) ⚠️
目标：建立基于遗传算法/强化学习的策略自动发现与进化框架。
工作项：
5.3.3.1.  数据输入: 对接 `StockPoolManager`，使用其输出的基础股票池（已完成初步"排雷"）作为策略探索的广泛原材料，最大化发现新策略的可能性。
5.3.3.2.  搜索空间定义 (`search_space.py`): 已具备良好基础。通过 `StrategySearchSpace` 等数据类，清晰定义了策略的基因构成（如指标、规则、参数范围），为后续的遗传算法提供了坚实的物种基因库。

5.3.3.3.  进化引擎 (`autogen_service.py`):
    -   核心定位: 从单一的遗传算法中心，升级为"AI部落"生态系统的调度与编排核心。它负责管理不同AI交易员（部落）的种群，并执行"分区进化"。
    -   分区进化 (`Partitioned Evolution`):
        -   部落划分: 不再是单一的大种群，而是为每个 `trader_affinity` 类型（如 `Conservative`, `Trend`, `Opportunistic`, `Explorer`）维护一个独立的策略种群。
        -   定制化适应度函数: 在评估策略时，除了通用性能指标，会根据每个部落的偏好（如保守型看重夏普比率，探索型看重创新性）计算一个定制化的适应度分数。
        -   部落内进化: 选择、交叉、变异等遗传算子都在各自的部落内部独立进行，确保策略沿着适合该部落的方向深度进化。
        -   跨部落交流（可选）: 未来可引入小概率的"策略迁徙"机制，允许优秀策略在不同部落间流动，增加种群多样性，防止局部最优。
    -   关键实现:
        -   `run_generation_loop` 将接受 `trader_type` 参数，为指定的部落执行一轮进化。
        -   内部将维护一个字典，`key` 为 `trader_type`，`value` 为对应的策略种群 `list[GeneratedStrategy]`。

5.3.3.4.  评估与情境分析 (`evaluator.py`):
    -   核心定位: 升级为多维策略评估中心，为"AI部落"提供决策数据支持。
    -   多维评估报告: `evaluate` 方法的返回值将从单一的分数，升级为一个复杂的评估字典，包含：
        1.  通用性能 (`general_performance`): 如总回报、夏普比率等传统指标。
        2.  情境表现 (`contextual_performance`): 策略在特定市场环境（牛市、熊市、震荡市）下的表现。
        3.  交易员匹配度 (`trader_fitness`): 一个字典，`key` 是交易员类型，`value` 是该交易员对策略的"满意度"分数。这个分数由策略的各项指标根据交易员画像加权计算得出。
        4.  新颖性得分 (`novelty_score`): （针对探索型）衡量策略与种群中其他策略的差异性，鼓励创新。
    -   数据驱动: 评估将深度依赖 `standard_fields.py` 中定义的字段，确保策略的评估维度与AI交易员的关注点完全对齐。

5.3.4.  **新增模块：策略进化监察官 (`autogen/monitor.py`)** [📝 计划中]
    -   **核心定位**: 作为进化生态的独立监控与干预系统，解决早熟收敛、进化停滞和种群多样性丧失等问题。
    -   **待办任务**:
        -   **任务1：创建核心模块与配置**
            -   [ ] 创建 `autogen/monitor.py` 文件，定义 `StrategyEvolutionMonitor` 类的基本结构。
            -   [ ] 定义并创建 `config/monitor_config.json` 文件，用于存放监控阈值和干预参数。
        -   **任务2：实现监控与诊断功能**
            -   [ ] 在 `StrategyEvolutionMonitor` 中实现 `observe` 方法，完成对种群适应度、多样性等关键指标的计算。
            -   [ ] 实现 `diagnose` 方法，根据监控数据诊断进化过程中的"早熟收敛"、"停滞"等问题。
        -   **任务3：实现干预与集成**
            -   [ ] 实现 `recommend_interventions` 方法，根据诊断结果生成干预建议。
            -   [ ] 在 `AutogenService` 中集成监察官，添加 `_apply_interventions` 方法来执行干预动作（如动态调整变异率、触发"大灾变"等）。
        -   **任务4：编写单元测试**
            -   [ ] 为 `StrategyEvolutionMonitor` 的核心功能（监控、诊断、干预建议）编写单元测试，确保其逻辑的正确性。

5.3.5.  高级扩展：分区进化 (Zoned Evolution)
  -   目标: 增强策略生成器的环境适应性，使其能够产出针对特定市场环境（如趋势、震荡）的"专家策略"。
  -   实现路径:
    -   环境数据分区: 利用 `MarketEnvJudge` 对历史数据进行市场环境打标。
    -   独立进化: 在不同的市场环境数据子集上，独立运行遗传算法，进化出在该环境下表现最优的策略基因。
    -   专家策略注册: 将产出的"环境专家"策略连同其适应的环境标签（`env_affinity`）一同注册到 `strategy_registry.py` 中。

5.3.6. 策略生命周期与灰度管理 [🔥 高优先级]
目标：建立一套完整的策略生命周期管理机制，涵盖从自动生成、注册、验证到灰度上线和优胜劣汰的全过程。

工作项：
5.3.6.1.  **策略注册与池化**:
    *   **策略注册表 (`strategy_registry.py`)**: [⚠️ 进行中]
        *   **职责**: 作为所有策略（人工/自动生成）的中央档案库，统一管理其元数据、版本、状态（如 `PENDING_VALIDATION`, `ACTIVE`, `PAUSED`, `RETIRED`）以及环境亲和度（`env_affinity`）。
        *   **核心接口**: `register_strategy`, `get_strategy_info`, `update_status`。
    *   **策略池对接**: [⚠️ 进行中]
        *   **流程**: `autogen` 模块生成的优质策略，在完成初步评估后，自动调用 `register_strategy` 接口，将其"基因"、参数、回测性能及环境标签存入注册表，状态置为 `PENDING_VALIDATION`。

5.3.6.2.  **灰度验证与绩效反馈**:
    *   **通用验证任务分配**: [⚠️ 进行中]
        *   **职责**: 所有AI交易员均可作为"验证器"，从策略注册表中领取 `PENDING_VALIDATION` 状态的策略任务进行实战检验。
    *   **绩效反馈闭环**: [⚠️ 进行中]
        *   **流程**: AI交易员完成验证后，将实盘绩效写回策略元数据，并更新其状态为 `VALIDATED` 或 `FAILED`。

5.3.6.3.  **灰度上线与智能动态调配**:
    *   **核心引擎：灰度决策与资本分配 (`grey_deployment_engine.py`)**: [📝 计划中]
        *   **职责**: 作为系统的"智能指挥官"，综合运用策略绩效、AI交易员风格和市场状态，实现策略的动态上线、资金分配与淘汰。
        *   **决策依据**:
            1.  **策略综合表现**: 长期绩效、近期稳定性等。
            2.  **AI交易员-策略匹配度**: 通过下述的"画像库"与"匹配矩阵"计算得出。
            3.  **市场-策略匹配度**: 结合策略的 `env_affinity` 标签与 `MarketEnvJudge` 的实时判断。
        *   **核心输出**: 动态调整各 `ACTIVE` 策略的资金权重，实现优胜劣汰。
        *   **核心接口**: `allocate_capital(strategies: List, traders: List, market_env: Dict) -> Dict`。

    *   **支撑模块 1：AI交易员风格画像库 (`trader_profiler.py`)**: [📝 计划中]
        *   **职责**: 建立并管理不同AI交易员的风格档案（如风险偏好、持仓周期、交易频率），为策略分配提供个性化依据。
        *   **核心接口**: `get_trader_profile(trader_id: str) -> Dict`。

    *   **支撑模块 2：市场-交易员-策略匹配矩阵 (`strategy_matcher.py`)**: [📝 计划中]
        *   **职责**: 定义和管理一个动态规则库，用于计算在特定市场环境下，特定风格的AI交易员与特定类型策略之间的"匹配分数"。
        *   **核心接口**: `calculate_match_score(strategy: Dict, trader_profile: Dict, market_env: Dict) -> float`。

5.3.7. 技术指标体系重构与模块化 [🔄 重构中]
**核心理念**: 将原先耦合在 `data_processor.py` 中的技术指标计算逻辑，重构为独立的、可插拔的、易于扩展的 `indicators` 模块。此举旨在建立一个清晰、可维护、可独立测试的技术指标库，作为整个系统的“指标基因库”，为策略生成、AI训练和数据分析提供统一、高质量的特征支持。

**架构设计**:
1.  **独立指标模块 (`indicators/`)**:
    -   所有技术指标的实现都将迁移至 `g:\gp\trad\indicators\` 目录下。
    -   每个指标对应一个独立的 Python 文件（如 `sma.py`, `macd.py`），便于管理和维护。

2.  **统一指标基类 (`indicators.base.BaseIndicator`)**:
    -   定义了一个抽象基类 `BaseIndicator`，所有指标类都必须继承自它。
    -   该基类强制规定了所有指标必须实现的核心接口，如 `calculate(data: pd.DataFrame, **params) -> pd.DataFrame`。
    -   这确保了所有指标遵循统一的输入（Pandas DataFrame）和输出（带有新指标列的 DataFrame）规范，实现了真正的“即插即用”。

3.  **数据管道核心 (Pandas DataFrame)**:
    -   系统内的数据流核心是 Pandas DataFrame。数据处理的每个环节（包括指标计算）都是对 DataFrame 的一次转换操作。
    -   `DataProcessor` 的角色将得到简化，主要负责协调数据流和调用 `indicators` 模块中的具体指标类，而不再包含具体的计算逻辑。

**新指标添加指南**:
未来若需新增一个技术指标（例如 `XYZ`），开发者需遵循以下标准化流程：
1.  **创建指标文件**: 在 `g:\gp\trad\indicators\` 目录下创建 `xyz.py` 文件。
2.  **实现指标类**: 在 `xyz.py` 中定义 `XYZ` 类，并继承自 `BaseIndicator`。
    ```python
    from .base import BaseIndicator
    import pandas as pd

    class XYZ(BaseIndicator):
        def calculate(self, data: pd.DataFrame, period: int = 20. -> pd.DataFrame:
            # 实现 XYZ 指标的计算逻辑
            # ...
            data[f'xyz_{period}'] = ...
            return data
    ```
3.  **注册到搜索空间**: 在 `autogen/search_space.py` 文件中，将新的 `XYZ` 指标添加到搜索空间定义中。
    -   **重要**: `indicator_class` 字段必须填写指标类的完整模块路径，例如：`'indicators.xyz.XYZ'`。
    -   这样，自动化策略生成引擎才能发现并使用这个新指标。

**重构收益**:
-   **高内聚，低耦合**: 指标逻辑与数据处理流程解耦，代码更清晰。
-   **易于扩展**: 新增指标不需修改核心的 `DataProcessor`，只需添加新文件并注册。
-   **可测试性强**: 每个指标都可以被独立进行单元测试，保证计算的准确性。
-   **职责单一**: `DataProcessor` 专注于数据流程编排，`indicators` 模块专注于指标计算。

5.3.8. ✅ 策略评估与进化能力增强
工作项：
5.3.8.1. 多目标评估框架：
    - 目标：在 `autogen/evaluator.py` 中引入多目标评估机制，取代单一的夏普比率。
    - 新增指标：至少集成卡玛比率 (Calmar Ratio)、索提诺比率 (Sortino Ratio) 和策略稳定性指标（如收益波动率）。
    - 实现：改造适应度函数，支持对多个评估指标进行加权评分，或探索使用 NSGA-II 等真正的多目标优化算法。
5.3.8.2. 差异化评估画像：
    - 目标：支持为不同类型的AI交易员（稳健型、机会型等）配置专属的策略评估标准。
    - 实现：在调用策略生成服务时，允许传入一个"评估画像"配置，其中定义了各评估指标的权重，指导遗传算法的进化方向。
5.3.8.3. 为多维信息融合预留接口：
    - 目标：为未来策略生成器融合新闻、宏观、板块热点等非技术指标信息奠定基础。
    - 实现：
        - 规划统一的特征工程接口，用于将不同来源的数据转化为策略可用的量化因子。
        - 调研更复杂的策略表示方法（如决策树），以支持未来构建包含多维信息的复杂交易规则。

5.3.9. 整合两级优化引擎，形成统一自优化框架 [🔥 高优先级]
**设计理念阐述：**
为确保系统优化的深度与广度，我们采用“两级火箭”式的分层优化思想：
- **一级火箭（策略生成）**: `autogen` 模块，负责在广阔的未知空间中探索，通过遗传算法等手段发现全新的、有潜力的策略结构（“发现新大陆”）。
- **二级火箭（参数优化）**: `core.evaluation.optimization_loop` 模块，负责对已经发现的优质策略结构进行精细化的参数调优，找到其在特定市场环境下的最佳性能点（“在大陆上精耕细作”）。

**工作项：**
1. 统一优化入口：
    - 目标：建立一个统一的优化任务调度入口，能够根据配置启动“一级火箭”或“二级火箭”。
    - 实现：改造 `scripts/run_optimization.py`，使其可以接受参数（如 `--level=strategy` 或 `--level=parameter`），分别调用 `autogen_service` 或 `optimization_loop`。
2. 打通数据流：
    - 目标：“一级火箭”生成的优质新策略，能够自动成为“二级火箭”的优化目标。
    - 实现：在 `autogen` 流程结束后，将最优的几个新策略及其初始参数，自动注册到 `optimization_loop` 的待处理任务队列中，触发后续的精细化参数寻优。
3. 动态学习仓位策略开发：
    - 目标文件：`strategies/capital/dynamic_position_strategy.py` (新建)
    - 动态仓位调整的多阶段实施路径：渐进式技术升级策略
      • Phase 1：Multi-Armed Bandit算法探索不同仓位档位(λ固定)
      • Phase 2：约束优化(对偶λ在线)
      • Phase 3：Actor-Critic RL(仅训练仓位头部)
    - 设计原则：先简单后复杂，确保每个阶段都有回退机制
    - 奖励来源：依赖`core/execution/paper_trading.py`的SimulationEngine结果
    - 风控约束：不自建风控，严格消费`strategies/risk/risk_manager.py`输出
验收标准：
- 任意Trader可设置`use_global_sizer=True`不再自算股数
- 所有signal经过PositionSizer处理后都带有`target_position`字段
- 风险一致性：输出的仓位符合`strategies/risk/risk_manager.py`的风控限制
- 可通过配置文件灵活定义`{"TREND_UP": 0.8, "SHOCK": 0.3}`等映射规则
- 能按环境切换档位且有单日|Δposition|限幅机制
- 在回测中，总仓位能根据市场环境和学习策略进行动态调整，有效降低风险并提升收益

5.3.10. 风控硬护栏集成[⚠️ 对三大模块均生效]
工作项：
1. 风控集成要求：将动态仓位模块与 `strategies/risk/risk_manager.py` 紧密集成，确保所有仓位调整都在风控框架内。
2. 严格消费原则：只消费现有`strategies/risk/risk_manager.py`输出，不实现第二风控。
3. 硬护栏规则：
    - 单笔风险上限：RiskPerTrade ≤ r%
    - 日度回撤熔断：账户回撤 > 阈值 → 停新开仓
    - 策略级连续失败熔断：N次止损累计 > 阈值 → 暂停策略
    - 流动性保护：中位成交额阈值、限价偏离幅度
验收标准：
- 运行回测，证明相比固定仓位策略，动态仓位策略能显著改善夏普比率和最大回撤
- 相对固定仓位策略，SSOT显示Sharpe↑/MaxDD↓，且Gate触发次数不恶化


## L6 远景规划：迈向通用决策智能

L5 阶段及之前的建设，核心是围绕“技术指标”构建一个高度自动化、自优化的“Alpha 工厂”。L6 的目标是突破技术分析的边界，将更广泛、更多维度的信息源纳入决策框架，使 AI 交易员从“信号执行者”进化为具备初步“认知智能”的“市场分析师”。

### 6.1 统一特征工程流水线 (Unified Feature Engineering Pipeline)
- **目标**: 建立一个可插拔、标准化的特征处理流水线，将不同来源的异构数据（如新闻文本、宏观经济数据、行业报告）转化为策略可用的量化因子。
- **工作项**:
    - **数据源适配器**: 为不同数据源（如财经新闻 API、国家统计局数据、研报数据库）开发标准化的数据接入和清洗模块。
    - **特征提取器**: 开发一系列可复用的特征提取组件，例如：
        - **文本特征**: NLP 模型，用于提取新闻/研报的情感倾向、主题摘要、关键实体。
        - **时序特征**: 用于处理宏观经济数据（如 GDP、CPI）的季节性、趋势性。
        - **关系特征**: 利用知识图谱等技术，挖掘产业链上下游、概念板块间的关联关系。
    - **特征存储与管理**: 建立统一的特征库（Feature Store），方便特征的复用、版本控制和在线/离线调用。

### 6.2 多维数据融合层 (Multi-dimensional Data Fusion Layer)
- **目标**: 开发一个灵活的数据融合层，将来自特征工程流水线的“认知”因子与传统的市场行情数据（量价）进行有效结合，生成更丰富的决策输入。
- **工作项**:
    - **因子对齐**: 解决不同频率、不同维度因子在时间轴上的对齐问题。
    - **融合算法**: 探索和实现多种数据融合技术，如简单的因子加权、基于注意力机制的动态融合，或更复杂的模型（如 GNN）来融合关系数据。
    - **情景构建**: 基于融合后的数据，构建能够描述当前市场“情景”（如“加息预期下的科技股普跌”、“某产业链利好发布”）的结构化标签。

### 6.3 复杂策略表示与进化 (Complex Strategy Representation & Evolution)
- **目标**: 升级策略生成器的核心，使其能够理解和运用多维融合数据，生成和进化更复杂的、超越简单“金叉/死叉”的策略结构。
- **工作项**:
    - **策略表示升级**: 从当前的参数化规则（如 `RSI > 70`），升级到更具表现力的结构，如：
        - **决策树 (Decision Trees)** / **随机森林 (Random Forest)**: 能够自然地表达“如果-那么”规则，并融合多维特征。
        - **图神经网络 (GNN)**: 用于学习和利用股票之间的关联关系（如板块联动、产业链传导）。
    - **进化算法增强**: 探索更先进的进化算法或强化学习方法（如 Actor-Critic），以在更复杂的策略空间中进行有效搜索。

### 6.4 可解释性与归因分析 (Explainability & Attribution Analysis)
- **目标**: 随着决策模型复杂性增加，必须建立配套的可解释性工具，理解策略做出每一次交易决策的具体原因。
- **工作项**:
    - **SHAP/LIME 集成**: 集成主流的可解释性分析框架，对模型输出进行归因分析，量化每个特征对最终决策的贡献度。
    - **决策路径可视化**: 对于决策树等模型，提供可视化的决策路径展示，直观呈现交易逻辑。
    - **绩效归因**: 将策略收益分解到不同的因子或情景上，分析盈利和亏损的主要来源（是来自宏观判断，还是来自个股选择？）。
工作项：
1. 策略模板库开发：
    - 目标目录：`strategies/generation/templates/` (新建)
    - 基于现有Trader类创建模板文件
    - `trader_trend.yaml`：基于`strategies/trader_trend.py`
    - `trader_opportunistic.yaml`：基于`strategies/trader_opportunistic.py`
    - `trader_stable.yaml`：基于`strategies/trader_stable.py`
2. 策略生成器开发：
    - 目标文件：`strategies/generation/strategy_generator.py` (新建)
    - 参数扰动/重采样：在模板定义的参数范围内Random Search
    - 多时间框组合：5min/15min/60min/日线或主从周期
    - 指标/因子子集抽样：限制子集大小，防止组合爆炸
    - 出入场/风控规则簇变体：突破/均值回复/动量延续等
    - 核心接口：`generate_candidates(env_output: Dict, budget: int) -> List[StrategySpec]`
    - 去重机制：对(模板，参数子集)生成哈希指纹，避免重复评估
3. 评估调度器开发：
    - 目标文件：`strategies/generation/evaluator.py` (新建)
    - 评估流程：复用现有`core/evaluation/ssot_evaluator.py`
    - 粗筛：快速回测+成本模型+硬约束
    - Walk-Forward：样本内训练+样本外验证
    - Paper：模拟交易环境测试
    - Shadow/Canary：灰度环境测试
    - 早停机制：任一阶段不达标立即淘汰，节省计算资源
验收标准：
- 生成器基于模板库产出候选并通过评估进入灰度
- 统一指标：CAGR, MaxDD, Sharpe, WinRate, Payoff, Turnover, CostImpact, TailRisk




7. 次优先级功能（并行探索）
7.1 新闻政策分析系统完善 ⚠️
工作项：
1.	NLP 关键词提取（TF-IDF、Word2Vec）。
2.	新闻强度评估（关键词重要性、媒体影响力、发布时间）。
3.	板块/股票关联映射（行业、事件标签）。
4.	利多利空判断（结合上下文和历史数据）。
5.	新闻信号对交易决策的权重默认不超过 6%（可配置，0~10%）
________________________________________
8. 远期规划功能
________________________________________
8.1 资金行为分析与事件驱动策略
工作项：
1.	资金流入流出分析（龙虎榜、大单数据、板块成交额）。
2.	异常交易检测（量/额分位 95%）。
3.	事件响应模板（加仓/减仓/观望）。
________________________________________
8.2 强化学习自适应交易策略（ETM 高级版）
工作项：
1.	RL 调整 var_max、single_name_max、目标波动率、现金比例。
2.	奖励函数：Sharpe × 安全罚项 + 成本惩罚。
3.	上下界安全约束 + 回滚。
________________________________________
8.3多因子风险模型
工作项：
1.	市场/宏观/风险因子库建设。
2.	因子有效性与稳健性检验。
3.	动态因子权重调整。
________________________________________
8.4 智能数据源管理（
工作项：
1.	数据质量评估（缺失率、延迟、一致性）。
2.	自动切换与回滚。
________________________________________
### 8.5 AI智能体矩阵与协作工作流（增强版）

本节概述了AI智能体系统的增强架构，定义了旨在实现卓越交易性能的角色、职责和复杂的交互模型。新设计基于模块化、明确的关注点分离和数据驱动的反馈循环原则，取代了之前的协作机制。

#### 8.5.1 核心AI智能体矩阵

系统由以下专业的AI智能体组成，每个智能体都有明确的任务：

| 智能体角色 | 核心职责 | 关键能力与演进 |
| :--- | :--- | :--- |
| **数据加载器** | **数据基础**: 负责摄取、清洗并提供所有必要的市场和另类数据。 | - **能力**: 高吞吐量数据管道、数据验证、标准化和特征工程。 <br> - **演进**: 迈向实时数据流，并集成更多样化的另类数据源（如卫星图像、供应链数据）。 |
| **市场环境判断器** | **宏观策略师**: 分析整体市场环境，以确定当前的市场模式（如牛市、熊市、震荡市）。合并了前 `板块轮动分析器` 的职责。 | - **能力**: 市场模式分类、波动率预测、板块趋势分析、跨市场相关性分析。 <br> - **演进**: 融合更复杂的宏观经济模型和领先指标。 |
| **新闻与政策分析器** | **信息官**: 扫描和解读新闻、政策公告和社交媒体情绪，以量化其潜在的市场影响。 | - **能力**: 用于情感分析、主题建模和影响评分的先进自然语言处理技术。 <br> - **演进**: 从基于关键词的分析转向更深层次的语义理解和因果推断。 |
| **资金行为分析器** | **资金流跟踪器**: 监控资金流向、机构持仓和散户情绪，以识别市场驱动力。 | - **能力**: 大额订单跟踪、基金持仓分析和情绪指数计算。 <br> - **演进**: 预测资金动向及其对资产价格的影响。 |
| **风险管理器** | **首席风险官**: 在整个交易生命周期中建立并执行风险管理框架。 | - **能力**: 动态风险参数调整、多层次风险评估（投资组合、资产）、压力测试和头寸规模确定。 <br> - **演进**: 利用强化学习根据绩效和市场波动性优化风险参数。 |
| **选股器** | **阿尔法猎手**: 基于多因子模型识别潜在的交易机会，并从各种分析智能体获取输入。 | - **能力**: 基于因子的筛选、量化建模以及生成带有初步头寸目标的排名股票列表。 <br> - **演进**: 演变为一个"元学习器"，根据市场环境动态加权不同的阿尔法因子。 |
| **执行优化器** | **交易执行专家**: 管理订单的整个生命周期，以最小化市场影响并实现最佳执行。由 `OrderExecutor` 实现。 | - **能力**: 智能订单路由、VWAP/TWAP 执行算法、流动性感知的订单拆分和交易后分析。 <br> - **演进**: 根据市场微观结构和订单簿动态实时调整执行策略。 |
| **绩效分析师** | **教练**: 持续评估交易策略和智能体的表现，为自我优化提供反馈。职责目前是分散的，但将进行集中化。 | - **能力**: 计算关键绩效指标（夏普比率、索提诺比率等）、归因分析和反馈循环集成。 <br> - **演进**: 识别策略衰退并提出模型改进建议。 |
| **双层仲裁器** | **中央协调器**: 核心决策中心，负责协调整个流程、解决冲突并做出最终的交易决策。 | - **能力**: 两级仲裁：宏观/中观层面（市场与机会评估）和微观层面（选股与风险批准）。<br>- **策略协同**: 解决不同策略间的风险预算分配和权重冲突。<br>- **组合优化**: 实现快速的组合优化算法（如均值-方差、风险平价）。<br>- **极端市场应对**: 在市场极端情况下（如高波动率或大幅回撤）触发预设的防守模式。 <br> - **演进**: 开发更复杂的冲突解决和资源分配机制。 |


## 持续开发建议
1. 迭代开发：采用迭代开发，每次迭代完成2-3项高优先级任务
2. ✅ 代码审查：已在开发过程中严格执行。创建任何新文件前，检查现有文件代码；修改前全面审查现有代码，避免重复开发和脑裂开发；每项功能完成后进行代码审查，确保符合项目规范
3. ⚠️ 自动化测试：已为MarketEnvJudge和RiskManager等核心功能添加单元测试，覆盖率约65%，目标提升至80%
4. ✅ 文档更新：已更新README.md文件中的部分内容，包括代码优化和新功能说明，同步更新了项目文档。
5. ✅ 代码优化：已完成风险控制模块代码重构。将原risk_manager_strategy.py拆分为manager.py、optimizer.py和exceptions.py，解决了文件体积过大问题，提高了代码可维护性。修复了RiskManager单元测试中的语法错误和逻辑问题，确保测试用例能够准确验证风险控制功能。
6. 用户反馈：定期收集用户反馈，调整功能优先级
7. 技术债务管理：每次迭代预留20%时间处理技术债务
8. 性能监控：添加系统性能监控，及时发现并解决瓶颈问题


## 环境配置
### 快速启动（推荐）
使用Docker Compose快速启动整个系统：
```bash
# 1. 确保已安装Docker和Docker Compose
# 2. 在项目根目录执行
docker-compose up -d
# 3. 访问应用
http://localhost:8501
```

## 数据获取与处理

### 统一数据获取策略

为了确保数据的一致性、时效性和完整性，系统采用统一的数据获取与管理策略，覆盖所有类型的数据，包括但不限于股票日线/分钟线、财务数据、指数成分、市场情绪等。

#### 1. 动态滚动时间窗口

- **核心原则**：所有历史数据的获取均基于一个从“今天”回溯的动态时间窗口。
- **股票数据**：对于基础股票池中的每只股票，系统将确保本地至少存储了过去三年的完整日线数据。每次更新时，会自动计算需要补充的日期范围。
- **其他数据**：财务数据、行业分类等其他辅助决策数据，也将遵循此原则，确保与股价数据在时间维度上对齐。

#### 2. 增量式更新机制

- **目标**：最小化数据API的调用次数，提高更新效率，降低成本。
- **实现**：
  - **首次获取**：当一只新股票被纳入股票池时，系统会一次性获取其过去三年的全部历史数据。
  - **日常更新**：对于已在库中的股票，每日的例行更新任务将只获取从上次更新日期到当前最新交易日的数据。
  - **状态追踪**：系统会通过数据库（如MongoDB）记录每只股票、每种数据类型的最新更新时间戳，作为增量更新的起点。

#### 3. 数据获取流程

1.  **确定标的**：从基础股票池中获取需要更新的股票列表。
2.  **检查本地状态**：查询更新状态库，获取每只股票上次的成功更新日期。
3.  **计算时间范围**：根据上次更新日期和当前日期，确定需要增量获取的时间区间。如果为新股，则设定为过去三年。
4.  **调用接口**：通过 `DataLoader` 调用下游数据源接口（如Tushare），传入计算好的时间范围，获取增量数据。
5.  **数据清洗与存储**：新增数据经过清洗、格式化后，追加存入相应的数据库表中。
6.  **更新状态**：成功存储后，更新该股票在状态库中的最新时间戳。


### Tushare API集成
系统通过Tushare API获取A股市场数据，已优化26个核心API接口，包括：
- 股票基本信息
- 日线/分钟线数据
- 财务指标
- 资金流向
- 股东数据
- 融资融券数据

## 使用方法
### 启动应用
```bash
# 使用Docker（推荐）
start_with_docker.bat

# 手动启动Web界面（推荐从统一入口）
python app.py --web

# CLI模式运行回测
python app.py --cli --mode backtest

# CLI模式运行模型训练
python app.py --cli --mode training

# CLI模式运行自动交易
python app.py --cli --mode auto

# 查看所有命令行选项
python app.py --help

# 旧方式（仍然兼容）
python dashboard.py
```

## 系统改进与优化
### 近期改进
1. 模块化重构：将`dashboard.py`拆分为`core`、`services`、`ui`、`tasks`和`utils`等模块，提高代码可维护性
2. GPT-5助手集成：添加`ai_assistant.py`模块，集成OpenAI GPT-5 API，提供代码生成、解释、bug修复和文档生成功能
3. MongoDB健康检查增强：添加详细的连接状态监控和错误处理
4. Redis连接优化：完善缓存机制和连接错误处理
5. 异常处理增强：添加完整的堆栈跟踪输出，便于调试
6. Docker支持：提供完整的容器化部署方案
7. 代码规范：修复缩进错误，优化代码结构
8. 测试框架完善：创建了单元测试套件和测试运行器
9. 日志系统优化：实现了集中化日志配置和异常处理
10. 配置验证：添加了完整的配置参数校验和自动修复功能
11. 代码格式化工具：开发了自动格式化脚本，解决缩进错误问题

### 关键文件功能说明

### 1. 主入口与核心功能
- app.py: 项目统一入口，支持Web/CLI双模式启动，默认启动Web界面
- quant_cli.py: 功能完整的CLI工具（24.5KB），提供策略评估、回测、训练等命令行操作
- dashboard.py: Streamlit Web界面实现文件（由app.py启动）
- core/system_status.py: 系统状态管理，跟踪数据加载、回测、交易和模型训练状态

### 2. 数据处理模块
- data/data_loader.py: 核心数据加载器，支持股票、指数、财务等多源数据获取
- data/data_cache.py: 三级缓存架构（MemoryCache + Redis + MongoDB），提供高效数据访问
- data/stock_pool_manager.py: 股票池管理器，负责筛选非垃圾股并维护动态股票池
- data/clean_transform.py: 数据清洗和转换工具，支持缺失值处理、异常值检测等
- data/data_processor.py: 数据预处理和特征工程，集成数据质量报告生成

### 3. 核心策略与仲裁模块
- strategies/double_layer_arbitration.py: 双层仲裁器（29.6KB），系统的中央协调器，实现策略选择、风险控制和交易计划统一调度
- strategies/market_env_judge.py: 市场环境判断模块（65.2KB），基于KMeans+TimeSeriesTransformer的双模型架构，支持日线和15分钟双频率环境识别
- strategies/base_trader.py: 所有交易员的抽象基类，提供模板方法模式和统一的决策流程
- strategies/trader_stable.py: 稳健型交易员，专注低风险稳定回报策略
- strategies/trader_trend.py: 趋势型交易员，基于价格趋势进行交易决策
- strategies/trader_opportunistic.py: 机会型交易员，寻找高盈亏比交易机会
- strategies/hook_trader.py: 钩子策略交易员，实现可插拔的特定条件触发交易逻辑

### 4. 高级策略与优化模块
- strategies/stock_selector.py: 选股官模块，为不同类型交易员提供定制化股票池服务
- strategies/evolutionary_optimizer.py: 进化优化器，基于遗传算法的策略参数自动优化
- strategies/hyperparameter_optimizer.py: 超参数优化器（41.9KB），集成Optuna框架的自动化参数寻优
- strategies/strategy_evaluator_selector.py: 策略评估和选择器，负责策略性能评估和比较
- strategies/training_manager.py: 训练管理器，协调AI模型的训练流程和资源分配
- strategies/adaptive_threshold_system.py: 自适应阈值系统（11.9KB），基于轻量ML模型结合市场环境判断，动态调整风险阈值。支持Ridge回归模型，按市场状态分类训练，具备超参数优化能力
- strategies/env_threshold_mapper.py: 环境-阈值映射器（10.0KB），ETM层动态调整风险阈值。根据市场状态、组合风险特征和板块强弱动态缩放VaR和单票集中度阈值，支持平滑机制和板块加成
- strategies/training_evaluator_selector.py: 训练效果评估与模型选择器（12.6KB），自动化评估训练后模型性能，集成多维度奖励机制（夏普比率、最大回撤、胜率等），实现最佳模型自动选择
- strategies/model_tester.py: 模型快速测试器（6.2KB），支持指定时长的交易员模型性能测试，提供收益率、夏普比率、最大回撤等关键指标的快速验证

### 5. 风险管理与执行模块
- strategies/risk/risk_manager.py: 风险管理器，提供投资组合风险评估与控制
- strategies/risk/optimizer.py: 风险优化器，实现风险参数的动态调整
- strategies/risk/exceptions.py: 风险管理相关异常定义
- strategies/planner.py: 交易计划生成器，负责现金预算和资金分配
- strategies/rebalance_policy.py: 再平衡策略，实现"无人区"策略避免频繁小额交易

### 6. 分析与辅助模块
- strategies/news_policy_analyzer.py: 新闻政策分析官，分析新闻和政策对市场的影响
- strategies/fundamental_analyzer.py: 基本面分析官，提供公司财务指标和估值分析
- strategies/fund_behavior_analyzer.py: 资金行为分析器（8.6KB），增强版资金行为分析官。识别机构、游资和外资的资金动向和行为模式，整合融资融券、沪深港通和大宗交易数据，支持DBSCAN聚类分析大单交易行为
- strategies/sector_rotation_analyzer.py: 板块轮动分析器，分析板块强弱和热点捕捉
- strategies/rl_strategy_adapter.py: 强化学习策略适配器（4.1KB），将Gymnasium环境和预训练RL模型封装为标准BaseTrader策略。支持动态环境创建、模型加载和决策转换，提供买入/卖出/持有决策支持
- strategies/simple_trader.py: 简单交易员（3.9KB），基于BaseTrader的示例实现。根据单个标的价格进行简单决策，支持可配置的买入/卖出阈值，实现目标仓位再平衡策略

### 7. 配置与工具模块
- config/config_manager.py: 配置管理器（Singleton模式），统一管理系统配置
- core/execution/: 交易执行核心模块，包含模拟交易和订单管理
- utils/ai_assistant.py: AI助手模块，集成GPT API提供代码生成和解释功能

## AI智能体角色矩阵

系统采用AI角色协作机制，每个角色专注特定功能，通过统一的协议和数据结构进行高效的数据交换和决策协调。

### 交易员角色体系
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

### 决策支持角色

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

### 信号处理与交易执行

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

### 风险管理角色

RiskManager（风险管理器）
- **定位**: 提供全局的、贯穿交易前后的投资组合风险管理服务。
- **核心能力**: 投资组合风险评估与控制、交易后风险检查、流动性风险管理等。
- **文件**: `strategies/risk/risk_manager.py`

Gate（守门护栏）
- **定位**: 实现硬性的风险红线和鲁棒性检查，是交易信号的最后一道防线。
- **核心能力**: 对信号进行PASS（通过）、WARN（降级通过）或BLOCK（阻止）的三态决策。
- **集成方式**: 与 `DoubleLayerArbitrator` 深度集成。
- **文件**: `core/gate.py` (注意: 此为设计文档路径，具体实现可能内嵌于仲裁器中)

### 分析与判断角色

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

### 训练与优化角色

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

### 协作机制与回测引擎

各AI角色通过标准化的数据契约进行通信。由 `DoubleLayerArbitrator` 作为中央协调器，调度大部分决策流程。

BacktestEngine（回测引擎）
- **定位**: 整个交易系统的"演练场"，负责驱动历史数据，模拟和编排上述所有角色的协作流程，以评估策略的历史表现。
- **核心交互**: 在回测过程中，`BacktestEngine` 会调用 `PaperTradingVenue` 作为其核心的交易执行方，从而统一回测与未来模拟交易的环境。
- **文件**: `backtest/engine/backtest_engine.py`


\n## 后续开发方向
1. 完善`stock_selector.py`中的数据获取方法实现
2. 增强选股官与风险管理模块的集成
3. 为选股官添加特征工程能力
4. 完善探索型交易员的强化学习实现
5. 增加更多的单元测试和集成测试
6. 优化系统性能和响应速度
7. ✓ 完善文档和注释
8. 添加更多的可视化功能
9. 集成测试：添加系统级集成测试



## 代码规范与调试
### 代码规范
为确保代码质量和一致性，项目采用以下规范：
1. PEP 8：Python代码风格指南
2. 类型注解：所有函数和方法添加类型注解
3. 文档字符串：关键函数和类添加详细文档
4. 代码格式化：使用`black`工具自动格式化代码
5. 静态分析：使用`pylint`和`mypy`进行代码检查

### 调试工具与方法
1. 代码格式化工具：使用`black`自动修复缩进错误
   ```bash
   pip install black
   black .
   ```

2. 静态代码分析：使用`pylint`识别潜在问题
   ```bash
   pip install pylint
   pylint your_module.py
   ```

3. 调试器：使用Python内置的`pdb`或IDE调试工具
   ```python
   import pdb;
   pdb.set_trace()
   ```

4. 日志调试：利用完善的日志系统追踪问题
   ```python
   from utils.logger import logger
   logger.info('This is an info message')
   logger.error('This is an error message with traceback', exc_info=True)
   ```

## 随手记
1. 个股股性的持续分析。（选股官实现，还是独立的AI角色实现？在日常持续分析个股，给其他AI提供数据消费）

## 环境配置与依赖

### 分钟级数据配置

如需使用分钟级数据（主要用于 `DoubleLayerArbitrator` 的 `Planner` 模块进行精确择时），请遵循以下步骤：

1.  **数据下载**：执行 `python data/sources/tushare/downloader.py --freq 1min` 来下载分钟级数据。
2.  **配置 Token**：在 `config.json` 文件中，确保已设置有效的 `TUSHARE_TOKEN`。

---

## 附录：系统流程与接口标准化原则

### 1. 核心接口标准化
- **交易信号 (`TradingSignal`)**: 统一数据结构，包含 `symbol`, `direction`, `target_position`, `signal_id`, `timestamp`。
- **策略注册 (`strategy_registry`)**: 实现策略的动态注册与发现。
- **资金管理**: `RiskManager` 提供统一的资金查询与分配接口。
- **订单执行 (`OrderExecutor`)**: 提供统一的订单创建、取消、状态查询接口。
- **绩效归因 (`PerformanceAnalyzer`)**: 提供统一的 PnL 和夏普比率等绩效指标计算接口。

## 文档维护指南


为确保README文件的编号体系完整性和一致性，建立以下文档同步维护机制：

### 1. 编号规范
1.1. 主章节编号采用连续递增的数字格式（如1, 2, 3...），避免跳号
1.2. 子章节编号采用点分十进制格式（如1.1, 1.2, 1.2.1...）
1.3. 同一层级的条目应保持编号格式统一

### 2. 添加新内容时的注意事项
2.1. 在现有章节后添加新章节时，需确保编号连续性
2.2. 如需插入章节，应相应调整后续章节的编号
2.3. 添加子条目时，应遵循该层级的编号规则

### 3. 定期检查
3.1. 每月定期检查文档编号的连续性和一致性
3.2. 发现编号问题时，应及时修正并更新相关引用
3.3. 确保新增内容遵循既定的编号规范
