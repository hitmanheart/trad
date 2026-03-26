# 板块数据接入方案（fix-bankuai）

> 创建日期：2026-02-28
> 状态：已落地（代码 + 单测通过）
> 决策优先级：DESIGN.md ＞ 用户指令 ＞ CLAUDE.md ＞ AI 默认判断

---

## 一、业务目标

在选股和交易决策中引入板块维度，支持以下分析场景：

- 发现当前强势板块、识别异动启动痕迹
- 评估板块持续强度（动量、换手率、市值变化）
- 查询板块内主要成分股，关联本地个股数据
- 为 4 个 AI trader（stable/trend/opportunistic/explorer）提供板块因子
- 为 MoE 选股器增加板块特征维度
- 未来支持回测板块归因、训练时引入板块特征

**核心原则**：以同花顺板块数据为 SSOT（唯一事实源），不迁就已有设计做映射，已有契约/分析器按 SSOT 重新适配。

---

## 二、关键信息（Tushare 同花顺板块 API）

### 2.1 积分要求

当前积分：5000，需升级到 6000（解锁"特色数据：概念板块和成分"）。

### 2.2 三个核心接口

#### ths_index — 板块列表

| 字段 | 类型 | 说明 |
|------|------|------|
| ts_code | str | 板块代码（如 885760.TI） |
| name | str | 板块名称（如"人工智能"） |
| count | int | 成分股数量 |
| exchange | str | 市场（A/HK/US） |
| list_date | str | 上市日期 |
| type | str | N=概念 I=行业 R=地域 S=Tushare特色 ST=风格 TH=主题 BB=大盘 |

- 积分：6000
- 单次最大 5000 行，一次可提取全部，**禁止循环提取**
- 更新频率：周更新足够（板块新增/更名不频繁）

#### ths_member — 板块成分股映射

| 字段 | 类型 | 说明 |
|------|------|------|
| ts_code | str | 板块代码 |
| con_code | str | 成分股代码（如 000001.SZ，与本地 symbol 一致） |
| con_name | str | 成分股名称 |
| weight | float | 权重（当前不可用） |
| in_date | str | 纳入日期（当前不可用） |
| out_date | str | 剔除日期（当前不可用） |
| is_new | str | 是否最新（Y/N） |

- 积分：6000
- 200 次/分钟，按板块代码循环提取
- 更新频率：周更新足够
- **关键**：`con_code` 与本地 `stock_daily` 的 `symbol` 字段直接映射

#### ths_daily — 板块K线（日行情）

| 字段 | 类型 | 说明 |
|------|------|------|
| ts_code | str | 板块代码 |
| trade_date | str | 交易日期 YYYYMMDD |
| open | float | 开盘点位 |
| high | float | 最高点位 |
| low | float | 最低点位 |
| close | float | 收盘点位 |
| pre_close | float | 昨收点位 |
| avg_price | float | 平均价 |
| change | float | 涨跌点位（绝对值） |
| pct_change | float | 涨跌幅（%） |
| vol | float | 成交量 |
| turnover_rate | float | 换手率 |
| total_mv | float | 总市值 |
| float_mv | float | 流通市值 |

- 积分：6000
- 单次最大 3000 行，可按代码+日期循环
- 更新频率：每日更新

### 2.3 数据量评估

| 数据 | 估算量 | 文件大小 |
|------|--------|---------|
| 板块列表（全量） | 概念~400 + 行业~60 + 其他~100 = ~560 行 | ~50 KB |
| 成分股映射（全量） | ~560 板块 × 平均 80 只 = ~45000 行 | ~2 MB |
| 板块K线（单日全板块） | ~560 行 | ~50 KB |

数据量很小，不存在性能或存储压力。

### 2.4 与本地数据的映射关系

```
ths_member.con_code  ←→  stock_daily.symbol  （如 000001.SZ）
ths_daily.ts_code    ←→  ths_index.ts_code   （如 885760.TI）
ths_member.ts_code   ←→  ths_index.ts_code   （板块代码关联）
```

映射键统一使用标准 A 股代码和同花顺板块代码，无需额外转换。

---

## 三、当前现状诊断

### 3.1 已有的（上层骨架）

