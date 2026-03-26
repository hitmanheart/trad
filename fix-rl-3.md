文件路径：fix-rl-3.md
文件名：fix-rl-3.md
文件职责：记录 RL 持续进化主线的长期统一方案，明确业务目标、当前现状、关键边界、阶段计划、工作项状态与验收口径，避免后续继续“每次从零训练”。
创建日期：2026-03-17
状态：🟨 主线已进入实施态；Phase 0 / A / B / C / D 已完成，Phase E 仅剩 howto/旧文案收口；并已补训练报告双胜率口径（`positive_day_rate` / `trade_win_rate`）与机会型中期主评配置。

约束（最高优先级：`DESIGN.md`）：
- 本文档只定义 RL 持续进化主线，不把已删除的 AutoGen 旧链重新带回当前正式训练/交易主链。
- 本文档先统一“业务目标 / 契约 / 实施顺序 / 验收口径”，代码实施必须按本文档与 `docs/architecture/PROJECT_CONTRACTS.md` 同步推进。
- 本文档优先解决“模型如何在历史最好结果上继续变强”，不扩张到新的交易大脑或额外指挥层。
- 本文档默认要求：`warm-start / 自举续训` 只允许在“同 trader 类型内部”发生，禁止把别的 trader 模型当默认起点。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）：把当前 RL 训练从“每周像新招一个新人从头学”升级成“站在自己历史最好模型上继续学习、比较、回滚、持续变强”的正式闭环。
- 为什么要做（贴近炒股赚钱）：如果模型每次都从零开始，训练时间再多也像反复重置记忆，前几周学到的买卖节奏、仓位控制、回撤经验都留不住，长期很难越训越强。
- 做完如何判断有没有用（验收）：正式读板里必须能看到“当前 incumbent（当前最佳模型）是谁、这轮 challenger（挑战者模型）是谁、为什么替换或不替换、连续几轮收益/回撤/胜率是否更稳”，而不是只看到“又跑了一次训练”。

---

## 1）核心概念先说清（防止后续再混）

- `持续 warm-start`
  - 定义：每一轮训练开始时，不从随机参数起步，而是先加载一个已有较好模型作为起点。
  - 人话：不是让一个完全不会炒股的新手重新学，而是先让一个“已经学过一些”的交易员接着学。
  - 价值：主要解决“冷启动太慢”。
  - 局限：如果只有“加载起点”，但没有后续的比较、替换、回滚、血统记录，仍然不等于持续进化体系。
  - 当前正式边界：这里的“已有较好模型”默认只能来自“同 trader 自己历史正式模型”，不是人工口述规则，也不是别的 trader 模型。

- `自举续训`
  - 定义：当前 trader 用“自己历史最佳模型”继续训练，并与当前 incumbent 做正式对照，只有更好才替换。
  - 人话：模型不是每周换老师，而是站在“自己过去最强的自己”肩膀上继续进步。
  - 价值：解决“如何持续变强”，不只是“如何更快开局”。
  - 结论：这才是当前项目真正缺失、也最应该优先补的能力。

- 正式推荐口径
  - `持续 warm-start` 是 `自举续训` 里的一个动作，不是完整方案。
  - 当前项目优先级应以 `自举续训` 为主，`持续 warm-start` 只是其中的启动方式。
  - 默认不使用“口述规则策略 teacher”作为正式主线 warm-start 起点；若未来要试，也只能作为影子研究，不进入默认正式主链。

---

## 2）Step 1：需求理解（先把业务问题讲清）

- 业务目标
  - 让 4 个 trader 的 RL 模型能保留历史有效经验，在不破坏连续动作主链的前提下持续迭代。
  - 让训练结果进入“可比较、可替换、可回滚”的长期机制，而不是只生成一批新的模型文件。

- 直接收益（贴近赚钱）
  - 同样的训练时间，更大概率学到“更像真实交易”的连续仓位控制能力，而不是一直停留在随机探索期。
  - 能更快积累每个 trader 对自己风格的经验，减少“这周训练有效，下周又清零”的浪费。
  - 更容易判断收益变化到底来自“模型真的变强了”，还是只是随机运气。

- 影响模块
  - 训练主路：`zservices/training/rl_training_runtime.py`
  - 模型工件存储：`zinfra/persistence/model_artifact_store.py`、`zinfra/persistence/model_artifact_utils.py`
  - 训练计划配置：`config/training_schedule.json`
  - 正式契约 / 文档：`docs/architecture/PROJECT_CONTRACTS.md`、后续 howto / 验收文档
  - 训练侧测试：`tests/zservices/training/test_rl_training_runtime.py`

