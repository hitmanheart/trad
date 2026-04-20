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
  - 本轮最优先修 6 类问题：
    - 训练目标与正式赚钱裁决目标对齐
    - 角色身份 SSOT 统一与分工门禁硬化
    - 上游选股质量修复（快检只做止损）
    - 去同质化与多 seed 诊断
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
    - 训练角色契约：`explorer_repair_v1`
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

- 角色身份口径（当前存在分叉风险，需在后续阶段统一）
  - `docs/howto/rl_role_contracts_and_style_divergence.md`
  - `zservices/trading/trader_universe_policy.py`
  - `tools/run_rl_training_from_schedule.py`
  - 人话：现在“trader 到底想赚哪种钱”还没有真正做到单一事实源，这本身就是后续训练、候选池、handoff 容易脑裂的风险点。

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

- 第二优先：角色身份 SSOT 统一与分工门禁硬化
  - 人话：先把 4 个 trader 到底各赚什么钱、用什么身份吃什么题目写成一套口径，否则后面所有对比都容易“看起来在改进，实际不是同一件事”。

- 第三优先：上游选股质量修复（快检只做止损）
  - 人话：不是单纯拦住训练，而是先把喂给 RL 的题目修到更值得做，再决定要不要开高预算。

- 第四优先：去同质化与多 seed 诊断
  - 人话：先避免 4 个 trader 花 4 倍算力，却练成几乎同一条赚钱腿。

- 第五优先：执行约束诊断与边界动作收敛
  - 人话：减少“训练里想买，正式里买不到 / 买不全 / 频繁撞边界”。

- 第六优先：治理门禁与计划输入新鲜度闭环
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
    - `explorer_repair_v1` 的训练角色定位；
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

### 9.5 对 `321.txt` 的逐条核查结论（新增，重要）

- 属实且应吸收的发现
  - 角色身份来源目前不止一处
    - 属实。
    - 当前至少散落在：
      - `docs/howto/rl_role_contracts_and_style_divergence.md`
      - `zservices/trading/trader_universe_policy.py`
      - `tools/run_rl_training_from_schedule.py`
    - 价值：这不是文档小瑕疵，而是会直接影响“候选池、训练摘要、handoff 到底在说同一个 trader 还是不同 trader”的事实一致性。
  - `explorer` 训练身份与选股身份存在解释分叉
    - 属实。
    - 当前训练侧仍常见 `explorer_discovery_v1`，而候选池 / 选股语义已经偏 `explorer_repair_v1 / structural_repair_v1`。
    - 价值：必须优先收口，否则后续 reward、LGBM、读板都会围着错身份打转。
  - `opportunistic / explorer` 当前 `compare_score_weights` 相同
    - 已不属实（方案文档这里原先跟着旧结论写错，现已修订）。
    - 当前更准确的说法是：`stable / trend` 仍共享一套偏稳健权重，`opportunistic / explorer` 也共享一套偏进攻权重；问题不是“4 个 trader 完全同权重”，而是“同组 trader 之间是否还需要更细分、以及结果读板里缺少显式审计留痕”。
    - 价值：本轮应补“compare_score_weights 审计留痕”，防止后续窗口再凭旧印象判断。
  - 当前 reward 旋钮虽已区分 trader，但可能量级不足
    - 基本属实，但应定性为“强假设，待证据验证”，不能直接当结论。
    - 价值：应先量化各旋钮相对主体 reward 的真实影响占比，再决定是否需要更大跨度的 `reward_candidate` 候选。
  - `opportunistic` 的 observation 与“事件/催化机会腿”之间存在语义缺口
    - 基本属实。
    - 当前 `d1_observation_v9_sector13` 主要仍是价量 + 板块语义；
    - 价值：后续不能一边不给催化特征，一边又要求它长成成熟事件驱动腿。

- 方向有价值，但不能直接照搬的建议
  - “reward 是当前首要根因”
    - 不能直接照搬。
    - 当前已被正式证据证明的主瓶颈至少还有：
      - 上游 selector 候选质量偏弱；
      - 角色身份 SSOT 不统一；
      - 同质化严重；
      - 治理与正式证据链不够硬。
    - 结论：reward 很重要，但不是当前唯一首因。
  - “直接把 turnover_penalty / risk_pressure 调大一个数量级”
    - 不能直接照搬到正式 baseline。
    - 原因：目前只有方向证据，没有正式赚钱证据；
    - 正确吸收方式：进入 `reward_candidate / shadow` 的大跨度候选梯度实验，不得静默改默认值。
  - “把 trend 的 risk_pressure cap 直接放到 0.50”
    - 不能直接照搬。
    - 原因：当前 formal cap 在契约里写死为 `0.25`；
    - 正确吸收方式：先作为候选研究项，只有在 reward_candidate 链路证明“止损更果断且正式赚钱没恶化”后，才讨论是否改契约。
  - “立刻把 T+1 / 涨停 / 滑点 全部建模进 baseline reward / env”
    - 当前阶段不直接吸收。
    - 原因：这是高复杂度系统工程，会同时动 reward、env、执行、回测口径；
    - 正确吸收方式：保留为长期研究方向，不与当前 `fix-rl-3` 主闭环并行硬上，避免脑裂开发。

- 明确不直接采纳的表述
  - “fix-rl-3 主要是流程修复，几乎没价值”
    - 不采纳。
    - 当前方案已经在：
      - `market_env` 根治
      - selector 公平配对
      - 证据冻结
      - adopt 口径统一
      - 去同质化验收
      上建立了主闭环，这些不是表面流程，而是后续真正赚钱所需的基础设施。
  - “直接重写成分层 reward 大框架”
    - 不采纳。
    - 原因：当前证据还不足以支撑一次性大改正式训练主链；应先做候选研究，再决定是否升级。

- 对 `321.txt` 的总体结论
  - 大方向有价值，尤其是：
    - 角色身份 SSOT 统一
    - 同质化门禁硬化
    - reward 不能只做无效微调
    - opportunistic 的 observation 缺口需要正视
  - 但其部分建议写得过重：
    - 不能把“reward 问题”写成唯一根因；
    - 不能把高复杂执行约束建模直接塞进当前 phase；
    - 不能把候选参数数值直接当正式默认值。
  - 本方案已吸收其中高价值部分，并把高风险部分降级为候选研究项。

### 9.6 对 `111LGBM.txt` / `222LGBM.txt` 的核查结论（新增，重要）

- 我们想做什么（目标）
  - 判断这两份 LGBM 根因文档里，哪些结论已经被代码与当前总表证据支持，哪些只是方向猜测，哪些应立即纳入 `fix-rl-3` 主线。

- 为什么要做（贴近炒股赚钱）
  - 如果当前真正的问题不只是“坏因子太多”，而是“教模型赚钱的方法本身就有偏差”，那继续盲删因子只会慢；先把标签、行业中性化（人话：把行业整体涨跌先减掉，只看行业内相对强弱）、时间衰减（人话：给最近样本更高权重）这几件事诊断清楚，更有机会把股票池修到真正能赚钱。

- 做完如何判断有没有用（验收）
  - 至少能明确回答 3 件事：
    - 当前主要矛盾更偏“标签 / 中性化 / 时间衰减”还是更偏“输入因子本身失效”；
    - 哪些建议只适合做公平配对诊断，不能直接改正式默认值；
    - 下一轮 selector 修复应先做“老师信号修法”还是继续做“因子输入修法”。

- 对 `111LGBM.txt` 的判断
  - 属实且值得吸收
    - `quality_guard_v2 / trend_retention_v2 / asymmetric_offense_v2 / structural_repair_v1` 这些标签族都不是纯收益标签，而是“收益 + 风险/回撤/尾部惩罚”的复合目标。
    - 当前正式训练确实使用：
      - `LGBMRanker`
      - `objective=lambdarank`
      - `industry_neutral_label=True`
      - 默认时间衰减半衰期 `84` 天，权重范围 `0.35~2.00`
    - 当前 `style_fit` 已在 2026-04-19 接入监督式小权重正式排序主分；后续若 selector 产出变化，需要同时查看 LGBM 原始分、style_fit 分和最终分，而不能只看纯 LGBM。
  - 不准确或过度简化
    - “主因就是 Ranker vs Regressor”
      - 不成立。
      - 人话：如果老师给的标签本来就是错的，换成回归老师还是排序老师，都可能继续学错。
    - “直接改成 `LGBMRegressor + 纯收益标签` 是首选方案”
      - 证据不足，当前不能直接写成推荐主解。
      - 正确吸收方式：先做对照诊断，确认问题到底出在标签族 / 中性化，还是更偏输入因子。
    - “加一个预测收益门禁后置过滤就能止血”
      - 不采纳。
      - 人话：不能用一个已经证明还不稳的模型，再去过滤自己的输出。
  - 不完整之处
    - 没覆盖当前已知的 `stock_behavior` 供给断粮假问题；
    - 没覆盖公平配对控制实验、证据冻结、`per-trader feature_scope_by_trader`；
    - 没区分“共享基线修复”和“按 trader 分输入”这两个阶段。

- 对 `222LGBM.txt` 的判断
  - 属实且高价值
    - 比 `111LGBM.txt` 更接近当前真正值得优先验证的根因链。
    - “标签过度工程化”属实，且比“换模型类型”更应优先诊断。
    - “行业中性化可能在当前市场阶段抹掉绝对赚钱方向”属实，且值得做正式对照实验验证。
    - “时间衰减半衰期可能过长，跟不上风格切换”属实，但当前只能算强假设，需通过对照实验确认。
    - “应先做纯收益标签 / 关闭中性化的公平配对诊断，再决定是否继续修因子”这一思路值得吸收。
  - 不准确或写得过猛
    - “当前特征组整体已经反向，模型学到的是反向排序”
      - 这句话写得过头。
      - 证据上，当前 `stock_selection_quality_last.json` 的确显示部分 trader / horizon 为负，但 `stock_selection_factor_governance_last.json` 的组级 rollup 并不是全局一致为负。
      - 人话：现在更像“有些窗口、某些 trader 明显不行”，还不能直接下结论说“全体因子已经全面反着来”。
    - “根因顺序已经确定是 标签 > 中性化 > 特征”
      - 不能写死成唯一顺序。
      - 正确说法应是：这条链路非常值得前置验证，但必须通过公平配对证据确认，不靠推理直接定案。
  - 不完整之处
    - 没把 `stock_behavior` 三因子供给修复的既有事实并进来；
    - 没覆盖当前已落地的公平配对 / 证据冻结 / 共享基线复用；
    - 没明确“per-trader scope 应晚于共享基线与标签域诊断”。

- 总体结论
  - `222LGBM.txt` 比 `111LGBM.txt` 更值得吸收，也比“继续盲删 LGBM 因子”更接近当前高价值方向。
  - 但这不等于“停止因子修复，只做标签修复”。
  - 更稳的项目口径是：
    - 先用公平配对实验验证“标签族 / 行业中性化 / 时间衰减”到底是不是当前共享基线的主矛盾；
    - 再决定共享基线先换老师信号，还是继续改输入因子；
    - 最后才进入 `per-trader feature_scope_by_trader` 的正式 adopt。

### 9.7 对 `333LGBM.txt` 的核查结论（新增，重要）

- 我们想做什么（目标）
  - 判断 `333LGBM.txt` 提出的 `LGBM + raw_return_v1` 方向、风险栏与验收建议，哪些已经被现有代码部分覆盖，哪些值得补进 `fix-rl-3` 当前主线。

- 为什么要做（贴近炒股赚钱）
  - 如果 `L1 raw_return_all` 只是“更直接”，但没有配套体检与稳定性验收，就可能把短期噪音当真钱机会；反过来，如果它能证明“当前复合标签把老师教偏了”，就能更快把 selector 修回真正会赚钱的方向。

- 做完如何判断有没有用（验收）
  - 至少能回答 3 件事：
    - `L1 raw_return_all` 应该被定位成“共享基线诊断起点”还是“正式默认候选”；
    - `333LGBM.txt` 里提到的标签体检、成本约束、分市场稳定性，项目里哪些已覆盖、哪些仍缺；
    - 哪些建议适合立刻纳入 `P3`，哪些只适合做后续备选研究项。

- 属实且值得吸收
  - `LGBMRanker + future return` 方向本身合理，但更适合做第一轮老师信号诊断，不应直接当正式终局方案。
  - `L1 raw_return_all` 的主要优点是：
    - 更直接对准“前排股票未来是否更赚钱”；
    - 更容易判断“当前复合标签是否把老师教偏了”；
    - 更适合做公平配对基线，对照成本低、解释更直观。
  - `L1 raw_return_all` 的主要风险是：
    - 更容易吸入消息冲击、板块轮动、极端样本带来的短期噪音；
    - 更容易把高波动、高换手但不稳定赚钱的票顶到前面；
    - 如果只看单一窗口，容易出现“回测一段好看，换段时间就失效”。
  - `333LGBM.txt` 提到的“成本不能缺席”方向属实，且当前项目并不是完全没覆盖：
    - 现有标签底层 `ret_open_h` 已经扣除了 `commission + slippage`；
    - 当前 selector adopt 口径也已要求继续看 `20d/60d` 真钱指标与 `profitability_gate`，不能只看排序指标。
  - `333LGBM.txt` 提到的“要按市场环境拆开看稳定性”值得吸收，且是当前 `P3` 还缺的一块显式验收。

- 不准确或需要修订的地方
  - “直接上 `raw_return_v1` 就比当前默认标签更先进”
    - 不成立。
    - 人话：它更像“更干净的老师候选”，不是“天然更强的正式答案”。
  - “只要换成更生的收益标签，就更接近真钱”
    - 不能直接成立。
    - 人话：收益标签更直接，但也更容易学到噪音；必须配套看尾部样本、分阶段稳定性和真钱验收。
  - “先把排序指标做高，再说赚钱”
    - 不采纳。
    - 项目正式口径仍应是：先看 `20d/60d` 赚钱证据，再用 `rank_ic / decile_spread` 辅助解释。

- 当前代码已覆盖的部分
  - `raw_return_v1` 并不是“完全不扣成本的裸收益”，底层标签已扣 `commission + slippage`。
  - `industry_neutral_label`、`sample_time_decay`、`market_state_weight` 已有正式参数位与留痕能力。
  - `L1~L4` 共享标签域公平配对入口已经落地，不需要另起第二套 selector 主链。

- 当前仍缺、且值得立刻纳入 `P3` 的高收益项
  - 补“标签分布体检”：
    - 对每轮 `L1~L4` 输出每个 trader 的 `p01 / p50 / p99`、正收益占比、极端尾部占比、行业中性化前后方差变化；
    - 目的：判断 `raw_return_all` 到底是在教更直接的真钱收益，还是被少数极端样本绑架。
  - 补“按市场状态拆开的稳定性验收”：
    - 复用现有 `market_env` / 状态桶，把 `20d/60d topk_avg_return / mean_cand_minus_eq_ret` 按上涨 / 震荡 / 下跌、或至少按现有状态桶拆开；
    - 目的：避免因为某一段行情碰巧走运，就把新标签误 adopt 进正式题库。

- 当前不进入主线的备选项
  - 直接切 `LGBMRegressor`
    - 当前证据不足，不立项。
  - 直接把标签做成复杂分档并同时大改训练框架
    - 当前会显著增加变量数，不利于先判断老师信号到底哪里偏了。

- 总体结论
  - `333LGBM.txt` 的高价值部分，不是“立刻全面切 raw_return 生产化”，而是：
    - 把 `L1 raw_return_all` 明确定位为共享基线老师信号诊断起点；
    - 给 `L1~L4` 补上“标签分布体检 + 分市场稳定性验收”两道保护栏；
    - 继续坚持“先看赚钱，再看排序”的 adopt 纪律。

## 10）工作阶段与工作项

### 阶段执行顺序（唯一口径，后续必须按此顺序推进）

- 我们想做什么（目标）
  - 把 `fix-rl-3` 的工作阶段按真实依赖重排成“从前往后”的唯一执行顺序，避免后续新 AI 或新窗口看到文档后跳着做。

- 为什么要做（贴近炒股赚钱）
  - 如果先做后置阶段、再回头补前置身份/证据/门禁，最直接后果就是：你以为自己在优化赚钱能力，实际却是在不同口径下反复改同一个系统，最后很难知道真钱为什么赚或为什么亏。

- 做完如何判断有没有用（验收）
  - 后续任何实施都应先对照下面顺序判断：前一阶段若未收口，后一阶段最多只允许做方案设计，不允许直接做正式实现或正式换版。

- 唯一执行顺序（写死）
  - `P0`：事实冻结与实施边界收口
  - `P1`：训练目标与正式赚钱目标对齐
  - `P2`：角色身份 SSOT 统一与分工门禁硬化
  - `P3`：上游选股质量修复（共享基线先行，per-trader scope 晚于 P2/P5）
  - `P4`：去同质化与多 seed 诊断
  - `P5`：4 trader 赚钱风格画像与奖惩/observation 候选研究
  - `P6`：执行约束与治理闭环
  - `P7`：安全清理

- 阶段依赖（人话版）
  - `P2` 先于 `P3/P4/P5`
    - 不先统一角色身份，就无法判断“这轮到底是谁在赚什么钱”，也无法判断 selector / reward / 读板里说的是不是同一个 trader。
  - `P3` 先做共享基线修复，再进入 `P5` 的 `per-trader feature_scope`
    - 先确认统一候选题库本身没有系统性拖后腿，再谈“不同 trader 该吃哪些不同题目”。
  - `P4` 与 `P5` 可局部交错，但必须在 `P2` 之后
    - 先有身份，再谈分工，再谈奖惩/observation 候选。
  - `P6` 晚于 `P1~P5`
    - 先把训练目标、题库、角色、候选研究理顺，再统一执行/治理约束更稳。
  - `P7` 永远最后
    - 不允许边探索边删除，避免删掉仍在使用的证据或路径。

### 阶段 P0：事实冻结与实施边界收口

- 阶段目标
  - 先统一“现在到底哪里出了问题、正式口径看什么、哪些说法不能写过头”。

- 工作项
  - `[已完成]` 固化昨晚训练的正式事实与当前主线优先级。
  - `[已完成]` 评估并吸收 `123456.txt`，同时修正其中不准确表述。
  - `[已完成]` 记录 SSOT、测试口径、清理纪律，避免后续多人各写一套。

### 阶段 P1：训练目标与正式赚钱目标对齐

- 阶段目标
  - 让高预算前筛选与训练后复盘优先参考 `profitability_after_fee`、`offline_eval`、`promotion_evidence`，减少“训练里好看、正式里不赚钱”。

- 工作项
- `[已完成]` 审计“周度正式训练 / 高预算训练”是否都通过同一套 compare / best-so-far / repeat 逻辑选优，禁止一边修了、另一边漏掉。
  - 当前结论：`run_rl_high_budget_training.py` 只是生成 schedule 后统一调用 `tools/run_rl_training_from_schedule.py`，未另造 compare / best-so-far 主链。
- `[已完成]` 审计高预算 shortlist / best-so-far 选择时，是否优先按 `profitability_after_fee` 而不是 `profitability_mean`。
  - 当前结论：正式 compare 核心 `_resolve_compare_profitability_metric()` 已优先使用 `profitability_after_fee`，缺失时才回退到 `profitability_mean`。
- `[已完成]` 为训练后报告补一段“训练指标 vs 正式赚钱指标”的对照摘要。
  - 当前状态：高预算报告已新增 `training_vs_live_metric_summary`，固定说明“高预算只是正式训练外壳 + compare_score 费后收益优先 + monthly offline_eval 对照”。
- `[已完成]` 增补回归测试，锁住“费后收益优先”的口径。
  - 当前状态：`tests/unit/test_run_rl_high_budget_training.py` 已通过 Docker 定向验证。

### 阶段 P2：角色身份 SSOT 统一与分工门禁硬化

- 阶段目标
  - 先把 4 个 trader 的“身份定义、候选池语义、训练摘要语义、handoff 语义”统一到一个事实源上，再把“行为太像就不能当 4 条赚钱腿”写成正式门禁。

- 工作项
  - `[已完成]` 审计并收口当前角色身份三处来源：
    - `docs/howto/rl_role_contracts_and_style_divergence.md`
    - `zservices/trading/trader_universe_policy.py`
    - `tools/run_rl_training_from_schedule.py`
    - 目标：角色合同只保留一处正式来源，其余位置只能引用，不得再各写一套。
    - 当前状态（2026-04-15，北京时间）：`docs/howto/rl_role_contracts_and_style_divergence.md` 已写死为唯一正式来源；训练侧 `metadata.role_source` 已固定回指该文档，读板 / handoff / homogeneity summary 不再把代码内部常量写成来源；候选池侧保留语义映射实现壳，但正式对外口径只引用文档，不再新增第二份角色说明。
  - `[已完成]` 根治 `explorer` 身份不一致：
    - 原先训练摘要曾写 `explorer_discovery_v1`
    - 候选池 / 选股语义当前为 `explorer_repair_v1 / structural_repair_v1`
    - 目标：明确“训练角色定义”和“选股语义定义”的映射关系，并统一对外解释口径，避免误读“这轮到底在练什么”。
    - 当前状态：训练侧角色合同已统一为 `explorer_repair_v1`，并同步修正 `ai_role_registry / trader_explorer / rl_role_contracts_and_style_divergence.md` 的对外解释口径。
  - `[已完成]` 为正式读板 / handoff / homogeneity summary 增加统一 `role_contract_version / role_identity / role_source` 留痕，防止后续窗口凭印象重建身份。
    - 当前状态：`run_rl_training_from_schedule / write_rl_training_handoff / show_rl_training_batch_summary` 已统一带出 `role_source=docs/howto/rl_role_contracts_and_style_divergence.md`，并已通过 Docker 定向测试。
  - `[已完成]` 把“去同质化”从软告警升级为正式研究门禁：
    - 若 `action_rates_cosine`、`symbols_traded_jaccard` 长期过高，则该轮不得被描述成“新增独立赚钱腿”；
    - 先做门禁 / 摘要留痕，不急着直接阻断所有训练。
    - 当前状态：`run_rl_training_from_schedule / show_rl_training_batch_summary / write_rl_training_handoff` 已新增 `research_divergence_gate` 留痕；Docker 定向回归已通过。
  - `[已完成]` 审计 `compare_score_weights` 并把结果写进正式留痕：
    - 当前事实已修正为：`stable / trend` 一组、`opportunistic / explorer` 一组，各组权重不同；
    - 本轮先把“每个 trader 实际用了哪套 compare 权重、哪些 trader 仍共用一套权重”写进 homogeneity / manifest 摘要；
    - 只有当审计证据表明“同组 trader 仍被同一晋升口径拖累”时，才进入下一步拆权重设计。
    - 当前状态：homogeneity summary 已新增 `compare_score_weight_audit`；Docker 定向回归已通过。

