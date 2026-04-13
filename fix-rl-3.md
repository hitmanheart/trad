文件路径：fix-rl-3.md
文件名：fix-rl-3.md
文件职责：RL 训练持续进步修订主线方案；用于固化业务目标、当前事实、反脑裂边界、阶段计划、测试回归与清理纪律，避免后续多人并行时再次脑裂开发。
创建日期：2026-04-13
状态：🟡 活跃方案（当前主线）

# fix-rl-3：RL 训练持续进步修订方案

## 状态说明（当前有效）

- 当前目标
  - 不是再堆一轮更大的训练量，而是先修“为什么高预算长训没有换来更强正式冠军”的主因链路。

- 当前结论
  - 本轮最优先修 4 类问题：
    - 训练目标与正式赚钱裁决目标对齐
    - 上游选股质量修复（快检只做止损）
    - 执行约束诊断与边界动作收敛
    - 治理门禁与计划输入新鲜度闭环（根治版本一致性，门禁只做兜底）

- 当前边界
  - 本文档先定义实施顺序、验证口径和清理纪律。
  - 本文档不直接替代 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/howto/*.md` 的正式契约。
  - 本文档不授权新增第二套训练主链、第二套评估中心、第二套晋级口径。

## 0）结论小结

- 我们想做什么（目标）
  - 把 RL 训练从“花很多训练量但正式不晋级”修成“先找准根因，再有把握地投入高预算”，让训练更容易产出真正能赚钱的 challenger（挑战者模型）。

- 为什么要做（贴近炒股赚钱）
  - 当前已经证明：只继续堆 timesteps（训练步数）并不会自动带来正式赚钱进步。
  - 如果不先修训练目标、上游候选质量、执行约束、治理闭环，后面只会反复出现“训练里像进步，正式赚钱没改善”的情况，直接浪费夜间训练窗口和算力。

- 做完如何判断有没有用（验收）
  - 至少同时满足：
    - `promoted_traders` 不再长期为空；
    - `profitability_gate.status=pass`；
    - `cross_seed` 不再是 `insufficient_runs`；
    - `action_rates_cosine avg` 明显低于本轮 `0.991876`；
    - `stale_plan_inputs_detected` 消失；
    - `profitability_after_fee`（费后收益）不再系统性为负。
    - 周度正式训练与临时高预算训练继续共用同一条训练主链，只允许外壳参数不同。

## 1）Step 1：需求理解

- 业务目标
  - 修的是“RL 训练持续进步能力”，不是单次训练执行成功率。
  - 更具体说，是让系统更容易回答：这轮没晋级到底是上游候选太弱、训练目标错位、执行约束拖累，还是治理证据链不完整。

- 影响模块
  - 训练编排层：
    - `tools/run_rl_high_budget_training.py`
    - `tools/run_rl_training_from_schedule.py`
    - `zservices/training/rl_training_runtime.py`
  - 训练解释层：
    - `tools/rl_evaluation_p1_facts.py`
    - `tools/show_rl_training_batch_summary.py`
    - `tools/write_rl_training_handoff.py`
  - 正式赚钱与治理层：
    - `zservices/trading/promotion_evidence_service.py`
    - `runtime_data/trading_plan_offline_eval_last.json`
    - `runtime_data/promotion_evidence_last.json`
  - 上游选股质量层：
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/stock_selection_quality_weekly_rollup_last.json`

- 输入输出
  - 输入：昨晚高预算训练事实、正式赚钱证据、同质化报告、选股质量报告、治理与执行诊断。
  - 输出：阶段化修订方案、固定回归测试清单、后续安全清理规则。

- 与系统长期演化的关系
  - 本期优先“最小可验证闭环”，不做阶段模型矩阵、不做大规模结构重写。
  - 允许渐进式增强训练诊断与门禁，但不允许引入新的训练主链或新的正式裁决器。

## 2）Step 2：方案对比

### 2.1 推荐方案（最小入侵，当前执行）

- 核心思路
  - 继续复用当前正式链路：
    - `run_rl_high_budget_training.py -> run_rl_training_from_schedule.py -> rl_training_runtime.py`
  - 先修训练前筛选、训练中多样性、训练后正式赚钱对照、治理闭环。
  - 写死“高预算 = 参数外壳；周训 = 调度外壳；核心训练方法只有一套”。

- 主要动作
  - 高预算前增加“小预算多 seed 筛选”；
  - 正式晋级与高预算 shortlist（短名单）优先看 `profitability_after_fee`；
  - 把 `same_pool` 只用于诊断，不用于正式宣传成绩；
  - 把上游选股质量快检、执行约束、计划输入新鲜度纳入固定复盘。

- 优点
  - 改动集中、回滚简单、最不容易脑裂。

- 缺点
  - 不会立刻变成“分阶段专属模型体系”；
  - 需要先接受“有些夜里不值得直接开高预算训练”。

### 2.2 备选方案（更强但更复杂）

- 核心思路
  - 做成 RL 统一复盘中心，把正式赚钱、上游选股、执行、治理、云端解释长期积累成一套研究辅助账本。

- 优点
  - 更适合长期归因与 AI 辅助复盘。

- 缺点
  - 开发量更大；
  - 如果不先修正式赚钱对齐，只做展示层会变成“看得更清楚，但还是不赚钱”。

### 2.3 当前结论

- 当前推荐
  - 先执行推荐方案，不先上备选方案。

- 当前不推荐
  - 不推荐按市场阶段直接分裂出多套正式模型。
  - 不推荐继续按“单 seed + 单 pass + 高预算赌一把”的方式烧算力。

## 3）Step 3：关键确认点

- 当前已确认
  - 本轮方案以 `DESIGN.md > 用户指令 > Agents.md` 为最高顺序。
  - 本轮不新增第二套评估口径。
  - 本轮所有正式运行 / 测试口径都走 Docker，长跑 / 长测统一走 `scheduler_iofast`。

- 本文写死的期内原则
  - 周度正式训练与临时高预算训练必须共用 `run_rl_training_from_schedule.py -> rl_training_runtime.py` 这套核心方法。
  - `run_rl_high_budget_training.py` 只允许做预算、pass、并发、续训护栏、训练前后附加检查等外壳职责，不允许长出独立训练语义。
  - `same_pool` 只作为诊断控制变量，不作为正式晋级成绩。
  - `cloud_review` 只做辅助解释，不覆盖本地正式赚钱结论。
  - `stage_fit` 只做解释，不直接改交易行为。

- 仍需后续实施时确认
  - 高预算前的小预算筛选预算阈值；
  - 多 seed 的默认数量；
  - per-trader（按 trader 区分）的最小差异化超参范围。

## 4）Step 4：反脑裂调研

### 4.1 使用的检索关键词

- `run_rl_high_budget_training`
- `run_rl_training_from_schedule`
- `rl_training_runtime`
- `rl_evaluation_p1_facts`
- `promotion_evidence`
- `stock_selection_quality`
- `execution_sanity`
- `profitability_after_fee`
- `stage_fit`
- `cross_seed`

### 4.2 关键命中摘要

- `runtime_data/tmp/rl_high_budget_training/6d9f76bb35bb.json`
  - 4 个 trader 全完成、全过质量与证据门、0 晋级。

- `runtime_data/tmp/rl_training_handoff/5ec49d910ec7.md`
  - 同质化 `action_rates_cosine avg=0.991876`，4 个 trader 当前阶段都“不适配”。

- `tools/show_rl_training_batch_summary.py --batch ...`
  - 4 个 challenger 相对 incumbent（现任冠军）的 `compare_score` 全为负。

- `runtime_data/promotion_evidence_last.json`
  - `recommendation=propose_pause_and_investigate`；
  - 存在 `profitability_gate_failed`、`stale_plan_inputs_detected`、`execution_sanity=warn`。

- `runtime_data/stock_selection_quality_last.json`
  - 至少 `stable` 的近 `5/10/20d` 选股质量为负，说明上游候选并不强。

- `tools/rl_evaluation_p1_facts.py`
  - `stage_fit` 只是 research-only helper（研究解释工具），不直接改训练或生产语义。

- `docs/howto/rl_metrics_extension_and_cost_alignment.md`
  - 当前仍是“训练 proxy 成本 + 正式真实成本对照”的阶段，训练目标与正式赚钱目标尚未完全同义。

- `docs/howto/rl_high_budget_training.md`
  - 当前正式训练纪律已经允许“第 1 轮 `new_pool`，第 2 轮起按配置决定是否 `same_pool`”。

- `config/training_schedule.json`
  - 4 个 trader 当前并不是“完全同配置”：
    - `turnover_penalty_coef`、`ent_coef`、`fine_selection_priority_ratio`、`compare_score_weights` 已经按 trader 区分；
    - 当前问题更像“现有差异不足以抵消共享起点带来的同质化”，而不是“系统完全没做角色差异化”。

- `docs/architecture/PROJECT_CONTRACTS.md` + `tools/run_rl_training_from_schedule.py`
  - `explorer` 当前正式定位不是“纯探索型宽撒网 trader”，而是“修复探索型 / 结构修复型探索 trader”：
    - 训练角色契约：`explorer_discovery_v1`
    - 选股正式契约：`explorer=structural_repair_v1`
    - 业务边界：重点赚“被错杀后开始修复”的钱，避免简单复制 `trend`，也禁止退化回“超宽泛探索、什么都试”的旧口径。

### 4.3 调研结论

- 这是**扩展与收口**，不是重写。
- 具体判断：
  - 复用当前正式训练链；
  - 扩展训练前筛选、训练后复盘、测试回归与安全清理；
  - 不替换 `offline_eval / promotion_evidence` 的正式职责。

## 5）Step 5：契约优先（Contract First）

### 5.1 事实来源（SSOT，单一事实源）

- 正式冠军口径
  - `runtime_data/trader_rl_incumbent_registry.json`

- 正式训练结果口径
  - `runtime_data/tmp/rl_high_budget_training_last.json`
  - `runtime_data/tmp/rl_training_batch_last.json`
  - `runtime_data/tmp/rl_training_homogeneity_last.json`

- 正式赚钱裁决口径
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`

- 上游选股质量口径
  - `runtime_data/stock_selection_quality_last.json`
  - `runtime_data/stock_selection_quality_weekly_rollup_last.json`

- 研究解释口径
  - `tools/rl_evaluation_p1_facts.py`
  - `runtime_data/rl_attribution_last.json`

### 5.2 非 SSOT 的允许职责

- `cloud_review_payload_last.json / cloud_review_delivery_last.json`
  - 只做辅助解释，不得替代正式赚钱裁决。

- `fix-rl-3.md`
  - 只做实施台账与阶段计划，不代替正式契约。

## 6）Step 6：集成设计

### 6.1 当前结构 → 目标结构

- 当前结构
  - 训练、赚钱评估、归因、云端解释都有，但缺少一条统一实施顺序。

- 目标结构
  - 训练前先判断“值得不值得训”；
  - 训练中保障“不是 4 个 trader 练成 1 个”；
  - 训练后统一回到正式赚钱证据；
  - 最后才允许云端辅助解释。

### 6.2 期内拟修改文件（后续编码阶段）

- 训练编排与预算筛选
  - `tools/run_rl_high_budget_training.py`
  - `tools/run_rl_training_from_schedule.py`

- 训练后 P1 解释与读板
  - `tools/rl_evaluation_p1_facts.py`
  - `tools/show_rl_training_batch_summary.py`
  - `tools/write_rl_training_handoff.py`

- 正式赚钱与治理
  - `zservices/trading/promotion_evidence_service.py`

- 文档
  - `docs/howto/rl_high_budget_training.md`
  - `docs/howto/rl_role_contracts_and_style_divergence.md`
  - `docs/howto/rl_training_workspace.md`
  - `docs/system_capability_assessment_report.md`
  - 本文 `fix-rl-3.md`

### 6.3 依赖方向（必须守住）

- 训练结果只能回到正式赚钱评估去裁决；
- 研究解释只能读取正式事实，不能反向改冠军；
- 云端解释只能读已落盘事实，不得自造指标。
- 周训与高预算的“训练业务语义”只能落在 `run_rl_training_from_schedule.py / rl_training_runtime.py`，不得在 `run_rl_high_budget_training.py` 再长第二套训练规则。

## 7）Step 7：验证与提交

### 7.1 固定测试清单（后续每阶段都要跑）

- 训练编排与高预算入口
  - `tests/unit/test_run_rl_high_budget_training.py`
  - `tests/unit/test_run_rl_training_from_schedule.py`

- P1 解释与阶段适配
  - `tests/unit/test_rl_evaluation_p1_facts.py`

- 正式赚钱与治理
  - `tests/unit/zservices/test_promotion_evidence_service.py`

- 上游选股质量契约与摘要
  - `tests/unit/share/contracts/test_stock_selection_quality_contracts.py`
  - `tests/unit/tools/test_show_stock_selection_quality_summary.py`

- 云端 payload 辅助口径
  - `tests/unit/test_cloud_review_payload_service.py`

### 7.2 Docker 验证命令（正式口径）

- 推荐命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q -o addopts='' --no-cov tests/unit/test_run_rl_high_budget_training.py tests/unit/test_run_rl_training_from_schedule.py tests/unit/test_rl_evaluation_p1_facts.py tests/unit/zservices/test_promotion_evidence_service.py tests/unit/share/contracts/test_stock_selection_quality_contracts.py tests/unit/tools/test_show_stock_selection_quality_summary.py tests/unit/test_cloud_review_payload_service.py"`

### 7.3 清理纪律（防误删）

- 允许删除的前提
  - 已确认被新链路完全替代；
  - 已有回归测试覆盖；
  - Docker 定向测试通过；
  - Git 跟踪状态清晰，不留下孤立文件。

- 当前不允许直接删
  - 诊断脚本、历史 howto、云端辅助脚本；
  - 任何仍被 README / docs / 测试引用的脚本。

- 当前建议的清理方式
  - 先做“候选废弃清单”；
  - 再逐个验证引用；
  - 最后单独提交安全删除。

## 8）当前优先级判断（正式写死）

- 第一优先：训练目标与正式赚钱裁决目标对齐
  - 人话：先确保“训练在学什么”尽量接近“正式怎么看赚不赚钱”。

- 第二优先：上游选股质量修复（快检只做止损）
  - 人话：不是单纯拦住训练，而是先把喂给 RL 的题目修到更值得做，再决定要不要开高预算。

- 第三优先：执行约束诊断与边界动作收敛
  - 人话：减少“训练里想买，正式里买不到 / 买不全 / 频繁撞边界”。

- 第四优先：治理门禁与计划输入新鲜度闭环
  - 人话：避免因为元数据过期、治理结果缺失，导致正式上岗判断失真。

## 9）`123456.txt` 评估（已核对，纳入本方案）

### 9.1 属实且值得吸收的发现

- 上游选股质量是主因之一
  - 属实。
  - 证据：`promotion_evidence_last.json` 的 `profitability_gate` 在 `20/60d` 都失败；近期长期均未形成稳定正超额。
  - 价值：应纳入训练前快检，而不是训练失败后才复盘。

- 4 个 trader 同质化严重
  - 属实。
  - 证据：`action_rates_cosine avg=0.991876`；4 个 trader 的 `symbols_traded` 确实完全一致；3 个 trader 的行为画像完全一致，`explorer` 虽有差异，但整体仍高度同质。
  - 价值：应把“去同质化”从可选优化升级为正式验收项。

- 多 seed + 两段式筛选很值得借鉴
  - 结论：值得吸收。
  - 原因：当前 `cross_seed=insufficient_runs`，单 seed 证据明显不足。

- `same_pool` 适合作诊断控制变量
  - 结论：值得吸收，但只能做诊断，不做正式晋级成绩。

### 9.2 方向正确但表述需要修订的点

- “4 个 trader 用同一选股池”
  - 需要修订。
  - 当前更准确的说法是：4 个 trader 共享同一上游候选来源，但本轮正式 repeat 口径是 `new_pool` 独立采样，不应写成“完全同一正式股票池”。

- “4 个 trader 完全同配置，只差名字”
  - 需要修订。
  - 当前更准确的说法是：4 个 trader 共享同一 observation、同一 seed、同一 incumbent 续训主线，但 `training_schedule` 已存在部分 trader 级差异化配置；
  - 真正的问题是“现有差异化还不够有效”，而不是“完全没有差异化”。

- “explorer 是纯探索型 trader，因此应继续大幅放大探索参数”
  - 需要修订，而且这是 `123456.txt` 当前最需要警惕的偏差之一。
  - 当前正式契约下，`explorer` 不是“纯探索型实验角色”，而是“修复探索型 / 结构修复型探索”的正式 trader；
  - 因此后续任何 `explorer` 调参，都必须同时尊重：
    - `explorer_discovery_v1` 的训练角色定位；
    - `structural_repair_v1` 的正式选股语义；
    - 不能把它简单改回“更躁动、更宽池、更高随机”的纯探索器。

- “24/25 周持续为负”
  - 需要修订。
  - 当前更准确的说法是：`20d` horizon 的 25 个窗口里，`22` 个为负、`1` 个为正、`2` 个缺失；结论仍然偏弱，但不能把缺失窗口算成负。

- “不是 incumbent 太强”
  - 需要修订。
  - 当前更准确的说法是：不是“只有 incumbent 太强”，更主要是 challenger 自身没有打赢；但不能完全抹掉 incumbent 本来就较强这一事实。

- “market_env model_version 不一致直接导致训练失效”
  - 需要修订。
  - 当前能确认的是：`stale_plan_inputs_detected` 会污染治理与解释可信度；
  - 但不能直接把它写死成“训练失败首因”，证据还不够。

### 9.3 不完整之处（需补入本方案）

- 没有把治理门禁单列为正式优先级
  - 需要补。

- 没有明确 `stage_fit` 只是解释层，不会自动缩仓
  - 需要补。

- 没有区分 `explorer` 的“结构修复型探索”与“纯探索型 trader”
  - 需要补。
  - 否则后续很容易把 `explorer` 调参方向带偏，造成与当前项目正式契约冲突。

- 没有明确云端反馈当前 `provider_response_parse_failed`
  - 需要补，避免误把云端结论当正式依据。

- 没有给出固定测试回归清单和安全删除纪律
  - 需要补，本方案已补齐。

- 没有把“per-trader 不同 seed / 不同换手惩罚 / 费后收益优先选优”写成明确实施项
  - 需要补。
  - 否则容易只停留在“多跑几轮看看”，但没有真正增强去同质化与真实赚钱约束。

### 9.4 对 `123456.txt` 的总体结论

- 是否属实
  - 大方向属实，尤其是“上游偏弱 + 同质化 + 单 seed 证据不足 + 需要两段式筛选”这几条。

- 是否准确
  - 部分准确，部分表述过猛。

- 是否完整
  - 不完整，缺治理闭环、测试回归、云端反馈边界、清理纪律。

- 是否值得借鉴
  - 值得借鉴，已吸收到本方案；但已把过度绝对化表述改成了更稳的项目口径。
  - 其中关于 `explorer` 的“纯探索型”理解不应直接吸收，后续实现必须以当前正式角色契约为准。

## 10）工作阶段与工作项

### 阶段 P0：事实冻结与实施边界收口

- 阶段目标
  - 先统一“现在到底哪里出了问题、正式口径看什么、哪些说法不能写过头”。

- 工作项
  - `[已完成]` 固化昨晚训练的正式事实与 4 类问题优先级。
  - `[已完成]` 评估并吸收 `123456.txt`，同时修正其中不准确表述。
  - `[已完成]` 记录 SSOT、测试口径、清理纪律，避免后续多人各写一套。

### 阶段 P1：训练目标与正式赚钱目标对齐

- 阶段目标
  - 让高预算前筛选与训练后复盘优先参考 `profitability_after_fee`、`offline_eval`、`promotion_evidence`，减少“训练里好看、正式里不赚钱”。

- 工作项
  - `[待开始]` 审计“周度正式训练 / 高预算训练”是否都通过同一套 compare / best-so-far / repeat 逻辑选优，禁止一边修了、另一边漏掉。
  - `[待开始]` 审计高预算 shortlist / best-so-far 选择时，是否优先按 `profitability_after_fee` 而不是 `profitability_mean`。
  - `[待开始]` 为训练后报告补一段“训练指标 vs 正式赚钱指标”的对照摘要。
  - `[待开始]` 增补回归测试，锁住“费后收益优先”的口径。

### 阶段 P2：上游选股质量修复（快检只做止损）

- 阶段目标
  - 先把选股主链修到“候选池至少不是系统性拖后腿”，再决定值不值得开高预算训练。

- 工作项
  - `[进行中]` 训练前增加最近 `4` 周 / `12` 周选股质量快检读板，用作“是否继续烧 RL”的止损判断，不当作根治方案本身。
  - `[已完成]` 固化“先 live 候选质量、再 training_manifest 组级解释、最后 selector 重训/adopt”的修复顺序，禁止只加门禁不修选股。
  - `[已完成]` 明确低风险修法：优先基于 `training_manifest` 来源生成 `feature_group_ic` 与 `stock_selection_factor_governance`，对持续 `degrade_watch` 的特征组做显式降级/收口候选，再进入 selector 重训与 adopt。
  - `[已完成]` 细化版第一轮重跑（排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`）已结束，`job_id=selector_quality_repair__moe_train_20260413_141729`，4 个 trader 全部重训成功。
  - `[已完成]` 确认本轮细化版第一轮无 ETA；当前进入结果分析而非继续等待。
  - `[已完成]` 确认本轮启用 `repair_soft_drop` 后，`amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 因覆盖率为 `0.0` 被软剔除，避免修复实验被训练前门禁误伤。
  - `[已完成]` 对照第一轮旧版 `114711` 与细化版 `141729`：4 个 trader 的关键质量指标几乎不变，说明这 5 个弱因子此前对当前训练结果几乎没有形成有效增量，下一步应继续把“真正拖后腿的弱组/弱因子”拆得更细，而不是宣称已经修好。
  - `[待开始]` 定义“何时暂停高预算、先修选股”的最小门槛，但只作为止损开关，不替代 selector 修复。
  - `[已完成]` 增补选股质量契约 / 摘要测试，防止后续字段回归。
  - `[已完成]` 补“当前弱组/保留组注册表边界”契约测试，防止未来误把弱组修法、候选状态或默认启用关系改乱。
  - `[待开始]` 三轮因子组对照完成后，补一个“最近 3 次成功 LGBM 对照索引”长期机制；该索引只服务因子筛选 / 修复复盘，不替代正式 LGBM 训练产物、不生成第二套正式训练总表。
  - `[待开始]` 三轮因子组对照完成后，进入 `per-trader` 特征输入设计；目标是跑明白“哪组对哪些 trader 真有帮助 / 真有伤害”，逐步从统一输入走向 `feature_scope_by_trader`。
  - `[待开始]` 为 `feature_scope_by_trader` 补版本留痕与消费者透传字段，确保下游明确知道：当前 selector 是给哪个 trader 用、实际吃了哪些因子组 / 因子。

### 阶段 P3：去同质化与多 seed 诊断

- 阶段目标
  - 不再让 4 个 trader 在同一条路上浪费 4 倍算力。

- 工作项
  - `[待开始]` 先审计当前 `training_schedule` 已有的 per-trader 差异，禁止把“已有差异化”误判成“完全同配置”后重置覆盖。
  - `[待开始]` 设计小预算多 seed 筛选流程。
  - `[待开始]` 明确 `new_pool` 正式评估 + `same_pool` 诊断控制变量的组合方式。
  - `[待开始]` 为 per-trader seed / `ent_coef` / `turnover_penalty_coef` / 候选采样差异化定义最小配置集，但必须遵守当前 `stable/trend/opportunistic/explorer` 角色契约，尤其不得把 `explorer` 调回“纯探索宽撒网”旧语义。
  - `[待开始]` 增补 P1 facts 与 batch summary 的回归测试，锁住 `cross_seed` 与 `stage_fit` 解释口径。

### 阶段 P3.5：4 trader 赚钱风格画像与渐进式奖惩校准

- 阶段目标
  - 先把 4 个 trader“各自该赚哪类钱、绝不能靠哪类钱冒险”讲清楚，再小步调整奖惩与训练参数，避免把 4 种风格混成一个模型。

- 工作项
  - `[待开始]` 固化 4 个 trader 的赚钱风格画像卡：`stable / trend / opportunistic / explorer` 各自补齐“目标赚钱来源 / 禁止赚钱方式 / 典型持股节奏 / 典型失败样式”。
  - `[待开始]` 明确 `explorer` 的正式画像是“修复探索型 / 结构修复型探索”，不是“纯探索型”；后续任何文档、读板、参数设计都不得写回旧语义。
  - `[待开始]` 先脱离项目，整理成熟交易风格的人话画像：稳健质量持有、趋势跟随、机会催化交易、结构修复/反转确认；只吸收能帮助真钱交易的共性，不照搬教科书术语。
  - `[待开始]` 基于当前统一 reward 主体，整理每个 trader 可小步微调的参数旋钮：`ent_coef`、`turnover_penalty_coef`、`risk_pressure_reward_scale`、`holding_count_penalty_coef`、`invalid_action_penalty` 等，禁止一上来大改 reward 主体。
  - `[待开始]` 设计按 trader 分开的 `reward_candidate / shadow` 小步实验：先做离线对照与读板，不直接覆盖正式 reward。
  - `[待开始]` 让风格画像和上游选股修复联动：后续 `feature_scope_by_trader` 必须回答“哪些股票/因子适合哪个 trader 去赚”，而不是只做统一题库。
  - `[待开始]` 为风格画像与奖惩校准补最小回归测试 / 报告字段，锁住“角色身份、关键参数快照、实验状态、结果对照”。

### 阶段 P4：执行约束与治理闭环

- 阶段目标
  - 让“训练能做出来的动作”和“正式能落地成交的动作”更接近，并保证计划输入新鲜、治理结果完整。

- 工作项
  - `[待开始]` 固化边界动作、拒单原因、部分成交的训练后复盘摘要。
  - `[待开始]` 修复 / 收口 `stale_plan_inputs` 的训练后自动检查。
  - `[已完成]` 根治 `market_env` 版本不一致：统一以 `runtime_data/market_env_daily_facts_last.json::model_version_id` 作为唯一运行时版本真值，修正计划写盘与运行时证据都错误回落到 `v1.0` 的路径。
  - `[待开始]` 在根治完成后，再为正式训练与高预算训练增加同一套“自动刷新优先，失败才 fail-fast”的兜底策略，避免训练输入与实际推理环境版本错位。
  - `[已完成]` 为 `market_env` 版本真值补最小定向回归测试，锁住“加载 active 模型后不再回落成 `v1.0`”与“计划元数据优先写 pointer `model_version_id`”。

## 10.1）训练主链统一原则（新增，防后续遗漏）

- 我们想做什么（目标）
  - 确保周度正式训练和临时高预算训练永远是“同一套训练方法，不同训练预算”。

- 为什么要做（贴近炒股赚钱）
  - 如果两条训练入口后面各自长出不同的选优、repeat、比较或治理逻辑，就会出现“周训结论”和“高预算结论”互相打架，最后没人知道真钱该信哪套。

- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - 是否仍然统一走 `run_rl_training_from_schedule.py -> rl_training_runtime.py`；
    - 是否训练优选逻辑只维护一套；
    - 是否同一项训练修订同时覆盖周训与高预算入口。

- 当前结构
  - `run_rl_training_from_schedule.py`：统一编排外壳，负责 schedule、repeat、formal batch、训练后附加动作；
  - `run_rl_high_budget_training.py`：预算外壳，只负责把高预算参数覆盖到统一入口；
  - `rl_training_runtime.py`：真实训练主链。

- 目标结构
  - 任何和“训练业务语义”有关的修订，都优先落在：
    - `run_rl_training_from_schedule.py`
    - `rl_training_runtime.py`
  - 任何和“临时高预算参数口径”有关的修订，才允许落在：
    - `run_rl_high_budget_training.py`

- 禁止事项
  - 禁止在 `run_rl_high_budget_training.py` 里长出第二套：
    - repeat 语义
    - best-so-far 选优规则
    - compare 评分逻辑
    - 正式治理门禁
  - 禁止出现“周训修了，长训没修”或“长训修了，周训没修”的双轨行为差异。

## 10.2）上游选股质量低风险修法（修选股为主，门禁为辅）

- 当前工作状态（2026-04-13）
  - `[已完成]` `market_env` 根治后的正式链路已可继续复用，不需要为 `10.2` 另起 selector 主链。
  - `[已完成]` 已补“选股修复编排入口 + repair 报告 + UI/人工审核提示”的实施方案与正式入口文档。
  - `[已完成]` 已基于 `runtime_data/stock_selector_quality_repair_last.json` 锁定当前优先弱组：`stock_behavior_daily_frame`、`fundamental_snapshot`、`sector_feature_provider`。
  - `[已完成]` 已基于特征注册表锁定当前保留观察组：`fina_indicator_pit_provider`、`stock_daily_state`、`margin_snapshot`。
  - `[已完成]` 已给现有 selector 重训主链补“可选排除弱组/特征”的 one-out / shrink 外壳参数，默认正式训练行为不变。
  - `[进行中]` 进入“发现弱 -> 定位弱组 -> 重训 selector -> adopt 新版本”的最小闭环实现。
  - `[待完成]` 仅在新 selector 证据改善后，再恢复周度 / 高预算 RL 持续使用新题库。
  - `[待开始]` 三轮因子组对照结束后，固化“最近 3 次成功 LGBM 对照索引”。
  - `[待开始]` 三轮因子组对照结束后，进入 `per-trader feature_scope_by_trader` 设计与版本透传实现。

- 推荐方案（最省心）
  - 先修选股，不先堆 RL；
  - 快检门禁只负责止损，真正根治靠“现有质量资产 -> 组级定位 -> selector 重训/adopt”这条主线。

- 现状事实（当前已知）
  - `promotion_evidence_last.json` 的 `profitability_gate` 已明确提示：
    - `20d/60d` 维度最近窗口里，候选组合相对等权长期偏弱；
    - 这说明 RL 面前的题目本身就不够优。
  - `runtime_data/stock_selection_quality_last.json` 当前能回答“最近 live 候选排序有没有用”；
  - `runtime_data/stock_selection_factor_governance_last.json` 当前明确写着：
    - 它是“只读证据层”，不是自动删因子裁决器；
    - 所以它可以拿来定位，不应该被误写成“自动修复已经存在”。

- 低风险动作
  - 第一步：训练前固定读取最近 `4/12` 周 live 候选质量：
    - `profitability_gate.by_horizon[*].mean_cand_minus_eq_ret`
    - `stock_selection_quality_last.json::topk_quality_by_horizon`
    - 作用：只判断“现在继续烧 RL 值不值”。
  - 第二步：若 live 候选持续偏弱，不是只暂停训练，而是立刻进入 selector 修复：
    - 用 `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source training_manifest"` 生成训练域全特征快照；
    - 读取 `runtime_data/stock_selection_factor_governance_last.json` 的 `readonly_governance_code / advice`；
    - 优先处理持续 `degrade_watch` 的特征组，而不是重写整套 selector。
  - 第三步：基于已有主链做低风险显式修法：
    - 只对已被只读证据连续指向偏弱的特征组做“降级 / 收口 / 退出默认启用候选”；
    - 然后走现有 `zservices/training/lgbm_training_runtime.py` 重训；
    - 再走现有 `tools/adopt_stock_selector_lgbm_candidate.py` / registry adopt；
    - 最后重新看 `profitability_gate` 和 `stock_selection_quality` 是否回升，再决定是否恢复高预算 RL。
  - 第四步：只有当修复还没完成、但训练窗口又临近时，门禁才负责止损：
    - 暂停高预算训练；
    - 避免继续把算力烧在弱候选池上。

- 当前弱组修订理由（2026-04-13 新增）
  - 我们想做什么（目标）
    - 把“到底是哪组因子更像在拖后腿、该怎么先修”写清楚，避免后面大家各改各的。
  - 为什么要做（贴近炒股赚钱）
    - 现在不是所有因子都差；如果一刀切关掉整组，容易把还能赚钱的线索一起删掉，反而让选股更弱。
  - 做完如何判断有没有用（验收）
    - 看弱组缩口后的新 selector，是否在 `stock_selection_quality` 与 `promotion_evidence` 两边一起改善，而不是只在单个离线指标上变好。

- 当前弱组与建议修法
  - `stock_behavior_daily_frame`
    - 当前事实：
      - `repair_last` 显示它是当前负向最强的弱组，`avg_rank_ic_mean=-0.1256`、`avg_ic_ir=-2.1005`；
      - 注册表里它有 `8` 个默认启用且 `active` 的日频股性特征；
      - 该组当前 `readiness_status=partial`（人话：最近窗口够用，但全历史/稳定性仍不是最扎实）。
    - 修订理由：
      - 这组信号偏短、偏躁，最容易在训练里显得“很会抓波动”，但真钱里容易变成追噪声；
      - 负向幅度最大，所以应当作为 selector 修复的第一优先。
    - 推荐修法（最省心）：
      - 先不整组硬删；
      - 先在现有主链里做 provider 级 one-out / shrink 对照重训（人话：分别试“保留全组 / 收口子集 / 临时退出整组”，看哪种真钱证据最好）；
      - 若 shrink 版本优于全组版本，再把高噪声子特征从默认启用里退出。
    - 备选方案（更强但更复杂）：
      - 把该组拆成“风险边界类”与“情绪躁动类”两个子组，再分别治理；
      - 代价是要补新的组级契约和更多回归测试。
  - `fundamental_snapshot`
    - 当前事实：
      - `repair_last` 显示它持续为负，`avg_rank_ic_mean=-0.0702`、`avg_ic_ir=-1.0359`；
      - 注册表里它有 `7` 个默认启用且 `active` 的估值/规模/换手类特征。
    - 修订理由：
      - 这组更像“慢变量”（人话：变化慢的基本面/估值标签），如果直接拿来服务短窗口排序，容易出现当前阶段不灵但还没坏到该整组删除的情况；
      - 所以这里更适合先做“收口与复核”，不适合直接暴力下线。
    - 推荐修法（最省心）：
      - 先做 provider one-out 对照；
      - 若去掉该组后 live / promotion 证据同时改善，再把它从默认启用改成候选观察；
      - 若只在训练域改善、live 不改善，则不做正式切换。
    - 备选方案（更强但更复杂）：
      - 再拆“估值类”与“市值/换手类”做细分重训；
      - 代价是要扩充训练域诊断粒度，工作量明显更大。
  - `sector_feature_provider`
    - 当前事实：
      - `repair_last` 显示它偏弱，但负向程度弱于前两组，`avg_rank_ic_mean=-0.0267`、`avg_ic_ir=-0.2140`；
      - 注册表里它本来就是混合状态：`5` 个 `active`、`3` 个 `candidate`、`2` 个 `deprecated`。
    - 修订理由：
      - 这组不能按“整个板块因子都不行”理解；
      - 更可能是“正式保留的少数资金流特征还能看，但候选/历史兼容字段绝不能被误带回主链”。
    - 推荐修法（最省心）：
      - 继续守住当前注册表边界：`deprecated/candidate` 不进入正式默认主链；
      - 仅对现有 `active` 板块资金流特征做 one-out 对照，不扩大板块特征家族。
    - 备选方案（更强但更复杂）：
      - 等 sector 历史源补齐后，再重开更完整的板块特征家族；
      - 在此之前不建议为了追求更高分而把研究态字段重新默认启用。

- 当前保留观察组（不要误伤）
  - `fina_indicator_pit_provider`
    - 当前事实：`avg_rank_ic_mean=0.0605`、`avg_ic_ir=1.1429`，当前是相对偏强组。
    - 处理原则：先保留，不要因为“想快点修 selector”把还能赚钱的基本面线索一起删掉。
  - `stock_daily_state`
    - 当前事实：`avg_rank_ic_mean=0.0341`、`avg_ic_ir=1.3264`，当前是最稳的保留组之一。
    - 处理原则：把它当成对照底板（人话：做 A/B 对比时的主心骨），不要轻易改默认启用。
  - `margin_snapshot`
    - 当前事实：`avg_rank_ic_mean=0.0252`、`avg_ic_ir=0.7678`，虽然样本少，但当前方向偏正。
    - 处理原则：先观察，不主动扩大家族，也不轻易移除。

- 本节新增后的实施顺序（写死，防脑裂）
  - 第一步：继续读取 live 候选质量，确认“现在值不值得开 RL”；
  - 第二步：按 `stock_behavior_daily_frame -> fundamental_snapshot -> sector_feature_provider` 的顺序做 one-out / shrink 对照重训；
  - 第三步：只要新 selector 没能在 `live + promotion` 双证据同时改善，就不 adopt；
  - 第四步：只有双证据改善后，才恢复周度 / 高预算 RL 使用新题库。
  - 第五步：三轮因子组对照结束后，补“最近 3 次成功 LGBM 对照索引”，作为长期复盘机制保留。
  - 第六步：在三轮证据基础上，再进入 `per-trader feature_scope_by_trader` 设计；禁止在根因未跑明白前直接把 selector 拆成 4 套大分叉。

- 当前三轮执行状态（2026-04-13 14:05，北京时间）
  - `[已完成]` 第一轮：`stock_behavior_daily_frame` 整组 one-out 已完成。
    - 结果摘要：训练成功，但不适合直接 adopt；说明“股性组确实偏弱”，但“整组砍掉股性”不是最终答案。
    - 关键证据：
      - `runtime_data/stock_selector_quality_repair_history/2026-04-13__selector_quality_repair__20260413T034709Z.json`
      - `runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260413_114711.json`
  - `[已完成]` 第二轮：`fundamental_snapshot` 整组 one-out 已完成。
    - 结果摘要：4 个 trader 全部训练失败，不能 adopt；但失败根因不是“基本面因子必需”，而是剩余 `stock_behavior` 活跃因子覆盖率为 `0.0`，被正式覆盖率硬门提前拦下。
    - 关键证据：
      - `runtime_data/stock_selector_quality_repair_last.json`
      - `runtime_data/tmp/selector_quality_repair/fundamental_one_out_20260413_scheduler.log`
      - `runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260413_125236.json`
  - `[已完成]` 第三轮：`stock_behavior_daily_frame` 组内 shrink（首次实验）已完成。
    - 本轮目标：不再整组删除股性，而是只排除更像高噪声的少数股性子特征，保留更像边界/骨架的部分信号。
    - 本轮实际排除：
      - `gap_up_freq_20d`
      - `long_upper_shadow_freq_20d`
      - `long_lower_shadow_freq_20d`
      - `turnover_spike_freq_20d`
      - `return_skew_20d`
    - 结果摘要：
      - 本轮同样没有形成可 adopt 版本；
      - 失败根因不是 shrink 思路错误，而是保留下来的 `amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 仍然覆盖率为 `0.0`，继续触发正式覆盖率硬门。
    - 关键证据：
      - `runtime_data/tmp/selector_quality_repair/stock_behavior_shrink_20260413_scheduler.log`
      - `runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260413_132856.json`

- 当前新增修订（2026-04-13 14:05，北京时间）
  - `[已完成]` 已把“正式覆盖率硬门”与“selector 修复实验”解耦：
    - 正式周度 / 正式 LGBM 训练仍默认 `strict`（人话：正式版本必须保证活跃因子真的有数据）；
    - `run_stock_selector_quality_repair.py` 默认改为 `repair_soft_drop`（人话：实验里如果某些活跃新增因子当前全空，就先自动剔除并留痕，不再把整个实验直接卡死）。
  - `[已完成]` 已把新门模式写入训练留痕：
    - `training_parameter_snapshot.new_feature_coverage_gate_mode`
    - `data_quality.gate_mode / soft_dropped_features`
  - `[待开始]` 重新进入“第一轮细化版”：
    - 不再把第一轮理解成“整组删股性后直接看 adopt”；
    - 改成“去掉真正弱/高噪声因子，保留有用因子”的细化阶段；
    - 在实验链路解耦后，重跑 `stock_behavior_daily_frame` shrink，对比真实收益相关证据。

- 三轮后的固定待办（不能忘）
  - 我们想做什么（目标）
    - 把“最近 3 次成功 LGBM 因子对照结果”长期保留下来，并开始把不同 trader 的 selector 输入做成可追溯的差异化范围。
  - 为什么要做（贴近炒股赚钱）
    - 如果没有最近三轮对照索引，后面很难回答“这次真钱改善到底来自哪组因子修法”；如果没有 `feature_scope_by_trader`，4 个 trader 长期更容易吃同一套题目、学成越来越像。
  - 做完如何判断有没有用（验收）
    - 至少同时满足：
      - 能直接看到最近 3 次成功 LGBM 因子对照的 `manifest / 参数 / 排除因子组 / 结果摘要`；
      - 新 selector 版本元数据里能明确读到 `feature_scope_by_trader`；
      - 下游消费者能把 `selector_version_id + feature_scope_by_trader` 一路透传到候选生成 / 计划链路中。

- 为什么低风险
  - 这是先用现有 SSOT 证据定位“哪组因子在拖后腿”，再走现有 selector 重训 / adopt 主链；
  - 不需要新建第二套选股系统；
  - 不会为了让 RL 好看而把正式股票池偷偷缩成容易赢的作弊范围。

- 验收标准
  - 我们想做什么（目标）
    - 让 RL 面前的候选池先恢复基本赚钱能力，而不是只会被门禁拦住。
  - 为什么要做（贴近炒股赚钱）
    - 候选池长期跑输等权时，RL 再会调仓，也只是从一堆差题里挑相对不差的，真钱依然难赚。
  - 做完如何判断有没有用（验收）
    - 至少同时看到：
      - `profitability_gate` 不再长期 `fail`；
      - `mean_cand_minus_eq_ret` 不再系统性为负；
      - 重新 adopt 的 selector 在 live 候选质量与正式赚钱证据里同步改善。

- 不建议本期直接做的事
  - 不建议立刻重做整套选股模型；
  - 不建议引入未经正式契约落盘的新特征组；
  - 不建议为了让 RL 好看，去缩股票池到“更容易赢”的作弊范围。

## 10.3）market_env 版本一致性修法（根治为主，fail-fast 为辅）

- 当前判断
  - 这个问题目前是“已被发现、已能诊断”，但还不能算“已经彻底合理解决”；
  - 单纯开训前阻断只能止损，不能算根治。

- 已有基础
  - 训练侧已经会落盘 `market_env_model_version_id`；
  - 正式赚钱评估侧已经能产出 `plan_input_consistency_window_end`，发现 `stale_plan_inputs_detected`。

- 已定位的根因（这轮新增写死）
  - 真正的运行时版本真值，应该是：
    - `runtime_data/market_env_daily_facts_last.json::model_version_id`
  - 目前不一致不是“模型天然会飘”，而是两个实现点把“语义版本”和“具体产物版本”混用了：
    - `zservices/market_env/market_env_judge_service.py`
      - `ServiceConfig.model_version` 默认是 `v1.0`；
      - `load_model(..., version=...)` 当前没有把传入的真实 `version_id` 回写到 `self.config.model_version`；
      - 结果：一旦走 `recomputed_runtime` 路径，输出里的 `model_version` 可能仍是默认 `v1.0`。
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
      - `_load_market_env_plan_metadata(...)` 当前优先使用 `market_env_evidence.model_version`；
      - 只有 evidence 没给值时，才退回 pointer 的 `model_version_id`；
      - 结果：计划文件把旧的 `v1.0` 写进 `plan_metadata.market_env.model_version`，从而在 offline eval 阶段被判成 stale。

- 应该用哪个版本
  - 用真实运行时产物版本：
    - `model_version_id`
  - 不该用服务默认语义标签：
    - `v1.0`
  - 人话：
    - `v1.0` 更像“这一家模型的老名字”；
    - `kmeans_transformer_20260412_034009_e8fac2d9_8c99e26c` 才是“这次实际在用的那一个具体模型”。

- 根治方案（推荐，最省心）
  - 第一层：修正版本真值写入
    - `MarketEnvJudgeService.load_model(..., version=...)` 必须把真实 `version_id` 写回服务实例；
    - 任何运行时 evidence 若输出 `model_version`，都必须等于真实 `model_version_id`，不能再回到默认 `v1.0`。
  - 第二层：修正计划元数据取值优先级
    - 计划写盘优先读取 pointer 的 `model_version_id`；
    - 只有 pointer 缺失时，才允许退回 evidence；
    - 不能再让 `v1.0` 抢在前面覆盖真实版本。
  - 第三层：统一训练 / 评估 / 计划的比较口径
    - 一致性检查统一比较：
      - `plan_metadata.market_env.model_version`
      - `runtime_data/market_env_daily_facts_last.json::model_version_id`
      - 训练产物中的 `market_env_model_version_id`
    - 三者必须比较同一语义：真实产物版本。
  - 第四层：最后再加自动刷新 + fail-fast 兜底
    - 开训前若 plan 落后于 active pointer：
      - 优先自动刷新 plan / metadata；
      - 刷新失败才 fail-fast 阻断。
    - 这样阻断只是兜底，不再承担根治职责。

- 统一要求
  - 这套检查必须同时作用于：
    - 周度正式训练
    - 临时高预算训练
  - 不允许一边检查、一边放过。

- 契约与测试
  - 后续编码阶段必须补的文件
    - `zservices/market_env/market_env_judge_service.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
    - `tests/unit/zservices/test_trading_plan_generation_evidence.py`
    - `tests/unit/zservices/test_trading_plan_market_env_daily_facts.py`
    - `tests/unit/zservices/test_trading_plan_offline_eval_weekly_dedupe.py`
  - 必须锁住的回归
    - 加载 active 模型后，运行时 evidence 输出的版本不能再回落成 `v1.0`；
    - 计划元数据优先写入 pointer 的 `model_version_id`；
    - 周训与高预算训练都消费同一套 `market_env` 一致性检查。

- 为什么这才算“合理解决”
  - 我们想做什么（目标）
    - 让训练、计划、正式评估看到的是同一版市场环境模型，而不是一边叫真实版本、一边还写旧标签。
  - 为什么要做（贴近炒股赚钱）
    - 如果训练学的是 A 版本市场环境，正式评估却按 B 版本核对，系统会把“本来同一套事实”误判成不一致，真钱侧会频繁阻断或误读策略能力。
  - 做完如何判断有没有用（验收）
    - 至少同时满足：
      - `plan_input_consistency_window_end.status != stale`；
      - `plan_metadata.market_env.model_version` 等于 pointer 的 `model_version_id`；
      - 周训与高预算训练前都不再因为这类伪不一致重复中断。

## 10.4）4 trader 赚钱风格画像与渐进式奖惩校准（新增）

- 我们想做什么（目标）
  - 先把 `stable / trend / opportunistic / explorer` 这 4 个 trader 的赚钱风格画像写清楚，再基于画像做小步奖惩和参数校准，让 RL 学的是“明确风格里的赚钱方法”，不是“4 个名字不同、实质很像的模型”。

- 为什么要做（贴近炒股赚钱）
  - 如果风格画像不清楚，RL 就容易把 4 个 trader 都学成“差不多会买卖的一类人”，最后算力花了很多，但真钱账户里看不到真正分工。
  - 如果一上来大改 reward 主体，容易把原本还能用的训练稳定性打散；更稳的做法是先保留统一赚钱主线，再按 trader 调整“鼓励什么、约束什么”的旋钮。
  - `explorer` 这条线如果继续被误写成“纯探索型”，就会很容易重新走回“宽撒网乱试、追高或接飞刀”的旧路，和当前正式契约冲突。

- 做完如何判断有没有用（验收）
  - 至少同时看 4 类指标：
    - `rl_training_homogeneity`：4 个 trader 的 `action_rates_cosine`、`symbols_traded_jaccard` 下降，说明角色更分工；
    - `offline_eval / promotion_evidence`：费后收益、回撤、换手、晋级证据改善；
    - `stock_selection_quality / feature_scope_by_trader`：不同 trader 真正开始吃不同股票/不同特征；
    - 风格读板：每个 trader 的 `role_identity / reward_knob_snapshot / candidate_experiment_status` 可读、可解释。

- 现状事实（当前已知）
  - 当前 4 个 trader 虽然已有部分差异化参数，但从同质化结果看，差异仍不足以让它们形成清晰分工。
  - 当前更需要的是“先把角色定义说清楚”，而不是直接把 reward 公式完全推倒重写。
  - 细化版第一轮重跑已经证明：只去掉一批弱因子，不会自动把 trader 风格拉开；风格画像、上游题库、奖惩校准必须一起看。

- 4 个 trader 的赚钱风格画像（人话版）
  - `stable`
    - 想赚什么钱：赚“质量更稳、回撤更小、能多拿几天也不容易崩”的钱。
    - 不该怎么赚：不该靠高频乱切、追短期噪声、冒很大的回撤去换一点收益。
    - 训练更该鼓励：费后稳定盈利、低回撤、低无效换手、持有中期仍有效的票。
    - 训练更该惩罚：为了抢短线而频繁换手、回撤过深、质量变坏后还死扛。
  - `trend`
    - 想赚什么钱：赚“趋势已经形成并继续延续”的钱，核心不是猜底，而是跟对方向后尽量吃到一段。
    - 不该怎么赚：不该逆趋势抢反弹，也不该看到一点波动就过早下车。
    - 训练更该鼓励：趋势确认后继续持有、让盈利单多跑、趋势失效时及时收手。
    - 训练更该惩罚：假突破追高、趋势还在却过早卖掉、逆趋势硬做。
  - `opportunistic`
    - 想赚什么钱：赚“高确定性催化/错价窗口”的钱，宁可少出手，也要挑更像样的机会。
    - 不该怎么赚：不该到处乱试，不该为了提高交易数去做低把握机会。
    - 训练更该鼓励：高确定度机会出手、出手后较快兑现、费后收益明显为正。
    - 训练更该惩罚：乱出手、乱出手后又亏钱、弱信号硬上、换手很高但没赚到钱。
  - `explorer`
    - 想赚什么钱：赚“从没人信到开始有人信”的结构修复钱，比如超跌后出现修复确认、错杀后开始回流、弱转强但还没进入高位拥挤。
    - 不该怎么赚：不该把“跌很多”直接当便宜，不该去接还在下坠的刀，也不该为了探索而扩大成超宽池乱试。
    - 训练更该鼓励：修复确认、反转信号增强、先承受小波动但后面修复成功并赚钱的交易。
    - 训练更该惩罚：纯抄底、修复没确认就乱上、弱修复失败后继续死扛。

- 脱离项目看，4 类成熟交易风格更该关注什么
  - `stable` 更关注：质量、持续性、回撤控制、少犯错。
  - `trend` 更关注：趋势强度、趋势延续、不要过早下车、止损要干脆。
  - `opportunistic` 更关注：信号质量、风险收益比、机会窗口是否真的清晰。
  - `explorer` 更关注：超跌/错杀后的修复确认、量价回暖、反转不是假动作。

- 结合项目，奖惩与参数怎么小步调整（推荐方案）
  - 第一层：先保留统一 reward 主体
    - 继续以 `log_return_net_fee`（费后净收益）为主体，不先推倒重建。
  - 第二层：先调旋钮，不先大改公式
    - `stable`：优先更高的换手惩罚、更强的风险压力约束、更低探索强度；
    - `trend`：保持中等探索，重点保护“趋势仍在时别过早卖掉”；
    - `opportunistic`：适度提高出手门槛，对“高换手但没赚到钱”加重惩罚；
    - `explorer`：不是简单拉高 `ent_coef`，而是让“修复确认后出手、失败修复少碰”更有奖励差。
  - 第三层：只在候选实验里加 trader 专属奖惩
    - 先放到 `reward_candidate / shadow experiment`；
    - 先看离线回放与正式读板；
    - 只有读板证据改善，才考虑进入正式默认。
  - 第四层：和上游题库一起联动
    - 若某 trader 应该吃的股票本来就没进候选池，只改 reward 不够；
    - 所以后续必须与 `feature_scope_by_trader` 联动，回答“这个 trader 该看哪些票、哪些因子”。

- 不推荐方案（备选但更复杂）
  - 直接为 4 个 trader 各做一整套完全独立的 reward 主体和训练框架。
  - 不推荐原因：当前证据还不足以支撑一次性拆成 4 套完整体系，容易把系统复杂度先做爆，再把验证难度拉高。

- 停止条件
  - 当以下 3 件事同时成立后，本阶段可收口：
    - 4 个 trader 的风格画像卡已写入正式文档并经过项目口径校对；
    - 至少完成 1 轮按 trader 分开的 `reward_candidate / shadow` 对照；
    - 结果能在 `offline_eval / promotion_evidence / homogeneity` 上看到方向正确的改善，而不是只在训练曲线里好看。

### 阶段 P5：安全清理

- 阶段目标
  - 在不影响正式链路的前提下，清掉真正废弃的脚本 / 文档 / 旁路逻辑，避免仓库继续变脏。

- 工作项
  - `[待开始]` 先列“候选废弃清单”，不得未调研即删。
  - `[待开始]` 核查 README、docs、tests、代码引用是否已完全迁移。
  - `[待开始]` 仅对已替代且已被测试覆盖的对象执行安全删除。

## 11）停止条件

- 本轮方案完成，不等于 RL 已经变强。
- 只有同时满足以下条件，才算本轮 fix-rl-3 主线阶段性完成：
  - 至少 1 个 trader 在正式口径下重新出现可晋级证据；
  - `cross_seed` 不再长期缺证据；
  - 同质化明显下降；
  - 上游选股质量快检已接入高预算前流程；
  - 治理与计划输入新鲜度不再频繁阻断正式判断。
