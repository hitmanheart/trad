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
  - 快照必须有 `end_date` 同日的股票和指数行情文件，`ths_index / ths_member` 全量维表版本须与宿主机 SSOT 一致。
- 适用范围
  - 适合：对照回测 / 周更回测 等预计 > 1 小时的任务。
  - 不建议：日常短调试（用默认宿主机共享即可）。

## 2) 当前 Docker 路由

- `scheduler_iofast` 是长任务的常驻 runner。Python 业务模块从镜像内的 `/opt/trad_release` 加载。
- `/app` 用于读取项目配置、运行产物和保存研究结果。正式账户目录与 `trad_data_unified_snapshot` 行情卷在此服务内均为只读挂载。
- `heavy` 为 `deprecated/retained`，仅在 `tools` profile 下保留旧命令兼容。它从 `/app` 加载源码，只读挂载正式账本和现役研究任务队列。进程和内存盘共用 10 GiB 内存，容器无额外交换空间。验证旧结果时要复核原源码和快照代次。新研究任务的领取和重跑统一使用 `scheduler_iofast`。

## 3) 研究批次开始时：按需生成快照

- 日常下载、选股、交易计划、UI 和短时诊断直接读取宿主机 `trad_data/unified`，不需要等待或刷新快照。
- 新的长回测、RL replay 或严格 PIT 研究批次先核对已有代次和任务输入，确实需要换代时再显式刷新。
- 同一研究批次中的重复运行必须复用同一 `generation_id`；数据后来新增交易日，不应悄悄改变正在复核的批次。
- scheduler 的周期计划补洞和交易日历更新只做快照对账。完整日更和股性刷新成功、采集任务历史写入完成状态后，后台钩子尝试同步快照，并记录派发和同步结果。采集已超时时，迟到的股性刷新结果不能启动快盘同步。计划补缺和独立定向补拉只恢复宿主数据，研究卷的覆盖仍以 generation marker 为准。
- 定时 fair25d 和快盘检查共用已发布代次的校验规则。代次必须有有效 ID，截止日必须是真实交易窗口所需日期或更晚的有效日期。宿主补齐但快盘仍落后时，任务会在重建选股和账户快照前退出。先查日更的同步回执，再在 `scheduler_iofast` 内按目标日检查代次。
- 日更交接先核采集终态和同步结果，再从 `scheduler_iofast` 按目标日运行第 4 节的检查命令。历史如有 `trad_data_snapshot_sync.generation_id`，直接核对卷标记。复用已有代次时，以同步结果和目标日读回为准。
- 复用或发布代次前核对宿主已有的目标日采集文件、最新板块 CSV 的内容，以及两个板块版本索引中已有的发布记录。已有记录随原刷新流程复制，普通元数据统计更新时间不影响代次。研究任务仍须核对实际读取的板块版本、摘要和业务截止时间。历史记录缺失时，对应版本的严格时点证据为 `unavailable`。
- 日更发生实际复制时，核对 `runtime_data/tmp/run_receipts/` 中的 `receipt.stage=finish`、`payload.status=ready_after_refresh`、目标日期和 `payload.refresh_reason=post_stock_price_update`。`receipt.receipt_id` 应等于快盘 `.trad_snapshot_generation.json` 中的 `generation_id`。回执顶层的 `status=success` 只表示记下了这次运行，过期快照也可能有这个值。
- 若任务历史仅保留后台派发，仍可用同一日期、同一代次的复制完成回执和快盘读回确认复制，同时记录任务历史缺少完成项。若复制回执缺失但目标日检查通过，可确认研究卷覆盖就绪，复制来源仍待核实。按读回结果决定是否还需要刷新。
- 若后台同步返回 `snapshot_in_use`，原代次保留，正式选股和计划导出继续。读租约释放后，当前进程的周期对账仍只报告状态。若同一工作日 17:30 后重启，调度器可凭同一工作流的采集成功回执、正式计划导出回执和仍有效的宿主输入，仅重新派发快盘同步。实际研究需要更新时，先核对目标日和输入，再等下一次完整日更发布，或在读租约释放后按下方命令显式刷新。刷新后核对代次并复跑同一任务的输入检查。

- 当前正式语义：把宿主机 `./trad_data/unified/` 全量复制到快照卷，只复制数据目录 unified，不复制代码。
- 固定验收：复制后做 spot-check，并写快照回执。

- 操作要点（冻结）
  - 研究批次开始时仍可显式复制并冻结输入；日更后的自动刷新是已有调度钩子的受控运维动作，不改变 SSOT，也不允许在研究运行中暗自换代。
  - 复制期间不要跑下载/周更写数据的任务（避免边写边拷贝）。
  - 复制完成后写回执到 `runtime_data/tmp/run_receipts/`（facts-only）。

- 确认需要按指定日期补发时，先用同一组 Compose 文件运行 `config`，核对 `snapshotter.image`、`scheduler.image` 和两者的快照卷，再用 `snapshotter` 执行同一入口的 `--help`。只有两者使用同一个已验收镜像和快照卷，且帮助列出 `--end-date` 时，才运行下方命令。扁平卷的强制刷新会清空并重建卷，活动读租约会阻止刷新。
  - `docker compose -f docker-compose.yml -f runtime_data/trad_scheduler_release.compose.yml --profile tools run --rm -T --no-deps --pull never snapshotter python -P -m tools.trad_data_unified_snapshot_refresh --end-date <YYYY-MM-DD> --force`
  - 当 `snapshotter` 仍指向默认标签，或现役镜像不支持 `--end-date` 时，按指定日期手工补发为 `unavailable`。保留已发布代次，等下一次完整日更发布并按目标日检查。单独使用 `--force` 无法在覆盖前保护指定目标日。