- 输入输出
  - 输入：当前 trader 自己的历史最佳模型、当前周训练窗口、当前 schedule 元数据、正式评估窗口
  - 输出：新 challenger 模型、与 incumbent 的比较结果、是否替换决定、可回滚血统链、持续训练报告

- 与系统长期演化的关系
  - 这是 RL 主线“可进化”的地基能力。
  - 不补这块，后面再做奖励函数、SAC、课程训练、弱 trader 分治，都会因为“经验不能累积”而打折。

---

## 3）当前现状（代码事实，非猜测）

- 已完成现状
  - 当前正式交易大脑只有 `trader RL`。
  - 当前正式训练主路是 `seat_portfolio_v1 + continuous_target_position`。
  - AutoGen 已退出当前正式训练/交易主链，不再作为老师、冠军策略或交易建议来源。

- 训练代码的真实状态
  - `zservices/training/rl_training_runtime.py` 当前直接 `algo_cls("MlpPolicy", env1, ...)` 新建模型。
  - 当前 `manifest.warm_start` 固定落盘为 `enabled=false`、`source=none`、`disabled_reason=removed_from_mainline`。
  - 训练结束后会 `save_model()` 保存工件，但训练开始前不会 `load_model()` 复用历史最佳模型。
  - 当前默认 `stage1_timesteps=50000`、`stage2_timesteps=20000`，合计 7 万步，属于很短的训练预算。

- 人话结论
  - 现在系统会“保存成绩单”，但下次训练并不会把成绩好的老交易员请回来继续上课。
  - 所以它更像“每周都重新招新人”，不是“让同一个交易员持续成长”。

---

## 4）Step 2：方案对比（必须先比较再定主线）

### 方案 A：最小入侵方案（推荐先做）

- 方案定义
  - 每个 trader 保留一个 `incumbent`（当前最佳模型）。
  - 每轮默认从 `incumbent` 加载继续训练，产出 `challenger`。
  - 用固定正式离线对照窗口比较 `challenger vs incumbent`。
  - 只有 `challenger` 通过门禁且优于 `incumbent`，才替换成为新的 `incumbent`。

- 为什么推荐
  - 最省心：不改变当前单脑 RL 主线，不引入第二个策略系统。
  - 最贴近赚钱：重点解决“经验累计”和“避免越训越差还悄悄上线”。
  - 技术风险可控：主要落点集中在训练 runtime、artifact metadata、评估与替换决策。

- 代价
  - 需要补一套正式的 incumbent/challenger 契约与替换留痕。
  - 每轮训练后必须多做一次对照，时间会增加，但远小于盲目重跑很多次。

### 方案 B：长期更强方案（备选，后置）

- 方案定义
  - 在方案 A 基础上，再加“周期性从零候选”或“SAC/不同算法候选”的锦标赛。
  - 同轮至少有两个 challenger：续训 challenger、从零 challenger。
  - 用正式统一门禁选胜者。

- 好处
  - 能避免 incumbent 一直困在局部最优（人话：一直按老习惯学，可能学不出新打法）。
  - 更适合后面扩展到 SAC、课程训练、弱 trader 分治。

- 缺点
  - 更复杂、更耗时。
  - 如果现在直接上，会把“最基本的持续进化闭环”做复杂。

### 当前结论

- 推荐方案：先落 `方案 A`，把持续进化闭环做稳。
- 备选方案：`方案 B` 作为 Phase C 后置升级，不抢当前主线。

---

## 5）Step 3：关键确认点（基于当前已确认口径写死）

- 已确认
  - 当前正式交易大脑只能是 `trader RL`，不恢复 AutoGen 指挥交易。
  - 目标是让 RL 持续进化，而不是靠额外规则替它做交易决策。
  - 当前更重要的是“持续变强机制”，不是继续扩 observation 或继续桶位实验。
  - 每个 trader 应只在自己风格内续训，不共用一个跨 trader 的通用 warm-start 大脑。

- 本文档据此采用的正式边界
  - 不引入新的老师模型主链。
  - 不把外部策略生成器重新接回 warm-start。
  - 自举续训只允许基于“该 trader 自己的历史正式模型”。
  - 不允许把 `trend` 的模型拿给 `stable`、`explorer`、`opportunistic` 做默认续训起点，反之亦然。

---

## 6）Step 4：反脑裂调研（先写检索，再写结论）

- 检索关键词（不超过 10 个）
  - `warm_start`
  - `save_model`
  - `load_model`
  - `ModelArtifactStore`
  - `find_latest_rl_model`
  - `seat_portfolio_v1`
  - `continuous_target_position`
  - `stage1_timesteps`
  - `stage2_timesteps`
  - `incumbent challenger`

