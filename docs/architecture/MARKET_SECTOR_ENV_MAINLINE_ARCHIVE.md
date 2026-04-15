# 文件路径：docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件名：MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件职责：归档 Market / Sector 环境输入增强主线的长期统一方案、阶段收口结论、关键边界与冻结项，避免后续市场环境与板块能力再次脑裂。

创建日期：2026-03-18
状态：🟩 主链已收口（Phase 0 / A / B / D 已完成；Phase C 已完成 `C1 / C6` 的第一轮正式落地，`C1.5~C5` 统一转入冻结观察区；Phase E 已完成 `E1 / E3`，并补了周度串行工作流、`sector_env latest` 留痕，以及 `market_env` 正式主链收口为“单一 active 模型”。注意：文内若提到“当前正式 observation = d1_observation_v5”，仅代表当时阶段语境；自 `2026-04-07` 起，当前正式 observation 已升级为 `d1_observation_v8_sector10`，市场/板块 facts 仍是其中一部分输入；`E2 / E4` 默认冻结，不应误读为“当前仍有高必要主线待开发”）

约束（最高优先级：`DESIGN.md`）：
- 本文档只解决“如何给 trader 的 RL 提供更好的市场环境 / 板块环境事实输入”，不恢复任何市场环境买卖指引主链。
- 本文档必须坚持 `facts-only`（只提供事实，不给买卖答案）原则；禁止把 `market_suggested_cap_factor / market_recommended_position_size / market_env_trader_suggestion` 这类建议型字段重新喂给 trader RL。
- 本文档必须建立在当前正式 RL 主线之上：正式训练入口仍只有 `zservices/training/rl_training_runtime.py`。
- 本文档默认不把 MarketEnv 做成“第二个交易大脑”；MarketEnv 只负责描述盘面事实，最终买卖与仓位仍由 trader RL 自己学习。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）
  - 把当前项目里的“大盘环境 + 板块环境”能力收口成一条干净统一的 RL 输入主线，让 trader RL 更真实地看见市场阶段、强弱、波动、热点与拥挤变化。

- 为什么要做（贴近炒股赚钱）
  - 现在 RL 虽然已经能看到一部分大盘和板块信息，但还不够完整，也不够统一。继续这样下去，模型容易学到“半截盘感”，看得到大盘方向，却看不清板块热度、强度持续性和市场宽度，最终会影响买卖节奏和回撤控制。

- 做完如何判断有没有用（验收）
  - 要同时看 3 件事：
    - 训练输入层：RL observation 里是否稳定接上了约定好的市场 / 板块事实字段；
    - 数据质量层：字段覆盖率、回退率、默认值占比是否可接受；
    - 赚钱验证层：正式 `offline_eval / promotion_evidence / phase25` 是否能看到“加入市场/板块事实输入后，收益质量或稳定性更好”，而不是只看到字段变多。
    - 自动运行层：scheduler 是否真的按约定频率产出最新环境模型，trader 在生成策略前是否真的读到了“最新已发布模型 + 当日事实数据”。

- 当前收口结论（2026-04-05）
  - 当前正式 market / sector facts-only 输入主线已经落地。
  - 本文档不再保留高必要新增开发项；后续默认只保留冻结边界与历史来路说明。
  - 若未来要重开更强环境模型路线，必须基于新的正式证据重新立项，不直接继续执行本文旧阶段清单。
  - 自 `2026-04-15` 起，根目录历史实施稿 `fix-marketenv-gpt.md`、`fix-sectorenv-gpt.md` 的剩余有效信息统一并入本文；后续默认只看本文、`README.md`、`PROJECT_CONTRACTS.md`、`MODEL_VERSION_REGISTRY.md` 了解当前环境主线，不再回根目录追旧阶段长文。

- 当前最值得记住的人话（2026-04 补充收口）
  - `MarketEnv` 当前正式 active profile 已是 `index_core_v5`，旧 `index_core_v2 / v3 / v4` 只保留历史回放、对照验证与未来 challenger，不再默认指导正式链路。
  - `SectorEnv` 当前正式价值不是“第二交易大脑”，而是给 RL / 治理链提供 facts-only（只提供事实，不给买卖答案）输入与验证闭环。
  - 后续若只是想知道“现在环境链怎么跑”，优先看当前代码与正式 SSOT；若只是想追溯来路，看本文即可，不再需要根目录历史方案长文。

---

## 1）Step 1：需求理解（把业务目标讲清）

- 业务目标
  - 让 trader RL 更像真实交易员一样理解盘面背景，而不是只盯单只股票的技术面。
  - 把“市场环境”和“板块热点/强度”统一收口进同一条 RL 输入主线，避免不同模块各自算一套、说一套。
  - 明确哪些模块是正式主线、哪些只是治理/展示/监控侧能力，避免后续继续脑裂开发。

- 直接收益（贴近炒股赚钱）
  - 当市场整体走弱或高波动时，RL 更容易学会收缩风险，而不是把单票信号误当成全市场都能打。
  - 当热点板块持续强化、板块资金流扩张时，RL 更容易学会“顺风做强”，而不是把所有个股机会当成独立事件。
  - 当热点退潮、板块广度转差时，RL 更容易学会减仓或不追高，降低回撤。

