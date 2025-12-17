# RFC-0002: CI 覆盖率门槛维度调整与局部执行绕行方案

结论与目标：
- 将项目级全局覆盖率门槛（85%）调整为“契约/关键模块维度”门槛，避免局部契约修复因总体低覆盖率被阻断；在局部测试执行场景允许不启用整体覆盖率阻断。
- 保持向后兼容与可回滚；所有变更容器内执行、审计落盘并包含 trace_id。

背景问题：
- 当前全局 85% 门槛导致仅运行契约或安全子集测试时，因总体覆盖率不足而失败，阻断局部治理与验证。
- 契约治理以“分批无脚本”推进，阶段性不提升全局覆盖率；需要允许按模块维度度量质量闸门。

方案设计（Scope 与门槛）：
- 维度划分：
  1) share/contracts（SSOT 契约层）：覆盖率门槛 90%
  2) zservices/data/adapters（关键数据适配器）：覆盖率门槛 85%
  3) zcore/evaluation（评估入口与适配器）：覆盖率门槛 85%
- 局部执行绕行：当仅执行某一契约/模块用例时，禁用全局门槛，启用该模块维度门槛；其他模块不计入当次度量。

CI 实施要点：
- .github/workflows/ci.yml 拆分作业：contracts、adapters、evaluation 三个 Job；各自运行 pytest 并以模块维度计算覆盖率与阻断；保留全量 Job 作为 nightly 构建参考但不阻断 PR。
- 覆盖率采集：使用 pytest-cov 按 include 路径聚合；各 Job 仅 include 对应模块，减少非目标代码影响度量。
- 容器内标准：所有 CI 本地复跑命令以 docker compose exec app sh -lc "..." 形式记录与审计。

开发者工作流（局部验证）：
- 示例：
  docker compose exec app sh -lc "pytest -q tests/contracts/test_generic_tushare_adapter_contracts.py > /app/test-results/${trace_id}_contracts.out 2>&1; tail -n 200 /app/test-results/${trace_id}_contracts.out | grep -E '^(TOTAL|[0-9]+ passed|[0-9]+ failed|Coverage|FAIL Required test coverage)'"
- 说明：局部执行时不启用全局门槛，仅记录事实覆盖率并在模块维度校验；trace_id 落盘便于审计。

风险与兼容性：
- 风险低：仅调整度量维度与 CI 作业拆分，不改生产逻辑；对外接口与依赖不变。
- 兼容性：保留 nightly 全量门槛报告；PR 阶段以模块维度阻断，避免误阻断局部治理。

回滚路径：
- 一键回滚至原全局 85% 门槛：恢复单一 CI Job、移除模块维度 include 配置；不影响生产代码。
- 文档与审计：在 docs/fixes/fix-1.md 记录 before/after 与 trace_id；提交信息包含“四问”。

审计字段：
- stage=rebalance_signals；记录 before/after + 参数 + trace_id；产物落盘或落库均含 trace_id。

里程碑：
- M1：提交并合并 RFC；本地容器内验证两项契约用例通过并记录覆盖率事实。
- M2：CI 作业拆分上线并稳定运行；PR 阶段不再因全局覆盖率不足阻断契约修复。
- M3：评估与适配器模块契约测试完善后，考虑提升模块门槛或合流全局质量提升计划。
