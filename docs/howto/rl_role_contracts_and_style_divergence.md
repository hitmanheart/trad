文件路径：docs/howto/rl_role_contracts_and_style_divergence.md
文件名：rl_role_contracts_and_style_divergence.md
文件职责：固化 RL 四个 trader 的角色契约、`opportunistic` 的近期推荐定位、以及 4-trader 最小去同质化设计，避免后续继续在错误身份或重复交易上烧训练预算。

# RL 角色契约与最小去同质化设计

- 当前正式定位唯一入口（SSOT，人话：4 个 trader 现在到底各自负责赚什么钱，只认这一份）
  - `docs/howto/rl_role_contracts_and_style_divergence.md`
  - 任何 README 摘要、训练报告、handoff、UI 读板都只能引用本文件，不得再各写一套 trader 身份说明。
  - 补充边界：4 个 trader 类里若仍存在 `generate_signals(...)` 兼容壳，其规则参数只允许使用类内固定 preset，不再接受外部运行时调参；这些 preset 只服务历史兼容、局部诊断、最小回放闭环，不代表正式赚钱主链。
  - 与 `fix-jiaqiang-1.md` 的关系：
    - 本文档负责“当前 RL 四个 trader 各自该怎么分工”
    - `fix-jiaqiang-1.md` 负责“后续哪些职责逐步从 RL 身上迁走，由监督学习 / Bayes-Kelly / Team Gate 接手”
    - 人话：本文档是“今天 RL 自己内部怎么分工”，不是“全项目以后所有职责都还归 RL”

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 先把 4 个 trader 的“赚钱职责”写清楚，特别是把 `opportunistic` 当前该怎么赚钱、暂时不该怎么赚钱，固定成后续训练和验收的共同口径。
  - 再把 4-trader 的最小去同质化方案写清楚，避免继续出现“上游候选池看起来不同，最后却买了同一批股票”的假分工。

- 为什么要做（贴近炒股赚钱）
  - trader 身份不清楚时，训练很容易学成“谁都想赚同一种钱”，最后收益来源看似有 4 条，实则只押 1 条路；一旦市场切换，组合会一起回撤。
  - `opportunistic` 如果名字像“机会型”，实际却按“高波动进攻型”训练，就会让回撤控制、晋升标准、人工判断全部错位，最终拖慢真钱能力提升。

- 做完如何判断有没有用（可执行验收）
  - 至少看：
    - `stable` 是否继续按历史冠军续训，而不是静默 `shadow reset`
    - `opportunistic` 的晋升失败原因是否不再长期被 `max_drawdown_degraded_too_much` 占据
    - `runtime_data/tmp/rl_training_homogeneity_last.json` 里的同质化指标是否明显下降

## 2）当前事实（基于 2026-03-23 晚间高预算训练）

- 关键训练结果
  - `trend`：本轮 challenger 相比 incumbent 明显提升，已成功晋升。
  - `opportunistic`：不是“回撤更大但赚更多”，而是收益、风险调整收益、回撤三项都比自己的旧冠军更差。
  - `explorer`：有收益，但不够明显优于旧冠军。
  - `stable`：历史上存在兼容冠军时，不应把正式长训静默混入 `shadow reset_candidate`。

- 关键同质化事实
  - `runtime_data/tmp/rl_training_homogeneity/8bff4126ea98.json`
  - `action_rates_cosine.avg ≈ 0.9779`
  - `symbols_traded_jaccard.avg = 1.0`
  - `explorer-trend action_rates_cosine ≈ 0.9983`
  - `stable-trend fine_top20_jaccard = 0.0`，但 `symbols_traded_jaccard = 1.0`

- 人话解释
  - 现在的问题不只是“选股名单有点像”，而是“最后真钱动作已经非常像”。
  - 这会把多 trader 组合，退化成“一个策略换 4 个名字”。

## 3）Step 1：需求理解

- 业务目标
  - 让 RL 训练形成“角色清晰 + 冠军续训 + 组合分工”的持续赚钱主线。

- 影响模块
  - 上游候选池：`zservices/trading/trader_universe_policy.py`
  - 候选生成：`zservices/trading/candidate_generation_service.py`
  - 训练与评估：`zservices/training/rl_training_runtime.py`
  - 报告与读板：`tools/show_rl_training_batch_summary.py`、`tools/write_rl_training_handoff.py`

- 输入输出
  - 输入：formal 训练 manifest、同质化报告、候选池快照、晋升报告
  - 输出：更清晰的角色契约、更少的交易重合、更可解释的晋升/不晋升原因