- 影响模块
  - RL 输入主链：
    - `zservices/training/rl_training_runtime.py`
    - `zservices/training/rl_training_runtime_market_env.py`
    - `strategies/ai_traders/trader_stable_observation.py`
  - 市场环境事实层：
    - `zservices/market_env/market_env_judge_service.py`
    - `zservices/market_env/market_env_judge_service_heavy_mixin.py`
    - `zcore/market_env/feature_engineering.py`
  - 板块事实层：
    - `zservices/sector/sector_feature_provider.py`
    - `zservices/market_env/data_adapters.py`
  - 契约 / 文档：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`

- 输入输出
  - 输入：本地 `index_daily`、`ths_daily`、`ths_index`、`ths_member`、`sector_moneyflow_ind`、`sector_moneyflow_cnt` 等 SSOT 数据。
  - 输出：只输出给 trader RL 使用的“市场 / 板块事实字段”，不输出任何买卖建议字段。
  - 运行节奏：
    - `daily facts`：市场数据与板块数据按交易日持续提供；
    - `market model / sector model`：当前统一按周度串行工作流刷新；
    - 若后续 `Phase E` 证据表明某一侧降频更值钱，再单独调整，但必须保持 scheduler 正式链路单一；
    - `trader`：每次生成策略前都消费“最新已发布环境模型 + 当日事实数据”。

- 与长期演化关系
  - 这条主线是 RL 赚钱能力优化的“输入层地基”。
  - 如果不先收口，后面哪怕继续训练更久、调 reward、更换算法，也很难分清到底是“模型变强了”，还是“输入层本来就没喂对”。

---

## 2）Step 2：方案对比（先比较，再定主线）

### 方案 A：统一 facts-only 输入主线（推荐）

- 方案定义
  - 保留 `MarketEnv` 作为“市场阶段事实编码器”；
  - 保留 `SectorFeatureProvider` 作为“板块/行业/概念事实提供器”；
  - 统一整理出一份给 trader RL 使用的 `market + sector facts` 输入契约；
  - 明确禁止建议型字段进入 RL。

- 为什么推荐
  - 最省心：不改 trader RL 单脑结构，不引入第二个市场判断大脑。
  - 最贴近赚钱：让 RL 自己学“什么时候市场差、热点强不强、板块是否持续”，而不是规则替它做决定。
  - 最干净：能把当前分散在计划生成、监控、MoE 适配里的市场环境能力分清边界。

- 代价
  - 需要补一轮契约、数据清单、字段映射和测试。
  - 短期不会因为多了文档或字段就立刻更赚钱，需要后续通过正式训练和正式回放验证。

### 方案 B：把 MarketEnv 做成“更强建议器”

- 方案定义
  - 让 MarketEnv 直接输出仓位建议、trader 建议、风险 cap 等更强决策信号。

- 不推荐原因
  - 这会让 MarketEnv 从“环境事实层”滑到“交易指导层”，容易和 trader RL 抢大脑。
  - 会让后续很难分清：到底是 RL 学会了，还是外部建议在替它交易。
  - 与当前项目“RL 成为唯一交易大脑”的方向冲突。

### 当前结论

- 推荐方案：`方案 A`
- 备选方案：`方案 B`
- 当前停止条件
  - 如果某个增强项会让 MarketEnv 开始给买卖答案，而不是提供环境事实，则不进入当前主线。

---

## 3）Step 3：关键确认点（按当前已确认方向写死）

- 已确认边界
  - MarketEnv / Sector 能力的目标是“提供环境数据给 RL”，不是给出交易指令。
  - trader RL 仍是唯一交易大脑。
  - 当前项目不接受再把建议型字段重新塞回 RL。

- 正式禁止进入 trader RL 的字段
  - `market_suggested_cap_factor`
  - `market_recommended_position_size`
  - `market_env_trader_suggestion`

- 正式允许进入 trader RL 的字段类型
  - 市场阶段事实
  - 趋势方向 / 强度事实
  - 波动状态事实
  - 市场宽度事实
  - 板块热度 / 强度 / 资金流 / 持续性事实

---

## 4）Step 4：反脑裂调研（先检索，再给结论）

- 检索关键词（不超过 10 个）
  - `MarketEnvJudgeService`
  - `SectorFeatureProvider`
  - `SectorHeatAnalyzer`
  - `market_env`
  - `sector_pct_change`
  - `industry_net_amount`
  - `concept_net_amount`
  - `market_env_trader_suggestion`
  - `market_env_gating_adapter`
  - `sector_rotation_analyzer`

- 关键命中摘要（不超过 10 条）
  - `zservices/training/rl_training_runtime_market_env.py` 当前负责把 market_env 6 个事实字段并进 RL 训练数据。
  - `zservices/market_env/market_env_judge_service.py` 是当前正式的市场环境判断服务。
  - `zservices/sector/sector_feature_provider.py` 已经把板块涨跌、换手、行业/概念资金流并进 RL observation 主线。
  - `zservices/market_env/data_adapters.py::SectorHeatAnalyzer` 能算板块热度，但当前没有直接并进 RL 的 market_env 6 字段。
  - `rl_training_runtime_market_env.py` 当前对 MarketEnv 的调用是 `extract_market_features(index_data=...)`，**当前 RL 这条 market_env 路径本质上还是 index-only**（人话：主要看大盘，不直接吃板块数据）。
  - `MarketEnvJudgeService._features_to_array()` 当前真正喂给模型的只有少量特征，很多宽度/板块信息没有真正进入模型数组。
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py` 属于交易计划治理/证据链，不是 RL 输入主线。
  - `zservices/trading/market_env_trader_weight_calibration_service.py` 明确写的是 `monitoring-only`，不应误当成 RL 输入层。
  - `share/utils/market_env_gating_adapter.py` 服务的是 MoE gating 适配，不是 trader RL 市场环境主线。
  - `strategies/sector_rotation_analyzer.py` 当前调研未发现正式源码引用，属于疑似历史残留能力，不应作为当前 RL 板块主线扩展落点。

