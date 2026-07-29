文件路径：docs/architecture/FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md
文件名：FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md
文件职责：记录 RL 职责迁移阶段 1 的方案状态核对表、阶段完成清理 checklist 与正式接入边界，防止把诊断 / 影子 / 正式能力混用。

# RL 职责迁移阶段 1 状态核对表

> **已退役（2026-07-29）**：本文及其 runtime、CLI、阶段卡字段仅保留历史审计用途，
> 不再生成、消费或指导当前 RL 训练、交易计划和模型晋级。当前问题诊断统一使用 paired formal
> fair25d、profit-path、selector quality 与 promotion evidence。

## 1. 目标

- 我们想做什么：给 RL 职责迁移阶段 1 每个增强能力固定`当前状态、复用优先、禁止事项、验收分级、是否允许正式接入`。
- 为什么要做：如果把只读诊断或影子结果当成正式赚钱能力，最直接后果是错误放大仓位、错误换仓，污染真实炒股赚钱证据。
- 做完如何判断有没有用：任一后续工作开工前，都能在本表查到它现在能不能进正式主链；查不到就先补表，不直接写代码。

## 2. 状态枚举

- `已生产使用`：已经影响正式主链，必须用 E/F/G 类验收保护。
- `已诊断`：已有字段或报告留痕，只能解释，不直接改正式行为。
- `影子验证`：会计算候选结果，但不得改变正式 signals、排序、权重或持仓裁决。
- `文档草案`：只有方案，未形成代码契约。
- `待实现`：方向成立，但还缺契约、消费者或测试。
- `禁止接入`：当前阶段不得进入正式主链。

## 3. 状态核对表

