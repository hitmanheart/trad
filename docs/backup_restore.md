# 仅代码能力备份/恢复（code backup）

## 结论小结

- 推荐使用 tools/create_backup_v2.py --mode code 做“项目能力备份”：备份源以 Git 跟踪文件 为 SSOT。
- 默认 不包含 未跟踪的 .env（避免把敏感信息入包）；恢复时使用 .env.example 作为模板手工补齐。
- 备份不包含 缓存/下载数据/可再生数据；恢复后需按业务流程重新下载或重建（不影响“项目能力”恢复）。

## 备份（容器内执行）

~~~bash
docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py --mode code"
~~~

- 产物路径：backups/trad_code_YYYYMMDD_HHMMSS.zip
- 可选（仅建议本地私有备份）：将关键模型与 `.env` 一并打包

~~~bash
docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py --mode code --include-key-models"
~~~

- 当前正式口径：
  - `--include-key-models` 会自动包含 `.env`
  - 不再需要额外再传 `--include-dotenv`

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
