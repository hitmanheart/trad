# 文件路径：docs/architecture/RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md
# 文件名：RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md
# 文件职责：规划 RL 归因摘要与报告入口小治理，明确业务目标、现状边界、复用策略、阶段步骤与验收口径，避免后续为 RL 再长出重复报告与第二套评估中心。

# RL 归因与报告治理方案

## 0）结论小结

- 我们想做什么（目标）
  - 在不推翻当前正式 RL 主线的前提下，新增一份面向 AI 的 `RL attribution`（RL 归因，人话：告诉我们 RL 最近到底是哪里在帮忙赚钱、哪里在拖后腿）摘要，并顺手把“报告太多、入口太散”的问题做一轮小治理。

- 为什么要做（贴近炒股赚钱）
  - 现在项目并不缺报告，也不缺证据，真正拖慢赚钱改进的是：AI 每次都要在很多 JSON、很多页面、很多文档之间来回找，才知道该改选股、改环境、改训练还是改仓位。这样会直接拖慢持续进化。

- 做完如何判断有没有用（验收）
  - 只看 4 件事：
    - AI 是否能先通过一份总目录快速找到 RL 相关正式证据；
    - `RL attribution` 是否能一页回答“选股弱 / 执行弱 / 风控弱 / 某类市场失效”；
    - 新方案是否没有长出第二套评估中心；
    - 新增内容是否复用已有 `offline_eval / promotion_evidence / ICIR / review / context_hub`，而不是再重算一遍。

---

## 1）Step 1：需求理解

- 业务目标
  - 让 AI 更快看懂：
    - RL 最近为什么变强或变弱；
    - 当前问题更像上游候选池弱，还是下游执行弱；
    - RL 在什么市场环境下更有效、什么环境下更容易失效。

- 直接收益（贴近炒股赚钱）
  - 减少“盲目继续训练”的时间浪费；
  - 更快定位该改哪一层，避免把训练预算消耗在错误方向上；
  - 让后续优化更像“基于证据调参”，而不是“看感觉调参”。

- 影响模块
  - 正式赚钱裁决层：
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - `zservices/trading/promotion_evidence_service.py`
  - 训练解释层：
    - `zservices/preflight/evaluation_asset_manifest_service.py`
    - `zservices/preflight/context_hub_manifest_service.py`
    - `docs/architecture/STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md`
  - 认知层：
    - `zservices/preflight/review_case_pack_service.py`
    - `runtime_data/review/*`
  - UI / 入口：
    - `zui/page_factory.py`
    - `tools/readme-tools.md`
    - `README.md`

- 输入输出
  - 输入：
    - `runtime_data/trading_plan_offline_eval_last.json`
    - `runtime_data/promotion_evidence_last.json`
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/stock_selection_quality_regime_slice_last.json`
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/context_hub/manifest/context_hub_last.json`
  - 输出：
    - 推荐新增 `runtime_data/rl_attribution_last.json`（+ history）
    - 推荐把新资产纳入 `context_hub`
    - 可选在现有 UI 页面挂载轻量读板

- 与长期演化关系
  - 这是“增强证据层与导航层”，不是“重做 RL 训练器”；
  - 这是为了提高 RL 主线的可解释性和调优效率，不是为了再发明一套评估系统。

---

## 2）Step 2：方案对比

### 方案 A：新增单一 `RL attribution` 摘要 + 复用现有目录（推荐）

- 方案定义
  - 只新增一份面向 AI 的 `RL attribution` 摘要；
  - 把 `regime`（市场阶段）拆解结果作为其中一个子块，而不是再新建一份 regime 报告；
  - 把新资产注册进 `context_hub`，并继续让 `evaluation_asset_manifest` 只承担“问题导向阅读顺序”职责。

- 为什么推荐
  - 最省心：不推翻现有 manifest / index / UI 体系；
  - 最贴近赚钱：更快定位根因，减少无效训练；
  - 最防脑裂：只新增 1 份主要产物，不再长一串 sibling 报告。

- 代价
  - 需要补一轮“职责边界”文档；
  - 需要调研已有页面和索引，确保不重复。

### 方案 B：重构 `context_hub + evaluation_asset_manifest + UI` 为统一大中心

- 方案定义
  - 把现有资料目录、问题入口和页面全部合并成一个“统一分析中心”。

- 不推荐原因
  - 影响面大；
  - 与 `DESIGN.md` 的“优先最小可验证闭环、避免跨层大重构”不匹配；
  - 当前问题更像“角色边界没写死”，不是“现有入口完全不能用”。

