<!--
文件路径：models/test/README.md
文件名：README.md
文件职责：说明 models/test 测试模型目录的边界，避免后续开发者把测试/研究产物误当正式模型入口。
-->

# models/test 目录说明

- 本目录只用于测试/研究产物，不是正式模型入口。
- 正式模型读取入口必须看：
  - selector：`runtime_data/stock_selector_registry__global.json`
  - RL incumbent：`runtime_data/trader_rl_incumbent_registry.json`
  - serving/model snapshot：`serving_model_snapshots`、`runtime_data/model_snapshots`
- `models/test/models` 与 `models/test/metadata` 不应长期保留批量 zip/json 测试产物。
- 若测试需要长期保留证据，优先写入 `runtime_data/test/...`，并标注 `research_only` 或 `test_artifact`。
- 若确认对象无正式消费者、无 current registry / snapshot / 当前文档引用、无活动进程读取、且不承担回滚或复盘职责，可以按小批安全删除；是否备份由对象价值决定。
- `stable_exit_protection_semantics_v1*` 当前属于研究证据目录，不能套用普通测试残留清理结论。

人话：这里不是系统真正拿来炒股赚钱的模型目录。后续要看“系统现在用哪版模型”，请看 registry / snapshot / manifest。
