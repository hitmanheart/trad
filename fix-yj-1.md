# 文件路径：fix-yj-1.md
# 文件名：fix-yj-1.md
# 文件职责：为项目设计“出货风险能力”的可落地方案，分清长期风险事实链、`09:00` 盘前正式计划修订链、以及双版本交易计划 UI/历史展示链，供后续按阶段稳定实施。

# 出货风险与盘前修订方案

## 0. 文档边界

- 本文档是当前正式候选方案，不代表代码已落地。
- 本文档只解决 3 件事：
  - 如何把“出货风险”做成长期有用的数据能力，而不是一次性提醒；
  - 如何在早上 `09:00` 后基于前一交易日龙虎榜与出货风险数据，修订当天正式交易计划；
  - 如何让 UI 与历史读法稳定展示“基础计划 / 最终计划 / 差异 / 原因”。
- 本文档不直接授权：
  - 立即修改正式交易主链；
  - 立即修改资金、订单、仓位、scheduler 主循环；
  - 立即修改 RL 正式 `observation / reward / action / training label / serving`；
  - 立即修改模型 `latest / history / manifest`。
- 若后续进入代码实施：
  - 先更新 README 或 `docs/architecture/PROJECT_CONTRACTS.md`；
  - 再写代码；
  - 再做 Docker/app 验证。

## 1. 结论小结

- 推荐把方案拆成两部分，并明确先后关系：
  - `A链`：长期出货风险事实链。
  - `B链`：`09:00` 盘前正式计划修订链。
- `A链` 的目标：
  - 把“前一交易日龙虎榜风险 + 结构派发风险 + 市场/板块确认”做成可回放、可历史分析的单票风险事实；
  - 先服务研究和证据层，再择机影响正式生成链。
- `B链` 的目标：
  - 保留现有 `17:30` 基础计划生成；
  - 在次日 `09:00` 后基于新到齐的前一交易日龙虎榜与风险事实，生成“当日最终正式计划”；
  - 不重跑 `stock_pool -> stock_selection -> trader_plan_export` 全链；
  - 不新建第二条正式交易计划主链。
- UI 推荐读法：
  - 同日展示两份计划：
    - `基础计划`
    - `最终计划`
  - 展示两份计划的生成时间、差异、原因摘要；
  - 当天没有计划时用红字明确提示“今日计划未生成”；
  - `0点后` 不把前一日 latest 继续冒充“今日计划”；
  - 交易计划页不再承载 `RL自身盈利能力 / 计划盈利能力 / 跑赢基准 / 离线赚钱回放 / Step C治理验收` 这类研究或治理专项展示；
  - 这类内容应迁到独立 `RL研究专项页`，且专项页只展示研究链数据，不展示正式生产口径；
  - 历史支持近 `1` 年回看。
- 当前最省心、最稳的落地顺序：
  - `Phase 0`：契约与数据就绪补证。
  - `Phase 1`：长期出货风险事实链（先 research-only）。
  - `Phase 2`：分模块研究轨。
  - `Phase 3`：`09:00` 盘前修订链从 research 走到 formal。
  - `Phase 4`：UI 双计划 / 历史 / 差异展示。
  - `Phase 5`：研究链评估是否值得进入 selector / RL / 下游策略。
  - 风险指标本身先走研究链；不同模块的消费接线必须分开研究、分开门槛、分开晋级，禁止混为一个统一“通过结论”。

## 2. 业务目标

- 目标不是“猜所有顶部”。
- 目标是更具体的 4 个能力：
  - 识别哪些票更像处于派发/出货高风险状态；
  - 把这类风险沉淀成可复用的历史事实；
  - 在开盘前最后一刻把这类风险用于修订当天正式计划；
  - 给后续选股、RL 训练、下游策略研究提供高置信候选输入。
- 直接收益：
  - 龙虎榜 `T+1` 数据终于真正进入交易计划闭环；
  - 昨天晚上的基础计划，不再完全忽略今天早上新增的出货证据；
  - 计划调整原因可追溯、可回放、可做历史复盘。
- 间接收益：
  - 后续可以验证“出货风险事实”到底能否帮助项目赚钱能力；
  - 若证据不支持，也能明确停在研究层，不污染正式主链。

## 3. 当前代码事实与边界

### 3.1 已确认的代码事实

- 龙虎榜下载链已存在：
  - `DataType.DRAGON_TIGER_LIST`
  - `config/data_download_config.py`
  - `trad_data/unified/raw/dragon_tiger/`
  - 当前 tushare API 口径是 `top_list`
  - 当前字段是龙虎榜金额汇总口径，不含营业部席位明细
- 正式每日工作流当前仍是收盘后链：
  - `zservices/jobs/data_update_scheduler/defaults.py`
  - `daily_workflow = 17:30 mon-fri`
  - `zservices/jobs/data_update_scheduler/scheduler_workflow_factory.py`
- 当前正式计划链路顺序已固定：
  - 数据采集
  - 市场环境日级刷新
  - 股票池
  - 选股
  - `TRADER_PLAN_EXPORT`
  - `trading_plan_brief`
  - `daily_signals`
- 当前正式计划落盘根目录已固定：
  - `reports/trader_plans/YYYY-MM-DD/`
- 当前 UI 已有计划页与历史页：
  - `zui/pages/trading_plan_page.py`
- 当前简报已存在只读 latest + history：
  - `runtime_data/trading_plan_brief_last.json`
  - `runtime_data/trading_plan_brief_history/`
- 项目内已存在与“派发风险”相近的信号资产：
  - `structure_distribution_risk_score`
  - `structure_intent_fullscope`
- 命名澄清：
  - `DataType.INSTITUTIONAL_FLOW` 当前实际下载的是 tushare `block_trade`
  - 当前字段语义是大宗交易：
    - `ts_code`
    - `price`
    - `vol`
    - `amount`
    - `buyer`
    - `seller`
  - 它不是广义“机构资金流向”
  - 第一阶段引用时不得误当作龙虎榜席位明细或一般资金流语义使用
- 当前 UI 展示时间存在一个真实坑：
  - `zui/pages/trading_plan_page_modules/trading_plan_page_view_models.py`
  - 目前 `generated_at` 有一部分是 UI 包装时的当前时间，不是正式计划 SSOT 生成时间。
- 当前交易计划页还存在一个职责混杂问题：
  - 已混入部分 `RL研究 / 治理 / 盈利对比 / 跑赢 equal-weight / Step C shadow` 类展示；
  - 这些内容不属于“当天交易计划主视图”的核心职责；
  - 后续应从交易计划页退役，迁到独立研究专项页。

### 3.2 已确认的结构性约束

- 不建议把正式交易计划首次生成时间直接改成 `09:00`。
- 不建议 `09:00` 重跑全链。
- 不建议 UI 自己写正式计划。
- 不建议直接把 `strategies/fund_behavior_analyzer.py` 当第一阶段正式 producer：
  - 职责过宽；
  - 夹杂 Mongo best-effort 写入；
  - 容易长成第二套资金行为主链。

### 3.3 当前仍待补证的点

- 已确认代码事实：
  - `structure_distribution_risk_score` 当前是 selector 特征字段；
  - 见：
    - `share/utils/stock_selection_feature_builders.py`
    - `strategies/stock_selector_lgbm_ranker.py`
  - 它来自 `structure_scores.distribution_risk_score` 的特征映射，不是独立的逐票逐日 SSOT。
- 当前不存在可让 `A链` 直接长期复用的独立历史快照。
- 因此必须先补一层独立 producer：
  - 推荐中间产物名：
    - `distribution_risk_daily_snapshot`
  - 推荐来源：
    - 现有 `intent_scores / structure_scores` 生产链
  - 推荐职责：
    - 只负责把结构派发风险抽成逐票逐日快照；
    - 不直接承担 selector、RL、交易计划的消费逻辑。
- 不允许的实施路径：
  - 让 `A链` 每次都重新计算结构派发分；
  - 让 `A链` 直接读取 selector 内部中间态；
  - 把 selector 内部特征字段误当现成正式 SSOT。

## 4. 第一性原理判断

- 事实约束：
  - 龙虎榜是 `T+1` 可用数据，不是当日盘中新增即时流；
  - 当前正式计划主链已固定在收盘后；
  - 当前 UI/历史体系已经围绕 `reports/trader_plans/YYYY-MM-DD/*.json` 工作；
  - 当前项目更需要“最小行为增量、可回放、可回退”的方案。
- 底层矛盾：
  - 用户希望早上拿到更强计划；
  - 但系统当前正式计划是在前一晚生成；
  - 直接把首次生成搬到 `09:00` 会扩大改动面。
- 从事实出发的同一结论：
  - 应该保留前夜基础计划；
  - 在 `09:00` 增加盘前修订层；
  - 同时把“出货风险”沉淀成长期事实链，后续再决定是否值得进入更深的正式消费者。

## 5. 总体设计

### 5.1 双链设计

- `A链：长期出货风险事实链`
  - 产出逐票风险事实；
  - 用于历史分析、研究消费、后续正式候选接线。
- `B链：09:00盘前正式计划修订链`
  - 读取前夜基础计划；
  - 读取 `A链` 风险事实与最新龙虎榜补充；
  - 产出当日最终正式计划。

### 5.2 为什么要拆成两链

- 不拆会出现两个问题：
  - 长期研究与当天修订职责混在一起；
  - 未来想评估“对 selector / RL 有没有帮助”时，没有独立证据层。
- 拆开后更稳：
  - `A链` 回答“风险事实是否成立”；
  - `B链` 回答“今天是否要改计划，以及怎么改”。

### 5.3 研究先行与分轨评估原则

- 风险指标本身先以 `research-only` 落地，不直接进入任何正式消费者。
- `Phase 1` 默认先做 `watch_list` 聚焦模式，不做全市场扫描：
  - `watch_list` 范围建议先限于：
    - 当前持仓；
    - 当日候选池；
    - 必要的人工观察票列表。
  - 第一阶段目标是先验证“对真正关心的票有没有稳定价值”，不是把全市场都打一遍分。
- 不同模块的影响必须拆成独立研究轨：
  - `T轨`：交易计划 `09:00` 盘前修订
  - `S轨`：selector 候选降权
  - `R轨`：RL observation 候选特征
  - `D轨`：下游 held / exit / 风险解释
- 各轨必须独立回答：
  - 用哪些输入；
  - 改哪个模块；
  - 看什么指标；
  - 通过门槛是什么；
  - 是否允许 formal apply。
- 禁止行为：
  - 一份研究结果同时宣称“selector / RL / 交易计划 / 下游策略都可上生产”；
  - 用 `T轨` 的通过结论替代 `S轨/R轨/D轨` 的通过结论。
- 分轨研究产物必须隔离：
  - `T轨`：`runtime_data/research/distribution_t_track/`
  - `S轨`：`runtime_data/research/distribution_s_track/`
  - `R轨`：`runtime_data/research/distribution_r_track/`
  - `D轨`：`runtime_data/research/distribution_d_track/`
- 分轨研究产物固定约束：
  - 必须标记 `research_only=true`
  - 必须标记 `track_id`
  - 必须标记 `source_fact_version`
  - 禁止跨轨把对方研究产物直接当输入，避免循环论证
  - 允许四轨共用 `distribution_risk_fact`，但不允许共用彼此的研究结论产物

## 6. A链：长期出货风险事实链

### 6.1 目标

- 形成稳定的单票、逐日、可回放风险事实。
- 不依赖“今早刚下载的最新龙虎榜”才能存在。
- 历史上每个交易日都能回答：
  - 这只票当时的出货风险高不高；
  - 风险来自哪些证据；
  - 数据新鲜度和置信度如何。

### 6.2 输入层设计

- `L0 结构派发层`
  - 当前事实：
    - `structure_distribution_risk_score` 不是现成独立 SSOT；
    - 必须先抽成 `distribution_risk_daily_snapshot` 才能被 `A链` 长期复用。
  - 人话：
    - 量价结构上有没有冲高回落、放量转弱、承接变差。
- `L1 龙虎榜压力层`
  - 复用：
    - 前一交易日 `DRAGON_TIGER_LIST`
  - 重点提炼：
    - 净卖出压力；
    - 净卖出压力是否显著；
    - 是否出现“高位上榜 + 卖压明显”。
- `L2 市场/板块确认层`
  - 可复用现有事实：
    - `market_breadth`
    - `sector_resonance`
    - `stable_env_shadow_summary`
  - 人话：
    - 是单票风险，还是板块/市场共振走弱。

### 6.2A `L1` 龙虎榜压力层第一阶段评分建议

- 定位：
  - `L1` 是当前三层里相对更硬的外部事实层；
  - 但仍然只代表“卖压事实强不强”，不直接代表“未来一定下跌”。
- 当前数据边界：
  - 第一阶段 `L1` 只允许依赖现有 `top_list` 汇总口径；
  - 当前数据没有营业部席位明细；
  - 因此第一阶段不设计、也不实现“席位集中度”维度。
- 第一阶段推荐只做保守分段，不做复杂连续函数。
- 第一阶段推荐先落成结构化子事实，而不是直接一把算总分：
  - `dragon_tiger_present`
  - `net_sell_strength`
  - `high_position_context`
  - `dragon_tiger_data_quality`
- 人话：
  - 先把“有没有上榜、卖压大不大、是不是高位、数据够不够判断”拆开；
  - 再合成 `dragon_tiger_sell_pressure_score`；
  - 这样更容易排错，也更适合后续研究。
- 推荐优先观察的事实：
  - 是否上榜
  - 是否以净卖出为主
  - 净卖出是否明显高于净买入
  - 是否出现“高位上榜 + 卖压明显”
- 各子事实第一阶段建议读法：
  - `dragon_tiger_present`
    - `true`：当日有上榜记录
    - `false`：空榜或该票未上榜
  - `net_sell_strength`
    - `weak / medium / strong`
    - 看净卖出是否显著高于净买入，而不是只看“卖出大于买入”这一个条件
  - `high_position_context`
    - `low / medium / high`
    - 看该票是否处在相对偏高、偏拥挤、或高位转弱位置
  - `dragon_tiger_data_quality`
    - `complete / partial / insufficient`
    - 字段不全时必须降级，不允许假装高把握
