# 文件路径：fix-tisheng.md
# 文件名：fix-tisheng.md
# 文件职责：把《诊断优化建议-chatgpt.md》里值得借鉴的“赚钱链条诊断提升”建议，收口成符合当前项目现状的实施蓝图，明确边界、阶段任务、测试修订与清理动作，避免后续脑裂开发。

# fix-tisheng

## 1）结论小结

- 我们想做什么（目标）
  - 在不改变当前正式主链 `selector -> trader RL serving -> team fusion -> sizing -> order builder -> offline_eval/promotion_evidence` 的前提下，补一层“赚钱链条诊断”能力。
  - 这层能力不是为了再造一套回测/归因系统，而是为了更明确回答 4 个问题：
    - `team` 是否真的比“最强单 trader”更赚钱；
    - 4 个 trader 是否真的有风格差异；
    - `team / sizing / execution` 哪一层在吃掉利润；
    - 某个 trader 变弱到底是模型问题，还是 seat 空间被旧持仓挤占。

- 为什么要做（贴近炒股赚钱）
  - 现在项目已经有很多正式事实，但还缺一套固定口径，把“谁在赚钱、谁在吃利润”说清楚。
  - 如果这层诊断不补，后续很容易继续盲目训练、盲目改融合、盲目加特征，最后浪费训练时间和算力，赚钱效率反而下降。
  - 这项工作最直接的收益不是“多一个页面”，而是让 AI 和人都能更快决定：下一步该补 selector、补 RL、补 team 融合，还是补仓位/执行治理。

- 做完如何判断有没有用（可执行验收）
  - 至少能稳定输出一份正式诊断资产，明确展示：
    - `team vs best_single_trader vs equal_weight_committee`
    - trader 风格真实性
    - trader 意图到 team/sizing/order 的稀释链
    - seat 容量压力
  - 这些结果必须进入 `evaluation_asset_manifest / context_hub / tools/readme-tools / README`，保证新人和新 AI 知道入口。
  - Docker 正式口径下，相关服务测试、索引测试、UI 只读测试都能通过；没有再长出第二套评估中心。

---

## 2）当前事实（防脑裂必读）

- 当前正式主链已存在，且不应推翻
  - `selector -> trader RL incumbent serving -> team fusion -> sizing -> order builder -> offline_eval / promotion_evidence`
  - 当前真正缺口不是“系统没接通”，而是“赚钱链条归因还不够硬”。

