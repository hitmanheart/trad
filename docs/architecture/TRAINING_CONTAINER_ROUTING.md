<!--
文件路径：docs/architecture/TRAINING_CONTAINER_ROUTING.md
文件名：TRAINING_CONTAINER_ROUTING.md
文件职责：固化周期任务/训练任务的正式容器路由、可写性边界、验证口径与迁移方向，避免新窗口或新 AI 跑错容器。
-->

# 周期任务与训练容器路由 SSOT

## 1. 当前正式语义

- 本文件固化周期任务/训练任务的正式容器路由、可写性边界、验证口径与迁移方向。
- 正式规则：
  - 更新正式行情或派生数据的任务统一走 `scheduler`
  - 只读长跑、重 I/O 任务优先走 `scheduler_iofast`
  - `snapshotter` 只负责快照生成
  - `app / api` 只做 UI / 服务接口，不作为正式训练验收口径
- 业务收益：避免训练或对照任务吃到半旧半新的数据，导致收益、胜率、回撤证据失真。

## 2. 当前结构 -> 目标结构

- 当前结构
  - `scheduler`
    - 角色：唯一正式调度器 + 正式可写数据容器。
    - 特点：可写 `trad_data/unified`，负责数据更新、正式周期任务、当前 `LGBM` 正式训练主链。
  - `scheduler_iofast`
    - 角色：长跑 / 长测 / 重 I/O 的推荐 runner；带 `execution_lane=research_iofast` 的 scheduler task 只能通过显式 research runner 领取。该角色调用正式调度器的模块启动入口时，在任务历史恢复、队列启动及正式收件前退出。
    - 特点：`/app/trad_data/unified` 挂载为只读快照。常驻容器的 `/app` 可写，正式 `runtime_data` 中的模型登记和产物仍可写。
  - `snapshotter`
    - 角色：把正式 `unified` 数据复制到快照卷。
    - 特点：从正式调度发布镜像加载同一刷新代码，以只读方式挂载宿主 `unified`。一次性复制使用 1 核、2 GiB 内存上限及零容器交换。发布覆盖文件用同一个 YAML 镜像值设置 `scheduler` 和 `snapshotter`，共用一个已发布快照卷映射。
  - `app` / `api`
    - 角色：UI / 服务接口。
    - 特点：不是正式训练/周期任务的默认容器；当前 `app` 也不保证具备 `lightgbm` 运行依赖，不能拿来做 `LGBM` 正式 smoke。

- 目标结构
  - 所有"会写正式数据"的任务统一落在 `scheduler`。
  - 所有"只读长跑"的任务尽量落在 `scheduler_iofast`。
  - 若某条训练主链同时包含"前置写数据 + 后续纯训练"，应优先演进为"两阶段"：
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

- RL 调度、OOS 复核和并行批次从调用方所在的源码树启动统一 CLI。发布镜像使用 `/opt/trad_release` 中的脚本，配置、数据及产物仍按原运行目录解析。
  常规候选优先从冻结的完整源码用仓库 Dockerfile 构建。需要在现役镜像上增量打包时，同一次打包带上调用方和它新增的源码依赖，并在各自成品镜像中执行受影响的原调用路径。

- 判断规则
  - 会"补数据 / 刷数据 / 落正式派生文件"的任务走 `scheduler`
  - 只会"吃已经准备好的数据，慢慢训练 / 回测 / compare"的任务走 `scheduler_iofast`

## 4. 任务 -> 容器路由表

