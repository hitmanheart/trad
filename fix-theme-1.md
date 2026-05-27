# 文件路径：fix-theme-1.md
# 文件名：fix-theme-1.md
# 文件职责：记录主线结构识别能力的低风险实施方案、数据边界、复用入口、消费者限制与验收方式。

# 主线结构识别低风险方案

## 0. 文档边界

- 本文档是阶段实施方案，不是长期正式 SSOT。
- 若后续进入代码实施，稳定契约必须先同步到 `README.md` 或 `docs/architecture/PROJECT_CONTRACTS.md`。
- 本方案第一阶段只做 `facts-only / research-only / validation` 能力，不直接改变正式交易计划、资金、订单、仓位、Team Gate、RL observation/reward/action/training label、模型 latest/history/manifest。
- 若本文档与 `DESIGN.md`、`AGENTS.md`、`docs/architecture/PROJECT_CONTRACTS.md` 冲突，以前述正式约束为准。

## 1. 结论

- 建议推进“主线结构识别”能力，业务目的明确：帮助系统和人工复盘判断“当前最强板块是真主线、扩散中、加速中、良性分歧，还是已经退潮”，从而减少追高、误杀强主线回踩、把短期情绪退潮误读成产业证伪的风险。
- 第一阶段不新增外部数据源、不新增第二套 MarketEnv / SectorEnv 主链、不改变正式交易行为。
- 最小可执行目标：
  - 用现有日线、板块、资金流、市场广度数据生成高置信行为事实；
  - 在事实之上生成中置信结构读法，例如主线扩散、龙头强弱、板块承接、回踩质量；
  - 只输出给人工复盘、validation、research-only 对照、周治理和后续候选评估。
- 当前可落地性判断：
  - 高置信可落地：市场广度、板块广度、板块相对强弱、板块成交变化、板块资金流、龙头相对强弱。
  - 中置信可落地：主线扩散、良性/恶性分歧、退潮风险、回踩质量。
  - 暂不适合自动化：政策托底意图、美股映射、订单真实性、产业利润迁移证伪。
- 不建议当前直接推进：
  - 政策托底自动判断；
  - 美股映射 A 股自动交易模块；
  - 产业利润迁移全自动评分；
  - 大而全的 `MarketRegimeAnalyzer` 状态枚举。

## 2. 现有数据事实

- 本地可复用数据：
  - 股票日线：`trad_data/unified/raw/stock/stock_daily/symbol`，可支撑个股涨跌、成交额、趋势、回撤、龙头相对强弱。
  - 指数日线：`trad_data/unified/raw/index/daily`，可支撑板块相对沪深300、创业板、中证500/1000等指数强弱。
  - 指数 30 分钟：`trad_data/unified/raw/index/minute_30m`，可作为市场尾盘/午后结构辅助事实，但第一阶段不作为主线结构核心输入。
  - 同花顺板块日线：`trad_data/unified/raw/sector/ths_daily/daily`，当前本地 852 个快照，覆盖 `20221116` 到 `20260526`。
  - 同花顺板块成分：`trad_data/unified/raw/sector/ths_member`，用于把板块和成分股关联，注意历史成分存在快照近似问题。
  - 同花顺板块资金流：`trad_data/unified/raw/sector/moneyflow_ind_ths/daily`、`trad_data/unified/raw/sector/moneyflow_cnt_ths/daily`，当前本地各 407 个快照，覆盖 `20240910` 到 `20260526`。
  - 市场广度事实：`runtime_data/market_breadth_daily_last.json`、`runtime_data/market_breadth_daily_history/`，当前本地 498 个历史快照，覆盖 `20240507` 到 `20260526`。
  - 板块共振事实：`runtime_data/sector_resonance_daily_last.json`、`runtime_data/sector_resonance_daily_history/`，当前本地 7 个历史快照，覆盖 `20260515` 到 `20260526`。
- 当前本地限制：
  - `sector_resonance_daily_history` 当前历史样本偏短，必须先补历史或用 no-write 历史构建验证。
  - 新闻样本极少，不能支撑政策/产业新闻自动判断。
  - 产业利润迁移所需订单、库存、价格、产业链图谱不足，不能直接做高置信自动裁决。

## 2.1 数据置信度分层

- 高置信事实：
  - 板块涨跌幅、成交额、换手率、板块上涨家数占比；
  - 股票涨跌幅、成交额、回撤、是否创新高；
  - 市场广度、板块广度、指数/板块/个股三源方向；
  - 行业/概念板块资金流净额、买卖金额、公司数量。
- 中置信派生读法：
  - `theme_structure_status`：主线扩散、加速、分歧、退潮等摘要；
  - `leader_strength_read`：龙头强于板块、龙头破位、补涨强于龙头等；
  - `pullback_quality_read`：回踩质量、承接强弱；
  - `moneyflow_support_read`：资金承接是否配合价格结构。
- 低置信或待人工复核：
  - 政策真实意图；
  - 订单确定性；
  - 国产替代真实性；
  - 海外消息到 A 股的映射强度；
  - 产业利润迁移是否证伪。
