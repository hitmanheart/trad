<!--
文件路径：docs/architecture/TRAINING_CONTAINER_ROUTING.md
文件名：TRAINING_CONTAINER_ROUTING.md
文件职责：固化周期任务/训练任务的正式容器路由、可写性边界、验证口径与迁移方向，避免新窗口或新 AI 跑错容器。
-->

# 周期任务与训练容器路由 SSOT

## 1. 目标与结论

- 我们想做什么
  - 把“哪些任务必须跑 `scheduler`、哪些任务应该跑 `scheduler_iofast`、为什么”写成项目级 SSOT。
- 为什么要做
  - 对炒股赚钱来说，最怕的是训练或对照任务吃到半旧半新的数据，最后收益、胜率、回撤证据失真，误把不该晋级的模型当成“更会赚钱”的模型。
- 做完如何判断有没有用
  - 新窗口 / 新 AI 只看本文件 + `README.md`，就能选对容器；正式训练日志里不会再出现“拿了只读容器却要写派生层”或“拿了 UI 容器冒充正式训练容器”的混乱情况。

## 2. 当前结构 → 目标结构

- 当前结构
  - `scheduler`
    - 角色：唯一正式调度器 + 正式可写数据容器。
    - 特点：可写 `trad_data/unified`，负责数据更新、正式周期任务、当前 `LGBM` 正式训练主链。
  - `scheduler_iofast`
    - 角色：长跑 / 长测 / 重 I/O 的推荐 runner。
    - 特点：`/app/trad_data/unified` 挂载为只读快照，读稳定、I/O 更友好，但不负责正式写数据。
  - `snapshotter`
    - 角色：把正式 `unified` 数据复制到快照卷。
    - 特点：只负责快照生成，不负责业务训练语义。
  - `app` / `api`
    - 角色：UI / 服务接口。
    - 特点：不是正式训练/周期任务的默认容器；当前 `app` 也不保证具备 `lightgbm` 运行依赖，不能拿来做 `LGBM` 正式 smoke。

- 目标结构
  - 所有“会写正式数据”的任务统一落在 `scheduler`。
  - 所有“只读长跑”的任务尽量落在 `scheduler_iofast`。
  - 若某条训练主链同时包含“前置写数据 + 后续纯训练”，应优先演进为“两阶段”：
    - 第 1 阶段：`scheduler` 做数据准备 / preflight / snapshot refresh
    - 第 2 阶段：`scheduler_iofast` 做纯训练 / 大 compare / 长回测

- 迁移动线
  - 当前 `LGBM` 正式主链仍在过渡期：因为训练前会补 `stock_behavior`，所以当前正式 runner 仍必须是 `scheduler`。
  - 后续若把 `stock_behavior preflight` 等前置写动作完全前移，再考虑把 `LGBM fit` 迁到 `scheduler_iofast`。

## 3. 正式路由规则（先看这个）

- 总规则
  - 只要任务会写 `trad_data/unified` 或其正式派生层，就必须走 `scheduler`。
  - 只要任务是纯读取、长时运行、重 I/O，优先走 `scheduler_iofast`。
  - `app` / `api` 不能作为正式训练结果的验收口径。

- 人话判断法
  - 如果任务会“补数据 / 刷数据 / 落正式派生文件”，走 `scheduler`。
  - 如果任务只是“吃已经准备好的数据，慢慢训练 / 回测 / compare”，走 `scheduler_iofast`。

## 4. 任务 → 容器路由表

| 任务类型 | 当前正式容器 | 是否允许写正式数据 | 原因 | 正式验收信号 |
| --- | --- | --- | --- | --- |
| `daily_workflow` 日常下载/更新 | `scheduler` | 是 | 会更新行情、快照、股性等正式数据 | 任务历史完成 + 正式数据目录更新 |
| `stock_price_update` 后置 `stock_behavior` 刷新 | `scheduler` | 是 | 会写 `trad_data/unified/derived/stock_behavior/` | `runtime_data/stock_behavior_last.json` 更新到当日 |
| `stock_behavior_weekly_prepare` | `scheduler` | 是 | 周训前补最近窗口缺口，会写正式股性派生层 | task metadata 中 `missing_days=0` |
| `LGBM` 当前正式训练主链 | `scheduler` | 是（训练前置阶段） | 当前入口先做 `stock_behavior` preflight，仍需可写正式派生层；正式周训成功后还会自动更新 `stock_selector_registry` | 日志进入 `shared_dataset_build`/`model_fit_start`，产出 manifest，并生成 `auto_promotion` 快照 |
| `LGBM` 正式选股 smoke / manifest adopt 后验证 | `scheduler` | 是（会写正式选股快照） | 需要真实加载 `lightgbm` 模型并写 `runtime_data/stock_selection_by_trader.json`，当前不能用 `app` 冒充正式口径 | `stock_selector_version_id` 命中正式 version + `diagnostics.mode=lgbm_ranker` |
| `LGBM` 未来纯 fit 阶段（目标态） | `scheduler_iofast` | 否 | 当前未完全拆分；未来若前置准备已完成，可迁入只读快照 runner | 训练只读快照 + manifest 标记同一批快照/参数 |
| `RL` 正式长训练 / 高预算训练 | `scheduler_iofast` | 否 | 长跑、重 I/O、以稳定读取为主 | 训练 batch / handoff / summary 正常产出 |
| 长窗 compare / 回测 / 研究请求提交 | `scheduler_iofast`（提交/执行环境） | 否 | 推荐的长跑环境；正式收件人仍是 `scheduler` | inbox receipt + 结果报告产出 |
| `snapshotter` 快照生成 | `snapshotter` | 写快照卷，不写业务正式目录 | 只负责生成只读快照 | 快照检查脚本通过 |
| UI 页面/一次性只读诊断 | `app` 或 `scheduler_iofast` | 否 | 仅用于查看，不作为正式训练验收口径 | 读到稳定报告/指针文件 |