### 阶段 P3：上游选股质量修复（共享基线先行，per-trader scope 晚于 P2/P5）

- 阶段目标
  - 先把选股主链修到“候选池至少不是系统性拖后腿”，再决定值不值得开高预算训练。

- 工作项
  - `[已完成]` 训练前增加最近 `4` 周 / `12` 周选股质量快检读板，用作“是否继续烧 RL”的止损判断，不当作根治方案本身。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_training_from_schedule.py` 已新增 `stock_selection_quality_quickcheck`，统一读取 `runtime_data/stock_selection_quality_weekly_rollup_last.json`，按 trader 汇总最近 `4w / 12w` 的 `20d / 60d avg_topk_avg_return`，并把结果写入 `training_preflight.summary`。
    - 当前行为：周训 / 高预算共用同一份 selector 快检事实，不再各自拼第二套判断；若 `real_weekly` 缺样本，才退回 `replay_weekly` 做提示。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/test_run_rl_training_from_schedule.py`，确认 preflight 输出可直接读到 `selector_quality_quickcheck_status / recommended_action / summary_line`。
  - `[已完成]` 固化“先 live 候选质量、再 training_manifest 组级解释、最后 selector 重训/adopt”的修复顺序，禁止只加门禁不修选股。
  - `[已完成]` 已完成“标签域 / 中性化 / 时间衰减”公平配对诊断线的执行编排与最小实现：
    - `Run L1`：保持 `LGBMRanker` 不变，仅切到 `raw_return_v1`
    - `Run L2`：保持标签族不变，仅切到 `industry_neutral_label=False`
    - `Run L3`：保持其余口径不变，仅把时间衰减半衰期从 `84` 天缩到 `42` 天
    - `Run L4`：`raw_return_v1 + industry_neutral_label=False` 联合对照
    - 当前入口：`tools/run_stock_selector_quality_repair.py --retrain-shared-label-domain-experiment <L1~L4预设>`
    - 当前状态：外壳与留痕已落地，实验本身仍待正式开跑
  - `[已完成]` 已把“共享基线老师信号诊断”写成正式边界并落到入口参数：
    - 默认不改 `Ranker -> Regressor`
    - 默认不把 `industry_neutral_label=False` 直接升成正式默认值
    - 默认不把 `half_life=42` 直接升成正式默认值
    - 只有公平配对证据同时改善 `20d/60d` 真钱指标，才允许进入候选 adopt 讨论
  - `[已完成]` 为 `L1~L4` 补“标签分布体检”留痕：
    - 每个 trader / split 输出 `p01 / p50 / p99`、正收益占比、极端尾部占比；
    - 若 `raw_return_all` 明显被少数极端样本支配，则该轮只保留诊断价值，不进入 adopt 讨论。
    - 当前状态：已落到 `lgbm_training_runtime` / `run_stock_selector_quality_repair` 留痕链路，并已通过 Docker 单测。
  - `[已完成]` 为共享基线补“按市场状态拆开的稳定性验收”：
    - 复用现有 `market_env` 状态桶，拆看 `20d/60d topk_avg_return / mean_cand_minus_eq_ret`；
    - 若改善只集中在单一状态桶，则该轮只算条件性线索，不作为正式默认候选。
    - 当前状态：已落到 `market_state_slice_diagnostics_by_trader` 正式留痕，并已通过 Docker 单测。
  - `[已完成]` 为 `L1~L4` 补“最大回撤低权重辅助验收”：
    - 在 selector 质量快照里补 `topk_avg_max_drawdown / topk_worst_max_drawdown`；
    - 正式口径继续“先看赚钱是否过线，再用回撤做低权重 tie-break（人话：同分时再比较）”，禁止让回撤盖过 `20d/60d` 真钱结果；
    - 人话：避免把“赚一点但持有期回撤很伤”的假改善误 adopt 进正式题库。
    - 当前状态：已打通 `shared_scan -> training_runtime -> stock_selection_quality_snapshot`，并已通过 Docker 单测。
  - `[已完成]` 明确低风险修法：优先基于 `training_manifest` 来源生成 `feature_group_ic` 与 `stock_selection_factor_governance`，对持续 `degrade_watch` 的特征组做显式降级/收口候选，再进入 selector 重训与 adopt。
  - `[已完成]` 细化版第一轮重跑（排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`）已结束，`job_id=selector_quality_repair__moe_train_20260413_141729`，4 个 trader 全部重训成功。
  - `[已完成]` 确认本轮细化版第一轮无 ETA；当前进入结果分析而非继续等待。
  - `[已完成]` 确认本轮启用 `repair_soft_drop` 后，`amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 因覆盖率为 `0.0` 被软剔除，避免修复实验被训练前门禁误伤。
  - `[已完成]` 对照第一轮旧版 `114711` 与细化版 `141729`：4 个 trader 的关键质量指标几乎不变，说明这 5 个弱因子此前对当前训练结果几乎没有形成有效增量，下一步应继续把“真正拖后腿的弱组/弱因子”拆得更细，而不是宣称已经修好。
  - `[已完成]` 定义“何时暂停高预算、先修选股”的最小门槛，但只作为止损开关，不替代 selector 修复。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_high_budget_training.py` 已新增高预算 selector 止损开关；当 selector 快检给出 `stop_training_recommended=true` 时，默认返回 `blocked(reason=selector_quality_pause_recommended)`，提示先修 selector 再烧高预算。
    - 当前最小门槛：若最近 `4/12` 周里，至少 `2` 个 trader 的 `20d` 持续为负，且可用 `60d` 也持续为负，则建议暂停高预算；这是止损开关，不代表 selector 根因已修好。
    - 人工放行方式：明确加 `--allow-selector-quality-risk`，只建议用于诊断性对照，不建议当日常默认参数。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/test_run_rl_high_budget_training.py`，确认高预算在 selector 明显持续偏弱时会按正式阻断口径返回清晰原因。
  - `[已完成]` 增补选股质量契约 / 摘要测试，防止后续字段回归。
  - `[已完成]` 补“当前弱组/保留组注册表边界”契约测试，防止未来误把弱组修法、候选状态或默认启用关系改乱。
  - `[已完成]` 补“标签域诊断 vs 因子域诊断”的统一实验账本：
    - 明确记录本轮是在改标签族、行业中性化、时间衰减，还是在改因子输入
    - 禁止把两类变化混在同一轮里，避免再次出现“结果变了，但不知道到底是谁起作用”
    - 当前状态：`stock_selector_quality_repair` 报告已新增 `experiment_accounting`，并已通过 Docker 定向单测。
  - `[已完成]` 夜间 `L2 -> L3 -> L4` 串行长跑已结束（统一走 `scheduler_iofast`）：
    - 主控脚本：`runtime_data/tmp/selector_quality_repair/overnight_l2_l4_20260414_2100.sh`
    - 主日志：`runtime_data/tmp/selector_quality_repair/overnight_l2_l4_20260414_2100.master.log`
    - 子日志：
      - `runtime_data/tmp/selector_quality_repair/l2_industry_neutral_off_all_20260414_2100.log`
      - `runtime_data/tmp/selector_quality_repair/l3_time_decay_half_life_42_20260414_2100.log`
      - `runtime_data/tmp/selector_quality_repair/l4_raw_return_plus_no_industry_neutral_20260414_2100.log`
    - 配对 run_id：
      - `pair_20260414_l2_formal_001`
      - `pair_20260414_l3_formal_001`
      - `pair_20260414_l4_formal_001`
    - 结果读取入口：
      - 过程总表：`runtime_data/stock_selector_quality_repair_last.json`
      - 历史对照：`runtime_data/stock_selector_quality_repair_history/*.json`
      - 质量快照：`runtime_data/stock_selection_quality_history/*.json`
    - 正式结论（2026-04-15 北京时间回写）：
      - 3 轮都未达到共享正式 adopt 条件；`profitability_gate` 均为 `fail`，原因一致：`candidate_worse_than_equal_weight: horizons=[20, 60]`
      - `L4(raw_return_v1 + industry_neutral_label=False)` 是三轮里整体最强的一轮，但也仅能算“共享标签方向线索”，不能直接升为正式共享 selector
      - `L2/L3/L4` 对 `stable / trend` 更有帮助，对 `opportunistic / explorer` 没有形成真钱改善；说明后续必须回到分角色标签，不宜继续 4 个 trader 共改同一标签
      - `L4` 的最大问题是 `opportunistic / explorer` 出现标签与结果塌缩：两者 `label_distribution / market_state_slice_diagnostics / topk_quality` 几乎一致，这会削弱组合分工，不允许直接采纳
    - 三轮业务结论摘要：
      - `L2`：去行业中性后，`stable` 改善最明显，`trend` 小幅改善，`opportunistic / explorer` 仍弱
      - `L3`：缩短时间衰减半衰期后，对 `stable` 仍有帮助，但对 `trend / explorer` 伤害更大，不适合作共享默认值
      - `L4`：最能增强 `stable / trend`，但同时明显伤到 `opportunistic / explorer`，且放大了后两者同质化
    - 当前最小业务结论：
      - 共享标签修法已经摸到“`stable / trend` 更偏方向性 raw_return 老师信号”这条线索
      - 但“机会型 / 修复探索型”不能跟着一起切到同一套共享标签；下一阶段必须按 trader 分标签实验
  - `[已完成]` 已补一个“最近 3 次成功 LGBM 对照索引”长期机制；该索引只服务因子筛选 / 修复复盘，不替代正式 LGBM 训练产物、不生成第二套正式训练总表。
    - 当前状态：`stock_selector_quality_repair_recent_success_last.json` 已自动回收 `L4 / L3 / L2` 三轮最新成功实验，可直接用于后续对照复盘。
  - `[已完成]` 已完成 `per-trader feature_scope_by_trader` 的治理留痕与消费者透传准备；但其正式实验、正式 adopt 与范围扩项统一转入 `P5` 管理，不再在本阶段继续扩项。
  - `[已完成]` 已把 `per-trader feature_scope_by_trader / paired_control_role / paired_control_run_id / scope_decision_note` 透传到 CLI 与 UI 最小读板，后续任何人查看选股质量页时都能直接读到“这轮到底改了谁、各 trader 当前吃什么 scope”。  
  - `[已完成]` 已把 `FScope-S/T/O/E` 收口为 `tools/run_stock_selector_quality_repair.py --retrain-feature-scope-experiment` 统一预设入口；后续继续跑 `per-trader scope` 正式对照时，不再要求手工维护 4 份外壳 JSON。  

### 阶段 P4：去同质化与多 seed 诊断

- 阶段目标
  - 不再让 4 个 trader 在同一条路上浪费 4 倍算力。

- 工作项
  - `[已完成]` 先审计当前 `training_schedule` 已有的 per-trader 差异，禁止把“已有差异化”误判成“完全同配置”后重置覆盖。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_training_from_schedule.py` 已新增 `training_schedule_profile_audit`，把 `ent_coef / turnover_penalty_coef / holding_count_penalty_coef / risk_pressure_reward_scale / formal_repeat_runs / formal_repeat_selection_mode / repeat_seed_stride / fine_selection_priority_ratio` 的 trader 级差异统一写入 `rl_training_homogeneity` 摘要，并同步回写各 run manifest 的 `metadata.training_schedule_profile`。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/test_run_rl_training_from_schedule.py`，确认同质化读板能直接看出“哪些配置已区分、哪些仍共享”，避免后续误判。
  - `[已完成]` 已完成“小预算多 seed 筛选”最小工作流外壳，仍复用正式训练主链，不新增第二套训练链。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_high_budget_training.py` 已新增 `screening_*` 外壳参数：
      - `screening_formal_repeat_runs`
      - `screening_stage1_timesteps`
      - `screening_stage2_timesteps`
      - `screening_eval_episodes`
    - 当前落地方式：
      - 高预算入口可先调用一次低预算 `formal repeat` 筛选；
      - 底层仍走 `run_rl_training_from_schedule.py` 的 repeat 核心；
      - 筛选完成后，按 `fee_first_v1` 口径（先看 `profitability_after_fee`，再看 `profitability_mean`，最后才看 `compare_score / max_drawdown`）为每个 trader 选出最值得继续烧高预算的起点；
      - 选中的 artifact / manifest 会直接回注到高预算 `pass1` 的 continue source，不再要求人工手工抄 run_id。
    - 正式验收（2026-04-15，北京时间）：
      - 已在 `scheduler_iofast` 容器内通过：
        - `tests/unit/test_run_rl_high_budget_training.py`
        - `tests/unit/test_run_rl_training_from_schedule.py`
        - `tests/unit/test_rl_evaluation_p1_facts.py`
      - 本轮定向集合累计 `66 passed`。
  - `[已完成]` 已明确 `new_pool` 正式评估 + `same_pool` 诊断控制变量的最小组合方式，并落到高预算外壳。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_high_budget_training.py` 已新增 `--paired-same-pool-diagnostic`：
      - 正式主结果仍只看 `new_pool`
      - 若显式开启该开关，则主结果完成后再补一轮 `paired same_pool` 诊断
      - 诊断 run 会把主结果 `run_id` 同时写入：
        - `reuse-selection-from-run-id`
        - `compare-baseline-run-id`
      - 并在诊断 schedule 中强制：
        - `diagnostic_only=true`
        - `diagnostic_kind=same_pool_paired_control`
        - `registry_write_enabled=false`
    - 当前读板纪律：
      - `formal_result_is_official=true`
      - `same_pool_result_is_diagnostic_only=true`
      - 人话：`same_pool` 只回答“这次改善里有多少可能是股票池抖动”，不能拿来宣称正式赚钱进步
    - 正式验收（2026-04-15，北京时间）：
      - 已在 `scheduler_iofast` 容器内通过：
        - `tests/unit/test_run_rl_high_budget_training.py`
        - `tests/unit/test_run_rl_training_from_schedule.py`
        - `tests/unit/test_rl_evaluation_p1_facts.py`
      - 本轮定向集合累计 `68 passed`。
  - `[已完成]` 已为 per-trader seed / `ent_coef` / `turnover_penalty_coef` / 候选采样差异化定义最小配置集，并补到高预算 howto 与正式报告摘要；继续守住当前 `stable/trend/opportunistic/explorer` 角色契约，尤其不得把 `explorer` 调回“纯探索宽撒网”旧语义。
    - 当前状态（2026-04-15，北京时间）：
      - `docs/howto/rl_high_budget_training.md` 已写死当前最小配置口径：
        - `seed_policy=shared_batch_seed_v1`
        - `profile_fields=ent_coef / turnover_penalty_coef / holding_count_penalty_coef / risk_pressure_reward_scale / formal_repeat_runs / formal_repeat_selection_mode / repeat_seed_stride / fine_selection_priority_ratio`
        - `candidate_sampling_fields=formal_repeat_selection_mode / repeat_seed_stride / fine_selection_priority_ratio`
      - `tools/run_rl_high_budget_training.py` 会在正式高预算报告里集中给出：
        - `training_schedule_profile_audit`
        - `per_trader_min_profile`
        - `traders.<trader>.training_schedule_profile`
      - 人话：这一步先把“4 个 trader 现在到底哪些训练关键开关已经分开、哪些还在共享”说清楚；不在这一步就把高预算外壳扩成 4 套独立训练器。
  - `[已完成]` 增补 P1 facts 与 batch summary 的回归测试，锁住 `cross_seed` 与 `stage_fit` 解释口径。
    - 当前状态（2026-04-15，北京时间）：`tests/unit/test_rl_evaluation_p1_facts.py` 已锁住 `summary_line` 中的 `cross_seed / stage_fit` 输出；`tests/unit/test_run_rl_high_budget_training.py` 已补 `tools/show_rl_training_batch_summary.py` 的 `evalp1.*` 展示口径回归，并补 `tools/write_rl_training_handoff.py` 的 `stage_fit` 交接表格回归。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内按定向口径通过 `tests/unit/test_rl_evaluation_p1_facts.py` 与 `tests/unit/test_run_rl_high_budget_training.py`，相关集合累计 `29 passed`；其中 batch summary / handoff / `market_stage_fit` 聚焦子集 `3 passed`，`tests/unit/test_run_rl_high_budget_training.py` 全量 `24 passed`。

### 阶段 P5：4 trader 赚钱风格画像与渐进式奖惩校准

- 阶段目标
  - 先把 4 个 trader“各自该赚哪类钱、绝不能靠哪类钱冒险”讲清楚，再小步调整奖惩与训练参数，避免把 4 种风格混成一个模型。

