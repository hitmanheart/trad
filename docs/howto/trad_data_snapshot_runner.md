<!--
文件路径：docs/howto/trad_data_snapshot_runner.md
文件名：trad_data_snapshot_runner.md
文件职责：给`非程序背景用户`的操作手册：如何用宿主机 trad_data 生成 Docker 快照卷，并用快照 runner 跑长任务（对照回测/周更回测），避免数据漂移并提升 I/O 性能。
-->

# trad_data 快照 runner（稳妥版 I/O 提效）

- 当前正式语义：宿主机 `./trad_data/` 是唯一数据源（SSOT），长跑可读取 Docker volume 的冻结快照来提速，并避免跑到一半数据更新导致结果漂移。
- 业务收益：长跑输入越稳定，越容易判断策略到底赚不赚钱，减少白跑和误判。
- 固定验收：使用快照的研究批次必须有快照回执（snapshot receipt）和任务输入就绪检查通过；同一批次重复运行复用同一代快照，指标口径保持不变。

## 1) 概念与规则（先看这个，避免脑裂）

- SSOT（Single Source of Truth，人话：唯一正确数据源）
  - 宿主机 `./trad_data/` 永远是`市场数据文件`的 SSOT。
  - 快照卷不是 SSOT，只是`长跑输入快照`。
- freshness check（人话：快照是否够新）
  - 若快照里的 `latest_trade_date < 本次 end_date`，或 `ths_index / ths_member` 全量维表版本与宿主机 SSOT 不同，禁止开跑（否则就是用旧数据算新结论）。
- 适用范围
  - 适合：对照回测 / 周更回测 等预计 > 1 小时的任务。
  - 不建议：日常短调试（用默认宿主机共享即可）。

## 2) 需要的 Docker 约定（一次性工程改造）

- 目标：新增一个专用 service（推荐名：`scheduler_iofast`），让它读取快照卷作为 `/app/trad_data/unified`（只覆盖数据，不覆盖代码）。
- 约束：`scheduler_iofast` 只负责跑长任务，不作为常驻服务；避免影响现有 `app/scheduler/api` 的默认行为。
- 典型挂载（示意，最终以实际 compose 为准）
  - `.:/app`（代码仍来自宿主机，便于调试与复用工具）
  - `trad_data_unified_snapshot:/app/trad_data/unified:ro`（只读快照卷，只覆盖数据目录 unified；避免隐藏 Python 包代码）

## 3) 研究批次开始时：按需生成快照

- 日常下载、选股、交易计划、UI 和短时诊断直接读取宿主机 `trad_data/unified`，不需要等待或刷新快照。
- 只有准备新的长回测、RL replay 或严格 PIT 研究批次时，才在数据健康检查和必要派生数据完成后生成一次快照。
- 同一研究批次中的重复运行必须复用同一 `generation_id`；数据后来新增交易日，不应悄悄改变正在复核的批次。
- scheduler 启动和交易日历更新仍只做状态检查；行情日更成功后，现有后台同步钩子会在没有研究读者占用快照时自动刷新到已完成交易日。刷新失败只保留 `stale_no_refresh`/失败事实，不阻断已经完成的正式日更；研究入口仍必须重新检查 generation 和窗口覆盖，不能把自动刷新当作比较资格。
- 这样不新增独立刷新任务，也不要求人工 CLI 才能让定时 fair25d 运行；快照仍不是 SSOT，研究批次仍必须绑定自己的 generation。

- 当前正式语义：把宿主机 `./trad_data/unified/` 全量复制到快照卷，只复制数据目录 unified，不复制代码。
- 固定验收：复制后做 spot-check，并写快照回执。

- 操作要点（冻结）
  - 研究批次开始时仍可显式复制并冻结输入；日更后的自动刷新是已有调度钩子的受控运维动作，不改变 SSOT，也不允许在研究运行中暗自换代。
  - 复制期间不要跑下载/周更写数据的任务（避免边写边拷贝）。
  - 复制完成后写回执到 `runtime_data/tmp/run_receipts/`（facts-only）。

- 推荐命令（冻结；新研究批次开始时执行一次）
  - 生成快照（会清空并重建快照卷；不影响宿主机 SSOT）：
    - `docker compose run --rm -T snapshotter sh -lc "python tools/trad_data_unified_snapshot_refresh.py --force"`