- 本次方案结论
  - 类型：`扩展 + 收口`
  - 不是：重写 trader RL
  - 不是：恢复市场环境建议交易
  - 不是：再长出第二套板块判断主链

---

## 5）当前现状（代码事实，防止脑裂）

### 5.1 当前 RL 主链到底用了什么

- 当前 RL market_env 主链
  - 生产入口：`zservices/training/rl_training_runtime.py`
  - helper 收口：`zservices/training/rl_training_runtime_market_env.py`
  - 自 `2026-03-19` 起，`market_env` 内部入模特征契约也正式收口为单一 profile：`expanded_v1(19 维)`；旧 `baseline_v1(7 维)` 只作为历史遗留产物，不再允许进入正式加载链路。
  - 当前输出给 RL 的固定 6 个事实字段：
    - `market_environment_code`
    - `market_env_confidence`
    - `market_risk_level_code`
    - `market_trend_direction_code`
    - `market_trend_strength`
    - `market_volatility_state_code`

- 当前 RL 板块主链
  - 提供器：`zservices/sector/sector_feature_provider.py`
  - 已进入 observation 的板块相关字段：
    - `sector_pct_change`
    - `sector_turnover_rate`
    - `sector_count`
    - `industry_net_amount`
    - `industry_net_amount_rate`
    - `concept_net_amount`
    - `concept_net_amount_rate`

### 5.1.1 当前 observation 基线版本

- 当前正式 observation 基线不是 `v1`
  - 这份文档当时记录的正式 `observation_schema_version` 基线是 `d1_observation_v3`
  - 按当前统一版本治理，历史基础版本是 `d1_observation_v4`
  - 这份文档对应阶段里，正式主线曾升级到 `d1_observation_v5`
  - 但按当前统一版本治理，正式主线已进一步升级为 `d1_observation_v8_sector10`
  - 人话：市场/板块 facts 没有被拿掉，而是先并进 `v5`，之后又在 `v8_sector10` 里保留成熟板块事实、移除 4 个失真弱字段
  - 已确认落点：
    - `strategies/ai_traders/trader_stable_observation.py`
    - `config/training_schedule.json`

- 对后续实施的影响
  - 如果后续只是替换 MarketEnv 内部模型、但 trader / RL observation 字段不变，可以不升级 observation 大版本；
  - 本轮新增 `sector summary facts` 后，历史上曾把正式 observation 从 `d1_observation_v2` 升到 `d1_observation_v3`
  - 按当前统一口径，这条能力已先吸收进 `d1_observation_v5`，后续又继续收口进 `d1_observation_v8_sector10` 正式主线
  - 后续只有当 trader / RL 的正式 observation 字段清单或结构再次发生变化时，才继续升级下一版。

### 5.2 当前 MarketEnv 的真实问题

- 不是完全没用
  - 它已经让 RL 能看到“大盘处于什么状态”。

- 但还不够成熟
  - 当前 RL 这条 market_env 路径主要还是 `index-only`；
  - `MarketEnvJudgeService._features_to_array()` 当前实际入模特征偏少；
  - `trend_strength` 现在偏简化，主要还是靠 `RSI` 风格判断；
  - `volatility_state` 现在偏简化，主要按波动率阈值分层；
  - 板块热点/强度虽然有能力模块，但还没有统一进入 RL 这条 market_env 主链。

### 5.2.1 当前特征差距要量化，不只说“偏少”

- 当前代码事实（已核对）
  - `zcore/market_env/feature_engineering.py` 当前可产出约 `33` 个候选特征名；
  - `MarketEnvJudgeService._features_to_array()` 当前真正送进模型的只有 `7` 个；
  - `rl_training_runtime_market_env.py` 输出给 RL 的 `6` 个字段是“环境摘要编码”，不是原始候选特征本身。