- 与系统长期演化的关系
  - 这次不是重写 RL 框架，而是先纠正“角色身份”和“组合分工”两件最影响长期赚钱的基础约束。

## 4）Step 2：方案对比

- 推荐方案（最省心）
  - `opportunistic` 近期先固定为“受控进攻型”（人话：可以更猛，但必须明确控制回撤），先不立刻重定义成“一年只抓几次超大机会”。
  - 4-trader 去同质化先做最小版：上游角色去重 + 下游增加风格分化告警，不先上团队级大重构。

- 备选方案（更强但更复杂）
  - 把 `opportunistic` 彻底改造成“稀缺高确定性波段机会型”。
  - 同时引入 team-level allocator（人话：4 个 trader 先各自提案，再由团队层决定谁该上、上多少）。

- 为什么当前更推荐前者
  - 现在最紧迫的问题，是先让 `opportunistic` 从“收益下降且回撤恶化”回到“进攻但可控”。
  - 若现在就把身份彻底重写，会同时动候选池、reward、晋升口径、离线对照，改动面太大，排障会变慢。

## 5）Step 3：当前无需额外确认的事项

- 已固定
  - `stable` 只要有兼容历史冠军，就继续沿冠军续训。
  - `same_pool / new_pool` 只保留为诊断工具，不作为常规正式训练双跑。
  - 下一步优先做角色契约清晰化与最小去同质化，不先大改 reward。

- 暂不在本轮内解决
  - 不在本轮直接上线 team-level allocator。
  - 不在本轮直接把 `opportunistic` 改成“少而准大机会型”的正式生产定义。

## 6）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `opportunistic`
  - `trader_universe_policy`
  - `candidate_generation_service`
  - `rl_training_homogeneity`
  - `shadow_reset`
  - `stable`
  - `trend`
  - `explorer`

- 关键命中摘要
  - `opportunistic` 当前上游权重更偏 `liquidity + volatility + return`
  - 同质化报告已显示 4-trader 最终交易标的高度重合
  - `stable` 的正式长训默认应沿冠军续训主线
  - 当前 4 个 trader 已共享大量 observation / action / budget 语义

- 当前判断
  - 本轮属于“扩展现有主线契约”，不是“另起一套 RL 新架构”

## 7）方向 2：`opportunistic` 近期角色契约（推荐正式口径）

- 推荐身份
  - `opportunistic = controlled_offensive_v2`
  - 人话：它不是“随便追高的激进型”，也不是“极低频等一年几次神级机会”；它是“优先做前排高赔率弹性机会，但逆风必须更快收手”的受控进攻型。

- 当前事实（2026-03-28 复核）
  - 最近 formal / lite 读板里，`opportunistic` 的行为更像：
    - `均衡出手｜均衡持有｜轻仓试探｜止损降风险中性｜顺风敢加风险`
  - 最近正式训练产物里，`selection_symbols` 实际是：
    - `broad=240`
    - `fine=199`
  - 这说明它当前并不是真的“前排高赔率集中进攻”，而是仍有较明显的后排回填和轻仓试探倾向。
  - 人话：现在更像“到处摸一摸”，不是“看准了再狠狠干”。

- 我们想做什么（目标）
  - 让 `opportunistic` 追求比 `trend` 更高的单次弹性，但不允许通过长期失控回撤来换收益。

- 为什么要做（贴近炒股赚钱）
  - 真正有用的机会型，不是天天找刺激，而是能在合适的票和合适的市场状态下，把利润拉大，同时别把前面赚到的钱一次吐回去。

- 做完如何判断有没有用（验收）
  - 相对 incumbent：
    - `profitability_mean` 不再明显下降
    - `risk_adjusted_return_mean` 恢复为正向提升
    - `max_drawdown_mean` 不再长期恶化
    - 晋升失败原因不再主要是 `max_drawdown_degraded_too_much`

- 当前允许它追求的东西
  - 更高弹性的前排标的
  - 对真正高赔率机会保留更强进攻意图
  - 在顺风阶段更愿意拿住收益

- 当前不允许它宣称已经具备的东西
  - 不宣称已经是“极低频稀缺大机会型”
  - 不宣称已经具备成熟的分批加仓/止盈体系
  - 不宣称可以靠单一止损逻辑解决所有回撤问题

- 候选池推荐边界
  - 允许继续偏好高波动和高流动性
  - 但必须更偏向前排候选，减少后排随机回填试探
  - 同时叠加更强的下行过滤、市场状态过滤、以及候选去重约束
  - 人话：可以选更猛的票，但不能什么猛票都上，更不能为了“看起来有动作”去打很多后排票

