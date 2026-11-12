# Stock Selection Training Governance

## 0. 结论小结

- 本文档定义选股训练与评估链里仍然需要长期保留的关键训练口径。
- 重点不是重放历史实验，而是固定今天仍要遵守的几条规则：
  - 训练只读本地 SSOT
  - 标签与切分必须显式留痕
  - 时间切分必须防 lookahead

## 1. 数据与标签边界

- research-only OOS 在进入长计算前，沿现有 research job lease 原子写入绑定事实和 canonical evidence 路径；watchdog 超时或进程中断时，终态 job receipt 至少保留该绑定，区分证据未完成与候选完成但未胜出。该写入复用现有 job metadata 生命周期，不新增 receipt、producer 或晋级资格。

- 数据源：本地 SSOT
- 预序 OOS / 隔离训练容器只读使用 SSOT 与已落盘的派生事实。`stock_behavior` 等派生事实缺失时必须以结构化 `data_not_ready` 失败，不得在 OOS 训练进程中补写 `unified`；补数只由正式可写的数据准备任务负责。这样同窗候选与 incumbent 只读取同一份冻结输入，也避免研究容器因只读挂载在长跑开始后才异常退出。
- 正式 `scheduler` 与只读长跑容器可使用同一位置的可重建 shared dataset cache；缓存键仍须完整包含特征列、标签、时间切分、历史股票池与成本语义，四折之间不得以运行名或模糊命中绕过校验。缓存只减少重复 I/O 与特征构建，不能作为 manifest、OOS 证据或晋级依据。
- 预序 OOS 长跑必须沿同一 `evidence_id` 保存 run-local checkpoint，至少绑定候选/对照配方、交易日范围、lookahead、MarketEnv 输入身份和冻结输入摘要，并按 seed/fold 原子记录完成状态与结果摘要。恢复时先验证全部身份和产物完整性；身份漂移、缺失、损坏或仅有 partial 输出时，只能从未完成阶段重做。checkpoint、partial cache 和中间结果均不是 OOS 证据，只有完整四折结果写入 `prequential_oos_evidence.json` 后才可进入既有 validator；失败或超时不得清空 incumbent，也不得把 partial 状态标为通过。
- `target_encoding` 是不可省略的 recipe/cache 身份。正式默认 `per_group_quantile_0_4` 保持历史行为；`per_group_equal_frequency_0_4_v1` 只允许 research-only recipe-delta paired OOS。两侧可共享未编码 label facts，但必须各自重建 `parts_y`；旧 manifest 缺字段仅按正式默认回读，未知 ID 或身份不一致一律拒绝。该研究能力不授权部署、auto-adopt、registry、serving 或正式 latest/history 写入。
- 标签主口径：
  - 开盘到开盘的 forward return 语义
  - `stock_selection_history_live_scores` 与冻结 selector TopK 后验必须使用 `stock_daily` 原始 OHLC 乘测量日同日有效 `adj_factor` 的连续价格基准；`candidate_history` 的 `_policy_score` 只属于 CandidateGeneration，禁止当成正式 LGBM selector 分数。因子日快照或标的因子缺失时必须排除对应样本，禁止以前值或未复权 OHLC 兜底。正式 history 只保留 TopK，因此不得输出 Rank IC/IR、分位 spread、特征组 IC 或候选池超额；存在任一因子缺口、混合 selector lineage，或任一纳入席位尚无成熟有限后验的快照可以保留为诊断，但 `derived_readout_eligible=false`，不得进入派生读板。该规则只修正质量证据，不改变一手可买性仍使用原始开盘价的执行语义。
  - 旧 `stock_selection_quality_service_v1`、混合 selector lineage，以及任何未显式留痕同日复权语义的质量快照均属于未认证历史证据，不得进入 weekly/regime 聚合，也不得用于当前 selector 质量准入或 RL 归因。正式 LGBM 数据集仍须单独完成训练与 serving 双视图修复、缓存语义升级与四折 OOS 验证；完成前不得启动新的正式 selector 训练或把旧 training replay 质量读板解释为可信收益证据。