- 关键命中摘要（不超过 10 条）
  - `zservices/training/rl_training_runtime.py` 当前直接新建 PPO 模型，没有复用历史 artifact。
  - 同文件当前只保留 `warm_start` 禁用留痕，原因是 `removed_from_mainline`。
  - 训练结束会把 artifact 存进 `ModelArtifactStore`，并写 quality gate 与 manifest 路径。
  - `config/training_schedule.json` 当前 4 trader 默认仍是 `50000 + 20000` 步。
  - `zinfra/persistence/model_artifact_utils.py` 已有 `find_latest_rl_model()`，说明“找最新 RL artifact”基础能力已存在。
  - `ModelArtifactStore` 已支持 `save_model / load_model / list_models`，具备实现续训的基础设施。
  - `docs/architecture/PROJECT_CONTRACTS.md` 已写明当前 warm-start 为历史兼容留痕，正式主链固定停用。
  - 历史归档 `my/fix-rl-2.md` 已记录：RL 主问题已切到“弱 trader 优化 + 连续动作主链赚钱证据”，并确认旧 warm-start 不生效。
  - `my/rl-context-handoff-20260317.md` 已确认当前正式主线不再使用 AutoGen 老师。

- 本次方案结论
  - 类型：`扩展`
  - 不是：重写整个训练系统
  - 也不是：恢复旧 warm-start
  - 而是：复用现有 artifact 能力，补上“历史最佳模型续训 + 正式替换决策”这一层

---

## 7）Step 5：契约优先（先定接口与字段）

### 7.1 新增核心语义（必须统一）

- `incumbent`
  - 人话：当前正式认定最好的、可继续学习的那个 trader 模型。

- `challenger`
  - 人话：本轮新训练出来、拿来挑战 incumbent 的候选模型。

- `training_mode`
  - 允许值建议：
    - `scratch`
    - `self_bootstrap_continue`
    - `shadow_reset_candidate`
  - 人话：这轮到底是从零学，还是接着自己上轮最佳继续学，还是影子重置候选。

### 7.2 manifest / metadata 最小新增字段

- `parent_artifact_id`
  - 记录本轮续训来自哪个历史模型。
- `parent_trader_type`
  - 记录父模型属于哪个 trader；必须与当前 `trader_type` 相同。
- `incumbent_artifact_id_before_run`
  - 记录开跑前当前最佳模型是谁。
- `promotion_decision`
  - 记录本轮是否替换 incumbent、为什么替换或不替换。
- `training_mode`
  - 记录本轮属于从零、续训还是影子候选。
- `compatibility_check`
  - 记录是否通过 observation / env / action_space 兼容校验。
- `model_compatibility_signature`
  - 记录当前训练所要求的核心签名，避免未来维度变化后误续训。

### 7.3 正式替换决策最小输出

- `decision`
  - `promote` / `keep_incumbent`
- `decision_reasons`
  - 至少包含收益、回撤、胜率、成本、门禁通过情况
- `compare_window`
  - 记录比较区间，避免“换了窗口才赢”这种误判
- `rollback_ready`
  - 明确保留回滚能力

### 7.3A challenger vs incumbent 的正式比较口径（必须升级，不能只写“更好”）

- 当前业务判断
  - 现有训练侧 `quality_gate` 更像“最低不太差门槛”，不是“谁适合做 incumbent”的完整晋升规则。
  - 人话：现在的门禁更像“别太差就先存下来”，不能直接拿来决定“是不是比当前最佳模型更适合正式接班”。

- 正式推荐比较方式
  - 第一层：硬门禁
    - `quality_gate.passed=true`
    - `evidence_gate.passed=true`
    - 关键风险指标不得显著恶化（至少包含最大回撤、成本、收益稳定性）
  - 第二层：综合比较
    - 使用可配置的复合比较分数，而不是只看单一收益数字
    - 推荐纳入因子：
      - 收益质量（如 profitability / sharpe_like）
      - 回撤
      - 成本 / 换手代价
      - 胜率 / 稳定性
  - 第三层：最小提升阈值
    - challenger 必须超过 incumbent 的综合分数一个最小阈值，不能只是“高一点点”

- 当前写死边界
  - 允许存在 `compare_score_formula` 与 `min_improvement_threshold`
  - 但当前阶段不把具体权重（例如 `0.4/0.3/0.2/0.1`）写死为永久真理，必须保持可配置、可回放、可调参
  - 人话：要有统一比较尺子，但不要现在就武断认定某组权重永远正确。

### 7.3B incumbent 选择语义（必须从“最新”升级到“正式当前最佳”）

