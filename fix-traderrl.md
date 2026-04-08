# 文件路径：fix-traderrl.md
# 文件名：fix-traderrl.md
# 文件职责：规划“保留 trader→team fusion 主链不变、将 4 个 trader 的正式交易主脑切换为 RL incumbent、并下线简单规则交易主脑”的实施蓝图与验收清单。

# fix-traderrl

## 1）结论小结

- 我们想做什么（目标）
  - 保留现有 `trader 提供交易建议 -> team fusion 融合 -> 最终交易计划生成` 的主链结构不变。
  - 主要改造点不是团队融合层，而是 `stable / trend / opportunistic / explorer` 这 4 个 trader 的“建议来源”。
  - 目标是把当前仍由简单规则 `generate_signals(...)` 主导的 trader 交易建议，切换为由各自 `RL incumbent`（当前正式冠军模型）直接生成。

- 为什么要做（贴近炒股赚钱）
  - 当前训练链已经很强，但生产 trader 仍有大量显式规则主导，容易出现“训练系统很先进，真正赚钱主链却还是规则在交易”的脱节。
  - 如果继续长期保留“规则主脑 + RL 辅助字段”的状态，就会让 RL 投入难以真正转化为收益、回撤、仓位节奏上的改进。
  - 本方案的核心收益不是“技术更先进”，而是让 RL 训练成果真正进入正式交易计划主链，直接影响买入、加减仓、退出这些赚钱动作。

- 做完如何判断有没有用（可执行验收）
  - 交易计划生成时，4 个 trader 的正式建议来源要能明确显示为 `RL incumbent`，而不是规则方法。
  - Docker 正式口径下，计划生成 / team fusion / order builder / offline_eval / promotion_evidence 相关测试必须通过。
  - `offline_eval / promotion_evidence / phase25` 中能看见本轮 RL 主脑切换后，对收益、夏普（风险调整后收益）、回撤、换手的正式影响。

## 2）当前事实（防脑裂必读）

- 已核对事实
  - `123trader.md` 的核心判断属实：当前生产 trader 远没有完全 RL 化，`stable / trend / opportunistic / explorer` 的 `generate_signals(...)` 仍明显包含规则交易逻辑。
  - 当前 canonical prediction adapter：`zservices/trading/trading_plan_generation_service.py::_predict_trader_decision(...)`
    - 先调用 `generate_signals(...)`
    - 再 best-effort 补 `generate_learning_fields(...)`
  - 上述事实是本方案启动前的基线，不是当前完成态；当前正式默认已切到 `RL incumbent basket serving`，交易计划主链已删除 `learning_fields_only / shadow` 这类中间模式，不再允许在 trader 生成计划时重复 compare。

- 已存在且必须复用的正式资产
  - RL 正式冠军注册表：`runtime_data/trader_rl_incumbent_registry.json`
  - RL 正式训练入口：`zservices/training/rl_training_runtime.py`
  - RL 正式模型签名：注册表 `signature` 中已有
    - `observation_schema_version`
    - `feature_set_id`
    - `env_family=seat_portfolio_v1`
    - `action_space_family=continuous_target_position`
  - 模型工件加载能力：`zinfra/persistence/model_artifact_store.py`
  - RL 服务快照能力：`zservices/training/serving_model_snapshots.py`

- 已存在但不应误复用的旧资产
  - 历史 RL adapter 文件
    - 属于旧时代适配器
    - 输入/动作语义和当前 `seat_portfolio_v1 + continuous_target_position` 正式主链不一致
    - 本方案不以它为正式实现基础
    - 截至当前已完成态：该文件已物理删除，`StrategyManager` 的历史 `strategy_type=rl` 分支已收口为 fail-fast 显式拒绝旧入口