- `net_sell_strength` 第一阶段建议判定口径：
  - `weak`
    - 仅小幅净卖出；
    - 或卖出虽大，但买入也强，净差不明显；
    - 或只能看到卖出金额，无法确认净差优势
  - `medium`
    - 净卖出有明显优势；
    - 但还不足以说明“卖压主导”
  - `strong`
    - 净卖出相对净买入形成明显压制；
    - 且不是单纯因为成交放大导致的假性绝对值变大
  - 实施提醒：
    - 第一阶段更建议看“相对强弱”和“净差优势”
    - `net_rate` 应作为默认主判断字段，优先于 `net_amount` 绝对额
    - `net_amount` 只作为辅助规模证据，不单独主导强弱分段
    - 若需要规模归一，优先考虑 `amount_rate`，必要时再评估 `net_amount / float_values`
    - 不建议只看单个绝对金额
- `high_position_context` 第一阶段建议判定口径：
  - `low`
    - 价格位置不高；
    - 或没有明显高位转弱背景
  - `medium`
    - 价格已处于相对偏高区；
    - 但尚未出现明显高位转弱确认
  - `high`
    - 价格位置偏高；
    - 且出现高位放量转弱、冲高回落、或上涨延续失败中的至少一种
  - 实施提醒：
    - 第一阶段不要求精确顶部识别；
    - 只要求把“明显不是低位安全承接”的场景筛出来
- `L1` 第一阶段推荐最小实现顺序：
  1. 先判断 `dragon_tiger_present`
  2. 再判断 `net_sell_strength`
  3. 再判断 `high_position_context`
  4. 若数据不足，则写 `dragon_tiger_data_quality` 并整体降级
- 第一阶段不建议的做法：
  - 只要上榜就给高分
  - 只看净卖出绝对值，不看相对强弱
  - 把空榜日直接等同于低风险日
- 第一阶段推荐分段：
  - `0-20`
    - 未上榜
    - 或上榜但卖压不明显
  - `20-50`
    - 有上榜
    - 且存在一定净卖出压力
    - 但缺少高位特征确认
  - `50-75`
    - 明显净卖出
    - 且卖压对价格位置有压制意味
    - 但高位特征确认仍不够强
  - `75-100`
    - 明显净卖出
    - 且高位上榜或高位转弱特征明显
- `L1` 强命中建议：
  - 至少满足：
    - 明显净卖出
    - 价格位置偏高或高位转弱
- `L1` 中命中建议：
  - 上榜
  - 净卖出较明显
  - 但高位背景确认不够强
- `L1` 弱命中建议：
  - 仅上榜
  - 或净卖出存在但优势不大
- `L1` 典型强命中组合例子：
  - `net_sell_strength=strong`
  - `high_position_context=high`
- `L1` 典型中命中组合例子：
  - `net_sell_strength=strong`
  - 但 `high_position_context=medium`
- `L1` 典型弱命中组合例子：
  - 仅 `dragon_tiger_present=true`
  - 或 `net_sell_strength=medium`
  - 但缺少高位背景确认
- `L1` 降级条件：
  - 仅上榜但没有明显净卖出
  - 有净卖出但价格位置不高
  - 数据字段缺失，无法判断卖压强弱
  - 空榜日
- `L1` 冲突降级例子：
  - 净卖出很强，但价格位置并不高，且结构层不支持；
  - 或价格位置很高，但龙虎榜净卖出并不明显；
  - 这类样本应优先降到 `medium`，而不是硬推高分
- `L1` 硬阻断建议：
  - `dragon_tiger_data_quality=insufficient`
  - 无法区分净卖出和净买入方向
  - 无法判断是否高位背景
  - 出现明显脏数据或同票重复冲突记录
- `L1` 与总分的接线原则：
  - `L1 strong` 才有资格作为总分主触发证据；
  - `L1 medium` 最多支持 `medium/high` 候选，不直接支持 `critical`；
  - `L1 weak` 只作为弱提醒，不应主导 `B链` 动作。
- 若未来确需恢复“席位集中度”维度：
  - 必须先新增独立数据来源，例如 `top_inst`
  - 不得在第一阶段用 `block_trade` 冒充龙虎榜席位明细
- 当前保守原则：
  - 空榜日不等于低风险；
  - 空榜日只表示 `L1` 无强证据，不允许因此把总分人为压成极低。

### 6.2B `L0` 结构派发层第一阶段评分建议

- 定位：
  - `L0` 负责回答“这只票的量价结构像不像派发/出货”
  - 它是代理信号，不是硬真相，因此必须保守使用。
- 第一阶段推荐先落成结构化子事实，而不是直接一把算总分：
  - `intraday_reversal_pressure`
  - `volume_weakness_context`
  - `follow_through_failure`
  - `support_absorption_weakness`
  - `structure_data_quality`
- 人话：
  - 先拆清“是不是冲高回落、是不是放量走弱、是不是上涨后接不住、是不是承接变差、数据够不够判断”；
  - 再合成 `structure_distribution_risk_score`；
  - 这样更容易实现，也更容易做只读核查。
- 第一阶段推荐优先观察的现象：
  - 冲高回落
  - 放量但收弱
  - 承接变差
  - 上涨延续失败
  - 连续几日结构走坏，而不是单日噪音
- 各子事实第一阶段建议读法：
  - `intraday_reversal_pressure`
    - `weak / medium / strong`
    - 看是否出现明显冲高后回落、上影偏重、收盘位置走弱
  - `volume_weakness_context`
    - `weak / medium / strong`
    - 看放量是否伴随价格走弱，而不是放量上攻
  - `follow_through_failure`
    - `weak / medium / strong`
    - 看前期上涨后，后续几天是否缺乏延续并转弱
  - `support_absorption_weakness`
    - `weak / medium / strong`
    - 看下跌或震荡时承接是否明显不足、回拉是否无力
  - `structure_data_quality`
    - `complete / partial / insufficient`
    - 关键 OHLCV 或派生上下文不足时必须降级
- 实施口径补充：
  - `L0` 涉及历史窗口、分位、延续失败、放量转弱等判断时，必须复用项目现有 `backtest` 的防前视 / `T+1` 口径；
  - 禁止 `L0` 自己再写一套窗口聚合逻辑，避免研究回放好看、实盘失真。
  - `Phase 0` 必须先确认：
    - `backtest` 是否已经存在可独立复用的防前视窗口工具
    - 若有，`L0` 直接复用该工具
    - 若无，先抽取一个 `share` 层公共防前视窗口工具，再供 `L0` 使用
    - 未完成该确认前，不允许 `L0` 自行实现第二套窗口口径
- `intraday_reversal_pressure` 第一阶段建议判定口径：
  - `weak`
    - 只有轻微上影或轻微回落
    - 收盘位置仍相对健康
  - `medium`
    - 有较明显冲高回落
    - 但还不足以说明派发主导
  - `strong`
    - 冲高后明显回落
    - 且收盘位置偏弱
    - 且不是正常震荡噪音
- `volume_weakness_context` 第一阶段建议判定口径：
  - `weak`
    - 放量不明显
    - 或放量但价格并不弱
  - `medium`
    - 放量伴随一定转弱
    - 但弱化程度有限
  - `strong`
    - 放量明显
    - 且价格转弱、收弱或回吐明显
    - 更像有人在借量出货
- `follow_through_failure` 第一阶段建议判定口径：
  - `weak`
    - 前期上涨后仍有正常延续
    - 或延续失败证据不足
  - `medium`
    - 上涨后延续一般
    - 并开始显出疲态
  - `strong`
    - 前期上涨后明显接不住
    - 后续几天延续失败并转弱
    - 更像上涨末端失去推动力
- `support_absorption_weakness` 第一阶段建议判定口径：
  - `weak`
    - 回踩时仍能看到一定承接
    - 下压后能较快恢复
  - `medium`
    - 承接一般
    - 回拉效率下降
  - `strong`
    - 下压后承接明显不足
    - 回拉无力
    - 更像买盘意愿衰减
- `L0` 第一阶段推荐最小实现顺序：
  1. 先判断 `intraday_reversal_pressure`
  2. 再判断 `volume_weakness_context`
  3. 再判断 `follow_through_failure`
  4. 最后判断 `support_absorption_weakness`
  5. 若数据不足，则写 `structure_data_quality` 并整体降级
- 第一阶段不建议的做法：
  - 只要有长上影就给高分
  - 只看放量，不看价格是否走弱
  - 只根据单日 K 线做强风险判断
  - 把正常强势股高波动误判成派发
- 第一阶段推荐分段：
  - `0-20`
    - 结构正常
    - 或只有单个弱异常
  - `20-50`
    - 出现 1-2 个结构转弱迹象
    - 但持续性不够
  - `50-75`
    - 多个结构转弱迹象同时出现
    - 且不是单日偶发
  - `75-90`
    - 连续结构走坏
    - 并伴随明显放量转弱或承接恶化
- `L0` 不建议给到满分段：
  - 第一阶段 `L0` 上限建议低于 `L1`
  - 例如默认不单独打到 `90+`
  - 理由是结构层误报风险天然高于龙虎榜硬事实层
- `L0` 强命中建议：
  - 至少两个以上结构弱化特征同日或短窗口共振
  - 且最近若干交易日不是单日脉冲噪音
- `L0` 中命中建议：
  - 有 1-2 个结构弱化特征较明显
  - 但持续性或一致性还不够
- `L0` 弱命中建议：
  - 只有单个结构异常
  - 或异常只出现在单日，后续没有延续
- `L0` 降级条件：
  - 只有单日长上影但量能不支持
  - 只有单日放量但价格并未转弱
  - 结构异常只出现一天，次日快速修复
- `L0` 典型强命中组合例子：
  - `intraday_reversal_pressure=strong`
  - `volume_weakness_context=strong`
  - `follow_through_failure=medium/strong`
- `L0` 典型中命中组合例子：
  - `intraday_reversal_pressure=medium`
  - `volume_weakness_context=medium`
  - 或 `support_absorption_weakness=medium`
- `L0` 典型弱命中组合例子：
  - 单日出现长上影
  - 或单日放量但没有持续转弱
- `L0` 冲突降级例子：
  - 结构上看似冲高回落，但成交和后续延续并不弱；
  - 或放量很大，但价格仍强势收住；
  - 这类样本优先降到 `weak/medium`，不强推高分
- `L0` 硬阻断建议：
  - `structure_data_quality=insufficient`
  - 缺少连续窗口，无法判断延续失败或承接变化
  - 只有单日异常，没有足够上下文

### 6.2C `L2` 市场/板块确认层第一阶段评分建议

- 定位：
  - `L2` 不是主判官；
  - 它的职责是减少误报，回答“当前环境是否支持这只票的风险判断”。
- 当前数据可用性边界：
  - `market_breadth_daily_history` 当前历史覆盖从 `2024-05-07` 起，较完整；
  - `sector_resonance_daily_history` 当前历史覆盖从 `2026-03-02` 起，明显更短；
  - 因此第一阶段 `L2` 的主可用环境输入应以 `market_breadth` 为主；
  - `sector_resonance` 在历史回放早期窗口缺失时，只允许降级，不允许强行补齐或伪造确认。
- 第一阶段推荐先落成结构化子事实，而不是直接一把算总分：
  - `sector_resonance_weakness`
  - `market_breadth_weakness`
  - `relative_isolation_check`
  - `environment_data_quality`
- 人话：
  - 先拆清“板块是不是一起弱、市场是不是一起弱、这只票是不是孤例、数据够不够判断”；
  - 再合成 `market_confirmation_score`；
  - 这样更适合做确认层，不会把环境层写成万能解释器。
- 第一阶段推荐优先观察的现象：
  - 所属板块是否同步转弱
  - 市场宽度是否明显恶化
  - 个股走弱是否与板块/市场共振，而不是孤例
- 各子事实第一阶段建议读法：
  - `sector_resonance_weakness`
    - `weak / medium / strong`
    - 看所属板块是否存在同步转弱、扩散走弱、或跟风转弱现象
  - `market_breadth_weakness`
    - `weak / medium / strong`
    - 看市场整体宽度、强弱分布是否明显恶化
  - `relative_isolation_check`
    - `isolated / mixed / confirmed`
    - 看个股走弱到底是孤立现象，还是板块/市场背景下的共振风险
  - `environment_data_quality`
    - `complete / partial / insufficient`
    - 环境事实缺失或互相矛盾时必须降级
    - `sector_resonance` 缺失但 `market_breadth` 可用时，通常至少降到 `partial`
- `sector_resonance_weakness` 第一阶段建议判定口径：
  - `weak`
    - 所属板块整体仍偏稳；
    - 或仅少量个股转弱
  - `medium`
    - 板块内已有一定范围转弱；
    - 但尚未形成明显一致性
  - `strong`
    - 板块整体明显转弱；
    - 个股风险更像板块走坏中的一部分
- `market_breadth_weakness` 第一阶段建议判定口径：
  - `weak`
    - 市场宽度正常或仅轻度转弱
  - `medium`
    - 市场强弱分布有一定恶化
    - 但不构成全面风险背景
  - `strong`
    - 市场宽度明显恶化
    - 风险更像普遍环境问题，而不只是个股偶发波动
- `relative_isolation_check` 第一阶段建议判定口径：
  - `isolated`
    - 个股弱，但板块和市场并不弱
    - 说明环境层不支持强确认
  - `mixed`
    - 个股弱与环境弱有部分重叠
    - 但确认仍不够完整
  - `confirmed`
    - 个股弱、板块弱、市场弱三者方向基本一致
    - 可作为环境强确认
- `L2` 第一阶段推荐最小实现顺序：
  1. 先判断 `sector_resonance_weakness`
  2. 再判断 `market_breadth_weakness`
  3. 最后判断 `relative_isolation_check`
  4. 若数据不足，则写 `environment_data_quality` 并整体降级
- 第一阶段不建议的做法：
  - 只因大盘弱就把所有个股都加高风险
  - 只因板块弱就忽略个股自身并未转弱
  - 把环境层当成主触发器，反过来压过 `L1 / L0`
- 第一阶段推荐分段：
  - `0-20`
    - 市场/板块没有提供风险确认
    - 或环境偏中性
  - `20-45`
    - 有轻度环境转弱
    - 但不形成强确认
  - `45-65`
    - 板块或市场转弱较明显
    - 对个股风险形成背景确认
  - `65-80`
    - 市场与板块同步走弱
    - 个股风险更像环境共振的一部分
- `L2` 上限必须受限：
  - 第一阶段 `L2` 不单独进入 `80+`
  - 不允许单靠环境层把单票直接推成 `critical`