- 第一阶段输出必须带 `confidence` 和 `evidence_sources`，不得把中置信标签包装成高置信事实。

## 3. 必须复用的现有入口

- `zservices/market_env/market_breadth_service.py`
  - 复用市场涨跌家数广度和 index/sector/stock 三源方向交叉验证。
- `zservices/sector/sector_feature_provider.py`
  - 复用 `sector_heat_resonance_score`、`sector_breadth_ratio`、`sector_concentration_hhi` 等连续事实字段。
- `zservices/sector/sector_resonance_daily_service.py`
  - 复用板块共振日级 facts-only 产物。
- `zservices/training/sector_moneyflow_feature_research_service.py`
  - 复用板块资金流候选字段 research-only 研究口径。
- `tools/build_sector_moneyflow_feature_research.py`
  - 新增或替换板块资金字段前，必须先跑研究证据。
- `zservices/preflight/raw_snapshot_coverage_audit_service.py`
  - 复用数据覆盖审计思路，避免为本方案单独新建一套数据体检链路。

## 3.1 与当前代码融合方式

- 融合原则：
  - 只读聚合现有 facts，不绕过 UDM / `SectorFeatureProvider` / 既有 runtime facts。
  - 不新增数据类型，不新增下载器，不新增 scheduler 主循环。
  - 不把本方案产物接入正式 selector registry、TradingPolicy、PositionSizing、Team Gate、RL 或模型 latest/history/manifest。
- 推荐实现形态：
  - 批次 1 优先用现有服务和临时 no-write 统计完成，不新增长期文件。
  - 批次 2 优先补 `sector_resonance_daily_history` 的 facts-only 历史，复用 `generate_sector_resonance_daily_report`。
  - 批次 3 若确需代码落地，先作为 diagnostics / research-only 读板入口，输出到 `runtime_data/test` 或明确 research-only 路径。
  - 任何稳定产物进入长期 latest/history 前，先同步 README 或 `PROJECT_CONTRACTS.md`。
- 脑裂风险判断：
  - 不与 MarketEnv active profile 竞争；
  - 不与 SectorEnv calibration 竞争；
  - 不与现有 `market_breadth_daily` 和 `sector_resonance_daily` 重复造轮子；
  - 不把文字阶段标签当成正式交易枚举。

## 4. 不新增什么

- 不新增第二套 MarketEnv / SectorEnv 状态主链。
- 不新增独立下载器。
- 不新增实时新闻或海外行情正式消费者。
- 不新增自动交易开关。
- 不把主线阶段读法接入正式仓位、订单、资金、Team Gate 或 RL 主链。
- 不把“主线扩散”“龙头加速”等文字标签写成正式交易裁决。

## 5. 第一阶段能力范围与收益

- 主线扩散识别：
  - 板块涨幅与成交额改善；
  - 板块上涨家数占比改善；
  - 龙头、二线、补涨联动增强；
  - 板块相对指数强弱提升。
  - 收益：帮助识别强主线是否从单一龙头扩散到板块内部，服务回踩确认和候选池复盘。
- 龙头强弱识别：
  - 龙头相对板块超额收益；
  - 龙头成交额占比；
  - 龙头回撤幅度；
  - 龙头是否创新高或保持趋势结构。
  - 收益：区分“主线还在核心龙头抱团”和“补涨乱飞、主线末端风险上升”。
- 高位分歧识别：
  - 板块成交放大但涨幅收窄；
  - 龙头冲高回落；
  - 补涨股退潮或炸板增多；
  - 板块广度下降但核心仍强。
  - 收益：避免把良性分歧直接误判为卖出，也避免把恶性退潮误读成普通洗盘。
- 退潮风险识别：
  - 龙头破位；
  - 板块反弹无量；
  - 补涨退潮扩散；
  - 市场广度与板块广度共同转弱。
  - 收益：给人工复盘和后续候选评估提供风险解释，第一阶段不自动清仓。
- 回踩确认识别：
  - 强主线短期回调但中期结构未破；
  - 成交缩量；
  - 龙头承接强于补涨；
  - 市场广度不出现系统性恶化。
  - 收益：贴合当前“强主线里等回踩确认”的交易偏好，但只输出证据，不直接下买入命令。

## 5.1 消费者边界

- 第一阶段允许消费者：
  - 人工复盘；
  - `trading_plan_briefing_service` 的只读摘要；
  - `weekly_governance_review` 的只读市场/板块解释；
  - `review_case_pack` 的只读证据摘录；
  - `market_env_validation` 或 validation 附录；
  - `sector_moneyflow_feature_research` 的 research-only 对照；
  - 隔离 no-write 历史验证。
- 第一阶段禁止消费者：
  - 正式交易计划生成行为字段；
  - 正式选股 registry / selector 主排序；
  - TradingPolicy 正式资金行为；
  - PositionSizing 正式仓位上限；
  - Team Gate；
  - RL observation/reward/action/training label/serving；
  - 模型 latest/history/manifest。
- 后续候选消费者：
  - 若历史验证显示稳定解释力，可申请进入 LGBM / RL 候选特征研究，但必须另起 `bounded_responsibility_transfer` 或对应模型治理方案，不能由本文档直接放权。