| 层级 | 文件 | 内容 | 状态 |
|------|------|------|------|
| 契约层 | `share/contracts/market_env_contracts.py` | `ConceptDataContract`、`IndustryDataContract` | ⚠️ 需重写 |
| 类型层 | `share/types/market_environment_types.py` | `ConceptHeatInfo`、`MarketStateFeatures` | ⚠️ 需适配 |
| 接口层 | `share/interfaces/i_market_env_judge.py` | `judge_market_state(concept_data=, industry_data=)` | ⚠️ 需适配 |
| 分析器 | `zservices/market_env/data_adapters.py` | `ConceptHeatAnalyzer`（硬编码 concept_name/pct_chg/volume） | ⚠️ 需重写 |
| 分析器 | `strategies/sector_rotation_analyzer.py` | `SectorRotationAnalyzer`（行业轮动） | ⚠️ 需适配 |
| 特征工程 | `zcore/market_env/feature_engineering.py` | `_extract_concept_features()`、`_extract_industry_features()` | ⚠️ 需适配 |
| 选股特征 | `share/utils/stock_selection_features_v2.py` | `industry_code` 字段 | ⚠️ 需适配 |

### 3.2 已有设计与同花顺 SSOT 的关键差异

| 差异点 | 已有设计 | 同花顺实际 | 处理方式 |
|--------|---------|-----------|---------|
| 板块标识 | `concept_name`（文本名称） | `ts_code`（板块代码如 885760.TI） | **以 ts_code 为主键**，name 作为显示字段 |
| 涨跌幅字段名 | `pct_chg` | `pct_change` | 统一为 `pct_change` |
| 成交量字段名 | `volume` | `vol` | 统一为 `vol`（与 Tushare 原始字段一致） |
| 成交额 | `amount`（契约中有） | 无（ths_daily 不返回） | 移除 |
| 市值 | 无 | `total_mv` / `float_mv` | 新增 |
| 昨收/均价 | 无 | `pre_close` / `avg_price` | 新增 |
| 涨跌绝对值 | 无 | `change` | 新增 |
| 成分股映射 | **完全缺失** | `ths_member`（板块↔股票映射） | 新增契约 |
| 板块分类 | 无分类概念 | `type` 字段（N概念/I行业/R地域/ST风格/TH主题/BB大盘） | 新增 |
| PE/PB | `IndustryDataContract` 中有 | 无（ths_daily 不返回） | 移除 |

**核心决策**：不做字段映射/转换层，直接以同花顺原始字段名为 SSOT 重写契约。理由：
1. 避免映射层带来的维护成本和 bug 风险
2. 下游消费方直接使用 SSOT 字段名，语义清晰
3. 已有消费方（MarketEnvJudgeService / ConceptHeatAnalyzer / 测试用例）确实在使用 `concept_data`/`industry_data` 形态的数据（当前列名为 concept_name/pct_chg/volume 等），
   因此“直接删除旧契约/直接改接口签名”会带来真实回归风险，需要采用兼容迁移（先新增 SSOT 契约与数据源，再逐步适配消费方，最后再清理旧口径）。

### 3.3 完全缺失的（数据层）

- `DataType` 枚举中无板块类型
- 无下载配置、无存储路径、无落盘文件
- 无调度任务
- UI 数据管理页面无板块选项

---

## 四、改造工作项

### 阶段 1：数据层（trad_data / zinfra / config）— 单层变更

> 目标：板块数据能下载、存储、在 UI 中可见、可手动触发

#### 工作项 1.1：新增 DataType 枚举
- [x] 文件：`share/types/business/data_types.py`
- 新增 3 个枚举值：
  ```python
  THS_INDEX = "ths_index"           # 同花顺板块列表
  THS_MEMBER = "ths_member"         # 同花顺板块成分股映射
  THS_DAILY = "ths_daily"           # 同花顺板块K线（日行情）
  ```
- 新增分类方法 `is_sector_related()` 返回 True
- 更新 `normalize_data_type()` 别名映射