- 当前问题
  - 仅按日期选“最新模型”不等于选到“当前最佳模型”。

- 正式推荐口径
  - `incumbent` 应优先来自正式 registry / promote 决策结果，而不是每次临时扫历史模型重算
  - 冷启动或 registry 缺失时，才允许用“候选选择函数”从历史工件中兜底选择

- 冷启动兜底选择函数要求
  - 只允许从：
    - `quality_gate.passed=true`
    - `evidence_gate.passed=true`
    - 同 trader 类型
    - 兼容当前 observation/action/env 签名
    的模型中选
  - 不再把缺失正式门禁信息的 legacy artifact 当默认正式候选

- 人话
  - 正式最佳模型应该是“上轮比赛赢下来的冠军”，不是“最新报名的选手”。

### 7.4 兼容矩阵（必须写死，避免未来维度变化误续训）

- 硬不兼容（必须走 `scratch`，禁止继续训）
  - `trader_type` 不同
  - `observation_schema_version` 不同
  - `env_family` 不同
  - `action_space_family` 不同
  - `action_space_version` 不同
  - `observation_shape` 不同
  - `seat_symbol_count` 不同
  - `policy_arch` 不同
- 软兼容（允许继续训，但必须留痕）
  - `stage1_timesteps / stage2_timesteps` 调整
  - `learning_rate / ent_coef / n_steps / batch_size` 等训练超参数调整
  - reward 系数微调，但输入输出结构不变
- 人话解释
  - 如果只是“训练教法”有变化，可以接着学。
  - 如果“看到的数据长什么样、输出动作代表什么”都变了，就必须重新开始，不能硬续。

---

## 8）Step 6：集成设计（改哪些文件、为什么改）

- `zservices/training/rl_training_runtime.py`
  - 原有职责：当前 trader RL 正式训练主入口，负责训练、保存 artifact、落盘 manifest。
  - 修改原因：补“加载同 trader incumbent → 做兼容校验 → 继续训练 → 产出 challenger → 记录血统与决策”的主流程。

- `zinfra/persistence/model_artifact_utils.py`
  - 原有职责：提供按 trader 查找最新 RL 模型等便捷查询。
  - 修改原因：补“查找当前 incumbent / 兼容候选 / 最近通过门禁模型”的查询能力。

- `config/training_schedule.json`
  - 原有职责：定义各 trader 训练计划与训练元数据。
  - 修改原因：补持续进化相关元数据开关，例如默认训练模式、影子重置频率、比较窗口引用。

- `docs/architecture/PROJECT_CONTRACTS.md`
  - 原有职责：当前正式训练/评估契约与边界留痕。
  - 修改原因：把 incumbent/challenger/self-bootstrap 口径写成正式契约，防止脚本和文档各自发明名字。

- `tests/zservices/training/test_rl_training_runtime.py`
  - 原有职责：验证 RL runtime 的训练、manifest、artifact、连续动作等正式行为。
  - 修改原因：补续训、兼容校验、promotion decision、keep incumbent 的正式回归测试。

---

## 9）Step 7：验证与提交（正式验收口径）

- 单元测试
  - 续训模式能加载 incumbent 并正确写入 `parent_artifact_id`
  - 同 trader 模型可作为合法父模型继续训
  - 跨 trader 模型默认禁止作为父模型
  - 不兼容 artifact 会被拒绝续训，并显式记录原因
  - `observation/action/seat_symbol_count/policy_arch` 等硬不兼容变化会强制走 `scratch`
  - 训练超参数变化但输入输出结构不变时允许继续训，并正确留痕
  - challenger 未超过 incumbent 时，不会错误替换
  - challenger 优于 incumbent 时，会生成正确 promotion decision

- 关键路径测试
  - 容器内跑 trader RL runtime 定向测试
  - 容器内验证 manifest / artifact metadata / compare decision 的实际输出
  - 容器内验证 schedule 改动后 4 个 trader 仍能按正式入口解析

- 正式业务验收
  - 连续 3 轮周训练里，至少能明确回答：
    - incumbent 是否连续存在
    - 每轮是否真的是在历史最佳模型上继续学
    - 替换原因是否清楚
    - 若没替换，是否保住了旧的更强模型

---

## 10）正式主线设计（推荐落地版本）

- 核心原则
  - 交易决策仍只来自当前 trader RL。
  - 持续进化只发生在训练层，不在交易层偷偷加第二个大脑。
  - 任何“变强”都必须通过正式对照窗口，不允许“训练完就默认替换”。
  - 每个 trader 只使用自己风格内的历史最佳模型续训，默认不存在“全 trader 共用 warm-start 模型”。