- 当前最高边界
  - `DESIGN.md > 用户指令 > AGENTS.md`
  - 本文档是“实施蓝图”，不是项目级 SSOT。
  - 项目级正式契约仍以：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/architecture/RL_MAINLINE_GUIDE.md`
    为准。
  - trader 计划生成主链已不再保留 `shadow / learning_fields_only` 模式；正式只认 `incumbent`
  - 训练侧/回放侧若仍有 `shadow` 术语，必须只按训练诊断、历史回放或 facts-only 证据理解，不得再误读成正式 trader 切换开关

## 3）本方案明确保留与明确替换的内容

- 明确保留（不能破坏）
  - `trader -> team fusion -> final trading plan` 主链结构
  - team fusion 作为统一团队融合与责任归属层的职责
  - order builder 作为预算/现金/订单可执行性裁剪层的职责
  - `offline_eval / promotion_evidence / phase25` 作为正式赚钱验收主链

- 明确替换（本方案核心）
  - 4 个 trader 当前以规则为主的正式交易主脑
  - 当前“RL 主要在 learning_fields / shadow 旁路生效”的状态

- 明确下线（战略决策）
  - 不再把“规则主脑 vs RL 主脑长期并行比较”作为正式策略方向
  - 不再接受“正式主链看起来在用 RL，实际静默回退到规则”的实现
  - 不再将简单规则交易主脑保留为正式生产默认路径

## 4）当前结构 -> 目标结构

- 当前结构
  - `stock_selection snapshot`
  - `per-trader rule generate_signals(...)`
  - `learning_fields shadow / evidence`
  - `team_signals`
  - `order_builder`
  - `trading_plan / offline_eval / promotion_evidence`

- 目标结构
  - `stock_selection snapshot`
  - `per-trader RL incumbent basket serving`
  - `team_signals`
  - `order_builder`
  - `trading_plan / offline_eval / promotion_evidence`

- 人话说明
  - 以后不是把团队融合砍掉，而是把“每个 trader 怎么想”这层，从规则脑子换成 RL 脑子。
  - 团队层仍负责“4 个 trader 的意见怎么合成最终策略”。

## 5）推荐方案与备选方案

### 5.1 推荐方案（最省心）

- 方案名
  - `篮子级 RL serving + team fusion 保持不变 + 规则正式下线`

- 核心做法
  - 新增一套正式 `RL serving runtime`，从 `trader_rl_incumbent_registry.json` 读取每个 trader 的冠军模型。
  - 在 trader snapshot 层，按 trader 一次性对其候选股票篮子做 RL 推理。
  - 产出标准化的 per-trader signals，再交给现有 `team_signals` 融合。
  - 正式路径中不再把规则 `generate_signals(...)` 作为默认主脑。

- 为什么推荐
  - 最符合当前 RL 正式训练环境 `seat_portfolio_v1` 的多股票/席位级语义。
  - 不破坏 team fusion 主链。
  - 复用现有冠军注册表、artifact store、模型签名、plan metadata 留痕能力，脑裂风险最低。

- 缺点
  - 需要补一套训练期 observation 到推理期 serving 的正式桥接层。
  - 影响面比“只改 learning_fields”大，但这是实现“RL 真交易”所必须付出的复杂度。

### 5.2 备选方案（更快但不推荐）

- 方案名
  - `逐票 RL 推理替换当前 generate_signals(...)`

- 为什么不推荐
  - 当前正式 RL 主训练环境是 `seat_portfolio_v1`，本质是篮子级/席位级决策。
  - 如果落地时强行按单票逐个推理，训练和生产语义会错位。
  - 最终容易得到“训练成绩很好，但落地效果不稳”的假结论。

## 6）关键设计原则（必须写死）

- 原则 1：正式链路不能静默回退到规则
  - 正式主链一旦切换到 RL 主脑，缺模型、签名不兼容、推理失败，都必须显式报错或显式阻断，不允许自动回退到规则继续出计划。
  - 人话：宁可明确失败，也不能假装正常、偷偷把交易质量拉回规则时代。

- 原则 1.5：允许迁移总闸，但不允许失败后偷偷切回规则
  - 首次切主链期间，允许保留一个显式迁移开关（人话：上线总闸），用于控制“正式是否已切到 RL 主脑”。
  - 该开关只能有两类结果：
    - 明确开启：正式走 RL incumbent
    - 明确关闭：仍处迁移准备阶段，不宣称已完成切换
  - 一旦开关开启后，运行期遇到缺模型、签名不兼容、推理失败，只允许显式阻断或显式报错，不允许因异常再偷偷落回规则主脑。
  - 验收重点：
    - 错误留痕必须包含 `decision_source=rl_error`
    - 必须包含 `fallback_blocked=true`
    - 必须包含 `fallback_reason`

- 原则 2：保留团队融合，不保留规则主脑
  - team fusion 是组织结构，不是问题根源。
  - 要替换的是 trader 的决策内核，不是团队融合链路。

- 原则 3：训练/推理 observation 必须同源
  - 推理时使用的 observation 构建逻辑，必须复用正式训练期的 observation 契约与版本。
  - 禁止新写一套“看起来差不多”的推理特征拼装器。
  - 若 serving 候选股票数大于模型签名中的 `seat_symbol_count`，必须使用确定性的 slot 投影规则（人话：先按固定规则挑出能进模型的那几只），禁止临时随手截断。

- 原则 4：生产只认 incumbent
  - 正式生产 RL 主脑只认 `trader_rl_incumbent_registry.json`
  - 不认“最新 run”
  - 不认“shadow best-effort”
  - 不认“手工指定 candidate”

- 原则 5：简单规则策略不再作为正式比较对象
  - 本方案不再做“RL vs 规则”的长期对照主线。
  - 规则只允许短期迁移期辅助验证，之后必须下线。

## 7）工作阶段与工作项

### Phase 0：现状核对与边界冻结【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 核对 `123trader.md` 的核心判断是否属实
  - `[completed]` 核对当前 4 个 trader 的 `generate_signals(...)` 仍以规则逻辑为主
  - `[completed]` 核对当前正式冠军注册表、artifact store、serving snapshot 资产已存在
  - `[completed]` 核对当前第一阶段“已持仓调仓由 RL learning_fields 优先接管”已落地且 Docker 回归通过

### Phase 0.5：先写项目契约 / SSOT，再写代码【completed】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 先更新 `README.md`
  - `[completed]` 先更新 `docs/architecture/PROJECT_CONTRACTS.md`
  - `[completed]` 先更新 `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `[completed]` 先更新 `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `[completed]` 在正式文档里明确：
    - 当前仍是“第一阶段：已持仓调仓优先由 RL learning-fields 接管”
    - 本方案是“第二阶段：4 trader 正式主脑切到 RL incumbent”
    - team fusion 保留
    - 规则主脑将退出正式主链
  - `[completed]` 在正式文档里增加“迁移期开关口径”说明：
    - 允许显式迁移总闸
    - 不允许静默 fallback
    - 不允许把迁移态误写成“已正式完成切换”

### Phase 1：新增正式 RL serving 基座【completed】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 新增 `zservices/training/rl_serving_runtime.py`
  - `[completed]` 新增 `zservices/training/rl_serving_runtime_observation.py`
  - `[completed]` 复用正式训练 observation 契约，构建 serving 期 observation
  - `[completed]` 增加从 `trader_rl_incumbent_registry.json` 读取冠军模型的统一入口
  - `[completed]` 增加模型签名校验：
    - `observation_schema_version`
    - `feature_set_id`
    - `env_family`
    - `action_space_family`
    - `seat_symbol_count`
  - `[completed]` 增加 standardized output：
    - per-symbol `target_position`
    - `confidence`
    - `signal_action`
    - `raw_strength`
    - `policy_entry_score`
    - `policy_entry_score_source`
    - `reasoning`
    - `selection_score_raw / effective_selection_score`
    - `owner_trader / seat_id / source_traders`
    - `decision_source=rl_incumbent`
  - `[completed]` 补一层显式迁移控制：
    - 正式迁移开关读取
    - 未开启时不宣称已切主链
    - 已开启后若 RL 不可用则显式阻断，不允许规则兜底
  - `[completed]` 明确 serving 候选投影规则：
    - 候选输入来源固定为正式 `stock_selection snapshot`
    - 若候选数超过 `seat_symbol_count`，按确定性 ranking / tie-break 进入 observation slots
    - 同一输入快照必须得到同一组 slots，保证回放可复现

### Phase 2：trader snapshot 切换到 RL 主脑【completed】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 在 `trading_plan_generation_service_trader_signals_snapshot.py` 接入 per-trader RL basket serving
  - `[completed]` 让正式 plan generation 优先使用 RL serving 产出的 per-trader signals
  - `[completed]` 在正式模式下，去掉对规则 `generate_signals(...)` 的默认调用
  - `[completed]` 推理失败时显式写出：
    - `decision_source=rl_error`
    - `fallback_blocked=true`
    - `fallback_reason=...`
  - `[completed]` 禁止把规则结果当作“无痕兜底”继续出正式交易计划

### Phase 3：保留 team fusion，不改团队职责【completed】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 保持 `team_signals.py` 作为唯一团队融合主入口
  - `[completed]` 校验 RL serving 产出的 signals 能无缝进入 `team_signals`
  - `[completed]` 校验 owner/supported trader、seat_id、policy_entry_score 等关键字段继续稳定
  - `[completed]` 在 diagnostics 中明确增加：
    - `per_trader_decision_source`
    - `per_trader_rl_artifact_id`
    - `per_trader_signature_summary`

### Phase 4：规则正式下线与代码清理【in_progress】

- 状态
  - `[in_progress]`

- 工作项
  - `[completed]` 先完成“逻辑下线”：
    - 正式计划生成不再调用规则主脑
    - 即便保留迁移开关，也不得允许“RL 出错 -> 自动回规则”
  - `[pending]` 再完成“物理清理评估”：
    - 评估 `stable / trend / opportunistic / explorer` 中哪些规则逻辑可以删除
    - 评估相关老测试是否应改写或删除
  - `[in_progress]` 清理明显旧资产：
    - `[completed]` 历史 RL adapter 文件已确认不再被正式链路引用，并已物理删除
    - `[pending]` 4 个 trader 内部旧规则逻辑仍待评估是否可物理删除
  - `[in_progress]` 删除分两步执行：
    - `[completed]` 历史 RL adapter 已走完两步：先切断正式调用，再在 Docker 正式回归通过后物理删除
    - `[pending]` 4 个 trader 旧规则逻辑仍按“两步删除”执行：
      - 第一步：只切断正式调用路径，保留代码供迁移回归与证据对照
      - 第二步：Docker 正式回归通过后，再做物理删除
  - `[pending]` 所有删除必须满足：
    - Git 跟踪状态正确
    - 无正式 import 残留
    - 无测试误依赖残留

### Phase 5：文档/测试/验收收口【completed】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 回填 `README.md` / `PROJECT_CONTRACTS.md` / `RL_MAINLINE_GUIDE.md` / `MODEL_VERSION_REGISTRY.md` 的完成态说明
  - `[completed]` 让新人/新 AI 能明确知道：
    - trader 正式主脑已切到 RL incumbent
    - 规则 generate_signals 不再是正式主路
    - team fusion 仍保留
  - `[completed]` 补迁移完成态说明：
    - 迁移总闸已进入正式开启态
    - 规则主脑已退出正式主链
    - 历史迁移说明保留在文档归档，不再作为现役入口

## 8）拟定接口与契约

- 推荐新增入口
  - `build_trader_rl_incumbent_signals(...) -> tuple[signals, diagnostics]`
  - `predict_trader_rl_target_rows(...) -> dict`

- 位置建议
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`

