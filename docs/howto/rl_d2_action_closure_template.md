<!--
文件路径：docs/howto/rl_d2_action_closure_template.md
文件名：rl_d2_action_closure_template.md
文件职责：说明 D2-action 正式对照的收口模板用途、生成命令与长期使用边界
-->

# D2-action 正式收口模板

## 当前定位

- 本文只说明 D2 action pair-run 的研究收口模板。
- 模板服务人工研究入口，不是生产主链报告，也不能替代 `offline_eval / promotion_evidence / profit_path_diagnostics`。
- 若 pair-run 研究入口被删除，本模板也应同步删除或改造成新的正式研究模板。

## 它是干什么的

- 这不是“一次性临时便签”，而是历史 D2 研究阶段沉淀下来的长期复用收口模板。
- 当前主要服务 `stable / explorer` 的 pair-run 正式对照；后续如果换成别的 trader，只要继续沿同一套 pair-run 产物结构，也可以复用。
- 人话：它不是今晚跑完看一眼就扔的草稿，而是帮我们以后每次都按同一把尺子判断“这轮 RL 调优到底有没有更值钱”。
- 当前定位补充：它只服务“人工研究入口”的正式收口，不是生产主链报告模板。
  - 人话：它的价值是帮研究阶段少翻 JSON，不代表系统会自动按它做生产切换。

## 与当前正式主线的关系（必须记住）

- 本文定位
  - 这是研究模板，不是当前正式主线说明书。
- 当前边界
  - 它不能替代 `README.md`、`RL_MAINLINE_GUIDE.md`、`PROJECT_CONTRACTS.md`。
  - 它不能单独作为“该不该继续给 RL 加职责”的证据。
  - 若研究结论和 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics` 冲突，优先先查这些正式层级证据。
- 固定读板顺序
  - 先看 `stock_selection_quality`
  - 再看 `position_sizing_posterior`
  - 再看 Team Gate 与 `profit_path_diagnostics`
  - 最后才看 `closure_report.md`
  - 人话：研究模板是辅助判断，不是项目级真相。

## 产物结构

- 批跑目录：`runtime_data/tmp/d2_action_tuning_pair_<tag>/`
- 固定收口文件：
  - `summary.txt`
  - `state.env`
  - `pair.log`
  - `closure_report.md`
- 每轮正式读板快照：
  - `<label>.offline_eval_last.json`
  - `<label>.promotion_evidence_last.json`

## 生成方式

- 夜间 pair-run 结束后会自动生成：
  - `bash tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`
- 若要手工重生报告：
  - `python3 tools/write_d2_action_pair_closure_report.py --pair-dir runtime_data/tmp/d2_action_tuning_pair_<tag>`

## 报告里重点看什么

- 训练层：
  - `net5`（最贴近“扣最低佣金后还赚不赚钱”）
  - `mdd`（最大回撤）
  - `quality_gate / evidence_gate`
  - `贴0边占比 / 贴1边占比 / 中间仓位占比`
- 正式读板层：
  - `preferred_horizon`（优先观察周期）
  - `total_return`
  - `max_drawdown`
  - `win_rate`
  - `profit_factor`
  - `fees_total`
  - `promotion reason`

## 使用边界

- 这是开发 / 验证阶段的正式收口模板，不是生产发布报告。
- 但它不是临时产物：只要还在复盘历史 D2 研究，或继续沿同一 pair-run 结构做人审研究，这个模板就应该保留。
- 禁止把模板里自动生成的事实表，直接包装成“已经可生产赚钱”的结论；最终仍要回到 `offline_eval + execution_diagnostics + promotion_evidence/phase25`。
- 若后续 `pair-run` 研究入口被正式删除，这份模板也应同步删除或改造成新的正式研究模板，禁止留下只会误导人的死文档。
- 若后续字段扩展影响云端复盘或长期记忆，也必须同步检查 `cloud_review / review_case_pack / review_memory / evaluation_entrypoints`，避免研究模板与正式读板继续分叉。