| 任务类型 | 当前正式容器 | 是否允许写正式数据 | 原因 | 正式验收信号 |
| --- | --- | --- | --- | --- |
| `daily_workflow` 日常下载/更新 | `scheduler` | 是 | 会更新行情、快照、股性等正式数据 | 任务历史完成 + 正式数据目录更新 |
| `stock_price_update` 后置 `stock_behavior` 刷新 | `scheduler` | 是 | 会写 `trad_data/unified/derived/stock_behavior/` | `runtime_data/stock_behavior_last.json` 更新到当日 |
| `stock_behavior_weekly_prepare` | `scheduler` | 是 | 周训前补最近窗口缺口，会写正式股性派生层 | task metadata 中 `missing_days=0` |
| `LGBM` 当前正式训练主链 | `scheduler` | 是（训练前置阶段） | 当前入口先做 `stock_behavior` preflight，仍需可写正式派生层；正式周训成功后还会自动更新 `stock_selector_registry` | 日志进入 `shared_dataset_build`/`model_fit_start`，产出 manifest，并生成 `auto_promotion` 快照 |
| `LGBM` 正式选股 smoke / manifest adopt 后验证 | `scheduler` | 是（会写正式选股快照） | 需要真实加载 `lightgbm` 模型并写 `runtime_data/stock_selection_by_trader.json`，当前不能用 `app` 冒充正式口径 | `stock_selector_version_id` 命中正式 version + `diagnostics.mode=lgbm_ranker` |
| `LGBM` 未来纯 fit 阶段（目标态） | `scheduler_iofast` | 否 | 当前未完全拆分；未来若前置准备已完成，可迁入只读快照 runner | 训练只读快照 + manifest 标记同一批快照/参数 |
| `RL` 正式长训练 / 手工正式训练兼容外壳 | `scheduler_iofast` | 行情快盘只读。正式批次末轮经既有晋级门可写模型登记 | 长跑读取稳定快照，输出由批次身份和实际挂载决定 | 批次清单、配对评估与既有晋级门结果 |
| 长窗 compare / 回测 / 研究请求提交 | `scheduler_iofast`（提交/执行环境） | 否 | 推荐的长跑环境；正式收件人仍是 `scheduler` | inbox receipt + 结果报告产出 |
| `snapshotter` 快照生成 | `snapshotter` | 写快照卷，不写业务正式目录 | 只负责生成只读快照 | 快照检查脚本通过 |
| UI 页面/一次性只读诊断 | `app` 或 `scheduler_iofast` | 否 | 仅用于查看，不作为正式训练验收口径 | 读到稳定报告/指针文件 |

## 5. 当前必须记住的特殊点

- 为什么现在要新增 `canonical latest` 门禁
  - `runtime_data/candidate_symbols_by_trader.json` 和 `runtime_data/stock_selection_by_trader.json` 是下游训练会直接读取的"最新正式快照"。
  - 截至 `2026-05-19`，daily / startup-gap 这两条正式选股入口的当前默认配额口径是：
    - 候选池：`stable/trend/opportunistic/explorer = 200/200/200/50`
    - 最终池：`stable/trend/opportunistic/explorer = 20/20/20/20`
  - 人话：后续 RL 周训、手工正式训练兼容外壳、人工复核都应直接消费这份统一快照，但不能再假定 4 个 trader 的候选池一定对称；当前 explorer 已是正式窄池。
  - 如果单 trader smoke 也去覆盖这两个 latest，下游会误以为"今天正式全量股票池只剩一个 trader"，直接把 `RL fine`、人工复核、后续训练输入带偏。
  - 所以从这次修复起：
    - 只有覆盖 `stable/trend/opportunistic/explorer` 四个 trader 的正式任务，才允许刷新 root latest；
    - 单 trader smoke / 定向排障任务，只允许写"带 partial 后缀的 `*_history/` 历史快照"，不允许覆盖 root latest，也不允许覆盖同日期 canonical history。
  - 验收方式
    - 跑一次单 trader smoke 后，`runtime_data/candidate_symbols_by_trader.json` 与 `runtime_data/stock_selection_by_trader.json` 不发生覆盖；
    - 相同运行仍会新增对应的 `candidate_history/`、`stock_selection_history/` partial 历史快照，且正式全量日期快照仍保留。

- `LGBM` 当前为什么不能默认跑 `scheduler_iofast`
  - 因为 `tools/train_stock_selection_lgbm_ranker_ssot_p0.py` 当前正式主链会先执行 `stock_behavior` 区间 preflight。
  - 这个 preflight 会写：
    - `trad_data/unified/derived/stock_behavior/daily/`
    - `trad_data/unified/derived/stock_behavior/manifest/`
    - `runtime_data/stock_behavior_last.json`
  - 而 `scheduler_iofast` 当前的 `trad_data/unified` 是只读快照，所以它不适合承接这条"先写后训"的完整主链。

