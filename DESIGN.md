0. DESIGN.md 修改授权（强制）

- 禁止 AI 在未获用户明确授权的情况下修改本文件（包括但不限于：新增/删除条款、重排段落、改写约束、调整措辞）。
- 如确需修改，AI 必须先在回复中以“可读、可验证”的方式给出：
  - 改动原因（解决什么问题/冲突/风险）；
  - 影响范围（会影响哪些模块/哪些既有约束/哪些工作流）；
  - 必要性（为何不能不改/为何不能在其他文档解决）；
  - 回滚方式（默认 `git revert HEAD`）。
- 用户明确授权后，AI 方可执行对本文件的修改。

DESIGN.md 是当前任务的最高约束，请在其范围内进行 HIGH 模式分析



1\. 系统定位（不可推翻）



本系统是一个可回测、可评估、可进化的软件系统。

系统允许使用 ML/RL 进行概率性预测作为决策输入，但最终目标不是追求单次预测准确，而是通过反馈、约束与持续进化获得长期有效性。



2\. AI 的职责边界



AI 负责：需求澄清、设计推理、冲突识别、任务拆解。

AI 不负责：自行补目标、引入新概念、结构性扩张。



3\. 架构总约束（省 token 核心）



系统必须分层；任何任务只作用于一层。

禁止一次任务跨层重构或新增多模块。



4\. 不确定性处理规则



信息不足时，只列待确认项；禁止假设。

冲突只指出，不自行修正。

重大方案在输出前，必须完成“第一性原理决策校验”：列清事实约束、剔除仅基于惯例的理由、识别底层矛盾，并检查若只从事实与约束出发是否仍会得到同样方案；任一项不清晰，必须暂停并标注。



5\. 进化与学习边界



进化必须基于历史结果；禁止凭“合理性”调整。

进化是渐进的，不是结构突变。



6\. 输出规则（强约束）



不写完整代码文件



不给背景科普



结论优先于解释



总输出 ≤ 300 行



7\. 设计变更纪律



任何新模块/规则，先更新项目契约/SSOT 文档（README 或 docs/），再写代码。

未写入项目契约/SSOT 文档的内容视为禁止。

Exception (migration shim modules)

- Allowed only to restore legacy import surfaces (e.g., old test patch paths) that block the minimal verification loop.
- Content must be thin: re-export, aliases, simple delegation; no new business rules, no silent exception swallowing.
- Must not violate Import Linter layering contracts; record each shim in the active fix document with a removal window and verification command.



8\. 决策优先级



DESIGN.md ＞ 用户当前指令 ＞ AI 默认判断。

发现冲突，必须暂停并标注。
执行规程参考：`Agents.md`（工作流/反脑裂/容器命令等细则）。



9\. 当前阶段默认目标



优先跑通最小可验证闭环，而非最优解。



10\. 使用声明（隐含 system prompt）



本文件用于固化高成本推理前提，

减少重复思考，不降低分析深度

11. 项目文档边界（强约束）

- 本文件（DESIGN.md）仅用于固化通用工作规范/执行纪律，不应包含任何项目特定信息。
  - 示例：具体模块路径、具体 SSOT 文件路径、阶段规划、已删除 shim 清单、具体阈值/默认值等。
- 项目级高成本约束/契约/SSOT 索引必须写入 README 或 docs/ 下的项目文档，并在 README 中提供入口。
- 若发现 DESIGN.md 混入项目特定内容：优先迁移到 README/docs 并从 DESIGN.md 移除（以保持跨项目通用性）。
