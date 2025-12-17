# 架构治理工具链（可执行版）

- 结论小结
  - `lint-imports --config pyproject.toml` 是“分层/禁止依赖”的权威判定；其它脚本是围绕它做汇总、趋势与改进计划。
  - 架构报告必须能真实反映 `lint-imports` 的 BROKEN/KEPT 结果；若报告显示“0 违规”但 `lint-imports` 为 BROKEN，优先怀疑解析/ANSI 颜色码问题。
  - 分层基本原则：`zui -> zservices -> zcore -> zinfra`，严禁 `zservices` 反向依赖 `zui`（会同时触发多条契约 BROKEN）。

## 1) 约束检测（强制闸门）

- import-linter（分层/禁止依赖）
  - 运行：
    - `docker compose exec app sh -lc "cd /app && lint-imports --config pyproject.toml"`
  - 期望：
    - `Contracts: ... kept, 0 broken.`（CI/合并闸门目标）
  - 常见修复方向：
    - 出现 `zservices -> zui`：把降级逻辑移动到 UI 层，服务层只依赖 `share/zcore/zinfra`。
    - 出现 `zcore -> zservices`：抽取接口到 `share.interfaces`，让 `zcore` 依赖接口而不是实现。

## 2) 报告生成（可读/可追溯）

- 架构健康度报告（汇总 import-linter + 复杂度 + 重复度 + 大文件）
  - 运行：
    - `docker compose exec app sh -lc "cd /app && python scripts/architecture_report.py --fail-threshold 0"`
  - 产物：
    - `reports/architecture/architecture_report_*.json`
  - 说明：
    - 报告中的 `import_linter.exit_code != 0` 必须被视为“架构违规存在”，即使解析器未提取到明细也不能当作通过。

- 复杂度/重复代码分析（定位重构目标）
  - 运行：
    - `docker compose exec app sh -lc "cd /app && python scripts/complexity_analyzer.py"`
  - 产物：
    - `reports/complexity/complexity_report_*.json`

- 技术债务分析（关键路径 + 硬编码 + 债务标记）
  - 运行：
    - `docker compose exec app sh -lc "cd /app && python scripts/technical_debt_analyzer.py"`
  - 产物：
    - `reports/technical_debt/technical_debt_report_*.json`

## 3) 自动改进计划（优先级与跟踪）

- 自动生成改进计划
  - 运行：
    - `docker compose exec app sh -lc "cd /app && python scripts/architecture_improvement.py"`
  - 产物：
    - `reports/improvement/improvement_plan_*.json`
  - 建议用法：
    - 优先处理“契约 BROKEN 的共同根因”（通常 ROI 最高），再处理 Top-1/Top-2 超大函数拆分。