- 为什么 `scheduler_iofast` 的行情快盘必须保持只读
  - 这样会破坏"只读快照 = 稳定输入"的核心约束。
  - 长期容易造成宿主机正式目录、快照卷、训练时视图三者混乱，影响收益证据可信度。

- `app` 不能作为正式训练 runner
  - `app` 是 UI 容器，不是项目约定的正式训练/周期任务执行口径。
  - 它可以做只读调研或页面展示，但不能替代正式训练验收结论。
  - 当前实测：`app` 容器缺少 `lightgbm`，会导致 `LGBM` 模型文件"看得见但打不开"，并静默回退到传统选股。

## 6. 当前可用命令口径

- `LGBM` 当前正式训练
  - `docker compose exec -T scheduler sh -lc "cd /app && python tools/train_stock_selection_lgbm_ranker_ssot_p0.py --as-of-date <YYYY-MM-DD>"`

- `LGBM` 正式选股 smoke / 注册表验收
  - `docker compose exec -T scheduler sh -lc "cd /app && python <正式 smoke 脚本或 one-off 验证命令>"`

- `research_iofast` 显式任务领取
  - 前提：任务必须由正式 `scheduler` 的定时入口或正式 request inbox 创建；不得向 `runtime_data/research_runner/jobs/` 直接写入 job。
  - 定时 Fair25D 第一次领取前按原窗口末日核对快盘。需要重建但快盘尚未就绪时，领取命令返回 `waiting` 和非零退出码，任务继续待领、尝试次数保留。快盘就绪后可领取同一任务。已领取任务仍由原回放读口核验完整窗口。
  - Fair25D 基线预检按任务截止日从交易日历确定窗口末日。显式指定 `as_of_date` 时取该日或之前的最后交易日。定时任务未指定日期时，领取检查以北京时间前一日作为截止日。领取成功时随租约保存该 `as_of_date`，同一个任务恢复时继续使用。判断基线新鲜度只使用截止于该窗口末日或更早的报告。
  - 统一读口选择通过身份和覆盖校验的最新报告截止日。同一截止日按运行记录的完成时点优先，实际文件修改时间不参与选择。
  - `docker compose exec -T scheduler_iofast python -P -m tools.run_research_iofast_runner --job-id <job_id>`
  - `--next` 只领取一个当前可领取 job；`--rerun-job-id <job_id>` 只创建带新 nonce 的显式重跑 job，不直接执行。
  - 任务状态只看 `runtime_data/research_runner/jobs/<job_id>.json`：`ready`（可领取）、`leased`（runner 持有）、`retry_wait`（等待退避）、`succeeded`、`failed`、`superseded`（被更新或过期的定时任务替代）。这是 runner 的持久状态，不是正式 request inbox，也不是新的正式消费者。
  - 领取后若 scheduler 装配失败，原 job 立即记为 `failed` 并解除租约，记录失败阶段与异常类型，不自动重试；未开始执行的任务不得留作运行中的 `leased`。此规则不接管已经开始执行的任务中断或超时。
  - 受时限监管的子进程被信号终止时，仍存活的父进程先收尾子进程组，再按原租约归属记 `failed`。仅达到实际时限才记录超时并适用已授权的超时续跑。
  - 同一任务语义按稳定幂等键去重；定时 fair25d 在同一调度本地日期继续复用既有 job。跨调度日的未领取 `ready/retry_wait` job 会在新任务提交或领取检查时，按 canonical 交易日历和 `max_stale_trading_days` 复核；超过期限的 job 保留审计记录并标记 `superseded`，避免旧任务无限阻塞。正在执行的 `leased` job 不被并发打断；显式 request/rerun 保留各自身份。该定时入口只入队，不自动运行长回放。可重试失败依次等待 5、15、60 分钟，最多 3 次。租约超过 6 小时会在下次领取时恢复为可重试。不要手工删 job 来“重试”；需要重新发起时先执行 `--rerun-job-id`，再用返回的新 `job_id` 执行 `--job-id`。