- `L2` 强命中建议：
  - 板块转弱明显
  - 市场宽度同步恶化
  - 且 `relative_isolation_check=confirmed`
- `L2` 中命中建议：
  - 板块或市场有一侧明显转弱
  - 另一侧只给部分支持
  - 或 `relative_isolation_check=mixed`
- `L2` 弱命中建议：
  - 仅环境略弱
  - 但个股更像独立波动
- `L2` 降级条件：
  - 个股弱，但所属板块和市场并不弱
  - 市场弱，但个股所在板块明显逆势
  - 环境指标本身缺失或互相矛盾
- `L2` 典型强命中组合例子：
  - `sector_resonance_weakness=strong`
  - `market_breadth_weakness=strong`
  - `relative_isolation_check=confirmed`
- `L2` 典型中命中组合例子：
  - `sector_resonance_weakness=medium/strong`
  - `market_breadth_weakness=medium`
  - `relative_isolation_check=mixed`
- `L2` 典型弱命中组合例子：
  - 板块略弱
  - 但市场不弱
  - 且个股更像孤立走弱
- `L2` 冲突降级例子：
  - 市场明显弱，但个股所在板块逆势偏强；
  - 或板块明显弱，但市场宽度并未恶化；
  - 这类样本应优先降到 `weak/medium`，不强推环境强确认
- `L2` 硬阻断建议：
  - `environment_data_quality=insufficient`
  - 缺少板块或市场任一关键确认输入
  - 环境信号彼此冲突严重，无法支持确认
- `L2` 与总分的接线原则：
  - `L2 strong` 只能作为强确认层，不应单独主导总分；
  - `L2 medium` 主要用于辅助 `L1 / L0` 升降级；
  - `L2 weak` 只表示环境不支持强确认，不代表个股一定安全。
- `sector_resonance` 缺失时的固定降级规则：
  - 若 `market_breadth` 可用而 `sector_resonance` 缺失：
    - `L2` 允许继续产出；
    - 但 `environment_data_quality` 至少为 `partial`
    - 且 `L2` 不允许作为 `critical` 的强确认来源
  - 若 `market_breadth` 与 `sector_resonance` 同时缺失：
    - `environment_data_quality=insufficient`
    - `L2` 不参与强确认

#### 6.2C-A `L2` 第二阶段候选增量：30 分钟指数风格 / 日内确认

- 当前状态：
  - 只登记为 `L2` 第二阶段候选增量；
  - 不属于第一阶段必做项；
  - 当前第一阶段 `L2` 仍保持“以日级 `market_breadth / sector_resonance / stable_env_shadow_summary` 为主”的口径。
- 候选动机：
  - `L2` 的 `relative_isolation_check` 要回答“这只票的走弱，更像个股单独出货，还是更像市场/风格一起退潮”；
  - 对成长风格票，创业板指 vs 沪深300 这类日内风格差，可能提供额外的环境确认信息；
  - 这类信息的职责是“描述当天环境”，不是“预测明天涨跌”。
- 候选输入来源：
  - 优先复用现有 `zservices/market_env/market_index_risk_facts_service.py` 的 30 分钟指数只读数据来源；
  - 当前固定指数 universe 仍限于：
    - `000300.SH`
    - `000905.SH`
    - `000852.SH`
    - `399006.SZ`
- 候选使用边界：
  - 只允许作为 `L2` 的描述性环境 / 风格确认子项；
  - 只允许输出 `weak / medium / strong` 或 `confirmed / mixed / isolated` 这类离散确认结果；
  - 不允许恢复 `fix-rl-5` 已退役的连续 30 分钟预测特征；
  - 不允许直接接入 RL observation / reward / action / label / serving；
  - 不允许新建第二套 intraday 主链；
  - 不允许单独主导 `risk_score` 或把单票直接推成 `critical`。
- 与 `fix-rl-5` 的边界声明：
  - `fix-rl-5` 已证明：30 分钟指数连续特征不适合继续作为 RL 预测器推进；
  - 本候选增量若未来启用，也只用于 `fix-yj-1` 的 `L2` 描述性确认层；
  - 人话：同一份数据，`RL 预测器` 这条路已经关掉；这里只有“环境描述器”这一种候选角色。
- 推荐验证方式：
  - 不先写进第一阶段主链；
  - 先在 `Phase 5` 或后续只读回放里验证：
    - 加入该候选后，`relative_isolation_check` 对“风格退潮 vs 个股出货”的区分是否更稳定；
    - 是否真的减少误报，而不是只增加解释材料；
  - 只有验证支持，才允许讨论进入 `L2` 正式口径；验证不支持则归档停用。
- 当前结论：
  - 建议正式登记为后续候选，避免遗忘；
  - 但不建议在当前主闭环已跑通的阶段，把第一阶段 `L2` 从“纯日级确认层”直接升级成“日级 + 日内混合确认层”。
  - `2026-06-01` 已把该候选接入 `distribution_risk_fact` 的 research-only 二阶段确认字段，当前只作为高置信日内环境确认输入，不接 RL / 订单 / 仓位主链。

### 6.3 输出建议

- 推荐内部能力名：
  - `distribution_risk_fact`
- 推荐输出字段：
  - `as_of_date`
  - `ts_code`
  - `risk_score`
  - `risk_level`
  - `confidence_score`
  - `confidence_level`
  - `structure_distribution_risk_score`
  - `dragon_tiger_sell_pressure_score`
  - `market_confirmation_score`
  - `hit_reasons`
  - `source_dates`
  - `data_freshness`
  - `usage_boundary`
- SSOT 字段命名固定使用上表：
  - 事实层固定字段名是 `risk_score / risk_level / confidence_score / confidence_level`
  - 下游研究不得再造 `distribution_risk_score / distribution_confidence_score` 作为第二套同义 SSOT 字段
  - 若消费侧需要更业务化命名，只允许在本地变量层做别名，不得写回事实层 SSOT
- 风险分层建议：
  - `low`
  - `medium`
  - `high`
  - `critical`
- 推荐字段边界表：

| 字段 | 类型 | 建议取值 | NULL 语义 |
|---|---|---|---|
| `risk_score` | `float` | `0-100`，越高越危险 | 数据不足，不能参与修订 |
| `risk_level` | `enum` | `low(0-30)` / `medium(30-60)` / `high(60-85)` / `critical(85-100)` | 默认 `low` |
| `confidence_score` | `float` | `0-1`，越高越可信 | 默认 `0.0` |
| `confidence_level` | `enum` | `low` / `medium` / `high` | 默认 `low` |
| `structure_distribution_risk_score` | `float` | `0-100` | 无结构快照则 `NULL` |
| `data_freshness` | `int` | 延迟天数，`0` 表示当期可用 | `>3` 视为过期，不参与 `B链` |
| `dragon_tiger_sell_pressure_score` | `float` | `0-100` | 无龙虎榜数据则 `NULL` |
| `market_confirmation_score` | `float` | `0-100` | 无确认数据则 `NULL` |
| `hit_reasons` | `list[str]` | 命中原因摘要 | 空列表 |
| `source_dates` | `object` | 各子证据来源日期 | 缺失项显式为 `NULL` 或缺键 |
| `usage_boundary` | `enum` | `facts_only` / `research_only` / `formal_candidate` / `formal_active` | 不允许缺省省略 |

- 量纲规则固定如下：
  - 事实层所有业务分数字段 `*_score` 默认统一使用 `0-100`：
    - `risk_score`
    - `structure_distribution_risk_score`
    - `dragon_tiger_sell_pressure_score`
    - `market_confirmation_score`
  - `confidence_score` 是唯一例外，固定 `0-1`，因为它表示置信概率语义。
  - `selector / RL` 若需要归一化，固定由消费侧按 `normalized = score / 100.0` 处理。
  - 归一化值只允许存在于消费侧或研究产物中，不回写事实层 SSOT，避免同一字段两套量纲并存。
- `NULL` 与默认值规则固定如下：
  - `risk_score=NULL` 表示“当前证据不足以给出可用于动作的总风险分”，不是“低风险”
  - 若 `risk_score=NULL`：
    - `risk_level` 只允许作为占位回退，不得被下游解释成安全信号
    - `confidence_score` 应降到低位
    - `usage_boundary` 不得升级到 `formal_active`
  - `hit_reasons=[]` 表示“没有形成稳定命中摘要”，不是“已经证明安全”
  - `source_dates` 缺失项必须显式可见，不允许静默补当前日期
- `source_dates` 建议最小键：
  - `structure_trade_date`
  - `dragon_tiger_trade_date`
  - `market_trade_date`
  - `fact_generated_at`
- `usage_boundary` 固定语义：
  - `facts_only`：只允许用于事实留痕、只读展示、抽样排查
  - `research_only`：允许进入 `T/S/R/D` 研究轨，不允许影响正式计划
  - `formal_candidate`：只表示候选正式能力，仍需门槛签出
  - `formal_active`：已明确进入正式消费者边界

### 6.3A 总分合成与降噪原则

- 当前总分设计优先级固定为：
  - `高精度、低噪音`
  - 不追求一次抓全所有风险
  - 宁可漏掉一部分风险，也不把大量低确定性噪音推给下游
- 人话：
  - 这个模块更像“只报更有把握的危险信号”
  - 不像“宁可多报错也不能漏报”的告警器
- 当前第一阶段不建议直接上复杂动态模型或黑箱加权。
- 当前第一阶段推荐采用：
  - `保守规则合成`
  - `强证据优先`
  - `一致性确认`
  - `冲突即降级`

### 6.3B 三层证据的职责强弱

- `L1 龙虎榜压力层`：
  - 作为相对更硬的外部事实证据；
  - 在总分合成里优先级最高；
  - 但它单独也不能自动推到 `critical`。
- `L0 结构派发层`：
  - 作为个股行为代理证据；
  - 用于确认“像不像派发/出货”；
  - 重要，但不应单独驱动强动作。
- `L2 市场/板块确认层`：
  - 作为环境确认层；
  - 负责降低误报；
  - 主要回答“是单票问题，还是环境共振转弱”；
  - 不应单独把票推成高风险。
- 第一阶段职责排序固定为：
  - `L1 > L0 > L2`
  - 但 `high / critical` 仍要求多层一致，不允许单层独断

### 6.3C 动作级风险信号的保守触发规则

- `low`：
  - 默认状态；
  - 证据弱、缺失多、或互相冲突时优先回落到 `low`
- `medium`：
  - 允许单层较强信号进入；
  - 但默认只作为只读提醒、研究样本或研究态轻微动作候选；
  - 不直接触发强动作；
  - 第一阶段若进入动作，也只允许研究态轻微微调，例如小幅减仓候选，不得直接进入 `critical` 级动作
- `high`：
  - 只允许在至少两层证据同向支持时出现；
  - 且数据新鲜度必须满足要求；
  - 且不存在明显冲突证据
- `critical`：
  - 只允许在“强主证据 + 至少一层强确认 + 高置信 + 高新鲜度”同时满足时出现；
  - 第一阶段必须是极少数、保守发放；
  - 若做不到这一点，宁可降为 `high`，不强推 `critical`
- 明确禁止：
  - 单靠 `L0` 结构形态把股票直接打成 `critical`
  - 单靠 `L2` 市场/板块环境把股票直接打成 `high/critical`
  - 单靠一次龙虎榜异常就对所有票一律给强动作

### 6.3D 降噪与降级规则

- 任一关键输入缺失时：
  - 允许继续生成风险事实；
  - 但必须显式降低 `confidence_score`
  - 且默认不允许升级到 `critical`
- 若三层证据互相打架：
  - 例如龙虎榜偏弱，但结构和环境都不支持；
  - 则总分必须降级；
  - 不允许只因某一层很高就保持强动作等级
- 若数据不新鲜：
  - `data_freshness > 0` 时应降低置信度；
  - `data_freshness > 3` 时不允许参与 `B链`
- 若同一票只是边界弱命中：
  - 允许保留为 `medium`
  - 不为追求召回率强行推到 `high`
- 当前正式推荐：
  - 先把“高噪音但可能有些用”的信号留在研究层；
  - 只把“高把握、强一致”的信号推进动作候选

### 6.3E 第一阶段合成方法边界

- 当前第一阶段推荐的是：
  - 规则化分层合成
  - 不是直接训练一个黑箱总分器
- 第一阶段先不写死复杂数值权重。
- 第一阶段只先写死这些原则：
  - 主证据优先
  - 多层一致才升级
  - 冲突即降级
  - 缺失即降置信
  - `critical` 必须稀缺且保守
- 若后续需要更细权重、阈值、分段函数：
  - 应先基于历史样本做只读分析；
  - 再写入实施卡或正式契约；
  - 不建议当前文档阶段凭经验拍脑袋固化一组复杂参数

### 6.3F 第一阶段总分合成建议

- 第一阶段总分不建议用“简单三层平均值”。
- 推荐使用“主证据 + 一致性加减分”的保守合成方式：
  - `L1` 作为主证据起点
  - `L0` 负责个股结构确认
  - `L2` 负责环境确认与误报抑制
- 推荐合成顺序：
  1. 先确定 `L1` 是否达到中高强度
  2. 再看 `L0` 是否同向支持
  3. 最后用 `L2` 做确认或降级
- 推荐升级逻辑：
  - `L1` 弱时：
    - 总分上限受限
    - 即使 `L0` 偏高，也默认不进 `critical`
  - `L1 + L0` 同时较强时：
    - 才允许总分进入 `high` 候选
  - `L1 + L0 + L2` 三层一致时：
    - 才允许进入 `critical` 候选审查
- 推荐降级逻辑：
  - `L1` 高但 `L0/L2` 都不支持：
    - 降级一档
  - `L0` 高但 `L1` 弱：
    - 最多停在 `medium/high` 边界
  - `L2` 明显反向：
    - 不允许总分维持最强等级
- 第一阶段推荐的总分使用纪律：
  - 总分是“动作候选风险分”
  - 不是数学上完美连续的预测值
  - 它首先服务于筛出少量高把握风险样本
  - 不是为了给所有股票排出一条看似精细的 0-100 全排序曲线

### 6.3G 第一阶段硬触发与硬阻断建议

- 推荐硬触发候选：
  - `L1` 明显强卖压
  - `L0` 连续结构走坏
  - 且 `L2` 不反对
  - 这类样本可进入 `high` 候选池