- LGBM 双视图迁移只允许通过显式 candidate feature-set 执行，现役 `stock_selection_features_v11_1_energy_profile_trader_specific` 继续保持 raw 价格语义和可回滚性。candidate 的收益、波动、MA、MFE/MAE、structure intent、stock behavior 收益类字段、训练标签与未来收益/回撤统一使用 `raw OHLC * exact same-day adj_factor`；`volume`、reported `amount`、历史股票池流动性/价格门槛、一手可买性、成本、订单、成交和持仓估值继续使用 raw 视图。ATR 先在连续价格上计算，再除测量日因子恢复为当日元/股尺度。candidate 不得原地改写 `stock_behavior_features_v2`，避免既有 RL 模型静默接收新分布；selector 只能在自身既有训练/serving 构建边界内从同一连续价格视图派生所需行为与结构字段。
  - candidate 的 `price_adjustment_semantics`、label family/version、因子与日线输入身份、覆盖起止日和缺口计数必须进入 dataset stats、shared cache key、model bundle 顶层、manifest、OOS recipe/receipt 和逐席 registry lineage。输入身份至少包含实际读取日期范围、文件数与确定性 metadata digest；shared cache 的价格语义与输入身份不可被 exact-split slicing 或 feature projection 忽略，raw 与 adjusted cache 永不互用，因子文件变化后旧 cache 必须失配。candidate 任一必需交易日缺少整日因子快照、单票同日因子、正因子或日期唯一性时必须 `data_not_ready`，训练和 serving 都必须整批 fail-closed，不得删票后继续、不得前填、后填或 raw fallback。serving 必须按每只候选实际 61 条有效 OHLC 日期读取因子，不得用最近 61 个市场交易日代替个股历史。
- 该迁移只改变 selector 的价格测量语义，不新增训练入口、数据 schema、正式消费者或第二套 stock-behavior 主链。必须先通过训练/serving 逐字段一致性、除权日反例、raw amount/volume 保持、现役 v11.1 回归和 cache 隔离测试，再运行同源四折 recipe-delta paired OOS。周度 scheduler 在现役席位尚未全部绑定 adjusted-price 身份时，必须先用现有 OOS producer 生成该 recipe-delta receipt；不得先以 raw 默认配方运行周训并因缺 candidate receipt 跳过。OOS 未通过或数据不完整时只记录无晋级结果并保留 incumbent；通过后 OOS candidate 配方必须原样进入最终部署。只有通过且部署成功的席位可定向 adopt，其他席位保留 raw incumbent；任何 candidate model 缺少完整价格身份时 serving/adopt 均 fail-closed。
  - 允许 trader 分 horizon
  - manifest 中必须显式记录 `label_version`；多周期标签还必须记录最长后验 horizon 与实际 `label_lookahead_trading_days`。信号日只能在入场延迟加全部被消费 horizon 中最长者成熟后进入数据集；不得用 trader 名义持有期代替多周期标签成熟期。
  - 预序 OOS builder 与自动晋级消费者必须分别从正式 trader 训练 horizon、有效 label family 及 T+1 入场延迟独立重算 expected lookahead；调用参数、回执映射、分组节点和逐折 embargo 任一不一致都必须 fail-closed。禁止只检查回执内部字段彼此自洽，否则 `h5` 被误写为 5 日 lookahead 时仍可能绕过实际 6 日成熟期。
  - 自动晋级的收益评价时域由 trader 业务契约固定，候选与 incumbent 必须读取同一时域，不得分别跟随候选标签变化。当前 stable/trend/opportunistic/explorer 分别为 12d/10d/5d/20d；explorer 的 60d 收益/风险项仍要求 61 个交易日后才成熟，但名义 fallback h5 不得作为晋级主指标。
  - 已注册多周期标签族只允许消费自身明确声明的收益、回撤、终点亏损和硬风险 horizon；聚合器不得向该标签族暗中补入通用更长 horizon。research-only 的短时域候选必须完整退出更长 horizon 的全部组成项，且由最长实际消费 horizon 决定成熟期。