- `RL` / 长跑训练
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && <RL正式命令>"`
  - 完整验证正式双 seed、但仅收集证据时，复用同一入口和只读快盘，将模型登记及产物放在与正式目录物理隔离的容器目录。批次配置中的 `registry_write_enabled=false` 可能在末轮被重新计算。仅研究时使用显式 `research_only`。详见 [RL 训练治理](RL_TRAINING_GOVERNANCE.md)。
  - 隔离容器使用在用快盘执行长跑时，保留 `SCHEDULER_EXECUTION_LANE=research_iofast`，并将 `/app/runtime_data/tmp/locks` 单独绑定到快盘发布者使用的同一锁目录。这样发布者能看到贯穿双轮的读租约，模型登记和训练产物继续保存在隔离目录。

- 快照新鲜度检查
  - 刷新前、复制后和研究读口统一检查截止日股票与指数文件，两份都必须是非空普通文件。窗口覆盖和内容校验仍由原消费者负责。
  - `docker compose exec -T scheduler_iofast python -P -m tools.trad_data_unified_snapshot_check --end-date <YYYY-MM-DD>`

- 后台调度器启动
  - 恢复已有容器时，用 `docker compose ps --all --quiet <service>` 确认唯一容器 ID，再用 `docker start <container-id>` 启动原容器。`<service>` 为 `scheduler` 或 `scheduler_iofast`。
  - 首次创建或确需重建时，使用现有 `docker-compose.yml` 和已验收版本的镜像选择。临时发布配置可以通过 `-f` 叠加，只设置目标角色的 `image`，挂载和启动方式仍由主配置提供。用 `docker image inspect` 核对本地镜像 ID，再以 `--dry-run up -d --no-deps --no-build --pull never <service>` 预演，确认操作范围为目标角色。默认 `up` 会按当前配置重建容器，可能换掉在用的发布镜像。
  - 这台机器在 `runtime_data/trad_scheduler_release.compose.yml` 保存两个已验收的本地镜像摘要。容器丢失时用 `docker compose -f docker-compose.yml -f runtime_data/trad_scheduler_release.compose.yml` 加上面的参数预演，逐个角色恢复。每次发布验收后只更新该角色的摘要，回退时使用先前已验收的摘要。镜像也丢失时须先找回该发布镜像。
  - 需要把上述两个发布镜像迁到另一台机器时，用对应两个完整镜像 ID 执行 `docker image save --output trad-runners.tar <scheduler-image-id> <iofast-image-id>`。记录 TAR 的 SHA-256。目标机校验文件后用 `docker image load --input trad-runners.tar` 导入，再用 `docker image inspect` 确认备份所列两个 ID 都能解析且平台可运行，然后做 Compose 预演。按平台裁剪可能改变镜像索引 ID。容器根文件系统归档缺少 Compose 指向的镜像身份。

## 6.1 重 I/O 存储分层治理（慢盘/快盘）

- 当前正式语义
  - 把项目里"哪些路径是慢盘、哪些路径是快盘、哪些业务该写哪里"固定成 SSOT。
  - 新增重 I/O 业务时，先按本节选对落盘层。
  - 正式训练/对照的临时 cache 不再默认写到 `/app/runtime_data/tmp`；正式证据仍能稳定回写并被人直接查看。

- 当前已确认的物理事实（2026-04-16，北京时间）
  - `/app`
    - 当前是宿主机项目目录 bind mount 进容器；在 `scheduler_iofast/heavy` 里走 `9p` 共享挂载。
    - 这里最适合放源码、文档、Git 工作区、少量正式 JSON 证据；不适合新增大体量高频临时读写。
  - `/app/trad_data/unified`
    - 在 `scheduler_iofast/heavy` 中挂载为 Docker 本地快照卷（只读）。
    - 长跑训练读行情/派生数据时，已经不走 `/app` 那条慢共享盘。
  - `/tmp`
    - 当前是容器本地可写层，不走宿主机 `9p` 共享挂载。
    - 适合放临时 cache、共享备料、中间数组、临时日志。
  - Docker named volume
    - 当前 `mongo_data / redis_data / trad_data_unified_snapshot` 已属于 Docker 本地持久层。
    - 适合"体量较大、可复用、但不需要人天天直接打开"的持久资产。