- 推荐 `critical` 候选附加条件：
  - `L1` 必须强；
  - `L0` 必须强或接近强；
  - `L2` 不能只是不反对，必须提供强确认，或至少 `relative_isolation_check=confirmed`
  - 若 `L2` 只有中性或不反对，不允许从 `high` 直接推到 `critical`
- 推荐硬阻断：
  - 关键字段缺失过多
  - 数据不新鲜
  - 三层明显互相矛盾
  - 只有环境弱，没有个股或龙虎榜主证据
- 推荐硬阻断后处理：
  - 允许继续产出 facts-only 记录
  - 但只给 `low / medium`
  - 不进入 `B链` 强动作候选

### 6.4 产物与历史建议

- 推荐 SSOT：
  - `runtime_data/distribution_risk_fact_last.json`
  - `runtime_data/distribution_risk_fact_history/YYYY-MM-DD__*.json`
- 若后续需要逐票明细历史，建议：
  - latest 放摘要；
  - history 放按日快照；
  - 不把一次性 CLI 输出伪装成正式 SSOT。

### 6.5 A链允许的消费者

- 第一阶段研究允许：
  - `09:00` 盘前计划修订研究轨；
  - selector 候选降权对照；
  - RL observation 候选特征研究；
  - 下游 exit/held risk evidence 对照分析。
- 第一阶段正式禁止：
  - `09:00` 正式覆盖 `default`
  - selector 正式降权
  - RL 正式 observation / reward / label / serving 接线
  - 下游正式执行链接线
- 第一阶段禁止：
  - 直接进入正式资金、订单、仓位、Team Gate。

## 7. B链：09:00盘前正式计划修订链

### 7.1 目标

- 在保留前夜基础计划的前提下，基于次日早上新增到齐的风险证据，生成“当日唯一最终正式计划”候选。
- `B链` 必须先走研究态，再决定是否进入正式态。
- 研究态目标：
  - 证明“盘前修订”是否真实有收益、是否稳定、是否不会误伤。
- 正式态目标：
  - 仅在研究态通过后，把候选 final 覆盖到正式 `default`。

### 7.2 基础读法

- `17:30`：
  - 生成 `基础计划`。
- 次日 `08:30 / 08:45 / 09:00` 三次检测龙虎榜数据是否到齐。
- 推荐数据到齐判定：
  - `trad_data/unified/raw/dragon_tiger/YYYYMMDD_dragon_tiger.csv` 存在；
  - 文件最大 `trade_date` 等于 `T-1`；
  - `trad_data/metadata/dragon_tiger_list/cache.json` 已更新到同一交易日；
  - 若当天确实是空榜日，也必须有显式“空快照已完成”的可观测结果，不能靠猜测。
- 数据到齐后：
  - 读取 `A链` 风险事实；
  - 生成 `final_candidate`；
  - 在研究态仅做 diff / history / 评估，不覆盖正式 `default`；
  - 仅当 `T轨` 通过门槛后，才允许正式态把 `default = final`。
- 若 `09:00` 仍未到齐：
  - fail-closed；
  - 保留基础计划继续作为正式计划；
  - `default = baseline`；
  - 明确记录“未完成修订”的原因，不得生成脏 final。

### 7.3 计划版本设计

- 同日推荐保留 3 个文件语义：
  - `trading_plan_baseline.json`
  - `trading_plan_final.json`
  - `trading_plan_default.json`
- 推荐语义：
  - `baseline`：前夜基础计划，生成后不可覆盖。
  - `final`：`09:00` 修订后的最终计划，若未修订则可不存在。
  - `default`：对下游统一可见的“当前正式计划”。
- 研究态固定切换规则：
  - `17:30` 后：
    - `default = baseline`
  - `09:00` 即使成功产出 `final`：
    - `default` 仍保持 `baseline`
    - `final` 只用于 diff、历史、评估与 UI 对照
- 正式态固定切换规则：
  - 只有 `T轨` 达标并完成正式化后，才允许：
    - `17:30` 后 `default = baseline`
    - `09:00` 修订成功后 `default = final`
    - `09:00` 修订失败或数据未到齐时 `default` 回退/保持 `baseline`
- 三文件存在性规则：
  - `baseline`：当日一旦生成，必须存在
  - `final`：只有当日修订成功且生成完整结果时才允许存在
  - `default`：当日只允许存在一份，且必须明确指向当前正式计划
- 覆盖规则：
  - `baseline` 不可被 `09:00` 流程覆盖
  - `final` 不允许回写 `baseline`
  - `default` 只允许按既定切换规则更新，不允许 UI 或研究脚本私自改写
- 历史兼容规则：
  - 新目录语义下，历史页优先按 `baseline / final / default` 三文件读取
  - 旧单文件目录只作为历史兼容读取，不反向约束新三文件设计
- 这样做的收益：
  - 下游仍只读 `default`，不被强迫理解双计划；
  - UI 和历史可以同时回看 `baseline / final / diff`；
  - 不会新长一套正式消费者入口。

### 7.4 修订动作边界

- 允许的修订类型：
  - 对高风险持仓票提高卖出比例；
  - 对极高风险票改成清仓/退出；
  - 对高风险候选票取消新增买入；
  - 对边界风险票降低计划优先级或降级 action。
- 第一阶段不建议做的动作：
  - 盘中自动卖出；
  - 绕过计划层直接改订单执行器；
  - 用出货风险直接放大其他股票仓位；
  - 修改资金总量或资金管理主逻辑。
- 研究态建议先用有界规则表做对照，不直接写正式生产：

| `risk_level` | 持仓票研究动作 | 候选票研究动作 | 安全边界 |
|---|---|---|---|
| `critical` | `reduce +30%` 或 `exit_candidate` | 无条件移除 | 单票最高不超过 `100%` 卖出 |
| `high` | `reduce +15%` | 降权或移除 | 不新增股票 |
| `medium` | `reduce +5%` | 仅记录 | 不覆盖正式 |
| `low` | 不变 | 不变 | 仅记录 |

- 正式态额外约束：
  - 单次修订最多影响持仓票的 `30%`
  - 不允许因为出货风险新增新票
  - 不允许把 `B链` 变成“全盘清仓器”
  - `critical` 候选买入票：
    - 直接从候选移除；
    - 不看方向条件；
    - 理由是买入是主动行为，高风险时取消买入是零新增风险动作。
  - `critical -> exit` 只适用于已持有股票，且只允许在：
    - 风险分高；
    - 置信度高；
    - 且与原计划已有卖出/减仓方向同向；
    - 三者同时满足时进入候选
  - 若原计划是纯 `buy` 候选，不允许用“不同向”作为保留理由继续买入。

### 7.5 B链输出建议

- 推荐内部能力名：
  - `distribution_plan_adjustment`
- 推荐 SSOT：
  - `runtime_data/distribution_plan_adjustment_last.json`
  - `runtime_data/distribution_plan_adjustment_history/YYYY-MM-DD__*.json`
- 推荐最小字段：
  - `as_of_date`
  - `baseline_plan_path`
  - `final_plan_path`
  - `default_plan_path_after_apply`
  - `adjustment_status`
  - `generated_at`
  - `dragon_tiger_data_ready`
  - `adjusted_symbols`
  - `blocked_symbols`
  - `diff_summary`
  - `reason_summary`
  - `risk_snapshot`
  - `usage_boundary`
- `distribution_plan_adjustment` 字段语义固定如下：
  - `baseline_plan_path`：
    - 必填
    - 指向当日 `baseline`
  - `final_plan_path`：
    - 研究态允许为空
    - 只有成功生成 `final` 时才填写
  - `default_plan_path_after_apply`：
    - 必填
    - 研究态通常仍指向 `baseline`
    - 正式态才允许在修订成功后指向 `final`
  - `adjustment_status` 建议固定枚举：
    - `baseline_only`
    - `final_generated_research_only`
    - `final_applied_formal`
    - `failed_closed_to_baseline`
  - `dragon_tiger_data_ready`：
    - 只回答“前一交易日龙虎榜事实是否已完成可消费准备”
    - 不等同于“风险分一定可用”
  - `risk_snapshot`：
    - 只保留本次修订真正引用的摘要
    - 不把整份研究诊断原样塞入

## 8. UI 与历史展示设计

### 8.1 当天主视图

- 当天主视图必须同时显示：
  - `基础计划生成时间`
  - `最终计划生成时间`
  - `当前正式计划版本`
  - `今日计划是否已生成`
  - `今日最终计划是否已修订完成`
- 其中“今日计划是否已生成”必须红字明确显示：
  - `今日基础计划未生成`
  - `今日最终计划未生成`
  - 或 `今日最终计划已生成`
- 当天主视图只展示与“今天计划怎么执行”直接相关的内容：
  - 计划版本
  - 计划差异
  - 风险原因
  - 当天执行边界
- 当天主视图不再展示：
  - `RL自身盈利能力`
  - `计划长期盈利能力`
  - `赚钱回放`
  - `跑赢基准`
  - `delta_vs_equal_weight`
  - `sharpe_ratio`
  - `Step C` 研究治理验收
  - 其他不直接回答“今天做什么、为什么这么做”的研究专项内容

### 8.2 误导防护

- `0点后` 不允许直接把“最近一份旧计划”继续当成“今日计划”展示。
- 若当天目录不存在：
  - 主视图显示红字未生成；
  - 历史页仍可看前一天计划。
- 当前 UI 已有的坑必须修：
  - `generated_at` 不能继续用 `datetime.now()` 冒充；
  - 必须读取 `raw_plan.plan_metadata.generated_at`。
- `generated_at` 读取优先级固定如下：
  - 计划文件自身的 `plan_metadata.generated_at`
  - 若字段缺失：
    - 显示“生成时间缺失”
    - 不允许 UI 兜底填当前时间
- 当天主视图红字状态建议固定为：
  - 当日 `baseline` 不存在：
    - `今日基础计划未生成`
    - `今日最终计划未生成`
  - 当日 `baseline` 存在、`final` 不存在：
    - `今日基础计划已生成`
    - `今日最终计划未生成`
  - 当日 `final` 已生成但研究态未应用：
    - `今日基础计划已生成`
    - `今日最终计划已生成（研究态，未应用为正式计划）`
  - 当日 `final` 已生成且正式态已应用：
    - `今日基础计划已生成`
    - `今日最终计划已生成（已应用为正式计划）`
- `0点后` 的禁冒充规则固定如下：
  - 只要当天目录不存在，就不得继续把前一日 `default/latest` 当成“今日计划”
  - 可以提供“查看上一交易日计划”的历史入口
  - 但主视图标题、状态文案、生成时间都必须按“今日未生成”展示
- 当前 UI 已有的混杂问题也必须修：
  - 交易计划页里不应继续混读 `研究链盈利对比` 与 `正式生产计划展示`；
  - 避免用户把研究链对比误解成当天正式交易计划结论。

### 8.3 差异展示

- 同日差异区最小展示：
  - 哪些票从 `buy -> hold / remove`
  - 哪些票从 `hold -> reduce / exit`
  - 哪些票仓位目标被下调
  - 每只票的关键原因摘要
  - 风险分与置信度
- 原因展示建议只保留高信号摘要：
  - `龙虎榜卖压高`
  - `结构派发风险高`
  - `板块/市场确认转弱`
  - `综合风险达到 final 调整门槛`

### 8.4 近1年历史

- 历史页推荐直接扫描：
  - `reports/trader_plans/YYYY-MM-DD/trading_plan_baseline.json`
  - `reports/trader_plans/YYYY-MM-DD/trading_plan_final.json`
  - `runtime_data/distribution_plan_adjustment_history/`
- 历史能力建议支持：
  - 按日期查看 baseline / final / diff；
  - 查看原因摘要与风险摘要；
  - 查看某票在过去一年被“出货风险修订”的次数。

### 8.5 RL研究专项页边界

- 推荐新增独立 `RL研究专项页`，但它不属于交易计划页主视图。
- 该专项页只展示：
  - `research-only`
  - `shadow`
  - `offline compare`
  - `候选实验`
  - `研究链盈利能力`
  - `研究链计划能力`
- 该专项页明确不展示：
  - 正式生产计划 latest 主结论
  - 正式生产收益主结论
  - 正式生产 vs 研究链混合总成绩单
- 页面必须清晰标注：
  - `仅研究链`
  - `不代表正式生产`
  - `不直接用于当天正式交易裁决`

### 8.6 RL研究专项页数据清单

- `RL研究专项页` 允许读取的数据类型：
  - `research-only` 研究产物
  - `shadow` 对照产物
  - `offline compare` 只读对照产物
  - 研究链专用 `history` 产物
- `RL研究专项页` 推荐采用 `显式白名单`，不采用宽通配：
  - 允许长期来源必须逐条列名、逐条审核；
  - 不允许仅写成 `runtime_data/*research*`、`runtime_data/tmp/*` 这类宽规则直接实施。
- 当前推荐白名单原则：
  - 第一优先：后续新增专用研究产物前缀，例如 `runtime_data/rl_research_*`
  - 第二优先：已明确 owner、已明确 `research_only=true`、且字段语义稳定的专项研究产物
  - 第三优先：只读 `offline compare` 专项产物，但必须在页面上标记为对照研究，不得冒充正式结果
- 当前不建议直接长期读取的来源：
  - `runtime_data/tmp/*`
  - 无 owner 模块说明的临时产物
  - 既可能承载正式治理结果、又可能承载研究草稿的混合产物
- `RL研究专项页` 禁止读取的数据类型：
  - `reports/trader_plans/YYYY-MM-DD/trading_plan_default.json` 作为专项主展示来源
  - 正式生产 `latest` 主结论
  - 正式生产收益主账本
  - 正式生产 `promotion` / `current` / `serving` 主口径
  - 任何会被用户误读成“正式当日计划已采纳”的生产产物
- 当同名字段同时存在 `正式版` 与 `研究版` 时，固定优先级：
  - `研究专项页：研究版 > shadow版 > offline-compare版`
  - `交易计划页：正式版 > baseline/final/default 正式计划版`
- 研究专项页页面文案必须明确：
  - 数据来源是 `研究链`
  - 不是 `正式生产`
  - 结论只用于研究判断，不用于当天正式裁决
- 后续实施前，必须先在专项页方案或契约里补齐“首批白名单文件清单”，至少写明：
  - 文件路径
  - owner 模块
  - `research_only / shadow / offline_compare` 身份
  - 是否有 history
  - 是否允许进入页面主指标区

### 8.7 交易计划页区块迁移清单

