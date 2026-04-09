文件路径：docs/howto/rl_training_workspace.md
文件名：rl_training_workspace.md
文件职责：
- 说明 Web `RL训练总览` 页的正式职责、事实来源与适用场景；
- 帮助新人和 AI 快速区分“系统概览 / 云端归因设置 / RL训练总览”的边界，避免 UI 脑裂。

# RL训练总览页

## 0）结论小结

- 我们想做什么（目标）
  - 在 Web 里补一页专门看 RL 的主看板，让人能顺着“当前正式冠军 -> 最近训练 -> 正式赚钱证据 -> RL归因 -> 云端训练后复盘”这条线看清楚 RL 最近到底有没有变强。

- 为什么要做（贴近炒股赚钱）
  - 现在 RL 相关事实分散在 `系统概览 / 云端归因设置 / 晋升证据审核 / 各类 runtime JSON` 里，读起来像很多抽屉。这样会拖慢判断“该继续训练，还是该先补选股/执行/治理”，直接影响持续进化速度。

- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - 是否能一页确认“当前生产在用哪版 RL 冠军”；
    - 是否能一页看到“最近训练结果 + 正式赚钱证据 + RL归因 + 云端训练后复盘”；
    - 是否没有再长出第二套训练评估中心。

## 1）页面边界

- 这页回答什么
  - 当前正式冠军是谁；
  - 最近训练有没有在跑、最近一轮训练结果如何；
  - 正式赚钱证据最近对 4 个 trader 是正是负；
  - RL 当前更像卡在上游选股、执行约束、治理门禁，还是市场环境失配；
  - 最近一次 `training_post_eval`（训练后复盘）云端归因说了什么。

- 这页不回答什么
  - 不负责手动触发云端归因；
  - 不负责修改训练参数；
  - 不负责晋升/切换正式冠军；
  - 不重算第二套收益、回撤、胜率、换手指标。

## 2）与现有页面的关系

- `系统概览`
  - 定位：全系统综合只读摘要；
  - 口径：只保留 RL 的简版摘要与入口提示，不承担 RL 全链路阅读职责。

- `云端归因设置`
  - 定位：云端归因操作台；
  - 口径：负责配置 provider、看场景、手动触发、看最近云端结果；
  - 不承担 RL 训练总览职责。

- `RL训练总览`
  - 定位：RL 主看板；
  - 口径：只聚合已有 RL 正式事实，不新增第二套评估逻辑。

## 3）固定事实来源（SSOT）

- 当前正式冠军
  - `runtime_data/trader_rl_incumbent_registry.json`

- 最近 per-trader 训练事实
  - `runtime_data/training_history.json`

- 最近高预算训练
  - `runtime_data/tmp/rl_high_budget_training_last.json`
  - `runtime_data/tmp/rl_high_budget_training_progress_last.json`

- 当前活动训练任务
  - `runtime_data/tmp/active_training_tasks.json`

- RL 归因
  - `runtime_data/rl_attribution_last.json`

- 正式赚钱证据
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`

- 云端训练后复盘
  - `runtime_data/review/cloud_review_scene_last/training_post_eval.json`

## 4）阅读顺序（人类 / AI 都一样）

- 第 1 看：当前正式冠军
  - 确认生产当前到底在用谁，避免“训练的是 A，生产用的是 B”。

- 第 2 看：最近训练状态
  - 确认最近有没有训练、是否正在跑、高预算训练有没有形成新结果。

- 第 3 看：正式赚钱证据
  - 重点看 `offline_eval / promotion_evidence`，因为这层最贴近“到底赚没赚钱”。

- 第 4 看：RL 归因
  - 它只回答“更像哪里出问题”，不替代正式赚钱结论。

- 第 5 看：云端训练后复盘
  - 它只作为补充解释，不替代本地正式证据。

