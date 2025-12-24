# fix-over-1（本轮全面调研 + 清理/修复记录）

- 结论小结
  - 当前工作区的“同名模块文件 vs 同名包目录”脑裂冲突扫描结果为 0（import 入口稳定）。
  - DataUpdateScheduler 的关键导入链路已可用：`from zservices.jobs.data_update_scheduler import DataUpdateScheduler` 在容器内通过。
  - 已生成新的 code 模式备份：`backups/trad_code_20251217_190926.zip`（46.96 MB，8170 files）。
  - `lint-imports` 当前仍有 2 条契约破约（分层 + 训练域边界），暂判断为历史遗留/非本轮引入；已记录为最高风险待后续单独任务处理。
  - `fix-over-1.md` 按你的决策不纳入 Git 跟踪（当前被 `.gitignore:406:/*.md` 忽略）。

- 基本信息
  - 仓库：`G:\gp\trad`（容器内挂载为 `/app`）
  - 运行方式：统一 `docker compose exec app sh -lc "<cmd>"`
  - 沙箱：read-only（写入/备份/变更需提升权限）

- 现状快照（容器内）
  - `git status -sb`：当前存在一组已暂存改动（含新增 2 个文件），无未跟踪文件。

- 备份
  - 已执行：`python tools/create_backup_v2.py --mode code --auto`
  - 产物
    - `backups/trad_code_20251217_190926.zip`
    - 大小：46.96 MB
    - 文件数：8170
  - 备注
    - 接力提示词里提到的 `backups/trad_code_20251217_172502.zip` 在当前工作区与容器内均未发现（可能是不同工作区/被清理/命名不同）。本轮已用新备份产物替代并可复核。

- 脑裂（同名文件/包）核验
  - 全仓扫描规则：同目录存在 `X.py` 且存在 `X/__init__.py` 视为脑裂风险。
  - 结果：`CONFLICTS=0`
  - 针对性核验
    - `import zservices.utils.decorators as d; print(d.__file__)` 指向 `/app/zservices/utils/decorators.py`。
    - `from zinfra.external.implementations.config.json_config_manager import JsonConfigManager` 可用。

- DataUpdateScheduler 关键导入验证
  - 命令：`python -B -c "from zservices.jobs.data_update_scheduler import DataUpdateScheduler; print(