- `必须迁出` 到 `RL研究专项页` 的现有内容：
  - `赚钱回放`
  - `跑赢基准`
  - `delta_vs_equal_weight`
  - `sharpe_ratio`
  - `offline_eval_verify_summary`
  - `Step C 局部 shadow 验收`
  - `RL 输入边界护栏`
  - 其他不直接回答“今天计划怎么执行”的 RL 治理/研究验收读板
- `可暂缓迁出，但不得放在主视图核心区域` 的内容：
  - 研究性质的结构意图读板
  - 非当天执行必需的长期治理摘要
  - 训练充分性/晋级候选说明
- `应保留` 在交易计划页的内容：
  - 基础计划 / 最终计划
  - 计划生成时间
  - 计划差异
  - 出货风险原因摘要
  - 当天卖出/减仓/回避动作的人话解释
  - 当天执行边界与 fail-closed 状态
- `若需要最小过渡态`：
  - 可以先把待迁内容收进单独折叠区；
  - 但折叠区标题必须明确为 `研究专项（待迁出）`；
  - 不得继续放在计划主结论附近，避免误读。

## 9. 对 selector / RL / 下游策略的规划

### 9.1 selector 规划

- 推荐先做研究链，不直接进正式选股。
- 研究目标：
  - 高出货风险票降权后，候选质量是否变好；
  - 是否减少“隔天高位接力失败”的候选误入。

### 9.2 RL 规划

- 推荐只做研究，不直接喂原始龙虎榜。
- 推荐方向：
  - 只喂低维风险事实，而不是原始席位明细；
  - 例如：
    - `risk_score`
    - `confidence_score`
    - `dragon_tiger_sell_pressure_score`
    - `market_confirmation_score`
- RL / selector 若消费上述分数：
  - `risk_score / dragon_tiger_sell_pressure_score / market_confirmation_score` 先按 `score / 100.0` 归一化；
  - `confidence_score` 直接按 `0-1` 使用；
  - 不新增第二套同义事实字段名。
- 研究目标：
  - 看是否能帮助 RL 更早理解“该减仓/退出”的环境与个股风险。
- 展示边界也一并固定：
  - RL 相关收益、回撤、Sharpe、跑赢 equal-weight 之类的对比，只能放在 `RL研究专项页`；
  - 不再放在交易计划页主读板里；
  - 且专项页只展示研究链数据，不混用正式生产口径。

### 9.3 下游策略规划

- 可研究的下游方向：
  - held/exit 风险证据增强；
  - 次日计划出货优先级排序；
  - 风险解释与复盘读板。
- 第一阶段不建议：
  - 直接把它塞进正式下单执行链。

## 10. 推荐实施顺序

### 10.1 Phase 0：契约与数据就绪

- 状态：`部分实施`
- 推荐按日级子项推进：
  - `P0-M1` 三文件计划语义
    - `P0-M1.1` 明确 `baseline/final/default` 三文件职责、覆盖规则、回退规则
    - `P0-M1.2` 明确 `daily_signals / trading_plan_brief / 历史扫描` 统一只读 `default` 的兼容边界
    - `P0-M1.3` 明确旧单文件目录与新三文件目录的兼容读法
  - `P0-M2` 出货风险事实 SSOT 契约
    - `P0-M2.1` 明确 `distribution_risk_fact` 固定字段名
    - `P0-M2.2` 明确字段量纲、归一化责任与 `NULL` 语义
    - `P0-M2.3` 明确 `distribution_plan_adjustment` 最小字段与 latest/history 语义
  - `P0-M3` UI 时间读法纠偏
    - `P0-M3.1` 修正 `generated_at` 只能读取 `plan_metadata.generated_at`
    - `P0-M3.2` 明确 `0点后` 未生成当天计划时的红字状态与旧计划禁冒充规则
  - `Phase 0` 当前收口结论：
    - `P0-M1` 已明确研究态/正式态下 `baseline/final/default` 的切换、覆盖、存在性与兼容边界
    - `P0-M2` 已明确 `distribution_risk_fact / distribution_plan_adjustment` 的字段名、量纲、`NULL` 与边界语义
    - `P0-M3` 已明确 `generated_at` 唯一合法来源与当天红字状态读法
  - `2026-05-30` 已落地 / 已核实：
    - `P0-M1` 已落地最小只读收口：
      - `zservices/trading/trading_plan_generation_shared.py`
        - 集中 `default / final / baseline / legacy baseline / governed default` 文件名语义与排序优先级
      - `zui/pages/trading_plan_page.py`
        - 历史页已按 `default > final > baseline > legacy baseline > per-trader` 排序展示
        - 同日文件已增加语义标签，避免误把 legacy baseline 当成当前正式计划
        - 同日对照 diff 已补兼容 fallback：
          - 缺 `baseline` 但存在 `default + final` 时，若 `default != final`，允许把 `default` 作为 `baseline` alias 做只读对照
          - 若 `default == final`，则明确不把 `default` 误读成 `baseline`
      - `zui/pages/trade_gate_review_page.py`
        - baseline 对照已显式标成 `legacy baseline`
      - `zservices/preflight/trading_plan_briefing_service.py`
      - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
      - `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`
        - 已复用共享 `default` 文件名常量，正式行为不变
    - `P0-M2` 已落地最小 research-only 共享契约：
      - `share/contracts/distribution_risk_contracts.py`
      - `share/contracts/model_version_contracts.py`
      - `share/contracts/__init__.py`
      - `docs/architecture/PROJECT_CONTRACTS.md`
    - `P0-M3.1` 已落地：
      - `zui/pages/trading_plan_page_modules/trading_plan_page_view_models.py`
      - `generated_at` 只读 `raw_plan.plan_metadata.generated_at`
      - 缺失时明确显示 `生成时间缺失`
    - `P0-M1` 当前消费者边界已核实，但还未改正式主链：
      - `scheduler_selection_mixin` 的信号导出仍只读取 `trading_plan_default.json`
      - `trading_plan_briefing_service` 仍以 `trading_plan_default.json` 为唯一正式计划入口，`governed` 只是并行只读对照
      - `scheduler_core_mixin` 启动补洞仍要求 `trading_plan_default.json + 4 trader` 计划文件齐全
      - `trading_plan_page` 当前主视图仍以 `trading_plan_default.json` 为正式展示入口
      - `trade_gate_review_page` 仍保留旧命名 `trading_plan_baseline_<trader>.json` 对照读法
      - `trading_plan_generation_shared` 仍保留旧 helper：`trading_plan_baseline_<label>.json`
  - `P0-M4` 前置 producer
    - `P0-M4.1` 当前已部分收口：
      - 当前代码事实已固定为：
        - 优先读取 `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + history`
        - 仅当 `trade_date < 2026-05-15` 时，才允许回退 `runtime_data/tmp/structure_intent_report_last.json + history`
        - `2026-05-15` 及之后的窗口若缺 `fullscope`，当前固定显式落成缺失窗口，不再静默吃 legacy tmp
      - `distribution_risk_daily_snapshot` producer 已按上述优先级接线
      - 当前仍保留 legacy fallback，但只用于 `fullscope` 自动刷新前的历史补窗
    - `P0-M4.1A` 已实施：
      - 已确认当前不存在可直接复用的独立 `L0` 防前视窗口 helper
      - 已抽取 `share/utils/asof_window_utils.py`
      - 已把 `slice_history_df_until_as_of()` 接入：
        - `share/utils/stock_selection_feature_builders.py`
        - `share/utils/stock_selection_feature_builders_archive.py`
        - `share/utils/stock_selection_supervised_features.py`
      - 已补调用方不前视测试并通过 Docker/app 定向验证
    - `P0-M4.2` 已实施：
      - 已新增 `zservices/preflight/distribution_risk_daily_snapshot_service.py`
      - 已生成 research-only：
        - `runtime_data/distribution_risk_daily_snapshot_last.json`
        - `runtime_data/distribution_risk_daily_snapshot_history/*.json`
      - 当前只抽取 `structure_intent` 同源 `distribution_risk_score`
      - 仅用于 research-only latest/history 留痕，不接正式消费者
  - `P0-M4.3` 当前已实施：
    - 已新增 `zservices/preflight/distribution_risk_shared_loader.py`
    - 已提供 `distribution_risk_daily_snapshot / distribution_risk_fact` 的统一 latest/history 只读入口
    - `T/S/R/D` 四轨当前已复用该入口：
      - `distribution_t_track_plan_adjustment / formal_pre_review / long_window_eval / backfill`
      - `distribution_s_track_selector_compare / backfill`
      - `distribution_r_track_observation_candidate / no_write_ablation_readout / isolated_training_spec_review / backfill`
      - `distribution_d_track_exit_compare / formal_pre_review / backfill`
    - `distribution_phase5_gate_review_service.py` 也已沿同一 helper 汇总四轨 latest/history 读法

### 10.1A Phase 0A：消费者同步改造清单

- 状态：`部分实施`
- 工作项：
  - 明确 `trading_plan_briefing_service` 如何从旧单文件读法切到 `baseline/final/default` 三文件语义；
  - 明确 `trading_plan_page` 当天主视图如何判定：
    - 当前基础计划
    - 当前最终计划
    - 当前正式默认计划
  - 明确 `trading_plan_page` 历史页如何展示同日 `baseline / final / default`，以及默认排序规则；
  - 明确 `daily_signals` 仍只读取 `trading_plan_default.json`，不直接读 `baseline` 或 `final`；
  - 明确 `trading_plan_brief_last.json` 的生成口径：
    - 盘前修订前如何读；
    - 盘前修订后如何读；
    - 若 `09:00` 修订失败时如何回退；
  - 明确新增文件后的历史扫描与旧目录兼容策略，避免历史页把旧单文件目录误读成新三文件目录异常。
- 当前代码事实（`2026-05-30`）：
  - `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`
    - `daily_signals` 当前硬读 `reports/trader_plans/<day>/trading_plan_default.json`
    - per-trader 信号导出会显式跳过 `trading_plan_baseline_*` 与 `trading_plan_governed_*`
  - `zservices/preflight/trading_plan_briefing_service.py`
    - `_resolve_as_of_date()` 只把“存在 `trading_plan_default.json` 的日期目录”视作有效计划日
    - `generate_trading_plan_briefing_report()` 当前只强依赖 `default`，`governed` 仅作可选补充
  - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
    - 启动补洞 `_startup_gap_plan_paths()` 当前只检查 `trading_plan_default.json + trading_plan_<trader>.json`
    - 还没有 `baseline/final/default` 三文件一致性检查
  - `zui/pages/trading_plan_page.py`
    - 当天主视图 `_generate_and_display_plan()` 当前只读取 `trading_plan_default.json`
    - 历史索引 `_load_workflow_plans_index()` 已按三文件优先级与旧命名兼容判定排序
    - 同日对照 `_build_same_day_workflow_plan_compare_readout()` 已支持 `default` 的保守 baseline alias fallback，并显式防止把 `default==final` 误读成基础计划
  - `zui/pages/trade_gate_review_page.py`
    - 当前把 `trading_plan_<trader>.json` 视作 canonical
    - 把 `trading_plan_baseline_<trader>.json` 视作旧备份对照
  - `zservices/trading/trading_plan_generation_shared.py`
    - 仍提供 `_baseline_plan_path_for()`，产出旧命名 `trading_plan_baseline_<label>.json`
    - 说明当前还不适合直接切成新三文件正式命名

### 10.2 Phase 1：A链落地