- 人话解释
  - 当前不是“还有 2-3 个特征没接上”，而是“候选特征仓库已经不小，但真正吃进模型的还很少”。

- 当前实施提醒
  - 后续 Phase B / C 必须先补一张正式的特征清单：
    - `候选特征`
    - `是否已进入 MarketStateFeatures`
    - `是否已进入训练矩阵`
    - `是否已进入 trader / RL observation`
    - `业务价值优先级`

### 5.3 当前项目里“其他市场/板块相关脚本”怎么分类

#### A. 正式 RL 输入主线（允许继续增强）

- `zservices/training/rl_training_runtime_market_env.py`
- `zservices/market_env/market_env_judge_service.py`
- `zservices/market_env/market_env_judge_service_heavy_mixin.py`
- `zcore/market_env/feature_engineering.py`
- `zservices/sector/sector_feature_provider.py`
- `zservices/market_env/data_adapters.py`

#### B. 治理 / 计划 / 监控侧（允许保留，但禁止当成 RL 主线扩展点）

- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py`
  - 作用：计划生成阶段的 MarketEnv evidence / trader suggestion（facts-only / diagnostics）
  - 边界：不应作为 trader RL 的 market_env 输入增强落点

- `zservices/trading/market_env_trader_weight_calibration_service.py`
  - 作用：根据离线评估历史生成 `MarketEnv -> Trader` 权重影响报告
  - 边界：监控/治理用途，不应反向进入 RL 输入层

- `share/utils/market_env_gating_adapter.py`
  - 作用：把 MarketEnv 概率分布薄适配给 MoE gating
  - 边界：这是 MoE 适配，不是 trader RL 输入主线

#### C. 疑似历史 / 非主链能力（当前不要在这里继续长功能）

- `strategies/sector_rotation_analyzer.py`
  - 当前调研未发现正式源码引用
  - 结论：疑似历史残留能力，当前不应作为 RL 板块增强落点

- `config/system/market_environment_config.yaml`
  - 当前调研未发现正式 MarketEnv 主链直接消费
  - 结论：配置存在，但不应先假设它就是正式生效配置

- `zservices/market_env/accuracy_monitor.py`
- `zservices/market_env/auto_rollback.py`
  - 作用更偏监控/回滚
  - 当前调研未发现它们是 trader RL 输入主链的一部分
  - 结论：可作为后续模型运维候选，但不是本方案第一落点

---

## 6）关键信息（必须记住）

### 6.1 当前本地已确认可用的重要数据

- 原始 SSOT 数据
  - 市场级
    - `index_daily`
  - 板块级
    - `ths_daily`
    - `ths_index`
    - `ths_member`
    - `sector_moneyflow_ind`
    - `sector_moneyflow_cnt`

- 已被正式代码读取并衍生成 observation 字段的板块事实
  - 板块涨跌幅
  - 板块换手率
  - 行业资金净额 / 净额占比
  - 概念资金净额 / 净额占比

- 当前仍未吃满的空间
  - 原始 `sector_moneyflow_*` 的使用，并不等于“板块环境这条主线已经完整成熟”；
  - 当前更多是“已有部分衍生字段进入 RL”，还没有统一成“板块热度 / 强度 / 持续性 / 集中度”的完整环境摘要层。

### 6.2 当前没吃满的价值

- MarketEnv 服务虽然有板块热度分析能力，但 RL 主链当前没有直接用上；
- 宽度类 / 板块类特征部分已能提取，但没有完整进入模型入参；
- RL observation 虽已看到部分板块字段，但“市场阶段 + 板块阶段”还没有统一语义层。

### 6.3 当前最重要的设计原则

- `MarketEnv / Sector` 只提供事实，不提供买卖建议；
- `MarketEnv` 负责回答“市场在发生什么”；
- `Sector` 负责回答“热点在哪、强度如何、是否持续”；
- `Trader RL` 负责回答“我该怎么交易”。

---

## 7）Step 5：契约优先（先定统一边界）

### 7.1 正式输入边界

- trader RL 允许读取
  - 市场阶段编码
  - 市场趋势方向 / 强度
  - 市场波动状态
  - 市场宽度与拥挤事实
  - 板块热度 / 持续性 / 强度 / 资金流事实

- trader RL 禁止读取
  - 建议买不买
  - 建议买多少
  - 建议哪个 trader 更适合今天出手

### 7.2 推荐的统一输出形态

- `Market summary facts`
  - 保持现有 6 字段，作为轻量市场摘要层

- `Sector summary facts`
  - 新增一组板块环境摘要字段（示意）：
    - `sector_heat_level_code`
    - `sector_heat_strength`
    - `sector_heat_persistence`
    - `sector_breadth_ratio`
    - `sector_concentration_hhi`
    - `industry_moneyflow_strength`
    - `concept_moneyflow_strength`

- 关键边界
  - 这些字段都必须是“事实描述”，不是“建议动作”
  - 命名中避免出现 `suggested / recommended / should_buy / should_reduce`

### 7.3 兼容性原则

- 允许未来升级 `observation_schema_version`
- 不允许靠字段别名长期混用掩盖事实变化
- 未来若新增 `market_sector_env_v2`，必须同时写清：
  - 版本号
  - 字段清单
  - 覆盖率要求
  - 回退口径

---

## 8）技术路线评估：如何增强 market_env 自身的板块判断能力

### 8.1 监督学习（推荐）

- 定义
  - 用历史真实结果给市场阶段和板块强度打标签，再训练分类/回归模型输出概率和强度。

- 为什么推荐
  - MarketEnv 的职责是“判断环境”，不是“做交易动作”，所以更适合监督学习，而不是强化学习。
  - 监督学习更容易做 walk-forward（滚动前推验证，人话：按真实时间顺序反复训练-验证），避免回看未来。

- 推荐标签方向
  - 市场标签
    - 未来 `5/10/20` 交易日指数收益方向
    - 未来波动率
    - 未来回撤
  - 板块标签
    - 未来 `5/10/20` 交易日板块相对大盘超额收益
    - 板块热度持续天数
    - 板块资金流持续性

- 推荐输出
  - 概率分布
  - 强度分数
  - 持续性分数
  - 置信度

- 在你当前 PC 上是否跑得动
  - 能跑，而且这条路线比当前 PPO trader 训练更轻。
  - 当前仓库 `requirements.txt` 已包含 `scikit-learn / lightgbm / torch`，同时项目里已经存在 `market_env.training_runtime`、模型 registry、scheduler 训练任务入口。
  - 人话：这不是再加一套比 RL 更重的训练系统，而是在当前机器上补一套“更轻的环境判断训练”，算力压力通常明显小于 4 个 trader 跑正式 PPO。

- 是否需要定期训练
  - 需要，但频率不需要像 trader RL 那么高。
  - 推荐节奏：
    - `market` 监督模型：默认每 `2` 周 `1` 次；
    - `sector strength` 模型：当前已并入周度串行工作流，先和 `market_env` 一起按周度顺序刷新；
    - 如无新数据覆盖或新样本不足，可跳过并沿用上个版本。
  - 人话：环境判断器不需要天天重训，重点是随着市场风格变化慢慢校准，而不是高频刷新。

- 为什么它不会把项目搞复杂
  - 这层模型只回答“环境是什么、强不强、能持续多久”，不回答“买不买、买多少”。
  - 所以它更像给 trader RL 提供一双更好的眼睛，不是再造一个会下单的脑子。

### 8.2 强化学习（当前不推荐作为 MarketEnv 主线）

- 原因
  - 强化学习适合“做动作并拿回报”的主体；
  - MarketEnv 不是交易执行者，而是环境事实编码器。

- 结论
  - RL 应该继续用于 trader；
  - MarketEnv 不应再单独做一个 RL 大脑。

### 8.3 其他技术手段（可作为增强件）

- 时序平滑 / 概率滤波（推荐）
  - 例如 Hidden Markov / Markov switching / Bayesian smoothing / EMA 平滑
  - 作用：减少环境判断一天一变、噪声太大的问题

- 集成学习（推荐）
  - 让“趋势 / 波动 / 宽度 / 板块强度”分别给分，再统一融合成市场环境分布
  - 作用：比单一 RSI 风格判断更稳

- 排名 / 打分模型（推荐给板块层）
  - 对行业/概念板块做强度排名、持续性排名，而不是只给 high/medium/low

### 8.4 技术路线的正式落地拆解（补到工作项，避免后续忘记）

- `监督学习` 怎么落地
  - 第一步：先补标签生成器
    - `market labels`：未来 `5/10/20` 日指数收益方向、波动率、最大回撤
    - `sector labels`：未来 `5/10/20` 日行业/概念相对指数超额收益、热度持续天数、资金流持续性
  - 第二步：补训练样本构建器
    - 输入只读本地 SSOT：`index_daily / ths_daily / ths_index / ths_member / sector_moneyflow_*`
    - 输出训练表：`feature_matrix + label_matrix + metadata`
  - 第三步：补轻量训练 runtime
    - 优先先用 `sklearn / lightgbm` 这类轻量监督模型做 baseline
    - 后续如确有必要，再考虑更重模型
  - 第四步：补 walk-forward 验证
    - 人话：按真实时间顺序反复训练-验证，确认不是看了未来数据才判断得准

- `无监督 → 监督学习` 如何平滑过渡
  - 当前 market_env 正式模型还是 `KMeans`
  - 后续不应一刀切替换，而应采用：
    - `KMeans baseline`（当前稳定基线）
    - `监督学习 challenger`（新方案先对照验证）
    - 通过门禁后再晋升为正式模型
    - 若不通过，则继续保留或回退到 `KMeans baseline`
  - 人话：先让新模型证明自己，再让它上岗，避免把现有能用的环境判断一把切没。

- `防偷窥（anti-lookahead）` 必须写成硬约束
  - `market_env` 标签生成时，`label_date` 必须严格晚于 `feature_date`
  - `walk-forward` 验证必须是 market_env 自己的正式验证器，不允许只借用交易计划层的 walk-forward 结论
  - 推荐最小窗口：
    - 训练 `252` 交易日
    - 验证 `60` 交易日
    - 再按时间滚动前推
  - 人话：不能因为看了未来，回测显得很聪明，实盘却赚不到钱。

- `时序平滑` 怎么落地
  - 第一阶段先用最简单、最稳的方案：
    - 环境概率 EMA 平滑
    - 强度连续性平滑
    - 状态切换最短保持天数
  - 第二阶段再考虑：
    - Hidden Markov / Markov switching / 贝叶斯平滑
  - 原因：先用低复杂度方案确认有业务价值，再决定要不要上更复杂方法

- `板块事实增强` 怎么落地
  - 第一批优先增强字段建议：
    - `sector_heat_strength`
    - `sector_heat_persistence`
    - `sector_breadth_ratio`
    - `sector_concentration_hhi`
    - `industry_moneyflow_strength`
    - `concept_moneyflow_strength`
  - 第二批再考虑：
    - 热点切换速度
    - 龙头集中度
    - 热点扩散/退潮状态

- 训练与运行周期怎么安排
  - `事实特征生成`：交易日每日更新，trader 当天生成策略时直接消费最新 facts
  - `market / sector` 环境模型训练：当前统一由周度串行 workflow 刷新
  - `平滑参数更新`：默认随模型版本一起更新，不单独高频跑
  - `trader RL 使用`：每日训练 / 每次计划导出时只消费“最新已发布环境模型 + 当日 facts 输出”
  - `自动任务落点`：
    - scheduler 负责按固定频率刷新模型；
    - trader 计划生成与 RL 训练运行时只读最新已发布版本，不在调用链里隐式触发训练。

- `RL` 消费环境模型时也必须防偷窥
  - RL 训练样本日期 `T`，只能消费 `T` 当时已发布的环境模型版本；
  - 禁止用“今天刚训练出来的最新环境模型”，回头给一年前的训练样本打环境标签；
  - 这条约束既适用于 `market model`，也适用于后续 `sector model`。

- 如何判断值不值得继续做
  - 先看环境模型自己的 walk-forward 准确性 / 稳定性
  - 再看接入 RL 后的正式 `offline_eval / promotion_evidence / phase25`
  - 如果环境模型自己都不稳定，就不急着继续给 RL 加更多字段

---

## 9）Step 6：集成设计（当前结构 → 目标结构）

### 9.1 当前结构

- `MarketEnv` 与 `Sector` 都有能力，但分散在不同模块：
  - RL market_env 摘要层
  - RL sector feature 层
  - 计划生成 evidence 层
  - MoE gating 适配层
  - 监控 / 回滚层

### 9.2 目标结构

- 一条正式 RL 输入主线
  - `market summary facts`
  - `sector summary facts`
  - 全部由训练主线统一挂接到 observation

- 多条非主线辅助链
  - 计划生成/治理：继续只做 evidence
  - MoE gating：继续只做适配
  - 监控/回滚：继续只做运维

### 9.3 推荐迁移动线

- 第一刀
  - 先做“能力清单 + 契约冻结 + 禁止列表”

- 第二刀
  - 把 MarketEnv 真正吃到的特征维度补全，优先补“已存在但没入模”的特征

- 第三刀
  - 引入板块摘要事实层，并正式并入 RL observation

- 第四刀
  - 做正式 ablation（消融对照，人话：比较加和不加这些输入，到底值不值）

### 9.4 自动任务与时序口径（实施后写死）

- 我们想做什么（目标）
  - 把“市场 / 板块环境模型刷新”纳入自动任务流程，并且保证 trader 在每天生成策略前都能看到最新环境上下文。

- 为什么要做（贴近炒股赚钱）
  - 如果环境模型只是设计了却没人定期刷新，RL 看到的就是过期盘感，容易在风格切换时继续沿用旧判断，影响买卖节奏和回撤控制。

- 做完如何判断有没有用（验收）
  - 看 scheduler 历史是否稳定产出周度 / 双周度模型；
  - 看 trader 计划生成 diagnostics 是否稳定带上 `market_env_snapshot` 与板块 facts；
  - 看训练 manifest 是否写出了实际使用的环境模型版本与覆盖率。

- 正式时序
  - `交易日每日`
    - 本地 `index_daily / ths_daily / sector_moneyflow_*` 作为 facts 输入持续更新；
    - trader 在生成策略前读取最新 facts；
    - RL 训练运行时读取最新 facts 与最近已发布环境模型。
  - `每周`
    - 板块快照更新：继续保留 `weekly_sector_snapshot_update`；
  - `每双周`
    - `market model` 训练：沿当前 `market_env_training` 主线扩展为双周节奏；
    - `sector model` 训练：新增或扩展 scheduler 正式任务，默认先双周 1 次；
    - 若样本不足或无新数据，允许跳过，但必须留下 `skipped` 原因。

- 正式边界
  - 日频 facts 与周频/双周频模型刷新必须解耦；
  - trader 只读“已发布环境模型 + 当日 facts”，禁止在计划生成时临时训练模型；
  - 市场 / 板块环境模型只服务“描述盘面”，不服务“建议买卖”。

- 当前代码落点（后续实施）
  - scheduler：
    - `zservices/jobs/data_update_scheduler/defaults.py`
    - `zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_market_env_training.py`
  - market runtime：
    - `zservices/market_env/training_runtime.py`
  - trader 消费：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`
    - `strategies/ai_traders/ai_base_trader.py`