#### 工作项 1.2：配置下载策略
- [x] 文件：`config/data_download_config.py`
- **更新频率决策**：THS_INDEX / THS_MEMBER 归入 `MONTHLY_UPDATE_DATA_TYPES`（不新增周更新列表，复用现有月更新机制，需要时可手动触发刷新；理由：板块列表和成分股变动不频繁，月更新足够，且避免新增更新频率类别增加调度复杂度）
- THS_DAILY → `DAILY_UPDATE_DATA_TYPES`
- 在 `BATCH_API_CONFIG` 中配置 3 个 API：
  - THS_INDEX: `api="ths_index"`, `params={"exchange": "A"}`, `batch=False`（**下载全部类型 N/I/R/ST/TH/BB**，不在下载时过滤，数据量仅 ~560 行；按 type 字段过滤留给查询时处理，避免后续需要其他类型时重新改下载逻辑）
  - THS_MEMBER: `api="ths_member"`, 按板块代码循环调用（**依赖 THS_INDEX 已落盘**，见工作项 1.4）
  - THS_DAILY: `api="ths_daily"`, `params={"trade_date": "{date}"}`, `batch=True`
- 在 `STORAGE_MODE_CONFIG` 中配置：
  - THS_INDEX → `global_versioned`（全量快照）
  - THS_MEMBER → `global_versioned`（全量快照）
  - THS_DAILY → `date_based`（日快照）

#### 工作项 1.3：配置存储布局
- [x] 文件：`zservices/data/core/unified_storage_layout.py`
- `RAW_SUBDIR_BY_TYPE` 新增：
  ```python
  DataType.THS_INDEX: "sector/ths_index"
  DataType.THS_MEMBER: "sector/ths_member"
  DataType.THS_DAILY: "sector/ths_daily/daily"
  ```
- `FILE_SUFFIX_BY_TYPE` 新增对应后缀
- 落盘文件示例：
  ```
  trad_data/unified/raw/sector/
  ├── ths_index/
  │   └── ths_index_20260228.csv          # 板块列表（全量快照）
  ├── ths_member/
  │   └── ths_member_20260228.csv         # 成分股映射（全量快照）
  └── ths_daily/
      └── daily/
          └── 20260228_ths_daily.csv      # 板块日行情
  ```

#### 工作项 1.4：实现下载处理器
- [x] 文件：`zservices/data/extensions/tushare_download_handler.py`
- 新增 3 个下载方法：
  - `_download_ths_index()` — 调用 `pro.ths_index(exchange="A")`，一次拉全量（全部 type）
  - `_download_ths_member()` — 先读取最新已落盘的 ths_index CSV 获取板块代码列表，按代码循环调用 `pro.ths_member(ts_code=code)`，合并为一个 DataFrame
  - `_download_ths_daily(trade_date)` — 调用 `pro.ths_daily(trade_date=date)`
- 在 `download()` 主方法中添加分支
- 复用现有频率控制（`_wait_rate_limit`）和重试机制
- **跨 DataType 依赖处理**：THS_MEMBER 下载依赖 THS_INDEX 已落盘。处理方式：
  - 在 `_download_ths_member()` 内部读取本地最新 ths_index 文件获取板块代码列表
  - 如果本地无 ths_index 文件，先自动触发一次 THS_INDEX 下载（内部调用 `_download_ths_index()` 并落盘）
  - 在调度配置中确保 THS_INDEX 排在 THS_MEMBER 之前

#### 工作项 1.5：更新下载核心层
- [x] 文件：`zservices/data/core/unified_download_core.py`
- 在 `_get_api_method()` 中添加 3 个 API 映射
- [x] 文件：`zservices/data/data_type_specific_handler.py`
- 在 `_DATA_TYPE_CATEGORY_MAPPING` 中添加分类：**新增 `DataTypeCategory.SECTOR`**（不归入现有 STOCK/INDEX/FUND 分类，因为板块是独立的数据维度，语义上不属于个股也不属于指数）

#### 工作项 1.6：配置调度
- [x] 文件：`config/data_update_schedule.json`（说明：当前 scheduler 入口实际读取 `config/data_download_config.py` 的 *DAILY/MONTHLY_UPDATE_DATA_TYPES；本 JSON 在代码中无引用，因此本次以“调度入口生效”为准，不强行修改该文件，避免引入新的“伪入口”造成脑裂）
- THS_DAILY 已加入 `DAILY_UPDATE_DATA_TYPES`（日更）
- THS_INDEX / THS_MEMBER 已加入 `MONTHLY_UPDATE_DATA_TYPES`（月更；需要时可手动触发）

