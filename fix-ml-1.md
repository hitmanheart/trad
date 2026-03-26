<!--
文件路径：fix-ml-1.md
文件名：fix-ml-1.md
文件职责：固化 ML 选股主线的输入/输出、股性特征、风格适配分、评估边界与实施顺序，避免后续把“选股、风控、仓位、评估”混成一团。
-->

# fix-ml-1

## 0）文档使用说明（防脑裂必读）

- 当前文档状态
  - 状态：`P0 代码已实施，进入正式验证`
  - 当前阶段：`Stage E：RL 接入与正式验证`
  - 当前主目标：先改善 `stable` 的大亏尾巴、收敛 `opportunistic` 的回撤，同时尽量保住 `trend / explorer` 已有收益优势。
  - 当前版本锚点（防把旧证据当新证据）
    - `LGBM design_version=stock_selection_lgbm_fix_ml_1_v1`
    - `LGBM feature_set_version=stock_selection_features_v5`
    - `LGBM label_family_version=label_v6`
    - `RL 历史兼容 observation_schema_version=d1_observation_v3`
    - `RL 正式默认 observation_schema_version=d1_observation_v4`
    - `RL 股性接入候选 observation_schema_version=d1_observation_v5`
    - 验证规则：若本轮训练/compare/adopt 结果未显式带出对应版本锚点，则不得宣称为“fix-ml-1 下午新版正式证据”。

- 文档适用边界
  - 本文档只定义：
    - ML 选股主线输入输出
    - 风格适配分定位
    - deep backtest 评估边界
    - 第一阶段实施顺序
  - 本文档不负责：
    - 直接改仓位层业务
    - 直接改 RL 主线
    - 直接宣布 LGBM 已可切主链

- 实施规则
  - 任何人后续实施，必须先看：
    - 本文档
    - `fix-lgbm-1.md`
    - `README.md` 当前固定路线
  - 若代码现状与本文档冲突：
    - 先补文档“现状事实/偏差说明”
    - 再改代码
    - 禁止边做边改口径

## 1）结论小结

- 我们想做什么（目标）
  - 把当前 `stock_selection_lgbm_ranker` 从“已经有潜力的排序模型”，推进成“更贴近真实赚钱目标、并能按 trader 风格稳定服务”的正式主链候选。
  - 第一阶段不追求复杂模型堆叠，先把“输入特征更像真实炒股要看的东西、输出不只会给一个黑箱分数、评估能分清选股和组合实现”这三件事做扎实。

- 为什么要做（贴近炒股赚钱）
  - 当前 LGBM 已经在 `trend / explorer` 上显示出赚钱潜力，但 `stable` 会亏、`opportunistic` 回撤偏大，说明现在的问题不只是“模型不够强”，更是“输入、目标、评估边界还不够贴近真实赚钱”。
  - 如果继续只追一个综合排序分，很容易把“会抓肉”和“容易吃大亏”混在一起，最终得到“账面很会选，真钱不稳”的模型。

- 做完如何判断有没有用（可执行验收）
  - 报告里除了 `综合排序分`，还能稳定看到：`上涨概率`、`下行风险分`、`风格适配分（或替代诊断）`、`q10/q90`。
  - `stable` 的大亏尾巴收窄，`opportunistic` 的回撤不再明显恶化，同时 `trend / explorer` 不丢掉当前的收益优势。
  - 周对照报告能分层回答：`选股本身会不会赚钱`、`固定组合实现后会不会赚钱`、`是不是被换手/仓位/执行细节放大了偏差`。

## 2）Step 1：需求理解

- 业务目标
  - 让 ML 选股不只是“会排前几名”，而是更接近真实业务：找到更可能上涨、下跌尾部更可控、且更适合对应 trader 风格的股票。