- 状态：`部分实施`
- 工作项：
  - 先生成 `distribution_risk_daily_snapshot`；
  - 再生成逐票出货风险事实 `latest + history`；
  - 第一阶段默认先跑 `watch_list`：
    - 当前持仓；
    - 当前候选池；
    - 必要的人工观察票；
  - 第一阶段不做全市场扫描；
  - 全市场扫描只允许在 `S轨` 或后续专门研究阶段单独评估是否值得开启；
  - 全部先走 `research-only`；
  - 不改变任何正式交易行为；
  - 补对应只读测试与历史抽样脚本。
  - `2026-05-30` 已落地 / 已核实：
    - 已新增 `zservices/preflight/distribution_risk_fact_service.py`
    - 已生成 research-only：
      - `runtime_data/distribution_risk_fact_last.json`
      - `runtime_data/distribution_risk_fact_history/*.json`
    - `2026-05-31` 已补最小多源 facts：
      - 默认仍以 `structure_distribution_risk_score` 作为主结构分；
      - 若当日 `trad_data/unified/raw/dragon_tiger/YYYYMMDD_dragon_tiger.csv` 可用，则保守补 `dragon_tiger_sell_pressure_score`
      - 若当日 `runtime_data/market_breadth_daily_* + sector_resonance_daily_*` 可用，则保守补 `market_confirmation_score`
      - 当前 `metadata.fact_mode` 已区分：
        - `structure_only`
        - `multi_source_research_only`
      - 当前仍固定 `research_only`，不接正式消费者
    - 当前 `watch_list` 边界固定为：
      - 优先显式 `watch_list_symbols`
      - 未提供时回退聚合：
        - `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
        - `runtime_data/accounting/account_snapshot_last.json` 或同日 history
    - 当前仍不做：
      - 全市场扫描
      - 正式消费者接线

### 10.3 Phase 2：分模块研究轨

- 状态：`部分实施`
- 工作项：
  - `T轨`：交易计划 `09:00` 盘前修订研究
  - `S轨`：selector 候选降权研究
  - `R轨`：RL observation 候选特征研究
  - `D轨`：下游 held / exit 风险证据研究
  - `2026-05-31` 已落地 / 已核实：
  - `T轨` 已新增最小 research-only 长窗评估：
    - `zservices/preflight/distribution_t_track_long_window_eval_service.py`
    - 输出：
      - `runtime_data/research/distribution_t_track/distribution_t_track_long_window_eval_last.json`
      - `runtime_data/research/distribution_t_track/distribution_t_track_long_window_eval_history/*.json`
    - 当前最小研究动作：
      - 读取 `distribution_plan_adjustment_history + baseline/final plans + 本地 stock_daily`
      - 对修订命中票按 `open->open` 可执行口径计算 `5日` 后验代理收益
      - 统计 `baseline vs final` 的窗口级代理收益差、负收益命中改善率与样本数
    - 当前固定边界：
      - 只写 research-only 长窗证据
      - 不切正式 `default`
      - 不改正式 `daily_signals / 订单 / 仓位`
    - 当前已补最小诊断：
      - `missing_future_return_window_count`
      - `missing_future_return_dates`
      - `available_trade_day_end`
      - 直接解释“为什么有 ready adjustment，但还没法进入 5日后验代理评估”
  - `T轨` 已新增 research-only 历史 backfill / replay 串联服务：
    - `zservices/preflight/distribution_t_track_backfill_service.py`
    - 当前最小研究动作：
      - 批量串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_plan_adjustment`
      - 再补 `distribution_t_track_long_window_eval -> distribution_phase5_gate_review`
      - 再补 `distribution_t_track_formal_pre_review`
      - 对 `baseline_only` 窗口补 `no_adjustment_reason_codes`，直接说明为什么没有触发修订
      - 已复用 batch snapshot 读取，避免同一批 `structure_intent_report` 被重复扫描
      - 只服务 `T轨` 样本补齐，不接正式主链
    - 当前固定边界：
      - 仍然只写 research-only latest/history
      - 不切正式 `default`
      - 不改正式 scheduler / 资金 / 订单 / 仓位
  - `S轨` 已新增最小 research-only compare：
    - `zservices/preflight/distribution_s_track_selector_compare_service.py`
    - 输出：
      - `runtime_data/research/distribution_s_track/distribution_s_track_selector_compare_last.json`
      - `runtime_data/research/distribution_s_track/distribution_s_track_selector_compare_history/*.json`
    - 当前最小研究动作：
      - 读取 `distribution_risk_fact + stock_selection_history + 本地 stock_daily`
      - 对 selector 候选中的 `high / critical` 风险票做 research-only 剔除对照
      - 新增 research-only soft downweight 对照：
        - `critical -> 0.0`
        - `high -> 0.5`
        - `medium -> 0.75`
        - `low / unknown -> 1.0`
      - 新增 `downweighted_future_return_5d_mean` 与 `delta_downweighted_vs_baseline_future_return_5d_mean`
      - 用本地 `open->open` 可执行口径计算 `5日` 后验收益均值
      - `Phase 5` 已同步优先读取 soft downweight 长窗证据；缺失时才回退旧剔除指标
    - 当前固定边界：
      - 只写研究产物
      - 不改正式 selector 排序
      - 不改正式交易计划 / RL / 下游执行
  - `R轨` 已新增最小 research-only observation candidate 导出：
    - `zservices/preflight/distribution_r_track_observation_candidate_service.py`
    - 输出：
      - `runtime_data/research/distribution_r_track/distribution_r_track_observation_candidate_last.json`
      - `runtime_data/research/distribution_r_track/distribution_r_track_observation_candidate_history/*.json`
    - 当前最小研究动作：
      - 读取 `distribution_risk_fact + stock_selection_history`
      - 为各 trader 候选票导出低维风险事实特征
      - 补最小 `3日` 滚动聚合：均值 / 最大值 / high_or_critical 天数
    - 当前固定边界：
      - 只写 research-only 候选特征
      - 不注册 runtime profile
      - 不启动训练
      - 不改正式 RL `observation / reward / action / label / serving`
  - `R轨` 已新增长窗 backfill / coverage 聚合：
    - `zservices/preflight/distribution_r_track_backfill_service.py`
    - 输出：
      - `runtime_data/research/distribution_r_track/distribution_r_track_backfill_last.json`
      - `runtime_data/research/distribution_r_track/distribution_r_track_backfill_history/*.json`
    - 当前最小研究动作：
      - 读取 `stock_selection_history` 历史选股日
      - 批量串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_r_track_observation_candidate`
      - 聚合核心低维风险特征的覆盖率、样本厚度与滚动窗口稳定性
      - 把 `R轨` 长窗证据接入 `Phase 5` 分轨读板优先读法
    - 当前固定边界：
      - 只写 research-only backfill
      - 不注册 runtime profile
      - 不启动训练
      - 不改正式 RL `observation / reward / action / label / serving`
  - `R轨` 已新增 isolated ablation pre-review：
    - `zservices/preflight/distribution_r_track_isolated_ablation_pre_review_service.py`
    - 输出：
      - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_ablation_pre_review_last.json`
      - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_ablation_pre_review_history/*.json`
    - 当前最小研究动作：
      - 统一读取 `observation_candidate + backfill + phase5`
      - 回答“当前是否已具备进入 isolated/no-write ablation 设计的只读条件”
      - 给出推荐特征包与暂缓特征
    - 当前真实 latest：
      - `review_status = ready_for_isolated_ablation_design`
      - 推荐特征包：
        - `distribution_risk_score`
        - `confidence_score`
        - `rolling_3d_distribution_risk_score_mean`
        - `rolling_3d_distribution_risk_score_max`
        - `rolling_3d_confidence_score_mean`
        - `rolling_3d_high_or_critical_days`
      - 暂缓特征：
        - `dragon_tiger_sell_pressure_score`
        - `market_confirmation_score`
    - 当前固定边界：
      - 只允许 isolated / no-write ablation
      - 不允许直接接正式 RL observation / reward / action / label / serving
      - 不允许把 pre-review 产物误读成正式 RL cutover 证据
  - `R轨` 已新增 no-write ablation 代理读板：
    - `zservices/preflight/distribution_r_track_no_write_ablation_readout_service.py`
    - 输出：
      - `runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_last.json`
      - `runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_history/*.json`
    - 当前最小研究动作：
      - 复用 `observation_candidate + backfill + isolated_ablation_pre_review`
      - 对比“当前正式 RL 不含出货风险特征”的 baseline contract 与 `distribution_risk_low_dim_v1_candidate`
      - 输出推荐特征包覆盖率、样本厚度、no-write verdict 与 safety floor
    - 当前已接入：
      - `R轨 backfill` 串联刷新
      - `Phase 5` 优先读法
      - `RL研究专项` 只读白名单与页面展示
    - 当前固定边界：
      - 不是正式 ablation 结果
      - 不写训练数据
      - 不注册 runtime profile
      - 不启动训练
      - 不改正式 RL `observation / reward / action / label / serving`
  - `D轨` 已新增最小 research-only held/exit compare：
    - `zservices/preflight/distribution_d_track_exit_compare_service.py`
    - 输出：
      - `runtime_data/research/distribution_d_track/distribution_d_track_exit_compare_last.json`
      - `runtime_data/research/distribution_d_track/distribution_d_track_exit_compare_history/*.json`
    - 当前最小研究动作：
      - 读取 `distribution_risk_fact + account_snapshot + stock_selection_history + 本地 stock_daily`
      - 生成持仓/观察票风险解释摘要
      - 给出 research-only `held_exit_candidate / held_reduce_candidate / observe` 排序
      - 用本地 `open->open` 可执行口径计算 `5日` 后验收益对照
    - 当前固定边界：
      - 只写 research-only compare
      - 不改正式卖出执行
      - 不改正式 held / exit 裁决
  - `D轨` 已新增长窗 backfill 聚合：
    - `zservices/preflight/distribution_d_track_backfill_service.py`
    - 输出：
      - `runtime_data/research/distribution_d_track/distribution_d_track_backfill_last.json`
      - `runtime_data/research/distribution_d_track/distribution_d_track_backfill_history/*.json`
    - 当前最小研究动作：
      - 读取正式 `account_snapshot_history` 历史持仓日
      - 在 research-only 下安全合并 `reset_archives/*/runtime_data__accounting/account_snapshot_history`
      - 同日优先正式账本，不覆盖正式账本
      - 批量串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_d_track_exit_compare`
      - 聚合 `held_exit_candidate / held_reduce_candidate` 的 `5日` 后验走差样本
      - 把 `D轨` 长窗证据接入 `Phase 5` 分轨读板优先读法
    - 当前固定边界：
      - 只写 research-only backfill
      - 不改正式 held / exit 裁决
      - 不改正式订单、仓位、资金或 scheduler 主循环
  - `2026-05-31` 已完成一轮真实样本根因拆解：
    - 当前 `27` 个持仓窗口里，`held_symbol_count > 0` 的窗口并不少；
    - 但持仓票风险等级分布几乎全落在 `medium / low`，`high / critical` 持仓为 `0`；
    - 旧版 `D轨` 只把 `high/critical` 持仓记成 `exit/reduce candidate`，导致 `actionable_window_count` 被硬压成 `0`；
    - 基于本地历史只读统计，`held + medium` 的 `5日` 后验均值整体差于观察组，但内部仍有强弱差异，故 research-only 候选口径已收口为：
      - `critical -> held_exit_candidate`
      - `high -> held_reduce_candidate`
      - `medium + confidence_score >= 0.5 -> held_reduce_candidate`
      - `medium + risk_score >= 45 且 confidence_score >= 0.35 -> held_reduce_candidate`
      - 其余弱证据 `medium -> observe`
    - 当前仍保持：
      - 只影响 research-only `D轨` 候选标签
      - 不进入正式 held / exit 执行链
  - `2026-05-31` 已完成 `D轨` 解释层收口：
    - `distribution_d_track_exit_compare` 已升级到 `v2`；
    - 每个 `medium` 持仓行新增 `medium_held_research_hint`；
    - summary 新增：
      - `medium_held_reduce_hint_count`
      - `medium_held_observe_only_count`
    - 基于既有 history 的只读抽样：
      - `medium_held_total = 124`
      - `medium_reduce_hint_count = 111`
      - `medium_observe_only_count = 13`
      - `medium_reduce_hint_return_mean = -0.003828003075356263`
      - `medium_observe_only_return_mean = 0.011035833483703258`
    - 人话：现在 `D轨` 能回答“哪些 medium 风险 held 候选更值得做只读减仓提示，哪些只适合观察”。
  - `2026-05-31` 已完成一轮真实扩窗回放：
    - `D轨 backfill` 已能安全合并正式账本 `27` 窗 + `reset_archives` 厚样本；
    - 当前 latest 结果：
      - `replayed_window_count = 120`
      - `actionable_window_count = 59`
      - `improved_window_count = 42`
      - `held_reduce_candidate_count = 125`
      - `delta_future_return_5d_mean = -0.02647647444386239`
    - `Phase 5` 当前已提升为：
      - `positive_research_signal_with_long_window_support`
      - 人话：被标成 `exit/reduce` 的持仓票，后续 `5日` 表现整体更差，`D轨` 继续留在研究解释层是有证据支持的。
- 硬约束：
  - 四条轨道独立跑、独立验收；
  - 任何一条通过都不能替代另一条通过。
  - 各轨研究产物必须按 `5.3` 的独立目录隔离落盘；
  - 各轨只允许共用 `distribution_risk_fact`，不允许把其他轨的研究输出回灌成本轨输入。

### 10.4 Phase 3：B链正式化（仅 T轨）

- 状态：`部分实施`
- 工作项：
  - 在 `T轨` 研究通过后，生成 `baseline`；
  - 生成 `final`；
  - 维护 `default` 指向当前正式计划；
  - 失败时显式回退到 baseline。
- `2026-05-31` 已落地 / 已核实：
  - `zservices/preflight/distribution_t_track_plan_adjustment_service.py`
    - 已支持 `usage_boundary=research_only / formal_candidate / formal_active`
    - `formal_candidate`：仍生成 `final`，但 `default` 保持 `baseline`
    - `formal_active`：服务层具备 `default = final` 的三文件切换能力；执行端必须经过 pre-review + 人工签出护栏后才允许调用
    - `distribution_plan_adjustment` latest/history 已同步写出对应边界与三文件路径语义
    - 已同步冻结本次实际使用的 `distribution_risk_fact` 副本，避免后续 fact history 清理后人工复核失真
  - `tools/run_distribution_t_track_adjustment_once.py`
    - 已提供手动受控入口
    - 可显式运行一次 `T轨` 修订
    - 已支持显式指定某一份历史 `distribution_risk_fact` 文件，便于人工复核按固定事实文件重放
    - 已支持显式指定某次 `distribution_plan_adjustment_history` 记录，优先复用其中冻结的 fact 副本做历史重放
    - 可按需刷新 `trading_plan_brief`
    - 可按需按当前 `default` 刷新 `daily_signals`
  - `tests/unit/zservices/preflight/test_distribution_t_track_plan_adjustment_service.py`
    - 已补 `formal_candidate / formal_active` 的最小语义测试
  - `tests/unit/test_trading_plan_briefing_service.py`
    - 已验证 `formal_active` 切换后，`trading_plan_brief` 会沿既有 `default` 入口读到修订后计划
  - `tests/zservices/jobs/test_scheduler_signal_export.py`
    - 已验证 `formal_active` 切换后，`daily_signals` 会沿既有 `default` 入口导出修订后信号
  - `2026-05-31` 已补最小正式化前复核只读产物：
    - 已新增 `zservices/preflight/distribution_t_track_formal_pre_review_service.py`
    - 输出：
      - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json`
      - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_history/*.json`
    - 当前最小复核动作：
      - 读取 `Phase 5` 的 `T轨` 长窗结论
      - 只读模拟一次 `formal_candidate`
      - 只读模拟一次 `formal_active`
      - 回答“当前是否已具备进入 `formal_candidate` 的人工复核条件”
      - 当前已接入 `T轨 backfill` 刷新链，避免只剩手动孤立调用
    - 当前固定边界：
      - 只做 `pre-review`
      - 不自动切 `default`
      - 不自动放行 `formal_active`
      - 不替代人工签出
    - `2026-05-31` 已补最小正式复核承接链：
      - `zservices/preflight/trading_plan_briefing_service.py`
        - 已新增 `trading_plan_brief_last.json.distribution_t_track_formal_pre_review`
        - 只读摘录 `review_status / recommended_usage_boundary / formal_candidate_ready / formal_active_ready / manual_signoff_required / blocking_reasons`
      - `zservices/preflight/review_case_pack_service.py`
        - 已新增 `review_case_pack_last.json.governance_summary.distribution_t_track_formal_pre_review`
        - 已把 `distribution_t_track_formal_pre_review` 接入 `analysis_appendix_references`
      - 当前作用：
        - `T轨 formal pre-review` 不再只停留在研究页和交易计划页
        - 正式复盘/复核读板也能看到同一张只读 pre-review 卡
  - `2026-05-31` 已补 `TRADER_PLAN_EXPORT` 执行端 `formal_active` 护栏：
    - `formal_active` 请求必须同时满足：
      - `distribution_t_track_formal_pre_review_last.review_status = ready_for_manual_formal_candidate_review`
      - `recommended_usage_boundary = formal_candidate`
      - `formal_candidate_ready = true`
      - 请求 metadata 显式包含 `distribution_t_track_formal_active_manual_signoff_approved=true`
    - 任一条件缺失时，执行端自动降级为 `formal_candidate`
    - 降级后只生成 `final` 对照，`default` 继续保持 `baseline`
    - task metadata 会记录 `boundary_guard`，包括请求边界、实际边界、阻断原因和 pre-review 路径
    - 当前作用：
      - 防止 UI 或 task_request 单靠 `distribution_t_track_usage_boundary=formal_active` 误切正式 `default`
      - 仍不设计 `formal_active` 自动放行制度
  - 当前仍未做：
    - `formal_active` 自动放行边界的长期运行稳定性观察
    - `09:00` 自动正式触发后的异常读板与用户读法收口

