# fix-legacy-1：legacy/adapter/compat/兼容/废弃 调研与治理方案（根目录版）

## 结论小结

- 结论：仓库存在大量 `legacy/adapter/compat/兼容/废弃/deprecate` 相关实现；其中一部分是迁移期必要兼容层（必须保留，但要收敛到少量统一出口），另一部分是遗留技术债（重复实现/破损导入面/契约漂移/生成物污染）。
- 当前状态：`pytest -c pytest.safe.ini` 已稳定进入执行阶段（无收集期 `ImportError/ModuleNotFoundError/IndentationError`），并持续按 `--maxfail=1` 推进真实失败点。
- 治理主轴：坚持 DESIGN.md 的“不跨层重构”原则，本轮只做 fail-fast 的兼容 shim/导出面收敛/签名契约对齐；长期用 Import Linter + 契约测试固化边界，逐步删除孤岛与重复实现。
- 高收益低风险优先项（推荐）：（1）统一导出面（`share/types/__init__.py`、`share/interfaces/__init__.py`）；（2）集中 compat shim（如 `api/endpoints.py`、`zservices/services/*` 的旧路径别名）；（3）关键 patch 入口导出（例如 `zinfra.app_config.CacheStrategyManager`、`zinfra.di.service_locator.get_container`）。
- 风险提示（必须显式管理）：兼容层分散会导致“看似能跑、实际口径不一致”的隐性债务；所有 shim 必须做到“旧名 -> 新名”的薄转发，禁止吞异常/返回 None 伪装成功。

## Step 4（Anti-Split）检索关键词与关键命中摘要

- 检索关键词（≤10）：`legacy` / `adapter` / `compat` / `compatibility` / `deprecated` / `deprecate` / `兼容` / `废弃` / `shim` / `re-export`
- 关键命中摘要（≤10）：
  - `config/unified_config_v2.py`：LegacyConfigAdapter/legacy_adapter（配置迁移兼容入口）。
  - `share/types/__init__.py`：类型统一导出面（DataFrequency/MarketType/IntegrityLevel/IntegrityStatus）。
  - `share/interfaces/__init__.py`：接口统一导出面（统一出口 + 兼容 re-export）。
  - `zinfra/app_config.py`：对外暴露 `CacheStrategyManager` 供 patch/测试使用（避免局部导入导致 patch 失效）。
  - `zinfra/di/service_locator.py`：对外暴露 `get_container` 供 patch/调用方使用（避免 ImportError）。
  - `zservices/services/data_type_specific_handler.py`：旧导入面薄转发到新实现（migration shim）。
  - `zservices/services/gap_analysis_service.py`：旧模块路径别名，保证 monkeypatch 作用到真实实现模块。
  - `strategies/strategy_evaluator_selector.py`：契约面补齐（StrategySelector 无参可用 + 分析方法），依赖缺失时 fail-fast。
  - `zinfra/persistence/unified_data_manager.py`：缓存元数据契约修复（避免 adapter 被 dict 覆盖）。
  - `trad_data/sources/tushare/tushare_loader_stock.py`：双签名兼容 wrapper（旧位置参数 vs 新关键字调用）。

## 兼容层分类结论（保留 vs 技术债）

- 迁移期必要兼容层（保留，但必须收敛到统一出口/薄转发）
  - 导出面（SSOT）：`share/types/__init__.py`、`share/interfaces/__init__.py`。
  - 配置兼容：`config/unified_config_v2.py`、`config/unified_config.py` 的 LegacyConfigAdapter。
  - DI/patch 入口：`zinfra/app_config.py:CacheStrategyManager`、`zinfra/di/service_locator.py:get_container`。
  - 旧模块路径别名：`zservices/services/gap_analysis_service.py`、`zservices/services/data_type_specific_handler.py`、`api/endpoints.py`。
  - 旧调用签名/参数兼容：例如 `trad_data/sources/tushare/tushare_loader_stock.py:load_stock_daily_impl` wrapper。

- 遗留技术债/破损导入面（应分阶段治理）
  - 重复实现：同名/同域模块在不同目录并存（如旧 `zservices.services.*` vs 新 `zservices.data.*`）。
  - 契约漂移：基类/管理器签名与子类调用不一致（典型表现为 `unexpected keyword argument`）。
  - Patch 入口缺失：测试/调用方 patch 的符号未暴露在模块级，导致 patch 无效（已在部分模块修复）。
  - 生成物污染：`htmlcov/`、`temp/htmlcov/` 等属于测试/覆盖率产物，应确保不进入 git 追踪并避免被误当作“适配器实现”。

## 分阶段治理方案（Phase 0/1/2/3）

- Phase 0（本轮：稳定闭环）
  - 目标：safe pytest 无收集期错误；执行期可持续推进；导入/导出/签名契约稳定。
  - 手段：只做最小 shim、补齐 patch 入口、对齐签名；禁止“吞异常+返回 None”静默降级。

- Phase 1（收敛兼容边界：从散落到可治理）
  - 目标：将兼容层集中到少量明确的 compat 模块，避免每个子系统各自 re-export。
  - 建议路径：优先使用 `share/interfaces/__init__.py`、`share/types/__init__.py` 作为唯一出口；其余旧路径统一变成薄转发 shim，并记录迁移窗口（例如 2 个版本周期）。

- Phase 2（清理技术债：删除孤岛与重复实现）
  - 目标：删除无引用/重复定义/错误依赖方向的实现；统一落盘格式/路径（SSOT）。
  - 纪律：每个删除项必须给出（1）引用点检索清单；（2）替代路径；（3）验证命令；（4）回滚方式。

- Phase 3（门禁固化：防止复发）
  - 目标：Import Linter + 契约测试固化分层与兼容边界；对新增 shim 做数量告警。
  - 手段：CI 强制 import 规则检查；compat 模块设“白名单窗口”，超期必须移除。

## 回滚策略（可操作）

- shim 回滚：单文件回滚即可；回滚后应通过 ImportError/TypeError fail-fast 暴露问题（禁止静默降级）。
- 导出面回滚：回滚 `share/types/__init__.py` 与 `share/interfaces/__init__.py` 的聚合导出改动即可。
- 签名对齐回滚：回滚具体 manager/adapter 的参数对齐改动即可；不建议回滚到“构造期崩溃”。

## 最小验证清单

- 逐失败点推进：`docker compose exec app sh -lc "pytest -c pytest.safe.ini --maxfail=1 --disable-warnings -o cache_dir=/tmp/pytest_cache --timeout=0"`
- 仅验证收集期：`docker compose exec app sh -lc "pytest -c pytest.safe.ini --collect-only -o cache_dir=/tmp/pytest_cache --timeout=0"`

## 附录：文件名匹配清单（节选）

- 适配器/兼容相关（按文件名包含关键字）：
  - `autogen/persistence/*_adapter.py`（持久化适配器族）。
  - `indicators/training_adapter.py`、`indicators/training_utils_adapter.py`（训练域兼容适配层）。
  - `news/ml/model_trainer_adapter.py`、`strategies/rl_strategy_adapter.py`（策略/训练适配层）。
  - `zinfra/cache_compatibility_adapter.py`（缓存兼容层）。
  - `docs/LEGACY_CODE_README.md`、`docs/rfc/RFC-delete-legacy-gap-and-unused-methods.md`（历史治理文档）。