- 工作项
  - `[已完成]` 已正式降级“旧 explorer 错误标准基线”的用途：
    - 当前判断：既然 `explorer` 旧定位、旧参数方向已被确认不再适合作为后续主线标准，就不再继续把“旧 explorer 训练结果”当后续长期实验的正式基线。
    - 当前用途：旧结果仅保留为历史问题证据，用来解释“之前为什么训了很多、却没更会赚钱”；不再作为后续 selector / reward / per-trader 实验的正式主裁判。
    - 人话：旧成绩单留档案，不再当后面实验的裁判。
  - `[已完成]` 已把 RL 主线基线工作流正式收口为“新统一标准 -> 小烟雾预检 -> 3 轮新基线”：
    - 第一步：先冻结新统一标准
      - 统一 4 个 trader 的正式赚钱风格、LGBM 角色语义、RL 奖惩/参数方向、selector 验收口径；
      - 后续所有正式对照都以这套新标准为准，不再回头受旧 `explorer` 错误标准束缚。
    - 第二步：只做“新标准小烟雾预检”
      - 目标不是验证旧标准是否稳定；
      - 而是验证新标准有没有明显工程性跑偏，例如：
        - 角色语义是否又写错；
        - `explorer` 是否退化成追涨版 `trend`；
        - LGBM / RL / 读板字段是否还能正确对齐；
        - 是否出现明显病态行为（空转、全乱打、候选池失真、读板断链）。
      - 人话：不是再给旧方案做体检，而是确认新方案先别一上来就翻车。
    - 第三步：通过预检后，直接跑“新标准下的 3 轮正式基线”
      - 这 3 轮的语义不再是“旧系统自身稳不稳”；
      - 而是“新统一标准下，训练本身稳不稳、后续因子/奖惩变化能不能被正确归因”。
    - 当前纪律：
      - 若新标准小烟雾未通过，不得直接把该套参数拉去跑正式 3 轮；
      - 若小烟雾通过，则后续 selector / reward / per-trader 实验统一以这套新基线为比较对象。
    - 当前业务意义：
      - 避免继续拿已知偏旧的 `explorer` 标准当尺子；
      - 又避免“一次改很多，但连新标准本身有没有装反都不知道”。
    - 当前进度（2026-04-16，北京时间）：
      - 第一步“冻结新统一标准”：已完成并写入当前主线方案与角色契约文档；
      - 第二步“新标准小烟雾预检”：已完成最小实现，并已真实执行 `explorer` 预检；
      - 第三步“3 轮新基线”：按用户决策先冻结长跑，不属于当前白天代码主线；未来若重启，只允许写成“新统一标准下的稳定性底板”，不允许误写成“已证明新标准本身会赚钱”。
  - `[已完成]` 基于 `P2` 统一后的角色身份，已完成 `per-trader feature_scope_by_trader` 第一阶段实验与 adopt 判断闭环：
    - 先用 `P3` 已完成的共享基线修复结果做输入；
    - 再回答“哪组股票 / 哪组因子适合哪个 trader 去赚”；
    - 禁止在身份未统一前继续扩 `per-trader` 正式实验。
    - 当前状态（2026-04-15，北京时间）：
      - `run_stock_selector_quality_repair` 已支持 4 条 factor-domain 正式配对角色：
        - `stable_only_delta`
        - `trend_only_delta`
        - `opportunistic_only_delta`
        - `explorer_only_delta`
      - `feature_scope` 外壳 JSON 现在除 `scope_id / excluded_features / excluded_feature_groups` 外，还允许写：
        - `fit_reason`
        - `expected_money_improvement`
        - `risk_guardrail`
      - 上述 3 个字段会同时落到：
        - repair 报告：`experiment_accounting.feature_scope_hypothesis_by_trader`
        - selector manifest：`feature_scope_details_by_trader.<trader>`
      - 人话：后续不只知道“这次删了哪颗因子”，还知道“为什么这更像该 trader 的赚钱题、希望改善什么真钱结果、最怕什么副作用”。
      - 当前生产事实（2026-04-16，北京时间）：
        - `trend` 已完成第一条正式 `per-trader feature_scope_by_trader` adopt 闭环；
        - 正式 registry：`runtime_data/stock_selector_registry__global.json`
        - 正式版本：`lgbm_ranker__2026-04-13__selector_quality_repair__moe_train_20260416_210150`
        - 正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260416_210150.json`
        - 独立因子矩阵：`runtime_data/stock_selector_factor_matrix.json`
        - 当前 `feature_scope_by_trader`：`stable=shared_scope_all_traders / trend=trend_minus_legacy_noise_keep_core_v1 / opportunistic=shared_scope_all_traders / explorer=shared_scope_all_traders`
        - 人话：`trend` 已经不是“候选证据”，而是已进入正式 selector registry 的个性化因子范围；`opportunistic / explorer` 仍需要后续独立证据，不得跟着误 adopt。
        - 当前闭环边界：本阶段不是强行让 4 个 trader 都产生个性 scope；没有通过证据的 `opportunistic / explorer` 保持共享 scope，属于正式判断结果，不是遗漏。
    - 当前最小正式运行矩阵（已固定，待逐组开跑）：
      - `Run FScope-S`：`baseline_shared` vs `stable_only_delta`
      - `Run FScope-T`：`baseline_shared` vs `trend_only_delta`
      - `Run FScope-O`：`baseline_shared` vs `opportunistic_only_delta`
      - `Run FScope-E`：`baseline_shared` vs `explorer_only_delta`
    - `[已完成]` `2026-04-16` 北京时间已完成第 1 批正式复跑：`baseline_shared + FScope-T + FScope-E`
      - 批次：`pair_20260416_fscope_batch1_20260416_101205`
      - 主日志：`runtime_data/tmp/selector_quality_repair/batch1_fscope_t_e_20260416_101205.master.log`
      - `baseline_shared`
        - 运行号：`selector_quality_repair__20260416T021250Z`
        - 冻结质量证据：`runtime_data/stock_selection_quality_history/2026-04-16_stock_selection_quality__selector_quality_repair__moe_train_20260416_101251.json`
      - `Run FScope-T`
        - 运行号：`selector_quality_repair__20260416T030103Z`
        - 冻结质量证据：`runtime_data/stock_selection_quality_history/2026-04-16_stock_selection_quality__selector_quality_repair__moe_train_20260416_110103.json`
        - 目标腿 `trend` 的直接真钱变化：
          - `20d top10 avg_return`：`-0.0541 -> +0.0329`
          - `60d top10 avg_return`：`-0.0996 -> +0.0892`
          - `20d avg_max_drawdown`：`0.1540 -> 0.1393`
          - `60d avg_max_drawdown`：`0.2489 -> 0.2119`
        - 按 `selector_money_first_v2` 的正式风格加权口径：
          - `trend.window_weights = {5d:10%, 10d:25%, 20d:40%, 60d:25%}`
          - `trend.weighted_money_layer.weighted_top10_avg_return = +0.0429`
          - `trend.breadth_layer.weighted_excess_return_score = -0.0076`
          - `trend.pool_health_layer.status = soft_penalty`
          - `trend.weighted_total_score = +0.0102`
        - 当前业务结论（写死，防遗忘）：
          - `FScope-T` 已形成“trend 应做因子个性化输入范围修订”的正式生产证据；
          - 这轮不允许被遗忘，也不允许后续 per-trader 因子修订绕开这条正证据重新从零猜；
          - 规则修订（2026-04-16）：整体 `profitability_gate` 只保留为全局股票池健康提示，不再一票否决已经通过 per-trader 公平配对验证的个性因子；`FScope-T` 已进入 `trend` 个性因子并已写入正式 selector registry。
      - `Run FScope-E`
        - 运行号：`selector_quality_repair__20260416T033040Z`
        - 冻结质量证据：`runtime_data/stock_selection_quality_history/2026-04-16_stock_selection_quality__selector_quality_repair__moe_train_20260416_113041.json`
        - 目标腿 `explorer` 的直接真钱变化：
          - `20d top10 avg_return`：`-0.0969 -> -0.0994`
          - `60d top10 avg_return`：`-0.1358 -> -0.1915`
        - 当前业务结论：
          - `FScope-E` 当前这版 `minus_amplitude` 是负证据；
          - 不应继续按同一方向直接扩组，更不应被误记成“已验证 explorer 应降 amplitude 暴露”。
      - 第 1 批后的排程判断：
        - 推荐继续第 2 批：`baseline_shared + FScope-O`
        - 暂不直接进入第 3 批 `Mix-2`
        - 原因：当前只有 `FScope-T` 形成明确正片段，`FScope-E` 为负证据；必须先补 `FScope-O`，再决定是否存在第二条可组合的正片段。
    - 当前首轮正式执行结果（2026-04-15，北京时间，已完成）：
      - 基线：
        - `baseline_shared`
        - 运行号：`selector_quality_repair__20260415T094029Z`
        - repair：`runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T094029Z.json`
        - 冻结质量证据：`runtime_data/stock_selection_quality_history/2026-04-14_stock_selection_quality__selector_quality_repair__moe_train_20260415_174030.json`
      - `Run FScope-S`
        - 运行号：`selector_quality_repair__20260415T103000Z`
        - 结果：`不 adopt`
        - 目标腿结论：`stable 20d/60d top10 avg_return` 从基线 `+0.0365 / +0.1324` 变成 `-0.0950 / -0.1585`，目标腿明显变差。
        - 额外发现：虽然 `stable_only_delta` 只改了 `stable`，但 `trend` 在共享 scope 命中 cache 的前提下仍从 `-0.0539 / -0.1102` 跳到 `+0.0236 / +0.1023`；这说明当前公平配对仍存在“非目标 trader 漂移”，该轮不能当成干净的 per-trader 正证据。
      - `Run FScope-T`
        - 运行号：`selector_quality_repair__20260415T110229Z`
        - 结果：`不 adopt`
        - 目标腿结论：`trend` 目标模型未成功产出，`retrain_result.error=partial_failure`，`models[].trader_type=trend.success=false`，因此本轮不能回答“trend cleaner input 是否更赚钱”。
        - 额外发现：该轮 `shared_dataset_build_reuse` 已命中 `stable / opportunistic / explorer` 共用组，但共享腿结果仍有漂移，进一步证明“非目标 trader 漂移”尚未根治。
      - `Run FScope-O`
        - 运行号：`selector_quality_repair__20260415T110941Z`
        - 结果：`未形成有效新证据`
        - 根因：`retrain_result.success=false`，`error=stock_behavior_preflight_failed`；没有生成新的 manifest / 冻结质量证据，只能记为预检阻断，不算正式真钱对照结果。
      - `Run FScope-E`
        - 运行号：`selector_quality_repair__20260415T110944Z`
        - 结果：`未形成有效新证据`
        - 根因：同样被 `stock_behavior_preflight_failed` 阻断；没有形成新的 explorer 正式质量快照。
      - 本轮业务结论（写死，防止误判）：
        - 本轮 `FScope` 没有任何一组达到 adopt 条件。
        - 当前不建议继续直接加新的因子业务组；应先修两类基础问题：
          - 公平配对里的“非目标 trader 漂移”（人话：明明只改一个 trader，其他没改的 trader 结果却大幅波动）；
          - `opportunistic / explorer` 的 `stock_behavior_preflight_failed`（人话：实验还没真正开始就被输入预检拦住）。
        - 在上述两类基础问题收口前，后续 `FScope` 结果只能作方向线索，不应再据此推进新的 adopt 或扩组。
      - 两类基础问题根因与修复状态（2026-04-15，北京时间，已完成）：
        - `[已完成]` 非目标 trader 漂移根因已锁定并修复：
          - 根因：此前 `paired_control` 只复用 `shared_dataset_build`，并没有真正冻结未改 trader 的模型与质量快照；所以即使只改 `stable`，`trend` 仍会被重新训练，结果可能漂移。
          - 修法：`zservices/training/lgbm_training_runtime.py` 已改为在 `baseline_shared` 之后的 delta 组里，直接复用 baseline manifest + baseline 冻结质量快照，未改 trader 不再重新训练。
          - 当前收益：后续 `FScope`/配对实验终于能回答“到底是哪条腿变了”，避免把口径漂移误判成真钱进步。
        - `[已完成]` `stock_behavior_preflight_failed` 根因已锁定并修复：
          - 根因：`zservices/data/stock_behavior_runtime.py` 之前用相对路径读 `trad_data/...` 与 `runtime_data/...`，会吃当前工作目录；一旦入口 cwd 漂移，预检会把 `expected_days` 算成 `0`，从而在训练前直接阻断。
          - 修法：现已统一改为走 `PathManager` 的正式数据根与运行时根，不再依赖 cwd。
          - 当前收益：`opportunistic / explorer` 这类含 `stock_behavior` 特征的实验，后续不会再因为启动目录不同而被误拦。
        - `[已完成]` repair 总表已补失败细节透传：
          - 当前 `tools/run_stock_selector_quality_repair.py` 已把 `stock_behavior_preflight` 明细透传到 `retrain_result`，后续遇到预检阻断时，不再只剩一句空洞的 `stock_behavior_preflight_failed`。
        - `[已完成]` Docker 定向回归已通过：
          - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q tests/unit/zservices/data/test_stock_behavior_runtime.py tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py -q --no-cov"`
          - 结果：`13 passed`
    - 当前 adopt 判断纪律（以风格化正式口径为准，继续守住）：
      - 第一层看“按 trader 风格加权的真钱层”：`weighted_money_layer.weighted_top10_avg_return`
        - `stable`：`5d=5% / 10d=15% / 20d=40% / 60d=40%`
        - `trend`：`5d=10% / 10d=25% / 20d=40% / 60d=25%`
        - `opportunistic`：`5d=40% / 10d=35% / 20d=20% / 60d=5%`
        - `explorer`：`5d=25% / 10d=35% / 20d=30% / 60d=10%`
      - 第二层看“前排整体稳定层”：`breadth_layer.weighted_excess_return_score`
      - 第三层看“整体股票池健康层”：`pool_health_layer / profitability_gate / mean_cand_minus_eq_ret`
      - 第四层看“风险并列裁决层”：回撤只做低权重 tie-break
      - 第五层看“排序解释层”：`rank_ic / spread` 只做解释
      - 特别提醒（防再次读偏）：
        - `20d/60d top10 avg_return` 仍然允许作为“人眼快速看方向”的辅助事实引用；
        - 但正式 adopt / 正式推进建议，不得再把 `20d/60d` 单独当所有 trader 的唯一主裁判；
        - 后续任何总结、交接、读板，必须优先引用 `selector_money_first_v2` 的风格加权层，再用 `20d/60d` 补充解释。
  - `[已完成]` 按 `L1~L4` 结论转入“分角色标签”最小实验编排，禁止继续 4 个 trader 共改一套共享标签：
    - `Run RLabel-S`：只给 `stable` 切 `raw_return_v1_h12 + industry_neutral_label=False`，其余 trader 保持当前角色标签
    - `Run RLabel-T`：只给 `trend` 切 `raw_return_v1_h10 + industry_neutral_label=False`，其余 trader 保持当前角色标签
    - `Run RLabel-O`：`opportunistic` 保持 `industry_neutral_asymmetric_offense_v2_h5` 主语义，不跟随 `raw_return_all`，只允许在其角色语义内微调时间衰减/标签平滑
    - `Run RLabel-E`：`explorer` 保持 `industry_neutral_structural_repair_v1_h5` 主语义，不跟随 `raw_return_all`，优先保住“修复探索”而非方向性追涨
    - 人话：先把“谁该吃方向性老师信号、谁不该吃”跑明白，再谈下一轮统一组合
    - 当前落地方式（2026-04-15 北京时间已执行）：
      - 外壳 JSON：
        - `runtime_data/tmp/selector_quality_repair/rlabel_s_label_overrides_20260415.json`
        - `runtime_data/tmp/selector_quality_repair/rlabel_t_label_overrides_20260415.json`
        - `runtime_data/tmp/selector_quality_repair/rlabel_o_label_overrides_20260415.json`
        - `runtime_data/tmp/selector_quality_repair/rlabel_e_label_overrides_20260415.json`
      - 串行脚本：
        - `runtime_data/tmp/selector_quality_repair/overnight_rlabel_s_to_e_20260415_0915.sh`
      - 主日志：
        - `runtime_data/tmp/selector_quality_repair/overnight_rlabel_s_to_e_20260415_0915.master.log`
      - 子日志：
        - `runtime_data/tmp/selector_quality_repair/rlabel_s_20260415_0915.log`
        - `runtime_data/tmp/selector_quality_repair/rlabel_t_20260415_0915.log`
        - `runtime_data/tmp/selector_quality_repair/rlabel_o_20260415_0915.log`
        - `runtime_data/tmp/selector_quality_repair/rlabel_e_20260415_0915.log`
      - 配对 run_id：
        - `pair_20260415_rlabel_s_formal_001`
        - `pair_20260415_rlabel_t_formal_001`
        - `pair_20260415_rlabel_o_formal_001`
        - `pair_20260415_rlabel_e_formal_001`
      - 历史结果：
        - `runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T011540Z.json`
        - `runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T020336Z.json`
        - `runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T025122Z.json`
        - `runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T033834Z.json`
      - 正式结论（2026-04-15 北京时间回写）：
        - 4 组都未达到正式 adopt 条件；`profitability_gate` 仍全部为 `fail`，原因一致：`candidate_worse_than_equal_weight: horizons=[20, 60]`
        - 但 4 组给出了明确的“按 trader 拆开才有机会”的证据：最优片段分散在不同 run，说明不存在一套共享标签能同时拉起 4 个 trader
        - `stable`：最佳仍是 `RLabel-S`（本质等同 `L4` 在 stable 上的方向性 raw_return 配置）
        - `trend`：最佳仍是 `RLabel-T`（本质等同 `L4` 在 trend 上的方向性 raw_return 配置），但即使在最佳片段里 `20d/60d top10 avg_return` 仍为负，说明 trend 这条腿还没修到能独立贡献真钱
        - `opportunistic`：最佳转为 `RLabel-O`；说明它不应跟随共享 `raw_return_all`，保留 `asymmetric_offense_v2` 并做轻微标签平滑更合理
        - `explorer`：单看当前测试值，最佳仍落在 `L4` 共享 raw_return 配置，但该结果伴随 `opportunistic / explorer` 同质化塌缩，因此不能据此把 explorer 正式改成方向性 raw_return 角色
        - 当前最小业务判断：
          - “共享标签修法”机会已经很低；
          - “按 trader 混合最优标签片段”仍有中低机会；
          - 但因为 `trend / explorer` 两条腿在各自最佳测试里仍没跑出稳定正的 `20d/60d top10 avg_return`，所以这条路暂时还谈不上高把握能赢等权
  - `[已完成]` 在 4 组核心分角色标签实验后，已完成是否进入补充混合实验的阶段判断：
    - `Run Mix-ST`：`stable + trend` 同时采用各自方向性标签，`opportunistic + explorer` 保持角色标签
    - `Run Mix-All`：4 trader 全部按“各自角色标签”组一次正式混合对照，只在前 4 组已有正证据时才立项
    - 约束：若 `RLabel-S / RLabel-T` 都没有形成 `20d/60d` 真钱改善，则不进入 `Mix` 组
    - 当前状态（2026-04-15，北京时间）：`Mix-1` 已先完成“最小利用已知正片段”的验证；结论是当前暂不进入 `Mix-ST / Mix-All` 正式扩项，必须先修 `trend / explorer`，否则只会继续被后两条腿拖后腿。
  - `[已完成]` 已先按“最小利用已知正片段”的原则执行 `Mix-1`（2026-04-15 北京时间）：
    - 配置：
      - `stable = RLabel-S`
      - `opportunistic = RLabel-O`
      - `trend / explorer = 当前正式角色标签`
    - 外壳文件：
      - `runtime_data/tmp/selector_quality_repair/mix1_label_overrides_20260415.json`
      - `runtime_data/tmp/selector_quality_repair/run_mix1_20260415_1238.sh`
    - 配对 run_id：
      - `pair_20260415_mix1_formal_001`
    - 结果文件：
      - `runtime_data/stock_selector_quality_repair_history/2026-04-14__selector_quality_repair__20260415T044226Z.json`
      - `runtime_data/stock_selection_quality_history/2026-04-14_stock_selection_quality__selector_quality_repair__moe_train_20260415_124227.json`
    - 正式结论：
      - `Mix-1` 仍未通过正式 adopt；`profitability_gate` 继续为 `fail`
      - 但它证明了“已知正片段可被安全拼回同一组合”：`stable` 保住了 `RLabel-S` 的正结果，`opportunistic` 也保住了 `RLabel-O` 的改善
      - `Mix-1` 相比 `L4`：
        - `stable` 持平
        - `opportunistic` 明显改善
        - `trend / explorer` 明显变差
      - 人话：这说明当前组合没过线，不是因为 `stable / opportunistic` 这两条腿不该用，而是因为 `trend / explorer` 这两条腿还没修好，拖累了整体
      - 当前最小业务判断：
        - “先把已知正片段利用起来”这条路是对的；
        - 但只靠 `stable + opportunistic` 还不足以让整体赢等权；
        - 后续若继续做混合实验，重点不该再验证 `stable / opportunistic` 是否有用，而应集中回答“`trend / explorer` 到底该怎么修，才能不再拖组合后腿”
  - `[已完成]` 已固化“分角色标签实验的验收顺序”，避免只看排序好看：
    - 第一层：按 trader 风格看 `5d/10d/20d/60d` 的加权 `top10 avg_return` 是否改善（看最前排少数股票有没有按该 trader 节奏兑现真钱）
    - 第二层：按 trader 风格看 `pred_top20pct_vs_equal_weight_group_mean` / `top20` 等前排宽口径是否同步改善（看前排整体是否稳定变强，而不是只靠 1~2 只运气股）
    - 第三层：`profitability_gate / mean_cand_minus_eq_ret` 改为“红线失败 / 软扣分 / 健康”三档（看整体候选池是否明显喂错题，避免硬性要求永远全面转正）
    - 第四层：`avg_max_drawdown / worst_max_drawdown` 只做低权重 tie-break，但对 `opportunistic / explorer` 的长窗口更多承担“防假机会、防后吐回”职责，而不是主收益裁判
    - 第五层：`rank_ic_mean / decile_spread` 只做辅助解释
    - 当前状态（2026-04-15，北京时间）：
      - `tools/run_stock_selector_quality_repair.py` 已新增 `acceptance_protocol / acceptance_summary`
      - 正式口径写死为：先看“按 trader 风格的真钱加权层”，再看前排整体宽口径，再看整体股票池三档状态，回撤只做低权重并列裁决，排序指标只做解释
      - 明确阻断规则：
        - 若目标 trader 的加权真钱层变差，或整体股票池触发“红线失败”：`不 adopt`
        - 若目标 trader 的加权真钱层改善，但整体股票池只是“轻微偏弱”：只保留继续观察，不直接 adopt
        - 只有“目标 trader 真钱加权层 + 前排整体 + 整体股票池”三层都不再明显拖后腿，才允许进入正式 adopt 讨论
      - 人话：以后 selector 报告里不会再出现“前 10 名碰巧好看、但不符合这个 trader 的赚钱节奏，或股票池整体明显喂错题，却还被误判为可 adopt”的读法
  - `[已完成]` 已把 selector 验收升级为“按 4 个 trader 风格分权重”的统一得分，不再把 `20d/60d` 当所有 trader 的唯一主裁判：
    - 固定正式窗口：`5d / 10d / 20d / 60d`
    - 固定异常观察窗口：`1d / 3d` 只用于发现极端短期失真，不进入正式 adopt 主分
    - `stable` 窗口权重：
      - `5d=5%`
      - `10d=15%`
      - `20d=40%`
      - `60d=40%`
    - `trend` 窗口权重：
      - `5d=10%`
      - `10d=25%`
      - `20d=40%`
      - `60d=25%`
    - `opportunistic` 窗口权重：
      - `5d=40%`
      - `10d=35%`
      - `20d=20%`
      - `60d=5%`
    - `explorer` 窗口权重：
      - `5d=25%`
      - `10d=35%`
      - `20d=30%`
      - `60d=10%`
    - 层级权重（固定）：
      - `stable`：`top10=25% / top20=35% / 整体股票池=40%`
      - `trend`：`top10=30% / top20=35% / 整体股票池=35%`
      - `opportunistic`：`top10=45% / top20=35% / 整体股票池=20%`
      - `explorer`：`top10=30% / top20=40% / 整体股票池=30%`
    - 整体股票池三档（统一）：
      - `redline_fail`：目标 trader 核心窗口的 `mean_cand_minus_eq_ret` 明显差于当前基线；`profitability_gate=fail` 只做全局股票池健康提示，不再一票否决已验证改善的 per-trader 个性因子。
      - `soft_penalty`：整体股票池轻微偏弱、但未到明显喂错题；允许继续观察但不给直接晋级
      - `healthy_or_improving`：整体股票池不再系统性拖后腿，可进入正式比较
    - 评分纪律：
      - 不是“所有项都赢才晋级”
      - 而是“少量硬红线 + trader 分角色加权总分”
    - 当前理由：
      - `stable / trend` 更偏中长窗口兑现；
      - `opportunistic / explorer` 更可能在 `5d/10d` 内止盈，不应继续被 `20d/60d` 统一主裁判误伤；
      - 但 `20d/60d` 仍保留低权重，用于防止“短冲后严重吐回”的假改善。
    - 当前状态（2026-04-16，北京时间）：
      - `tools/run_stock_selector_quality_repair.py` 已落地：
        - `acceptance_protocol.version=selector_money_first_v2`
        - `window_weights_by_trader`
        - `layer_weights_by_trader`
        - `core_horizons_by_trader`
        - `acceptance_summary.weighted_money_layer.by_trader[*].weighted_total_score`
        - `acceptance_summary.final_score_layer`
          - `overall_mean_score`
          - `best_trader / worst_trader`
          - `ranking`
          - `by_trader[*].rank / weighted_total_score / weighted_top10_avg_return / pool_status`
      - `tests/unit/tools/test_run_stock_selector_quality_repair.py` 已锁住该口径，并已通过 Docker 定向测试。
      - `tools/show_stock_selection_quality_summary.py` 与 `zui/pages/stock_selection_quality_page.py` 已补展示入口：
        - 不再只看到分层矩阵
        - 也能直接看到“最后综合总分、谁最高、谁最低、4 类 trader 均分”
      - 人话：
        - 现在不是“分层指标有了，但最后总分还要人脑自己算”
        - 而是系统会直接把最终综合分和排名算出来，方便判断这轮 selector 改动到底值不值得 adopt。
  - `[已完成]` 已固化 4 个 trader 的赚钱风格画像卡：`stable / trend / opportunistic / explorer` 各自补齐“目标赚钱来源 / 禁止赚钱方式 / 典型持股节奏 / 典型失败样式”。
    - 当前状态（2026-04-15，北京时间）：
      - `docs/howto/rl_role_contracts_and_style_divergence.md` 已新增正式 SSOT 章节“4 个 trader 的赚钱风格画像卡”；
      - `tools/run_rl_training_from_schedule.py` 已把同一套画像卡写入训练元数据：
        - `role_profit_style_card`
        - `role_profit_style_summary_line`
      - `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 已能直接展示风格卡摘要，避免后续 reward / feature_scope / handoff 又各写一套“这个 trader 该赚什么钱”的口径。
  - `[已完成]` 明确 `explorer` 的正式画像是“修复探索型 / 结构修复型探索”，不是“纯探索型”；后续任何文档、读板、参数设计都不得写回旧语义。
    - 当前状态（2026-04-15，北京时间）：已复核 `README.md / PROJECT_CONTRACTS.md / rl_role_contracts_and_style_divergence.md / run_rl_training_from_schedule.py / trader_universe_policy.py / trader_explorer.py / ai_role_registry.py`；正式定义均已收口到 `explorer_repair_v1` 与“修复探索型 / 结构修复型探索”口径。
    - 复核结论：仓库里剩余“纯探索型 / 宽撒网”表述，只保留在 `fix-rl-3.md` 的历史问题说明与反例提醒，不再存在正式契约冲突。
    - 补充修正（2026-04-15，北京时间，已完成）：`zservices/training/rl_training_runtime.py::_build_trader_style_profile()` 中遗留的 `explorer=偏探索，保留更宽松的试错空间` 已修正为“偏修复探索，优先结构修复确认，不鼓励宽池乱试与高位追涨”，训练侧对外文案已与正式契约重新一致。
  - `[已完成]` 先脱离项目，整理成熟交易风格的人话画像：稳健质量持有、趋势跟随、机会催化交易、结构修复/反转确认；只吸收能帮助真钱交易的共性，不照搬教科书术语。
    - 当前状态（2026-04-15，北京时间）：`docs/howto/rl_role_contracts_and_style_divergence.md` 已补“先脱离项目的人话共性画像”；后续所有 reward / feature_scope / handoff 只允许在这个共性参考之上，再映射回项目里的正式四角色，不再凭窗口记忆随意解释 trader 风格。
  - `[已完成]` 基于当前统一 reward 主体，已先落地每个 trader 的 `reward_knob_influence_audit`（近似影响占比审计）：
    - `ent_coef`
    - `turnover_penalty_coef`
    - `risk_pressure_reward_scale`
    - `holding_count_penalty_coef`
    - `invalid_action_penalty`
    - 当前状态（2026-04-15，北京时间）：
      - `zservices/training/rl_training_runtime.py` 已把现有事实统一收口到 `metadata.reward_knob_influence_audit`
      - 审计锚点统一使用 `profitability_mean` 的绝对值做近似对照，直接回答“这些旋钮大概打到了多大力度”
      - `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 已能直接读出同一条审计摘要，避免后续再长第二套 reward 看板
    - 当前边界（必须守住）：
      - 这是“近似影响占比审计”，不是逐步精确 reward 分解
      - `turnover / invalid_action` 基于现有 proxy 统计
      - `holding_count / risk_pressure` 当前只做到 episode 末端近似与行为激活强度，不得误写成逐步精确占比
    - 目标：避免继续做“量级几乎打不到行为上”的无效微调。
  - `[已关闭]` “逐步精确 reward 分解”不进入当前主线；若后续确实需要，必须另开专题并先证明：
    - 现有 `reward_knob_influence_audit` 已不足以支持 reward_candidate 决策；
    - 且新增统计链不会把训练主链进一步复杂化或拖慢。
  - `[已完成]` 把 reward 修订拆成两层候选，而不是继续只做极小微调：
    - 第一层：更大跨度的旋钮梯度实验（例如换手惩罚、风险压力、持仓数惩罚）；
    - 第二层：结构型 reward 候选（如持仓时长、止损果断、空仓容忍）；
    - 约束：全部先走 `reward_candidate / shadow`，不直接覆盖 formal baseline。
    - 当前落地：后文已完成 `reward_candidate / shadow` 最小读板实验契约，统一复用 `tools/run_rl_training_from_schedule.py --mode regression`，不新建第二套训练器。
  - `[已完成]` 已对最近一轮正式高预算 batch（`batch_id=5ec49d910ec7`，`as_of_date=2026-04-10`）做 4-trader reward 旋钮盘点：
    - 取数方式：
      - 由于该批 manifest 早于 `reward_knob_influence_audit` 正式落地时间，原始读板里显示 `reward_audit=-`
      - 已按同一套审计公式，对该批 4 个 manifest 做一次离线补算，避免等待下一轮训练才知道该先修谁
    - 当前最小业务结论：
      - `holding_count_penalty` 量级整体偏弱：
        - `stable ≈ 0.0058x`
        - `trend ≈ 0.0148x`
        - `opportunistic ≈ 0.0387x`
        - `explorer ≈ 0.0030x`
      - 人话：当前“持仓数约束”几乎没有真正把 4 个 trader 打开，尤其 `stable / explorer` 最弱
      - `risk_pressure` 在这批旧 manifest 里还没有“最近一次 reward 调整量”字段，不能硬写成精确占比
      - 但从 `risk_response_diagnostics` 看，4 个 trader 都存在明显“止损区继续加风险”的行为：
        - `stable stop_loss_adding_risk_rate ≈ 0.532`
        - `trend stop_loss_adding_risk_rate ≈ 0.536`
        - `opportunistic stop_loss_adding_risk_rate ≈ 0.542`
        - `explorer stop_loss_adding_risk_rate ≈ 0.552`
      - 人话：当前不是“risk_pressure 完全没触发”，而是“它虽然有触发迹象，但还没把行为真正压住”
      - `turnover / invalid_action` 的 proxy 量级并不小：
        - `stable` 的 turnover proxy 最大
        - `trend` 的 invalid_action proxy 最大
        - `opportunistic` 两者都偏高且接近
        - `explorer` turnover proxy 最低，但 invalid_action 仍高
      - 人话：后续 reward 修订不要再优先给 `turnover / invalid_action` 做“更大一点点”的无效微调；它们不是当前最像“完全没打到”的那一层
    - 当前排优先级（用于下一步 reward_candidate / shadow）：
      - 第一优先：`opportunistic / explorer`
        - 原因：真钱表现持续弱，同时“止损区继续加风险”最明显；更像需要先修风险响应与风格约束
      - 第二优先：`trend`
        - 原因：止损去风险仍不够果断，但风格目标比 `opportunistic / explorer` 更清楚
      - 第三优先：`stable`
        - 原因：虽然也存在加风险问题，但它更像要先稳住“不要学成均衡轻仓试探”，不急着先改大幅 reward 结构
    - 当前边界（必须守住）：
      - 这次补算结果只用于“决定下一步先修谁”，不能回写成正式历史 manifest 事实
      - 下次正式训练后，应以新落地的 `metadata.reward_knob_influence_audit` 为准，不再重复手工补算
  - `[已完成]` 已为 `trend` 单列“止损果断性”候选验收的最小读板契约：
    - 现状证据：`stop_loss_de_risk_rate` 偏低；
    - 目标：先在研究口径下验证是否能显著高于当前水平，再决定是否需要更强 reward / 风险响应候选。
    - 当前状态（2026-04-15，北京时间）：
      - `tools/run_rl_training_from_schedule.py` 已为 reward candidate pack 固化 `acceptance_focus`
      - `trend_stop_loss_decisive_v1 / trend_reward_candidate_v1` 都要求优先看 `stop_loss_de_risk_rate↑ / stop_loss_adding_risk_rate↓ / 20d/60d 费后真钱不恶化`
  - `[已完成]` 已为 `opportunistic` 单列 observation 适配审计：
    - 当前 `d1_observation_v9_sector13` 主要是价量 + 板块语义；
    - 先确认它在不引入催化/事件特征时，究竟应该被定义为“受控进攻型价格/量能机会腿”，还是后续必须新增 `observation_candidate` 才配得上更强的机会型定位。
    - 当前状态（2026-04-15，北京时间）：
      - `tools/run_rl_training_from_schedule.py` 已新增 `metadata.role_observation_fit_audit`
      - `opportunistic` 当前固定读法：更适合“受控进攻型价格/量能机会腿”，不能夸大成“成熟事件驱动机会腿”
      - `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 已能直接展示同一条审计摘要
  - `[已完成]` 已设计并落地按 trader 分开的 `reward_candidate / shadow` 最小读板实验契约：先做离线对照与读板，不直接覆盖正式 reward。
    - 当前状态（2026-04-15，北京时间）：
      - 仍复用 `tools/run_rl_training_from_schedule.py --mode regression`
      - `metadata.reward_candidate_pack_summary` 已统一写入 manifest
      - 已收口最小预设：
        - `trend_stop_loss_decisive_v1`
        - `trend_reward_candidate_v1`
        - `opportunistic_controlled_offense_v1`
        - `explorer_repair_risk_control_v1`
      - 读板纪律：先看 pack 想试什么，再看 smoke+formal regression 与 `20d/60d` 真钱证据；未过证据前不得覆盖正式 baseline
  - `[已完成]` 在 `reward_candidate` 正式扩项前，先按“新统一标准”补一轮 RL 小烟雾预检的最小实现：
    - 推荐最小入口：继续复用 `tools/run_rl_training_from_schedule.py` 的正式主链；
    - 推荐最小范围：优先只覆盖本轮明确受影响的 trader（至少 `explorer`，必要时连同 `opportunistic`）；
    - 推荐最小目标：
      - 确认新风格卡、训练元数据、读板、handoff、角色契约没有断链；
      - 确认新参数方向不会把 `explorer` 带回“纯探索宽撒网”旧语义；
      - 确认没有明显病态行为，再进入 3 轮新基线。
    - 当前状态（2026-04-16，北京时间）：
      - `tools/run_rl_training_from_schedule.py` 已新增 `--new-standard-precheck`
      - 该开关继续复用 `--mode smoke` 正式主链，只补最小身份留痕：
        - `metadata.new_standard_precheck=true`
        - `metadata.new_standard_precheck_summary_line`
        - `metadata.new_standard_precheck_source`
      - `tools/show_rl_training_batch_summary.py` 已新增预检读板展示；
      - `tools/write_rl_training_handoff.py` 已新增“新统一标准预检”章节；
      - Docker 定向验证已通过：
        - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q tests/unit/test_run_rl_training_from_schedule.py tests/unit/test_run_rl_high_budget_training.py -q --no-cov"`
        - 结果：`69 passed`
      - `explorer` 新标准小烟雾预检已真实执行：
        - 批次：`runtime_data/tmp/rl_training_batch/b3a05529d899.json`
        - 交接：`runtime_data/tmp/rl_training_handoff/b3a05529d899.md`
        - 运行号：`rl_explorer_20260416_002022_9815`
      - 这轮预检的正式结论：
        - 语义/链路层面：通过
          - `role_contract_version=explorer_repair_v1`
          - `new_standard_precheck=true`
          - `research_divergence_gate.status=pass`
          - 读板与 handoff 已能稳定展示“这是新统一标准预检，不是正式赚钱结论”
        - 业务结果层面：不健康
          - `profitability_mean=-0.091012`
          - `net0=-0.130529`
          - `net5=-0.133526`
          - `sharpe_like=-1.090803`
          - `mdd=-0.127696`
          - `multi_window=unstable`
          - `cross_seed=insufficient_runs`
          - `stage_fit=当前阶段不适配`
        - 执行摩擦层面：可见且不可忽略
          - `blocked=54`
          - `lot_blocked_mean=50.00`
          - `fill_ratio_mean=0.900`
          - `top_reasons=buy:lot_size_blocked=50,buy:limit_up_block_buy=4`
      - 人话总结：
        - 这轮预检证明的是“新统一标准没有装反、链路没有断”，不是“explorer 已经练健康了”；
        - 所以后续若进入 3 轮新基线，语义只能写成“建立新标准下的稳定性底板”，不能写成“新标准已经通过赚钱验证”。
    - 约束：该小烟雾只做“新标准预检”，不把结果写成正式赚钱结论，不覆盖后续 3 轮新基线的职责。
  - `[待实施]` 小烟雾通过后，重开一组“新统一标准下的 3 轮正式基线”：
    - 用途：校准训练自身波动区间，给后续 selector / reward / per-trader 实验提供可信对照底板；
    - 不再宣称自己是在验证旧错误标准；
    - 当前进入条件（2026-04-16，北京时间）：
      - 工程条件：已满足；`explorer` 小烟雾已证明角色语义、读板链路、预检留痕没有装反；
      - 业务条件：尚未满足“健康可赚钱”；因此后续 3 轮只能当稳定性底板，不得当成健康背书。
    - 当前执行状态（2026-04-16，北京时间）：
      - 已先做同参数干跑预演：
        - 批次：`runtime_data/tmp/rl_high_budget_training/652c3ccc268f.json`
        - 结论：这是 `--dry-run` 预演，不产生真实训练成绩，只用于确认 3-pass 编排、参数、落盘路径、进度文件和容器口径没有装反。
      - 已启动真实 3 轮正式基线长跑：
        - 批次：`9f0413a72927`
        - 进度文件：`runtime_data/tmp/rl_high_budget_training_progress_last.json`
        - 生成 schedule：
          - `runtime_data/tmp/rl_high_budget_training/generated_schedules/9f0413a72927__pass1.json`
          - `runtime_data/tmp/rl_high_budget_training/generated_schedules/9f0413a72927__pass2.json`
          - `runtime_data/tmp/rl_high_budget_training/generated_schedules/9f0413a72927__pass3.json`
        - 当前参数：
          - `trader_types=explorer,opportunistic`
          - `sequential_passes=3`
          - `max_parallel_traders=2`
          - `stage1_timesteps=500000`
          - `stage2_timesteps=180000`
          - `eval_episodes=25`
          - `require_continue_source=true`
          - `disable_shadow_reset=true`
          - `observation_schema_version=d1_observation_v9_sector13`
      - 当前解释纪律：
        - `explorer + opportunistic` 是本轮最小覆盖范围；
        - 目的不是宣称“4 个 trader 都已准备好正式换版”，而是先给最受新统一标准影响的两条线建立真实稳定性底板。
      - 当前最新状态（2026-04-16，北京时间，按用户指令更新）：
        - 该真实 3 轮基线已冻结，不继续执行：
          - 进度文件：`runtime_data/tmp/rl_high_budget_training_progress_last.json`
          - 状态：`status=frozen`
          - 原因：`frozen_by_user_before_baseline_completion`
        - 冻结原因（人话）：
          - 用户要求白天先专注：
            - 上游选股质量提升
            - trader 风格差异化与对应训练/评估口径收口
          - 因此当前不继续消耗算力跑基线；后续是否重开，需放到新基础上再判断。
        - 当前执行纪律改为：
          - 白天先开发，不再继续 RL 3-pass 基线；
          - 后续若重开基线，应优先基于：
            - 新的选股质量修订结果
            - trader 风格化差异实现结果
            - 必要时连同 `fix-jiaqiang-1` 的完成状态
          - 换句话说：这轮冻结不代表放弃基线，而是把基线顺序后移，避免在旧基础上先烧算力。
    - 后续验收重点：
      - 同配置 3 轮是否稳定；
      - trader 分角色真钱成绩与回撤是否落在可接受波动范围；
      - 新标准下的 `explorer` 是否不再语义漂移。
    - 人话：这 3 轮是“新打法的稳定性基准线”，不是再替旧打法背书。
  - `[已完成]` 让风格画像和上游选股修复联动到最小可执行口径：后续 `feature_scope_by_trader` 必须回答“哪些股票/因子适合哪个 trader 去赚”，而不是只做统一题库。
    - 当前状态（2026-04-15，北京时间）：已补正式实验纪律：
      - scope JSON 对目标 trader 必须允许写 `fit_reason / expected_money_improvement / risk_guardrail`
      - repair 报告必须落 `experiment_accounting.feature_scope_hypothesis_by_trader`
      - retrain manifest 必须在 `feature_scope_details_by_trader` 保留同一组风格适配解释
    - 人话：以后不只记录“删了哪颗因子”，还要记录“为什么这更像这个 trader 该赚的钱、希望改善哪类真钱结果、要防什么副作用”。
  - `[已完成]` 为风格画像与奖惩校准补最小回归测试 / 报告字段，锁住“角色身份、关键参数快照、实验状态、结果对照”。
    - 当前状态（2026-04-15，北京时间）：`tests/unit/test_run_rl_high_budget_training.py` 已锁住 `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 里的角色身份、实验状态、注册门禁、费用/奖惩关键参数快照、结果对照出口；并补 `reward_candidate` 研究身份展示与 Observation 配方快照回归。本轮没有新增业务字段，只是把既有出口纳入入口回归。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内按定向口径通过 `tests/unit/test_run_rl_high_budget_training.py -k 'show_rl_training_batch_summary or write_rl_training_handoff'`，结果 `3 passed`；同文件全量 `25 passed`。
  - `[已完成]` 固化“分角色标签实验预算与耗时口径”：
    - 核心 4 组：`RLabel-S / RLabel-T / RLabel-O / RLabel-E`
    - 补充 2 组：`Mix-ST / Mix-All`
    - 当前按 `scheduler_iofast` 的长跑口径，单组预计 `40~60` 分钟；若同批配对共享 build 命中较好，可压到 `35~50` 分钟
    - 因此：
      - 只跑核心 4 组：预计 `3~4.5` 小时
      - 核心 4 组 + 补充 2 组全跑：预计 `4.5~6.5` 小时
    - 该耗时只用于实验编排预估，不得当成正式 SLA（服务时限）承诺
    - 当前状态（2026-04-15，北京时间）：已同步写入 `docs/howto/rl_role_contracts_and_style_divergence.md`，后续夜间排程、新人接手或新 AI 窗口继续实验时，统一按这套预算口径排班，不再临时口算。

### 阶段 P6：执行约束与治理闭环

- 阶段目标
  - 让“训练能做出来的动作”和“正式能落地成交的动作”更接近，并保证计划输入新鲜、治理结果完整。

- 工作项
  - `[已完成]` 已固化边界动作、拒单原因、部分成交的训练后复盘摘要。
    - 当前状态（2026-04-15，北京时间）：
      - `tools/run_rl_training_from_schedule.py` 已新增 `metadata.execution_friction_summary`
      - 摘要统一读取：
        - `trade_execution.blocked / block_reasons`
        - `buy_execution_diagnostics.buy_partial_fill_count_mean`
        - `buy_execution_diagnostics.buy_lot_size_blocked_count_mean`
      - `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 已可直接回答“训练动作为什么落地后被打折”
  - `[已完成]` 修复 / 收口 `stale_plan_inputs` 的训练后自动检查。
    - 当前状态（2026-04-15，北京时间）：`tools/rl_evaluation_p1_facts.py` 已补 `plan_input_consistency` 读板；高预算报告、batch summary、handoff 后续都会稳定看到“最新 trader plan 是否仍 stale”。
  - `[已完成]` 根治 `market_env` 版本不一致：统一以 `runtime_data/market_env_daily_facts_last.json::model_version_id` 作为唯一运行时版本真值，修正计划写盘与运行时证据都错误回落到 `v1.0` 的路径。
  - `[已完成]` 在根治完成后，再为正式训练与高预算训练增加同一套“自动刷新优先，失败才 fail-fast”的兜底策略，避免训练输入与实际推理环境版本错位。
    - 当前状态（2026-04-15，北京时间）：`tools/run_rl_training_from_schedule.py` 与 `tools/run_rl_high_budget_training.py` 已统一接入同一套 `plan_input_consistency` 预检；若最新 plan stale，会先复用正式 trader plan 主链自动刷新，刷新后仍 stale 才阻断训练。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内按定向口径通过 `tests/unit/test_run_rl_training_from_schedule.py`、`tests/unit/test_run_rl_high_budget_training.py`、`tests/unit/test_rl_evaluation_p1_facts.py`、`tests/unit/zservices/test_trading_plan_offline_eval_weekly_dedupe.py`，合计 `61 passed`；其中 `plan_input_consistency / training_preflight` 聚焦子集 `6 passed`。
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