### 当前结论

- 推荐方案：`方案 A`
- 备选方案：`方案 B`
- 当前停止条件
  - 若某个新设计开始重算正式指标、复制既有 JSON 正文、或让 `context_hub` 变成第二套分析器，则立即停止。

---

## 3）Step 3：关键确认点（本轮已确认）

- 已确认 1
  - 不新建长期 `无 RL / 弱 RL` 主线，RL 仍是当前项目长期持续进化的主引擎。

- 已确认 2
  - 当前只推进：
    - `落地点 1：RL 归因摘要`
    - `落地点 2：regime 分层验收`

- 已确认 3
  - 要先调研现状，避免新报告和已有 `offline_eval / promotion_evidence / phase25 / review / ICIR` 重复。

- 已确认 4
  - 报告治理可以顺手做小治理，但不强求重构。

---

## 4）Step 4：反脑裂调研（现状事实）

- 检索关键词（不超过 10 个）
  - `context_hub`
  - `evaluation_asset_manifest`
  - `phase25_verify_summary`
  - `stock_selection_quality`
  - `promotion_evidence`
  - `offline_eval`
  - `review_case_pack`
  - `regime_similarity`
  - `training_explainer`
  - `cognitive_review`

- 关键命中摘要（不超过 10 条）
  - `context_hub_manifest_service.py` 已经在做“全资产总目录”，而且明确写死“只引用正式 SSOT，不复制正文，不重算指标”。
  - `evaluation_asset_manifest_service.py` 已经在做“问题导向阅读顺序”，并把资产分成 `formal_evaluation / training_explainer / cognitive_review` 三层。
  - `README.md` 已明确新人 / AI 默认先看 `context_hub`，说明项目已经承认“需要总目录入口”。
  - `README.md` 已明确 `phase25_verify_summary` 负责“训练证据 -> 正式赚钱验收”的统一读板。
  - `STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md` 已把 `ICIR` 新资产接入 `evaluation_asset_manifest / context_hub / UI / cloud payload`，说明“新解释资产应优先接已有目录”，不该另起炉灶。
  - 当前 `review_case_pack`、`review_memory`、`strategy_quality` 负责认知层；它们不适合承担 RL 专用根因归因。
  - 当前 `promotion_evidence` 负责“是否建议晋级 / 延后 / 继续观察”，不适合承担“完整 RL 根因归因”。
  - 当前 `offline_eval` 负责正式赚钱裁决，不适合承担“按市场阶段拆解根因”的叙事层。

- 本次方案结论
  - 类型：`扩展 + 收口`
  - 不是：重建分析中心
  - 不是：重写评估主链
  - 不是：再造第二套目录系统

---

## 5）当前现状问题（只写真实缺口）

### 5.1 当前不是“没有入口”，而是“入口职责分散”

- 已有正式总目录
  - `runtime_data/context_hub/manifest/context_hub_last.json`

- 已有问题导向索引
  - `runtime_data/test/evaluation/evaluation_asset_manifest_last.json`

- 已有正式裁决层
  - `offline_eval`
  - `promotion_evidence`
  - `phase25_verify_summary`

- 已有训练解释层
  - `ICIR`
  - `homogeneity`
  - `learning_fields_shadow`
  - `posterior`

- 已有认知层
  - `review_case_pack`
  - `review_memory`
  - `strategy_quality`
  - `cloud_review`

- 当前缺口
  - 缺少一份专门回答“RL 最近到底哪里出问题”的摘要；
  - 缺少一份把 `regime` 影响压到 RL 根因里的统一读板；
  - 缺少一个写死边界的方案，防止后续再长更多 sibling 报告。

### 5.2 当前重复风险主要不是“同指标重复”，而是“多份报告都在解释 RL”

- `offline_eval`
  - 回答：更赚钱吗

- `promotion_evidence`
  - 回答：能晋级吗

- `review_case_pack`
  - 回答：这次发生了什么

- `ICIR`
  - 回答：上游候选排序还有没有信息含量

- `phase25_verify_summary`
  - 回答：训练证据最终有没有沉淀成正式赚钱事实

- 当前缺的那句话
  - 回答：**RL 这次没赚钱，到底更像上游选股弱、执行时机弱、风险控制弱，还是某类市场失效**

---

## 6）Step 5：契约优先（Contract First）

### 6.1 推荐新增产物：`rl_attribution_last.json`

- 推荐路径
  - `runtime_data/rl_attribution_last.json`
  - `runtime_data/rl_attribution_history/*.json`