- 训练/晋升推荐边界
  - 奖惩重点先偏向：
    - 逆风后的快速去风险
    - 控制大亏尾部
    - 顺风单子不过早砍掉
    - 减少止损区继续加风险
  - 晋升重点先偏向：
    - 每单位风险的收益
    - 回撤恶化是否可接受
    - 不允许“收益没更好、回撤却更大”也被美化成机会型特征

- 当前结构 → 目标结构
  - 当前结构
    - 角色合同仍容易被读成“允许更猛，但也允许更广地试”
    - 训练上仍保留较多后排回填和较强探索
    - 结果上更接近“轻仓试探型均衡出手”
  - 目标结构
    - 角色合同直接写成“前排高赔率 + 逆风更快收手”
    - 训练优先保留前排候选顺序，减少随机回填
    - 风险动作收口到“该降风险时更快降”

- 最小入侵实施口径（推荐）
  - 文档 / manifest：
    - 统一写成 `controlled_offensive_v2`
  - 训练参数：
    - 下调探索强度
    - 提高前排候选保留比例
    - 关闭 `opportunistic` 的 stage2 回填随机打乱
  - 训练动作：
    - 下调单步买入力度，减少止损区继续加风险
  - 人话：不推翻主链，只把“更会乱试”的几个开关收紧一点

- 未来升级方向（备选，不是当前正式定义）
  - 若后续证据持续显示“受控进攻型”仍不稳定，再考虑升级为 `rare_high_conviction_swing_v1`
  - 人话：先把“能打但不失控”练出来，再谈“少做但吃大肉”

## 8）方向 3：4-trader 最小去同质化方案（推荐正式口径）

- 我们想做什么（目标）
  - 让 `stable / trend / opportunistic / explorer` 最终真的在赚不同来源的钱，而不是只在理由文案上不同。

- 为什么要做（贴近炒股赚钱）
  - 多 trader 真正的价值，不是好看，而是让组合别把全部命运绑在一种市场风格上。

- 做完如何判断有没有用（验收）
  - `action_rates_cosine.avg` 要明显下降
  - `symbols_traded_jaccard.avg` 不能长期停在 `1.0`
  - `explorer-trend` 这种过高相似度组合，要明显拉开

- 当前结构 → 目标结构
  - 当前结构：
    - 上游主要还是同一批基础因子换权重
    - 下游 4 个 trader 共享过多相似的 observation / action / reward 主体
    - 执行约束又把它们推回同一批最好成交的票
  - 目标结构：
    - 上游先做角色去重
    - 中游再做角色专属风险预算
    - 下游正式读板里增加“角色是否真的分工”证据

- 最小入侵方案（推荐）
  - 上游：
    - 在 `trader_universe_policy` 增加更硬的角色倾向，不只改权重
    - 在 `candidate_generation_service` 明确保留角色候选差异，不让后续流程过早抹平
  - 中游：
    - 训练评估保留统一框架，但增加角色专属的风险预算和解释字段
    - `opportunistic` 更强调尾部风险控制
    - `explorer` 更强调“结构修复型探索 / 修复探索”：重点找错杀后开始修复、反转确认逐步成立的机会，而不是复制 `trend`，更不是回到超宽池乱探索
  - 下游：
    - formal 批次报告里增加最小风格分化告警
    - 当 pairwise 相似度过高时，明确提示“这轮训练没有新增独立赚钱腿”

- 长期最优方案（备选）
  - 团队层增加 allocator / arbitrator
  - 人话：让 4 个 trader 先各自报方案，再由上层根据已有持仓、行业拥挤、组合风险决定最终谁出手

## 9）Step 5：契约优先（Contract First）

- 现有正式输入（继续沿用）
  - `runtime_data/training_runs/<run_id>/manifest.json`
  - `runtime_data/tmp/rl_training_homogeneity_last.json`
  - `runtime_data/training_runs/<run_id>/selection_symbols.json`

- 本轮建议补强的最小契约字段
  - 训练 run facts-only：
    - `metadata.role_contract_version`
    - `metadata.role_identity`
    - `metadata.role_source`
    - `metadata.research_divergence_gate`
  - 批次同质化 facts-only：
    - `summary.divergence_alert_level`
    - `summary.divergence_alert_reasons`
    - `summary.research_gate_status`
    - `summary.can_claim_independent_alpha_leg`
    - `summary.compare_score_weight_audit`