---

## 10）工作阶段与工作项状态

### Phase 0：调研与边界冻结

- 状态：✅ 已完成

- `M0-1`
  - 内容：盘点市场环境 / 板块相关模块
  - 状态：✅ 已完成

- `M0-2`
  - 内容：确认当前 RL 的 market_env 真实输入路径
  - 状态：✅ 已完成

- `M0-3`
  - 内容：确认哪些模块不是 RL 主线，禁止在其上继续长功能
  - 状态：✅ 已完成

### Phase A：契约收口

- 状态：✅ 已完成

- `A1`
  - 内容：在 `README / PROJECT_CONTRACTS` 写清 Market / Sector 正式 RL 输入边界
  - 状态：✅ 已完成

- `A2`
  - 内容：写清建议型字段的禁止列表
  - 状态：✅ 已完成

- `A3`
  - 内容：定义 `market summary facts + sector summary facts` 的正式字段清单
  - 状态：✅ 已完成第一轮正式接线（字段已进入 observation / manifest；后续只补增强，不再重开第二条主线）

- `A4`
  - 内容：写清“交易日 facts + 环境模型周期刷新 + trader 生成策略前消费最新环境”的正式时序
  - 状态：✅ 已完成

- `A5`
  - 内容：写清废弃脚本/旧测试的删除与冻结标准，防止老实现回流
  - 状态：✅ 已完成（删除 / 冻结标准已落地，当前候选也已按标准完成首轮收口）