- 当前分层清单（正式口径）
  - A 层：共享开发层（慢盘，`/app`）
    - 适合放：
      - 源码、文档、测试、Git 资产
      - 正式小文件证据：manifest、repair、frozen snapshot 指针、离线评估 latest/history
      - 需要被宿主机直接查看/编辑/提交的产物
    - 不适合放：
      - 高频大数组 cache
      - 长跑训练 prepared cache
      - 可重建的大体量中间文件
  - B 层：容器本地临时快层（快盘，`/tmp`）
    - 适合放：
      - 同批实验共享 cache
      - 训练 prepared cache
      - 回测/compare 中间缓存
      - 研究型临时日志
    - 当前已落地：
      - `RL_TRAINING_PREPARED_CACHE_ROOT=/tmp/rl_training_prepared`
      - `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT=/tmp/selector_quality_repair/shared_dataset_build_cache`
  - C 层：Docker 本地持久快层（快盘，named volume）
    - 适合放：
      - 统一数据快照
      - 数据库
      - 后续若出现"体量大、长期复用、但不需要宿主机直接逐个打开"的 cache/派生层
  - D 层：正式结果发布层（回写到 `/app/runtime_data`）
    - 适合放：
      - 正式 manifest / registry / latest / history
      - repair/history、frozen quality evidence、offline_eval、promotion_evidence
    - 原则：
      - 正式结果可以慢一点，但必须稳定、可审计、可被人直接打开