| 能力 | 当前状态 | 复用优先 | 禁止事项 | 验收分级 | 是否允许正式接入 |
|---|---|---|---|---|---|
| `style_fit` | `监督式小权重正式接入 / 诊断留痕` | 复用 `strategies/stock_selector_lgbm_ranker.py` 的正式 LGBMRanker 排序入口与 `runtime_data/tmp/style_fit_shadow_report_last.json` 的监督式证据；正式分数为 `LGBM 分位 + style_fit 小权重` | 不得静默改正式主排序；不得回退旧启发式规则；不得当市场环境真值分数；不得替代 LGBM 收益预测；不得隐藏 raw/final 分数差异 | E 类 | 允许按监督式来源门禁小权重接入 |
| `held_action_score` | `已诊断 / 影子验证 / H2 readiness 统一读板已落地` | 复用 `held_reasoning_snapshot`、trader held 输出骨架、`seat_state_action_summary`、正式交易计划信号；当前固定自动刷新入口为 `scheduler_trader_plan_export` 计划落盘后 best-effort 刷新，`held_action_formal_candidate_evidence_last.json` 统一输出 4-trader readiness | 不得接入正式持仓裁决、Team Gate 或 RL 训练标签；不得输出最终下单指令或最终目标仓位裁决；不得写 `trend/explorer` 专用特判分叉 | C 类；正式持仓裁决前 E/F 类 | 当前不允许 |
| `trader_posterior` | `已诊断 / 只读落地 / 并入现有 posterior 链` | 复用 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy`；当前入口为 `position_sizing_posterior_last.json::governed.trader_credibility_summary` | 不得新建第二 posterior 主链；不得和 `profitability_gate` 形成双门禁；不得直接改仓位放缩 | D 类；影响仓位缩放前升级 E 类 | 当前只允许只读解释 |
| `regime_posterior` | `已诊断 / 只读落地 / 成熟地基上渐进增强` | 复用现有 position sizing posterior / mode policy 的 regime 证据链；当前入口为 `position_sizing_posterior_last.json::governed.regime_conditional_credibility` | 不得把最终 `capital_scale_hint` 回灌 RL；不得直接改 Team Gate apply | D 类；影响正式仓位时升级 E 类 | 当前只允许只读解释 |
| `profit_path_diagnostics` 分层损耗字段 | `已诊断 / 只读落地` | 复用现有 `profit_path_diagnostics`，只读汇总正式事实 | 不得重算第二套 `offline_eval / promotion_evidence`；不得生成第二正式赚钱结论 | B 类 | 只允许只读诊断 |
| `scarcity / crowding` | `研究草案 / 禁止正式接入` | 先复用 seat budget、reentry、Team Gate 诊断 | 不得绕过 `seat_budget / reentry / promotion_evidence` 变成正式门禁 | A/B 类；申请正式配置前重立项 | 当前不允许 |
| `replacement` | `研究草案 / 禁止正式接入` | 先复用 `capped_reentry`、seat budget、order builder 风险约束 | 不得新增第二 replacement gate；不得绕过现有执行约束 | A/B 类；正式执行前 E/F 类 | 当前不允许 |
| `Team Gate apply` | `已生产使用 / 受门禁保护` | 正式链固定 guarded apply；`off/shadow/apply` 只保留给隔离长窗 compare | 不得扩成第二下单中心；不得绕过 `promotion_evidence / profit_path_diagnostics` 冲突检查 | D/E 类；影响正式权重时 E 类 | 只允许按既有门禁 apply |
| `RL 收口 / reward 专项` | `已诊断 / 只读准入门槛落地` | 复用 `fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness`、`formal_evidence_summary.rl_closure_readiness` 与现有 RL 主链测试 | 不得在上游、posterior、Team Gate 未稳定前改默认 reward / 超参 / serving；不得回灌最终门禁或资本答案 | C/G 类；正式训练默认配置变更前升级 G/D/E 类 | 当前不允许正式改 RL 主脑 |

- 口径说明（防误读）
  - `Team Gate apply=已生产使用 / 受门禁保护` 指仓库当前已有基础正式能力与配置地基。
  - `RL_MAINLINE_GUIDE.md` 中若写`当前不进入 apply`，指的是**本阶段不新增或强化新的 Team Gate apply 方案**，不是否认这份既有正式地基。

## 4. 阶段完成即清理 checklist

- 清理前必须确认：
  - 代码消费者已迁移或不存在；
  - README / docs / howto / tests 已不再引用旧入口；
  - Docker 内关键路径测试已覆盖替代入口；
  - 删除对象不是正式 SSOT、latest、history、manifest 或模型产物。
- 允许清理：
  - 已确认无人使用的历史遗留目录；
  - 已被新入口替代、且测试已覆盖的旧脚本；
  - 只用于临时实验、且不被正式报告引用的缓存。
- 禁止清理：
  - 只有关键词命中、但没有消费者迁移证据的文件；
  - 当前正式 registry、promotion、offline_eval、profit_path、selector manifest；
  - 仍被 UI、调度、测试或文档入口引用的脚本。
- 人话：先证明旧东西真的没人用，再删除；不能为了看起来干净，把仍会影响真钱证据链的入口删掉。

## 5. 当前阶段 1 结论边界

- 本表只回答`能不能接入正式主链`，不回答`哪个方案已经更赚钱`。
- `style_fit` 已按监督式来源门禁小权重进入正式 LGBMRanker 排序主分；`held_action_score / scarcity / replacement` 当前仍不能直接进入正式交易行为。
- 当前正式 `style_fit` 绑定事实（2026-04-19 下午，北京时间）：正式 registry 已切到 `runtime_data/style_fit_shadow_supervised/2026-04-13_style_fit_shadow_manifest__style_fit_explorer_repair_weighted_formal_20260419.json`；这是 `4-trader` mixed artifact，不是 explorer-only。人话：正式系统已经吃到 explorer 的新加权修法，但不会顺手让其他 3 个 trader 掉回纯 LGBM。
- 当前训练权重事实（2026-04-19 下午，北京时间）：`stable / trend / opportunistic=uniform_v1`，`explorer=explorer_repair_focus_v1`。人话：修复探索型现在会更重点学习`错杀后修复`的历史样本，这已经是正式训练语义，不再只是候选实验。
- `profit_path_diagnostics` 当前最适合做只读分层归因，不应变成第二评估中心。
- `Team Gate apply` 已是正式能力，但只能在既有 `off|shadow|apply` 门禁内增强解释，不允许扩成第二下单中心。

## 6. 现有机制边界清单（阶段 1 当前结论）

- `profitability_gate`
  - 当前职责：继续回答`整体股票池相对等权是否太弱、晋级证据是否不足`。
  - 不负责什么：不替代 per-trader 因子实验；不变成第二 posterior 主链；不一票否决已验证的 trader 个性因子小步 adopt。
  - 固定入口：`runtime_data/promotion_evidence_last.json`、`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`
- `seat_budget / reentry governance`
  - 当前职责：继续负责正式执行约束、座位治理、回补节奏保护。
  - 不负责什么：不替代上游选股修复；不直接定义 selector 排序；不扩成第二晋级裁决中心。
  - 固定入口：`runtime_data/team_seat_budget_last.json`、`docs/architecture/PROJECT_CONTRACTS.md`
- `统一评估中心`
  - 当前职责：继续只做统一入口、统一契约、统一回测事实。
  - 不负责什么：不重算第二套 `offline_eval / promotion_evidence`；不变成第二报告中心。
  - 固定入口：`docs/howto/evaluation_entrypoints.md`、`docs/architecture/PROJECT_CONTRACTS.md`