- 最小入参
  - `trader_type`
  - `symbols`
  - `as_of_date`
  - `cfg`
  - `data_manager`
  - `plan_inputs`
  - `account_config`
  - `history_cache`

- 最小输出字段
  - `target_position`
  - `signal_action`
  - `confidence`
  - `raw_strength`
  - `policy_entry_score`
  - `policy_entry_score_source`
  - `owner_trader`
  - `seat_id`
  - `source_traders`
  - `trader_intended_target_position`
  - `urgency`
  - `selection_score_raw`
  - `effective_selection_score`
  - `training_run_id`
  - `training_manifest_path`
  - `training_evidence`
  - `reasoning`
  - `decision_source`

- 强约束
  - `decision_source` 只允许：
    - `rl_incumbent`
    - `rl_error`
    - `migration_shadow_only`
  - 正式路径最终只允许 `rl_incumbent`
  - 不允许最终长期保留 `rules_fallback`

## 9）测试修订计划（必须同步）

- 新增测试
  - `tests/unit/zservices/training/test_rl_serving_runtime.py`
    - 冠军注册表读取
    - artifact 加载
    - 签名不兼容阻断
    - 推理输出结构
  - `tests/unit/zservices/test_trader_rl_serving_routing.py`
    - trader snapshot 优先走 RL serving
    - 不允许静默回退规则
    - 错误时必须显式留痕