#### 工作项 1.7：UI 同步
- [x] 文件：`zservices/data/data_download_web_service.py`
- 确认新 DataType 在快照映射 `_get_snapshot_data_type_mapping()` 中正确注册
- 确认 global_versioned 类型的 SSOT 状态展示逻辑兼容
- [x] 文件：`zui/pages/data_management_page_modules/simplified_download_tab.py`（确认无需改代码：UI 通过 `*_UPDATE_DATA_TYPES` 自动渲染；新 DataType 会自动出现）
- 确认新类型在 UI 数据管理页面自动显示（通过 DAILY/MONTHLY 列表自动渲染）
- 如 global_versioned 类型有特殊展示逻辑，确认 THS_INDEX/THS_MEMBER 适配

#### 工作项 1.8：治理注册
- [x] 文件：`zinfra/governance/tushare_data_initializer.py`
- 为 3 个新 DataType 添加治理定义（API 信息、字段列表、质量规则）

#### 工作项 1.9：文档更新
- [x] 文件：`trad_data/unified/raw/DATA_CATALOG.md` — 新增 sector 目录说明
- [x] 文件：`docs/DATA_TYPE_CLASSIFICATION_AND_DOWNLOAD_STRATEGY.md` — 新增板块数据分类说明

#### 工作项 1.10：测试
- [x] 契约测试：DataType 枚举一致性（`tests/core/test_share_normalize_data_type_contract.py`）
- [x] 下载测试：3 个下载方法的单元测试（mock Tushare API）（`tests/unit/test_tushare_download_handler_ths_sector.py`）
- [x] 存储测试：文件落盘路径和格式验证（`tests/unit/test_unified_download_core_ths_sector_paths.py`）
- [x] 集成测试（最小闭环）：落盘文件 → UnifiedDataManager 读取（`tests/unit/zinfra/persistence/test_unified_data_manager_sector_loaders.py`）

