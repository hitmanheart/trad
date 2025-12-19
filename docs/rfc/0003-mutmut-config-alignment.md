# RFC-0003：统一变异测试配置（mutmut）以支持 smoke 与目标适配器

结论与目的：
- 统一 mutmut 配置到单一可信源（pyproject.toml 的 [tool.mutmut]），对齐目标路径与测试运行器；消除 CLI/配置不一致导致的执行失败；不修改生产逻辑与接口，保持向后兼容与可回滚。
- 在 PR 场景执行 smoke（非阻断），保留 nightly 全量变异测与阈值；产物落盘含 trace_id，满足审计要求。

背景与现状（事实）：
- pyproject.toml：[tool.mutmut]
  - paths_to_mutate = ["zui/components/progress_renderer.py"]
  - tests_dir = ["tests/contracts"]
- （已完成）原 setup.cfg：[mutmut]（已移除）
  - paths_to_mutate = trad_data/loader/loader_interface.py
  - runner = pytest tests/unit/test_data_source_unified.py::TestDataSourceUnified::test_interface_consistency -q
- CI（.github/workflows/ci.yml）：使用 mutmut run --paths-to-mutate . --tests-dir tests --runner "pytest -q"，容器内 mutmut 版本不支持该 CLI，导致 "No such option: --paths-to-mutate"。

问题陈述：
- CLI 与已安装版本不匹配；配置出现多源冲突（pyproject.toml 与 setup.cfg 不一致），目标路径与当前任务不对齐（期望针对 zservices/data/adapters/generic_tushare_adapter.py 进行 smoke）。
- 直接运行 smoke 显示大量 not checked，无法形成可信击杀率与变异点分布。

方案（配置统一与最小入侵）：
- 单源配置：[tool.mutmut]（pyproject.toml）作为 SSOT；弃用 setup.cfg 的 [mutmut] 段（通过 RFC 明确并后续移除）。
- 对齐目标：
  - paths_to_mutate = ["zservices/data/adapters/generic_tushare_adapter.py"]
  - tests_dir = ["tests/contracts"]（保持契约集）
  - runner = "pytest -q -o addopts='-q --tb=short --strict-markers --disable-warnings' tests/contracts/data/test_generic_tushare_adapter_contracts.py"
- CI 策略：
  - PR 场景运行 mutmut run --max-children 1（smoke，非阻断）；记录 results 与审计文件；
  - nightly 场景运行更广 paths_to_mutate（目录级）并执行阈值检查（变异击杀 ≥60%）；
  - 保持向后兼容，允许一键回滚到现有 CI 配置。

实施步骤（容器内标准）：
- 步骤 1：（已完成）更新 pyproject.toml 的 [tool.mutmut] 为目标配置；移除 setup.cfg 的 [mutmut]（随 RFC 合并执行）。
- 步骤 2：运行 smoke 并落盘审计：
  - docker compose exec app sh -lc "mutmut run --max-children 1 | tee test-results/mutmut_adapter_smoke_.out"
  - docker compose exec app sh -lc "mutmut results | tee test-results/mutmut_adapter_smoke_results_.out"
- 步骤 3：将审计与摘要追加到 docs/fixes/fix-1.md 的“变异测试快照”章节，记录 trace_id 与产物路径。

风险与回滚：
- 风险低：仅配置与 CI 调度变更，不改生产逻辑与接口；
- 回滚路径：如需回滚，可恢复 setup.cfg 的 [mutmut]（或从 pyproject.toml 回退配置）与 CI 中的原命令（含 --paths-to-mutate .），并忽略 [tool.mutmut] 的新增项；不影响现有测试套件。

验收标准：
- 容器内 mutmut run 正常完成，无 CLI 选项报错；mutmut results 可生成摘要；
- PR smoke 不阻断；nightly 全量任务保留阈值（≥60%）；
- 审计产物完整：test-results/mutmut_adapter_smoke_.out 与 test-results/mutmut_adapter_smoke_results_.out，含 trace_id；docs/fixes/fix-1.md 更新对应记录。

审计与提交（四问）：
- 契约/字段变更？无生产契约变更，仅配置统一与 CI 调度调整。
- 新增测试覆盖？无测试文件新增；执行 smoke 并记录结果与摘要。
- 回滚路径与配置？已定义（恢复 setup.cfg 与 CI 原配置）。
- 影响其他链路或审计字段？无；仅影响变异测流程；审计产物含 trace_id。

一致性与治理：
- 反脑裂：配置单源（pyproject.toml），禁止多处重复；
- 接口一致性：不引入适配层、不改调用方；
- 质量闸门：保持既有指标，分场景执行；
- 文档与任务栏：在 docs/fixes/fix-1.md 中追加链接与执行记录，禁止重置任务栏。