- 影响模块
  - 训练集构建：`zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
  - 特征构建：`share/utils/stock_selection_features_v2.py`
  - 生产选股：`strategies/stock_selector_lgbm_ranker.py`
  - 主选股入口：`strategies/stock_selector_moe.py`
  - 周对照评估：`zservices/trading/stock_selection_moe_weekly_compare_service.py`

- 输入输出
  - 输入：本地 SSOT 行情、基本面、行业/板块、融资融券、财务 PIT、市场环境、股性与风险收益结构特征。
  - 输出：综合排序分 + 风险/概率/风格诊断 + 分层评估证据。

- 与系统长期演化关系
  - 本次属于“扩展现有 LGBM 主线”，不是另起一套框架。
  - 原则：选股负责“买谁”，风险诊断负责“危险不危险”，仓位层负责“买多少”，禁止混层硬塞。

## 3）Step 2：方案对比

- 推荐方案（最省心）
  - 继续用 `LGBMRanker` 做主排序。
  - 同时补三类增强：
    - 输入特征增强
    - 输出诊断增强
    - 评估分层增强
  - 风格适配分第一阶段只作为“软诊断 + 轻度重排信号”，不做硬门禁。

- 备选方案（更强但更复杂）
  - 直接做多头模型（一个模型同时产出排序分、上涨概率、风险分、风格分），并立刻联动仓位。

- 为什么当前不推荐备选方案
  - 当前 `stable / opportunistic` 的问题还没被充分分解，如果现在直接上多头复杂模型，后面很难分清到底是特征问题、标签问题、还是多任务训练互相拖累。

## 3.1）Step 3：关键确认点（已确认，后续不得反复摇摆）

- 已确认 1
  - `LGBM` 未来是正式主链候选，但当前仍需先走 compare 证据，不得直接偷切正式默认主链

- 已确认 2
  - 股性特征不仅服务 `LGBM`
  - 也会进入 `RL`
  - 因此项目主路线必须是“正式落盘共用”，不是“双端各算一套”

- 已确认 3
  - `scheduler_iofast` 是长跑只读快照容器
  - 不允许把“训练方便”作为理由改成可写
  - 数据刷新应通过数据层与 snapshot 机制完成，不应塞进训练外壳

- 已确认 4
  - deep backtest 重要，但不能单独当成“纯选股能力”的唯一裁判
  - compare 必须分层呈现 `signal-only / deep backtest`
  - compare 若要作为正式晋升证据，必须显式绑定同批 `LGBM manifest`
  - 禁止让 `stable / trend / opportunistic / explorer` 分别去吃目录里“各自最新”的不同批次模型

- 已确认 5
  - 第一阶段不做复杂模型堆叠
  - 先把输入特征、风险诊断、分层评估、数据一致性做扎实

## 4）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `stock_selection_lgbm_ranker`
  - `stock_selection_supervised`
  - `stock_selection_features_v4`
  - `bayes_kelly`
  - `stock_selection_moe_weekly_compare`
  - `deep_backtest`
  - `trader_universe_policy`
  - `style_score`

- 关键命中摘要
  - `stock_selection_supervised` 当前只是 `Ridge + 4 基础特征`，更像 baseline（保底参考），不是长期主链。
  - `stock_selection_lgbm_ranker` 当前已支持量价、估值、市值、行业、融资融券、财务 PIT，且代码层已支持板块特征 attach。
  - `strategies/stock_selector_moe.py` 当前会按 `trader_type` 选择对应模型文件，所以不同 trader 不是完全吃同一模型。
  - 但候选池源头大体仍共用，因此“不同 trader 是否真的看到更适合自己的票”，目前更多依赖标签/模型差异，不是显式的风格适配层。
  - deep backtest 当前是“周调仓 + 等权 + T+1 open + 成本”的固定组合实现，不是完整生产链，但也不是纯 signal-only。
  - 仓位层已有 `kelly_cap_only / bayes_kelly`，说明项目已存在“选股层 + 仓位层”的合理分层组合框架。

## 5）当前结构 → 目标结构

- 当前结构
  - 选股层：
    - `stock_selection_supervised`：保底 baseline
    - `stock_selection_lgbm_ranker`：主候选
  - 数据层：
    - 已有 `trad_data/unified/raw/...` 原始 SSOT
    - 暂无 `stock_behavior` 正式派生层
  - 评估层：
    - `signal-only + deep backtest`
  - 仓位层：
    - `kelly_cap_only / bayes_kelly`

- 目标结构
  - 数据层：
    - `trad_data/unified/derived/stock_behavior/daily`
    - `trad_data/unified/derived/stock_behavior/manifest`
  - 选股层：
    - `LGBMRanker` 继续做主排序
  - 风险/解释层：
    - 输出 `上涨概率 / 下行风险分 / 风格适配分（或等价诊断）`
  - 仓位层：
    - 继续由 `kelly_cap_only / bayes_kelly` 处理
  - 评估层：
    - 分成 `纯选股层 / 固定组合层 / 完整生产层`

- 迁移动线
  - 第 0 段：先建 `stock_behavior` 正式派生层
  - 第 1 段：补 P0 特征接入 `LGBM`
  - 第 2 段：补输出诊断
  - 第 3 段：补 compare 分层
  - 第 4 段：把精选股性字段接入 `RL`
  - 第 5 段：只在证据稳定后再讨论更复杂模型组合

## 5.1）当前项目关键事实（实施前必须认清）

- 当前生产主链事实
  - `config/config.json::stock_selector.lgbm_ranker_enabled=false`
  - 这表示：
    - `LGBMRanker` 还不是默认正式主链
    - 当前任何增强都必须先经过 compare 证据，不得偷切

- 当前 baseline 事实
  - `stock_selection_supervised` 当前是 `StandardScaler + Ridge + 4 特征`
  - 它的定位应继续是：
    - baseline
    - 回退参考
    - 对照组

- 当前 LGBM 事实
  - 已有 per-trader 模型文件（`stable / trend / opportunistic / explorer`）
  - 当前主要特征版本来自 `stock_selection_features_v4`
  - 当前真实问题不再是“LGBM 跑不起来”，而是“收益/回撤/风格适配还不够稳”

- 当前风格分流事实
  - 不同 trader 当前会加载不同 trader_type 模型
  - 但候选池源头大体仍共用
  - 这意味着：
    - 当前不是“真正先分风格池，再分别选股”
    - 更像“同池里由不同模型各自排序”

- 当前评估事实
  - `signal-only`：更接近纯排序能力
  - `deep backtest`：更接近固定组合实现后的真钱能力
  - 二者不能混读，也不能只拿其中一个就下最终结论

## 5.2）工作阶段与工作项状态

- Stage A：股性正式落盘层
  - 状态：`completed`
  - 工作项 A1：定义 `stock_behavior` 日文件 schema / version / manifest
    - 状态：`completed`
  - 工作项 A2：实现按交易日全量生成与历史回填
    - 状态：`completed`
  - 工作项 A3：接入 snapshot 同步前刷新与 readiness gate（门禁，意思是训练前先验明数据已就绪）
    - 状态：`completed`
  - 工作项 A4：补生成器与覆盖率单测
    - 状态：`completed`

- Stage B：P0 输入特征接入
  - 状态：`completed`
  - 工作项 B1：补市场阶段特征到训练/推理共用特征管线
    - 状态：`completed`
  - 工作项 B2：补板块热度特征到正式训练特征列
    - 状态：`completed`
  - 工作项 B3：从正式 `stock_behavior` 层接入股性特征
    - 状态：`completed`
  - 工作项 B4：补风险收益比特征到训练/推理共用特征管线
    - 状态：`completed`

- Stage C：输出诊断增强
  - 状态：`completed`
  - 工作项 C1：明确 `score_composite` 的正式语义
    - 状态：`completed`
  - 工作项 C2：补 `上涨概率 / 下行风险分`
    - 状态：`completed`
  - 工作项 C3：补 `风格适配分（软诊断）`
    - 状态：`completed`

- Stage D：评估与报告分层
  - 状态：`completed`
  - 工作项 D1：compare 报告分开展示 `signal-only / deep backtest`
    - 状态：`completed`
  - 工作项 D2：报告补 `q10 / q90 / 风格诊断 / 风险诊断`
    - 状态：`completed`
  - 工作项 D3：明确“禁止把 deep backtest 直接当纯选股能力”
    - 状态：`completed`

- Stage E：RL 接入与正式验证
  - 状态：`in_progress`
  - 工作项 E1：把首批关键股性字段接入 `RL observation`
    - 状态：`completed`
  - 工作项 E2：Docker 内跑一轮正式训练
    - 状态：`pending`
  - 工作项 E3：Docker 内跑 6 个月 compare
    - 状态：`pending`
  - 工作项 E4：形成“是否继续推进 LGBM 主链”的结论
    - 状态：`pending`

## 6）推荐输入特征设计

- P0：必须先做（最贴近赚钱，且大多可直接从本地数据构建）
  - 市场阶段特征
    - `market_environment_code`
    - `market_risk_level_code`
    - `market_trend_direction_code`
    - `market_trend_strength`
    - `market_volatility_state_code`
    - 价值：回答“当前是顺风、震荡，还是承压期”，避免模型把熊市反弹和牛市主升浪混读。
  - 板块热度特征
    - `sector_pct_change`
    - `sector_turnover_rate`
    - `sector_count`
    - `sector_heat_level_code`
    - `sector_heat_strength`
    - `sector_heat_persistence`
    - `sector_breadth_ratio`
    - `sector_concentration_hhi`
    - 价值：回答“个股强，是自己强，还是板块整体在抬轿”。
  - 个股趋势结构特征
    - `return_5d/10d/20d/60d`
    - `atr_20d`
    - `volatility_20d`
    - `ma_spread_5_20`
    - `ma_spread_20_60`
    - `trend_persistence_10d`
    - `pullback_from_20d_high`
    - 价值：回答“它是顺趋势健康上行，还是高位脆弱加速”。
  - 量价资金特征
    - `avg_amount_60d`
    - `avg_volume_60d`
    - `turnover_rate_f`
    - `margin_balance_ratio`
    - `margin_buy_chg_5d`
    - `industry_net_amount`
    - `concept_net_amount`
    - 价值：回答“有没有真钱在推，还是只是没量空涨”。
  - 股性特征
    - `amplitude_mean_20d`（平均振幅）
    - `gap_up_freq_20d`（高开频率）
    - `limit_up_like_freq_60d`（近似涨停强势频率）
    - `long_upper_shadow_freq_20d`（长上影频率）
    - `long_lower_shadow_freq_20d`（长下影频率）
    - `turnover_spike_freq_20d`（异常换手频率）
    - `return_skew_20d`（收益偏度）
    - `crash_tail_ratio_20d`（极端下跌尾部占比）
    - 价值：回答“这票更像慢牛稳推，还是妖股脾气大；更容易给人吃肉，还是更容易坑人”。
  - 风险收益比特征
    - `upside_capture_5d`
    - `downside_capture_5d`
    - `mfe_5d`（最大有利波动）
    - `mae_5d`（最大不利波动）
    - `profit_loss_asymmetry_5d`
    - 价值：回答“抓到大肉的弹性，和吃到大亏的概率/幅度，哪个更大”。

- P1：建议尽快补（高价值，但可以放在 P0 后）
  - 筹码特征
    - `cyq_winner_rate`
    - `cyq_cost_50pct`
    - `cyq_cost_band_width`
    - `cyq_price_to_cost50`
  - 更多股性行为特征
    - 连续高波动天数
    - 连续缩量/放量天数
    - 反包率
    - 冲高回落率

- P2：后续增强
  - 龙虎榜热度
  - 更细题材热度
  - 新闻/舆情
  - 盘口微结构

## 7）股性特征定义与数据来源

- 股性特征是什么（人话）
  - 不是“公司基本面好不好”，也不是“大盘今天强不强”。
  - 而是这只股票平时怎么走：
    - 是慢慢涨还是突然冲
    - 是涨起来稳，还是高开低走
    - 是更容易连涨，还是更容易突然大跌
    - 是适合稳健拿，还是只适合短线博弈

- 我建议优先用本地可得数据构造
  - 主要来源：
    - `OHLCV`（开高低收量）
    - 基本面日快照里的 `turnover_rate_f`
    - 融资融券
    - 板块/市场环境
  - 这意味着：
    - 第一版股性特征 **不需要引入新技术栈**
    - 也 **不强依赖新增外部数据**

- 具体怎么获取
  - `amplitude_mean_20d`
    - 用 `(high-low)/close_prev` 的近 20 日均值
  - `gap_up_freq_20d`
    - 用 `open > prev_close*(1+x)` 的频率
  - `limit_up_like_freq_60d`
    - 用近 60 日日收益接近涨停阈值的频率做近似
  - `long_upper_shadow_freq_20d`
    - 用 `(high-max(open,close))/close` 超过阈值的频率
  - `turnover_spike_freq_20d`
    - 用 `turnover_rate_f` 或 `volume/volume_ma20` 超阈值频率
  - `return_skew_20d`
    - 用近 20 日收益偏度
  - `crash_tail_ratio_20d`
    - 用近 20 日跌幅低于某阈值的占比

- 是否需要引入其他技术
  - 推荐方案（最省心）
    - **不需要先引入新模型或新算法**
    - 先用现有本地数据做派生特征即可
  - 备选方案（更强但更复杂）
    - 后续可考虑对“股性”做专门校准模型，但不作为第一阶段前置条件

## 7.1）股性特征落盘策略（LGBM / RL 共用前提）

- 总结结论
  - 既然已经确认股性特征要进入 `RL`
    - **项目主路线应直接建设正式落盘特征层**
    - 禁止 `LGBM` 一套临时算、`RL` 一套临时算
  - “仅供 LGBM 临时生成”的做法
    - 只能算一次性实验思路
    - **不再作为本项目推荐实施路线**

- 为什么这样设计（贴近赚钱）
  - 你最终要验证的不是“某次训练巧合涨了没有”，而是“同一批股票事实，能否稳定服务 `LGBM`、`RL`、回测与未来续训”。
  - 如果今天 `LGBM` 临时算、明天 `RL` 临时算，最后一旦收益变化，就无法判断到底是模型更强了，还是输入偷偷换了口径。

- 推荐存储路径
  - `trad_data/unified/derived/stock_behavior/daily/<YYYYMMDD>_stock_behavior.csv`
  - `trad_data/unified/derived/stock_behavior/manifest/<YYYYMMDD>_stock_behavior_manifest.json`
  - `runtime_data/stock_behavior_last.json`（facts-only；只做最近状态读板）

- 为什么不用 `runtime_data` 当正式训练源
  - `runtime_data` 更适合运行证据/报告/状态。
  - 正式训练输入应该进入 `trad_data/unified/derived`，保持和原始 SSOT / 派生 SSOT 同一层级。

- 文件粒度（防止文件爆炸）
  - 推荐：**按交易日一个文件**
  - 不推荐：按股票一个文件
  - 也不推荐：只保留一个“无日期稳定版文件”覆盖写入
  - 原因：
    - 按股票文件会造成海量小文件，I/O 更差、快照更慢、维护更混乱。
    - 按交易日一个文件更适合：
      - LGBM 历史回放
      - RL 训练按日期取 observation
      - 数据快照整体同步
    - 只保留一个稳定版文件会直接丢失历史证据：
      - 回测无法复原当时看到的股性
      - 训练无法严格按 `as_of_date` 取历史事实
      - 快照也无法证明“长跑看到的是哪一天的数据”

- 预计文件数量
  - 如果按当前交易日历覆盖范围（约 5 年）回填：
    - 大约 `1200-1300` 个日文件
  - 这是可接受的
  - 比“每只股票一个文件”更稳，也更容易快照和校验
  - 以当前约 `5483` 只股票、8 个核心股性字段粗估：
    - 单日日文件约 `0.6MB`
    - `1200` 个交易日约 `0.7GB`
  - 这比训练模型包与多轮运行目录的体量小得多，属于可接受成本

- 每个日文件的建议字段
  - 基础字段
    - `trade_date`
    - `symbol`
    - `feature_version`
  - 股性字段
    - `amplitude_mean_20d`
    - `gap_up_freq_20d`
    - `limit_up_like_freq_60d`
    - `long_upper_shadow_freq_20d`
    - `long_lower_shadow_freq_20d`
    - `turnover_spike_freq_20d`
    - `return_skew_20d`
    - `crash_tail_ratio_20d`
  - 过程字段
    - `source_window_start`
    - `source_window_end`
    - `ready_flag`
    - `missing_reason`

- 覆盖范围（必须保证 trader 股票池都能覆盖）
  - 推荐覆盖口径：
    - **以当日 `stock_daily` 日快照中全部 symbol 为基础**
    - 再允许附带：
      - `is_in_core_universe`
      - `is_tradable_snapshot_ready`
  - 为什么不只覆盖某个 trader 当前股票池
    - 4 类 trader 候选池源头大体共用，且后续 LGBM / RL 训练会回看历史。
    - 如果只按某一层候选池落盘，未来 trader 风格或候选规则一改，就会立刻出现“历史股性缺失”。
  - 为什么不只覆盖今天最终被选中的股票
    - 这样会让训练看不到“没被选中的负样本/一般样本”，严重影响排序学习质量。

- 训练/推理/RL 的消费原则
  - `LGBM`
    - 训练：优先读取 `derived/stock_behavior/daily`
    - 推理：按 `as_of_date` 读取对应日文件
    - 若只是线上当天打分：
      - 可以先读 `runtime_data/stock_behavior_last.json` 指针，再定位到最新日文件
  - `RL`
    - observation（观察输入）侧只读同一份 `derived/stock_behavior/daily`
    - 禁止在 `TradingEnv` 内私下重算第二套股性
    - 训练回放时必须按历史 `trade_date` 读取对应历史文件，不得偷读“最新文件”

- 为什么旧日文件不是浪费磁盘
  - `LGBM` 历史训练需要旧日期股性，才能知道“当时这只股票表现出来的脾气”
  - `RL` 训练回放也需要按历史时点读历史事实，不能拿今天算出来的股性回头解释昨天
  - deep backtest / compare 若不保留旧日文件，就会把评估变成“用未来加工过的数据评过去”
  - 所以：
    - **消费者不只是读最新文件**
    - **历史文件是训练与评估证据本身**

- 更新频率与时机
  - 推荐频率：
    - 每个交易日更新一次
  - 推荐触发点：
    - `stock_price_update` 成功后
    - `trad_data snapshot` 刷新前
  - 原因：
    - 这样 `scheduler_iofast` 后续拿到的快照天然包含最新股性特征
    - 避免“原始行情是新的，股性特征还是旧的”

- 训练前就绪门禁
  - `LGBM` / `RL` 训练前都必须检查：
    - 目标 `as_of_date` 对应的 `stock_behavior` 文件存在
    - 覆盖率达到最低门槛
    - `feature_version` 与当前训练配置一致
  - 若不满足：
    - fail-closed（人话：宁可阻断训练，也不要静默用错数据）

- 当前可生成性核验（2026-03-25 在 `scheduler_iofast` 的只读验证）
  - 用最近 `70` 个交易日日线数据，对最新交易日 `2026-03-23` 做了原型计算
  - 结果：
    - 覆盖股票数：`5483`
    - 8 个核心股性字段的非空率约 `99.87% ~ 99.96%`
    - 纯计算耗时约 `2.986s`
  - 业务含义：
    - 这些字段不是“纸上设计”
    - 用当前本地行情数据，已经可以真实批量生成

## 7.2）股性特征进入 RL 的建议

- 是否建议进入 RL
  - 结论：**建议进入**
  - 直接收益：
    - 能帮助 RL 更早识别“这票是稳步推升、情绪博弈、还是高风险脆弱结构”
    - 更贴近“少大亏、抓大肉”的真实交易目标

- 但不建议一次性全量接入
  - 原因：
    - RL 现有 observation 已包含技术面、板块、筹码、市场环境、组合状态
    - 一口气加入全部股性特征，容易维度膨胀、训练变慢，也难以知道哪些特征真有效

- 推荐第一批进入 RL 的关键股性特征
  - `amplitude_mean_20d`
  - `turnover_spike_freq_20d`
  - `return_skew_20d`
  - `crash_tail_ratio_20d`
  - `gap_up_freq_20d`

- 为什么先选这 5 个
  - `amplitude_mean_20d`
    - 告诉 RL 这票日常波动有多大
  - `turnover_spike_freq_20d`
    - 告诉 RL 这票是不是常被情绪资金推动
  - `return_skew_20d`
    - 告诉 RL 这票更像“偶尔爆赚”还是“整体平”
  - `crash_tail_ratio_20d`
    - 直接服务“尽量避免大亏”
  - `gap_up_freq_20d`
    - 帮助 RL 识别事件驱动/情绪跳空型票

- RL 接入阶段建议
  - `Stage A`
    - 先建立 `stock_behavior` 正式落盘层
  - `Stage B`
    - 让股性特征进入 `LGBM`
  - `Stage C`
    - 把第一批关键股性特征接入 `RL observation`
  - `Stage D`
    - 再评估是否继续扩大股性特征集

## 8）推荐输出设计

- 主输出
  - `综合排序分`
  - 作用：最终排前后顺序，仍由 `LGBMRanker` 主负责

- 辅助输出
  - `上涨概率`
    - 人话：未来一段时间赚钱的概率
  - `下行风险分`
    - 人话：更容易出现大亏、回撤放大、还是总体更稳
  - `风格适配分`
    - 人话：这票更像适合 `stable / trend / opportunistic / explorer` 哪种 trader

- 第一阶段落地方式
  - 不要求一个模型同时强制产出 4 个值
  - 允许：
    - 排序分 = 主模型
    - 风险分/风格分 = 轻量诊断或后验映射

## 9）风格适配分的业务定位

- 当前是否已经给不同 trader 看不同股票池
  - **部分是，但还不够彻底**
  - 当前不同 trader：
    - 会加载各自 trader_type 的模型
    - 训练窗口和标签族也可能不同
  - 但候选池源头大体仍共用，所以不是“先有清晰风格池，再给各 trader 看”，更多是“同池不同模型排序”。

- 风格适配分真的需要吗
  - 推荐结论：**需要，但第一阶段不要把它做成硬门禁**
  - 原因：
    - 现在不同 trader 的差异主要靠模型自己学，缺少一个清晰的“这票更像谁”的显式证据
    - 这会导致后面很难解释：为什么 `stable` 会买到太躁动的票，或者 `explorer` 又被压回人类旧套路

- 它当前最适合怎么用
  - 第一阶段：
    - **诊断项**
    - **同一 trader 内的轻度重排项**
  - 第二阶段：
    - 可以作为 `per-trader rerank bonus/penalty`
  - 不推荐第一阶段：
    - 先拿它做“跨 trader 硬切池”

- 人话解释
  - 不是先把股票硬分成 4 桶，再一人一桶
  - 而是先让系统知道：
    - 这票更稳健
    - 这票更趋势
    - 这票更机会
    - 这票更探索
  - 然后在给对应 trader 排名时，作为辅助信息去加分或减分

## 10）评估边界：深回测该怎么看

- 当前 deep backtest 合理在哪里
  - 它不是只看纸面命中率
  - 会考虑：
    - 周调仓
    - 等权组合
    - T+1 open
    - 手续费/滑点
    - 一周数据完整性
  - 所以它更接近真钱赚钱能力

- 当前 deep backtest 不够“纯”的地方
  - 它测到的是：
    - `选股能力 + 固定组合实现`
  - 不是纯粹的“模型排序能力”

- 正确用法
  - `Layer 1`
    - 看 signal-only：`avg_forward_return / hit_rate / q10 / q90`
  - `Layer 2`
    - 看 deep backtest：固定组合实现后，真钱收益/回撤是否可接受
  - `Layer 3`
    - 再看完整生产链

- 业务结论
  - deep backtest 应作为重要门禁
  - 但不能单独当成“模型好坏唯一裁判”

## 11）Step 5：契约优先

- 关键字段
  - `feature_set_version`
  - `label_version`
  - `score_composite`
  - `score_up_prob`
  - `score_downside_risk`
  - `score_style_fit`
  - `style_fit_breakdown`
  - `compare_scope_by_trader`

- 调用对齐
  - 选股层只负责产生排序与诊断
  - 仓位层继续由 `position_sizing` 负责
  - compare 层负责把 `signal-only / deep-backtest` 分层展示

## 12）Step 6：集成设计

- 第一批建议修改文件
  - `zservices/data/...`
    - 新增或扩展 `stock_behavior` 数据层生成与就绪检查
  - `share/utils/stock_selection_features_v2.py`
    - 从正式 `stock_behavior` 层读取股性，并增加 P0 风险收益比/市场阶段特征
  - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - 把新特征接入训练集，并强制按 `as_of_date` 读股性日文件
  - `strategies/stock_selector_lgbm_ranker.py`
    - 让生产推理与训练特征保持一致，禁止推理端另算股性
  - `zservices/trading/stock_selection_moe_weekly_compare_service.py`
    - 在报告里分层展示新输出与新证据
  - `strategies/ai_traders/trader_stable_observation.py` 及 RL 相关入口
    - 第二阶段接入首批关键股性字段

- 暂不建议修改
  - `trading_plan_generation_service_position_sizing.py`
    - 当前仓位层分工是对的，不要因为选股增强就把仓位逻辑掺回去

## 12.1）测试同步修订与清理策略

- 必须同步修订的测试
  - `tests/unit/zservices/data/...`
    - 原职责：验证数据层派生/快照门禁
    - 修改原因：新增 `stock_behavior` 正式层后，必须验证生成、覆盖率、版本与 snapshot 前刷新不漂移
  - `tests/unit/share/utils/test_stock_selection_features_v2.py`
    - 原职责：验证特征管线
    - 修改原因：P0 新特征接入后，必须验证训练/推理只消费正式股性层，不脑裂
  - `tests/strategies/test_stock_selector_lgbm_ranker.py`
    - 原职责：验证 LGBM 推理入口
    - 修改原因：新增特征和诊断输出后，要验证推理仍能读模型并稳定排序
  - `tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v3.py`
    - 原职责：验证 LGBM SSOT 数据集构建
    - 修改原因：训练特征列变化后，必须验证训练集和生产推理一致
  - `tests/unit/zservices/trading/test_stock_selection_moe_weekly_compare_service.py`
    - 原职责：验证 compare 服务
    - 修改原因：新增分层报告字段后，需要验证 `signal-only / deep-backtest / 风险诊断` 不回归
  - `tests/unit/zservices/trading/test_stock_selection_weekly_compare_recommend.py`
    - 原职责：验证 compare 推荐逻辑
    - 修改原因：避免新增字段后推荐逻辑静默漂移
  - `tests/unit/zservices/training/test_feature_coverage_gate.py`
    - 原职责：验证特征覆盖门禁
    - 修改原因：新增特征后要防止“代码写了但训练没吃进去”

- 可以评估是否删除/重写的测试
  - 仅当出现以下情况才允许删除：
    - 测试只验证旧字段、且新字段已由更高价值的新测试覆盖
    - 旧测试会误导业务语义（例如把旧 `4 特征` 当成固定真理）
  - 删除前提：
    - 必须先说明“旧测试会造成什么误导”
    - 必须给出替代测试
    - 必须在 Docker 内按正式命令验证新测试通过

- 实施过程中的废弃代码/脚本清理原则
  - 第一阶段默认：
    - **不主动删核心脚本**
    - **优先复用并扩展现有实现**
  - 只有出现以下情况才建议删除：
    - 某特征脚本被完全替代且已无调用方
    - 某 compare 辅助脚本只服务旧字段、且会误导后续开发
  - 删除动作必须满足：
    - 先完成替代实现
    - 先修测试
    - 再删旧代码

## 12.2）高价值 / 高必要优化项

- 必须优先做（高必要）
  - `市场阶段特征` 正式进训练列
    - 原因：当前模型仍可能把顺风和逆风行情混读，容易造成收益/回撤失真
  - `股性特征` 进入 P0
    - 原因：这是改善 `stable` 与 `opportunistic` 最直接的低风险抓手
  - `风险收益比特征` 进入 P0
    - 原因：有助于减少“收益看起来高，但大亏尾巴更重”的误判
  - `compare 分层展示`
    - 原因：不分层就无法知道问题出在选股、组合实现，还是执行成本

- 建议尽快做（高价值）
  - `板块热度特征` 真正进入正式训练列并留痕到 manifest
  - `风格适配分` 先做软诊断，再评估是否用于轻度重排
  - `q10 / q90 / skew` 在报告里稳定展示

- 暂缓做（避免过度设计）
  - 一上来做多头复杂模型
  - 一上来做跨 trader 硬切池
  - 一上来把仓位逻辑重新塞回选股模型

## 13）Step 7：验证与提交

- 单元测试
  - 新增股性特征计算测试
  - 新增训练/推理特征对齐测试
  - 新增 compare 报告字段测试

- 关键路径测试
  - Docker 内训练一轮 `LGBM`
  - Docker 内跑 6 个月 compare
  - 核查 `stable / trend / opportunistic / explorer` 四类 trader 的 `q10 / q90 / deep backtest`

- 停止条件
  - `stock_behavior` 正式层可生成、可回填、可被 snapshot 稳定带入
  - P0 特征接入成功
  - compare 报告能明确分层
  - `stable` 大亏尾巴有改善，且不显著伤害 `trend / explorer` 的现有收益优势

## 14）当前审核结论

- 方案是否符合当前项目现状
  - 结论：`基本符合，但必须按本文档新增的“阶段状态/测试同步/现状事实”执行`

- 是否存在脑裂风险
  - 主要风险点：
    - 只改训练特征，不改推理特征
    - 只看 deep backtest，不看 signal-only
    - 把风格适配分做成硬切池，违背当前业务语义
  - 当前防范措施：
    - 训练/推理共用特征入口
    - compare 分层展示
    - 风格适配分第一阶段只做软诊断

- 审核后的执行建议
  - 先按 Stage A → B → C → D → E 顺序实施
  - 每完成一个阶段，就在本文档里回写状态
  - 未完成测试同步前，不得宣称阶段完成