- 修改现有测试
  - `tests/unit/zservices/test_trader_prediction_adapter.py`
    - 更新正式语义：prediction adapter 不再默认代表规则主脑
  - `tests/unit/zservices/test_trading_plan_generation_evidence.py`
    - 增加 `decision_source`
    - 增加 RL artifact/signature 留痕断言
  - `tests/unit/zservices/test_phase25_offline_eval_verify_summary.py`
    - 增加 RL 主脑来源读板

- 待删除/重写测试（物理清理阶段评估）
  - `tests/strategies/ai_traders/*` 中大量直接验证规则行为的测试
  - 这些测试要么：
    - 改为验证 RL serving 适配契约
    - 要么在规则下线后安全删除

- 正式 Docker 验收命令（计划口径）
  - 先跑 RL serving 定向测试
  - 再跑交易计划主链回归
  - 最后跑 offline_eval / promotion_evidence 相关回归

## 10）废弃代码/脚本安全删除计划

- 删除原则
  - 先“逻辑下线”，后“物理删除”
  - 先确认无正式消费者，再删文件
  - 先补测试，再删代码
  - 先完成 Docker 正式回归，再删 trader 规则主脑相关代码
  - 物理删除后，必须同步更新文档，明确“已退役、禁止恢复默认引用”

- 首批删除评估对象
  - 历史 RL adapter 文件
  - 4 个 trader 中的旧规则实现片段
  - 与规则主脑强耦合但不再进入正式链路的测试/说明文档