### Phase B：数据与特征收口

- 状态：✅ 已完成

- `B1`
  - 内容：盘点当前本地 SSOT 中可稳定用于市场/板块判断的数据表与字段
  - 状态：✅ 已完成

- `B2`
  - 内容：确认 `MarketEnvJudgeService` 当前提取了哪些特征、哪些没真正入模
  - 状态：✅ 已完成

- `B3`
  - 内容：定义第一批优先补入的市场宽度 / 板块热度 / 资金流事实特征，并补“候选特征 → 入模状态 → observation 状态”清单
  - 状态：✅ 已完成

### Phase C：MarketEnv 自身增强

- 状态：🧊 后续增强观察区（`C1 / C6` 已完成；其余默认冻结）

- `C1`
  - 内容：先统一训练侧 / 推理侧特征口径，再把当前已能提取但未入模的宽度 / 板块特征纳入正式模型输入
  - 状态：✅ 已完成

- `C1.5`
  - 内容：先做“扩特征但不换模型”的 baseline，对比当前 `7` 特征 `KMeans` 与扩特征 `KMeans / 轻分类 baseline`
  - 状态：🧊 默认冻结
  - 说明：当前不再作为活跃主线；只有当后续正式证据再次指向“现有环境输入仍有明显信息缺口”时，才单独重开。