- 字段人话解释
  - `role_contract_version`：这轮训练到底按哪一版角色定义在练
  - `role_identity`：这个 trader 当前被要求赚哪类钱
  - `role_source`：这份角色定义到底引用自哪里，防止有人又各写一套
  - `divergence_alert_level`：这一批 4 个 trader 到底是分工清楚，还是又越来越像
  - `research_divergence_gate`：这轮能不能宣称“新增了独立赚钱腿”；`restricted_independent_alpha_claim` 的人话就是“这批 trader 太像，不能拿来宣称已经多出一条新赚钱路”
  - `compare_score_weight_audit`：4 个 trader 当前晋升权重是否真的不同，只做审计留痕，不直接改训练结果

- 调用方 / 被调用方对齐
  - 候选池与训练运行时只负责落盘事实，不在本阶段直接改生产交易语义
  - 读板与 handoff 只做解释，不绕过晋升流程直接放行模型

## 10）Step 6：集成设计

- 优先要更新的文件
  - `README.md`
  - `fix-jiaqiang-1.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/rl_high_budget_training.md`
  - `docs/howto/rl_metrics_extension_and_cost_alignment.md`
  - 后续代码阶段再看：
    - `zservices/trading/trader_universe_policy.py`
    - `zservices/trading/candidate_generation_service.py`
    - `zservices/training/rl_training_runtime.py`

- 依赖方向
  - 先文档契约
  - 再训练与评估事实字段
  - 最后才是角色行为调整

- 清理 / 替换边界
  - 不新开第二套训练入口
  - 不恢复 `same_pool / new_pool` 为正式常规双跑
  - 不让 `stable` 重新静默混进 `shadow reset`
  - 不把 `style_fit / held_action_score / trader posterior / Team Gate` 这些后续可能接手 RL 职责的模块，误写成“仍由 RL 单独负责”

## 11）Step 7：验证与提交

- 文档阶段最小验证清单
  - README 能找到本设计入口
  - 高预算训练文档能回指本设计
  - 指标扩展文档能回指“同质化告警属于正式读板事实”

- 后续代码阶段关键路径测试
  - `stable` 冠军续训与 `shadow reset` 阻断测试
  - 角色候选池差异化测试
  - 同质化报告字段与告警测试

## 12）建议的分阶段停止条件

- Phase A 停止条件
  - `opportunistic` 契约已固定到文档
  - 4-trader 去同质化的最小设计已固定到文档

- Phase B 停止条件
  - formal 报告开始稳定展示角色契约版本与同质化告警

- Phase C 停止条件
  - 连续多轮正式训练里：
    - `opportunistic` 不再长期因回撤恶化被拒
    - `explorer / trend` 不再长期高度重合
    - 组合层收益没有因去同质化而明显塌陷

## 13）最小代码改造清单（下一步推荐执行顺序）

- 第 1 组：先补 facts-only 契约与读板，不先改重行为
  - 文件：`tools/run_rl_training_from_schedule.py`
  - 原有职责：formal/smoke 训练编排、批次汇总、同质化报告落盘
  - 修改原因：
    - 给同质化报告补最小告警字段：
      - `summary.divergence_alert_level`
      - `summary.divergence_alert_reasons`
    - 给每个 trader 的 manifest metadata 补最小角色留痕：
      - `role_contract_version`
      - `role_identity`
  - 为什么先做：
    - 先让正式报告回答“这轮是不是又越来越像”，后续每次训练才有统一读板，不必靠人工翻 JSON 做二次判断

- 第 2 组：再补上游角色差异化，但尽量走现有配置合并链
  - 文件：`zservices/trading/trader_universe_policy.py`
  - 原有职责：按 trader_type 对候选池排序
  - 修改原因：
    - 补最小角色身份常量与落盘友好说明
    - 保持现有权重框架不推翻，优先允许通过现有 `policy_config / per_trader` 合并链做差异化
    - 如需最小行为强化，只做“更硬的角色过滤/惩罚”，不另起第二套排序入口
  - 文件：`zservices/trading/candidate_generation_service.py`
  - 原有职责：生成 per-trader 候选结果与诊断
  - 修改原因：
    - 在 `diagnostics.per_trader.<tt>` 增加角色契约留痕
    - 保留“角色去重/去拥挤”的最小诊断，方便后续看是“池子就很像”还是“后面才变像”