## 2. K7 时间切分规则

- 正式周训以最新完整交易日为数据截至日；无需等待当日盘后数据。每个 trader 使用按其自身标签成熟日对齐的最近 6 个月滚动学习窗，标签未成熟的信号日不得进入训练、验证或评估。不得因 explorer 等长标签席位而把 stable、trend、opportunistic 的成熟截止日一并提前。
- 参数配方固定时，部署模型用当前完整 6 个月成熟数据重新拟合；内部诊断切分只用于训练质量读板，不能作为自动晋级证据，且其分区样本不得长期被排除在部署拟合之外。manifest 必须记录 `deployment_refit`，区分诊断模型与最终落盘模型。
- 自动晋级证据采用最近 4 个历史周的滚动预序 OOS：每折仅可使用该考试周开始前已成熟的数据训练，并只用随后一周已成熟标签考试。固定配方周训比较的是明确的训练时效策略：候选按该折最新成熟训练截止日重训，对照按该折前一周的训练截止日持有；双方使用同一考试周、验证周、标签成熟截止日、股票池、特征、标签和成本口径。配方研究时才比较不同配方，四折合计约 20 个交易日。自动晋级既要求四折平均收益和相对候选池超额不弱于对照，也要求最新一折两项均不弱于对照；回执必须记录逐折胜负数与最新一折差值，避免旧折平均掩盖近期刷新退化。
- 预序 OOS 评估模型的时间衰减与 MarketEnv 相似度权重只能以该模型自身 `train` 分区的最新日期和市场状态为锚；`val/test` 仅用于诊断和考试，改变其日期或 MarketEnv 状态不得改变 `train` 权重。最终部署 refit 必须在合并全部成熟 `train/val/test` 后重新计算一次权重，并以合并集最新成熟日和状态为锚，禁止拼接评估阶段分别生成的权重。回执、model row 和 pickle 必须留痕权重锚点策略与实际日期。历史 `stock_selector_prequential_oos_v4_trader_horizon_topk20` 及更早回执使用了考试分区锚点，只可作污染定位线索，不得复用、晋级或作为周更优劣证据；当前回执必须使用 v5 train-only 权重锚点契约。
- 自动晋级回执中的近期 `stock_selection_history` 覆盖汇总只用于数据新鲜度诊断，不参与晋级计算；回执不得再把该诊断窗口写成 `recent_8w_primary`，也不得声明不存在的 12 个月晋级对照。晋级窗口只认上述四折预序 OOS。
- 预序 OOS 的 raw LGBM 主门固定评价历史 `all_tradable_v1` 可交易全集中每日模型 Top20 的同窗费后后验，并按标签主收益时域取值；Top20 与正式 `max_selections_by_trader=20` 配额一致，但不包含 CandidateGeneration、style-fit、Team Gate、RL 或交易执行，因此只能证明 LGBM 排序层能力。每日 Top20% 相对横截面均值仅保留为排序广度诊断，不得参与自动晋级。自动晋级消费者必须独立核验回执内四席 `promotion_horizon_days_by_trader` 与正式契约完全一致；缺少 Top20 节点、主收益时域、任一席位映射，或仍按 explorer h5 旧口径生成的 OOS 回执必须 fail-closed，不能按 Top20% 或错误时域复用。CandidateGeneration 到最终 Top20 的集成效果继续使用冻结快照独立诊断，不得倒灌为 raw LGBM 日常晋级门。
- 旧“四席共用最长 lookahead”OOS 回执只保留为历史读板，不得复用为按席位成熟期训练的部署或自动晋级证据。
- 预序 OOS 通过后，最终部署使用每个通过 trader 截至其最新成熟标签日的连续精确 `train / val / test` 日期范围：最后两个 5 日段只用于部署前诊断，随后把三段全部 refit 为最终模型。该切分不重复月度 embargo，避免长标签 horizon 把静态月度验证/测试样本清空；它不是第二次晋级考试，晋级证据仍只认既有四折预序 OOS。manifest 必须标记 `deployment_split_role=post_oos_latest_mature_refit`、`evaluation_model_source=pre_refit_deployment_diagnostic_not_promotion_evidence`，并按 trader 留存 `label_lookahead_trading_days` 与精确日期范围。
- 正式训练配方固定为 `6m/1m/1m + 42d + 80d warmup`。已采用的旧 `18m/84d` incumbent 可以保留为历史读板和已完成 OOS 的对照对象，但禁止为它再次构建标签、特征事实或预序控制组。
- `stock_selection_quality_last.json` 是四席共用的质量 SSOT，只能由同时覆盖 `stable / trend / opportunistic / explorer` 的完整快照更新。partial promotion 或定向训练仍必须写带 `training_job_id` 的 history，并由对应 manifest 引用，禁止覆盖 shared latest 后让未参与训练的 trader 显示为 `missing_trader`。
- selector registry 允许逐席定向晋级并形成混合 lineage。`feature_set_version_by_trader / price_adjustment_semantics_by_trader / price_input_identity_by_trader` 必须逐席继承或更新；四席不一致时顶层 feature/price 语义只能写 `mixed_by_trader`，不得把保留旧模型的席位伪装成新 candidate。正式快照内每席同样读取逐席值。质量快照、成熟标签日和冻结 fair25d 后验消费者必须优先读取 `manifest_path_by_trader` 对应席位的标签族与最长成熟 horizon；顶层 `manifest_path` 只代表聚合 current 的最近更新 manifest，不能据此把其他席位误判为缺少成熟样本。
- adjusted candidate 的每个成功 model row 必须携带逐席 `price_input_identity`，且必须与对应 pickle bundle 的 identity 完全相等；只有“存在 identity”而不相等仍属于数据血缘脑裂，serving/adopt 必须 fail-closed。正式 manifest 同时记录 `recipe_identity`；自动晋级必须核对它与 paired OOS receipt 的 `candidate_recipe` 相等，禁止用一份配方做 OOS、另一份配方生成最终 artifact。
- `feature_warmup_trading_days` 是训练事实窗口的一部分，必须进入 shared dataset cache identity；cache 只能复用同一 warmup、价格语义、实际输入文件 metadata digest 和日期范围的事实，不能因 exact-split slicing 或 retry 名称变化绕过该检查。训练端以原始 `amount` 优先计算成交额特征，adjusted 价格只改变连续价格测量，不改变成交执行尺度。
- 候选与 incumbent 的自动对照必须使用同一考试周、验证周和标签成熟截止日。固定配方的 `weekly_refresh_vs_prior_week_hold_v1` 只允许候选训练区间相对对照前移一周，且在回执中逐折记录双方精确训练区间；不得借此改变股票池、特征、标签、成本或考试语义。真实 current artifact 不能倒放到其训练日期之前充当对照，否则会产生未来数据泄漏；固定配方对照表达的是“前一周冻结模型继续持有”的无泄漏策略。若 incumbent 仍是旧 18m 版本，周训只能引用已完成且通过校验的 6m 同窗 OOS 回执；回执缺失时明确阻断，不得回退重跑 18m 控制组。通过后才可训练截至最新成熟标签日的最终部署模型；最终模型的未来表现继续作为后续周度折叠证据，不能伪称为其自身已完成 OOS。
- 周度 cron 自动执行数据补缺、同窗四折 OOS、最终部署训练与晋级。现役席位仍为 raw 价格语义时，周训必须先执行 adjusted-price `recipe_delta_paired_v1` OOS；席位已完成迁移后才使用固定配方 `weekly_refresh_vs_prior_week_hold_v1`。训练成功不等于晋级：仅真实 `passed / partial_passed` OOS 明确通过且部署成功的席位可更新。数据时效刷新、训练成功或证据不足均不得单独晋级；OOS 失败或数据不足应保留 incumbent 并记录完成但未晋级，不能以缺少外部 receipt 为由让标准 cron 永久跳过 producer。其他数据、模型或契约错误仍保持 `failed`。
- 训练配方声明启用 MarketEnv 权重时，`market_state_weight_profile` 必须是运行时已实现的 profile（当前仅支持 `market_state_soft_v1`）；未知 profile 必须在构造训练数据集前拒绝，不能静默按 1.0 权重处理。数据准备随后读取已落盘的完整 MarketEnv 日级事实，不得因请求窗口尾部包含尚未进入成熟训练样本的日期而清空整张历史事实；再按实际进入训练、验证、检验的交易日逐组校验并留痕有效组数。任一实际训练组落入 `missing_state`，本轮训练必须以数据接线失败结束，不得把“名义启用、部分或全部未生效”的模型或 OOS 结果作为晋级证据。该规则只约束已显式启用的可选权重，不改变时间衰减独立生效的语义。
- 使用 MarketEnv 正式特征的 selector artifact 必须记录训练时消费的 `market_env_model_version_id`，registry 必须按 trader 固定该绑定。正式推理、历史 replay 和同窗评估只能读取该版本对应的 daily facts；MarketEnv 后续周训只更新 active 指针和新模型事实，不得让既有 selector 改读新版本后重写历史候选排序。每日 facts 任务必须同时对 registry 当前绑定版本去重增量补齐，旧绑定版本只写按版本命名的 CSV，不得改写 active pointer；否则 selector 虽未换模，正式特征供应也会在 active MarketEnv 更新后静默过期。定向晋级只替换目标 trader 的绑定，其他 trader 继承原绑定；新 artifact 使用 MarketEnv 特征但缺少绑定时必须拒绝晋级。已有缺绑定模型只允许在一次性迁移前按 active 兼容读取，迁移完成后不得继续生成新的未绑定正式模型。
- 预序 OOS 的四折考试先按最早折的训练截止日选择一个共同的 PIT MarketEnv 版本；该版本的拟合结束日必须不晚于全部折的训练截止日。正式或晋级用途只能使用正式 registry 版本。若正式按版本命名的 daily facts 未覆盖全部训练、验证和考试日期，沿现有 `build_market_env_daily_facts_frame_for_model_version` 在本次 run 内生成不可写入正式目录的 `000001.SH` facts，并以版本、日期范围和内容摘要绑定到现有 OOS receipt。只有明确标记为 `research_only_oos`、同时冻结 PIT cutoff、shadow manifest/model SHA-256、训练输入摘要、feature profile、facts 日期范围及 content digest 的隔离研究任务，才可用 run-scoped shadow MarketEnv 模型生成共同 facts；该来源只允许输出诊断结果，不能写正式 registry/latest、不能产生正式晋级资格，auto-promotion 必须拒绝。缺模型、缺身份/摘要、缺覆盖或输入变化时，在任何候选/对照训练前 fail-closed；不得用 active 版本、邻日 facts 或另一版本文件回退。共同版本是为保持现有单一 OOS receipt 和可比缓存而采用的冻结输入，不代表该版本可以写入正式 registry 或替代逐席 selector 绑定。
- `fixed_recipe_retrain` 与“配方未变即可替换”路径已退役。AI 只在需要改变特征、标签、股票池或训练参数时介入研究调优，不承担日常周训启动、OOS 计算或自动晋级职责。
- 静态 Train / Val / Test 长窗仅保留为人工研究或回归诊断入口，不作为默认周训晋级口径。