## 10.x）专题索引说明（新增，防章节号误导）

- 我们想做什么（目标）
  - 把 `10.1~10.6` 明确成“专题设计索引”，避免有人把章节号误读成正式执行顺序。

- 为什么要做（贴近炒股赚钱）
  - 赚钱主线看的是 `P0~P7` 阶段依赖；专题编号只是方便查找，不代表可以跳过前置阶段直接开做。

- 做完如何判断有没有用（验收）
  - 后续任何新人 / 新 AI 打开本文时，都应先看 `P0~P7` 再看专题卡；专题卡若写着“挂起 / 不立项”，就不能当当前主线去做。

## 10.2）上游选股质量低风险修法（修选股为主，门禁为辅）

- 当前工作状态（2026-04-13）
  - `[已完成]` `market_env` 根治后的正式链路已可继续复用，不需要为 `10.2` 另起 selector 主链。
  - `[已完成]` 已补“选股修复编排入口 + repair 报告 + UI/人工审核提示”的实施方案与正式入口文档。
  - `[已完成]` 已基于 `runtime_data/stock_selector_quality_repair_last.json` 锁定当前优先弱组：`stock_behavior_daily_frame`、`fundamental_snapshot`、`sector_feature_provider`。
  - `[已完成]` 已基于特征注册表锁定当前保留观察组：`fina_indicator_pit_provider`、`stock_daily_state`、`margin_snapshot`。
  - `[已完成]` 已给现有 selector 重训主链补“可选排除弱组/特征”的 one-out / shrink 外壳参数，默认正式训练行为不变。
  - `[已完成]` 已跑通“发现弱 -> 定位弱组 -> 重训 selector -> adopt 新版本”的最小闭环首个生产样例。
    - 当前生产样例：`trend` 已从正式配对实验进入 `trend_minus_legacy_noise_keep_core_v1` 个性化输入范围。
    - 当前独立恢复锚点：`runtime_data/stock_selector_factor_matrix.json`，用于记录共享因子、个性因子、证据 run_id、正式版本和 manifest 路径。
  - `[已完成]` 新 selector 证据改善后，正式 registry 已切到新题库；周度 / 高预算 RL 后续会从 registry 消费当前正式 selector。
    - 当前边界：是否重开长跑 RL 仍由训练节奏控制；本项只代表 selector 消费入口已经不再停留在旧题库。
  - `[已完成]` 三轮因子组对照结束后，已固化“最近 3 次成功 LGBM 对照索引”。
    - 当前状态（2026-04-15，北京时间）：`runtime_data/stock_selector_quality_repair_recent_success_last.json` 已自动保留最近 3 次成功修复实验，后续只用于长期对照复盘，不生成第二套正式 selector 总表。
  - `[已完成]` 已进入 `per-trader feature_scope_by_trader` 设计与版本透传实现；当前已完成最小留痕、最小实验入口与首轮业务分析。

- 当前实验账本（2026-04-13，防重复试验）
  - 我们想做什么（目标）
    - 把“已经做过哪些对照、结论是什么、下一步为什么这样选”写死，避免后面多人或多窗口重复试错、把时间浪费在已经证明无效的路径上。
  - 为什么要做（贴近炒股赚钱）
    - 如果实验越跑越多但没有账本，最容易出现“同样的坏方向又重做一次”，既浪费夜间窗口，也耽误真钱题库修复。
  - 做完如何判断有没有用（验收）
    - 任意人重新打开 `fix-rl-3.md`，都应该能在 5 分钟内回答：
      - 哪些整组删除已经证明不该 adopt；
      - 哪些子因子已经被证明显著可疑；
      - 下一轮为什么选这个因子，而不是回头重复旧实验。