- 第 3 组：最后再补测试，锁住最小行为
  - 文件：`tests/unit/test_run_rl_training_from_schedule.py`
  - 原有职责：训练批次编排与 style divergence 报告测试
  - 修改原因：
    - 新增“同质化过高时必须产生告警”的测试
    - 新增“manifest metadata 带角色契约字段”的测试
  - 文件：`tests/unit/zservices/test_trader_universe_policy_thresholds.py`
  - 原有职责：验证候选池阈值与排序行为
  - 修改原因：
    - 新增 `opportunistic / explorer / trend` 最小分化测试
    - 锁住“同一输入下不应轻易排成同一顺序”
  - 文件：`tests/unit/zservices/test_candidate_generation_config_per_trader.py`
  - 原有职责：验证 per-trader 配置 merge 契约
  - 修改原因：
    - 新增角色契约配置字段透传测试，避免后面 merge 时丢失

## 14）推荐的最小契约字段（代码阶段直接照此实现）

- 批次同质化报告
  - `summary.divergence_alert_level`
    - 推荐值：`ok / warning / critical`
    - 人话：这批 4 个 trader 的分工是否已经危险地越练越像
  - `summary.divergence_alert_reasons`
    - 推荐值：字符串列表
    - 人话：到底是动作太像、最终交易标的一样，还是 `explorer-trend` 这类关键组合过近
  - 首版建议阈值（当前正式实现按这个口径）
    - `critical`
      - `action_rates_cosine.avg >= 0.97`
      - 或 `symbols_traded_jaccard.avg >= 0.95`
      - 或任意 pair 同时满足：`action_rates_cosine >= 0.995` 且 `symbols_traded_jaccard >= 0.95`
    - `warning`
      - `action_rates_cosine.avg >= 0.94`
      - 或 `symbols_traded_jaccard.avg >= 0.85`
      - 或任意 pair 同时满足：`action_rates_cosine >= 0.98` 且 `symbols_traded_jaccard >= 0.85`
    - 人话：先用偏保守的高重合阈值报警，避免把“只是方向相近”误写成“已经完全失去分工”

- 单 run manifest metadata
  - `metadata.role_contract_version`
    - 当前训练 manifest 口径：`stable_incumbent_v1`、`trend_continuation_v1`、`controlled_offensive_v2`、`explorer_repair_v1`
    - 人话：这轮训练到底按哪种角色定义在练
  - `metadata.role_identity`
    - 推荐内容：角色人话解释短句
    - 人话：这个 trader 当前应该赚什么类型的钱

  - CandidateGeneration diagnostics
  - `diagnostics.per_trader.<tt>.role_contract_version`
  - `diagnostics.per_trader.<tt>.role_identity`
  - `diagnostics.per_trader.<tt>.divergence_seed_fields`
    - 补充边界：
      - 这里允许与训练 manifest 不是同一个字面版本号。
      - 人话：训练侧记录“这个 trader 训练时被要求赚什么钱”；候选池侧记录“上游是按什么候选偏好把票池拉开的”，两者要语义对齐，但不要求字符串完全一样。
    - 人话：当前候选差异主要是由哪些字段和规则拉开的
  - 风格分化 / 行为画像读板
    - `by_trader.<tt>.behavior_profile`
    - `by_trader.<tt>.behavior_profile_summary_line`
    - 人话：不是只看“选了谁”，还要看“它到底怎么进、怎么拿、怎么控风险”
  - 行为 × 赚钱结果 × 当前阶段适配
    - `evaluation_p1.market_stage_fit`
    - 人话：不是只看“这轮赚了没”，还看“这种打法在当前这段市场里到底顺不顺风”
  - 首版行为画像维度（当前正式实现按这个口径）
    - `entry_mode`（出手风格）
    - `holding_mode`（持有风格）
    - `sizing_mode`（仓位风格）
    - `stop_loss_mode`（逆风降风险风格）
    - `take_profit_mode`（顺风处理风格）
  - 首版阶段适配维度（当前正式实现按这个口径）
    - `current_window_state`（当前20日相对业务基线是否占优）
    - `multi_window_state`（多窗口是否稳定）
    - `cross_seed_state`（跨 seed 是否稳定）
    - `stage_label`（当前阶段顺风 / 承压 / 命中但泛化待观察）

## 15）推荐的验收命令（正式口径）

- 候选池 / 配置 merge / 同质化报告相关单测
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q -o addopts='' --no-cov tests/unit/zservices/test_trader_universe_policy_thresholds.py tests/unit/zservices/test_candidate_generation_config_per_trader.py tests/unit/test_run_rl_training_from_schedule.py"`（快速子集口径）

- 运行时续训护栏回归
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q -o addopts='' --no-cov tests/zservices/training/test_rl_training_runtime.py -k 'shadow_reset'"`（快速子集口径）

- 验收重点
  - 同质化报告新增字段稳定落盘
  - manifest metadata 能看到角色契约字段
  - `stable` 的冠军续训护栏不被本轮改造破坏