- 复制前复核宿主是否有截止日同日股票和指数文件，以及交易日历是否覆盖该日。宿主未就绪时返回 `host_not_ready`，保留原快照和代次。普通检查仍可复用含目标日文件的已发布代次。开始覆写快照卷时先撤销原代次标记。若清理或复制失败，研究任务须等待新代次通过目标日读回。绑定旧代次的批次按原输入身份规则停止续跑。
- 自定义 `--source` 和 `--dest` 时，两者须指向独立目录。相同目录以及互相包含的目录会在清理前被拒绝，返回 `overlapping_snapshot_paths`。
- 从已有数据副本刷新时，复制会排除源目录的 `.trad_snapshot_generation.json`，目标代次标记由本次刷新确认就绪后生成。

### 原子发布候选（隔离卷）

- 快照候选卷在 `.trad_snapshot/` 下使用 `a`、`b` 两个固定目录和相对链接 `current`。卷根的数据入口和代次标记均通过这个链接读取。初始化在离线新卷完成，校验旧日可读后才交给研究端。现役扁平卷沿用上面的发布方式。
- 日更和手工刷新共用原生产者。准备锁只串行化候选复制，已有读租约可以继续读取当前代。复制和原校验通过后，发布短暂持有原刷新锁。只在没有活动读租约时切换 `current`。准备中断、校验失败或发布时有读租约，当前代持续可读。下次准备清理并重建同一个未发布目录，最多保留两份数据。
- 候选卷根链接名必须覆盖当前源目录的顶层项与代次标记。源目录增加或移除顶层项时，发布报布局不匹配并保留当前代，在停用候选卷后重新初始化链接。复制期间遵循原手册的源数据写入限制，复制后沿用目标日行情、交易日历与板块维表校验。
- 正式迁移、全量验收和回退仍按受控变更执行。发布覆盖文件在 `scheduler.image` 定义镜像锚点，`snapshotter.image` 引用该值，另以同一个 `trad_data_unified_snapshot` 卷名切换四个角色。回退恢复两个写端的旧镜像和原扁平卷。原卷至少保留至自然日更完成一次新代发布、研究端按目标日读回、回退覆盖文件复验通过，并确认没有旧卷消费者后再评估回收。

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
  - `end_date` 必须存在于股票和指数日文件的日期交集，交易日历和已发布的 ready generation marker 也须覆盖该日。
  - 刷新回执用于定位运行结果。实际窗口和需要的数据族仍由各研究任务校验。
  - 对声明为同源或可比较的 selector replay，必须绑定本次研究批次的 snapshot generation，并校验实际任务输入的窗口覆盖和核心数据族/schema readiness；全局日期 ready 不能替代 generation 身份。
- selector replay receipt 边界
  - T1 receipt 使用 generation marker 表示同一份完整冻结视图，并补充交易日历、日行情、复权、行为特征等核心 readiness 检查；它不是 selector 全部实读文件的 exhaustive manifest。
  - `scheduler_iofast` 只读挂载冻结卷。研究任务持有读租约，覆盖配置冻结、replay、运行后复核和 staging 发布，期间快照刷新会被拒绝。
  - MarketEnv、structure intent 与 score-return blend 校准位于项目 `runtime_data`，由 selector/replay request 按真实 resolver 单独绑定内容身份。
  - 只有重新研究 selector 排序原因时，才按 active feature-set 生成 T2 actual-read manifest；不要把它升级成每日研究的全局万能 profile。
  - `runtime_data/tmp/run_receipts/` 只用于运行可观测性；可比较资格以嵌入 research request 的确定性 identity/fingerprint 为准。
- 不通过就退出（fail-fast）
  - 人话：宁可不跑，也不要用旧数据跑出`看似正确但其实错`的报告。

- 推荐命令（冻结；长跑开跑前执行）
  - `docker compose exec -T scheduler_iofast python -P -m tools.trad_data_unified_snapshot_check --end-date <YYYY-MM-DD>`

## 5) 用快照 runner 开跑（长跑任务入口）

- 当前正式语义：用 `scheduler_iofast` service 跑对照回测 / 周更回测，让读盘快、输入不漂移。
- 固定验收：研究 request 记录 snapshot generation/核心 readiness digest，运行前后 identity 一致，任务产物与默认口径一致。run receipt 只作运维可观测性，不作为可比较资格或必须镜像某个不存在字段的契约。

- 正式数据下载和更新走 `scheduler`，由它写入宿主行情目录。

- 当前口径（`2026-03-17`）：旧 `AutoGen shadow refresh / A-B simulation` 已退出推荐工作流，本页不再提供对应长跑示例，避免旧研究链误回主线。

## 7) 常见误区（一定要避免）

- 误区：研究运行中数据一更新就可以暗中刷新快照
  - 纠正：不可以。日更完成后的受控钩子可以为下一批次准备新快照；正在运行的研究批次仍绑定原 `generation_id`，不得中途换代。
- 误区：快照卷可以当 SSOT
  - 纠正：不行；SSOT 仍是宿主机 `./trad_data/`，快照只是输入副本。
