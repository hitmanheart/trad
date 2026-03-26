<!--
文件路径：trad_data/README_HOST_SSOT.md
文件名：README_HOST_SSOT.md
文件职责：说明“宿主机数据目录 vs Docker 数据目录”的事实源（SSOT）规则，避免多人/多窗口混用导致回测结论不一致。
-->

# trad_data 数据源规则（SSOT）

## 结论小结

- 默认规则：宿主机目录 `./trad_data/` 是“市场数据文件”的唯一事实源（SSOT）。
- 在当前 Docker 配置下（`docker-compose.yml` 里有 `.:/app`），容器内读写 `/app/trad_data` 等价于读写宿主机 `./trad_data/`，不会出现两套“文件型市场数据”各跑各的。
- 例外：MongoDB 的数据目录是 Docker volume（不在宿主机 `./trad_data/` 里），不要把它当作“可手工同步的文件数据源”。

## 为什么要写这份说明（贴近“炒股赚钱”）

- 如果同一个回测窗口有人用宿主机数据、有人用 Docker 快照/其他路径，会出现两套互相矛盾的回测结果，导致我们在错误结论上浪费时间与算力。
- 明确 SSOT 能让证据链可复现：同一 `end_date/seed` 的结论可复核，才敢用来推动策略晋升。

## 如何自检“当前跑用的是哪份数据”（可执行验收）

- 宿主机与容器共享（默认）：
  - 容器内检查：`docker compose exec -T app sh -lc "ls -la /app/trad_data | head"`
  - 宿主机检查：直接查看 `./trad_data/` 目录是否同步出现新增文件/更新时间。
- 若未来启用“快照加速 runner”（稳妥版提效）：必须在每次长跑前生成快照，并检查快照回执与新鲜度检查（freshness check，人话：快照是否足够新），否则禁止开跑（避免静默用旧数据）。
  - 规则入口（操作手册）：`docs/howto/trad_data_snapshot_runner.md`

## 操作红线（防脑裂）

- 任何用于“正式结论/晋升证据”的长跑（shadow/A-B/周更评估/RL 训练评估），必须明确写清楚数据来源：
  - 默认：使用宿主机 `./trad_data/`（容器内路径 `/app/trad_data`）。
  - 快照 runner：使用快照卷（必须有 freshness check + run_receipt）。
- 禁止把“MongoDB volume 数据”当作可人工拷贝同步的市场数据源。

## 快照 runner 的冻结规则（稳妥版）

- 我们想做什么（目标）：在不改变宿主机 SSOT 的前提下，让长跑任务读取“冻结快照”，既提速又保证输入不在跑到一半时变化。
- 为什么要做（贴近“炒股赚钱”）：长跑如果边跑边遇到数据更新，可能出现结果漂移；漂移会让我们误判策略是否赚钱，浪费大量时间与算力。
- 做完如何判断有没有用（验收）：每次长跑都能在 run_receipt 中看到 `snapshot_receipt_id`，并且快照的 `latest_trade_date >= end_date`（否则直接失败退出）。

- 默认（不开启 runner）：
  - 适用：短任务/日常调试/需要实时反映宿主机最新数据的任务。
  - 规则：只用宿主机 `./trad_data/`（容器内 `/app/trad_data`；数据子目录为 `/app/trad_data/unified`）。
- 快照 runner（显式开启）：
  - 适用：shadow refresh / A/B / 周更重任务 / 任何预计>1小时的长跑回测。
  - 规则：
    - 开跑前必须执行一次 “host -> snapshot volume” 复制（复制 `./trad_data/unified/` 到快照卷）；
    - 复制完成必须落盘快照回执（facts-only）；
    - 开跑前必须做 freshness check（快照最新交易日必须覆盖到本次 end_date）。