### 10.5 Phase 4：UI / 历史 / 差异展示

- 状态：`已实施（首版闭环）`
- 工作项：
  - 当天主视图双计划展示；
  - 红字状态提示；
  - 差异与原因摘要；
  - 近 `1` 年历史回看。
- `2026-05-30` 已落地 / 已核实：
  - `zui/pages/trading_plan_page.py`
    - 当天主视图已展示 `baseline / final / default` 三种状态与 `generated_at`
    - `0点后` 当天未生成时已明确红字提示，不再拿前一日计划冒充今日
    - 计划详情页已接入 `distribution_plan_adjustment` latest/history 的只读差异摘要
    - 已展示修订状态、调整股票数、阻断新买数、持仓下调数、原因摘要与计划路径
    - 历史扫描当前已限制在近 `1` 年范围内
    - 当日差异区已补 `baseline / final / default` 同日对照表
    - 当日差异区已补 symbol 级 `逐条差异（只读）`
    - 历史区已新增 `同日 baseline / final / default 对照（只读）`，可专门回看同日计划怎么变化
  - `zui/pages/trading_plan_page_modules/trading_plan_page_ssot_loaders.py`
    - 已补 `distribution_plan_adjustment` 的 latest/history 只读 loader
  - 当前仍可继续补强：
    - 若后续需要更重的复盘能力，可再补 symbol 级 diff 的排序/过滤/导出
    - 若后续需要更强的历史回放体验，可再补同日 `baseline/final/default` 的并排详情展开，但不再属于当前最小闭环必需项

### 10.5A Phase 4A：交易计划页退役研究治理混杂内容

- 状态：`已实施（首批 RL 研究块已迁出）`
- 工作项：
  - 从交易计划页退役 `RL盈利对比 / 赚钱回放 / 跑赢基准 / Step C治理验收` 类展示；
  - 保留仅与“当天计划怎么执行”直接相关的最小解释；
  - 明确区分 `计划执行解释` 与 `研究专项读板`。
  - 按 `8.7 交易计划页区块迁移清单` 逐项迁出，不允许边实施边临时改口径。
- `2026-05-30` 已落地 / 已核实：
  - `zui/pages/trading_plan_page.py`
    - 已把 `S3 稳定环境影子摘要` 与 `review_memory / strategy_quality` 收口到 `复盘与影子提示（只读）`
    - 计划详情区默认已切到 `仓位原因解释`
    - 原 `evidence` 分区已改名为 `只读证据与诊断`
    - `evidence` 分区进入时会明确提示“RL 研究/治理读板已迁往 RL研究专项”
  - `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py`
    - 已从交易计划页移出 `学习/赚钱验收摘要（人话）`
    - 已从 `仓位原因解释` 移出 `RL 输入边界护栏 / Step C 局部 shadow 验收`
    - 若存在相关事实，只保留迁移提示，不再混在当天正式执行解释里

### 10.5B Phase 4B：RL研究专项页边界收口