- 当前审计后的重点业务归位（2026-04-16，北京时间）
  - 已在快层的重 I/O
    - `trad_data_unified_snapshot`：长跑读数据快照
    - `mongo_data / redis_data`：数据库
    - `RL_TRAINING_PREPARED_CACHE_ROOT`
    - `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT`
    - `SECTOR_FEATURE_PROVIDER_CACHE_ROOT`
    - `POSITION_SIZING_MODE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
    - `MAX_POSITION_SIZE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
    - `EXIT_POLICY_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
  - 仍必须留在 `/app` 的正式写盘业务
    - `stock_behavior` 正式派生层与 manifest/pointer
    - `runtime_data/*` 下的正式报告、历史证据、latest 指针
    - `models/stock_selection_lgbm_ranker/*` 等正式模型资产
  - 后续优先继续排查/迁移的重 I/O 候选
    - `runtime_data/tmp/` 下的长跑临时日志与研究缓存
    - 除已快层化的 `position_sizing / max_position_size / exit_policy` 之外，其他长窗 compare / replay 的可重建中间缓存
    - 新增训练链若产生大数组中间文件，默认不得直接写 `/app/runtime_data/tmp`

  - 新增重 I/O 业务的强约束（防回退）
  - 新增任何 cache / prepared data / 大临时日志前，必须先回答 3 个问题：
    - 这是正式证据，还是可重建临时产物？
    - 是否需要宿主机直接频繁查看？
    - 是否会高频大体量读写？
  - 只要答案是"可重建 + 高 I/O"，默认必须：
    - 优先写 `/tmp` 或 Docker named volume
    - 提供显式 `*_CACHE_ROOT / *_TMP_ROOT / *_ARTIFACT_ROOT` 配置入口
    - 禁止把默认根路径写死到 `/app/runtime_data/tmp`
  - 只有"正式证据 / 必须直接人工查看 / Git 或文档资产"才允许默认留在 `/app`
  - 新增大 cache 时，先问"能不能重建"；能重建就别先写慢盘。

- `sector_feature_provider` 当前特别约束（2026-04-16，北京时间）
  - 正式约束：
    - `app / scheduler / scheduler_iofast / heavy / api` 都必须显式注入：
      - `SECTOR_FEATURE_PROVIDER_CACHE_ROOT=/tmp/sector_feature_provider_cache`
  - 为什么要这样做
    - `sector_feature_provider` 当前历史缓存形态是"每只股票一个小 `pkl` 文件"；若某些容器没吃到快层根路径，就会继续把大量小文件写回 `/app/cache/sector_feature_provider`，重新拖慢训练、回测、计划生成。
  - 当前业务结论
    - 旧慢盘热点更像"历史残留 + 覆盖不完整导致的回流风险"，不是快层方案本身无效。
  - 验收方式
    - 容器内打印 `SECTOR_FEATURE_PROVIDER_CACHE_ROOT` 为 `/tmp/sector_feature_provider_cache`
    - 新运行不再继续增肥 `/app/cache/sector_feature_provider/default/stock_feature_frame`

- 当前禁止事项（强约束）
  - 禁止把新的大数组 cache 默认写死到 `/app/runtime_data/tmp`
  - 禁止把"临时提速 cache 目录"当成正式 adopt 证据
  - 禁止为了图省事，把重 I/O 业务直接塞回 `README` 未点名的宿主机共享路径
  - 禁止把 `scheduler_iofast` 的只读快照盘误当成可写正式派生层
  - 禁止一上来把整个 `/tmp` 改成 `tmpfs`；只允许先对"短命、可重建、收益最高"的窄目录做试点

- 推荐实施顺序（最省心）
  - 第一优先：重 I/O 临时 cache 放 `/tmp`
  - 第二优先：体量大且长期复用的持久资产评估是否迁到 Docker volume
  - 第三优先：正式结果仍回写 `/app/runtime_data`
  - 不推荐优先做：
    - 把整个 `.:/app` 改成 Docker 私有盘
    - 仅为了这类 cache，再把宿主机 `D:` 目录 bind mount 进容器冒充快盘
  - 先搬最重的机器，不搬整间办公室。

- 当前 `tmpfs` 试点约束（2026-04-17，北京时间）
  - `docker compose exec` 中的进程共享容器级内存边界。内存盘已写入的内容计入该边界，目录的容量上限只约束该目录。衡量实际峰值时读取容器 cgroup 的 `memory.peak`，并结合 `memory.events` 判断是否触限或发生 OOM。一次性研究验证可使用同一发布镜像和只读快照，在容器启动时以相同的 `--memory` 和 `--memory-swap` 值设置内存上限并禁用容器交换空间。正式长跑的容量应根据完整运行峰值和并发任务测定。
  - 同一个 `scheduler_iofast` 容器内，所有研究任务和两处内存盘共享 10 GiB 内存上限，且无额外交换空间。研究租约只保证同一任务不会同时被两个 runner 领取，不同任务可以同时运行。完整训练和回放的容量以任务实测为准。现役 Docker 使用 cgroup v2，研究容器的 CPU 权重低于正式服务。两者争用 CPU 时正式服务优先，空闲核心仍可用。
  - 本机长任务启动前先看 Windows 提交额度余量，再看 Docker 的内存和任务峰值。物理内存可用量与 Linux `MemAvailable` 不能代替 Windows 提交额度。研究和本机全量 CI 错峰，提交余量不足以覆盖本次任务预算及正式任务波动时延后。首次测量先用单任务和明确的超时，记录 `memory.peak` 及 `memory.events`。
  - Windows 宿主反复触及提交上限时，在维护窗口优先恢复系统管理分页文件，并在稳定的正式链和代表性桌面负载下复核提交余量。研究缓存占用接近容器预算时，先用实测区分进程和缓存用量，再决定是否将高占用的可重建缓存迁到 Docker 卷。
  - 当前正式语义
    - 只把最值得提速、且失败可重建的两条缓存目录放到内存盘，验证提速收益，不把整个 `/tmp` 一锅端进内存。
    - `shared_dataset_build_cache`、`rl_training_prepared` 能在容器内显示为 `tmpfs`，同类任务耗时下降，同时没有出现内存顶满或训练异常中断。
  - 当前推荐挂点
    - `scheduler / scheduler_iofast / heavy`
  - `/tmp/selector_quality_repair/shared_dataset_build_cache`
      - 当前上限：`8G`
      - 只承载短命、可重建的共享扫描与 exact-split fact slice 加速文件；不得因同一 OOS 的多 fold 数据集叠加而单纯放大内存盘。若事实缓存经等价验证后仍超过该上限，优先迁到 Docker named volume，并保持容量不足时跳过缓存、训练继续的语义。
      - 正式 LGBM 周训由 `scheduler` 消费 request，因此该服务必须挂载同一可重建缓存根；`scheduler_iofast` 与历史兼容 `heavy` 仅复用该加速契约。
    - `/tmp/rl_training_prepared`
      - 当前上限：`2G`
  - 当前不推荐
    - 整个 `/tmp`
    - `runtime_data/tmp/run_receipts`
    - `runtime_data/tmp/rl_training_batch`
    - `cache/data`
  - 现在先给"最值得提速的高速通道"铺内存路，不给整个仓库全铺。

- 机器资源可选加速路线（2026-04-16，北京时间）
  - 当前正式语义
    - 把"96G 内存"和"多块 SSD"转成后续训练/对照的低风险加速选项，但不引入新的脑裂路径。
    - 只要能少被磁盘小文件读写拖慢，就能更快验证"这版到底有没有更会赚钱"。

  - 推荐方案（最省心）
    - 继续优先走容器本地 `/tmp` + Docker 本地可写层
    - 不额外造新盘符入口，先把"可重建的大缓存"留在容器自己的快层，让 Linux 页缓存自然利用这台机器的 96G 内存。
    - 适用：
      - shared dataset build
      - prepared cache
      - compare/offline_eval cache
      - 后续若 `sector_feature_provider` 迁快层，也优先从这条路开始

  - 备选方案（更强但更复杂）
    - Docker named volume
    - 适合"体量大、会长期复用、但不需要宿主机频繁逐个打开"的缓存；比 `/tmp` 更稳，也不会重新落回 `/app` 的 9p 慢盘。
    - 适合：
      - `sector_feature_provider` 这类会累计很多小文件、跨多次运行复用价值较高的缓存

  - 暂不推荐方案
    - 直接把宿主机 `D:` bind mount 进容器当快盘
    - 原因：
      - 当前慢点主要来自 Windows -> 容器的 `9p` 共享挂载，不是 `G:` 这块 SSD 本身不够快；
      - 即使换成 `D:`，只要还是同类宿主机共享挂载，依然大概率走慢路径，收益不稳定；
      - 容易让后续设计误以为"换个盘符就等于进了容器快盘"。

  - 可谨慎使用的小招
    - 小体量、短生命周期的临时目录，可考虑 `tmpfs`（人话：直接放内存）或更强的内存盘
    - 约束：
      - 只适合很小、很短命、失败可重建的临时文件
      - 不推荐一开始就拿来承接 10GB 级以上缓存
    - 内存盘很快，但太大太久容易挤占训练本身需要的内存，不如先吃好 `/tmp` + 页缓存这条更省心的路

  - 当前固定结论
    - 96G 内存已经能明显帮助容器页缓存减少重复磁盘读
    - 当前最值得继续推进的是：
      - `/tmp`
      - Docker volume
    - 当前不建议优先做：
      - `D:` bind mount 进容器

## 7. 测试与验证口径

- 已有保护测试
  - `tests/unit/test_scheduler_lgbm_weekly_training.py`
    - 锁住"周训前先补股性窗口，再执行 LGBM 周训"的正式语义。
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

- 新增任何周期任务或训练任务前，必须先确认 4 件事：
  - 这个任务会不会写正式数据
  - 它读取的是宿主机正式数据，还是快照卷
  - 它的结果要不要作为正式收益证据
  - 它是否已经有 README / docs 入口与测试保护

- 若答案不清楚
  - 先更新本文件或 `README`，再写代码
  - 未写入项目级 SSOT 文档的容器路由约定，视为未生效

## 9. 当前推荐结论

- 现在最省心的做法
  - `LGBM` 正式训练继续用 `scheduler`
  - `RL` 正式长跑继续用 `scheduler_iofast`
  - 周期任务的正式消费者继续固定为常驻 `scheduler`

- 后续高价值优化
  - 把 `LGBM` 的"前置写数据"与"后续纯训练"彻底拆开
  - 拆开后再把纯 fit 迁到 `scheduler_iofast`
  - 这样既不牺牲数据真相，也能把训练时间进一步压下来
  - 立项方案见：`docs/architecture/LGBM_MAINLINE_ARCHIVE.md`