## 3.1) 统一状态（推荐先看）

- 快照状态文件
  - `runtime_data/tmp/trad_data_snapshot_status_last.json`
  - 多个容器或进程可同时刷新该只读状态；写入使用同目录唯一临时文件后原子替换，禁止复用固定 `.tmp` 名称。该文件仍是 last-writer 状态，不作为锁或正式数据版本指针。

- 至少回答 4 件事
  - 本次研究所需的 SSOT 数据是否已完成健康检查
  - 快照卷覆盖到哪一天、对应哪个 `generation_id`
  - 本次任务实际需要的行情、复权、行为特征、板块和其他事实是否齐全
  - 若不齐全，是应补数据后重新生成，还是应终止本批次

## 4) 开跑前：新鲜度检查（必做）

- 检查项（冻结）
  - 快照回执和 generation marker 必须存在
  - 回执里的 `latest_trade_date >= end_date`
  - 对声明为同源或可比较的 selector replay，必须绑定本次研究批次的 snapshot generation，并校验实际任务输入的窗口覆盖和核心数据族/schema readiness；全局日期 ready 不能替代 generation 身份。
- selector replay receipt 边界
  - T1 receipt 使用 generation marker 表示同一份完整冻结视图，并补充交易日历、日行情、复权、行为特征等核心 readiness 检查；它不是 selector 全部实读文件的 exhaustive manifest。
  - `scheduler_iofast`/兼容 `heavy` 只读挂载冻结卷，reader lease 覆盖配置冻结、replay、运行后复核和 staging 发布，因此完整刷新或 generation 变化会在发布前被拒绝。
  - MarketEnv、structure intent 与 score-return blend 校准位于项目 `runtime_data`，由 selector/replay request 按真实 resolver 单独绑定内容身份。
  - 只有重新研究 selector 排序原因时，才按 active feature-set 生成 T2 actual-read manifest；不要把它升级成每日研究的全局万能 profile。
  - `runtime_data/tmp/run_receipts/` 只用于运行可观测性；可比较资格以嵌入 research request 的确定性 identity/fingerprint 为准。
- 不通过就退出（fail-fast）
  - 人话：宁可不跑，也不要用旧数据跑出`看似正确但其实错`的报告。

- 推荐命令（冻结；长跑开跑前执行）
  - `docker compose run --rm -T scheduler_iofast sh -lc "python tools/trad_data_unified_snapshot_check.py --end-date <YYYY-MM-DD>"`
  - 说明：历史上也可用 `heavy`（等价 runner）；但为了减少新窗口/新人误用 `scheduler` 跑长回测，项目约定后续统一使用 `scheduler_iofast` 这个名字，不再新建或保留常驻 `trad-heavy-1`。

## 5) 用快照 runner 开跑（长跑任务入口）

- 当前正式语义：用 `scheduler_iofast` service 跑对照回测 / 周更回测，让读盘快、输入不漂移。
- 固定验收：研究 request 记录 snapshot generation/核心 readiness digest，运行前后 identity 一致，任务产物与默认口径一致。run receipt 只作运维可观测性，不作为可比较资格或必须镜像某个不存在字段的契约。

- 说明：
  - `scheduler_iofast` 与历史 `heavy` 配置等价（都把 `/app/trad_data/unified` 绑定到 ext4 只读快照卷）；当前命令和人工操作统一使用 `scheduler_iofast`。
  - `scheduler` 服务本身跑的是 data_update_scheduler，包含数据下载/更新任务，可能需要写入 unified，不建议把它改成只读快照挂载。

- 当前口径（`2026-03-17`）：旧 `AutoGen shadow refresh / A-B simulation` 已退出推荐工作流，本页不再提供对应长跑示例，避免旧研究链误回主线。

## 7) 常见误区（一定要避免）

- 误区：研究运行中数据一更新就可以暗中刷新快照
  - 纠正：不可以。日更完成后的受控钩子可以为下一批次准备新快照；正在运行的研究批次仍绑定原 `generation_id`，不得中途换代。
- 误区：快照卷可以当 SSOT
  - 纠正：不行；SSOT 仍是宿主机 `./trad_data/`，快照只是输入副本。
