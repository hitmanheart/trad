# 类型治理分批计划（Stage 1 → Stage 2）

目标
- 在不改变运行行为的前提下，降低 Any 扩散、修复 union-attr/索引赋值与注解缺失问题；CI 质量闸门稳定为绿。

策略与分批原则
- 阶段一：每批 3 文件，连续 3 批无问题后推进阶段二；禁止脚本全量修复。
- 阶段二：每批 8 文件；每批均需通过 ruff + mypy --strict + pytest 覆盖率。
- 若新问题数 > 原始问题数 → 立即停止并回退。
- 修复遵循：先全局分析再修改；保证向后兼容；不得孤岛修复；不得为迎合测试随意修改生产逻辑。

Stage 1 执行清单（批次 #1）
- 文件集：
  1) strategies/ai_traders/unified_training_engine.py（已完成 union-attr/索引赋值与注解缺失修复；mypy 严格模式通过）
  2) strategies/ai_traders/unified_training_evaluator.py（基线：mypy 严格模式报错 26 处；计划修复参数类型、返回类型、泛型补注、移除无效 ignore）
  3) share/contracts/training_contracts.py（或等效契约文件；补 TypeAlias、Pydantic BaseModel 字段类型、枚举严格化）
- 检查命令（容器内）：
  - docker compose exec app sh -lc "ruff check --select E,F,B,I,UP strategies/ai_traders/unified_training_engine.py"
  - docker compose exec app sh -lc "mypy --strict strategies/ai_traders/unified_training_engine.py"
  - docker compose exec app sh -lc "mypy --strict strategies/ai_traders/unified_training_evaluator.py"
  - docker compose exec app sh -lc "mypy --strict share/contracts/training_contracts.py"
  - docker compose exec app sh -lc "pytest -q --cov=. --cov-branch"

修复原则与方法论
- union-attr：统一字符串归一化、枚举化，避免联合类型在访问属性时不安全；必要时通过窄化函数显式判定。
- 索引赋值：对嵌套 dict/list 先判空与类型断言，必要时使用 setdefault 创建层级后再赋值，避免 Unsupported target for indexed assignment。
- 注解缺失：所有 **kwargs 统一标注 Any；所有内部方法显式返回类型注解；TypeAlias 标注别名。
- 错误提示字符串统一为英文；避免混用中文导致测试不一致。

风险与回滚
- 风险：严格注解可能暴露隐藏问题；泛型补注可能引入不兼容。
- 回滚：逐文件回滚；仅类型与风格变更，不更改运行行为；必要时回到 Anti-Split 调研。

验收标准
- 3 文件均通过 ruff/mypy/pytest；覆盖率 ≥85%、分支 ≥70%、变异 ≥60%。
- 统一训练引擎与评估器的契约与类型一致，调用方与实现方同步。

审计与追踪
- trace_id: TYPE_GOV_STAGE1_20251108_BATCH1
- 提交说明“四问”：
  ① 契约/字段变更？② 新增测试覆盖？③ 回滚路径与配置？④ 影响其他链路或审计字段？

后续批次（Stage 1 #2/#3）
- 以评估链路与训练链路相关文件优先；每批 3 文件，完成后复核并出具批次报告。

进入 Stage 2 标准
- 连续 3 批均为绿且无新增问题；再扩到每批 8 文件的治理与收敛。