- 推荐闭环
  - 第 1 步：读取当前 trader 自己的 incumbent
  - 第 2 步：做 compatibility check（同 trader、观测版本、动作空间、env_family、关键 shape 一致）
  - 第 3 步：若兼容，则加载 incumbent 继续训练；若不兼容，则显式降级为 `scratch`
  - 第 4 步：训练产出 challenger
  - 第 5 步：用统一正式窗口做 incumbent vs challenger 对照
  - 第 6 步：只有 challenger 在收益、回撤、成本、门禁上整体更优，才 promote
  - 第 7 步：记录血统链与替换原因，供后续读板与排查

- 为什么这套主线最合适
  - 既能保证 RL 自己持续学习，又不会让差模型悄悄顶掉好模型。
  - 既符合“历史结果驱动进化”，也符合“渐进，不是结构突变”。

---

## 11）工作阶段与工作项（带状态）

### Phase 0：现状清点与边界确认

- 状态：🟩 已完成
- 工作项
  - [x] 确认 AutoGen 已退出正式训练/交易主链
  - [x] 确认当前正式训练主路为 `seat_portfolio_v1 + continuous_target_position`
  - [x] 确认当前 warm-start 仅保留禁用留痕，不实际生效
  - [x] 确认当前训练保存 artifact 但不会复用 artifact

### Phase A：自举续训最小闭环

- 状态：🟩 已完成
- 工作项
  - [x] A1：为每个 trader 定义独立 `incumbent` 选择规则（优先 registry，缺失时再从同 trader 合格 artifact 兜底）
  - [x] A2：补 artifact compatibility check（当前已纳入 `trader_type / observation_schema_version / feature_set_id / observation_feature_count / env_family / seat_symbol_count / action_space_family / action_space_version / action_space_projection_mode / policy_arch / algo`）
  - [x] A3：在 runtime 增加 `self_bootstrap_continue` 训练模式
  - [x] A4：manifest / metadata 增加 `parent_artifact_id / parent_trader_type / training_mode / incumbent_artifact_id_before_run / model_compatibility_signature`
  - [x] A5：当无可用 incumbent 时，显式走 `scratch`，并留痕不是静默回退
  - [x] A6：增加续训专用学习率缩放语义（如 `continue_lr_scale`），并落盘到 manifest / metadata
  - [x] A7：增加续训专用步数缩放语义（与 cold-start 预算区分），避免直接复用从零训练预算
  - [x] A8：增加首次 incumbent 冷启动预算语义（首轮 scratch 预算高于常规续训，但保持按 trader 可配置）

### Phase B：正式比较、替换、回滚

- 状态：🟩 已完成
- 工作项
  - [x] B1：定义 `challenger vs incumbent` 正式对照输出结构
  - [x] B2：补“硬门禁 + 复合比较 + 最小提升阈值”的 compare 规则
  - [x] B3：实现“更好才 promote，否则 keep incumbent”
  - [x] B4：记录 `promotion_decision / decision_reasons / compare_window / compare_score_formula / min_improvement_threshold`
  - [x] B5：补回滚验证，确保 incumbent 不会被失败 challenger 覆盖
  - [x] B6：把替换结果接入正式训练读板/回执，并维护正式 incumbent registry

### Phase C：防局部最优的影子重置机制

- 状态：🟩 已完成
- 工作项
  - [x] C1：定义 `shadow_reset_candidate` 的低频运行口径（当前通过 `shadow_reset_min_spacing_runs` 节流）
  - [x] C2：仅作为 challenger 影子候选，默认不直接替换 incumbent
  - [x] C3：明确何时触发“允许从零重训”的条件，而不是每周默认从零
  - [x] C4：补“连续多轮退化 / 长期无提升 / 市场分布剧变”触发规则，并量化为正式阈值
  - 当前代码落点
    - `shadow_reset_policy` 已正式落盘到 manifest / history
    - 当前量化触发因子：`no_promotion_streak / regression_streak / quality_fail_streak / fine_symbol_overlap_ratio`
    - 当前市场分布剧变代理口径：用“当前 fine 候选池”与“incumbent 当期 fine 候选池”的重合度做代理，不额外发明第二套 regime 模型
    - 当前默认行为：即使 shadow candidate 看起来更强，也只做 observation 留痕，不直接覆盖 incumbent registry

### Phase D：训练预算与课程化样本