- 当前已存在且必须复用的正式资产
  - 正式离线赚钱验收：`runtime_data/trading_plan_offline_eval_last.json`
  - 正式晋升证据：`runtime_data/promotion_evidence_last.json`
  - 生产对齐回放：`tools/run_production_aligned_replay.py`、`zservices/trading/production_aligned_replay_service.py`
  - Team Gate 长窗研究：`tools/submit_team_gate_long_window_compare_request.py`、`zservices/trading/team_gate_long_window_compare_service.py`
  - trader 计划信号快照：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py`
  - RL 归因与报告总目录先例：`docs/architecture/RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md`
  - 资料总目录：`runtime_data/context_hub/manifest/context_hub_last.json`
  - 问题导向索引：`runtime_data/test/evaluation/evaluation_asset_manifest_last.json`

- 当前已存在的重要字段/抓手
  - `action_counts / seat_action_mode_counts`
  - `raw_strength / urgency`
  - `trader_intended_target_position`
  - `final_target_position / desired_delta_position / scheduled_target_today`
  - `owner_trader / source_traders / seat_id`
  - `selection_score_raw / effective_selection_score`
  - `team_signals / order_builder / plan diagnostics` 相关留痕

- 当前尚不存在、不能误写成“现成就有”的东西
  - `best_single_trader_plan` 不是当前稳定 SSOT 成品，而是需要基于现有 per-trader 计划或回放结果派生的对照结果。
  - `equal_weight_committee_plan` 也不是当前稳定 SSOT 成品，需要在研究/诊断层显式生成对照，不可假设仓库已经有正式 latest。
  - 因此，后续实施时必须明确：这是“新增对照比较器”，不是“读取一个已经存在的正式 JSON”。

- 当前最高边界
  - `DESIGN.md > 用户指令 > AGENTS.md`
  - 本文档是实施蓝图，不是项目级 SSOT。
  - 真正实施前，必须先更新项目契约/入口文档，再写代码：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `tools/readme-tools.md`

---

## 3）对《诊断优化建议-chatgpt.md》的真实性与价值评估

### 3.1 属实且高价值，建议进入推荐方案

- `P1 team 是否真增益`
  - 属实。
  - 当前项目确实更缺“team 是否稳定优于 best single trader”的固定验收口径。
  - 这是最贴近赚钱的问题，优先级最高。

- `P2 trader 风格真实性报表`
  - 属实。
  - 当前仓库已有 `action_counts / seat_action_mode_counts / urgency / raw_strength` 等事实字段，足够做第一版。
  - 这能直接回答“4 个 trader 是真分化，还是名字不同但行为趋同”。

- `P4 trader 意图被 team/sizing/execution 稀释多少`
  - 属实。
  - 当前链路里 trader 意图、仓位控制、执行推进都已存在，只是还没有系统化串成一条“利润被谁吃掉”的读板。
  - 这是赚钱链条归因里的关键抓手，建议高优先级推进。

- `P5 seat 容量/持仓拥挤诊断`
  - 属实。
  - 当前 held symbols 优先占 seat，本来就会影响 opportunistic / explorer 这类更依赖新机会的 trader。
  - 这不是技术细节，而是直接影响赚钱空间的业务问题。

### 3.2 属实，但建议先做 research-only / readonly，不宜直接进正式门禁

- `P6 行为质量门`
  - 建议保留，但第一阶段只做 `readonly diagnostics`（只读诊断）。
  - 原因：当前更缺的是“先看清楚”，不是“马上加一层新的正式卡口”。
  - 若过早把行为质量写入正式 promotion gate，容易在证据不足时把系统卡得过死，影响训练收益转化。

### 3.3 有价值，但不建议现在就作为推荐方案主轴

- `P3 固定候选池评测`
  - 有价值，但复杂度明显更高。
  - 它跨 selector、portfolio context、seat runtime、trader serving 编排，属于“更强但更复杂”的后续研究能力。
  - 如果现在和推荐方案一起做，容易把最小可验证闭环拖慢。

### 3.4 明确不建议照搬的方向

- 不建议现在让 RL 直接接管最终 order
  - 这和当前项目“保留 trader -> team -> final plan”主链目标不一致。

- 不建议现在重写 team 融合算法
  - 当前更缺的是“先证明它是否增益”，不是马上重写。

- 不建议现在再扩更多 trader
  - 当前 4 个 trader 已足够做一轮高价值的风格真实性和融合增益诊断。

---

## 4）当前结构 -> 目标结构

- 当前结构
  - `offline_eval / promotion_evidence / production_replay / team_gate / trader_signals_snapshot / rl_attribution / review_case_pack / context_hub`
  - 这些资产都存在，但对“赚钱链条归因”来说，仍偏分散。

- 目标结构
  - 保留现有正式资产不变；
  - 在它们上方补一层统一的 `profit_path_diagnostics`（赚钱链条诊断，人话：一份专门说明“谁赚钱、谁吃利润、哪里该改”的总结资产）；
  - 再把新资产接入：
    - `evaluation_asset_manifest`
    - `context_hub`
    - `README / tools/readme-tools`
    - Web 只读展示

- 人话说明
  - 不是再造一套回测器、训练器、归因中心。
  - 而是把已有正式事实收口成一份更适合“做下一步决策”的统一诊断。

---

## 5）推荐方案与备选方案

### 5.1 推荐方案（最省心）

- 方案名
  - `统一赚钱链条诊断层（profit_path_diagnostics）`

- 核心做法
  - 新增一份只读诊断资产，统一汇总 4 类结果：
    - `team_value_add`：team vs best single vs equal-weight committee
    - `trader_style_authenticity`：4 trader 行为差异
    - `buy_path_dilution`：`trader_intended_target_position -> final_target_position -> scheduled_target_today -> execution_fact(if any)` 的偏差
    - `seat_capacity_pressure`：seat 被 held 挤占的程度与影响
  - 结果按场景落盘，并保留最近 5 次：
    - `official_offline_eval_latest`
    - `production_aligned_replay`
    - `team_gate_long_window_compare`
  - 先做 `readonly diagnostics`，不直接改变 production/promotion 语义。

- 为什么推荐
  - 完全复用当前主链，不另造第二套评估器。
  - 最贴近赚钱目标：先搞清楚是谁赚钱、谁吃利润。
  - 风险低：第一阶段只是新增诊断层，不直接改下单与正式 gate。

- 缺点
  - 需要认真做契约和入口收口，避免又多一套散落 JSON。
  - 如果场景设计不收口，容易和 `rl_attribution / review_case_pack` 产生解释重叠。

### 5.2 备选方案（更强但更复杂）

- 方案名
  - `推荐方案 + 固定候选池评测 + 行为质量研究门`

- 核心做法
  - 在推荐方案基础上，再补：
    - 固定候选池评测
    - readonly 行为质量门
    - 更细的高共识/低共识收益分层

- 为什么暂不推荐优先推进
  - 跨层更重；
  - 更容易把“最小闭环”拖成“大型研究工程”；
  - 当前先把 P1/P2/P4/P5 做透，更符合现状和投入产出比。

---

## 6）Step 4：反脑裂调研

- 检索关键词（不超过 10 个）
  - `production_aligned_replay`
  - `team_gate_long_window_compare`
  - `offline_eval`
  - `promotion_evidence`
  - `evaluation_asset_manifest`
  - `context_hub`
  - `trader_signals_snapshot`
  - `action_counts`
  - `seat_action_mode_counts`
  - `rl_attribution`

- 关键命中摘要（不超过 10 条）
  - `README.md` 已明确 `RL训练总览`、`生产对齐回放`、`context_hub`、`evaluation_asset_manifest` 的正式入口与职责。
  - `production_aligned_replay_service.py` 已是稳定回放外壳，支持多种回放语义，不应重复实现第二套。
  - `team_gate_long_window_compare_service.py` 已是长窗研究 canonical service，不应再为 Team 研究新造脚本中心。
  - `trading_plan_generation_service_trader_signals_snapshot.py` 已有大量 trader 行为与学习字段留痕，可直接复用。
  - `PROJECT_CONTRACTS.md` 已存在 `results.trader_style_snapshot` 的最小指标锚点，说明风格诊断并不是空想法。
  - `RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md` 已明确：新报告必须优先接入 `context_hub / evaluation_asset_manifest`，而不是另起炉灶。
  - `rl_training_workspace.md` 已明确 `RL训练总览` 只聚合正式事实，不重算第二套训练结论。
  - 当前仓库已有 `tools/rl_evaluation_p1_facts.py` 这类局部研究脚本，未来若被正式诊断层完全覆盖，应评估退役或改成 research-only，避免重复入口。

- 本次结论
  - 类型：`扩展 + 收口`
  - 不是：新建第二套回测中心
  - 不是：重写 RL 归因中心
  - 不是：重写 team 融合算法

---

## 7）契约优先（Contract First）

### 7.1 推荐新增资产

- 推荐路径
  - `runtime_data/profit_path_diagnostics_last.json`
  - `runtime_data/profit_path_diagnostics_history/*.json`

- 推荐最小 schema
  - `schema_version`
  - `generated_at`
  - `scene_type`
  - `scene_id`
  - `scene_inputs`
  - `summary`
  - `results.team_value_add`
  - `results.trader_style_authenticity`
  - `results.buy_path_dilution`
  - `results.seat_capacity_pressure`
  - `results.behavior_quality_watch`（第一阶段只读）
  - `diagnostics`
  - `source_refs`

- 强约束
  - 只引用正式 SSOT，不复制原始大 JSON 正文。
  - 缺输入时必须显式写 `missing / partial / blocked_reason`，不能伪装成正常。
  - 第一阶段不允许直接改变生产行为，不允许自动晋升/自动拦截。
  - `buy_path_dilution` 必须优先复用现有 contract 字段：
    - `trader_intended_target_position`
    - `final_target_position`
    - `desired_delta_position`
    - `scheduled_target_today`
    - 若场景里没有真实执行事实，只允许把 `execution_gap` 标成 `missing_execution_fact`，不能凭空造“实际成交目标”。
  - `team_value_add` 必须明确区分：
    - `正式已有基线`：`equal_weight`
    - `本方案新增研究对照`：`best_single_trader / equal_weight_committee`
    - 不得把三者混写成“都已经在正式 latest 中存在”。

### 7.2 场景设计（第一阶段）

- 必选场景
  - `official_offline_eval_latest`
    - 人话：直接基于当前最新正式赚钱证据，回答现在系统哪里强、哪里弱。
  - `production_aligned_replay`
    - 人话：用生产对齐回放结果看完整链路的赚钱归因。
  - `team_gate_long_window_compare`
    - 人话：专门看 team 机制在长窗里到底有没有增益。

- 后续可选场景
  - `training_post_eval`
    - 更偏训练复盘，可后接，不强求第一阶段就接。
  - `fixed_candidate_pool_eval`
    - 研究态场景，放到后续 phase，不进第一阶段正式入口。

### 7.3 UI 设计原则

- 推荐做法
  - 资产先行、页面后置：先把 `profit_path_diagnostics` 资产和索引接好，再决定是否新增轻量只读页：`赚钱诊断`
  - 页面只回答：
    - 哪个场景最近结果最值得看；
    - team 是否增益；
    - 4 个 trader 是否真分化；
    - 利润更多被谁吃掉；
    - 最近 5 次诊断在哪些场景下生成。

- 不推荐做法
  - 不在 UI 里重算第二套指标；
  - 不让 UI 成为新的研究脚本调度中心；
  - 不把 `系统概览 / RL训练总览 / 生产对齐回放` 里的大块重复信息再复制一份。

---

## 8）工作阶段与工作项

### Phase 0：现状核对与边界冻结【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 阅读 `诊断优化建议-chatgpt.md`
  - `[completed]` 核对当前主链与相关资产是否已存在
  - `[completed]` 确认本方案应走“统一诊断层”，而不是新造评估中心

### Phase 1：先写项目契约与入口文档【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 更新 `README.md`，加入“赚钱链条诊断”入口与用途
  - `[completed]` 更新 `docs/architecture/PROJECT_CONTRACTS.md`，写死新资产路径、schema 责任边界、最近 5 次保留约定
  - `[completed]` 更新 `tools/readme-tools.md`，明确工具入口、适用场景、何时应该主动使用
  - `[completed]` 已补 `docs/howto/evaluation_entrypoints.md` 与 Web 页面入口说明

### Phase 2：新增 canonical 诊断服务与资产【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 新增 canonical service，生成 `profit_path_diagnostics_last.json`
  - `[completed]` 已接 `official_offline_eval_latest / production_aligned_replay / team_gate_long_window_compare`
  - `[completed]` 写稳定 history 与最近 5 次索引
  - `[completed]` 所有输入缺失都显式标记，不允许 silent success

### Phase 3：Team 增益诊断【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 固定输出 `team plan vs best single trader vs equal-weight committee`
  - `[completed]` 明确 `best single trader / equal-weight committee` 属于新增研究对照比较器，不是读取现成正式 latest
  - `[completed]` 统一指标口径：`total_return / max_drawdown / turnover / fee_after_net_return / win_rate / profit_factor`
  - `[completed]` 对每个场景给出一句业务结论摘要

### Phase 4：Trader 风格真实性诊断【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 汇总 `buy / reduce / sell / hold` 占比
  - `[completed]` 汇总 `average_target_position / urgency / raw_strength`
  - `[completed]` 汇总 `active_symbols overlap / seat_action_mode_counts`
  - `[completed]` 输出“是否风格塌缩”的只读结论

### Phase 5：买入路径稀释诊断【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 固定输出 `trader_intended_target_position -> final_target_position -> scheduled_target_today -> execution_fact(if any)`
  - `[completed]` 计算 `team_or_upstream_gap / sizing_gap / execution_gap`
  - `[completed]` 复用现有 contract 字段，避免新造 `team_target / sizing_target / order_target` 近义词
  - `[completed]` 按 trader / symbol / aggregate 三层给摘要

### Phase 6：Seat 容量压力诊断【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 汇总 `held_symbol_count / projected_symbol_count / new_candidate_slot_count`
  - `[completed]` 输出 held 占位率与 seat 压力结论
  - `[completed]` 重点标出对 `opportunistic / explorer` 的影响

### Phase 7：行为质量观察门（readonly，第一阶段最小版）【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 只读汇总正式已有 `promotion recommendation / blockers / execution_sanity` 观察事实，避免再造第二套行为门
  - `[completed]` 明确第一阶段只做观察，不直接改 promotion gate
  - `[completed]` 已写明后续若要升级为正式门禁，必须先补更细行为字段与长窗证据

### Phase 8：UI 与索引接入【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 将新资产接入 `evaluation_asset_manifest`
  - `[completed]` 将新资产接入 `context_hub`
  - `[completed]` 新增 `赚钱诊断` 页面，并保持页面只读、不在 UI 里重算指标
  - `[completed]` 展示最近 5 次诊断结果与场景

### Phase 9：固定候选池评测（后续研究）【冻结】

- 状态
  - `[frozen]`

- 工作项
  - `[frozen]` 当前推荐方案已完成；固定候选池评测暂不推进，避免把最小闭环拖成大型研究工程
  - `[frozen]` 若未来重启，只能走 research-only 路线，不直接进入正式验收主轴

### Phase 10：测试修订与安全清理【已完成】

- 状态
  - `[completed]`

- 工作项
  - `[completed]` 补服务层测试：缺输入、场景切换、history 保留、只读边界
  - `[completed]` 补索引测试：`evaluation_asset_manifest / context_hub`
  - `[completed]` 补 UI 只读页测试
  - `[completed]` 已评估 `tools/rl_evaluation_p1_facts.py` 当前仍有训练解释价值，并明确改成 research-only helper
  - `[completed]` 已评估旧页面/旧卡片重复风险；当前无需要强删的正式重复页，维持最小改动收口

---

## 9）测试与验收要求

- 测试原则
  - 正式验证必须走 Docker 正式口径；
  - UI 只读页不能在页面里重算第二套赚钱指标；
  - 任何缺失输入都必须显式报缺，而不是展示一份“看起来完整”的假摘要。

- 推荐测试清单
  - 单元测试
    - 诊断服务 schema/场景/缺输入测试
    - 新增研究对照比较器测试（`best_single_trader / equal_weight_committee`）
    - 稀释链字段映射测试（复用 `trader_intended_target_position / final_target_position / scheduled_target_today`）
    - `evaluation_asset_manifest` 接入测试
    - `context_hub` 接入测试
  - 关键路径测试
    - `official_offline_eval_latest` 场景构建测试
    - `production_aligned_replay` 场景构建测试
    - `team_gate_long_window_compare` 场景构建测试
  - UI 测试
    - 最近 5 次结果展示
    - 场景切换
    - 缺结果时的显式提示

---

## 10）实施纪律与停止条件

- 实施纪律
  - 先文档契约，后代码；
  - 先只读诊断，后考虑正式门禁；
  - 先复用现有 SSOT，再考虑新增输入；
  - 先补最小闭环，再考虑固定候选池和高级行为门。

- 停止条件
  - 若某个方案开始重算 `offline_eval / promotion_evidence` 的正式指标，立即停止。
  - 若某个方案让 `context_hub / evaluation_asset_manifest / 新诊断页` 三者职责再次重叠，立即停止。
  - 若某个方案开始绕开 `production_aligned_replay / team_gate / offline_eval` 另造评测主链，立即停止。

---

## 11）当前结论

- 这份建议值得借鉴，而且值得落成正式实施文档。
- 当前推荐方案已实施完成，并已接入正式索引、工具入口与 Web 只读页。
- 当前正式边界是：
  - `profit_path_diagnostics` 只做赚钱链条诊断，不重算第二套正式收益；
  - `tools/rl_evaluation_p1_facts.py` 保留为 training research-only helper，不作为正式赚钱入口；
  - `固定候选池评测` 继续冻结，避免当前过度设计。