#### 实施中发现并修复（关键）
- [x] `global_versioned` 读取正则写错导致 `load_sector_index()` 永远匹配不到文件名（后果：板块列表读空，后续板块类型/名称映射失效，影响选股/市场环境判断的“板块维度”赚钱能力）。修复：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`，验证：`python -m pytest -q tests/unit/zinfra/persistence/test_unified_data_manager_sector_loaders.py`。
- [x] THS_DAILY 被纳入日更快照入口 `download_date_snapshot()` 但 `_get_snapshot_rel_path()` 缺少分支（后果：日更跑到 THS_DAILY 时直接 ValueError 中断，影响周更/日更数据链路稳定性）。修复：`zservices/data/core/unified_download_core.py`，验证：`python -m pytest -q tests/unit/test_unified_download_core_ths_sector_paths.py`。

### 阶段 2：契约层重写（share）— 单层变更

> 目标：以同花顺 SSOT 字段重写板块数据契约，为上层消费方提供稳定接口

#### 工作项 2.1：重写板块行情契约
- [x] 文件：`share/contracts/market_env_contracts.py`
- **不直接删除** 现有 `ConceptDataContract` 和 `IndustryDataContract`（反脑裂复核：当前存在 service/test 的直接/间接依赖）。
  - 推荐做法（最省心）：保留旧契约作为“兼容面”，新增 THS_* 新契约作为 SSOT；旧契约标注 deprecated（人话：将废弃）并写清“清理窗口 + 验证命令”。
  - 备选做法（更干净但更危险）：一次性删除旧契约并同步全仓适配；代价是回归面更大，且违反本文件的“单层变更/渐进迁移”节奏。
- 新增 `ThsSectorDailyContract`（以 ths_daily 原始字段为准）：
  ```python
  @dataclass
  class ThsSectorDailyContract:
      """同花顺板块日行情契约（SSOT：ths_daily 原始字段）"""
      ts_code: str           # 板块代码（如 885760.TI）
      trade_date: str        # 交易日期 YYYYMMDD
      open: float            # 开盘点位
      high: float            # 最高点位
      low: float             # 最低点位
      close: float           # 收盘点位
      pre_close: float       # 昨收点位
      avg_price: float       # 平均价
      change: float          # 涨跌点位
      pct_change: float      # 涨跌幅（%）
      vol: float             # 成交量
      turnover_rate: float   # 换手率
      total_mv: float | None = None   # 总市值
      float_mv: float | None = None   # 流通市值
  ```

#### 工作项 2.2：新增板块列表契约
- [x] 文件：`share/contracts/market_env_contracts.py`
- 新增 `ThsSectorIndexContract`（以 ths_index 原始字段为准）：
  ```python
  @dataclass
  class ThsSectorIndexContract:
      """同花顺板块列表契约（SSOT：ths_index 原始字段）"""
      ts_code: str           # 板块代码
      name: str              # 板块名称
      count: int             # 成分股数量
      exchange: str          # 市场
      list_date: str         # 上市日期
      type: str              # N=概念 I=行业 R=地域 ST=风格 TH=主题 BB=大盘
  ```

#### 工作项 2.3：新增成分股映射契约
- [x] 文件：`share/contracts/market_env_contracts.py`
- 新增 `ThsSectorMemberContract`（以 ths_member 原始字段为准）：
  ```python
  @dataclass
  class ThsSectorMemberContract:
      """同花顺板块成分股映射契约（SSOT：ths_member 原始字段）"""
      ts_code: str           # 板块代码
      con_code: str          # 成分股代码（与本地 symbol 一致）
      con_name: str          # 成分股名称
      is_new: str | None = None  # 是否最新（Y/N）
  ```

#### 工作项 2.4：更新类型定义
- [x] 文件：`share/types/market_environment_types.py`
- 更新 `SectorHeatInfo`：以 `ts_code` 作为主键（可选 `name` 仅用于展示），字段名对齐 SSOT
- 更新 `MarketStateFeatures` 中板块相关字段

#### 工作项 2.5：更新接口定义
- [x] 文件：`share/interfaces/i_market_env_judge.py`
- `judge_market_state()` 已做 **破坏性收敛**：全仓统一为板块口径输入（SSOT：ths_daily/ths_index/ths_member），不再接受 `concept_data/industry_data`（原因：用户明确要求“默认启用板块 + 老口径可安全删除”，避免开关遗忘导致能力长期不生效）。
- 默认行为：若调用方不传 `sector_daily_data`，`MarketEnvJudgeService` 会按 trade_date 自动从本地 unified/raw 加载（只读 SSOT，不触发隐式下载）。
- `analyze_concept_heat()` 重命名为 `analyze_sector_heat()`，参数类型对齐 `ThsSectorDailyContract`

#### 工作项 2.6：适配选股特征（share 层）
- [x] 文件：`share/utils/stock_selection_features_v2.py`
- `industry_code` 改为基于 `ths_member` 映射的板块编码
- 可新增板块强弱特征（所属板块的 pct_change、turnover_rate 等）
- 注意：此文件属于 `share` 层，归入阶段 2 而非阶段 3

#### 工作项 2.7：测试
- [x] 契约测试：新契约字段与 ths_daily/ths_index/ths_member 实际返回字段一致性验证（`tests/unit/share/contracts/test_ths_sector_contracts.py`）

### 阶段 3：消费方适配（zservices / strategies / zcore）— 按模块逐个适配

> 目标：已有的板块分析器、特征工程、选股特征对接新契约

#### 工作项 3.1：重写概念热度分析器
- [x] 文件：`zservices/market_env/data_adapters.py`
- `SectorHeatAnalyzer`（板块热度分析器）仅接受 ths_daily 口径；已删除 legacy concept_data 兼容与别名（原因：避免旧口径继续流入导致口径漂移/脑裂）。
- 内部字段引用全部对齐 SSOT：
  - **以 `ts_code` 为主键工作**，`name` 仅在最终输出/展示时从 ths_index 查找（不在分析过程中做 join）
  - `pct_chg` → `pct_change`
  - `volume` → `vol`
  - 新增 `turnover_rate`、`total_mv` 等维度的热度计算

#### 工作项 3.2：适配行业轮动分析器
- [x] 文件：`strategies/sector_rotation_analyzer.py`（最小适配：兼容 `vol`/`volume` 字段；该分析器当前未在主链路使用，避免过度改造引入语义风险）
- 输入数据格式对齐 `ThsSectorDailyContract`
- `returns` DataFrame 列名使用 `ts_code`（板块代码）
- 通过 `ths_index` 的 `type` 字段区分概念/行业

#### 工作项 3.3：适配特征工程
- [x] 文件：`zcore/market_env/feature_engineering.py`
- `UnifiedMarketFeatureEngineer / MarketFeatureEngineer` 的输入已统一为 `sector_daily_data`（ths_daily 口径），不再接受 `concept_data/industry_data`。

#### 工作项 3.4：新增 UnifiedDataManager 板块数据读取方法
- [x] 文件：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`（通过 mixin 挂载到 UnifiedDataManager）
- [x] 文件：`share/interfaces/i_unified_data_manager.py`（接口补齐，避免上层依赖“隐式方法”）
- 新增方法：
  - `load_sector_index()` — 读取板块列表（最新 global_versioned 快照）
  - `load_sector_member(date=None)` — 读取成分股映射（指定日期或最新快照）
  - `load_sector_daily(ts_code=None, start_date=None, end_date=None)` — 读取板块K线
  - `get_stock_sectors(con_code, date=None)` — 反向查询：某股票属于哪些板块