## 3. Purged / Embargo 原则

- 近似 embargo 可以按：
  - `entry_delay_days + horizon_days`
- 更严格场景下：
  - 训练/验证/Test 间应保持 purged split / embargo 思想
  - 避免未来窗口信息泄露到前序训练样本

## 4. 候选池与 universe 规则

- 生产选股调度只能通过：
  - `StockPoolManager -> UnifiedSymbolService -> StockSelectionService`
- 不得在调度器里手写 symbol 列表
  - 训练侧若要覆盖 universe：
  - 必须通过上游配置或 contract 显式传入
  - 必须按历史日期重建正式股票池过滤，不得用当前股票池过滤历史数据，不得用模型自身最终小候选池回灌训练。
  - 历史 ST/名称状态唯一来源为版本化 `STOCK_NAMECHANGE` 全历史快照；下载必须分页完整，训练侧缺少覆盖时只允许报数据未就绪，不得回退当前 `stock_basic` 名称。
  - 股票池阈值口径修正与模型特征升级必须严格拆开：前者仅决定训练横截面成员，不得改变 current 模型的 feature columns、feature set、模型文件或 registry；后者只能作为独立候选 feature set，经预序 OOS 对照后单独晋级。
   - 自动晋级遇到 `universe_policy` 变化时，必须验证为仅股票池口径变化：候选与 incumbent 的 feature set 和逐 trader feature columns 必须一致，且预序 OOS 证据显式标为 `universe_policy_only`。任一项不满足时必须拒绝晋级并保留 current。
  - `historical_stock_pool_v1` 是单一历史成员重建政策：仅按历史 `namechange`（按 `ann_date` 截断，不得使用尚未公告的记录）、同日 `share_capital`、原始日线 `amount` 的 60 日均值和价格判定成员；原始 `amount` 不得回写或替换模型特征 `avg_amount_60d`。它可用于训练 universe 候选，也可在本地 stock_basic 历史快照缺失时，限隔离 `research current-incumbents fair25d` 重建 Layer-1 成员；两者都必须留存 policy/source/provenance，且任一输入不足即数据未就绪。当前模型继续使用其既有 `universe_policy_id`，只有该候选池自身通过同窗预序 OOS 后，才允许作为后续训练配方的一部分；研究 replay 使用不构成 selector 训练配方或正式生产行为变化。
  - `namechange` 覆盖缺失的 symbol 必须显式剔除并留痕；禁止用当前 `stock_basic` 名称、默认“非 ST”或静默放行补数。`historical_stock_pool_v1` 所需任一训练日 `share_capital` 快照缺失时，候选训练必须标记数据未就绪，禁止跳过市值阈值后继续构建。

