# fix-legacy-1：legacy/adapter/compat/兼容/废弃 调研与治理方案（根目录版）

## 结论小结

- 结论：仓库存在大量 `legacy/adapter/compat/兼容/废弃/deprecate` 相关实现；其中一部分是“迁移期必要兼容层”（应保留但收敛到统一出口），另一部分是“技术债/破损导入面/契约漂移”（应分阶段清理或收敛）。
- 本轮策略：不跨层重构、优先最小可验证闭环；先稳定“导入面/导出面/签名契约”，再做 Phase 化治理与清理。
- 已达成：`pytest -c pytest.safe.ini` 已稳定进入执行阶段（无收集期 ImportError/ModuleNotFoundError/IndentationError），并持续按 `--maxfail=1` 推进修复。
- 高收益低风险优先级（推荐）：`share.types`/`share.interfaces` 统一导出面 + 关键 manager 初始化签名对齐 + 迁移期 shim（只做“旧名->新名”，不吞异常）。
- 风险提示：兼容层分散会造成“看似能跑、实际不一致”的隐性债务；必须用 Import Linter + 契约测试把边界固化，避免继续扩散。

## Step 4（Anti-Split）检索关键词与关键命中摘要

- 检索关键词（≤10）：`legacy` / `adapter` / `compat` / `compatibility` / `deprecated` / `deprecate` / `兼容` / `废弃` / `shim` / `re-export`
- 关键命中摘要（≤10）：
  - `config/unified_config_v2.py`：配置迁移兼容（LegacyConfigAdapter/legacy_adapter）。
  - `share/types/__init__.py`：类型聚合导出（DataFrequency/MarketType/IntegrityLevel/IntegrityStatus）。
  - `share/interfaces/__init__.py`：接口聚合导出（统一出口 + 兼容 re-export）。
  - `zinfra/persistence/unified_data_manager.py`：缓存元数据兼容（避免覆盖 adapter 类型）。
  - `zservices/visualization/visualization_manager.py`：管理器签名对齐（不向 `UnifiedManager` 透传 `config_manager`）。
  - `zinfra/base/audit.py`：审计日志 `log(...)` 兼容调用方关键字参数（stage/trace_id/data）。
  - `api/endpoints.py`：旧 patch 路径兼容（`api.endpoints.get_db_adapter` -> 间接依赖注入）。
  - `trad_data/loader/data_loader.py`：基类契约缺口（抽象方法/构造参数）导致“可实例化失败”的遗留点。
  - `zinfra/web_performance/*`：契约漂移（refresh/cache/optimizer 初始化链路缺口）导致 UI 组件构造期失败。

## 兼容层分类结论（保留 vs 技术债）

- 迁移期必要兼容层（保留，但必须收敛到统一出口）
  - `config/unified_config_v2.py`：旧配置接口兼容入口（推荐唯一入口）。
  - `share/interfaces/__init__.py`、`share/types/__init__.py`：稳定导出面（推荐唯一入口）。
  - `zinfra/base/audit.py`：审计日志调用签名兼容（必须 fail-fast，不吞关键异常）。
  - `api/endpoints.py`：API 旧 patch/import 路径兼容（仅测试/迁移期使用，需标注窗口）。

- 遗留技术债/破损导入面（应治理）
  - “签名漂移”：子类向 `UnifiedManager` 透传未知参数（如 `config_manager`）导致运行期 TypeError（已在若干处修复，但需系统性治理）。
  - “抽象类可实例化失败”：实现类缺抽象方法/接口方法（如 refresh/cache/optimizer 组件链路）导致构造期崩溃（已做最小补齐，但需补完整契约与测试）。
  - “落盘路径/格式不一致”：保存为 parquet，但读取路径默认指向 csv（需要统一 SSOT：格式/路径/扩展名）。

## Phase 0-3 治理方案（长期统一、干净）

- Phase 0（本轮/立即收益：稳定导出面与契约）
  - 目标：safe pytest 不在收集期崩溃，关键链路能进入执行期逐个失败点推进。
  - 手段：补齐聚合导出面、签名对齐、抽象方法补齐（仅最小实现）、兼容 shim（不吞异常）。

- Phase 1（收敛兼容边界：从“散落”变为“可治理”）
  - 目标：建立“单一兼容出口”，杜绝到处 re-export/别名。
  - 手段：将历史导入路径集中到少量 compat 模块（推荐：`share/compat/` 或 `zinfra/compat/`），逐步替换调用方。

- Phase 2（清理技术债：重复定义/错误依赖/破损导入面）
  - 目标：清理无引用/重复实现/同名不同义接口；修正落盘格式/路径口径（SSOT）。
  - 手段：每个删除项必须列“引用点清单 + 替代路径 + 回滚方案 + 验证方式”，遵守 Import Linter 合约。

- Phase 3（门禁固化：防止复发）
  - 目标：用 Import Linter + 契约测试固化分层、依赖方向、兼容窗口。
  - 手段：CI 中强制 `lint-imports`；对 compat alias 增加计数/告警与移除版本号。

## 回滚策略（可操作）

- 兼容 shim 回滚：回滚对应单文件即可；回滚后旧调用方应 fail-fast 暴露 ImportError/TypeError（禁止静默降级）。
- 导出面回滚：回滚 `share/types/__init__.py` 与 `share/interfaces/__init__.py` 的聚合导出改动即可。
- WebPerformance 链路回滚：回滚 `zinfra/web_performance/*` 的“初始化缺口补齐”，不会影响业务层，但会恢复到“构造期失败”的显式问题。

## 最小验证清单

- 单测推进（每次只修 1 个失败点）：`docker compose exec app sh -lc "pytest -c pytest.safe.ini --maxfail=1 --disable-warnings -o cache_dir=/tmp/pytest_cache"`
- 关键契约回归（示例）：`docker compose exec app sh -lc "pytest -c pytest.safe.ini tests/contracts/test_subpage_component_dependency_injection.py -q -o cache_dir=/tmp/pytest_cache"`

