# 仅代码能力备份/恢复（code backup）

## 结论小结

- 推荐直接使用 `tools/create_backup_v2.py` 做“完整能力备份”：备份源仍以 Git 跟踪文件为代码 SSOT，并默认附带关键模型与 `.env`。
- 若只想留轻量代码快照，显式使用 `--code-only`；否则以后默认都按“完整恢复能力”备份。
- 备份不包含 缓存/下载数据/可再生数据；恢复后需按业务流程重新下载或重建（不影响“项目能力”恢复）。

## 备份（容器内执行）

~~~bash
docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py"
~~~

- 产物路径：backups/trad_code_YYYYMMDD_HHMMSS.zip
- 可选轻量模式（只备份代码/配置，不带关键模型与 `.env`）

~~~bash
docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py --code-only"
~~~

- 当前正式口径：
  - 无参数默认就是完整备份
  - `--code-only` 才是不带关键模型与 `.env` 的轻量模式
  - `.env.example` 仍建议保留作人工核对模板，但默认完整备份已经会把本地 `.env` 一起带走

## 恢复（示例流程）

1) 解压备份包到新目录（任意位置均可）：

~~~bash
unzip trad_code_YYYYMMDD_HHMMSS.zip -d /path/to/trad
~~~

2) 进入项目目录并补齐 .env：

~~~bash
cp .env.example .env
# 手动编辑 .env 填充敏感信息（token / keys / db 等）
~~~

3) 启动容器（建议走 Docker 流程，保持与仓库一致）：

~~~bash
docker compose build
docker compose up -d
~~~

## 重要说明（边界）

- --mode code 只保证“代码/配置/测试/文档”等 Git 跟踪集 可恢复；不保证历史行情缓存、下载目录、训练产物等。
- 若恢复后出现“缺数据/无历史文件”，应以 fail-fast 为准：先补齐数据链路与本地 SSOT，再谈策略与评估。