- 删除验收
  - `rg` 检索无正式引用
  - Docker 测试通过
  - README / 契约 / fix 文档都同步完成

## 11）风险清单

- 短期风险
  - RL serving observation 与训练 observation 不一致，导致“训练像真钱、生产不像真钱”
  - 某个 trader 缺冠军模型，导致团队层少一路建议
  - 规则测试大量失效，影响迁移节奏

- 长期风险
  - 如果保留过多规则残留，未来容易又被新窗口误接回正式主链
  - 如果不把 `decision_source`、artifact、signature 留痕写死，后面无法可靠复盘“到底是谁在交易”

- 风险应对
  - 正式主链严禁 silent fallback
  - 推理期 observation 与训练期 observation 同源
  - 按 Phase 分阶段实施，不一次性大爆炸重构

## 12）停止条件

- 满足以下条件才算本方案完成
  - 4 个 trader 的正式交易建议来源切到 RL incumbent
  - team fusion 主链保持不变
  - 规则主脑不再进入正式生产路径
  - 关键文档、测试、读板同步完成
  - Docker 正式回归通过
  - 废弃规则资产完成安全删除或明确归档

## 13）当前建议的实施顺序

- 推荐顺序
  - 第 1 步：完成 Phase 0.5，先把项目契约 / SSOT 写清楚
  - 第 2 步：完成 Phase 1，先把 RL serving 基座搭好
  - 第 3 步：完成 Phase 2，在 trader snapshot 层切换正式主脑
  - 第 4 步：完成 Phase 3，确保 team fusion 无缝承接
  - 第 5 步：完成 Phase 4，规则正式下线与清理
  - 第 6 步：完成 Phase 5，文档/测试/验收收口

- 人话
  - 先把“说明书”写对，再把 RL 真正接上，最后再拆规则；不是一上来就边删边改，避免把交易主链弄断。

## 14）明日实施起步清单（给新窗口直接开工）

- 我们想做什么（目标）
  - 让新窗口明天可以直接按正确顺序实施，不再先花很多时间重判方向。

- 为什么要做（贴近炒股赚钱）
  - 如果开工顺序错了，最容易先碰旧规则删除、或误改 team fusion，最后把正式交易主链改乱，影响真钱策略质量。

- 做完如何判断有没有用（验收）
  - 新窗口能够直接从 Phase 1 开始实现，并且先做 RL serving 基座与接线路径，不先碰物理删旧代码。

- 起步顺序（固定）
  - 第 1 步：先做反脑裂检索，确认 `trader snapshot / team_signals / order_builder / artifact store / registry` 的当前入口
  - 第 2 步：先做 `Phase 1` 的 `rl_serving_runtime` 与 observation 桥接
  - 第 3 步：再做 `Phase 2` 的 `trader snapshot` 路由切换
  - 第 4 步：完成定向测试后，再评估 `Phase 4` 的规则物理退役

- 明确先不要做
  - 不要一上来删 `stable / trend / opportunistic / explorer` 里的旧规则代码
  - 不要先改 `team fusion` 业务职责
  - 不要先改 `order builder` 的资金/订单裁剪语义

- 新窗口最小验证顺序
  - 先过 registry / signature / serving 输出结构测试
  - 再过 trader snapshot 路由与 `no silent fallback` 测试
  - 最后再过 trading plan 主链与 evidence 相关测试