- 状态：🟩 已完成
- 工作项
  - [x] D1：把训练预算从“固定 7 万步”升级为“按训练模式区分预算”
  - [x] D2：定义续训常规步数、影子重置步数、弱 trader 加强步数
  - [x] D3：补课程化样本口径（长周期基础 → 近期适应 → 当前市场微调）
  - [x] D4：优先用 trader 分治优化 `stable / explorer`，不把 4 个 trader 强绑一套参数
  - 当前代码落点
    - `training_budget_effective` 已正式落盘，能回答每轮实际按哪种训练模式花了多少预算
    - `curriculum_window_plan` 已正式落盘，能回答 broad/fine/eval 各自吃了多长窗口、裁掉了多少历史
    - `config/training_schedule.json` 已按 trader 分治：`stable / explorer` 获得更积极的 continue/shadow 预算，`trend / opportunistic` 保持更保守节奏

### Phase E：文档、测试、运维收口

- 状态：🟩 已完成
- 工作项
  - [x] E1：更新 `PROJECT_CONTRACTS`，写清当前正式续训口径
  - [x] E2：补 runtime / artifact / promotion decision / 同 trader 续训 / registry 选择 / 失败 challenger 不覆盖 incumbent 测试
  - [x] E3：补容器内正式命令与夜间训练建议口径
  - [x] E4：确认旧“每次从零训练”的误导文案和测试已同步修订
  - [x] E5：把“首个 incumbent 正式生成”收口为标准工具，避免随 observation 版本复制多份配置文件
  - 当前落点
    - 新 howto：`docs/howto/rl_self_bootstrap_shadow_reset.md`
    - `README.md` 已同步补“当前冠军登记 / 正式训练模式 / 核心 manifest 字段”
    - `docs/howto/evaluation_entrypoints.md` 已从“最新模型加载”修订为“registry 优先 + 历史 artifact 兜底”的正式冠军口径
    - 该历史阶段曾存在“首个 incumbent bootstrap”独立入口；截至 `2026-03-24` 已退出正式主链，不再作为推荐入口
    - 当前固定 bootstrap 口径：`formal_repeat_runs=1`、`cold_start_stage1_timesteps=80000`、`cold_start_stage2_timesteps=32000`、`eval_episodes=8`
    - 当前业务价值：把“数据是否齐、是否跑完、是否过 quality gate、是否 promoted、是否写入 incumbent registry”固定成统一报告，不再依赖聊天提示词或人工拼读多个文件

---

## 12）军师结论：是否支持当前方向

- 结论：支持，而且优先级很高。

- 主要支持点
  - 这是当前最贴近“持续赚钱能力进化”的缺失环节。
  - 相比继续纠结 observation 命名、额外规则 shaping、旧老师回潮，这一刀更直接影响 RL 是否能真正积累经验。
  - 技术上属于“复用现有 artifact 能力再补闭环”，不是推倒重来。
  - 当前代码与 artifact 命名本来就按 trader 分开保存，天然支持“自己续自己”，不需要发明跨 trader 公共模型。

- 主要风险点
  - 短期风险：如果没有严格 compare gate，可能把越训越差的 challenger 顶上去。
  - 中期风险：如果兼容校验不严，观测结构一变就会加载到不兼容模型。
  - 长期风险：如果替换规则只看单一指标，容易为了某一个数字变好而牺牲真实收益质量。

- 推荐替代方案（更强但更复杂）
  - 在 Phase C 以后，再上“续训 challenger + 从零 challenger + SAC challenger”的多候选锦标赛。
  - 代价：训练时间更长、运维更复杂，不适合现在抢前排。

---

## 13）停止条件（防止越做越散）

- 如果实施过程中又把 AutoGen 或外部策略生成器接回训练主链，停止。
- 如果有人把“跨 trader 复用父模型”当默认主线，停止。
- 如果 observation / action / shape 明显变化后仍试图硬续训，停止。
- 如果没有先补契约字段就直接写代码，停止。
- 如果替换规则无法明确说明“为什么比 incumbent 更好”，停止。
- 如果为了让测试通过，把正式业务语义改成“训练完默认替换”，停止。

---

## 14）训练窗口 / 股票池 / 市场阶段覆盖评估（先讲清当前够不够）

- 我们想做什么（目标）
  - 明确判断当前正式训练设计在“日期范围、股票池、市场阶段覆盖、本地数据支撑、重复训练方式”上是否足以支撑持续赚钱能力提升。

- 为什么要做（贴近炒股赚钱）
  - 如果训练样本只覆盖少数行情、股票池和真实交易池不一致、市场阶段没覆盖、或者把算力浪费在无效重复跑上，模型即使某次回测好看，也可能只是运气，后续真钱表现很不稳。

- 做完如何判断有没有用（验收）
  - 后续任何训练方案都必须能回答：
    - 当前训练窗口覆盖了哪些市场阶段；
    - 当前股票池是否与真实可交易池一致；
    - RL 是否真的看到了高价值市场/板块状态；
    - 当前重复训练是在测稳定性，还是在无效烧算力。