## 5. 当前必须记住的特殊点

- 为什么现在要新增 `canonical latest` 门禁
  - `runtime_data/candidate_symbols_by_trader.json` 和 `runtime_data/stock_selection_by_trader.json` 是下游训练会直接读取的“最新正式快照”。
  - 自 `2026-03-27` 起，这两份 latest 的正式默认配额口径固定为：
    - 候选池：`stable/trend/opportunistic/explorer = 200/200/200/200`
    - 最终池：`stable/trend/opportunistic/explorer = 20/20/20/20`
  - 人话：后续 RL 周训、高预算训练、人工复核都应直接消费这份统一快照，不再把 explorer 当成默认超宽特殊池。
  - 如果单 trader smoke 也去覆盖这两个 latest，下游会误以为“今天正式全量股票池只剩一个 trader”，直接把 `RL fine`、人工复核、后续训练输入带偏。
  - 所以从这次修复起：
    - 只有覆盖 `stable/trend/opportunistic/explorer` 四个 trader 的正式任务，才允许刷新 root latest；
    - 单 trader smoke / 定向排障任务，只允许写“带 partial 后缀的 `*_history/` 历史快照”，不允许覆盖 root latest，也不允许覆盖同日期 canonical history。
  - 验收方式
    - 跑一次单 trader smoke 后，`runtime_data/candidate_symbols_by_trader.json` 与 `runtime_data/stock_selection_by_trader.json` 不发生覆盖；
    - 相同运行仍会新增对应的 `candidate_history/`、`stock_selection_history/` partial 历史快照，且正式全量日期快照仍保留。

- `LGBM` 当前为什么不能默认跑 `scheduler_iofast`
  - 因为 `tools/train_stock_selection_lgbm_ranker_ssot_p0.py` 当前正式主链会先执行 `stock_behavior` 区间 preflight。
  - 这个 preflight 会写：
    - `trad_data/unified/derived/stock_behavior/daily/`
    - `trad_data/unified/derived/stock_behavior/manifest/`
    - `runtime_data/stock_behavior_last.json`
  - 而 `scheduler_iofast` 当前的 `trad_data/unified` 是只读快照，所以它不适合承接这条“先写后训”的完整主链。

- `scheduler_iofast` 为什么不能直接改成正式可写容器
  - 这样会破坏“只读快照 = 稳定输入”的核心约束。
  - 长期容易造成宿主机正式目录、快照卷、训练时视图三者混乱，影响收益证据可信度。

- `app` 为什么不能拿来当正式训练 runner
  - `app` 是 UI 容器，不是项目约定的正式训练/周期任务执行口径。
  - 它可以做只读调研或页面展示，但不能替代正式训练验收结论。
  - 当前我们已实测：`app` 容器缺少 `lightgbm`，会导致 `LGBM` 模型文件“看得见但打不开”，并静默回退到传统选股。

## 6. 当前可用命令口径

- `LGBM` 当前正式训练
  - `docker compose exec -T scheduler sh -lc "cd /app && python tools/train_stock_selection_lgbm_ranker_ssot_p0.py --as-of-date <YYYY-MM-DD>"`

- `LGBM` 正式选股 smoke / 注册表验收
  - `docker compose exec -T scheduler sh -lc "cd /app && python <正式 smoke 脚本或 one-off 验证命令>"`

- `RL` / 长跑训练
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && <RL正式命令>"`

- 快照新鲜度检查
  - `docker compose run --rm -T scheduler_iofast sh -lc "python tools/trad_data_unified_snapshot_check.py --end-date <YYYY-MM-DD>"`

- 后台调度器启动
  - `docker compose up -d scheduler`

## 7. 测试与验证口径

- 已有保护测试
  - `tests/unit/test_scheduler_lgbm_weekly_training.py`
    - 锁住“周训前先补股性窗口，再执行 LGBM 周训”的正式语义。
  - `tests/unit/test_system_overview_periodic_rows.py`
    - 锁住 UI 周期任务展示必须包含：
      - `stock_behavior_weekly_prepare`
      - `lgbm_weekly_training`
  - `tests/unit/zservices/test_scheduler_rl_training_repeat.py`
    - 锁住 `scheduler` 对 RL 周期训练 repeat 计划的执行契约。

- 运行时验收
  - `stock_behavior` 正式层是否更新到目标交易日。
  - 训练是否从 `preflight` 进入 `shared_dataset_build` / `model_fit_start`。
  - 训练/compare 产物是否包含同一批参数、版本、manifest 绑定信息。

## 8. 新任务接入纪律（防脑裂）

- 新增任何周期任务或训练任务前，必须先回答 4 个问题
  - 这个任务会不会写正式数据？
  - 它读取的是宿主机正式数据，还是快照卷？
  - 它的结果要不要作为正式收益证据？
  - 它是否已经有 README / docs 入口与测试保护？

- 若答案不清楚
  - 先更新本文件或 `README`，再写代码。
  - 未写入项目级 SSOT 文档的容器路由约定，视为未生效。

## 9. 当前推荐结论（2026-03-26）

- 现在最省心的做法
  - `LGBM` 正式训练继续用 `scheduler`
  - `RL` 正式长跑继续用 `scheduler_iofast`
  - 周期任务的正式消费者继续固定为常驻 `scheduler`

- 后续高价值优化
  - 把 `LGBM` 的“前置写数据”与“后续纯训练”彻底拆开
  - 拆开后再把纯 fit 迁到 `scheduler_iofast`
  - 这样既不牺牲数据真相，也能把训练时间进一步压下来