- 推荐最小字段
  - `schema_version`
  - `as_of_date`
  - `window_end`
  - `by_trader`
  - `global_summary`
  - `root_cause_priority`
  - `regime_slice_summary`
  - `upstream_references`
  - `evidence_paths`

- `by_trader.{trader}` 推荐最小字段
  - `selection_quality_summary`
  - `execution_quality_summary`
  - `risk_control_summary`
  - `regime_slice_summary`
  - `current_claim_boundary`
  - `recommended_next_focus`

- 契约边界（必须写死）
  - 只允许引用已有正式 SSOT；
  - 不允许重算正式收益 / 回撤 / 胜率 / 换手；
  - 不允许输出“自动改参数 / 自动晋级 / 自动改交易”的行为建议；
  - 只能输出“下一步更值得优先看的证据方向”。

### 6.2 `regime` 不单独长第二份大报告

- 推荐做法
  - `regime_slice_summary` 作为 `rl_attribution_last.json` 的一个子块。

- 禁止做法
  - 不新增：
    - `rl_regime_slice_last.json`
    - `rl_execution_rootcause_last.json`
    - `rl_training_rootcause_last.json`

---

## 7）Step 6：集成设计

### 7.1 复用现有目录，不新增第三套索引

- `context_hub`
  - 正式定位：全资产总目录（优先）
  - 后续动作：把 `rl_attribution` 注册进 `training` 或新增最小 `rl` topic

- `evaluation_asset_manifest`
  - 正式定位：问题导向阅读顺序（辅助）
  - 后续动作：在“为什么这轮训练看起来没进步”问题卡中，把 `rl_attribution` 纳入优先阅读链

- `tools/readme-tools.md`
  - 正式定位：工具入口，不承担完整证据分析
  - 后续动作：只补工具，不补一大堆报告正文解释

### 7.2 UI 设计原则

- 优先方案
  - 先复用现有页面，例如：
    - `promotion_review`
    - `system_overview`
    - `manual_review`
  - 若现有页面放不下，再新增轻量 `RL attribution` 读板页

- 不推荐
  - 不直接上“统一分析大中心”页面；
  - 不在 UI 再做一层手工汇总逻辑绕过 SSOT。

### 7.3 报告治理小收口（推荐顺手做）

- 收口原则
  - 正式总目录只认 `context_hub`
  - 问题导向入口只认 `evaluation_asset_manifest`
  - RL 根因摘要只认 `rl_attribution_last.json`

- AI 推荐阅读顺序（后续可写入文档 / manifest）
  - 第 1 看：`context_hub`
  - 第 2 看：`rl_attribution`
  - 第 3 看：回跳 `offline_eval / promotion_evidence / ICIR / review_case_pack`

### 7.4 云端 payload / prompt 治理（本轮新增）

- 我们想做什么（目标）
  - 顺手把“给云端 AI 的输入载荷”和“云端返回前使用的提示词约束”做一轮小治理，确保云端先看正式赚钱证据，再看解释层材料。

- 为什么要做（贴近炒股赚钱）
  - 如果云端只看 `review_case_pack / review_memory / strategy_quality` 这类解释层材料，却没先看到 `offline_eval / promotion_evidence` 的正式赚钱裁决，就容易把“训练看起来像进步”误判成“正式更会赚钱”。

- 做完如何判断有没有用（验收）
  - `training_post_eval / governance_case / paper_trading_window` 三类场景生成的 payload 中，必须都能看到“正式赚钱证据摘要”；
  - prompt 必须明确写死：`formal_evidence_summary` 优先于解释层；
  - 若 `paper` 证据和 `real` 证据混在一起，云端结论必须显式标注边界，不能把 `paper` 直接包装成正式上线依据。

- 当前现状（已核对）
  - 现有 `cloud_review_payload_service.py` 已能稳定打包：
    - `review_case_pack`
    - `review_memory`
    - `strategy_quality`
    - `stock_selection_quality`
    - `stock_selection_quality_weekly_rollup`
    - `stock_selection_quality_regime_slice`
    - `stock_selection_factor_governance`
    - `trading_plan_brief`
    - `market_env_regime_similarity`
  - 但它还没有把最关键的正式裁决摘要直接送给云端：
    - `runtime_data/trading_plan_offline_eval_last.json`
    - `runtime_data/promotion_evidence_last.json`
  - 当前 prompt 是统一通用版，边界清楚，但对不同场景的优先判断顺序还不够强。