### 14.1 当前代码事实（非猜测）

- 日期范围
  - 当前 `config/training_schedule.json` 默认 `window_days=730`，即近 `2` 年训练窗口。
  - 当前 `stage1_timesteps=50000`、`stage2_timesteps=20000`，合计默认 `7` 万步。

- 股票池与样本选择
  - 当前训练默认 universe 已正式收口到基础股票池，禁止再默认从本地全量日线目录无限放大。
  - 当前 broad 阶段默认最多加载 `200` 个 symbol，fine 阶段默认最多加载 `300` 个 symbol。
  - 当前非复用旧 selection artifact 时，broad 样本会按随机种子抽样，并切出约 `20%` holdout symbol 集合作为留出验证。

- 当前正式 observation
  - `d1_observation_v1` 当前正式固定为：
    - `21` 个技术特征
    - `7` 个板块特征
    - `4` 个筹码特征
    - `5` 个组合状态特征
  - 当前正式训练主线不把基本面纳入默认 observation。

- 当前本地数据存在情况（项目现场已确认）
  - `trad_data/unified/raw/stock/stock_daily/symbol`：本地存在，约 `5618` 个 symbol 文件
  - `trad_data/unified/raw/stock/fundamental/daily`：本地存在，约 `806` 个日快照文件
  - `trad_data/unified/raw/index/daily`：本地存在，约 `814` 个文件
  - `trad_data/unified/raw/sector/ths_daily/daily`：本地存在，约 `514` 个文件
  - `trad_data/unified/raw/sector/moneyflow_ind_ths/daily`：本地存在，约 `361` 个文件
  - `trad_data/unified/raw/sector/moneyflow_cnt_ths/daily`：本地存在，约 `361` 个文件
  - `trad_data/unified/raw/stock/cyq_perf/symbol`：本地存在，约 `5093` 个 symbol 文件

### 14.2 当前设计的正面判断（哪些地方是合理的）

- 股票池收口是正确方向
  - 人话：训练默认只看系统真正会交易的那批股票，不再把“以后也不会下单的池外股票”混进来白训练。
  - 业务价值：减少“训练看起来学会了，但生产根本用不上”的假进步。

- 板块 + 筹码输入比纯技术面更贴近真钱交易
  - 人话：模型不再只看一只票自己的涨跌，还能看到板块热度、资金流、筹码拥挤程度，这比只看 K 线更接近真实炒股。
  - 业务价值：更容易学到“什么时候顺风、什么时候接盘风险大”。

- broad → fine 两段式设计有业务合理性
  - broad：先学更通用的市场与仓位行为
  - fine：再贴 trader 自己的风格和候选池
  - 人话：先学通用交易基础，再学自己这类交易员的专长。

### 14.3 当前设计的短板（不能假装已经足够）

- `2` 年窗口不算离谱，但还不够强
  - 人话：近 `730` 天能覆盖一部分市场变化，但未必足够覆盖完整牛熊切换、极端高波动、风格急变等关键阶段。
  - 风险：模型可能更像“适应最近两年”，不一定适应更长周期。

- 当前默认 `7` 万步训练预算偏短
  - 人话：这更像“先学会走路”，还不像“已经打磨成成熟交易员”。
  - 风险：容易停留在初步探索阶段，学习深度不够。

- 当前 holdout 主要是按 symbol 留出，不等于按未来时间段样本外验证
  - 人话：它能帮助回答“换一批股票还能不能用”，但不完全回答“换一段未来行情还能不能赚钱”。
  - 风险：模型可能对股票层面有一点泛化，但对新市场阶段仍不够稳。

- 当前正式训练 observation 里，还没有把 `market_env_snapshot` 直接作为训练输入
  - 当前现状：RL 正式输入里已经有板块特征和筹码特征，但 MarketEnv（市场环境识别，如趋势/震荡/高波动）目前更多在计划与诊断侧，不是当前 `d1_observation_v1` 的正式固定训练维度。
  - 人话：模型现在能“间接感觉风大不大”，但还没被正式明确告知“当前市场是什么气候”。
  - 风险：学会“市场换挡时自动换打法”的速度可能偏慢。

### 14.4 当前业务结论（必须统一口径）

- 当前正式训练设计
  - 已经达到“不是乱训、具备继续优化价值”的阶段。
  - 但还没有达到“按当前默认训练设计，就能高信心稳定训出赚钱模型”的阶段。