- `C2`
  - 内容：为市场阶段与板块强度建立监督学习标签体系，并保留 `KMeans baseline` 作为 fallback
  - 状态：🧊 默认冻结
  - 说明：复杂度高、验证链长，当前不作为正式主线必做项。

- `C3`
  - 内容：加入环境概率平滑 / 持续性计算，并补 market_env 专属 walk-forward 验证器
  - 状态：🧊 默认冻结
  - 说明：属于增强解释质量的后续研究项，当前不进入正式主线。

- `C4`
  - 内容：输出更可靠的 `confidence / strength / persistence`
  - 状态：🧊 默认冻结
  - 说明：当前先保持已落地口径稳定，不继续扩写解释层。

- `C5`
  - 内容：给当前 PC 先落一版轻量 baseline（优先 `sklearn / lightgbm`，不先上重模型）
  - 状态：🧊 默认冻结
  - 说明：当前收益不确定，不作为正式主线必做项。

- `C6`
  - 内容：把环境模型训练频率写入 scheduler / howto，并固定正式串行入口
  - 状态：✅ 已完成（当前已接入 `weekly_env_training_workflow`：先 `market_env`、再 `sector_env`、最后创建 RL 训练任务）

### Phase D：RL observation 集成

- 状态：✅ 已完成

- `D1`
  - 内容：把板块摘要事实正式并进 RL observation 版本化契约
  - 状态：✅ 已完成

- `D2`
  - 内容：确保 observation 里只出现 facts-only 字段
  - 状态：✅ 已完成

- `D3`
  - 内容：补 manifest / 覆盖率留痕 / 默认回退留痕，并补“样本日期对应环境模型版本”留痕
  - 状态：✅ 已完成

- `D4`
  - 内容：明确 trader RL 只消费 facts-only 输出，不消费建议型输出
  - 状态：✅ 已完成

### Phase E：验证与清理