- 已完成实验与结论（按时间顺序）
  - `[已完成]` R1：`stock_behavior_daily_frame` 整组 one-out
    - 实验：整组排除 `stock_behavior_daily_frame`
    - 运行号：`selector_quality_repair__moe_train_20260413_114711`
    - 结论：有价值，但只是粗定位；证明“整组删股性过于粗糙”，不能直接 adopt。
  - `[已完成]` R1.5：`stock_behavior_daily_frame` 细化版第一轮
    - 实验：排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`
    - 运行号：`selector_quality_repair__moe_train_20260413_141729`
    - 结论：比 R1 更接近正确方向，证明应进入组内细拆；但相对当前基线几乎无实质改善，仍不能 adopt。
  - `[已完成]` R2：`fundamental_snapshot` 整组 one-out
    - 实验：整组排除 `fundamental_snapshot`
    - 运行号：`selector_quality_repair__moe_train_20260413_152910`
    - 结论：明显更差，特别伤到 `opportunistic / explorer`；证明“整组删基本面”是错误方向，不能 adopt。
  - `[已完成]` R3：`sector_feature_provider` 整组 one-out
    - 实验：整组排除 `sector_feature_provider`
    - 运行号：`selector_quality_repair__moe_train_20260413_160758`
    - 结论：结果与 R1.5 几乎一致，说明该组当前不是主要矛盾；继续做新的整组 one-out 价值已经很低，不能 adopt。
  - `[已完成]` R4：`fundamental_snapshot` 第一轮子因子 shrink
    - 实验：排除 `turnover_rate_f / total_mv_log / circ_mv_log`
    - 运行号：`selector_quality_repair__moe_train_20260413_164437`
    - 结论：方向正确、比 R2 明显好，但仍不如 R1.5 基线；说明“换手 + 市值三因子一起删”删多了，不能 adopt。
  - `[已完成]` R5：`turnover_rate_f` 单因子排除
    - 实验：只排除 `turnover_rate_f`
    - 运行号：`selector_quality_repair__moe_train_20260413_172940`
    - 结论：是当前 `fundamental_snapshot` 修复线里最有价值的一轮；强烈提示 `turnover_rate_f` 是主要拖后腿因子之一，但整体仍不足以无争议打赢当前基线，暂不 adopt。
  - `[已完成]` R6：`circ_mv_log` 单因子排除
    - 实验：只排除 `circ_mv_log`
    - 运行号：`selector_quality_repair__moe_train_20260413_181039`
    - 结论：对 `opportunistic` 有帮助，但会明显伤到 `explorer`，整体不如 R5；说明 `circ_mv_log` 不是下一颗应优先拔掉的坏钉子，暂不 adopt。
  - `[已完成]` R7：`total_mv_log` 单因子排除
    - 实验：只排除 `total_mv_log`
    - 运行号：`selector_quality_repair__moe_train_20260413_184439`
    - 结论：整体弱于 R1.5 基线，也弱于 R5；尤其明显伤到 `trend` 的 `20d/60d` 与 `explorer` 的 `20d/60d`，说明 `total_mv_log` 不是第二颗应优先拔掉的坏钉子，暂不 adopt。
    - 关键证据：
      - 4 trader 平均 `20d excess_vs_eq=+0.0094`，低于 R1.5 的 `+0.0200`，也低于 R5 的 `+0.0145`；
      - 4 trader 平均 `60d excess_vs_eq=-0.0110`，弱于 R1.5 的 `+0.0068`，也弱于 R5 的 `-0.0019`；
      - `trend 60d excess_vs_eq=-0.0605`，明显差于 R1.5 的 `-0.0406`；
      - `explorer 60d excess_vs_eq=+0.0054`，明显差于 R1.5 的 `+0.0404` 与 R5 的 `+0.0476`。
  - `[已完成]` R8：`trend_persistence_10d` 单因子排除
    - 实验：只排除 `trend_persistence_10d`
    - 运行号：`selector_quality_repair__moe_train_20260413_194043`
    - 结论：整体弱于 R1 / R1.5；说明 `trend_persistence_10d` 不是当前股性组里该优先拔掉的坏钉子，反而更像目前唯一还在起骨架作用的有效因子，暂不 adopt。
    - 关键证据：
      - 4 trader 平均 `20d excess_vs_eq=+0.0142`，低于 R1.5 的 `+0.0200`；
      - 4 trader 平均 `60d excess_vs_eq=-0.0056`，弱于 R1.5 的 `+0.0068`；
      - `stable 60d excess_vs_eq=-0.0519`，差于 R1.5 的 `-0.0307`；
      - `trend 60d excess_vs_eq=-0.0689`，差于 R1.5 的 `-0.0406`；
      - 虽然 `opportunistic` 明显改善（`60d excess_vs_eq=+0.1208`），但 `stable / trend / explorer` 同时恶化，不能作为正式主线 adopt。

- 当前已知、不要再重复做的事
  - `[已确认]` 不要再新增新的“整组 one-out”实验；这条路现在信息增量已经很低。
  - `[已确认]` 不要再回头重跑“整组删基本面”；R2 已经证明这是坏方向。
  - `[已确认]` 不要再把 `turnover_rate_f / total_mv_log / circ_mv_log` 绑成一组继续删；R4 已经证明这种删法删多了。
  - `[已确认]` 不要把 `total_mv_log` 当成 `fundamental_snapshot` 线的第二颗坏钉子；R7 已经证明这条路收益不成立。
  - `[已确认]` 不要把 `trend_persistence_10d` 当成当前 `stock_behavior` 线里该优先删除的坏钉子；R8 已经证明去掉它会让整体更差。

- 当前最清晰的实验主线
  - `[已确认]` `turnover_rate_f` 是当前最高优先级嫌疑因子之一。
  - `[已确认]` `circ_mv_log` 不是下一颗应优先拔掉的坏钉子；至少在当前证据下，它对 `explorer` 仍有明显帮助。
  - `[已确认]` `total_mv_log` 不是第二颗应优先拔掉的坏钉子；它会明显拖累 `trend / explorer` 的中长持有期表现。
  - `[已完成]` `fundamental_snapshot` 单因子链路已基本跑明白：当前优先坏钉子是 `turnover_rate_f`，而不是盲删市值因子。
  - `[已完成]` `stock_behavior_daily_frame` 的“继续删唯一有效骨架因子”这条路已基本证伪：`trend_persistence_10d` 不该继续作为主删对象。
  - `[已完成]` `stock_behavior_daily_frame` 主线已切到“供给修复 / 重新引入有效因子”并完成首条生产 adopt：
    - 已确认 `amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 在原始股性日文件里并不缺数；
    - 已定位根因不是“数据源没值”，而是 `v6` 训练链路没有把 `stock_behavior_provider` 真正接进来；
    - 下一步不是继续盲删，而是先验证修线后这 3 个因子能否稳定进入训练、并重新参与质量对照。
    - 当前正式结果（2026-04-16，北京时间）：
      - 已 adopt 到 `trend` 的个性化 scope：排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`
      - 仍保留的 trend 骨架因子：`trend_persistence_10d` 以及经验证不宜删除的趋势帮助因子
      - 人话：这不是“整组删股性”，而是只给 trend 拿掉已验证的历史噪声股性因子，保留有助于趋势赚钱的核心股性信息。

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

- 当前新增修订（2026-04-13 20:47，北京时间）
  - `[已完成]` 已把“正式覆盖率硬门”与“selector 修复实验”解耦：
    - 正式周度 / 正式 LGBM 训练仍默认 `strict`（人话：正式版本必须保证活跃因子真的有数据）；
    - `run_stock_selector_quality_repair.py` 默认改为 `repair_soft_drop`（人话：实验里如果某些活跃新增因子当前全空，就先自动剔除并留痕，不再把整个实验直接卡死）。
  - `[已完成]` 已把新门模式写入训练留痕：
    - `training_parameter_snapshot.new_feature_coverage_gate_mode`
    - `data_quality.gate_mode / soft_dropped_features`
  - `[已完成]` 已把 `style_fit` 从“只做诊断”升级为“监督式小权重正式混分层”：
    - 当前代码事实已确认：
      - `strategies/stock_selector_lgbm_ranker.py::score_candidates_with_lgbm_ranker()` 里，正式排序先把 LGBM 原始分转为截面分位，再按小权重混入监督式 `style_fit`；
      - 只有 `score_style_fit_source=supervised_shadow_model` 且分数有效时才混分；
      - diagnostics 保留 `score_lgbm_raw / score_lgbm_percentile / score_style_fit / score_final`。
    - 期内原则：
      - 默认 `style_fit_formal_blend_weight=0.10`，并限制为小权重；
      - 缺监督式模型、缺单票特征或来源不对时，只能回退纯 LGBM 分位；
      - 后续因子修复对照必须记录本轮是否启用了 style_fit 正式混分，避免和旧纯 LGBM 结果混比。
    - 风险提示：
      - 监督式 `style_fit` 仍不是收益预测主脑，只能辅助区分“票更适合哪个 trader”；
      - `explorer` 仍要按“修复探索型 / 结构修复型探索”继续复核样本质量和标签语义。
  - `[已完成]` 已完成 `trend_persistence_10d` 单因子排除验证（R8）：
    - 运行号：`selector_quality_repair__moe_train_20260413_194043`
    - 结果：整体弱于 `R1 / R1.5`，说明 `trend_persistence_10d` 不是当前该优先拔掉的坏钉子；
    - 人话：之前“只剩它还在生效”并不代表它有罪，反而更像当前股性组里还在撑骨架的那根梁。
  - `[已完成]` 已定位 `stock_behavior_daily_frame` 在 `v6` 训练链路里的真实根因：
    - 当前训练 manifest 实际使用的 `feature_set_version` 是 `stock_selection_features_v6_sector_top3`，不是 `v5`；
    - 但 `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` 里，`stock_behavior_provider` 初始化与按日装配只挂在 `if want_v5:` 分支；
    - 结果是：`trend_persistence_10d` 因为可直接靠价格历史计算还能留下来，但 `amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 需要 `stock_behavior_row`，而这个值在 `v6` 下长期是 `None`；
    - 最终后果：这 3 个因子在 manifest 里被误写成 `non_nan_ratio=0.0`，并被 `repair_soft_drop` 自动剔除。
  - `[已完成]` 已落最小根治代码，避免同类脑裂：
    - 文件：`zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - 改法：把 4 处 `stock_behavior_provider / stock_behavior_map` 的初始化与按日装配条件，从 `if want_v5:` 扩成 `if want_v5 or want_v6:`；
    - 业务含义：不是新起一套 `v6` 特判逻辑，而是把原本该复用的股性供给，在 `v6` 正式接回同一条训练主链。
  - `[已完成]` 已补 Docker 回归测试，锁住后续不回退：
    - 文件：`tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py`
    - 新增测试：
      - `test_iter_ssot_cross_section_ranker_groups_v6_keeps_stock_behavior_features`
      - `test_build_ssot_ranker_datasets_shared_scan_v6_keeps_stock_behavior_features`
    - 当前结果：
      - `docker compose exec -T scheduler sh -lc "cd /app && pytest -q -o addopts='' --no-cov tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py -k 'v6_keeps_stock_behavior_features'"` 已通过。
  - `[已完成]` 已完成修线后的 `R1.5` 口径重跑（运行号：`selector_quality_repair__moe_train_20260413_204716`）：
    - 执行口径：
      - 继续排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`；
      - 继续使用 `repair_soft_drop`，保持与历史对照口径可比。
    - 关键验收结果：
      - 旧版 `R1.5` 里，`amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 在 4 个 trader 下都是 `non_nan_ratio=0.0`，且全部落入 `failing_new_features`；
      - 修线后，这 3 个因子在 4 个 trader 下都恢复到约 `0.9995~0.9998`，并且 `failing_new_features=[]`；
      - 人话：这次已经证明“股性三因子之前是假性断粮，不是真的没数据”。
    - 收益侧结论：
      - 不是“全面变好”，而是“混合改善”；
      - `trend` 的 `20d/60d topk avg_return` 明显转强，说明这 3 个因子里至少有一部分更适合趋势型 trader；
      - `stable / opportunistic / explorer` 整体没有同步改善，说明“把这 3 个因子一股脑全放回去”仍不是最终答案。
  - `[已完成]` 修线后已进入并完成“股性三因子二次细拆”首轮验证：
    - 目标不是再证明链路通不通，而是拆清 `amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d` 里到底谁在帮 `trend`、谁在拖累其他 trader；
    - 推荐顺序（最省心）：
      - 先做 `amplitude_mean_20d` 单因子排除；
      - 再做 `limit_up_like_freq_60d` 单因子排除；
      - 最后做 `crash_tail_ratio_20d` 单因子排除；
    - 只有跑明白这三颗钉子后，才考虑是否进入 `per-trader feature_scope_by_trader`。
  - `[已完成]` 已完成 `amplitude_mean_20d` 单因子排除实验（运行号：`selector_quality_repair__moe_train_20260413_212922`）：
    - 当前事实：
      - 在修线后基线 `204716` 上，继续排除 `amplitude_mean_20d`，其余股性恢复因子保留；
      - `limit_up_like_freq_60d / crash_tail_ratio_20d / trend_persistence_10d` 覆盖率仍约 `0.9996 / 0.9996 / 1.0`，说明这轮结论不是再次被“断粮”污染。
    - 结果结论：
      - 对 `trend`：明显变差，`20d/60d topk avg_return` 从正值重新转回负值，说明 `amplitude_mean_20d` 对趋势型 trader 更像“有帮助的因子”；
      - 对 `stable`：`60d` 侧有一定改善，但 `20d` 侧变差，说明不是稳定收益型万能解药；
      - 对 `opportunistic / explorer`：排序相关指标（`rank_ic / spread`）多有改善，但 `60d topk avg_return` 没有同步变强，说明它更像“提高排序辨识度”，未必直接提高最终挣钱结果。
    - 当前业务判断：
      - `amplitude_mean_20d` 不应被当成“下一颗直接删掉的坏钉子”；
      - 它更像“对 `trend` 有价值、对其他 trader 未必同样有价值”的分化型因子；
      - 下一步优先继续拆 `limit_up_like_freq_60d`，而不是直接 adopt “去掉 amplitude”的版本。
  - `[已完成]` 已完成 `limit_up_like_freq_60d` 单因子排除实验（运行号：`selector_quality_repair__moe_train_20260413_221300`）：
    - 当前事实：
      - 在修线后基线 `204716` 上，继续排除 `limit_up_like_freq_60d`，保留 `amplitude_mean_20d / crash_tail_ratio_20d / trend_persistence_10d`；
      - 其余 3 个股性因子覆盖率仍约 `0.9996 / 0.9996 / 1.0`，`failing_new_features=[]`，说明这轮仍未被“断粮”污染。
    - 结果结论：
      - 对 `stable`：`20d/60d topk avg_return` 有所改善，但 `rank_ic / spread` 明显变差，说明它更像“结果端略有帮助、排序端不稳”；
      - 对 `trend`：明显变差，尤其 `20d/60d topk avg_return` 从修线后基线的正值重新转回更深的负值，说明 `limit_up_like_freq_60d` 对趋势型 trader 也是重要帮助因子；
      - 对 `opportunistic / explorer`：`rank_ic / spread` 大幅改善，但 `60d topk avg_return` 反而更差，说明它更像提升中长排序辨识度，却未转成最终挣钱结果。
    - 当前业务判断：
      - `limit_up_like_freq_60d` 也不应被当成“下一颗全局删除的坏钉子”；
      - 到目前为止，`amplitude_mean_20d` 和 `limit_up_like_freq_60d` 都更像“按 trader 分化”的因子，而不是简单的全局垃圾因子；
      - 下一步优先继续拆 `crash_tail_ratio_20d`，跑完后再统一判断是否进入 `per-trader feature_scope_by_trader`。
  - `[已完成]` 已完成 `crash_tail_ratio_20d` 单因子排除实验（运行号：`selector_quality_repair__moe_train_20260413_225238`）：
    - 当前事实：
      - 在修线后基线 `204716` 上，继续排除 `crash_tail_ratio_20d`，保留 `amplitude_mean_20d / limit_up_like_freq_60d / trend_persistence_10d`；
      - 其余 3 个股性因子覆盖率仍约 `0.9996 / 0.9996 / 1.0`，`failing_new_features=[]`，说明这轮也没有被“断粮”污染。
    - 结果结论：
      - 对 `stable`：`20d/60d topk avg_return` 有一定改善，且 `60d rank_ic / spread` 也比修线后基线更好，说明 `crash_tail_ratio_20d` 更像偏拖累稳定型 trader 的因子；
      - 对 `trend`：`20d/60d rank_ic / spread` 变好，但 `20d/60d topk avg_return` 仍从修线后基线的正值掉回负值，说明它同样不适合简单全局删除；
      - 对 `opportunistic / explorer`：`rank_ic / spread` 继续明显改善，但 `topk avg_return` 没有同步变好，说明它和前两颗因子一样，存在“排序变强 ≠ 最终更赚钱”的分化问题。
    - 当前业务判断：
      - `crash_tail_ratio_20d` 也不是一颗可以简单全局删除的坏钉子；
      - 三颗恢复因子跑完后，当前最稳定的结论已经不是“继续单因子盲删”，而是进入 `per-trader feature_scope_by_trader` 设计。
  - `[已完成]` 股性三因子二次细拆阶段性总判断（截至 `2026-04-13 23:23` 北京时间）：
    - 已跑完：
      - `amplitude_mean_20d` 单因子排除：`212922`
      - `limit_up_like_freq_60d` 单因子排除：`221300`
      - `crash_tail_ratio_20d` 单因子排除：`225238`
    - 共同结论：
      - 三轮都不是“因子断粮”造成的假结果；
      - 三颗因子都没有呈现“全局删除后，4 个 trader 的最终赚钱指标同步变好”的证据；
      - 多数情况下会出现“`rank_ic / spread` 变好，但 `topk avg_return` 不同步变好，甚至更差”的分化现象。
    - 人话总结：
      - 这说明当前 `stock_behavior` 的主要矛盾，已经从“找一颗全局坏钉子拔掉”转成“不同 trader 该吃不同股性输入”；
      - 下一步最该做的，不是继续单因子 one-out，而是把这三颗恢复因子纳入 `per-trader feature_scope_by_trader` 的最小设计与实验范围。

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
      - `style_fit` 不再只停留在诊断字段，而是有独立影子实验留痕、混分参数留痕和正式是否启用的清晰状态。

- 为什么低风险
  - 这是先用现有 SSOT 证据定位“哪组因子在拖后腿”，再走现有 selector 重训 / adopt 主链；
  - 不需要新建第二套选股系统；
  - 不会为了让 RL 好看而把正式股票池偷偷缩成容易赢的作弊范围。

## 10.3）`per-trader feature_scope_by_trader` 最小设计稿（依赖 P2/P5）

- 我们想做什么（目标）
  - 把 selector 从“4 个 trader 长期共吃同一套因子输入”升级成“共用一条训练主链，但允许不同 trader 吃不同的因子范围”，并把原因、证据、当前建议范围全部写进正式留痕。

- 为什么要做（贴近炒股赚钱）
  - 这轮三颗恢复股性因子的实验证明：问题已经不是“找一颗全局坏因子删掉”，而是“同一颗因子对不同 trader 的帮助不一样”。
  - 如果还让 4 个 trader 长期吃几乎同一套题目，最容易出现：排序指标看着改善了，但最终推给 trader 的股票并没有更赚钱，甚至把风格混乱得更严重。
  - 人话：`trend` 应该更像吃“顺趋势赚钱”的题，`stable` 应该更像吃“少踩大坑、回撤更稳”的题，`opportunistic / explorer` 也不该继续被统一输入绑死。

- 做完如何判断有没有用（验收）
  - 至少同时满足：
    - selector manifest / registry / 计划元数据里都能明确读到 `feature_scope_by_trader`
    - 新人或新 AI 打开文档后，能在 5 分钟内回答：为什么要按 trader 分输入、当前每个 trader 倾向保留哪些因子、证据来自哪几轮实验
    - 后续 per-trader 实验不能只让 `rank_ic / spread` 好看，必须同时检查 `20d/60d topk avg_return`
    - 若正式尚未切换到 per-trader 输入，也必须显式写 `shared_scope_all_traders`，禁止留空装作已经做完

- 为什么这是高必要工作
  - `[已确认]` 三颗恢复股性因子都没有呈现“全局删除后，4 个 trader 的最终赚钱指标一起变好”的证据。
  - `[已确认]` 当前最反复出现的问题是：
    - 某些 trader 的 `rank_ic / spread` 变好；
    - 但同一轮里 `topk avg_return` 没同步变好，甚至更差。
  - `[已确认]` 这意味着：当前更像“输入与 trader 风格不匹配”，而不是“这颗因子全局就是垃圾”。

- 当前最小架构（当前结构 -> 目标结构）
  - 当前结构
    - `design_version / feature_set_version / label_family_version / training_profile_id` 共用
    - registry 已支持 `feature_scope_by_trader`，当前 `trend` 已使用个性 scope，其余 trader 暂继续共享 scope
  - 目标结构
    - 核心训练主链仍共用，不新起第二套 selector 系统
    - 在同一 `feature_set_version` 之下，继续小步扩展已验证的 `feature_scope_by_trader`
    - 允许每个 trader 在同一家族版本下吃不同的“保留 / 降权观察 / 暂排除”因子集合，并把每次实验结论写入固定账本
  - 人话
    - 不是把系统拆成 4 套，而是在同一台发动机上，给 4 个 trader 配不同档位和题库

- 当前证据驱动下的“暂定输入倾向”（不是最终正式版，必须留痕）
  - `stable`
    - 暂定方向：优先研究“减少 `crash_tail_ratio_20d` 暴露”
    - 当前理由：去掉 `crash_tail_ratio_20d` 后，`20d/60d topk avg_return` 与 `60d rank_ic / spread` 有改善
    - 风险提醒：`amplitude_mean_20d / limit_up_like_freq_60d` 去掉后虽然部分结果端改善，但排序端变差，不宜直接简单全删
  - `trend`
    - 暂定方向：优先保留 `amplitude_mean_20d` 与 `limit_up_like_freq_60d`
    - 当前理由：去掉这两颗后，`20d/60d topk avg_return` 从正值重新掉回负值，说明它们对趋势型 trader 更像真钱帮助因子
    - 风险提醒：`crash_tail_ratio_20d` 去掉后排序端虽改善，但结果端仍转差，不支持直接全局删除
  - `opportunistic`
    - 暂定方向：优先把 `amplitude_mean_20d` 作为“可降权观察”候选，其余两颗先保守保留
    - 当前理由：去掉 `amplitude_mean_20d` 后，`20d` 侧排序与结果端相对更平衡；去掉 `limit_up_like / crash_tail` 虽让排序大幅改善，但 `60d topk avg_return` 反而更差
    - 风险提醒：不能因为排序指标好看，就把 `limit_up_like / crash_tail` 直接删掉
  - `explorer`（修复探索型 / 结构修复型探索）
    - 暂定方向：优先把 `amplitude_mean_20d` 作为“可降权观察”候选，`limit_up_like / crash_tail` 先不做全局删除
    - 当前理由：去掉 `amplitude_mean_20d` 时，`explorer` 的 `20d/60d topk avg_return` 相对更平衡；而去掉 `limit_up_like / crash_tail` 时，多数只看到排序改善，没有看到最终赚钱同步改善
    - 风险提醒：禁止把 `explorer` 重新理解成“纯探索宽撒网 trader”；它的输入设计必须继续服务“修复探索 / 结构修复”定位

- 强制记录规则（防新人 / 新 AI 忘记）
  - 必须记录 4 类信息：
    - `why`：为什么这个 trader 要吃这组因子（贴近赚钱的人话解释）
    - `what`：当前建议保留 / 降权观察 / 暂排除的因子范围
    - `evidence`：支持这条建议的实验运行号 / manifest / 对照摘要
    - `status`：只是候选建议、影子实验中，还是已经正式 adopt
  - 正式记录位置（写死）
    - 项目契约：`docs/architecture/PROJECT_CONTRACTS.md`
    - 版本治理：`docs/architecture/MODEL_VERSION_REGISTRY.md`
    - 当前实施台账：`fix-rl-3.md`
  - 禁止事项
    - 禁止只在聊天窗口里说“某 trader 适合某因子”，不写回文档
    - 禁止只记录结论，不记录实验运行号与证据路径
    - 禁止新人/新 AI 靠猜测重建 `feature_scope_by_trader`

- 最小契约（Contract First）
  - 训练 manifest 必须新增/透传：
    - `feature_scope_by_trader`
    - `feature_scope_signature_by_trader`
    - `scope_evidence_run_ids`
    - `scope_decision_note`
  - selector registry / adopt 至少必须能读到：
    - `stock_selector_version_id`
    - `feature_scope_by_trader`
    - `feature_scope_signature_by_trader`
  - 计划元数据 `plan_metadata.stock_selection` 至少必须能读到：
    - `stock_selector_version_id`
    - `feature_scope_by_trader`
    - `feature_scope_signature_by_trader`
  - 兼容期默认值
    - 还没正式切 per-trader 时，显式写 `shared_scope_all_traders`

- 工作阶段与工作项
  - 阶段 A：文档与契约先行
    - `[已完成]` 把 `feature_scope_by_trader` 写入 `MODEL_VERSION_REGISTRY.md`
    - `[已完成]` 把 `feature_scope_by_trader` 写入 `PROJECT_CONTRACTS.md`
    - `[已完成]` 把“为什么要做 + 当前 trader 倾向 + 记录规则”写入 `fix-rl-3.md`
  - 阶段 B：最小实现
    - `[已完成]` 在 selector manifest 中补 `feature_scope_by_trader / feature_scope_signature_by_trader`
    - `[已完成]` 在 adopt / registry 中补版本透传
    - `[已完成]` 在计划元数据 `plan_metadata.stock_selection` 中补透传
  - 阶段 C：最小实验
    - `[已完成]` 已为 `run_stock_selector_quality_repair -> lgbm_training_runtime` 补 `per-trader feature_scope_spec_by_trader` 最小实验入口；同一训练主链下，允许不同 trader 按 scope 分批训练并合并进同一 manifest 留痕
    - `[已完成]` 已完成第一轮最小 per-trader 输入实验：`stable` 单独排除 `crash_tail_ratio_20d`，其余 trader 保持 `shared_scope_all_traders`；产物已落 manifest `2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260414_001206.json`
    - `[已完成]` 已把夜间滚动检查结论浓缩回主文档：`00:38` 北京时间确认实验仍健康运行，日志进度停在 `shared_dataset_build / snapshot_day_index=80/350 / overall_progress_pct_est=8.0`，当时粗估 `ETA≈31 分钟`；`00:42` 北京时间确认实验结束并进入 `retrained_pending_adopt`
    - `[已完成]` 已把夜间关键证据统一收口到主文档：实验 scope=`runtime_data/tmp/selector_quality_repair/per_trader_scope_stable_minus_crash_tail_20260414.json`，日志=`runtime_data/tmp/selector_quality_repair/per_trader_scope_stable_minus_crash_tail_20260414_scheduler_iofast.log`，`scope_decision_note=stageC_minimal_experiment: stable reduce crash_tail exposure; trend/opportunistic/explorer stay shared baseline`
    - `[已完成]` 已完成 `20260414_001206` 相对基线 `20260413_204716` 的首轮业务分析；当前结论是：**不建议 adopt**，因为这轮改动没有把“排序更像样”稳定转化成“挑出来的股票更赚钱”
    - `[已完成]` 已确认这轮首轮 `per-trader` 实验只对 `stable` 呈现“长周期少亏一点”的局部改善：`60d topk avg_return` 从 `-0.1892` 回升到 `-0.1585`，但 `20d topk avg_return` 反而从 `-0.0828` 变成 `-0.0950`；这不满足正式 adopt 的要求
    - `[已完成]` 已确认这轮实验对 `trend` 的真钱信号伤害过大：`20d topk avg_return` 从 `+0.0329` 掉到 `-0.0570`，`60d topk avg_return` 从 `+0.0892` 掉到 `-0.1104`；即使 `rank_ic / spread` 表面改善，也不能用这种结果去正式换版
    - `[已完成]` 已确认当前实验存在“排序指标改善、赚钱指标变差”的明显错配：4 trader 平均 `20d topk avg_return` 从 `-0.0602` 变成 `-0.0767`，平均 `60d topk avg_return` 从 `-0.0732` 变成 `-0.1094`；这轮旧实验仍不建议 adopt，但现行读板与晋级判断已升级为 `selector_money_first_v2`，按 trader 风格分别看 `5d/10d/20d/60d` 加权真钱层
    - `[已完成]` 已确认当前“共享 scope trader 同步漂移”的主要根因不是随机波动，而是首轮对照组不公平：`20260414_001206` 相对 `20260413_204716` 并非只改 `stable` 的 `crash_tail_ratio_20d`，还同时把其余 3 个 trader 从 `54` 个特征切回 `59` 个特征，因此不能当成“纯 stable 单变量实验”解释
    - `[已完成]` 已补“公平配对控制实验 + 证据冻结”，并完成更强对照的 `Run A / Run B` 第一组闭环
    - `[已完成]` 已写死旧实验保留口径：此前各轮结果继续保留，但统一视为 `legacy_non_paired_reference`（历史探索证据 / 非公平配对口径），只能作为方向线索，不能直接支持正式 adopt
    - `[已完成]` `opportunistic / explorer` 已先走“降权观察 / 小范围排除”实验，不直接大删
      - `FScope-O`：`opportunistic_minus_amplitude_watch_v1` 已生成观察证据，但 `opportunistic` 加权总分仍为负，不进入生产。
      - `FScope-E`：`explorer` 小范围观察证据显示加权总分仍为负，不进入生产。
      - 当前纪律：这两条只能作为“哪些因子可能不适合某 trader”的负/弱证据，不允许写进正式 registry。

- 公平配对首轮正式结果（`Run A=baseline_shared` vs `Run B1=stable_only_delta`）
  - 我们想做什么（目标）
    - 用同一批正式配对口径，单独回答“只改 `stable` 的候选 scope，是否真的让 `stable` 更会赚钱”。
  - 为什么要做（贴近炒股赚钱）
    - 只有把其他 3 个 trader 锁死不动，才能判断这次因子调整到底是在帮 `stable` 赚钱，还是只是把别的变量一起搅乱了。
  - 做完如何判断有没有用（验收）
    - 先看 `20d/60d top10 avg_return`、再看 `decile_spread`、最后看 `rank_ic_mean`；只要长周期真钱指标没有改善，就不能正式 adopt。
  - 本轮正式证据
    - `Run A` manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260414_103531.json`
    - `Run B1` manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260414_110457.json`
    - `Run A` quality：`runtime_data/stock_selection_quality_history/2026-04-13_stock_selection_quality__selector_quality_repair__moe_train_20260414_103531.json`
    - `Run B1` quality：`runtime_data/stock_selection_quality_history/2026-04-13_stock_selection_quality__selector_quality_repair__moe_train_20260414_110457.json`
  - 业务结论（先说人话）
    - 这轮 `Run B1` 不能 adopt。
    - 原因不是“训练失败”，而是“训练成功了，但 `stable` 真正挑出来的股票更不赚钱了”。
    - 这轮仍然有价值，因为它证明：公平配对实验链路是有效的，且当前这版 `stable` scope 调整方向不对。
  - `stable` 关键结果
    - `5d top10 avg_return`：`0.0127 -> -0.0281`，明显变差。
    - `10d top10 avg_return`：`0.0296 -> -0.0494`，明显变差。
    - `20d top10 avg_return`：`0.0365 -> -0.0948`，明显变差。
    - `60d top10 avg_return`：`0.1324 -> -0.1568`，明显变差。
    - `20d/60d decile_spread` 虽然“少负一些”，但没有转化成前 10 候选股更赚钱，因此不能把这类改善当成 adopt 理由。
  - 其他 trader 结果
    - `trend`：整体接近基线，但 `top10 avg_return` 多数 horizon 略差，说明这轮改动没有带来正外溢收益。
    - `opportunistic / explorer`：结果几乎不变，说明“非目标 trader 强制回共享 scope”的公平配对控制已基本生效。
  - 正式判断
    - 这轮结论应标记为：`paired_control_formal_reference`
    - 但业务结论必须写清：`formal_reference != 可以 adopt`；这轮只是“正式反证”，不是“正式晋级”。
  - 对后续实验设计的直接启发
    - 不要再把当前这版 `stable` scope 当成升级候选。
    - 后续 `Run B2` 应继续只改 `trend`，保持同批同口径，避免再回到旧的非公平比较。
    - 后续若继续修 `stable`，应回到更细的“弱因子小步排除 / 降权”路线，而不是沿用这版 scope 直接推进。
    - 对 shared build 加速的直接启发
      - 这轮最耗时阶段仍是 `shared_dataset_build`（人话：同批实验重复准备共享训练数据）。
      - 后面只要继续跑 `Run A / Run B1 / Run B2` 这类正式配对实验，就会高频重复这一步。
      - 因此“同批配对实验复用 shared dataset build”仍是明确待办，不是可有可无的小优化。

- 公平配对第二批结果补记（`pair_20260416_fscope_batch2_20260416_122430`，北京时间 2026-04-16，已完成）
  - 我们想做什么（目标）
    - 继续判断第二批正式配对里，当前共享基线与 `FScope-O` 是否给 `opportunistic` 带来新的正式正证据。
  - 为什么要做（贴近炒股赚钱）
    - 如果 `opportunistic` 没有拿到能提升真钱收益的独立证据，就不该继续盲目扩它的因子实验，否则只会继续烧时间，却没有更会赚钱的股票池。
  - 做完如何判断有没有用（验收）
    - 继续先看 `selector_money_first_v2` 下按 trader 风格加权的真钱层，再看 `breadth_layer / pool_health_layer`；只有形成明确正证据，才值得继续开第三轮。
  - 本轮正式证据
    - 运行号：`selector_quality_repair__20260416T042541Z`
    - repair：`runtime_data/stock_selector_quality_repair_history/2026-04-16__selector_quality_repair__20260416T042541Z.json`
    - 当前落盘角色：`paired_control_role=baseline_shared`
  - 当前业务结论（写死，防遗忘）
    - 这轮可以分析，但没有形成新的可 adopt 正证据。
    - `stable` 仍是小幅正，但整体不够强；`trend / opportunistic / explorer` 仍偏负，整体 `profitability_gate` 继续是 `fail`。
    - 这轮更像“共享正式对照基线补记”，不是新的 `opportunistic_only_delta` 正证据。
  - 对独立 trader 因子设计的直接启发
    - `FScope-T` 的 trend 正证据仍然成立，不能遗忘；
    - 但 `opportunistic / explorer` 当前还没有拿到像 `trend` 那样清晰的独立正片段；
    - 因此当前不建议直接开第三轮扩组，应先做 shared build 第三版提速，再设计下一轮真正有业务价值的独立 trader 实验。

- 公平配对第二轮正式结果（`Run A=baseline_shared` vs `Run B2=trend_only_delta`）
  - 我们想做什么（目标）
    - 用同一批正式配对口径，单独回答“只改 `trend` 的候选 scope，是否真的让 `trend` 更会赚钱”。
  - 为什么要做（贴近炒股赚钱）
    - 只有把 `stable / opportunistic / explorer` 全部锁死，才能知道这次 `trend` 的因子删改，到底是在帮趋势型 trader 赚钱，还是只是让排序指标看起来更好看。
  - 做完如何判断有没有用（验收）
    - 继续先看 `20d/60d top10 avg_return`，再看 `decile_spread / rank_ic_mean`；只要真钱结果没有形成明确改善，就不能正式 adopt。
  - 本轮正式证据
    - `Run A` manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260414_103531.json`
    - `Run B2` manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260414_125745.json`
    - `Run A` quality：`runtime_data/stock_selection_quality_history/2026-04-13_stock_selection_quality__selector_quality_repair__moe_train_20260414_103531.json`
    - `Run B2` quality：`runtime_data/stock_selection_quality_history/2026-04-13_stock_selection_quality__selector_quality_repair__moe_train_20260414_125745.json`
  - 本轮 scope
    - `Run B2` 当前只对 `trend` 排除 `crash_tail_ratio_20d`；
    - scope 文件：`runtime_data/tmp/selector_quality_repair/per_trader_scope_trend_minus_crash_tail_20260414.json`
    - 人话：这轮不是“趋势型全改一大堆”，而是只反证一条最小趋势候选分支。
  - 业务结论（先说人话）
    - 这轮 `Run B2` 也不能 adopt。
    - 原因不是完全没有任何局部改善，而是：`60d` 虽有一点回升，但中短周期没有同步改善，且 `60d top10 avg_return` 仍然为负。
    - 这轮最大价值是“正式反证”：说明 `trend` 这条 `minus_crash_tail` 分支当前不值得继续升级为正式版本。
  - `trend` 关键结果
    - `5d top10 avg_return`：`-0.0080 -> -0.0107`，变差。
    - `10d top10 avg_return`：`-0.0162 -> -0.0199`，变差。
    - `20d top10 avg_return`：`-0.0539 -> -0.0540`，几乎无改善，略差。
    - `60d top10 avg_return`：`-0.1102 -> -0.1004`，有小幅改善，但仍明显为负。
    - `60d rank_ic / spread` 虽有改善，但没有把 `trend` 的真钱结果稳定拉正，因此不能把这类改善当成 adopt 理由。
  - 其他 trader 结果
    - `stable / opportunistic / explorer` 与 `Run A` 基本一致，说明这轮公平配对控制有效，没有再次出现“名义只改 trend，实际上别的 trader 也被带偏”的问题。
  - 正式判断
    - 这轮同样应标记为：`paired_control_formal_reference`
    - 但业务结论必须写清：`formal_reference != 可以 adopt`；这轮是“正式反证”，不是“正式晋级”。
  - 对后续实验设计的直接启发
    - 不要继续把 `trend_minus_crash_tail_v1` 当成当前正式升级候选。
    - `trend` 线当前更该优先保留 `amplitude_mean_20d / limit_up_like_freq_60d` 这类已被反证为“删了更差”的趋势帮助因子。
    - 后续 `trend` 修法应更多朝“保留趋势帮助因子、避免用排序端好看替代真钱改善”这条线推进。
  - 对 shared build 加速的直接启发
    - 这轮虽已把第一版 shared build cache 真正写出来，但首轮体感仍更慢；
    - 当前根因不是“加速无效”，而是第一版 cache 过重：当前目录 `runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache/pair_20260414_formal_scope_stable_v1__ac1f76e4` 体量约 `2.69GB`；
    - 后续不做复杂迁移，直接删除这份旧重型 cache，再做第二版轻量化实现更省心。

- 公平配对实验统一入口与读结果说明（固定说明）
  - 我们想做什么（目标）
    - 让后续任何人都能用同一个入口跑正式公平配对实验，并知道正式结果该去哪里看。
  - 为什么要做（贴近炒股赚钱）
    - 如果入口散、结果读取位置也散，最直接后果就是：同样做了实验，却容易把临时日志、临时 cache、`last.json` 混成正式证据，最后误判哪些因子真的更赚钱。
  - 做完如何判断有没有用（验收）
    - 至少要能回答 3 件事：
      - 用哪个工具开跑；
      - 同批 `Run A / Run B / Run B2` 怎样保持同一批次身份；
      - 哪些文件才是正式结果，哪些只是临时提速缓存。
  - 统一入口
    - 工具入口固定为：`tools/run_stock_selector_quality_repair.py`
    - 同批正式配对实验必须共用同一个 `retrain_paired_control_run_id`
    - 角色固定使用：
      - `baseline_shared`
      - `stable_only_delta`
      - `trend_only_delta`
    - 人话：同一批实验要拿同一个“批次编号”，系统才知道哪些共享备料可以安全复用。
  - 提速生效条件
    - 只要同批实验共用同一个 `retrain_paired_control_run_id`，训练主链就会自动尝试复用 `shared_dataset_build`；
    - 不需要再额外加第二套命令开关；
    - 若 scope / 窗口 / 关键请求签名不同，则自动回退为重建，不会强行误复用。
  - 正式结果去哪里看
    - repair 总表：`runtime_data/stock_selector_quality_repair_last.json`
    - repair 历史：`runtime_data/stock_selector_quality_repair_history/*.json`
    - manifest：`runtime_data/stock_selection_lgbm_ranker/*_lgbm_ranker_manifest__*.json`
    - 冻结质量证据：`runtime_data/stock_selection_quality_history/*.json`
    - 正式读板顺序：先看冻结质量证据，再看 manifest，再看 repair history；`last.json` 只当最新入口，不当唯一证据。
  - 临时提速缓存去哪里看
    - 路径：`runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache/<paired_control_run_id_sanitized>/`
    - 作用：只负责同批实验提速，不是正式 adopt 证据。
    - 清理：随着公平配对 history 的保留上限一起清理，避免越堆越多。

- 当前新增修订（2026-04-14，北京时间）
  - 我们想做什么（目标）
    - 把当前 per-trader 输入实验，从“能跑出结果”升级为“能公平解释、能长期复盘、能服务真钱 adopt 判断”的正式实验链路。
  - 为什么要做（贴近炒股赚钱）
    - 如果实验对照不公平、证据又会被 `last.json` 覆盖，最直接后果就是：同样烧了训练窗口，却说不清哪次改动真的让 trader 更会赚钱，后续就很难稳定晋级正式版本。
  - 做完如何判断有没有用（验收）
    - 至少同时满足：
      - `Run A / Run B` 只在目标差异点上不同；
      - manifest / repair 总表都能指到该轮冻结证据，不再只依赖会被覆盖的 `last.json`；
      - adopt 判断使用 `selector_money_first_v2`：先看各 trader 的 `final_score_layer.by_trader[*].weighted_total_score` 与核心窗口真钱改善，再把 `profitability_gate` 当整体健康提示；
      - 复盘时能明确回答“哪一处改动导致哪一个 trader 的真钱结果变好/变坏”。
  - 旧证据保留原则（防止误删 + 防止误用）
    - 之前的 one-out / shrink / 首轮 per-trader 实验全部保留；
    - 但必须统一打上 `legacy_non_paired_reference` 标签；
    - 只有后续 `Run A / Run B` 这类正式公平配对结果，才允许写成 `paired_control_formal_reference` 并进入正式 adopt 判断。

- 当前因子测试方法需要修订的 4 个问题（写死，后续必须逐项修）
  - 问题 1：单变量实验不够“单”
    - 当前后果：会把多处一起变化误解释成某一颗因子的作用，直接污染业务判断。
    - 修法：下一轮开始，所有 per-trader scope 实验必须采用配对控制；除目标差异外，其余 `feature_cols / feature_set_version / date_window / training_profile` 完全一致。
  - 问题 2：质量证据没有真正冻结
    - 当前后果：manifest / repair 总表虽然有摘要，但路径默认指向 `stock_selection_quality_last.json`，后续容易被新实验覆盖，影响复盘可信度。
    - 修法：从本轮开始补“冻结质量快照路径”字段；manifest、repair 总表、读板摘要优先引用该轮 `history_path`，而不是只指向 `last.json`。
  - 问题 3：缺少正式的配对对照模板
    - 当前后果：每轮实验都要临时靠人脑解释“这次到底改了几处”，新人或新 AI 很容易误判。
    - 修法：在 `fix-rl-3` 固化标准模板：
      - `Run A`：全共享正式对照；
      - `Run B1`：只改 `stable`；
      - `Run B2`：只改 `trend`；
      - 若后续扩展到 `opportunistic / explorer`，也必须保持同样模板，不允许自由发挥。
  - 问题 4：读板与 adopt 判断仍可能被排序指标误导
    - 当前后果：`rank_ic / spread` 变好时，最容易误以为 selector 变强，但真实挑出来的股票未必更赚钱。
    - 修法：继续把按 trader 风格加权后的 `5d/10d/20d/60d topk_avg_return` 和 `final_score_layer.by_trader[*].weighted_total_score` 放在第一层；`profitability_gate / mean_cand_minus_eq_ret` 只做整体股票池健康提示；`rank_ic / spread` 降级为“辅助解释指标”，禁止单独支持 adopt。

- 下一轮公平配对控制实验（推荐方案，最省心）
  - `Run A`：全共享正式对照
    - 4 个 trader 全部使用 `shared_scope_all_traders`；
    - 目标：作为真正公平的共同基线。
  - `Run B1`：只改 `stable`
    - 仅 `stable` 应用候选 scope；`trend / opportunistic / explorer` 完全复制 `Run A` 输入。
    - 目标：只回答“这处 stable scope 是否真的让 stable 更会赚钱”。
  - `Run B2`：只改 `trend`
    - 仅 `trend` 应用候选 scope；其余 3 个 trader 与 `Run A` 完全一致。
    - 目标：只回答“这处 trend scope 是否真的让 trend 更会赚钱”。
  - 共同约束
    - 同一批次里必须锁死：
      - `feature_set_version`
      - `date_window`
      - `sample_time_decay / market_state_weight`
      - `new_feature_coverage_gate_mode`
      - 非目标 trader 的 `effective_feature_cols`
    - 任何不满足该约束的实验，都不得写成“配对控制结论”。

- 证据冻结最小契约（Contract First）
  - manifest / repair 总表至少必须新增或优先透传：
    - `stock_selection_quality_frozen_snapshot_path`
    - `stock_selection_quality_history_path`
    - `paired_control_run_id`（若属于配对实验）
    - `paired_control_role`（`baseline_shared` / `stable_only_delta` / `trend_only_delta`）
  - 兼容期说明
    - 旧字段 `stock_selection_quality_snapshot_path` 仍可保留用于兼容；
    - 但后续读板、复盘、adopt 判断必须优先读取冻结字段，不再以 `last.json` 作为单一证据。
  - 证据保留数量控制（防止越积越多）
    - 不做“永久无限保留”；
    - 推荐默认保留：
      - 最近 `12` 组公平配对实验冻结快照；
      - 最近 `3` 次成功 LGBM 因子对照索引引用到的冻结快照；
      - 当前正式 adopt 版本与当前 challenger（挑战者）版本引用到的冻结快照；
      - 其余超出上限的旧冻结快照进入可清理候选。
    - 人话：保留“最近够对比、正式还在用、复盘必须看”的那部分，不把历史垃圾一直堆下去。

- 工作项（本轮新增）
  - `[已完成]` 已为 `lgbm_training_runtime / run_stock_selector_quality_repair` 补冻结质量快照优先字段，并补对应 Docker 定向测试。
  - `[已完成]` 已为 per-trader 最小实验入口补 `paired_control_run_id / paired_control_role` 留痕，并补 manifest / repair 定向测试。
  - `[已完成]` 已落第一组公平配对实验最小执行编排：
    - `run_stock_selector_quality_repair` 会按 `paired_control_role` 自动把非目标 trader 强制回写为 `shared_scope_all_traders`
    - 防止再次出现“名义上只改 stable，实际上 trend / opportunistic / explorer 也被一起改了”的不公平对照
  - `[已完成]` 按正式数据开跑第一组公平配对实验：
    - `[已完成]` `Run A=全共享正式对照`
    - `[已完成]` `Run B1=只改 stable`
    - `[已完成]` `Run B2=只改 trend`
  - `[已完成]` 更新质量读板 / adopt 判断说明：默认按“三层真钱 + 一层风险 + 一层解释”顺序读板，并以 `selector_money_first_v2` 的 per-trader 加权总分为主。
    - 三层真钱层固定含义：
      - 第一层：按 trader 风格加权的 `5d/10d/20d/60d topk avg_return`，看最前排尖子生是否真能按该 trader 风格赚钱
      - 第二层：`pred_top20pct_vs_equal_weight_group_mean` 或等价前排宽口径，看前排整体是否稳定优于组内等权
      - 第三层：`profitability_gate + mean_cand_minus_eq_ret`，看整体候选池是否持续优于等权瞎买
    - 明确窗口优先级：
      - 不再用全体 trader 统一的 `20d / 60d` 硬卡口；
      - `stable` 更偏 `20d/60d`，`trend` 更偏 `10d/20d/60d`，`opportunistic` 更偏 `5d/10d/20d`，`explorer` 更偏 `5d/10d/20d` 的结构修复确认；
      - 第三层异常观察：`1d / 3d` 只用于发现极端短期失真，不进入正式 adopt 主判断
      - 最终 adopt 证据看 `acceptance_summary.final_score_layer.by_trader[*].weighted_total_score` 与对应 trader 的核心窗口改善，而不是单独盯 `20d/60d`。
    - 明确真钱层关系：
      - `top10/topk` 不是唯一标准，只代表最前排少数股票
      - 前排宽口径用于压制“少数股票偶然暴涨/暴跌”带来的误判
      - `mean_cand_minus_eq_ret` 用于回答“整个股票池本身是否真的比等权更强”
    - 明确排序指标定位：
      - `rank_ic / decile_spread` 只做辅助解释
      - 禁止出现“长窗口真钱未改善，但仅因排序更好看就 adopt”的判断
    - 人话：先确认“最前排股票会赚钱、前排整体也会赚钱、整个股票池也没输给等权”，再看“模型是否也更会排序”。
  - `[已完成]` 已补公平配对历史数量控制的最小安全版本：
    - 默认只保留最近 `12` 组公平配对 `run_id` 的 repair history；
    - 超出上限且不再被保留 report 引用的独占冻结快照会自动清理；
    - 共享中的正式 adopt / challenger / 最近 3 次成功 LGBM 对照索引锚点清理，后续再接上，避免这一步做得过猛。
    - 当前补强（2026-04-16，北京时间）：已新增独立因子矩阵 `runtime_data/stock_selector_factor_matrix.json`，正式因子设计不再依赖会刷新的 `last.json`，后续清理 history 时仍能保留“当前生产应该是什么样”的恢复锚点。
  - `[已完成]` 同批配对实验复用 `shared_dataset_build`
    - 已在 `lgbm_training_runtime` 落最小实现：同一 `paired_control_run_id` 下自动尝试命中 `runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache/`
    - 范围只限同一批 `Run A / Run B / Run B2...` 的共享数据准备复用，不扩成跨批次全局缓存；
    - 旧 run_id 被保留上限清理时，会同步清理对应 shared build 临时 cache 目录，避免堆积。
    - `[已确认]` 第一版实现方向对，但首轮 cache 过重：本批次已写出约 `2.69GB` 的旧重型 cache；第二版轻量化不做迁移脚本，直接删除旧重型 cache 后再实现更省心。
  - `[已完成]` 固化“实验入口 + 去哪里读正式结果”的固定说明
    - 统一入口继续使用 `tools/run_stock_selector_quality_repair.py`
    - 正式结果继续优先读取 `manifest + stock_selection_quality_history + repair history`，不把临时 cache 目录当成正式证据。
  - `[已完成]` shared build 第二版轻量化
    - 目标：保留“同批复用”方向，但去掉首轮 `2.69GB` 级重型 cache 的副作用；
    - 约束：不写复杂迁移脚本，不保留旧重型 cache；确认不用后直接删除。
    - 已执行：旧重型 cache 目录 `runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache/pair_20260414_formal_scope_stable_v1__ac1f76e4` 已直接删除，避免继续占盘。
    - 已实现：`lgbm_training_runtime` 在 cache 写盘前自动做数值压缩：
      - 浮点数组统一降为 `float32`
      - 小整数标签优先压成 `uint8 / int16 / int32`
      - cache schema 升级为 `paired_control_shared_dataset_build_v2`
      - cache storage mode 留痕为 `compact_numeric_arrays`
    - 已验证：Docker 定向测试
      - `docker compose exec -T scheduler_iofast sh -lc "pytest tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py tests/unit/tools/test_run_stock_selector_quality_repair.py -q"`
      - 结果：`15 passed`
  - `[已完成]` shared build 第三版：本地层缓存版
    - 目标：继续保留同批配对实验复用，但把重 I/O 临时 cache 从 `/app` 的 9p 慢路径切到容器本地可写层，减少宿主机共享目录读写开销。
    - 人话：正式结果还写回项目目录，但最慢的临时共享备料先放容器本地盘，不再挤 `G:` 的共享挂载。
    - 当前落地：
      - `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT` 新增为 selector shared build cache 的单独根路径环境变量；
      - `scheduler_iofast / heavy` 默认使用：`/tmp/selector_quality_repair/shared_dataset_build_cache`
      - `lgbm_training_runtime / run_stock_selector_quality_repair / show_stock_selection_quality_summary` 已统一改为优先读取该根路径；
      - 不写 `trad_data/unified` 只读快照，不改变正式 manifest / repair / 冻结质量证据路径。
    - 当前业务判断：
      - 这比直接把 D 盘 bind mount 进容器更稳，因为 D 盘走进容器大概率仍要穿过宿主机共享挂载；
  - `[已完成]` shared build 不完整产物 fail-fast
    - 当前状态（2026-04-16，北京时间）：`lgbm_training_runtime` 已新增 shared build 完整性校验；若 `shared_dataset_build_profile.daily_snapshot_read.calls` 明显少于窗口应有 `snapshot_days`，或不足以支撑 `61` 日特征预热 + trader 对应 lookahead，则直接判为 `shared_dataset_build_incomplete`，不再继续训练，也不再写入新的 paired-control cache。
    - 人话：以后共享备料只扫到半截，就会当场失败说明白，不会再把半成品 cache 当正式训练原料继续跑。
    - 正式验收（2026-04-16，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py tests/unit/tools/test_run_stock_selector_quality_repair.py -q`。
    - 事故复盘：失败批次 `pair_20260416_fscope_t_p0p3_20260416_1855` 的 shared build 窗口应有 `352` 个交易日，但坏产物里 `daily_snapshot_read.calls=53`，导致 `stable/trend/opportunistic/explorer` 训练分组全部为 `0`，后续 delta 又因为没有可用 baseline 变成 `paired_control_baseline_missing`。
    - 重跑结果（2026-04-16，北京时间）：新批次 `pair_20260416_fscope_t_retry_20260416_1958` 已成功完成 `baseline_shared + FScope-T`；baseline manifest=`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260416_201134.json`，delta manifest=`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260416_210150.json`。
    - 重跑验证：baseline / delta 的 `snapshot_days=353`、`daily_snapshot_read.calls=353`，4 个 trader 均成功形成训练/验证/测试分组；delta 命中 baseline 共享备料复用，非目标 trader 分数保持完全不变。
    - FScope-T 业务结论：只改 `trend` 后，trend 综合总分从 `-0.0187` 提升到 `+0.0102`，加权 top10 从 `-0.0540` 提升到 `+0.0429`；5d/10d/20d/60d topk_avg_return 分别提升约 `+0.0217 / +0.0405 / +0.0868 / +0.1994`。这轮已进入 `trend` 个性因子，并已写入正式 selector registry；整体 `profitability_gate=fail` 只作为全局股票池健康提示，不再阻断该 per-trader 小步生产更新。
  - `[已完成]` 固化共享因子 / 个性因子晋级规则与实验账本
    - 固定账本：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
    - 独立机器矩阵：`runtime_data/stock_selector_factor_matrix.json`
    - 固定规则：对全部 trader 有益则纳入共享因子；对 `1~3` 个 trader 有益则纳入对应 trader 个性因子；对某 trader 负面则禁止给该 trader 使用；无效实验记录为 `rejected`，短期不重复测试。
    - 当前状态：`FScope-T / trend_minus_legacy_noise_keep_core_v1` 已登记为 `trend` 个性因子；后续不再把它当“只是候选证据”反复讨论。
    - 生产落地（2026-04-16，北京时间）：正式 registry 已切到 `lgbm_ranker__2026-04-13__selector_quality_repair__moe_train_20260416_210150`；`runtime_data/stock_selector_registry__global.json` 的 `metadata.feature_scope_by_trader.trend=trend_minus_legacy_noise_keep_core_v1`，其他 trader 继续是 `shared_scope_all_traders`。
    - 设计修订（2026-04-16，北京时间）：因子矩阵必须是独立文件，不放进频繁刷新的 `stock_selector_quality_repair_last.json`；`last/history/recent_success` 继续做运行报告，`stock_selector_factor_matrix.json` 才是长期恢复 trader 因子设计的机器账本。
    - 代码落地（2026-04-16，北京时间）：`tools/run_stock_selector_quality_repair.py` 已自动维护 `runtime_data/stock_selector_factor_matrix.json`；当前矩阵已生成，能读到 `current_production`、`active_scopes_by_trader`、`experiment_records`、`negative_factors_by_trader`、`rejected_experiments`。
    - 回填入口（2026-04-16，北京时间）：已新增 `tools/run_stock_selector_quality_repair.py --rebuild-factor-matrix-from-history`，用于从 `runtime_data/stock_selector_quality_repair_history/*.json` 重建独立矩阵；只改机器账本，不重训、不 adopt、不删除 registry。
    - 当前真实回填结果（2026-04-16，北京时间）：`history_reports_scanned=37 / experiment_record_count=37 / pending_review_count=4 / current_production_version_id=lgbm_ranker__2026-04-13__selector_quality_repair__moe_train_20260416_210150`；baseline 参考记录不再误进待复核，已 adopt 的同 manifest 记录会从待复核里清掉。
    - 当前验收（2026-04-16，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/tools/test_run_stock_selector_quality_repair.py --no-cov`，结果 `22 passed`；此前组合验收 `tests/unit/tools/test_run_stock_selector_quality_repair.py tests/unit/tools/test_show_stock_selection_quality_summary.py tests/ui/pages/test_stock_selection_quality_page.py tests/unit/zservices/trading/test_stock_selector_config_registry.py --no-cov`，结果 `28 passed`。
  - `[已完成]` shared build `P0-P3` 最小实现（2026-04-16，北京时间）
    - 目标：
      - 不是再拍脑袋猜“为什么 shared build 慢”
      - 而是先把热点量出来，再用最小改动减少 selector 配对实验的重 I/O 和 Python 重循环开销。
    - 当前落地：
      - `P0`：`zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
        - 已新增 `shared_dataset_build_profile`
        - 会记录 `daily_snapshot_read / fundamental_snapshot_load / margin_snapshot_load / fina_snapshot_load / stock_behavior_and_sector_warmup / sector_feature_batch_lookup / tradability_filter / per_symbol_feature_build / group_finalize_numpy`
      - `P1`：`zservices/sector/sector_feature_provider.py`
        - 已新增 `get_stock_sector_features_map(...)`
        - shared build 现在优先按天批量拿一整天股票的板块特征，不再默认逐股重复查
      - `P2`：
        - 已把 shared build 的 `pd.DataFrame(group_rows) -> to_numpy()` 中间层替换成直接矩阵构建
        - 人话：少做一次大表来回拷贝，减少纯 Python / pandas 搬运时间
      - `P3`：
        - 已把 `market_env / sector_summary` 预先整理成“按日期查表”
        - 已把 `fundamental / margin / fina / stock_behavior / sector_feature` 收口为日级内存物料，股票循环里优先走内存查表
    - 当前验收：
      - Docker 定向测试：
        - `docker compose exec -T scheduler_iofast sh -lc "cd /app && pytest -q tests/unit/tools/test_run_stock_selector_quality_repair.py tests/unit/tools/test_show_stock_selection_quality_summary.py tests/ui/pages/test_stock_selection_quality_page.py tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py --no-cov"`
      - 结果：全部通过
      - 已新增守护测试：
        - 若 shared build 又退回逐股板块查询，测试会报警
        - 若 `shared_dataset_build_profile` 丢失，测试会报警
  - `[已完成]` compare off-eval cache 同类快层化（position sizing / max position size / exit policy）
    - 目标：把 3 类可重建的长窗对照 `offline_eval cache` 从默认慢路径移到容器本地快层，避免后续治理/回放继续挤占 `/app/runtime_data`。
    - 当前落地：
      - `position_sizing_mode_offline_compare_service`
      - `max_position_size_offline_compare_service`
      - `exit_policy_offline_compare_service`
      - 统一新增显式环境变量入口：`*_OFF_EVAL_CACHE_ROOT`
      - `scheduler / scheduler_iofast / heavy` 默认指向 `/tmp/*/off_eval_cache`
    - 约束：
      - 正式 `last/history/batch` 结果仍回写 `/app/runtime_data`
      - 只有可重建 `off_eval cache` 迁快层，不新增第二套正式证据
    - 已验证：
      - Docker 定向测试会锁住“默认复用 + 环境变量覆盖快层根路径”两条语义，避免未来回退到写死慢盘。
  - `[已完成]` 旧慢盘残留安全清理（2026-04-16，北京时间）
    - 已删除已被新快层方案替代、且不属于正式证据的旧目录：
      - `runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache`
      - `runtime_data/position_sizing_mode_offline_compare_off_eval_cache`
      - `runtime_data/max_position_size_offline_compare_off_eval_cache`
      - `runtime_data/exit_policy_offline_compare_off_eval_cache`
    - 删除前提：
      - 当前正式容器默认已改走 `/tmp/*`
      - 正式 `last/history/batch/manifest/repair` 证据路径不依赖这些目录
    - 清理结果：
      - `runtime_data/tmp/selector_quality_repair` 从约 `9.3G` 降到约 `4.9M`
    - 人话：
      - 删掉的是“旧缓存壳子”，不是正式结果账本。
  - `[已完成]` 机器资源可选加速路线审计（2026-04-16，北京时间）
    - 当前机器事实：
      - 宿主机可见物理内存约 `93.61G`
      - `D:` 盘剩余约 `829.96G`
      - Docker 容器内 `/app` 仍是 `9p` 宿主机共享挂载，`/tmp` 走容器本地 overlay 快层
    - 当前结论：
      - 推荐继续优先用 `/tmp` + Linux 页缓存
      - 若后续某类 cache 长期复用价值高，优先评估 Docker named volume
      - 当前不推荐先把 `D:` bind mount 进容器当快盘；因为这大概率仍会穿过宿主机共享挂载，收益不稳定
  - `[已完成]` `sector_feature_provider` 重 I/O 审计（2026-04-16，北京时间）
    - 当前占盘：
      - `cache/sector_feature_provider` 约 `1.1G`
      - 其中：
        - `default/stock_feature_frame` 约 `1.1G`
        - `default/range_summary` 约 `12M`
    - 当前根因：
      - 主体不是“大文件”，而是约 `45244` 个 `stock_feature_frame/*.pkl` 小缓存长期堆积
      - 当前默认路径仍在 `/app/cache/sector_feature_provider`，属于 `9p` 慢路径
    - 主要消费者：
      - `stock_selection_lgbm_ranker_ssot_dataset_service`
      - `rl_training_runtime`
      - `trading_plan_generation_service`
      - `sector_validation_service`
      - `sector_env_training_runtime`
    - 当前业务判断：
      - 这是下一批最值得处理的重 I/O 候选
      - 但因其被多条正式链路复用，风险高于 compare cache，不建议不调研就直接改
    - 下一步推荐：
      - 先为 `sector_feature_provider` 增加显式 `SECTOR_FEATURE_PROVIDER_CACHE_ROOT`
      - 再优先评估 `scheduler_iofast / heavy` 使用 Docker volume 或 `/tmp` 的最小实现
  - `[已完成]` `sector_feature_provider` 快层根路径最小实现（2026-04-16，北京时间）
    - 当前落地：
      - `zservices/sector/sector_feature_provider.py` 已新增显式环境变量：`SECTOR_FEATURE_PROVIDER_CACHE_ROOT`
      - `scheduler_iofast / heavy / scheduler / app / api` 当前正式统一使用：`/tmp/sector_feature_provider_cache`
      - 未改 `SectorFeatureProvider` 对外调用契约，只改默认缓存根路径解析
    - 当前业务含义：
      - 正式计算语义不变
      - 只是把可重建的板块特征缓存从 `/app/cache` 的 9p 慢路径迁到容器本地快层
    - 必须继续验证：
      - Docker 容器内默认根路径是否生效
      - 共享调用链（LGBM / RL / trading plan / validation）定向测试是否通过
    - 当前闭环结果（2026-04-17，北京时间）：
      - `[已完成]` `app / scheduler / api` 已补齐容器环境变量覆盖，并已强制重建容器确认生效
      - `[已完成]` Docker 定向回归通过：`42 passed`
      - `[已完成]` 旧慢盘残留 `cache/sector_feature_provider` 已安全删除
      - `[已完成]` 容器内最小冒烟已确认新缓存写入 `/tmp/sector_feature_provider_cache`，不再依赖 `/app/cache/sector_feature_provider`
    - 人话：
      - 这条热点现在已经不是“先改了一半、以后可能还会回流”的状态，而是完成了“新流量走快层 + 旧慢盘残留清掉”的最小永久修复闭环
  - `[已完成]` `/tmp` 统一读板 + 轻量清理工具最小闭环（2026-04-16，北京时间）
    - 目标：
      - 给容器本地快层补一套正式“怎么看占盘、怎么安全清理”的最小工具，而不是继续靠人工 `du/find/rm`
    - 当前落地：
      - 已新增：`tools/show_tmp_storage_summary.py`
      - 已新增：`tools/cleanup_tmp_storage.py`
      - 已新增对应单测：`tests/unit/tools/test_tmp_storage_tools.py`
      - 已把工具入口登记进：`tools/readme-tools.md`
    - 当前边界：
      - `show_tmp_storage_summary.py` 只读，不改任何文件
      - `cleanup_tmp_storage.py` 默认 `dry-run`，只在显式 `--apply` 时删除
      - 只清理白名单一级目录下的二级子目录，不碰未知目录和正式证据
    - 当前验收（2026-04-16，北京时间）：
      - Docker 定向单测通过：`tests/unit/tools/test_tmp_storage_tools.py --no-cov`，结果 `4 passed`
      - `scheduler_iofast` 容器内读板冒烟通过：`show_tmp_storage_summary` 输出 `summary_rows=10`
      - `scheduler_iofast` 容器内清理 dry-run 冒烟通过：`cleanup_tmp_storage` 生成 dry-run receipt，不执行删除
  - `[已完成]` 测试残留与 `tmpfs` 试点设计收口（2026-04-17，北京时间）
    - 已确认 `cache/test` 属于 `PathManager.is_testing=true` 下的测试隔离缓存残留，不属于正式证据层；当前可按测试残留清理
    - 已确认 `runtime_data/tmp` 当前主要是 run receipts / rl batch / handoff 等事实账本，不属于优先 `tmpfs` 挂点
    - 已确认当前 `tmpfs` 最小高收益试点应只挂：
      - `/tmp/selector_quality_repair/shared_dataset_build_cache`（`4G`）
      - `/tmp/rl_training_prepared`（`2G`）
    - 已明确不推荐：
      - 整个 `/tmp`
      - `runtime_data/tmp/run_receipts`
      - `runtime_data/tmp/rl_training_batch`
      - `cache/data`
  - `[已完成]` 测试残留清理 + `tmpfs` 试点落地（2026-04-17，北京时间）
    - 已安全删除测试残留：
      - `cache/test`
      - `cache/test_persistent_persistent`
      - `temp/team_gate_apply_18m`
      - `temp/stock_selection_history_legacy_backup`
    - 当前清理判断：
      - `cache/test*` 属于 `PathManager.is_testing=true` 下的测试隔离缓存，不属于正式证据层
      - `runtime_data/tmp` 当前主要是 run receipts / rl batch / handoff / progress 等事实账本，暂不做 `tmpfs`
    - 已落地 `tmpfs`：
      - `scheduler_iofast / heavy`
      - `/tmp/selector_quality_repair/shared_dataset_build_cache`
        - 上限：`4G`
      - `/tmp/rl_training_prepared`
        - 上限：`2G`
    - 已完成 Docker / WSL 内存扩容：
      - `C:\\Users\\yao\\.wslconfig`
      - `memory=56GB`
      - 当前 Docker 实际总内存约：`58.97GB`
    - 已验证：
      - 容器内 `tmpfs` 挂载真实存在
      - `shared_dataset_build_cache=4.0G`
      - `rl_training_prepared=2.0G`
    - 当前剩余慢盘候选结论：
      - `cache/data/data_update_history`：体量约 `72MB`，更像历史记录目录，不是高收益 `tmpfs` 候选
      - `cache/fina_indicator_pit`：体量约 `16MB`，文件数少，不属于当前高优先级热点
      - `temp/` 下仍有约 `218MB` 历史人工/验证目录，后续应继续按“正式证据 / 临时残留”分类收口，但不建议和当前高收益缓存主线混为一谈

  - 必须补的测试
  - `[已完成]` manifest 契约测试
    - 校验 `feature_scope_by_trader / feature_scope_signature_by_trader` 存在
    - 兼容期未切换时，默认值必须是 `shared_scope_all_traders`
  - `[已完成]` registry / adopt 契约测试
    - 校验新 selector adopt 后可读到 `feature_scope_by_trader`
  - `[已完成]` 计划元数据契约测试
    - 校验 `plan_metadata.stock_selection` 正确透传 `feature_scope_by_trader`
  - `[已完成]` 质量读板回归
    - 校验后续对比不会只展示排序指标，必须同时展示按 trader 风格加权的 `5d/10d/20d/60d topk_avg_return`
    - 校验读板会明确输出：`selector_money_first_v2` 是正式 adopt 主口径，`profitability_gate` 是整体股票池健康提示，`1d/3d` 只是异常观察
    - 校验 `rank_ic / spread` 只作为辅助解释，不会在输出顺序上盖过赚钱指标
  - `[已完成]` 冻结证据回归
    - 当前状态（2026-04-15，北京时间）：`tools/run_stock_selector_quality_repair.py` 已把 `stock_selection_quality_snapshot_path / stock_selection_quality_frozen_snapshot_path / stock_selection_quality_history_path` 提升为 repair 总表顶层字段；若只有 refresh snapshot，也会显式把 history path 当成冻结证据使用，避免只剩会被覆盖的 `last.json`。
    - 正式验收（2026-04-15，北京时间）：已在 `scheduler_iofast` 容器内通过 `tests/unit/tools/test_run_stock_selector_quality_repair.py`，确认 retrain 与 refresh-only 两条链路都会优先写入冻结证据路径。
    - 当前补强（2026-04-16，北京时间）：若本轮 `run_retrain=True` 且重训失败，并且没有本轮 fresh/frozen quality 证据，repair 总表会直接写 `acceptance_summary.status=training_failed_no_fresh_quality`；不再回退旧 quality 快照生成“像是本轮结果”的综合总分。
    - 人话：以后训练失败时，报告会明确告诉你“这轮没新成绩”，而不是继续拿旧快照冒充本轮结果。
  - `[已完成]` 公平配对回归
    - 校验 `Run A / Run B` 中，非目标 trader 的 `effective_feature_cols` 与训练主参数完全一致
  - `[已完成]` shared build 轻量化回归
    - 校验 `paired_control_shared_dataset_build_v2` 写盘后，数组 dtype 已按预期压缩；
    - 校验压缩后的 cache pickle 体积小于同内容的未压缩版本，防止后续无意退回重型 cache。
  - `[已完成]` 本轮相关 Docker 定向回归总验收
    - 正式验收（2026-04-15，北京时间）：`scheduler_iofast` 容器内已通过 `tests/unit/test_rl_evaluation_p1_facts.py tests/unit/test_run_rl_high_budget_training.py tests/unit/test_run_rl_training_from_schedule.py tests/unit/tools/test_run_stock_selector_quality_repair.py`，合计 `74 passed`。

- 停止条件
  - 当以下 4 件事同时满足后，本阶段才可收口：
    - 文档里明确写清楚 4 个 trader 为什么要吃不同因子
    - 运行时产物里能读到 `feature_scope_by_trader`
    - 至少完成一轮最小 per-trader 输入实验
    - 证据能回答“哪些 trader 的真钱结果真的因此改善了”
    - 至少完成一组公平配对控制实验，并能回放冻结证据

## 10.4）`style_fit` 影子实验最小设计稿（挂起，不进入当前主线）

- 我们想做什么（目标）
  - 在不改正式排序默认语义的前提下，验证“把 trader 风格匹配度轻量混入 selector 分数”是否真能让不同 trader 吃到更适合自己赚钱风格的股票。

- 为什么要做（贴近炒股赚钱）
  - 现在 `style_fit` 已经算出来了，但还只是挂在诊断看板里；
  - 如果这条信息对真钱有用，却永远不进实验，就会长期出现“4 个 trader 有风格标签，但选股主分数没有真正按风格分工”的问题。

- 做完如何判断有没有用（验收）
  - 至少同时满足：
    - `20d/60d excess_vs_eq` 改善，不是只在 `10d` 好看；
    - `rank_ic / decile_spread` 不恶化；
    - `offline_eval / promotion_evidence` 不比基线更差；
    - `homogeneity` 下降（人话：4 个 trader 不再越来越像）。

- 当前结构 → 目标结构
  - 当前结构：
    - `model.predict(X)` 直接决定 `scored` 排序；
    - `style_fit` 只进入 `diag.top_candidate_diagnostics.score_style_fit`。
  - 目标结构：
    - 先增加“影子混分层”，记录 `raw_model_score / style_fit / blended_score`；
    - 默认正式排序继续只看 `raw_model_score`；
    - 只有影子证据连续改善后，才讨论是否让 `blended_score` 进入正式候选版本。

- 最小契约（Contract First）
  - 输入：
    - `raw_model_score`：当前 LGBM 输出分数；
    - `style_fit`：按 trader_type 计算的风格匹配度，主要回答“这只股票像不像该 trader 的赚钱风格”，不是正式 `market_env` 市场环境模型；
    - `style_fit_blend_alpha`：混分强度，默认 `0.0`。
  - 输出：
    - `shadow_blended_score = raw_model_score + alpha * normalized_style_fit`
    - `diag.shadow_score_components`
    - `diag.shadow_top_candidate_diagnostics`
    - `diag.style_fit_blend_alpha`
  - 约束：
    - 当 `alpha=0.0` 时，正式 `scored` 结果必须与当前完全一致；
    - 影子混分默认不得改变正式返回顺序；
    - 任何正式启用动作都必须通过显式开关，不允许静默生效。

- 最小实施范围（单层变更）
  - 只改 `strategies/stock_selector_lgbm_ranker.py` 这一层的评分与诊断逻辑；
  - 不在本阶段同时改 `stock_selector_moe.py`、`promotion_evidence`、RL reward 主体，避免跨层脑裂。

- 推荐实验参数（最省心）
  - `style_fit_blend_alpha` 候选值：
    - `0.0`（基线）
    - `0.05`
    - `0.10`
  - 先只做影子留痕，不做正式 adopt。

- 必须补的验证
  - 单元测试：
    - `alpha=0.0` 时，排序结果与旧逻辑完全一致；
    - `diag` 中新增 `raw_model_score / style_fit / shadow_blended_score` 留痕；
    - `explorer` 的 `style_fit` 口径不再被误解释为“纯探索型”。
    - `style_fit` 影子分数默认不得静默进入正式 `scored` 主排序。
  - 关键路径测试：
    - selector 影子实验输出可被后续质量修复读板读取；
    - 不影响当前 `R1.5~R7` 因子修复实验的正式可比口径。

- 当前处理（2026-04-14，北京时间）
  - `[冻结]` 本节当前只保留设计稿、前置条件与验收口径，不进入当前主线实施，不排期。
  - `[冻结]` 只有同时满足以下前置条件，才允许未来另开专题评审是否恢复：
    - `P2` 角色身份 SSOT 已收口；
    - `P3` selector 共享基线修复已出现可 adopt 版本；
    - `P5` 的 `per-trader feature_scope_by_trader` 已完成至少一轮正式对照；
    - 仍然有证据表明“只靠输入范围与 reward 候选还不够，需要继续用 `style_fit` 做影子验证”。
  - `[延后工作项]` 若未来恢复，本节优先改为“监督学习风格标签 / 影子特征”方向，而不是把当前启发式 `style_fit` 直接混进正式排序：
    - 目标：把 `style_fit` 从人工硬编码规则，升级为可被训练、可被验证、可被复盘的 trader 风格适配特征候选；
    - 与 `fix-jiaqiang-1` 的关系：只能作为监督学习增强或 trader 风格适配诊断输入，不得绕过 `fix-jiaqiang-1` 的阶段 1 根因复核直接进生产；
    - 验收：默认只落影子字段，必须能证明对 `stock_selection_quality`、按 trader 切片收益、同质化下降有帮助，才允许讨论是否进入正式 selector 或 Team Gate 证据层；
    - 禁止：不得把现有启发式 `style_fit` 直接作为正式排序加分项，也不得把它写成市场环境真值分数。
    - 数据源必须复用当前正式链，不得另造第二套扫描器或第二套风格口径：
      - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`（正式 ranker 训练样本与 future returns）；
      - `share/contracts/stock_selection_feature_supply_registry.py`（特征供给 SSOT，人话：同一组特征从哪里来、谁在用、是否能自动刷新，都只能认这份总表）；
      - `runtime_data/stock_selector_registry__global.json`（当前 selector 版本与 `feature_scope_by_trader`）；
      - `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`（正式候选快照与当前影子读板来源）。
    - 消费者必须分层推进，不得一上来就直接接管真钱链：
      - 第一批只读消费者：`style_fit_shadow_report_last.json`、`evaluation_asset_manifest`、`context_hub_manifest`、`review_case_pack`、`cloud_review_payload`、`profit_path_diagnostics`；
      - 第二批待证据消费者：selector 正式排序实验、Team Gate 证据层；
      - 当前明确禁止进入：RL label、MarketEnv 真值、正式默认排序分。
    - 标签设计必须改成“项目里真实赚到过什么风格的钱”，不能继续凭人眼写规则：
      - 训练标签来源必须同时参考 trader 身份 SSOT、ranker future returns、`stock_selection_quality / offline_eval / promotion_evidence`；
      - 人话：不是“这只股票看起来像趋势票”，而是“这只股票在项目里，确实更符合某类 trader 过去真实赚到钱的打法”。
    - 自动运行机制必须复用现有训练入口，不得新增第二 scheduler：
      - 优先复用 `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`、周训链、manifest / registry / quality snapshot 现有落盘；
      - 最小新增只允许有：监督式 `style_fit` shadow 产物、manifest 版本留痕、只读消费者接线。
    - 周期执行必须拆成“两层”，避免把需要未来收益标签的重训练和当天读板混成一件事：
      - 第一层：`style_fit` 监督式重训层
        - 执行频率：默认周度，跟随现有 `stock_selection_lgbm_weekly_workflow` 成功 full-scope 周训 / adopt 一起执行；
        - 额外触发：当 `stock_selector_registry__global.json::current.version_id` 发生正式 adopt 变化，或 `feature_scope_by_trader` 发生正式变化时，允许事件触发一次；
        - 人话：真正“学风格标签”的这一步，不是每天都重练，而是跟正式 selector 换版节奏走，保证口径稳定。
      - 第二层：`style_fit` 影子读板刷新层
        - 执行频率：跟随正式 `stock_selection` 快照刷新；只要 `scheduler_stock_selection.py` 成功写出完整 4-trader 正式快照，就刷新 `style_fit_shadow_report_last.json`；
        - 人话：每天要更新的是“今天这版选出来的股票，像不像对应 trader 风格”，不是每天都重新训练风格模型。
    - 自动更新纪律（必须做成长期可运行，而不是人工记得才跑）：
      - 不新增第二套周期任务默认入口；
      - 推荐把“监督式 style_fit 重训”挂在现有 `lgbm_weekly_training` 成功后的 metadata / workflow summary 里；
      - 推荐把“影子读板刷新”挂在现有 `stock_selection` 成功后的后处理里；
      - 若某次重训失败，保留上一版成功 `style_fit` 影子模型，不得清空当前消费者；但必须显式写 `status=stale_previous_version_kept`，让人和 AI 看得出来。
    - 版本 trace / 生产消费一致性必须最小闭环，避免消费者吃错版本：
      - 不建议新建第二个 `style_fit` registry；
      - 推荐直接把 `style_fit` 监督式版本绑定在当前 selector manifest / registry metadata 上；
      - 当前正式 selector manifest 后续必须新增或透传：
        - `style_fit_shadow_version_id`
        - `style_fit_shadow_label_version`
        - `style_fit_shadow_artifact_path`
        - `style_fit_shadow_trained_at`
        - `style_fit_shadow_status`
      - 当前正式 selector registry `current.metadata` 后续必须同步透传：
        - `style_fit_shadow_version_id`
        - `style_fit_shadow_label_version`
        - `style_fit_shadow_artifact_path`
        - `style_fit_shadow_refreshed_at`
      - `style_fit_shadow_report_last.json` 后续必须回写：
        - `style_fit_source_mode=supervised`
        - `style_fit_shadow_version_id`
        - `stock_selector_version_id`
        - `source_manifest_path`
        - `producer_task_type`
        - `producer_trace_id`
      - 人话：以后任何消费者都必须能直接回答“这份风格读板是哪个 selector 版本、哪次训练、哪次刷新产出来的”，不能只看到一个分数。
    - UI / 后台可见性必须优先复用现有页面，避免再造新页面：
      - 周期工作台：复用 `zui/pages/system_overview_page.py`
        - `lgbm_weekly_training` 行后续追加 `style_fit_shadow_version_id / style_fit_shadow_status / style_fit_shadow_label_version` 摘要；
        - 不建议单独新增一个 `style_fit_weekly_training` 周期任务行，除非后续真的独立成不同周期。
      - 模型信息页：复用 `zui/pages/stock_selection_info_page.py`
        - 当前正式 selector 版本旁边，后续追加“当前 `style_fit` 来源模式、版本、最近刷新时间、是否与 selector 当前版本绑定一致”；
      - 质量解释页：复用 `zui/pages/stock_selection_quality_page.py`
        - 当前已有 `Selector 风格加权验收`；后续再追加监督式 `style_fit` 的摘要时，也只能作为解释层，不得误写成正式赚钱结论。
      - 后台服务页：`zui/pages/background_service_page.py` 当前只适合看服务活着没活着，不适合承载模型版本展示；不要把模型状态塞到这页。
    - 当前实现已收口为监督式 `style_fit shadow` 单轨：
      - `style_fit_shadow_report_last.json` 必须明确当前 `supervised_shadow::*` 版本、标签版本、artifact 路径与刷新来源；
      - 监督式模型缺失、加载失败、单票特征缺失或标定缺失时，只能显式写 `missing_supervised_shadow_model / missing_supervised_calibration`，不得回退旧人工规则；
      - 自 `2026-04-19` 起，监督式 `style_fit` 已获授权接入正式 LGBMRanker 排序主分；`formal_use_allowed=false` 仅保留为旧影子读板字段，不再阻止排序层按监督式来源门禁小权重使用。
      - 人话：现在只保留监督学习版风格证据；证据够就小权重影响正式排序，证据不够就回到纯 LGBM，不再用人工规则兜底。
    - 当前推荐实施顺序（防止一次做太散）：
      - 第一步：先补监督式 `style_fit` 的 manifest / registry 契约字段；
      - 第二步：再补周训后自动重训 + 正式选股后自动刷新；
      - 第三步：最后补 UI 展示和 stale / mismatch 提示。
    - 当前工作项状态（2026-04-17，北京时间）：
      - `[已完成]` 旧人工规则 `style_fit` 已从当前主链退役；解释层消费者现在只认监督式 shadow 来源，且仍保持只读边界；
      - `[已完成]` 监督式 `style_fit` 的 manifest / registry 契约设计与字段落盘已完成最小实现：当前 selector manifest / registry / `style_fit_shadow_report_last.json` 已统一补上 `style_fit_source_mode / style_fit_shadow_version_id / style_fit_shadow_label_version / style_fit_shadow_artifact_path / style_fit_shadow_status`；`formal_use_allowed=false` 仅继续作为旧影子读板兼容字段保留，不再阻止监督式 `style_fit` 进入正式排序小权重混分；
      - `[已完成]` 周训后自动重训与正式 stock selection 后自动刷新：已完成“正式 `stock_selection` 成功写出 canonical 4-trader 快照后自动刷新 `style_fit_shadow_report_last.json`”与“full-scope 正式周训成功后自动重训监督式 `style_fit shadow`、失败时保留上一版成功 shadow 元数据并显式写 `stale_previous_version_kept`”的最小闭环。
      - `[已完成]` 监督式 `style_fit` 正式排序主分接入：默认小权重混分，正式 `scores` 为最终排序分；diagnostics 保留原始 LGBM 分、LGBM 分位、style_fit 分和最终分，禁止启发式回退。当前正式 smoke 见 `runtime_data/tmp/style_fit_formal_smoke_last.json`，同日同候选快照对照见 `runtime_data/tmp/style_fit_formal_vs_baseline_compare_last.json`；本轮结论是 4 trader 风格均值都有改善，但 `stable__explorer` 重合仍偏高，后续优先修 `explorer` 的监督式边界，而不是回退正式接入。
      - `[已完成]` `stock_selection_info / system_overview` 的版本与周期展示补强已完成最小闭环：`stock_selection_info` 已展示 `style_fit_source_mode / style_fit_shadow_version_id / style_fit_shadow_status / style_fit_shadow_refreshed_at`，`system_overview` 的每日选股/周训摘要也已同步展示 shadow 刷新与维护状态；后续若进入监督式 `style_fit`，只需在现有展示位继续扩字段，不再新开页面。

- 已放弃的旧备选方案
  - “完全不进入正式排序，只停留 shadow”已被用户当前指令覆盖。
  - 新边界：只允许监督式、小权重、可诊断、缺失回退纯 LGBM；不得把旧启发式规则重新作为技术选项。
  - 当前处理：
    - 不立项、不排期、无对应正式工作项；
    - 仅保留为边界提醒，除非未来另开专项方案并补独立证据链。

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

## 10.5）market_env 版本一致性修法（根治为主，fail-fast 为辅）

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

## 10.6）4 trader 赚钱风格画像与渐进式奖惩校准（新增）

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
  - 结合 `321.txt` 复核后新增确认：
    - 角色身份当前并未真正单源，至少分散在角色文档、候选池策略、训练摘要三处；
    - 当前更准确的说法是：`stable / trend` 共用一套偏稳健 compare 权重，`opportunistic / explorer` 共用一套偏进攻 compare 权重；后续要验证的是“同组共权重是否仍压缩了分工”，而不是继续沿用“完全一样”的旧判断；
    - `opportunistic` 如果继续被要求长成成熟事件驱动腿，会与当前 observation 事实脱节；这条线必须先做 observation 适配审计。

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
  - 第二层：先做“旋钮影响占比审计”，再决定是否要更大跨度候选
    - 先量化 `turnover_penalty / risk_pressure / holding_count_penalty / invalid_action_penalty` 相对主体 reward 的影响占比；
    - 若证据显示当前旋钮量级几乎打不到行为上，就不能再继续只做无效微调。
  - 第三层：只在候选实验里加 trader 专属奖惩，而且允许比“最小微调”更大的候选跨度
    - `stable`：优先更高的换手惩罚、更强的低回撤约束、更低探索强度；
    - `trend`：重点验证“止损更果断、趋势未坏别过早卖”的候选设计；
    - `opportunistic`：重点验证“少出手、提高出手质量、允许空仓等待”的候选设计，但先承认 observation 还不具备成熟事件驱动语义；
    - `explorer`：重点验证“修复确认后出手、失败修复少碰”，不能简单靠加探索强度伪装成风格差异。
  - 第四层：只在候选实验里加 trader 专属奖惩
    - 先放到 `reward_candidate / shadow experiment`；
    - 先看离线回放与正式读板；
    - 只有读板证据改善，才考虑进入正式默认。
  - 第五层：和上游题库一起联动
    - 若某 trader 应该吃的股票本来就没进候选池，只改 reward 不够；
    - 所以后续必须与 `feature_scope_by_trader` 联动，回答“这个 trader 该看哪些票、哪些因子”。

- 结合 `321.txt` 后新增的 3 条硬约束
  - 先统一角色身份，再继续调 reward
    - 否则会出现“训练摘要说一种风格、候选池却按另一种风格喂票”的脑裂。
  - 先把 `opportunistic` 的 observation 能力边界说清，再决定它是否值得继续按“机会催化腿”强化
    - 否则容易把 price/volume trader 误包装成成熟事件驱动腿。
  - 先用 `reward_candidate / shadow` 做更大跨度研究，不把 321 给出的参数值直接当正式默认值
    - 否则很容易把一份外部建议，误变成新的默认训练口径。

- 不推荐方案（备选但更复杂）
  - 直接为 4 个 trader 各做一整套完全独立的 reward 主体和训练框架。
  - 不推荐原因：
    - 当前证据还不足以支撑一次性拆成 4 套完整体系；
    - 当前主瓶颈仍包括角色身份不统一、selector 候选质量偏弱、同质化严重；
    - 现在直接拆 4 套大框架，会把验证复杂度和脑裂风险一起拉高。
  - 当前处理：
    - 不进入本期工作项；
    - 不保留任何“先做半套独立 reward 框架”的隐藏待办；
    - 只保留少量高价值前置项：
      - 角色身份 SSOT 统一
      - reward 候选梯度实验
      - observation 适配审计
    - 人话：当前先做“把一套系统练明白”，不做“同时养四套大系统”。

- 停止条件
  - 当以下 3 件事同时成立后，本阶段可收口：
    - 4 个 trader 的风格画像卡已写入正式文档并经过项目口径校对；
    - 至少完成 1 轮按 trader 分开的 `reward_candidate / shadow` 对照；
    - 结果能在 `offline_eval / promotion_evidence / homogeneity` 上看到方向正确的改善，而不是只在训练曲线里好看。
    - `role_contract_version / role_identity` 已在候选池、训练摘要、handoff 中统一，不再出现同一 trader 多套身份并存。

### 阶段 P7：安全清理

- 阶段目标
  - 在不影响正式链路的前提下，清掉真正废弃的脚本 / 文档 / 旁路逻辑，避免仓库继续变脏。

- 工作项
  - `[已完成]` 先列“候选废弃清单”，不得未调研即删。
    - 当前产物：`runtime_data/legacy_keyword_scan_last.json`
    - 当前摘要：`total_findings=2987 / files_affected=711 / dual_entry=1607 / compat_shim=692 / docs_only=205 / silent_fallback=483`
    - 人话：这是“可能有旧入口/兼容层/静默回退”的候选事实清单，不是删除授权。
  - `[已关闭-本轮无安全删除对象]` 核查 README、docs、tests、代码引用是否已完全迁移。
    - 当前结论：本轮扫描得到的是关键词候选集，不是“已迁移且可删除”的对象清单；未发现可在本轮无风险删除的正式代码 / 文档入口。
  - `[已关闭-本轮不删除]` 仅对已替代且已被测试覆盖的对象执行安全删除。
    - 当前纪律：没有明确替代链、引用迁移证据和测试覆盖前，不为了“看起来干净”删除文件；否则最直接风险是删掉仍被训练、读板或 UI 间接依赖的入口。

## 11）停止条件

- 本轮方案完成，不等于 RL 已经变强。
- 只有同时满足以下条件，才算本轮 fix-rl-3 主线阶段性完成：
  - 至少 1 个 trader 在正式口径下重新出现可晋级证据；
  - `cross_seed` 不再长期缺证据；
  - 同质化明显下降；
  - 上游选股质量快检已接入高预算前流程；
  - 治理与计划输入新鲜度不再频繁阻断正式判断。

