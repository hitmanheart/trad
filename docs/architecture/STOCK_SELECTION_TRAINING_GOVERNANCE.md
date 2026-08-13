# Stock Selection Training Governance

## 0. 结论小结

- 本文档定义选股训练与评估链里仍然需要长期保留的关键训练口径。
- 重点不是重放历史实验，而是固定今天仍要遵守的几条规则：
  - 训练只读本地 SSOT
  - 标签与切分必须显式留痕
  - 时间切分必须防 lookahead

## 1. 数据与标签边界

- 数据源：本地 SSOT
- 预序 OOS / 隔离训练容器只读使用 SSOT 与已落盘的派生事实。`stock_behavior` 等派生事实缺失时必须以结构化 `data_not_ready` 失败，不得在 OOS 训练进程中补写 `unified`；补数只由正式可写的数据准备任务负责。这样同窗候选与 incumbent 只读取同一份冻结输入，也避免研究容器因只读挂载在长跑开始后才异常退出。
- 正式 `scheduler` 与只读长跑容器可使用同一位置的可重建 shared dataset cache；缓存键仍须完整包含特征列、标签、时间切分、历史股票池与成本语义，四折之间不得以运行名或模糊命中绕过校验。缓存只减少重复 I/O 与特征构建，不能作为 manifest、OOS 证据或晋级依据。
- 标签主口径：
  - 开盘到开盘的 forward return 语义
  - 允许 trader 分 horizon
  - manifest 中必须显式记录 `label_version`；多周期标签还必须记录最长后验 horizon 与实际 `label_lookahead_trading_days`。信号日只能在入场延迟加全部被消费 horizon 中最长者成熟后进入数据集；不得用 trader 名义持有期代替多周期标签成熟期。
  - 预序 OOS builder 与自动晋级消费者必须分别从正式 trader 训练 horizon、有效 label family 及 T+1 入场延迟独立重算 expected lookahead；调用参数、回执映射、分组节点和逐折 embargo 任一不一致都必须 fail-closed。禁止只检查回执内部字段彼此自洽，否则 `h5` 被误写为 5 日 lookahead 时仍可能绕过实际 6 日成熟期。
  - 自动晋级的收益评价时域由 trader 业务契约固定，候选与 incumbent 必须读取同一时域，不得分别跟随候选标签变化。当前 stable/trend/opportunistic/explorer 分别为 12d/10d/5d/20d；explorer 的 60d 收益/风险项仍要求 61 个交易日后才成熟，但名义 fallback h5 不得作为晋级主指标。
  - 已注册多周期标签族只允许消费自身明确声明的收益、回撤、终点亏损和硬风险 horizon；聚合器不得向该标签族暗中补入通用更长 horizon。research-only 的短时域候选必须完整退出更长 horizon 的全部组成项，且由最长实际消费 horizon 决定成熟期。

## 2. K7 时间切分规则