- 注意：此文件属于 `zinfra` 层，但作为数据读取接口被上层消费方依赖，需在阶段 3 实现以支撑分析器和特征工程

#### 工作项 3.5：打通 MarketEnvJudgeService
- [x] 文件：`zservices/market_env/market_env_judge_service.py`
- `judge_market_state()` 默认启用板块：若调用方未传 `sector_daily_data`，会自动从 `get_local_unified_data_manager()` 加载本地 SSOT（只读）。

#### 工作项 3.5.1：全仓调研记录（确保老口径可安全删除）
- 目标：找出所有 legacy `concept_data/industry_data` 入口与调用点，逐个替换为板块口径，并删除无引用的旧代码，防止口径漂移影响赚钱能力。
- 检索关键词：`concept_data`、`industry_data`、`ConceptHeatInfo`、`analyze_concept_heat`、`judge_market_state_v2`、`ConceptDataContract`、`IndustryDataContract`
- 命中并处理的文件清单（核心）：
  - `share/contracts/market_env_contracts.py`：删除 legacy Concept/Industry 契约；输入契约改为 sector_*；IOAlignmentMatrix 同步
  - `share/contracts/__init__.py`：移除 ConceptDataContract export
  - `share/types/market_environment_types.py`：ConceptHeatInfo → SectorHeatInfo
  - `share/interfaces/i_market_env_judge.py`：接口收敛为板块口径；移除 v2/旧抽象基类
  - `zservices/market_env/data_adapters.py`：仅保留板块热度分析器（ths_daily 口径）
  - `zservices/market_env/market_env_judge_service_heavy_mixin.py`：judge_market_state 收敛为板块口径 + SSOT 自动加载
  - `zservices/market_env/market_env_judge_service.py`：移除 judge_market_state_v2 / analyze_concept_heat
  - `zcore/market_env/feature_engineering.py`：特征工程入口改为 sector_daily_data
  - `zcore/market_state/state_provider.py`：不再接受 concept/industry；依赖 judge_market_state 的 SSOT 自动加载
  - `zui/pages/trading_plan_page.py`：调用 judge_market_state 只传 index_data/macro/timestamp
  - `strategies/strategy_evaluator_selector.py`：调用 judge_market_state 只传 index_data/macro/timestamp
- 验收（必须通过）：
  - `docker compose exec -T app sh -lc "python -m pytest -q tests/unit/test_market_env_judge.py tests/unit/zservices/market_env/test_sector_heat_analyzer.py tests/zservices/market_env/test_market_env_judge_service_fallback_evidence.py"`

#### 工作项 3.6：更新组合根（如需 DI 注册）
- [x] 文件：`bootstrap_app_services.py`（确认本次无需 DI 注册：分析器由 `MarketEnvJudgeService` 内部创建/调用）
- 如果阶段 3 新增了需要 DI 注册的服务（如 `SectorHeatAnalyzer` 需要注入），在组合根中注册
- 如果分析器仍由 `MarketEnvJudgeService` 内部创建（无需 DI），则此项跳过