- 统一人话口径
  - 现在是“方向对了，地基有了”，不是“自动赚钱机器已经成熟”。
  - 后续真正影响赚钱能力的关键，不只是多跑时间，而是：
    - 持续进化闭环；
    - 更合理的市场阶段覆盖；
    - 更严格的样本外验证；
    - 更成熟的训练预算安排。

### 14.5 关于“同一日期范围重复训练几次” 的正式判断

- 推荐结论
  - 不把“同一日期范围重复多跑几次”当成主要提升交易能力的手段。

- 为什么
  - 同日期范围 + 同 seed：
    - 价值很低，更像重复做同一份卷子。
  - 同日期范围 + 不同 seed：
    - 有一定价值，但主要是测稳定性，不是增加新知识。

- 正式用途
  - 可用于：
    - 关键 challenger 与 incumbent 差距很小时，做少量复核；
    - 弱 trader 调优时判断是否只是随机波动；
    - 新训练口径首次上线时，排除纯偶然结果。
  - 不可误解为：
    - 多跑几次同一段历史，就等于模型更会炒股。

- 人话
  - 这更像“多考几次同一套卷子，看学生是不是稳定”，不是“让学生见识更多市场”。

### 14.6 后续推荐升级顺序（避免无休止加复杂度）

- 第一优先
  - 先完成本文件主线：`incumbent / challenger / 自举续训 / 更好才替换`
  - 原因：先让经验能积累，后面的训练改进才不白费。

- 第二优先
  - 补续训专用学习率 / 步数契约
  - 人话：让“接着学”有自己的训练手法，不是把“从零训练那一套”原样照搬。

- 第三优先
  - 把训练窗口从“单一近 `730` 天”升级成“更有层次的课程式窗口”
  - 推荐口径：
    - 基础阶段：更长历史窗口，学通用市场行为
    - 适应阶段：中期窗口，学近一年风格
    - 微调阶段：近期窗口，学当前市场节奏

- 第四优先
  - 增强样本外验证口径
  - 重点从“按股票 holdout”扩到“按未来时间段 OOS（样本外）”验证
  - 人话：不只看“换股票还能不能行”，还要看“换到未来新行情还能不能行”。

- 第五优先
  - 评估是否把稳定、只读、不替 RL 直接做答案的 `market_env` 摘要纳入未来 observation 新版本
  - 前提：必须满足 observation freeze 的升级条件，不能随手新增维度。

### 14.7 同步测试 / 报告安排（避免后面只靠口头判断）

- 测试脚本应同步覆盖
  - 训练窗口元数据是否正确落盘
  - broad / fine / holdout 选择是否符合当前正式契约
  - 股票池是否已收口到基础股票池
  - 板块 / 筹码特征缺失时是否被 preflight 正确拦截或留痕
  - 续训专用学习率 / 步数是否按契约生效并落盘
  - incumbent registry / 冷启动兜底选择是否符合正式口径
  - compare 是否正确执行“硬门禁 + 复合比较 + 最小提升阈值”
  - 重复 seed / 不同 seed 的 compare 报告是否能区分“稳定性验证”与“新知识学习”

- 正式报告建议新增的最小观察点
  - 当前训练窗口覆盖的起止日期
  - 当前 broad / fine / holdout symbol 数量与哈希
  - 当前特征集版本与 observation schema
  - 当前训练是否包含板块 / 筹码特征
  - 当前 compare 是“续训 challenger”还是“重复 seed 稳定性复核”

---

## 15）与现有文档的关系

- 与 `my/fix-rl-2.md` 的关系
  - `my/fix-rl-2.md` 负责保留 RL 主线业务升级的历史来路，不再作为当前实施入口。
  - `fix-rl-3` 负责其中最关键的“持续进化 / 自举续训”专项收口。

- 与原计划中的 `fix-rl-self-warmstart-1.md` 的关系
  - 建议：不再单独起一个更窄的文档，避免脑裂。
  - 当前正式口径：由 `fix-rl-3` 统一承接“持续 warm-start + 自举续训 + incumbent/challenger”。

---

## 16）当前推荐下一步

- 下一步要做什么（目标）
  - 先按 Phase A-B 落“最小自举续训闭环”，不要一上来做锦标赛或新算法。

- 为什么这样排（贴近赚钱）
  - 先让模型真正具备“记住上周经验继续学”的能力，才能让后续更长训练、更好奖励、更复杂算法有业务价值。

- 做完如何判断有没有用（验收）
  - 看正式 manifest / compare decision / artifact 血统链，确认不再是“每次从零”，并能连续多轮保留更强模型。
  - 如果当前没有兼容 incumbent，就直接走正式训练第 1 轮；训练成功后让该结果直接成为正式 incumbent，不再使用独立 bootstrap 工具。