- 状态：`已实施（首批）`
- 工作项：
  - 独立承接 RL 研究链收益/回撤/Sharpe/对比展示；
  - 页面只读取研究链产物；
  - 不展示正式生产口径；
  - 页面文案明确 `仅研究链，不代表正式生产`。
  - 按 `8.6 RL研究专项页数据清单` 固定允许/禁止来源，避免再次混读。
  - 完整迁出顺序仍以 `4B -> 4A` 为准，避免页面出现专项内容空窗期。
  - `2026-05-30` 已落地 / 已核实：
    - 已新增 `zui/services/rl_research_data_service.py`
      - 采用显式白名单，只读取：
        - `runtime_data/review/review_case_pack_last.json`
        - `runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json`
        - `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json`
        - `runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json`
      - 已显式列出 formal-only 排除来源：
        - `runtime_data/trading_plan_offline_eval_last.json`
        - `runtime_data/promotion_evidence_last.json`
        - `reports/trader_plans/YYYY-MM-DD/trading_plan_default.json`
    - 已新增 `zui/pages/rl_research_page.py`
      - 首版已承接：
        - `S3 稳定环境影子摘要`
        - `Step C next apply candidate`
        - `selection_scores_raw / effective_scores / ranked_symbols` 三个 Step C system review 摘要
        - `RL 输入边界 removed / retained` 摘要
      - 页面文案已明确：`只读研究链，不代表当天正式交易结论`
  - `2026-05-31` 已补首批 `offline compare` 只读展示：
      - 白名单新增：
        - `runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json`
      - owner：
        - `zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py`
      - 页面新增：
        - `offline compare 只读对照`
        - 展示 `same_direction_assist apply_candidate compare` 的状态、scope、允许/禁止消费者、主要 warning 与 dominant loss layers
      - 仍保持：
      - 只读研究页展示
      - 不代表正式持仓主裁决
      - 不读取 `trading_plan_offline_eval_last.json / promotion_evidence_last.json` 作为研究页主指标
    - `2026-05-31` 已补 `Phase 5` 分轨门槛读板只读展示：
      - 白名单新增：
        - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json`
      - owner：
        - `zservices/preflight/distribution_phase5_gate_review_service.py`
      - 页面新增：
        - `Phase 5 分轨门槛读板（只读）`
        - 展示 `T/S/R/D` 当前 `promotion_view / summary_line / metrics / next_actions`
        - 展示统一摘要：
          - `blocker_tracks`
          - `caution_tracks`
          - `ready_for_manual_review_tracks`
          - `decision_hint`
      - 仍保持：
        - 只读研究页展示
        - 不代表正式放行
        - 不读取 formal-only 来源做研究页主结论
    - 已在 `zui/page_factory.py` / `zui/pages/page_renders.py` 注册 `RL研究专项`
  - 后续若继续扩研究页：
    - 仍必须保持显式白名单，不得回到宽通配读法

### 10.6 Phase 5：研究链评估门槛

- 状态：`部分实施`
- 工作项：
  - `T轨` 盘前修订门槛：
    - 回放最近 `6` 个月、至少 `120` 个交易日；
    - 修订后计划在风险票上的 `5日` 后验亏损显著收敛；
    - 不允许显著恶化总计划稳定性。
  - `S轨` selector 门槛：
    - 高出货风险票被降权后，候选 `5日` 质量改善达到预设阈值；
    - 未通过则不接 selector 正式链。
  - `R轨` RL 门槛：
    - 研究组 vs 对照组独立比较；
    - Sharpe 或等价主指标提升达到预设门槛后，才允许进入下一轮候选设计；
    - 未通过则不接 RL 正式 observation。
  - `D轨` 下游门槛：
    - held / exit 风险证据命中后，风险解释或亏损收敛有统计支持；
    - 未通过则不接正式执行链。
  - `L2` 回放可用性约束：
    - `market_breadth` 作为当前主可用环境输入，回放可覆盖完整 `120` 个交易日窗口；
    - `sector_resonance` 当前历史仅从 `2026-03-02` 起；
    - 在更早回放窗口里，`sector_resonance` 缺失日必须显式标记为 `environment_data_quality=partial/insufficient`
    - 这些交易日里 `L2` 不参与 `critical` 强确认；
    - 不允许为了凑满 `L2` 样本而补假数据或静默把缺失当中性强确认
  - 总原则：
    - 证据不支持就停；
    - 一条轨通过，不代表其他轨通过；
    - `A链` 风险指标本身可以保留研究资产身份，不强推生产。
- `2026-05-31` 已落地 / 已核实：
  - 已新增 `zservices/preflight/distribution_phase5_gate_review_service.py`
  - 已生成 research-only：
    - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json`
    - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_history/*.json`
  - 当前最小研究动作：
    - 统一读取 `T/S/R/D` 四轨 latest/history 研究产物
    - `T轨` 若存在 `distribution_t_track_long_window_eval_last/history`，优先读取长窗代理评估结果
    - `T轨` 长窗评估当前已显式拆开：
      - `replayed_window_count`
      - `actionable_window_count`
      - 避免把“有动作窗口数”误读成“已完成 120 交易日回放”
    - 生成最小分轨门槛读板
    - 明确每条轨当前是：
      - 正向研究信号但样本薄
      - 可进入隔离 ablation
      - 证据不足
      - 仍需长窗 replay
    - 统一生成 research-only 汇总摘要：
      - `blocker_tracks`：当前仍被缺证据/负向/未就绪阻断的轨
      - `caution_tracks`：方向偏正但仍停留在样本薄/需 replay/仅研究结论的轨
      - `ready_for_manual_review_tracks`：已具备进入下一步人工研究复核或隔离设计条件的轨
      - `decision_hint`：当前总建议仍停留在哪一类 research-only 阶段
  - 当前固定边界：
    - 只做 research-only 评估摘要
    - 不产生正式放行
    - 不改正式资金、订单、仓位、RL 或 selector 默认行为

### 10.7 实施卡分级与入口

- 不是所有工作项都必须单独开卡。
- 当前推荐规则：
  - `总方案直做`：
    - 只改读法；
    - 只改 UI 展示；
    - 只改历史扫描；
    - 不新建 producer；
    - 不新增 SSOT；
    - 不跨多个消费者边界；
    - 不涉及研究态到正式态晋级门槛。
  - `必须单独开卡`：
    - 新增前置 producer；
    - 新增长期 SSOT；
    - 一项研究要影响多个阶段；
    - 需要明确研究指标、通过门槛、失败回退；
    - 后续可能进入正式消费者。
- 当前必须单独开卡的 5 项：
  - `P0-M4`：`docs/research/distribution_risk_snapshot_implementation_card_2026_05.md`
  - `P2-T1`：`docs/research/distribution_risk_t_track_implementation_card_2026_05.md`
  - `P2-S1`：`docs/research/distribution_risk_s_track_implementation_card_2026_05.md`
  - `P2-R1`：`docs/research/distribution_risk_r_track_implementation_card_2026_05.md`
  - `P2-D1`：`docs/research/distribution_risk_d_track_implementation_card_2026_05.md`
- 当前不必单独开卡、可直接挂总方案实施的项：
  - `P0-M1` 三文件计划语义
  - `P0-M2` 出货风险事实 SSOT 契约落文
  - `P0-M3` `generated_at` 读法纠偏
  - `P4-M1` 双计划 UI 与近 `1` 年历史展示
  - `P4-M2` 交易计划页迁出研究治理混杂内容
  - `P4-M3` `RL研究专项页` 只读展示边界收口
- 依赖顺序固定：
  - 先 `P0-M4`
  - 再 `P2-T1 / P2-S1 / P2-R1 / P2-D1`
  - 再按通过情况决定 `P3-M1 / P4-M1 / P4-M2 / P4-M3 / P5-M1`
- 新人执行时的默认读法：
  - 先看本总方案；
  - 命中“必须单独开卡”的项，再进入对应卡；
  - 小项直接按总方案实施，不再另起新卡。

## 11. 验证与测试建议

### 11.1 文档阶段当前已做

- 已核实：
  - 当前正式 daily workflow 时间；
  - 当前计划落盘根目录；
  - 当前 UI 历史读取方式；
  - 当前计划展示时间存在 SSOT 偏差；
  - 当前龙虎榜下载链存在。

### 11.2 后续代码实施最小验证

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`

### 11.3 必补测试点

- `baseline/final/default` 语义测试。
- 当日未生成时 UI 不误读旧计划测试。
- `generated_at` 读取正式 `plan_metadata` 测试。
- 龙虎榜缺失时 fail-closed 测试。
- 同日 diff 与 reason 摘要测试。

## 12. 风险与停止条件

### 12.1 主要风险

- 若 `structure_distribution_risk_score` 没有稳定逐票快照来源：
  - 需要先补只读聚合层。
- 若 `09:00` 数据偶发未到齐：
  - 必须允许 fail-closed 回退 baseline。
- 若研究链证明风险事实噪音太大：
  - 可以保留 `B链`；
  - 但不应继续推进 selector / RL 正式接线。

### 12.2 停止条件

- 若无法说明：
  - 谁生产；
  - 谁消费；
  - `default` 如何切换；
  - 失败如何回退；
  - UI 如何避免误导；
  - 就不应进入代码实施。

## 13. 当前工作项状态总表

- `P0-M1` 三文件计划语义：`部分实施`
  - `P0-M1.1` 三文件职责/覆盖/回退规则：`已实施（默认团队计划首轮落盘已稳定写出 baseline/default；后续 T轨 修订只在 final/default 上做边界切换）`
  - `P0-M1.2` `default` 单一消费入口兼容边界：`已实施（正式消费者仍只认 default；baseline/final 仅作为同日对照与回退语义）`
- `P0-M1.3` 旧目录与新目录兼容读法：`部分实施（历史页排序/标签与 legacy baseline 兼容已落地；同日对照已补 default alias fallback 与 default==final 误判保护）`
- `P0-M2` 出货风险事实 SSOT 契约：`已实施（research-only 契约层）`
  - `P0-M2.1` 固定字段名收口：`已实施`
  - `P0-M2.2` 量纲/归一化/NULL 语义收口：`已实施`
  - `P0-M2.3` `distribution_plan_adjustment` SSOT 字段收口：`已实施`
- `P0-M3` UI 时间读法纠偏：`已实施`
  - `P0-M3.1` `generated_at` 真实来源收口：`已实施`
  - `P0-M3.2` `0点后` 红字状态与禁冒充规则：`已实施（今日基础/最终/default 状态区 + 禁前一日冒充今日计划）`
- `P0-M4` `distribution_risk_daily_snapshot` producer：`部分实施（P0-M4.2 / P0-M4.3 已实施；P0-M4.1 已把 `2026-05-15` 及之后窗口收口到 fullscope 强优先，legacy fallback 只保留给早期历史补窗）`
  - `P0-M4.1` 唯一稳定来源补证：`部分实施（fullscope 优先边界已强化；legacy fallback 仅保留 `2026-05-15` 前历史窗口）`
  - `P0-M4.1A` `share` 层公共防前视窗口 helper：`已实施`
  - `P0-M4.2` `distribution_risk_daily_snapshot producer`：`已实施`
- `P0-M4.3` 四轨统一只读快照：`已实施（共享只读 loader 已落地，T/S/R/D 四轨与 Phase 5 汇总已复用）`
  - `2026-06-01` 已补充性能收口：
    - `distribution_risk_daily_snapshot_batch` 已优先复用既有 `distribution_risk_daily_snapshot_history`，只对缺失日期再回源 `structure_intent_report_history`
    - 人话：多轨连续 backfill / 同窗重复回放时，不再每次把同一批结构大 JSON 全量重抽一遍
- `P1-M1` 长期出货风险事实链：`部分实施（L0/L1/L2 最小 research-only 合成已落地；尚未做长窗校准、全市场扫描与正式接线）`
- `P2-T1` `T轨` 盘前修订研究：`部分实施（research-only final_candidate + adjustment latest/history + 最小长窗代理评估 + history backfill runner 已落地）`
- `P2-S1` `S轨` selector 研究：`部分实施（最小 research-only compare + soft downweight 对照 + 120窗 backfill 聚合 + Phase 5 soft downweight 优先读法 已落地；2026-06-01 已把 recent window 补到 120 窗，结果显示 soft downweight 长窗整体没有证实候选质量改善，当前不建议进入 formal_candidate）`
  - `2026-06-01` 已补充 backfill 提速：
    - `distribution_risk_fact` 在 backfill 逐窗阶段已跳过 `L2` 第二阶段候选证据重算，窗口结束后只补 1 次完整刷新
    - `market_index_risk_facts` 已补指数 `daily / minute_30m` 进程内只读缓存
    - `stock_daily` 已补共享只读缓存，`S轨 / D轨 / T轨长窗评估` 统一复用
    - 当前最新实测：`L2` 单次完整证据刷新约从 `40.6s` 降到 `8.0s`；`S轨 selector_compare` 最近 `60` 窗约从 `39.9s` 降到 `21.2s`；`S轨` `240` 窗整链路模拟 `write=True` 口径约从 `640.0s` 进一步降到 `254.6s`
  - `2026-06-01` 已补最近 `120` 个可回放选股日长窗：
    - `replayed_window_count = 120`
    - `downweighted_actionable_window_count = 110`
    - `downweighted_improved_window_count = 59`
    - `downweighted_improved_window_rate = 0.5364`
    - `delta_downweighted_vs_baseline_future_return_5d_mean = -0.00015835`
    - 人话：
      - 虽然被降权的窗口里，约 `53.6%` 的窗口比 baseline 好；
      - 但整体加总后，soft downweight 的 `5日` 后验收益均值反而略差于 baseline；
      - 因此当前 `Phase 5` 已把 `S轨` 读成 `negative_or_no_gain`，不支持推进 `formal_candidate`
- `P2-R1` `R轨` RL 研究：`部分实施（最小 research-only observation candidate + backfill coverage 聚合 + isolated ablation pre-review + no-write ablation 代理读板 + baseline vs candidate 同窗对比读板 + isolated training spec review + isolated runtime / writer skeleton + 手动 isolated training launcher + isolated training result readout 已落地；Phase 5 / RL研究专项页 / 人工审核中心 pending 提示已接入；当前 4 trader 已完成同窗对比，120 日窗口已齐，但旧证据仍只有每 trader 1 个 seed，baseline vs candidate 现状为 stable 更好、trend 更差、opportunistic 更差、explorer 混合）`
  - `2026-06-01` 已补 R轨 收口提速：
    - `isolated training launcher` 已允许在 `ready_for_manual_multi_trader_review` 状态下，按单个 trader 增量补缺失 seed，不再强制把 4 trader + 已有 seed 全量重跑一遍
    - `isolated training result readout` 已支持按同一 `as_of_date` 合并多个已完成 run history，并忽略尚未完成的 current run
    - 人话：
      - 现在补第二个 seed 时，可以直接补缺的那一轮；
      - 多个 trader 的增量 run 完成后，也能汇总回同一张 `R轨` 研究读板，不必等某一条长跑把旧 seed 全部重做一遍
  - `2026-06-01` 已切到更贴近目标的真实执行方式：
    - 不再继续“4 trader x 2 seed 串行全量重跑”的低效路径
    - 当前改为 `stable / trend / opportunistic / explorer` 四个 shard 各自独立补 `seed=1042`
    - 各 shard 使用独立 `isolated_output_root`，避免共用 `training_history.json` 的竞争写风险
    - 待四个 shard 全部完成后，再自动刷新聚合后的 `isolated_training_result_readout` 与 `baseline_compare_readout`
- `P2-D1` `D轨` 下游研究：`部分实施（最小 research-only held/exit compare + backfill runner + Phase 5 长窗优先读法 + medium 持仓 reduce_hint/observe_only 解释层收口 + formal pre-review 已落地；brief / review_case_pack / RL研究专项 / 人工审核中心 pending 提示已接入；已具备长窗正向 research-only 证据，但仍未进入正式执行链）`
- `P3-M1` `T轨` 盘前修订正式化：`部分实施（修订服务已支持 formal_candidate / formal_active 三文件切换语义；已有手动受控入口；brief/signals 已验证沿 default 消费；formal_pre_review 已接入 trading_plan_brief / review_case_pack / 人工审核中心 pending 提示；TRADER_PLAN_EXPORT 已补 formal_active 边界护栏；09:00 已接 scheduler-only formal_active 自动入口并在正式链发挥作用；人工 UI 侧仍保留显式签出入口，但它已不是主生产路径）`
  - `2026-05-31` 已继续落地：
    - `TRADER_PLAN_EXPORT` 已支持显式 metadata 开关触发 `T轨` 修订：
      - `distribution_t_track_adjustment_enabled=true`
      - `distribution_t_track_usage_boundary=research_only | formal_candidate | formal_active`
      - `distribution_t_track_refresh_trading_plan_brief=true|false`
      - `distribution_t_track_refresh_daily_signals=true|false`
    - 当前接线方式：
      - 仅复用现有 `trader_plan_export request -> TRADER_PLAN_EXPORT handler`
      - 不新增任务类型
      - 不改 `daily_workflow` 主循环
      - 默认关闭，只有显式 metadata 开启才执行
    - 当前行为：
      - `formal_candidate`：允许生成 `final`，但 `default` 保持 `baseline`
      - `formal_active`：只有 pre-review ready 且 metadata 带签出字段时，才允许 `default = final`
      - `formal_active`：缺 pre-review 或缺人工签出时自动降级为 `formal_candidate`
      - `formal_active`：失败或无调整时继续 fail-closed 到 `baseline`
      - 若显式要求，可在同一 handler 内 best-effort 刷新 `trading_plan_brief` 与 `daily_signals`
    - `2026-05-31` 已补 UI 请求层显式暴露：
      - `zui/pages/trading_plan_page.py` 已提供受控开关：
        - 是否随 `TRADER_PLAN_EXPORT` 一起触发 `T轨` 修订
        - `research_only / formal_candidate / formal_active` 边界选择
        - 是否联动刷新 `trading_plan_brief / daily_signals`
        - 当用户选择 `formal_candidate / formal_active` 时，同屏展示 `distribution_t_track_formal_pre_review` 只读摘要：
          - `review_status / recommended_usage_boundary / formal_candidate_ready / formal_active_ready`
          - `manual_signoff_required / preview status / blocking_reasons`
          - 方便人工正式签出前先看当前 pre-review 状态，避免只会提交字段、看不到复核结论
      - 默认仍关闭；只有用户显式开启时，页面请求才会把上述 metadata 写入 `task_request_inbox`
    - `2026-06-01` 已补 `09:00` 自动正式触发：
      - `DEFAULT_SCHEDULE_CONFIG` 已新增：
        - `distribution_t_track_pre_open_adjustment = 0 9 * * mon-fri`
      - `scheduler_core_mixin._create_scheduled_task()` 已支持：
        - 只在当日 `trading_plan_default.json` 已存在时才创建任务
        - 固定复用 `TRADER_PLAN_EXPORT`
        - 固定 `plan_generation.mode=read_only`
        - 固定 `distribution_t_track_adjustment_enabled=true`
        - 固定 `distribution_t_track_usage_boundary=formal_active`
        - 固定 `distribution_t_track_formal_active_auto_signoff_approved=true`
        - 固定不自动刷新 `trading_plan_brief / daily_signals`
      - 人话：
        - 现在 `09:00` 会自动补一轮 formal-active 的 `T轨` 修订；
        - 如果 `formal_pre_review` 还没 ready，执行端会自动退回 `formal_candidate`；
        - 但不会重跑全链，也不会在 pre-review 不 ready 时把 `default` 误切到 `final`
    - `2026-05-31` 已完成一次真实正式目录 `formal_candidate` 受控执行：
      - 入口：
        - `docker compose exec -T app sh -lc "cd /app && python tools/run_distribution_t_track_adjustment_once.py --repo-root . --runtime-root runtime_data --plan-root reports/trader_plans --as-of-date 2026-05-28 --distribution-risk-fact-path runtime_data/distribution_risk_fact_history/2026-05-27__20260530T213201Z.json --usage-boundary formal_candidate --refresh-brief"`
      - 实际结果：
        - `status = baseline_only`
        - `adjustment_status = baseline_only`
        - `distribution_risk_fact_snapshot_path = runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-28__20260531T044039Z.json`
        - `default_plan_path_after_apply = reports/trader_plans/2026-05-28/trading_plan_baseline.json`
        - `trading_plan_brief_last.json` 已同步刷新
    - 当前结论：
        - 已验证真实正式目录下，`formal_candidate` 在“无调整日”仍按预期 fail-closed 到 `baseline`
        - 不会误切 `default = final`
    - 当前尾项：
      - 是否保留人工 UI 显式签出入口，还是完全收口到 scheduler-only 自动正式化
      - 研究页与读板文案仍需继续同步成“09:00 已正式使用，但保留自动降级护栏”的统一读法
- `P4-M1` 双计划 UI 与近1年历史：`已实施（今日主视图 + 同日双计划对照 + 近1年历史对照已落地）`
- `P4-M2` 交易计划页退役 RL 研究治理混杂展示：`已实施（首批 RL 研究块已迁出；仅保留复盘与影子提示）`
- `P4-M3` RL研究专项页只读研究链口径收口：`已实施（独立页面 + 首批白名单 + 首批offline compare已落地）`
- `P5-M1` 分轨门槛评估与晋级判断：`部分实施（最小分轨门槛读板已落地；T轨/S轨/R轨/D轨 均已接入各自的长窗或厚证据优先读法；Phase 5 摘要已接入 review_case_pack / promotion_review / 人工审核中心 pending 提示，但仍不是统一的正式晋级闭环）`

## 14. 当前收口判断（供 `/goal resume` 直接续做）

- 当前真正还需要继续产生态变化的主项，只剩 `R轨`：
  - `T轨`：已按“09:00 scheduler-only formal_active 自动入口已接线”收口；后续只允许继续做读板/UI 文案统一，不再把“是否接生产”当成待决问题。
  - `S轨`：`120` 窗 soft downweight 长窗结果已经补齐，当前 authoritative 结论是 `negative_or_no_gain`；现阶段保持 `research-only`，不推进 `formal_candidate`。
  - `R轨`：继续停留 `research-only`，但还缺四 trader、第二个 seed 的聚合读板，跑完后才能回答 baseline vs candidate 是否值得继续推进。
- `D轨` 当前按“只读解释层”收口，不再作为 `fix-yj-1` 主线阻塞项；除非后续新增明确证据，否则不直接接 held / exit 执行链。
- `L2` 第二阶段候选当前也按 research-only 处理：
  - 已进入 `distribution_risk_fact` 的高置信环境确认字段；
  - 不直接进入 RL / 订单 / 仓位主链；
  - 后续跟随 `S轨` 长窗扩样一起补覆盖率、稳定性、误报率证据，不再单独起一套新流程。
- `R轨` 当前已切到最贴近目标的执行形态：
  - 四个 trader 不再走“4 trader x 2 seed 串行全量重跑”；
  - 已改成 `stable / trend / opportunistic / explorer` 四个 shard 独立补 `seed=1042`；
  - 训练入口和结果读板都已支持“先跑完 4 trader 首轮，再按 trader 增量补 seed”的模式；
  - 当前收口重点已经从“放宽入口”转成“等四个 shard 完成，再刷新聚合后的 baseline vs candidate 读板”。

## 15. 下一步建议

- 当前更推荐把 `fix-yj-1` 当成 3 条收尾动作，不再扩成新的流程包：
  - `T轨`：承认 `09:00 scheduler-only formal_active` 已是当前真实生产路径；后续只处理读法统一，不再把“是否接生产”当成待决问题。
  - `R轨`：按四 trader、至少两轮 seed、同窗 baseline vs candidate 的口径继续补证据；如果多数 trader 仍分化，就优先收缩候选特征包，而不是急着接正式 RL。
  - `S轨`：`120` 窗结果已经补完，且当前整窗聚合为负；后续优先复核口径、分桶或 trader 分组，而不是推进 formal_candidate；硬剔除高风险票路线保持冻结。
- 若继续做性能收口，当前不建议再回头优化已明显收下来的 `snapshot_batch`；更值得继续观察的是 `distribution_risk_fact` 逐窗阶段与 `S轨 selector_compare` 在更长窗上的剩余耗时。
- 不推荐把 `09:00` 自动入口再扩成“全链首次生成正式计划”，当前只保留 `T轨` 局部正式化修订。
- 若后续直接用 `/goal resume` 续做，本文件默认按下面顺序推进：
  1. 先确认四个 `R轨` shard 的第二个 seed 是否全部完成；
  2. 再刷新聚合后的 `isolated_training_result_readout` 与 `baseline_compare_readout`；
  3. 跑完后只回答 3 个问题：
     - 多 seed 后，4 个 trader 里有几个持续更好、几个持续更差、几个仍混合；
     - 若仍明显分化，是否该收缩 `R轨` 候选特征包；
     - `T轨 / S轨 / D轨` 是否还需要额外动作，还是保持当前收口结论。