## 5. 评估与留痕

- 默认晋级必须包含候选与 incumbent 的同窗滚动预序 OOS 对比；收益差为主指标，回撤、尾部损失、覆盖率、换手和集中度为安全与诊断指标。
- `runtime_data/stock_selector_prequential_oos/<evidence_id>` 是可重建的 run-scoped 证据，不是永久历史库。当前 registry、正式 manifest、active task 或其他 current 指针仍引用的目录必须保留；未被引用的目录仅保留最近一组四席成熟期批次，其余失败、无效或过期目录可由统一模型资产 retention 索引复核后物理删除。禁止另写按文件名猜测的清理脚本，也不得在训练运行中删除本批次目录。
- 等权候选池基线仅允许人工诊断触发，不得成为默认周训、自动晋级或资金裁决输入。
- 可选包含沪深 300 等市场基线
- manifest 至少应记录：
  - feature_set_version
  - `universe_policy`（独立记录 policy id 与阈值；质量重建必须原样恢复，禁止从 feature set 或当前运行配置猜测）
  - label_version
  - split 规则
  - group_count
  - universe_policy_id / 每日重建覆盖与排除摘要
  - prequential_oos_evidence_id / 折叠截止日 / incumbent 对照版本

## 6. 历史来路

- 本文已吸收历史阶段仍有效的选股训练约束；旧阶段流水不再保留独立文档入口，必要时查 Git 历史。