- 推荐修订（最省心）
  - 数据侧：新增 `formal_evidence_summary`
    - 不把整份大 JSON 原样塞给云端；
    - 只提炼 `offline_eval / promotion_evidence` 里最关键、最贴近赚钱判断的摘要字段；
    - 同时保留 `formal_input_sources`，方便未来 AI 回跳原始 SSOT。
  - prompt 侧：继续维持单一 prompt 文件，但增强 scene-aware（按场景约束）
    - `training_post_eval`
      - 先区分：
        - 上游选股弱
        - 下游执行弱
        - 风控 / 仓位治理弱
        - 市场阶段失配
      - 先看 `formal_evidence_summary`，再看 `stock_selection_quality / regime_slice / review_case_pack`
    - `governance_case`
      - 先看正式裁决与 blocker，再看解释层补充
    - `paper_trading_window`
      - 必须明确：`paper` 只能说明“值得继续观察”，不能直接冒充 `real`
  - 裁剪侧：本轮不再继续扩大 payload 正文
    - 不新增第二份重型 RL 报告；
    - 不把 `phase25` 再原样复制一份给云端；
    - 若未来确需补 `phase25`，优先补轻量摘要，不补整份计划 artifact。

- 复用 / 替换 / 扩展结论
  - 类型：`扩展`
  - 不是：替换现有 cloud review 主链
  - 不是：再造新的 prompt / payload 中心

- 风险清单
  - 短期风险
    - 若把正式裁决原文整份塞入 payload，容易让云端输入膨胀，反而更难抓重点。
  - 长期风险
    - 若每个场景都各自再长一套 prompt 文件，会慢慢变成多套脑裂口径。

- 当前实施边界
  - 本轮只做：
    - `formal_evidence_summary`
    - `formal_input_sources`
    - scene-aware prompt 增强
  - 本轮不做：
    - 新 schema 输出字段扩张
    - 新云端结果自动裁决
    - 第二套长期索引系统

---

## 8）Step 7：验证与提交

- 单元测试
  - `rl_attribution` 契约测试
  - `context_hub` 新资产接入测试
  - `evaluation_asset_manifest` 新阅读顺序测试

- 关键路径测试
  - 缺少 `offline_eval / promotion_evidence / ICIR` 其中之一时，`rl_attribution` 必须显式写 `missing / partial`，不能伪装成正常；
  - `context_hub` 是否能正确索引新资产；
  - UI 若接入，只读展示不能改写正式语义。

- 正式业务验收
  - AI 能否快速回答：
    - 这轮 RL 主要更像哪类问题；
    - 哪个 trader 当前最值得优先修；
    - 问题更像上游、执行、风控还是市场适配；
    - 下一步该先看哪份正式证据。

---

## 9）工作阶段与工作项状态

### Phase A：现状盘点与边界冻结

- 状态：✅ 已完成

- `A1`
  - 内容：确认当前是否已有总目录与阅读顺序入口
  - 状态：✅ 已完成

- `A2`
  - 内容：确认当前正式裁决层 / 训练解释层 / 认知层边界
  - 状态：✅ 已完成

- `A3`
  - 内容：确认不再新建第三套索引系统
  - 状态：✅ 已完成

### Phase B：方案设计

- 状态：✅ 已完成

- `B1`
  - 内容：确定推荐新增单一 `rl_attribution` 产物
  - 状态：✅ 已完成

- `B2`
  - 内容：确定 `regime` 只作为 attribution 子块，不单独长第二份报告
  - 状态：✅ 已完成

- `B3`
  - 内容：确定 `context_hub` 为正式总目录、`evaluation_asset_manifest` 为辅助入口
  - 状态：✅ 已完成

### Phase C：后续实施（待确认）

- 状态：⬜ 待实施

- `C1`
  - 内容：补 `rl_attribution` 正式数据契约与生成服务
  - 状态：⬜ 待实施

- `C2`
  - 内容：把新资产接入 `context_hub / evaluation_asset_manifest`
  - 状态：⬜ 待实施

- `C3`
  - 内容：按需接入现有 UI 读板
  - 状态：⬜ 待实施

- `C4`
  - 内容：补测试与最小 howto / README 索引
  - 状态：⬜ 待实施

---

## 10）给后续接手人的一句话提醒

- 当前项目并不缺报告，缺的是一份能把 `offline_eval / promotion_evidence / ICIR / review` 收口成“RL 根因判断”的统一摘要。
- 后续实施时，优先复用现有目录与证据，不要为了“更完整”再造一套新索引或新报告群。
- 如果某个方案让 `context_hub`、`evaluation_asset_manifest`、`rl_attribution` 三者职责再次重叠，那就是新的脑裂，应立即停止。