#### 工作项 3.7：测试
- [x] 各分析器的单元测试（使用 mock 板块数据）（`tests/unit/zservices/market_env/test_sector_heat_analyzer.py`）
- [x] 特征工程输出验证（覆盖 `pct_chg`/`pct_change` 兼容，见 `tests/unit/zservices/market_env/test_sector_heat_analyzer.py`）

### 阶段 4：回测 / 选股 / 训练默认启用板块（已实施）

> 目标：避免“记得开开关”导致板块能力长期不生效；让选股与 RL 训练默认吃到板块维度信息（更贴近真实赚钱场景）。

#### 4A：SectorFeatureProvider（板块特征提供器）
- [x] 文件：`zservices/sector/sector_feature_provider.py`
- 作用：从本地 SSOT（ths_member + ths_daily）推导“股票×日期”的板块聚合特征：
  - `sector_pct_change`（所属板块平均涨跌幅）
  - `sector_turnover_rate`（所属板块平均换手）
  - `sector_count`（所属板块数量）
- 约束：只读本地 unified/raw；不触发隐式下载；带缓存/范围预加载（prepare_range）
- [x] 单测：`tests/unit/zservices/sector/test_sector_feature_provider.py`

#### 4B：选股链路默认启用板块特征（LGBM ranker）
- [x] 文件：`strategies/stock_selector_lgbm_ranker.py`
- 行为：当 `feature_set_version` 为 v3/v4 时，默认 best-effort 注入 `sector_*` 特征，并在 diag 输出覆盖率（防止静默失效）。
- [x] 回归测试：`tests/strategies/test_stock_selector_lgbm_ranker.py`

#### 4C：RL 训练链路默认启用板块特征
- [x] 文件：`zservices/training/rl_training_runtime.py`
  - 默认 `enable_sector_features=True`（可通过 meta 覆盖，但默认开启）
  - 训练前把 `sector_*` 合并进每只股票的 OHLCV DataFrame，并把覆盖率写入 run manifest（防脑裂）
- [x] 文件：`strategies/ai_traders/trader_stable.py`
  - `TradingEnv` 增加 `enable_sector_features` 开关（默认 False 保持兼容；训练侧显式开启）
  - 观察空间（_get_state）在启用时追加 `sector_*`（Env 内不读盘/下载）

#### 4D：低风险 / 低复杂度的板块特征扩展（仅方案，不实施）

- 状态：未实施（仅方案；避免后续误以为“已经有这些特征/已经生效”导致结论漂移）

> 目标：在不引入新的 SSOT 依赖、不引入横截面 rank、不卡性能的前提下，让板块信息更“可学习”（更贴近赚钱）。

- 方案范围（只做“派生特征”，不改变数据源）
  - 基础输入仍是 4A 的 3 列：`sector_pct_change` / `sector_turnover_rate` / `sector_count`
  - 在 **同一只股票的板块聚合序列** 上做滚动统计（rolling），不新增任何外部 join

- 推荐新增特征（低风险优先）
  - `sector_pct_change_ma5`：近 5 日均值（板块短期动量）
  - `sector_pct_change_ma20`：近 20 日均值（板块中期动量）
  - `sector_pct_change_std20`：近 20 日标准差（板块波动强度）
  - `sector_turnover_rate_ma5`：近 5 日均值（板块热度/活跃度）

- 实现落点（不新增新模块）
  - 文件：`zservices/sector/sector_feature_provider.py`
  - 位置：在 `build_stock_sector_feature_frame()` 生成 `sector_*` 3 列之后，追加 rolling 派生列
  - 约束：缺失数据保持 NaN（由下游模型处理），不做“造假兜底”

- 验收标准（DoD）
  - 单测：`tests/unit/zservices/sector/test_sector_feature_provider.py` 新增 1 个用例
    - 输入 20+ 日的伪造 sector 序列，断言 rolling 均值/波动列计算正确
  - 选股覆盖率：`strategies/stock_selector_lgbm_ranker.py` 的 diag 里 `sector_features` 统计不为 0
  - 训练覆盖率：每个 RL run 的 `manifest.json` 内 `metadata.sector_features.coverage` 中
    - `pct_change_nonnull_ratio` / `turnover_rate_nonnull_ratio` 不为 0（否则说明特征未喂进去）