- 正式周训以最新完整交易日为数据截至日；无需等待当日盘后数据。每个 trader 使用按其自身标签成熟日对齐的最近 6 个月滚动学习窗，标签未成熟的信号日不得进入训练、验证或评估。不得因 explorer 等长标签席位而把 stable、trend、opportunistic 的成熟截止日一并提前。
- 参数配方固定时，部署模型用当前完整 6 个月成熟数据重新拟合；内部诊断切分只用于训练质量读板，不能作为自动晋级证据，且其分区样本不得长期被排除在部署拟合之外。manifest 必须记录 `deployment_refit`，区分诊断模型与最终落盘模型。
- 自动晋级证据采用最近 4 个历史周的滚动预序 OOS：每折仅可使用该考试周开始前已成熟的数据训练，并只用随后一周已成熟标签考试。固定配方周训比较的是明确的训练时效策略：候选按该折最新成熟训练截止日重训，对照按该折前一周的训练截止日持有；双方使用同一考试周、验证周、标签成熟截止日、股票池、特征、标签和成本口径。配方研究时才比较不同配方，四折合计约 20 个交易日。自动晋级既要求四折平均收益和相对候选池超额不弱于对照，也要求最新一折两项均不弱于对照；回执必须记录逐折胜负数与最新一折差值，避免旧折平均掩盖近期刷新退化。
- 自动晋级回执中的近期 `stock_selection_history` 覆盖汇总只用于数据新鲜度诊断，不参与晋级计算；回执不得再把该诊断窗口写成 `recent_8w_primary`，也不得声明不存在的 12 个月晋级对照。晋级窗口只认上述四折预序 OOS。
- 预序 OOS 的 raw LGBM 主门固定评价历史 `all_tradable_v1` 可交易全集中每日模型 Top20 的同窗费后后验，并按标签主收益时域取值；Top20 与正式 `max_selections_by_trader=20` 配额一致，但不包含 CandidateGeneration、style-fit、Team Gate、RL 或交易执行，因此只能证明 LGBM 排序层能力。每日 Top20% 相对横截面均值仅保留为排序广度诊断，不得参与自动晋级。自动晋级消费者必须独立核验回执内四席 `promotion_horizon_days_by_trader` 与正式契约完全一致；缺少 Top20 节点、主收益时域、任一席位映射，或仍按 explorer h5 旧口径生成的 OOS 回执必须 fail-closed，不能按 Top20% 或错误时域复用。CandidateGeneration 到最终 Top20 的集成效果继续使用冻结快照独立诊断，不得倒灌为 raw LGBM 日常晋级门。
- 旧“四席共用最长 lookahead”OOS 回执只保留为历史读板，不得复用为按席位成熟期训练的部署或自动晋级证据。
- 预序 OOS 通过后，最终部署使用每个通过 trader 截至其最新成熟标签日的连续精确 `train / val / test` 日期范围：最后两个 5 日段只用于部署前诊断，随后把三段全部 refit 为最终模型。该切分不重复月度 embargo，避免长标签 horizon 把静态月度验证/测试样本清空；它不是第二次晋级考试，晋级证据仍只认既有四折预序 OOS。manifest 必须标记 `deployment_split_role=post_oos_latest_mature_refit`、`evaluation_model_source=pre_refit_deployment_diagnostic_not_promotion_evidence`，并按 trader 留存 `label_lookahead_trading_days` 与精确日期范围。
- 正式训练配方固定为 `6m/1m/1m + 42d + 80d warmup`。已采用的旧 `18m/84d` incumbent 可以保留为历史读板和已完成 OOS 的对照对象，但禁止为它再次构建标签、特征事实或预序控制组。
- `stock_selection_quality_last.json` 是四席共用的质量 SSOT，只能由同时覆盖 `stable / trend / opportunistic / explorer` 的完整快照更新。partial promotion 或定向训练仍必须写带 `training_job_id` 的 history，并由对应 manifest 引用，禁止覆盖 shared latest 后让未参与训练的 trader 显示为 `missing_trader`。
- selector registry 允许逐席定向晋级并形成混合 lineage。质量快照、成熟标签日和冻结 fair25d 后验消费者必须优先读取 `manifest_path_by_trader` 对应席位的标签族与最长成熟 horizon；顶层 `manifest_path` 只代表聚合 current 的最近更新 manifest，不能据此把其他席位误判为缺少成熟样本。
- 候选与 incumbent 的自动对照必须使用同一考试周、验证周和标签成熟截止日。固定配方的 `weekly_refresh_vs_prior_week_hold_v1` 只允许候选训练区间相对对照前移一周，且在回执中逐折记录双方精确训练区间；不得借此改变股票池、特征、标签、成本或考试语义。真实 current artifact 不能倒放到其训练日期之前充当对照，否则会产生未来数据泄漏；固定配方对照表达的是“前一周冻结模型继续持有”的无泄漏策略。若 incumbent 仍是旧 18m 版本，周训只能引用已完成且通过校验的 6m 同窗 OOS 回执；回执缺失时明确阻断，不得回退重跑 18m 控制组。通过后才可训练截至最新成熟标签日的最终部署模型；最终模型的未来表现继续作为后续周度折叠证据，不能伪称为其自身已完成 OOS。
- 周度 cron 自动执行数据补缺、同窗四折 OOS、最终部署训练与晋级。训练成功不等于晋级：固定配方仅在 `weekly_refresh_vs_prior_week_hold_v1` 的真实 `passed / partial_passed` OOS 通过时更新相应席位；配方研究也必须有真实 paired OOS。数据时效刷新、训练成功或证据不足均不得单独晋级。
- 训练配方声明启用 `market_state_soft_v1` 时，数据准备先读取已落盘的完整 MarketEnv 日级事实，不得因请求窗口尾部包含尚未进入成熟训练样本的日期而清空整张历史事实；随后必须按实际进入训练、验证、检验的交易日逐组校验并留痕有效组数。任一实际训练组落入 `missing_state`，本轮训练必须以数据接线失败结束，不得把“名义启用、部分或全部未生效”的模型或 OOS 结果作为晋级证据。该规则只约束已显式启用的可选权重，不改变时间衰减独立生效的语义。
- 使用 MarketEnv 正式特征的 selector artifact 必须记录训练时消费的 `market_env_model_version_id`，registry 必须按 trader 固定该绑定。正式推理、历史 replay 和同窗评估只能读取该版本对应的 daily facts；MarketEnv 后续周训只更新 active 指针和新模型事实，不得让既有 selector 改读新版本后重写历史候选排序。每日 facts 任务必须同时对 registry 当前绑定版本去重增量补齐，旧绑定版本只写按版本命名的 CSV，不得改写 active pointer；否则 selector 虽未换模，正式特征供应也会在 active MarketEnv 更新后静默过期。定向晋级只替换目标 trader 的绑定，其他 trader 继承原绑定；新 artifact 使用 MarketEnv 特征但缺少绑定时必须拒绝晋级。已有缺绑定模型只允许在一次性迁移前按 active 兼容读取，迁移完成后不得继续生成新的未绑定正式模型。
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

- 本文由历史阶段的选股训练治理文档压缩迁移而来。
- 若只需查历史阶段背景，统一查看：
  - [stock_selection_training_history_archive.md](/G:/gp/trad/docs/archive/stock_selection_training_history_archive.md)