- 状态：✅ 已收口

- `E1`
  - 内容：补 contract tests / runtime tests / scheduler tests / anti-regression tests
  - 状态：✅ 已完成

- `E2`
  - 内容：做 A/B/C 三组正式对照：A=`当前正式基线（现有 market_env + sector_env 主线）`；B=`扩环境特征但不换当前模型骨架`；C=`扩环境特征 + 用监督学习 challenger 替换当前 `KMeans` 基线`
  - 状态：🧊 明确冻结 / 当前不做
  - 说明：当前 RL 输入已经不算少，后续还计划先做 `IC/IR`；在这之前不继续投入 `E2`。除非后续正式证据再次明确指向“市场/板块输入仍有明显信息缺口”，否则不重开。

- `E3`
  - 内容：缩小版清理 / 冻结非主线落点，防止后续再次脑裂
  - 状态：✅ 已完成
  - 说明：当前已按“查引用 -> 无消费者删除 / 有价值但非主线则冻结”的规则完成首轮收口；后续若再出现非主线残留，按同一规则处理，但不再作为本文活跃工作项。

- `E4`
  - 内容：记录环境模型训练耗时、产物大小、是否适合当前 PC 长期运行
  - 状态：🧊 默认冻结
  - 说明：当前正式周度串行工作流已收口；若后续没有出现明显训练负担或 PC 运行瓶颈，不单独重开 `E4`

### Phase E 补充：删除 / 冻结清单（先定义标准，再删）

- 删除标准（不是按时间，而是按“是否仍服务正式主线”）
  - 若脚本未被正式主链引用，且与 `facts-only RL input` 方向无关，应删除；
  - 若脚本仍被文档 / scheduler / 测试引用，但语义已偏离当前主线，应先删引用、补替代，再删除；
  - 若脚本暂时只承担监控/排障价值，但不属于当前主线，可先冻结并写明“禁止继续扩展”。

- 当前候选
  - `strategies/sector_rotation_analyzer.py`
    - 当前状态：✅ 已删除（`2026-04-03`）
    - 处理说明：已按源码检索确认未发现正式消费者；继续保留只会让后续 AI / 新人误以为它仍是当前 market/sector 主线能力
  - `config/system/market_environment_config.yaml`
    - 当前状态：✅ 已删除（`2026-04-03`）
    - 处理说明：已按源码检索确认未发现正式加载路径；继续保留会误导后续维护者把这份旧配置当成当前生效口径
  - `zservices/market_env/accuracy_monitor.py`
    - 当前状态：🧊 已冻结
    - 处理说明：当前仅见历史实现自身与相关测试引用，更偏监控/运维侧；暂不删除，避免误伤潜在排障用途
  - `zservices/market_env/auto_rollback.py`
    - 当前状态：🧊 已冻结
    - 处理说明：当前仅见自身、`accuracy_monitor.py` 与相关测试引用，更偏运维/人工审批保护层；暂不删除，避免误伤安全兜底能力

---

## 11）Step 7：验证与提交（后续实施时必须遵守）

- 单元测试
  - `MarketEnvJudgeService` 特征提取与入模维度测试
  - `SectorFeatureProvider` 字段覆盖与对齐测试
  - observation 契约测试
  - 建议型字段禁止回流测试（确保 `market_env_trader_suggestion / market_recommended_position_size / market_suggested_cap_factor` 不会重新进入 trader / RL）

- 关键路径测试
  - RL 训练 manifest 是否写出市场 / 板块字段覆盖率
  - RL 训练 manifest 是否写出 `sector_env_calibration_status / sector_env_model_version_id / sector_env_calibration_source`
  - 当数据缺失时是否明确回退，不伪装成“正常中性”
  - `market_env` 历史样本与当日样本是否都由当前 `active model` 统一解释，避免正式主链再出现历史多版本脑裂
  - 正式 `offline_eval / promotion_evidence / phase25` 是否能区分“有新输入”和“没新输入”
  - trader 计划生成前是否稳定读取 `market_env_snapshot + sector facts`
  - scheduler 是否按周度串行 workflow 产出 `market_env -> sector_env -> training_schedule_runner`

- 防旧实现回流测试
  - 老脚本 / 老字段若被删除，测试必须同步删除或改写，禁止测试为了兼容旧实现把旧字段偷偷带回
  - 若保留冻结脚本，测试只允许验证“它不进入 trader RL 主线”，不允许再把它当正式增强落点

- 正式业务验收
  - 不能只看训练跑通；
  - 不能只看字段变多；
  - 必须看正式回放里收益质量、回撤或稳定性是否更好。

---

## 12）当前给后续接手人的一句话提醒

- 当前项目**不是没有市场环境/板块能力**，而是这些能力还分散、还没收口成一条给 trader RL 稳定使用的统一输入主线。
- 后续实施时，**只能增强事实输入层**，不能把 MarketEnv 重新做成交易建议器。
- 如果发现某个改动开始回答“今天该买什么、买多少”，那就已经偏离本方案，应立即停止并回到本文档边界。