- 明确不做（避免复杂度飙升）
  - 不做 `sector_rank`（需要全板块横截面排序，缓存/性能/口径更复杂）
  - 不做“板块内上涨家数/广度”类特征（需要扫成分股全市场，I/O 重）
  - 不做精确 PIT 成分股历史回放（ths_member in/out 不可用，强做会产生回测口径幻觉）

#### 4.1 回测引擎（本阶段不改语义）
- 结论：回测引擎本身仍不改动（只执行信号/计算收益）；板块能力的主要消费点在策略层（generate_signals）。
- 后续：如要做“板块归因报告/组合归因”，再单独立项（避免本阶段误触回测语义）。

---

## 五、反脑裂检索记录

### 检索关键词（10 个）

1. `DataType` — 枚举定义和所有使用位置
2. `concept_data` — 概念数据的传入和消费
3. `industry_data` — 行业数据的传入和消费
4. `sector_rotation` — 行业轮动分析器
5. `ConceptHeatAnalyzer` — 概念热度分析器
6. `ths_index` / `ths_member` / `ths_daily` — 确认项目中无已有实现
7. `BATCH_API_CONFIG` — 下载配置注册点
8. `STORAGE_MODE_CONFIG` — 存储模式注册点
9. `simplified_download_tab` — UI 数据管理页面
10. `data_download_web_service` — Web 服务层数据类型引用

### 关键命中摘要

| # | 命中 | 结论 |
|---|------|------|
| 1 | `DataType` 枚举已存在多类数据类型，但无板块相关 | **新增**（THS_INDEX/THS_MEMBER/THS_DAILY） |
| 2 | `concept_data` 在接口/服务/特征工程中作为可选参数：生产链路常见为 None，但测试/分析路径会构造 DataFrame | **适配**（接入真实数据时必须保持兼容） |
| 3 | `industry_data` 同上：生产链路常见为 None，但测试/分析路径会构造 DataFrame | **适配** |
| 4 | `SectorRotationAnalyzer` 已实现但无数据源 | **适配**（对接 ths_daily） |
| 5 | `ConceptHeatAnalyzer` 已实现，硬编码 concept_name/pct_chg/volume | **重写**（对齐 SSOT 字段） |
| 6 | 项目中无任何 ths_index/ths_member/ths_daily 引用 | **新增**（无冲突） |
| 7 | `BATCH_API_CONFIG` 有 12 个配置 | **扩展**（新增 3 个） |
| 8 | `STORAGE_MODE_CONFIG` 有 15 个配置 | **扩展**（新增 3 个） |
| 9 | UI 通过 DAILY/MONTHLY 列表自动渲染 | **确认兼容性** |
| 10 | Web 服务层有快照映射需更新 | **扩展** |

---

## 六、实施顺序与依赖关系

```
阶段 1（数据层）  ──→  阶段 2（契约层）  ──→  阶段 3（消费方适配）
   ↓                                              ↓
 可独立验证：                                   可独立验证：
 下载→存储→UI可见                              分析器输出正确
```

- 阶段 1 完成后即可手动下载板块数据并在 UI 中查看
- 阶段 2 可与阶段 1 并行（契约定义不依赖数据落盘）
- 阶段 3 依赖阶段 1（需要真实数据）和阶段 2（需要新契约）
- 阶段 4 已落地：选股与 RL 训练默认启用板块特征（见「阶段 4」）

## 七、风险与注意事项

1. **积分门槛**：必须先升级到 6000 积分，否则 API 调用会被拒绝
2. **ths_member 频率限制**：200 次/分钟，全量 ~560 个板块需要约 3 分钟，需确保频率控制正确
3. **ths_member 的 in_date/out_date/weight 当前不可用**：回测 PIT 对齐只能用快照降级方案
4. **板块分类的 type 字段**：已决策下载全部类型（N/I/R/ST/TH/BB），按 type 字段过滤留给查询时处理
5. **已有契约废弃**：`ConceptDataContract` 和 `IndustryDataContract` 废弃后，需确认无其他消费方依赖（调研结论：当前全部传 None，无历史数据兼容负担）
6. **单层变更原则**：阶段 1/2/3 严格分阶段提交，不跨层