## 6. 输出定位

- 输出应是证据摘要，不是买卖命令。
- 推荐字段形态：
  - `theme_structure_status`
  - `theme_structure_reason`
  - `theme_structure_confidence`
  - `leader_strength_read`
  - `breadth_support_read`
  - `moneyflow_support_read`
  - `pullback_quality_read`
  - `source_coverage`
  - `evidence_sources`
  - `risk_flags`
  - `facts_only=true`
  - `no_behavior_change=true`
- 状态值只用于读板和研究，不得作为正式交易枚举。

## 7. 推荐实施顺序

- 批次 1：只读数据就绪与历史覆盖审计
  - 状态：待执行。
  - 目标：确认 `ths_daily`、`ths_member`、`moneyflow_ind_ths`、`moneyflow_cnt_ths`、`market_breadth`、`sector_resonance` 覆盖范围。
  - 产物：no-write 摘要或 research-only JSON。
  - 验收：能列出每类输入的最早日期、最新日期、样本数、缺口和是否可用于历史验证。
- 批次 2：补齐板块共振历史
  - 状态：待执行。
  - 目标：让 `sector_resonance_daily_history` 至少覆盖足够多交易日，便于判断阶段稳定性。
  - 边界：只写 facts-only history，不接正式消费者。
  - 验收：历史覆盖至少能与 `market_breadth_daily_history` 和 `ths_daily` 的研究窗口对齐；若无法对齐，降级为 no-write 临时样本。
- 批次 3：主线结构只读原型
  - 状态：待执行，需先完成批次 1/2。
  - 目标：基于现有数据输出主线扩散、龙头强弱、分歧、退潮、回踩确认读法。
  - 边界：落在 `runtime_data/test` 或明确 research-only 路径。
  - 验收：输出包含事实、置信度、来源路径、缺失降级原因；不写正式 latest/history/manifest。
- 批次 4：用历史后验收益做 no-write 验证
  - 状态：待执行，需先完成批次 3。
  - 目标：验证这些读法对未来 5/10/20 日收益、回撤、分层是否有解释力。
  - 边界：只做研究证据，不写正式模型 latest/history/manifest。
  - 验收：分层收益、最大回撤、样本数、覆盖率有明确结果；结果不足则停止推进。
- 批次 5：评估是否进入候选特征或读板展示
  - 状态：待执行，需先完成批次 4。
  - 前提：数据质量、样本量、分层结果不反对。
  - 若证据不足，只保留人工复盘读板，不推进正式接线。
  - 验收：若申请候选特征，必须另起模型治理和契约同步；若只做读板展示，必须继续保持只读边界。

## 8. 验收方式

- 数据验收：
  - 能说明每个输入数据的覆盖范围、最新日期、缺口情况。
  - 缺数据时输出 `missing/skipped/degraded`，不得补假数据。
- 行为验收：
  - 正式交易计划、订单、仓位、Team Gate、RL 输入输出不变。
  - 不写正式模型 latest/history/manifest。
- 研究验收：
  - 至少看未来 5/10/20 日分层收益、最大回撤、样本数、覆盖率。
  - 只把“有稳定解释力”的字段纳入下一步候选。
- 融合验收：
  - 复用现有数据和服务入口；
  - 无第二套 MarketEnv / SectorEnv；
  - 无新下载链路；
  - 无正式消费者越界；
  - 新字段若进入长期产物，先有 README / `PROJECT_CONTRACTS.md` 契约。
- Docker 验证：
  - 代码实施后必须使用 `docker compose exec -T app sh -lc "cd /app && <cmd>"`。
  - 最小验证包括 ruff、py_compile、相关 pytest、`git diff --check`。

## 9. 风险与停止条件

- 停止条件：
  - 数据覆盖不足，无法构成稳定样本；
  - 研究结果显示主线结构读法没有分层解释力；
  - 实现需要改正式交易、仓位、订单、Team Gate 或 RL 主线；
  - 方案开始依赖新闻、产业链图谱或海外映射，但本地数据无法验证。
- 主要风险：
  - 把短期噪音误读成主线；
  - 把龙头加速误读成可追买点；
  - 把板块情绪退潮误读成产业逻辑证伪；
  - 新增状态枚举导致与既有 MarketEnv / SectorEnv 口径脑裂。
- 风险控制：
  - 第一阶段只输出连续事实和证据理由；
  - 状态标签只作为人工可读摘要；
  - 任何正式接线必须另起方案并先写正式契约。

## 10. 当前推荐

- 推荐先推进批次 1。
- 批次 2 是否执行，取决于批次 1 对 `sector_resonance_daily_history` 缺口的确认；当前看大概率需要补。
- 不推荐现在直接接入正式选股、RL 训练或交易计划。
- 若批次 1/2 证明数据足够，再做批次 3 的只读原型。
- 当前阶段不建议做政策新闻、美股映射、产业利润迁移自动评分；这些不是没有价值，而是本地数据证据还不足，强推会制造低置信自动化和脑裂风险。
