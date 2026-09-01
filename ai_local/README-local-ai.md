# 文件路径：`ai_local/README-local-ai.md`
# 文件名：`README-local-ai.md`
# 文件职责：说明 trad 本地模型助手的入口、边界和可替换配置。

## 定位

`ai_local/` 是本地模型助手的独立工作区，不属于 `ai_trading/` 的交易研究 skills，也不创建第二套交易主链。助手只做指定材料的只读整理、初筛和反例提示；输出必须由主 AI 复核，不能直接进入正式账户、订单、selector/RL registry、latest/history/manifest 或交易体系规则。

## 入口

统一入口为 `ai_local/run_local_model_assistant.py`。它会加载 [本地模型助手运行规范](本地模型助手运行规范.md)，校验任务信封，探测显式配置的 Ollama `/api/tags`，拒绝静默切换模型，并将 research-only 回执写入 `ai_local/runtime/runs/<task_id>/`。

当前默认模型为 `qwen3.8-codefix:27b`，只是当前本地配置。以后切换其他模型时使用 `TRAD_LOCAL_MODEL` 或 `--model`，切换本机/局域网 Ollama 时使用 `TRAD_OLLAMA_ENDPOINT` 或 `--endpoint`；两者都必须显式指定并重新验证。

示例：

```powershell
python -P ai_local/run_local_model_assistant.py --task path/to/task.json
```

服务未启动、模型不存在、输入越界或回执不符合 schema 时，入口返回失败并留下 receipt；不会自动改用候选模型，也不会写入正式运行目录。
