# 文件路径：docs/architecture/PROFIT_PATH_DIAGNOSTICS_ARCHIVE.md
# 文件名：PROFIT_PATH_DIAGNOSTICS_ARCHIVE.md
# 文件职责：归档“赚钱链条诊断（profit_path_diagnostics）”主线的收口结论、当前正式入口、关键边界与冻结项，避免后续围绕诊断层再次脑裂。

创建日期：2026-04-15
状态：🟩 已收口归档（根目录 `fix-tisheng.md` 已瘦身并并入本文；当前 `profit_path_diagnostics` 正式主线已完成，后续默认只保留完成态边界与追溯说明）

---

## 0）结论小结

- 我们想做什么（目标）
  - 在不改变当前正式主链 `selector -> trader RL serving -> team fusion -> sizing -> order builder -> offline_eval / promotion_evidence` 的前提下，保留一层统一的“赚钱链条诊断”能力，用来回答：
    - `team` 是否真的比最强单 trader 更赚钱；
    - 4 个 trader 是否真的有风格差异；
    - `team / sizing / execution` 哪一层在吃利润；
    - seat 是否挤占了 trader 的赚钱空间。

- 为什么要做（贴近炒股赚钱）
  - 如果项目只有正式收益结果，却没有一套固定诊断口径回答“谁赚钱、谁吃利润、下一步该改哪里”，后续就容易继续盲目训练、盲目加特征、盲目调融合，浪费算力与研发时间。

- 做完如何判断有没有用（验收）
  - 当前必须能稳定产出 `profit_path_diagnostics` 只读资产；
  - 资产必须已接入 `evaluation_asset_manifest / context_hub / README / tools/readme-tools / Web 只读页`；
  - 不得重建第二套评估中心，不得重算第二套正式收益结论。

---

## 1）当前完成态（后续默认只看这几条）

- 当前正式结论
  - `profit_path_diagnostics` 主线已完成并接入正式索引、工具入口与 Web 只读页。
  - 当前默认场景：
    - `official_offline_eval_latest`
    - `production_aligned_replay`
    - `team_gate_long_window_compare`
  - 当前输出重点：
    - `team_value_add`
    - `trader_style_authenticity`
    - `buy_path_dilution`
    - `seat_capacity_pressure`
    - `behavior_quality_watch`（只读观察）

- 当前正式入口
  - 诊断工具：`tools/diagnostics/build_profit_path_diagnostics.py`
  - 服务实现：`zservices/preflight/profit_path_diagnostics_service.py`
  - latest：
    - `runtime_data/profit_path_diagnostics_last.json`
  - 场景 latest：
    - `runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json`
    - `runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json`
    - `runtime_data/profit_path_diagnostics_scene_last/team_gate_long_window_compare.json`
  - history：
    - `runtime_data/profit_path_diagnostics_history/*.json`

- 当前仍需牢记的人话
  - 这层能力是“统一读已有正式事实，帮助判断下一步该补哪里”，不是再造一套回测器、训练器或评估中心。

---

## 2）必须保留的边界（后续实现不能回退）

- 边界 1：只读复用正式 SSOT
  - 只允许复用现有正式资产：
    - `offline_eval`
    - `promotion_evidence`
    - `production_aligned_replay`
    - `team_gate_long_window_compare`
    - `trader_signals_snapshot`
    - `evaluation_asset_manifest`
    - `context_hub`
  - 不允许复制原始大 JSON 正文，不允许另造第二套正式事实链。

- 边界 2：不重算第二套正式收益
  - `profit_path_diagnostics` 只做赚钱链条诊断；
  - 不得重算第二套 `offline_eval / promotion_evidence` 正式结论。

- 边界 3：研究对照器必须显式标注研究属性
  - `best_single_trader`
  - `equal_weight_committee`
  - 这两类属于研究对照比较器，不得伪装成“现成正式 latest”。

- 边界 4：缺输入必须显式报缺
  - 若没有真实执行事实，只允许把 `execution_gap` 标成 `missing_execution_fact`；
  - 不允许凭空造“实际成交目标”。

- 边界 5：UI 只读，不重算
  - 页面只读展示当前诊断资产；
  - 不允许在 UI 里再计算第二套指标，不允许把 UI 变成新的研究脚本调度中心。

---

## 3）对后续了解项目最有用的信息

- 当前现状优先看哪里
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
  - `tools/diagnostics/build_profit_path_diagnostics.py`

- 当前最有价值的理解顺序
  - 先看正式赚钱证据：
    - `offline_eval`
    - `promotion_evidence`
  - 再看统一归因：
    - `profit_path_diagnostics`
  - 最后再决定：
    - 是 selector 问题
    - 是 trader/RL 问题
    - 是 team 融合问题
    - 还是 sizing / execution / seat 问题

---

## 4）冻结项（不是当前建议继续做的小尾巴）

- 已冻结研究方向
  - `固定候选池评测（fixed_candidate_pool_eval）`

- 为什么冻结
  - 它比当前最小闭环更重；
  - 更容易把统一诊断层拖成大型研究工程；
  - 当前收益/风险比不如继续复用现有正式诊断主线。

- 后续若要重开
  - 只能走 `research-only` 路线；
  - 不直接进入正式验收主轴；
  - 必须先基于新的正式证据重新立项。

---

## 5）当前收口结论

- `profit_path_diagnostics` 当前仍有项目信息价值，但其长施工过程价值已经下降；
- 后续默认不再回根目录找 `fix-tisheng.md`；
- 若未来还要扩“赚钱诊断”能力，应优先更新正式 SSOT 与本文，而不是重新开根目录长文。
