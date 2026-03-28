# fix-new-1.md — trad 项目下一阶段改进方案

> 生成时间：2026-03-28
> 基于：jinhua/ 目录 7 份建议文档 + 项目真实代码全面调研
> 约束：DESIGN.md > 用户指令 > Agents.md > 本方案

---

## 一、业务目标（一句话）

从"ML/RL 模型训练中心"转型为"每日产出可执行次日作战方案、可复盘归因、可经验积累的 AI 策略生成系统"。

核心衡量标准：系统每天收盘后能自动回答 4 个问题——
1. 今天市场属于什么阶段
2. 历史上与今天最像的环境里，明天哪类打法最有效
3. 明天最值得看的 1–3 只票是谁，为什么
4. 每只票的计划边界是什么（买点/加仓/失效/止错）

---

## 二、关键信息（现状防脑裂）

### 2.1 建议文档的错误假设（已核实，必须避免重复建设）

| 建议文档假设 | 实际情况 |
|---|---|
| promotion_evidence_service 不存在 | 已存在，85KB，含 fitness 评分、多路 gate、recommendation、history 归档 |
| 没有 review 服务 | `weekly_governance_review_service.py` 已存在（preflight/），含周评审产物生成 |
| market_env 是缺失能力 | `MarketEnvJudgeService` 完整存在（zservices/market_env/，8 个 .py），KMeans 聚类（5 状态）+ Transformer，12 维入模特征（index_core_v2 profile），auto_rollback + accuracy_monitor |
| paper lane 没有自动进化 | `paper_auto_evolution_service.py` + `paper_risk_management_promotion_service.py` 均已存在，含 ACK 门禁 |
| LGBM 只支持单一特征集 | 已支持 v2/v3/v4/v5，v5 含 market_env_row，有 sector 特征、样本时间衰减 |
| RL 是生产主力需要降级 | RL 已在生产链路中：每周 PPO 训练 → incumbent 晋升 → `learning_fields_shadow` 透传 `trader_intended_target_position` 到计划生成。不需要"降级"，需要继续强化 |

### 2.2 已有业务主链路（调度器 9 步 DAG）

```
Step 1: STOCK_PRICE（数据采集，本地 OHLCV 落盘）
    ↓
Step 2: MARKET_ENV_TRAINING（日级 MarketEnv facts 刷新，KMeans 12 维特征 → 5 状态判断）
    ↓
Step 3: STOCK_POOL_UPDATE（股票池更新）
    ↓
Step 4: FUNDAMENTAL_ANALYSIS（基本面分析）
    ↓
Step 5/6: STOCK_SELECTION ⟂ OPPONENT_ANALYSIS（并行：LGBM+MoE 选股 / 对手分析）
    ↓
Step 7: TRADER_PLAN_EXPORT（计划生成主链路）
    ├─ per-trader: stock_selection_snapshot → _predict_trader_decision（规则信号）
    ├─ RL learning_fields_shadow → trader_intended_target_position（RL 仓位意图叠加）
    ├─ _summarize_training_evidence（RL 训练证据门禁）
    ├─ TeamDecisionCoordinator.build_team_signals（多 trader 融合，rank by max_weighted×consensus×sum_weighted）
    ├─ MarketEnv → trader adaptation 矩阵 → arbitration weights
    ├─ apply_trading_policy / position_sizing / exit_policy / inverse_vol_governance
    └─ _build_executable_orders → 落盘 trading_plan_{trader}.json
    ↓
Step 8: D1D2_EVIDENCE_CHECK（证据链护栏）
    ↓
Step 9: SIGNAL_GENERATION（信号导出）

[周度] RL 训练（PPO, 4 trader_type）→ challenger vs incumbent → 晋升 → serving_model_snapshots
[周度] LGBM 训练（4 trader_type）→ 模型采纳 → MoE 消费
[周度] 离线评估 → 晋升证据 → 门禁对照 → 周治理评审 → paper lane ACK
```

### 2.3 已有核心资产（不动、不重构）

- **RL 训练 + 推理链路**：每周日 PPO 训练（4 trader_type，stage1=50000步 broad 泛化 + stage2=20000步 fine 适配，formal_repeat_runs=2），observation=469 维（seat_portfolio_v1, d1_observation_v4），action=连续 target_position_ratio×8 席位。训练后生成 `learning_fields_shadow.json`（per-symbol 的 trader_intended_target_position/urgency/action_name），challenger vs incumbent 对比（weighted_score_v1: profitability×0.35 + risk_adjusted×0.3 + drawdown×0.2 + win_rate×0.1 + turnover_cost×0.05），晋升写入 `trader_rl_incumbent_registry.json`，双目录 snapshot 同步（runtime_data + serving_model_snapshots，保留最近 2 代）
- **LGBM Ranker 选股链**：4 trader_type × 多版本 pkl，周度自动训练，MoE 主链路消费
- **交易计划生成**：`trading_plan_generation_service.py`（80KB，9 子模块：generate/market_env/effective_limits/auto_exclusions/volatility_evidence/inverse_vol_governance/team_signals/team_diagnostics/order_builder），canonical 入口，TeamDecisionCoordinator 负责多 trader 信号融合（rank by max_weighted × consensus × sum_weighted）
- **离线评估**：`trading_plan_offline_evaluation_service.py`（105KB），paper trading + walk-forward + policy tuning 调参扫描，输出 `trading_plan_offline_eval_last.json` / `paper_trading_last.json` / `trading_policy_tuning_last.json`
- **晋升证据**：`promotion_evidence_service.py`（85KB），facts-only 建议，含 fitness 评分 + profitability/execution_sanity/held_add 三路 gate + recommendation
- **门禁对照**：`trade_gate_offline_compare_service.py`（42KB），baseline/block/cap 三路对照
- **周度治理**：`weekly_governance_review_service.py`，walk-forward 报告 + MarketEnv 权重校准 + policy tuning 摘要，入口 `tools/diagnostics/weekly_governance_review.py`（注意：CLAUDE.md 中提到的 `tools/architecture/governance_runner.py` 实际不存在）
- **Paper lane**：`paper_auto_evolution_service.py` + `paper_risk_management_promotion_service.py`，ACK 门禁（`manual_review_ack.json`），paper_active/ 目录隔离
- **MarketEnv**：KMeans 聚类（5 状态：HIGH_VOLATILITY/LOW_VOLATILITY/TREND_UP/TREND_DOWN/NEUTRAL）+ Transformer（d_model=64, nhead=8），12 维入模特征（rsi/macd/bollinger_position/volatility×3/volume×2/volatility_ratio×3/price_volume_correlation），日级事实 CSV 落盘，已集成到计划生成链路（trader adaptation 矩阵影响权重）
- **MoE 门控网络**：PyTorch 实现，softmax/top-k/sparse/adaptive 四种策略
- **调度器**：9 步 DAG 日工作流（数据采集→MarketEnv→股票池→基本面→选股→对手分析→计划生成→证据检查→信号导出），34 文件 mixin 体系，覆盖训练/评估/对照/治理全链路
- **回测引擎**：T+1 Open，Long-only，强防 lookahead
- **SSOT 纪律**：runtime_data/ + reports/trader_plans/ 完整落盘

### 2.3 真正缺失的能力（本方案要补的）

| 缺失能力 | 业务价值 | 建议文档是否提到 |
|---|---|---|
| 历史相似环境检索 | 让计划从"今天模型说谁分高"升级为"历史上类似环境明天该怎么做" | 是（所有文档一致推荐） |
| 每日策略简报 | 把复杂系统产物压缩成人类每天会读会用的摘要 | 是 |
| 复盘事实打包 | 把分散的 plan/eval/evidence 聚合成统一复盘案卷 | 是 |
| LLM 云端归因 | 用大模型做多因素归因和经验提炼（本地事实 + 云端推理） | 是 |
| 经验写回 | 把归因结论沉淀为下次计划生成可引用的结构化经验 | 是 |

### 2.4 我的独立判断（与建议文档的分歧）

1. **LLM 在计划生成中的角色应渐进引入**：建议文档多次提到"LLM 驱动的交易决策系统"。CLAUDE.md 已修订为分层触网策略（黄线层允许计划生成中的 LLM 增强，但输出必须落盘为 SSOT 后才能被下游消费）。当前阶段建议：
   - P3 先做复盘归因（绿线层，输出仅供参考）
   - 验证 LLM 归因质量稳定后，再考虑黄线层集成（如简报自然语言增强、条件化计划解释）
   - LLM 输出必须落盘为 JSON，下游只读落盘文件，保证可回放性

2. **RL 是项目核心资产之一，不应降级**：建议文档反复说要把 RL 从主角降为组件。但实际 RL 已深度集成到生产链路——每周 PPO 训练、incumbent 晋升（challenger vs incumbent 对比评分）、`learning_fields_shadow` 透传 `trader_intended_target_position` 到计划生成的 rebalance 环节。RL 提供的是"目标仓位意图"，与 LGBM 提供的"候选排序"互补。应继续强化而非降级。

3. **"历史相似环境检索"是最高 ROI 改进**：这一点我完全同意建议文档。但实现方式不应新建独立服务，而应作为 MarketEnvJudgeService 的扩展能力，复用已有的市场状态向量和 KMeans 聚类结果。

4. **"多角色交易委员会"已经存在**：建议文档提到要建"事实型/风格型/仲裁型/学习型"四类角色，但项目已有 4 个 trader（stable/trend/opportunistic/explorer）+ MoE 门控 + team arbitration。不需要重建，只需在简报层做更好的呈现。

5. **云端归因应严格受控**：同意建议文档的"本地事实 + 云端归因"架构，但必须增加：
   - 云端返回必须是固定 JSON schema，不接受自由文本
   - 云端建议只写入 `runtime_data/review/`，不允许直接影响任何生产配置
   - 必须有 fallback：云端不可用时系统正常运行，只是缺少归因报告

### 2.5 云端 AI 集成架构（P1b/P3/P4 共享基础设施）

#### 2.5.1 现有 LLM 基础设施诊断

项目已有两套 LLM 客户端，均不可直接复用：

| 现有模块 | 问题 |
|---|---|
| `zservices/utils/ai_assistant.py`（GPTAssistant） | 使用已废弃的旧 OpenAI SDK（`openai.ChatCompletion.create`）；retry 逻辑有 bug（第一次异常即 `return None`，循环永远不会重试）；`conversation_history` 被维护但从未传入 API 调用；只支持 OpenAI 一家；Singleton 全局可变状态 |
| `aicommit/lightweight_gpt_client.py`（LightweightGPTClient） | 使用现代 `openai.OpenAI(api_key=...)` SDK，实现更干净。但它是 aicommit 工具的专用客户端（生成 commit message），不在项目主链路中，不支持 Anthropic |

**结论**：需要新建统一 LLM 客户端服务。现有两套不修改不删除（避免破坏现有引用），未来可标记为 deprecated。

#### 2.5.2 统一 LLM 客户端设计

**新增文件清单**：

| 文件 | 层级 | 职责 |
|---|---|---|
| `share/interfaces/i_llm_client.py` | share | `ILLMClient` 接口 + `LLMRequest`/`LLMResponse` 数据结构 |
| `zinfra/llm/anthropic_client.py` | zinfra | Anthropic Claude 客户端（`anthropic.Anthropic` SDK） |
| `zinfra/llm/openai_client.py` | zinfra | OpenAI ChatGPT 客户端（`openai.OpenAI` 现代 SDK，参考 `lightweight_gpt_client.py`） |
| `zinfra/llm/fallback_client.py` | zinfra | 双模型 fallback 包装器（primary 失败自动切 secondary） |
| `zinfra/llm/prompt_loader.py` | zinfra | Prompt 模板加载器（从 `config/prompts/*.txt` 读取，支持 `{placeholder}` 变量替换） |

**放在 `zinfra` 层的理由**：LLM 客户端是基础设施能力（网络调用、重试、配置），不含业务逻辑。上层 `zservices` 的 P1b/P3/P4 通过 DI 注入使用，符合 `zservices → zinfra` 依赖方向。

**接口签名**：
```python
# share/interfaces/i_llm_client.py
@dataclass
class LLMRequest:
    system_prompt: str
    user_prompt: str
    max_tokens: int = 2000
    temperature: float = 0.3      # 归因/简报场景偏低温
    response_format: str = "json"  # "json" | "text"

@dataclass
class LLMResponse:
    content: str
    model_used: str
    tokens_used: int
    latency_ms: float
    success: bool
    error: str | None = None

class ILLMClient(ABC):
    @abstractmethod
    def chat(self, request: LLMRequest) -> LLMResponse: ...
    @abstractmethod
    def is_available(self) -> bool: ...
```

**API Key 管理**：
- `ANTHROPIC_API_KEY` — 环境变量，Claude 主模型
- `OPENAI_API_KEY` — 环境变量，ChatGPT 备用模型
- `.env` 文件需新增 `ANTHROPIC_API_KEY=your_anthropic_api_key_here`
- **禁止将 API key 写入任何配置文件**

**Fallback 策略**：
- 默认 primary = Anthropic Claude，secondary = OpenAI ChatGPT
- primary 调用失败（超时/异常/HTTP 错误）→ 自动尝试 secondary
- 两者都失败 → 返回 `LLMResponse(success=False, error=...)`，调用方自行 graceful degrade
- 两者都无 API key → `is_available()` 返回 False，调用方跳过 LLM 增强

**Prompt 模板管理**：
- 新建目录 `config/prompts/`（当前不存在）
- 每个场景一个 `.txt` 文件：
  - `config/prompts/daily_brief_nl_prompt.txt`（P1b 简报）
  - `config/prompts/review_reasoning_prompt.txt`（P3 归因）
  - `config/prompts/experience_curation_prompt.txt`（P4 经验筛选）
- 运行时由 `LLMPromptLoader` 加载，支持 `{as_of_date}`、`{brief_json}`、`{case_pack_json}` 等变量替换

**响应校验（Guard 模块）**：
- 新增 `zservices/review/cloud_review_result_guard.py`（来自 gaijin-4 建议）
- 校验项：JSON 格式合法、`primary_cause` 在枚举内、`attribution_breakdown` 权重和 = 1.0、`confidence` ∈ [0,1]、无越权字段（如 `auto_apply`）
- 不合法时标记 `invalid_cloud_review_result`，不写 memory，保留原始文本供排查
- **A/B/C 三级质量评级**（gaijin-4 设计）：
  - A 级（展示可用）：JSON 合法 + 字段齐全
  - B 级（可写 case memory）：A 级 + 主因明确 + 证据引用完整 + 置信度 >= 0.6
  - C 级（可进入 pattern memory 候选）：B 级 + lesson 可复用 + 非单次偶然 + 与历史 pattern 不冲突

**分层触网策略对齐**：
- 🔴 红线层（回测/评估/门禁/promotion）：绝对不调用 `ILLMClient`
- 🟡 黄线层（计划生成 LLM 增强）：当前阶段不启用，预留接口。未来启用时输出必须落盘为 SSOT
- 🟢 绿线层（P1b 简报 NL / P3 归因 / P4 经验筛选）：允许调用，输出仅供参考，不反向影响红线层

**DI 注册**：
- 在 `bootstrap_app_services.py` 中新增 `register_llm_client(container)` 函数
- 注册 `ILLMClient` → `FallbackLLMClient` 工厂，Singleton scope
- 无 API key 时注册 `NullLLMClient`（`is_available()` 返回 False，所有调用方自动跳过 LLM 增强）

#### 2.5.3 工作项

| # | 工作项 | 层级 | 状态 |
|---|---|---|---|
| LLM-1 | 定义 `ILLMClient` 接口 + `LLMRequest`/`LLMResponse`（`share/interfaces/i_llm_client.py`） | share | ⬜ 待开始 |
| LLM-2 | 实现 `AnthropicLLMClient`（`zinfra/llm/anthropic_client.py`） | zinfra | ⬜ 待开始 |
| LLM-3 | 实现 `OpenAILLMClient`（`zinfra/llm/openai_client.py`），参考 `lightweight_gpt_client.py` 现代 SDK | zinfra | ⬜ 待开始 |
| LLM-4 | 实现 `FallbackLLMClient` + `NullLLMClient`（`zinfra/llm/fallback_client.py`） | zinfra | ⬜ 待开始 |
| LLM-5 | 实现 `LLMPromptLoader`（`zinfra/llm/prompt_loader.py`） | zinfra | ⬜ 待开始 |
| LLM-6 | DI 注册 `register_llm_client()` 到 `bootstrap_app_services.py` | 组合根 | ⬜ 待开始 |
| LLM-7 | `.env` / `.env.example` 新增 `ANTHROPIC_API_KEY` 占位 | 配置 | ⬜ 待开始 |
| LLM-8 | 编写单元测试（mock 双 provider、fallback、无 key、校验） | 测试 | ⬜ 待开始 |
| LLM-9 | 更新 PROJECT_CONTRACTS.md（注册 LLM 客户端契约） | 文档 | ⬜ 待开始 |

---

## 三、工作阶段总览

| 阶段 | 名称 | 核心交付 | 预估复杂度 | 是否需要云端 |
|---|---|---|---|---|
| LLM 基础设施 | 统一 LLM 客户端（§2.5） | `ILLMClient` 双模型 fallback + prompt loader + guard | 中 | 是（基础设施） |
| P0 | 历史相似环境检索 | 每日输出"与今天最像的历史环境 + 次日各风格表现统计" | 中 | 否 |
| P1a | 每日策略简报（本地层） | 把计划/诊断/环境压缩成结构化简报 JSON | 低 | 否 |
| P1b | 每日策略简报（LLM 层） | 把 P1a JSON 转为 30 秒可读的自然语言简报 | 低 | 是（绿线） |
| P2 | 复盘事实打包 | 聚合 plan/eval/evidence 为统一复盘案卷 | 低 | 否 |
| P3 | LLM 云端归因（推荐启用） | 把复盘案卷发给云端，获取结构化归因 + Guard 校验 + A/B/C 评级 | 中 | 是（绿线） |
| P4 | 经验写回（含 LLM 筛选 + 策略质量追踪） | 把归因结论沉淀为结构化经验库 + LLM 辅助 pattern memory 升级 + 策略质量趋势统计 | 中 | 是（绿线，可 fallback） |
| UI | 新增两个页面 + 导航流转 | 每日简报页 + 复盘归因页 + 页面间导航链接 + LLM 状态指示器 | 低 | 否 |
| 持续 | 废弃代码清理 | 清理已确认无用的旧模块，保持项目整洁 | 低 | 否 |

---

## 四、P0：历史相似环境检索

### 4.1 目标
- 每日收盘后，把当天市场压成"状态向量"，检索历史最相似的 20–50 个交易日
- 输出这些历史样本里，次日各风格（stable/trend/opportunistic/explorer）的表现统计
- 结果进入计划生成的 diagnostics 输入，不替代现有逻辑

### 4.2 设计决策
- **复用 MarketEnvJudgeService 的特征体系**：使用 `model_feature_contract.py` 中定义的 12 维入模特征（rsi/macd/bollinger_position/historical_volatility/parkinson_volatility/realized_volatility/volume_ratio/volume_trend/volatility_ratio/volatility_trend/volatility_percentile/price_volume_correlation）
- **关键前置条件（P0-0 实现指南）**：
  - **现状**：`_predict_market_env_daily_fact_row()`（daily_facts_runtime.py:108）内部已经调用 `extract_market_features()` 计算了完整 12 维特征向量，但计算结果仅用于模型预测后被丢弃，未写入 CSV
  - **改动方式**：在该函数返回的 dict 中追加 12 个 key（`feat_rsi`, `feat_macd`, ...），值直接从已有的 `MarketStateFeatures` 对象取。**不需要新增任何计算逻辑，只是把已有中间变量存下来**
  - **数据源文件**：`trad_data/unified/raw/index/daily/000300.SH_daily.csv`（812 行，2022-11-16 至 2026-03-23），列：`symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount`。12 维特征只需其中 close/high/low/volume 四列
  - **最小前置窗口**：26 行（由 macd_slow=26 决定），实际训练用 80 行滚动窗口
  - **首次重建耗时**：分钟级（~730 个交易日 × 纯 numpy 运算，无网络 IO）。触发方式：删除 `runtime_data/market_env_daily_facts_last.json` pointer 文件后调用 `ensure_active_market_env_daily_facts_ready()`，或传入新 `model_version_id` 调用 `refresh_market_env_daily_facts_for_model()`
  - **日常增量**：秒级。现有 `incremental_append` 模式已实现——检测到 CSV 最后日期 < 目标日期时，只补算缺失天数
- **相似度计算**：使用训练时的 RobustScaler（存在 pkl 产物中）对特征做 transform，然后计算欧氏距离。12 维低维向量，numpy 矩阵运算即可，不需要 FAISS
- **Scaler 加载方式（P0-1 实现指南）**：训练产物 `models/registry/models/{version_id}.pkl` 是一个 pickle dict，scaler 在 `state["scaler"]` key 下。加载代码：
  ```python
  import pickle
  with open("models/registry/models/<version_id>.pkl", "rb") as f:
      state = pickle.load(f)
  scaler = state["scaler"]  # RobustScaler 实例，直接 .transform(X) 可用
  ```
  相关代码参考：`zcore/market_env/ml_models.py` 的 `save_model()`（line 625）和 `load_model()`（line 661）
- **新增文件**：`zservices/market_env/regime_similarity_service.py`（挂在已有 market_env 目录下，不新建目录）
- **接口签名**：
  ```python
  class RegimeSimilarityService:
      def retrieve_similar_regimes(
          self, as_of_date: str, top_k: int = 30
      ) -> RegimeSimilarityResult
  ```
- **输出结构**：
  ```json
  {
    "as_of_date": "2026-03-28",
    "feature_profile": "index_core_v2",
    "scaler_source": "models/registry/models/{version_id}.pkl",
    "similar_dates": [
      {
        "date": "2025-06-15",
        "similarity_score": 0.92,
        "market_environment": "TREND_UP",
        "next_day_market_environment": "NEUTRAL",
        "next_day_index_return": 0.003
      }
    ],
    "style_recommendation": {
      "best_style": "stable",
      "worst_style": "trend",
      "confidence": 0.73,
      "sample_size": 30,
      "evidence_source": "offline_eval_history"
    }
  }
  ```
- **次日各风格表现数据源（现状与降级策略）**：
  - `runtime_data/trading_plan_offline_eval_history/`：~90 个 JSON 文件（2025-12-26 至 2026-03-20），每个含 4 trader_type × 3 horizon（5/20/60 天）的 total_return/sharpe/drawdown 等指标。**但这是周度窗口级评估，不是逐日收益**
  - `reports/trader_plans/`：278 个日期目录（2025-01-27 至 2026-03-27），每天有 per-trader 计划文件（含 signals/orders/diagnostics）。**未来可从这里回放构建逐日 per-trader 收益时序，但 P0 不做**
  - `runtime_data/evolution_monitor_history.json`：4 trader_type × 16 代的 fitness/return/sharpe，也是周度粒度
  - **P0 降级方案**：第一版 `style_recommendation` 仅基于 `next_day_index_return`（从 000300.SH OHLCV 直接计算），回答"类似环境明天大盘涨还是跌"。per-trader 风格表现统计留给后续迭代
- **数据源**：`trad_data/unified/` 本地落盘行情 + `runtime_data/market_env_daily_facts/` 日级事实 CSV（红线层，禁止触网）
- **DI 注册**：在 `zservices` 层内通过 `ZServicesRegistration` 注册（不通过 `bootstrap_app_services.py` 跨层组合根）

### 4.3 集成点
- `trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py` 增加 regime_similarity 诊断输入
- 调度器增加 mixin：`scheduler_training_mixin_regime_similarity.py`
- **DAG 位置（关键）**：调度器是真正的 DAG 依赖系统（`depends_on` + `dependent_tasks`，支持 fan-out/fan-in），不是简单顺序执行。REGIME_SIMILARITY 应插入 Step 2（MARKET_ENV_TRAINING）和 Step 3（STOCK_POOL_UPDATE）之间：
  - `task_regime_similarity.depends_on = [task_market_env_daily_facts.task_id]`
  - `task_stock_pool.depends_on` 从 `[task_market_env_daily_facts.task_id]` 改为 `[task_regime_similarity.task_id]`
  - DAG 从 9 步变为 10 步，纯线性插入，无 fan-out 复杂度
  - 修改位置：`scheduler_core_mixin.py` 的 `_create_daily_workflow()`（line 636 起）
- **调度器集成 5 步模式（P0-4 实现指南）**：
  1. 在 `share/types/business/data_types.py` 的 `DataUpdateTaskType` 枚举中新增 `REGIME_SIMILARITY`
  2. 在 `zservices/jobs/data_update_scheduler/task_defs.py` 的 `_TASK_TYPE_PARAMS` 中注册任务参数
  3. 在 `scheduler_training_mixin.py` 中新增薄 wrapper 方法 `_execute_regime_similarity_task()`
  4. 在 `scheduler_training_mixin_modules/` 下新建 `scheduler_training_mixin_regime_similarity.py`，实现真正的执行逻辑
  5. 在 `scheduler_core_mixin.py` 的 `_build_task_handlers()` 中注册 handler 映射
  - 参考现有 14 个子模块的命名规范：`scheduler_training_mixin_{domain}.py`

### 4.4 测试清单
- [ ] 单元测试：`tests/unit/test_regime_similarity_service.py`
  - 特征向量构建正确性
  - 相似度计算（余弦/欧氏）正确性
  - top_k 筛选和排序
  - 边界：历史数据不足时 graceful degrade
- [ ] 集成测试：容器内 `scheduler_iofast` 运行，验证端到端产物落盘
- [ ] 回归：现有 `make smoke` 和 `make safe` 不受影响

### 4.5 工作项

| # | 工作项 | 状态 |
|---|---|---|
| P0-0 | 【前置】在 daily_facts_runtime.py 中追加 12 维原始特征列到日级 CSV，并 full_rebuild 历史 CSV | ⬜ 待开始 |
| P0-1 | 确认 RobustScaler 从 pkl 产物中可正确加载（models/registry/models/） | ⬜ 待开始 |
| P0-2 | 设计 RegimeSimilarityResult 数据结构（`share/types/governance_types.py`，使用 `@dataclass`，该文件已存在但为空，是天然落点） | ⬜ 待开始 |
| P0-3 | 实现 regime_similarity_service.py | ⬜ 待开始 |
| P0-4 | DI 注册（ZServicesRegistration）+ 调度器 mixin | ⬜ 待开始 |
| P0-5 | 集成到计划生成 diagnostics | ⬜ 待开始 |
| P0-6 | 编写单元测试 | ⬜ 待开始 |
| P0-7 | 容器内集成验证（scheduler_iofast） | ⬜ 待开始 |
| P0-8 | 更新 PROJECT_CONTRACTS.md | ⬜ 待开始 |

---

## 五、P1a：每日策略简报（本地结构化层）

### 5.1 目标
- 把当天计划生成的全部产物（plan/diagnostics/market_env/team_feedback/orders）压缩成一份结构化简报 JSON
- 简报回答：今日市场判断、团队偏好风格、最看好的 1–3 只票、不下单/减仓原因、最大风险点
- **纯本地计算，不触网**。无 LLM 时仍可独立工作
- 输出 JSON 供 P1b（LLM 自然语言增强）和 UI 页面消费

### 5.2 设计决策
- **新增文件**：`zservices/trading/trading_plan_briefing_service.py`
- **输入**（全部为已有落盘产物）：
  - `reports/trader_plans/{date}/trading_plan_default.json`（顶层 7 key：`plan_metadata, trading_plan, signals, trader_evidence, trade_gate, diagnostics, plan_inputs`。注意：orders 在 `trading_plan.orders` 下，不是顶层 key）
  - `reports/trader_plans/{date}/trading_plan_governed_default.json`（governed 版本，多一个顶层 `governance` key。**注意：仅从 2026-01-08 起存在，之前日期无此文件，需 fallback 到非 governed 版本**）
  - `reports/trader_plans/{date}/trading_plan_{trader_type}.json`（per-trader 计划，trader_type: stable/trend/opportunistic/explorer）
  - `runtime_data/market_env_daily_facts_last.json`（**这是 pointer 文件，不是数据文件**。真实数据需通过 `files_by_index_symbol.{symbol}.path` 解引用到对应 CSV。pointer 结构：`status, model_version_id, files_by_index_symbol` 等）
  - `runtime_data/regime_similarity/regime_similarity_{date}.json`（P0 产物，可选）
  - `runtime_data/stock_selection_history/{date}_stock_selection_by_trader.json`（选股快照，顶层含 `stock_selection_by_trader` dict，按 trader_type 分组）
- **不做新计算**：纯结构化字段聚合 + 压缩。自然语言描述由 P1b 负责
- **接口签名**：
  ```python
  class TradingPlanBriefingService:
      def generate_daily_brief(self, as_of_date: str) -> DailyBrief
  ```
- **输出结构**：
  ```json
  {
    "as_of_date": "2026-03-28",
    "market_env": {
      "environment": "TREND_UP",
      "confidence": 0.82,
      "risk_level": "medium",
      "trend_direction": "upward",
      "volatility_state": "medium"
    },
    "team_weights": {
      "stable": 0.35, "trend": 0.30,
      "opportunistic": 0.20, "explorer": 0.15
    },
    "top_picks": [
      {
        "symbol": "000338.SZ",
        "source_traders": ["explorer"],
        "team_score": 2.245,
        "signal_strength": 0.417,
        "target_position": 0.10,
        "trader_intended_target_position": 0.12,
        "training_evidence_ready": true
      }
    ],
    "orders_summary": {
      "total_buy_orders": 3,
      "total_sell_orders": 1,
      "total_value": 26702.0,
      "blocked_orders_count": 0
    },
    "governance_applied": true,
    "regime_similarity_hint": {
      "best_style": "stable",
      "confidence": 0.73,
      "sample_size": 30
    }
  }
  ```

### 5.3 集成点
- 调度器 mixin：`scheduler_training_mixin_daily_briefing.py`（在计划生成之后运行）
- 产物落盘：`runtime_data/daily_brief/daily_brief_{date}.json`（该目录当前不存在，需运行时创建）

### 5.4 测试清单
- [ ] 单元测试：`tests/unit/test_trading_plan_briefing_service.py`
  - 正常 plan 输入 → 简报字段完整
  - plan 缺失时 graceful degrade
  - top_picks 排序逻辑
- [ ] 回归：`make smoke` 不受影响

### 5.5 工作项

| # | 工作项 | 状态 |
|---|---|---|
| P1a-1 | 设计 DailyBrief 数据结构（`share/types/governance_types.py`，使用 `@dataclass`） | ⬜ 待开始 |
| P1a-2 | 实现 trading_plan_briefing_service.py（`generate_daily_brief()` 方法） | ⬜ 待开始 |
| P1a-3 | DI 注册 + 调度器 mixin | ⬜ 待开始 |
| P1a-4 | 编写单元测试 | ⬜ 待开始 |
| P1a-5 | 容器内验证产物落盘 | ⬜ 待开始 |
| P1a-6 | 更新 PROJECT_CONTRACTS.md | ⬜ 待开始 |

---

## 五b、P1b：LLM 自然语言简报（云端增强层）

### 5b.1 目标
- 把 P1a 的结构化 JSON 简报发给云端 LLM，生成一段人类 30 秒能读完的中文自然语言简报
- 绿线层：输出仅供参考，不影响任何生产路径
- **无 API key 或 LLM 不可用时自动跳过**，P1a 产物仍正常落盘

### 5b.2 设计决策
- **实现位置**：在 `trading_plan_briefing_service.py` 中新增 `generate_nl_brief()` 方法（不新建文件）
- **输入**：P1a 产物 `runtime_data/daily_brief/daily_brief_{date}.json`
- **依赖**：§2.5 的 `ILLMClient`（通过 DI 注入）
- **Prompt 模板**：`config/prompts/daily_brief_nl_prompt.txt`
  - 要求 LLM 基于结构化 JSON 生成 ≤300 字中文摘要
  - 必须覆盖：市场判断、推荐风格、核心票及理由、风险边界
  - 禁止引入 JSON 中不存在的外部信息
- **输出结构**：
  ```json
  {
    "as_of_date": "2026-03-28",
    "source_brief": "daily_brief_2026-03-28.json",
    "narrative": "今天系统判断市场进入低波震荡第3天（NEUTRAL，置信度0.82）。团队偏好stable风格（权重0.35）。推荐关注000338.SZ，explorer和stable都给了高分，团队共识度高。历史上类似环境trend票连续回调概率较高，建议回避。风险点：如果明天放量突破3200，当前判断可能失效。",
    "model_used": "claude-opus-4-6",
    "quality_grade": "A",
    "generated_at": "2026-03-28T16:30:00"
  }
  ```
- **产物落盘**：`runtime_data/daily_brief/daily_brief_nl_{date}.json`
- **Fallback**：`ILLMClient.is_available()` 返回 False → 跳过，日志记录 `"LLM 简报未启用"`，不报错

### 5b.3 集成点
- 调度器：在 P1a 的 mixin 中追加调用（P1a 完成后立即执行 P1b，同一个 mixin 内）
- UI：每日简报页底部展示 NL 简报（见 UI 章节）

### 5b.4 测试清单
- [ ] 单元测试：`tests/unit/test_trading_plan_briefing_service.py`（追加 NL 相关用例）
  - mock LLM 返回 → NL 简报正确落盘
  - LLM 不可用 → graceful 跳过，P1a 产物不受影响
  - LLM 返回非法内容 → 不落盘，记录错误
- [ ] 回归：`make smoke` 不受影响

### 5b.5 工作项

| # | 工作项 | 依赖 | 状态 |
|---|---|---|---|
| P1b-1 | 编写 `config/prompts/daily_brief_nl_prompt.txt` prompt 模板 | LLM-5 | ⬜ 待开始 |
| P1b-2 | 实现 `generate_nl_brief()` 方法（在 trading_plan_briefing_service.py 中） | P1a-2, LLM-6 | ⬜ 待开始 |
| P1b-3 | 调度器 mixin 中追加 P1b 调用（P1a 完成后执行） | P1b-2 | ⬜ 待开始 |
| P1b-4 | 编写单元测试（mock LLM） | P1b-2 | ⬜ 待开始 |

---

## 六、P2：复盘事实打包

### 6.1 目标
- 把分散在多个 runtime_data/ 文件中的 plan/eval/evidence/diagnostics 聚合成一个统一的"复盘案卷"
- 案卷是后续云端归因（P3）和经验写回（P4）的唯一输入源
- 本地完成，不触网，不做高层归因（只整理事实）

### 6.2 设计决策
- **新增文件**：`zservices/review/review_case_pack_service.py`（新建 `zservices/review/` 目录）
- **与现有 review 基础设施的关系**：`zservices/governance/` 下已有 `manual_review_ack_service.py`（人工 ACK 门禁）和 `manual_review_item_ids.py`（review item ID 生成）。新建 `zservices/review/` 是独立的复盘聚合层，不重复 governance 的 ACK 功能。P4 经验写回如需人工确认，应复用 `manual_review_ack_service.py`，不另建
- **输入来源**（全部复用已有产物，均已验证存在）：
  - `reports/trader_plans/{date}/trading_plan_default.json`（顶层 key：`plan_metadata, trading_plan, signals, trader_evidence, trade_gate, diagnostics, plan_inputs`。orders 在 `trading_plan.orders` 下）
  - `reports/trader_plans/{date}/trading_plan_governed_default.json`（governed 版本，**仅从 2026-01-08 起存在**，需 fallback）
  - `runtime_data/trading_plan_offline_eval_last.json`（离线评估，含 candidate/governed/baseline 对照，269KB）
  - `runtime_data/promotion_evidence_last.json`（晋升证据，含 fitness/gates/recommendation，深层嵌套结构）
  - `runtime_data/paper_trading_last.json`（paper lane 回放结果，含 `result.raw.daily_returns`）
  - `runtime_data/trading_policy_tuning_last.json`（调参扫描，含 tuning_grid_options）
  - `runtime_data/weekly_governance_review_last.json`（周评审产物，含 walk-forward/policy tuning/weight arbitration 等子报告）
  - `runtime_data/stock_selection_history/{date}_stock_selection_by_trader.json`（选股快照，per-trader 在 `stock_selection_by_trader` dict 下）
  - `runtime_data/daily_brief/daily_brief_{date}.json`（P1 产物）
  - `runtime_data/regime_similarity/regime_similarity_{date}.json`（P0 产物）
- **输出**：`runtime_data/review/review_case_pack_{date}.json`
- **案卷 7 大区块**：
  1. `case_meta` — 日期、plan_run_id、eval_run_id
  2. `market_plan_summary` — 市场阶段判断、主线、风险提示
  3. `selected_targets_summary` — 核心票 1–3 只的选择理由
  4. `realized_outcome_summary` — 次日/3日/5日收益、回撤、是否跑赢 baseline
  5. `execution_and_constraint_summary` — 订单是否生成、T+1/资金/涨跌停约束
  6. `governance_summary` — profitability_gate、execution_sanity、blockers
  7. `local_hypothesis_candidates` — 本地预生成的候选归因标签（枚举值）

### 6.3 测试清单
- [ ] 单元测试：`tests/unit/test_review_case_pack_service.py`
  - 各输入文件存在时正确聚合
  - 部分输入缺失时 graceful degrade（标记 missing）
  - 输出 JSON schema 校验
- [ ] 回归：`make smoke` 不受影响

### 6.4 工作项

| # | 工作项 | 状态 |
|---|---|---|
| P2-1 | 设计 ReviewCasePack 数据结构（`share/types/governance_types.py`，使用 `@dataclass`） | ⬜ 待开始 |
| P2-2 | 实现 review_case_pack_service.py | ⬜ 待开始 |
| P2-3 | DI 注册 + 调度器 mixin | ⬜ 待开始 |
| P2-4 | 编写单元测试 | ⬜ 待开始 |
| P2-5 | 容器内验证 | ⬜ 待开始 |
| P2-6 | 更新 PROJECT_CONTRACTS.md | ⬜ 待开始 |

---

## 七、P3：LLM 云端归因（推荐启用）

### 7.1 目标
- 把 P2 产出的复盘案卷发给云端大模型，获取结构化归因结论
- 云端定位：**只读分析顾问**，不改任何生产配置
- 云端不可用时系统正常运行，只是缺少归因报告
- **这是"本地做事实，云端做归因"架构的核心环节**——jinhua 建议文档一致认为：多因素归因、条件推理、自然语言总结是云端大模型最擅长的能力，不应作为可选项

### 7.2 设计决策
- **新增文件**：
  - `zservices/review/cloud_review_reasoning_service.py`（归因主服务）
  - `zservices/review/cloud_review_result_guard.py`（响应校验 Guard 模块，来自 gaijin-4 建议）
- **依赖**：§2.5 的 `ILLMClient`（通过 DI 注入，自动获得双模型 fallback 能力）
- **严格受控原则**：
  - 只发送 `review_case_pack_{date}.json`，不发原始数据
  - 云端返回必须符合固定 JSON schema，不接受自由文本
  - 返回结果只写入 `runtime_data/review/cloud_review_{date}.json`，不影响任何生产路径
  - API key 通过 `ILLMClient` 统一管理（`ANTHROPIC_API_KEY` / `OPENAI_API_KEY` 环境变量）
  - 无 API key 时 `ILLMClient.is_available()` 返回 False → fail-fast，不 mock
- **云端返回 schema（5 个固定字段）**：
  1. `root_cause_assessment` — primary_cause（枚举值）、secondary_causes、confidence、evidence_used
  2. `attribution_breakdown` — market/selection/execution/sizing/randomness 权重（总和 1.0）
  3. `reusable_lessons` — 每条含 lesson_text、scope、applicable_when、severity
  4. `next_cycle_adjustments` — 建议级别，含 action_type + reason + confidence
  5. `narrative_summary` — 一段人类可读的复盘总结（≤200 字）
- **primary_cause 枚举**：
  - `market_judgement_error` / `mainline_judgement_error` / `target_selection_error`
  - `execution_constraint_issue` / `position_sizing_issue` / `exit_logic_issue`
  - `not_enough_evidence` / `outcome_within_expected_variance`
- **Prompt 模板**：`config/prompts/review_reasoning_prompt.txt`（§2.5 已规划 `config/prompts/` 目录）
  - Prompt 核心原则（gaijin-4 "法官只看案卷"设计）：
    1. 只许基于输入案卷判断，禁止引入输入中没有的外部事实和市场消息
    2. 不许替系统拍板改配置，只能给建议
    3. 必须区分"证据支持"与"推测"，显式标注哪些结论直接被输入支持
    4. 优先判断"是不是执行约束问题"，防止把订单没落地误判成模型判断错
    5. 必须允许"这次不该强行归因"——有时结果只是随机波动
- **Guard 模块（`cloud_review_result_guard.py`）**：
  - 校验项：JSON 格式合法、`primary_cause` 在枚举内、`attribution_breakdown` 权重和 = 1.0、`confidence` ∈ [0,1]、无越权字段（如 `auto_apply`）、`narrative_summary` ≤ 200 字
  - 不合法时：标记 `invalid_cloud_review_result`，不写 memory，保留原始文本供排查
  - **A/B/C 三级质量评级**（gaijin-4 设计）：
    - A 级（展示可用）：JSON 合法 + 字段齐全
    - B 级（可写 case memory）：A 级 + 主因明确 + 证据引用完整 + 置信度 >= 0.6
    - C 级（可进入 pattern memory 候选）：B 级 + lesson 可复用 + 非单次偶然 + 与历史 pattern 不冲突
  - 评级结果写入 `cloud_review_{date}.json` 的 `quality_grade` 字段

### 7.3 安全约束（DESIGN.md 对齐）
- 此服务不在回测/评估链路中调用（禁止触网约束）
- 只在调度器的"复盘"阶段调用，且在所有本地评估完成之后
- 云端建议的 `next_cycle_adjustments` 只作为参考展示，不自动写入任何配置
- 未来如需写回，必须经过人工 ACK 门禁（复用已有 `manual_review_ack_service.py` 模式）

### 7.4 测试清单
- [ ] 单元测试：`tests/unit/test_cloud_review_reasoning_service.py`
  - mock LLM 返回合法 JSON → 解析正确、quality_grade 正确
  - 返回不符合 schema → Guard 拒绝并记录错误
  - LLM 不可用（`is_available()` = False）→ fail-fast 不崩溃
  - primary_cause 不在枚举内 → Guard 拒绝
  - attribution_breakdown 权重和 ≠ 1.0 → Guard 拒绝
  - primary 模型失败 → 自动切 secondary 模型
- [ ] 单元测试：`tests/unit/test_cloud_review_result_guard.py`
  - A/B/C 三级评级逻辑
  - 各校验项的边界情况
- [ ] 回归：`make smoke` 不受影响

### 7.5 工作项

| # | 工作项 | 依赖 | 状态 |
|---|---|---|---|
| P3-1 | 设计云端请求/响应 JSON schema | — | ⬜ 待开始 |
| P3-2 | 编写 `config/prompts/review_reasoning_prompt.txt`（含"法官只看案卷"5 原则） | LLM-5 | ⬜ 待开始 |
| P3-3 | 实现 `cloud_review_reasoning_service.py`（集成 `ILLMClient`） | P3-1, LLM-6 | ⬜ 待开始 |
| P3-4 | DI 注册 + 调度器 mixin（有 API key 时启用） | P3-3 | ⬜ 待开始 |
| P3-5 | 编写单元测试（mock LLM） | P3-3 | ⬜ 待开始 |
| P3-6 | 更新 PROJECT_CONTRACTS.md | P3-3 | ⬜ 待开始 |
| P3-7 | 实现 `cloud_review_result_guard.py`（校验 + A/B/C 评级） | P3-1 | ⬜ 待开始 |
| P3-8 | Guard 单元测试 | P3-7 | ⬜ 待开始 |

---

## 八、P4：经验写回

### 8.1 目标
- 把 P3 云端归因（或 P2 本地事实）中提炼的经验，沉淀为结构化经验库
- 经验库供次日计划生成的 diagnostics 引用（"上次类似环境我们犯了什么错"）
- 渐进式进化，不是结构突变（DESIGN.md 约束）
- **LLM 辅助经验筛选**：利用云端 LLM 判断"这条经验是否值得写入 pattern memory"，降低噪音

### 8.2 设计决策
- **新增文件**：`zservices/review/review_memory_writer.py`
- **经验库存储**：`runtime_data/review/experience_memory.jsonl`（追加写入，每行一条经验）
- **每条经验结构**：
  ```json
  {
    "lesson_id": "2026-03-28_001",
    "created_date": "2026-03-28",
    "source": "cloud_review | local_rule",
    "lesson_text": "震荡市追高 trend 票连续 3 次失败",
    "scope": "trend",
    "applicable_when": "market_stage == '震荡'",
    "severity": "high",
    "hit_count": 0,
    "last_hit_date": null,
    "status": "active"
  }
  ```
- **写回规则**：
  - 云端归因的 `reusable_lessons` 经人工 ACK 后写入（复用 `manual_review_ack_service.py`）
  - 本地规则（如连续 N 次同类错误）可自动写入，但标记 `source: local_rule`
  - 经验库有去重：相同 scope + 相似 lesson_text 不重复写入
  - 经验有生命周期：超过 60 天未命中的经验自动标记 `status: expired`
- **三级消费模型（gaijin-4 设计，LLM 辅助筛选）**：
  - **展示级**：所有云端归因结果（P3 产物）直接展示在 UI 复盘归因页，不做过滤
  - **Case memory 级**：P3 Guard 评级 >= B 级（confidence >= 0.6 + 主因明确 + 证据引用完整）→ 自动写入 case memory（`experience_memory.jsonl`，标记 `memory_level: case`）
  - **Pattern memory 候选级**：同类 lesson 在 case memory 中出现 3+ 次 → 触发 LLM 辅助判断"是否值得升级为 pattern memory"。LLM 评估维度：lesson 是否可复用、是否与历史 pattern 冲突、是否只是样本偶然。通过后标记 `memory_level: pattern`，进入计划生成 diagnostics 的 `experience_warnings`
  - **Fallback**：无 LLM 时，pattern memory 升级退回纯本地规则（出现 5+ 次自动升级）
- **LLM 经验筛选 Prompt**：`config/prompts/experience_curation_prompt.txt`
  - 输入：候选 lesson + 历史同类 lessons + 当前 pattern memory 列表
  - 输出：`{"should_upgrade": true/false, "reason": "...", "confidence": 0.8}`
  - 依赖：§2.5 的 `ILLMClient`

### 8.3 计划生成集成（学习闭环的关键衔接）

本方案的长期学习闭环如下——经验从复盘中产生，最终反馈回计划生成，形成"交易 → 复盘 → 积累 → 改进"的持续进化：

```
每日计划生成（P1a）→ 产出计划 → 离线评估（现有）→ 产出事实
    ↓                                                    ↓
    ←── pattern memory 经验提醒 ←── P4 经验写回 ←── P3 云端归因 ←── P2 复盘打包
```

- **三层记忆**：
  - Case memory（短期）：每次复盘归因结论，按日期存储，用于回溯和统计
  - Pattern memory（中期）：同类经验出现 3+ 次后升级，被计划生成直接引用
  - Trader memory（长期）：每个 trader 的历史表现趋势，影响权重调整建议
- **Pattern memory 如何被计划生成消费**：
  - `trading_plan_generation_service` 在生成 diagnostics 时，查询经验库中 `status: active` 且 `memory_level: pattern` 且 `scope` 匹配当前 trader_type 的经验
  - 匹配到的经验作为 `experience_warnings` 字段进入 diagnostics（例如："震荡市追高 trend 票连续 3 次失败"）
  - `experience_warnings` 不改变评分逻辑，只作为辅助信息展示在简报和计划页中
  - 未来可升级为影响评分（需人工 ACK 门禁），但初版只做展示
- 简报层（P1a/P1b）展示相关经验提醒，让交易者在决策前看到历史教训
- **策略质量趋势追踪**（gaijin-3/4 的 `next_cycle_adjustments` 落地）：
  - 每次 P3 归因完成后，把 `attribution_breakdown` 和 `primary_cause` 追加到滚动窗口（最近 30 次）
  - 存储：`runtime_data/review/strategy_quality_tracker.jsonl`（每行一条归因摘要）
  - 周期性统计（每周或每 10 次归因后自动触发）：
    - 各类错误占比趋势（如"选股错误占 45%，较上月上升 15%"）
    - 各 trader 表现趋势（如"trend trader 连续 5 次表现差"）
    - 执行约束问题占比（区分"模型判断错"vs"执行没落地"）
    - `attribution_breakdown` 各因子的滑动平均
  - 统计结果写入 `runtime_data/review/strategy_quality_report.json`
  - 简报页和归因页展示趋势摘要（"最近 30 次归因中，选股错误占比最高"）
  - 可选 LLM 增强：基于趋势数据生成策略调整建议（如"建议降低 trend 权重"），但初版只做统计展示
  - 复杂度低：纯本地统计 + JSONL 追加写入，不涉及红线层
- **LangMem 等外部记忆库评估结论**：
  - 调研了 LangMem（LangChain 生态，MIT 开源，v0.0.x）
  - 不采用，原因：(1) 它解决的是"从非结构化对话中自动提取记忆"，但本项目经验来源已是结构化 JSON（P3 的 `reusable_lessons`），不需要 LLM 再做提取；(2) 拉入整个 LangChain 依赖树；(3) 每次记忆提取/合并都要额外调 LLM，增加成本和不确定性；(4) 版本 0.0.x，API 不稳定，基准测试表现不如 Mem0；(5) 向量检索不如按 scope/status/memory_level 精确过滤适合本项目场景
  - 当前 JSONL + 三级消费模型 + LLM 辅助 pattern 升级的方案更适合：零额外依赖、完全确定性、符合 SSOT 纪律

### 8.4 测试清单
- [ ] 单元测试：`tests/unit/test_review_memory_writer.py`
  - 写入 + 读取 + 去重
  - 过期清理逻辑
  - 经验查询按 scope 过滤
  - 三级消费模型：展示级/case memory 级/pattern memory 候选级
  - LLM 筛选：mock LLM 返回 should_upgrade=true → 升级为 pattern
  - LLM 不可用 → fallback 到本地规则（5+ 次自动升级）
  - 策略质量追踪：归因摘要追加 + 统计报告生成 + 趋势计算正确
- [ ] 集成测试：经验写入后，计划生成 diagnostics 能读到
- [ ] 回归：`make smoke` 不受影响

### 8.5 工作项

| # | 工作项 | 依赖 | 状态 |
|---|---|---|---|
| P4-1 | 设计经验条目数据结构（含 `memory_level` 字段） | — | ⬜ 待开始 |
| P4-2 | 实现 review_memory_writer.py（基础写入/读取/去重/过期） | P4-1 | ⬜ 待开始 |
| P4-3 | 实现经验查询接口（按 scope/status/memory_level 过滤） | P4-2 | ⬜ 待开始 |
| P4-4 | 集成到计划生成 diagnostics（`experience_warnings` 字段） | P4-3 | ⬜ 待开始 |
| P4-5 | DI 注册 + 调度器 mixin | P4-2 | ⬜ 待开始 |
| P4-6 | 编写单元测试 | P4-2 | ⬜ 待开始 |
| P4-7 | 更新 PROJECT_CONTRACTS.md | P4-2 | ⬜ 待开始 |
| P4-8 | 编写 `config/prompts/experience_curation_prompt.txt` | LLM-5 | ⬜ 待开始 |
| P4-9 | 实现三级消费逻辑 + LLM 辅助 pattern memory 升级 | P4-2, LLM-6 | ⬜ 待开始 |
| P4-10 | 实现 strategy_quality_tracker（归因摘要追加 + 周期性统计） | P4-2 | ⬜ 待开始 |
| P4-11 | 策略质量趋势展示集成到简报页和归因页 | P4-10, UI-1, UI-2 | ⬜ 待开始 |

---

## 八b、UI 新增页面设计

### 8b.1 现有 UI 概况
- 16 个 Streamlit 页面，分布在 `zui/pages/` 下
- 页面注册模式：页面类 → `page_renders.py` 中 render 函数 → `page_factory.py` 注册（`_initialize_pages()` + `get_available_pages()`）
- 现有页面覆盖：交易计划、系统概览、人工审核、进化监控、数据管理、回测训练等
- **缺失**：无每日简报页、无复盘归因页
- **页面间导航流转设计**（让用户自然按"简报→计划→归因"流程使用）：
  - 简报页底部：`st.page_link()` 按钮"查看完整计划 →"跳转到交易计划页
  - 交易计划页底部：`st.page_link()` 按钮"查看今日复盘 →"跳转到归因页
  - 归因页底部：`st.page_link()` 按钮"← 返回简报"跳转回简报页
  - 不合并为单页（交易计划页 1442 行渲染逻辑 + 有"生成新计划"交互功能，不适合和只读简报混在一起）
  - Streamlit 原生支持 `st.page_link()`，零额外依赖（需 Streamlit >= 1.28，当前实际安装 1.50.0 满足；建议将 `requirements.txt` 最低版本从 1.20.0 提升到 1.28.0）

### 8b.2 页面 A：每日策略简报页

- **与交易计划页的关系**：
  - 交易计划页（`trading_plan_page.py`，1442 行）是**操作工具**——生成计划、查看全量订单明细、门禁、诊断数据、历史计划对比
  - 每日简报页是**决策入口**——30 秒看完今天核心结论，不做任何操作
  - 两者不是替代关系，而是"先看简报 → 有疑问再深入计划页"的上下游关系
  - 交易计划页无 LLM 内容、无简报式摘要、无 regime similarity hint，这些是简报页独有的
- **推荐使用流程**（人类交易者视角）：
  1. 开盘前看**简报页**（2 分钟）→ 市场判断、推荐票、风险点、经验提醒
  2. 有疑问时切**交易计划页**深挖 → 具体订单、门禁原因、trader 证据
  3. 收盘后看**复盘归因页**→ 今天对错在哪、经验沉淀了什么
- **文件**：`zui/pages/daily_briefing_page.py`
- **侧边栏分类**：交易（与 trading_plan_page 同组。现有分类为"交易、数据、训练、系统工具"，不需要新建分类）
- **布局**：
  - 顶部：日期选择器（默认最新日期）+ 市场环境卡片（environment / confidence / risk_level / trend_direction / volatility_state）
  - 中部左列：团队权重饼图（Plotly，stable/trend/opportunistic/explorer）+ top picks 表格（symbol / source_traders / team_score / signal_strength / target_position）
  - 中部右列：订单摘要卡片（buy/sell/total_value/blocked）+ regime similarity hint 卡片（best_style / confidence / sample_size）
  - 底部：LLM 自然语言简报区域（P1b 产物）。有 NL 简报时展示 narrative 文本 + model_used + quality_grade badge。无 P1b 时显示灰色提示"LLM 简报未启用，配置 API key 后可开启"
- **数据源**：
  - `runtime_data/daily_brief/daily_brief_{date}.json`（P1a 产物，必须）
  - `runtime_data/daily_brief/daily_brief_nl_{date}.json`（P1b 产物，可选）
- **空态处理**：选定日期无简报时显示"该日期暂无简报数据"

### 8b.3 页面 B：复盘归因页

- **文件**：`zui/pages/review_attribution_page.py`
- **侧边栏分类**：系统工具（与 manual_review_page 同组。现有分类为"交易、数据、训练、系统工具"，复盘归因属于系统工具类）
- **布局**（3 个 Tab）：
  - **Tab 1：复盘案卷**（P2 产物）
    - 7 大区块折叠展示（`st.expander`）：case_meta / market_plan_summary / selected_targets_summary / realized_outcome_summary / execution_and_constraint_summary / governance_summary / local_hypothesis_candidates
    - 每个区块内用 `st.json()` 或格式化表格展示
  - **Tab 2：云端归因**（P3 产物，可选）
    - 有 P3 产物时：root_cause 卡片 + attribution_breakdown 饼图（Plotly）+ reusable_lessons 列表 + next_cycle_adjustments 列表 + narrative_summary 文本框 + 右上角 quality_grade badge（A/B/C 颜色区分）
    - 无 P3 产物时：显示"云端归因未启用"提示 + 配置指引
  - **Tab 3：经验记忆状态**（P4 产物）
    - 当前 active 经验条数 / pattern memory 条数 / case memory 条数
    - 最近写入的经验列表（最新 10 条）
    - 过期经验统计
    - pattern memory 候选队列（待 LLM 审核或待人工 ACK）
- **数据源**：
  - `runtime_data/review/review_case_pack_{date}.json`（P2 产物）
  - `runtime_data/review/cloud_review_{date}.json`（P3 产物，可选）
  - `runtime_data/review/experience_memory.jsonl`（P4 产物）

### 8b.4 注册方式

1. `zui/pages/page_renders.py` 新增两个 render 函数：
   ```python
   def render_daily_briefing_page() -> None:
       from zui.pages.daily_briefing_page import DailyBriefingPage
       cache_key = "page_instance_daily_briefing"
       if cache_key not in st.session_state:
           st.session_state[cache_key] = DailyBriefingPage()
       st.session_state[cache_key].render()

   def render_review_attribution_page() -> None:
       from zui.pages.review_attribution_page import ReviewAttributionPage
       cache_key = "page_instance_review_attribution"
       if cache_key not in st.session_state:
           st.session_state[cache_key] = ReviewAttributionPage()
       st.session_state[cache_key].render()
   ```
2. `zui/page_factory.py` 的 `_initialize_pages()` 注册 lazy page
3. `zui/page_factory.py` 的 `get_available_pages()` 添加侧边栏条目（含 title、icon、category）

### 8b.5 LLM 不可用时的 UI 提示设计

所有 LLM 增强功能在 API key 缺失或服务不可用时，必须有明确的视觉提示，而非静默降级：

- **全局状态指示器**：侧边栏底部显示 LLM 连接状态
  - `🟢 LLM 可用`（绿色小字）— 至少一个 API key 有效
  - `🔴 LLM 未配置`（红色小字）— 无任何 API key
  - 状态通过 `ILLMClient.is_available()` 判断，每次页面渲染时检查（Streamlit 天然支持，无需额外刷新机制）
- **简报页（P1b 区域）**：无 NL 简报时，底部显示黄色警告条：
  - `⚠ LLM 简报未启用：未检测到 ANTHROPIC_API_KEY / OPENAI_API_KEY。配置后刷新页面即可获取自然语言简报。`
  - P1a 结构化简报正常展示，不受影响
- **归因页（Tab 2）**：无 P3 产物时，显示灰色占位卡片：
  - `🔒 云端归因未启用：需在 .env 中配置 ANTHROPIC_API_KEY 或 OPENAI_API_KEY`
  - 下方附配置指引（环境变量名 + .env.example 路径）
- **归因页（Tab 3）**：pattern memory 候选队列中，LLM 筛选不可用时显示：
  - `⚠ LLM 经验筛选不可用，当前使用本地规则（出现 5+ 次自动升级）`
- **API key 恢复后**：用户刷新页面即可看到最新状态，无需重启服务

### 8b.6 测试清单
- [ ] 单元测试：页面实例化不崩溃（无数据时 graceful 空态）
- [ ] 手动验证：有数据时各区块正确渲染
- [ ] 回归：`make smoke` 不受影响

### 8b.7 工作项

| # | 工作项 | 依赖 | 状态 |
|---|---|---|---|
| UI-1 | 实现 `daily_briefing_page.py` | P1a-2 | ⬜ 待开始 |
| UI-2 | 实现 `review_attribution_page.py` | P2-2 | ⬜ 待开始 |
| UI-3 | `page_renders.py` 追加两个 render 函数 | UI-1, UI-2 | ⬜ 待开始 |
| UI-4 | `page_factory.py` 注册两个新页面 | UI-3 | ⬜ 待开始 |
| UI-5 | 单元测试（页面实例化 + 空态） | UI-1, UI-2 | ⬜ 待开始 |
| UI-6 | 实现 LLM 状态指示器（侧边栏全局 + 各页面降级提示） | UI-3, LLM-6 | ⬜ 待开始 |
| UI-7 | 实现页面间导航链接（简报→计划→归因→简报，`st.page_link()`） | UI-1, UI-2 | ⬜ 待开始 |

---

## 九、废弃代码清理计划

### 9.1 原则
- 只清理已确认无用的代码，不清理"可能没用"的
- 每次清理前必须确认 Git 追踪状态正确
- 清理后 `make smoke` + `make safe` 必须通过

### 9.2 候选清理项

| # | 目标 | 原因 | 状态 |
|---|---|---|---|
| C-1 | `zservices/utils/ai_assistant.py` | 未被核心链路调用，GPT-4-turbo 硬编码，与新 LLM 集成（P3）功能重叠。若 P3 落地后可安全删除 | ⬜ 待确认 |
| C-2 | `share/di/` 和 `zinfra/di/service_locator.py` | 已退役，被 Import Linter 禁止 | ⬜ 待确认 |
| C-3 | RL 相关死代码路径 | `reinforcement_learning.py` 的 `__main__` 已禁用，确认无其他入口后可清理 | ⬜ 待确认 |
| C-4 | `strategies/ai_traders/` 中未使用的旧训练脚本 | 需逐个确认是否被调度器引用 | ⬜ 待确认 |
| C-5 | CLAUDE.md 中 `tools/architecture/governance_runner.py` 引用 | 该文件实际不存在，真实入口是 `tools/diagnostics/weekly_governance_review.py`，需修正 CLAUDE.md 中的引用 | ⬜ 待确认 |
| C-6 | `models/best_models.json` | 内容为占位测试数据（"model1"），非真实产物索引，确认无代码读取后可删除 | ⬜ 待确认 |

### 9.3 清理工作流
1. 用 `grep -r` 确认无引用
2. 在测试中确认删除后不影响 import
3. 提交为独立的 Backup Checkpoint
4. 运行 `make smoke` + `ruff check` 验证

---

## 十、测试防回归策略

### 10.1 新增测试文件清单

| 阶段 | 测试文件 | 覆盖范围 |
|---|---|---|
| P0 | `tests/unit/test_regime_similarity_service.py` | 特征构建、相似度计算、top_k、边界 |
| P1 | `tests/unit/test_trading_plan_briefing_service.py` | 简报生成、字段完整性、缺失输入 |
| P2 | `tests/unit/test_review_case_pack_service.py` | 聚合逻辑、schema 校验、缺失输入 |
| P3 | `tests/unit/test_cloud_review_reasoning_service.py` | mock API、schema 校验、fail-fast |
| P4 | `tests/unit/test_review_memory_writer.py` | 写入/读取/去重/过期/查询 |

### 10.2 回归保护
- 每个阶段完成后，必须通过：
  - `make smoke`（语法 + contract 测试）
  - `make safe`（safe pytest 子集，30s 超时）
  - `ruff check --select E,F,B,I,UP .`
- 新增服务不修改任何已有服务的函数签名
- 新增服务通过 DI 注入，不在已有代码中 hard-code new

### 10.3 容器验证口径
- 所有正式验证统一走 `scheduler_iofast` 容器
- 命令格式：`docker compose exec -T scheduler_iofast sh -lc "<cmd>"`
- 宿主机直跑结果不作为验收结论

---

## 十一、实施顺序与依赖关系

```
LLM 基础设施（§2.5）─────────────────────────────────┐
  │                                                    │
  │  P0（相似环境检索）──→ P1a（本地 JSON 简报）──→ P1b（LLM NL 简报）
  │                          │                         │
  │                          ▼                         ▼
  │                     P2（复盘打包）            UI-1（每日简报页）
  │                          │                         │
  │                          ▼                         │
  └──────────────────→ P3（云端归因 + Guard）──→ UI-2（复盘归因页）
                             │                         │
                             ▼                         ▼
                        P4（经验写回 + LLM 筛选）  UI 导航链接
                             │                   （简报→计划→归因）
                             ├─→ 策略质量追踪 ──→ 趋势展示（UI-1/UI-2）
                             │
                             ▼
                        反馈回 P1a（简报展示经验提醒）
```

- **LLM 基础设施**是 P1b / P3 / P4 的前置，但 P0 / P1a / P2 不依赖它——无 API key 时 P0/P1a/P2 仍可完整运行
- P0 → P1a 有弱依赖（P1a 引用 regime_similarity_hint，但 P0 未完成时 P1a 仍可独立工作）
- P1b 依赖 P1a 产物 + LLM 基础设施
- P2 依赖 P0+P1a 的产物文件存在
- P3 依赖 P2 + LLM 基础设施
- P4 可消费 P3 或直接消费 P2（P3 不可用时降级）。P4 的 LLM 筛选依赖 LLM 基础设施，但可 fallback 到本地规则
- P4 的策略质量追踪（P4-10）依赖 P3 归因数据，统计结果展示在 UI-1/UI-2 中
- UI-1 依赖 P1a（P1b 可选增强）；UI-2 依赖 P2（P3/P4 可选增强）
- UI 导航链接（UI-7）串联简报→计划→归因三页，形成自然使用流程
- 废弃代码清理可在任何阶段并行进行
- **推荐实施顺序**：LLM 基础设施 → P0 → P1a → P1b → UI-1 → P2 → P3 → UI-2 → P4

---

## 十二、风险与缓解

| 风险 | 影响 | 缓解措施 |
|---|---|---|
| P0 相似度计算耗时过长 | 阻塞调度器 | 预计算历史特征矩阵，检索时只做向量运算 |
| P3 云端 API 不稳定 | 归因报告缺失 | 双模型 fallback（Claude → ChatGPT），两者都失败时 fail-fast 不影响主链路 |
| LLM 返回不合规内容 | 脏数据写入经验库 | Guard 模块校验 + A/B/C 三级评级，不合规不写入 |
| LLM 成本失控 | API 费用过高 | 每日调用次数有限（P1b 1 次 + P3 1 次 + P4 少量），单次 token 上限 2000 |
| 经验库膨胀 | 查询变慢 | 60 天过期 + 去重 + 定期归档 + 三级消费模型控制写入量 |
| 新增服务破坏已有 import 层级 | Import Linter 失败 | 严格遵守 zservices → zcore → zinfra 分层 |
| 绿线层输出反向影响红线层 | SSOT 纪律被破坏 | LLM 输出只写 `runtime_data/review/` 和 `runtime_data/daily_brief/`，不写入任何红线层输入路径 |
| 建议文档的方案与实际代码脑裂 | 重复建设 | 本文档 2.1 节已列出所有错误假设，每个工作项开始前必须再次确认 |

---

## 附录 A：脑裂修正记录

> 本方案初版基于代码调研编写，后经二次深度验证发现以下假设与实际不符，已在正文中修正。记录于此供实施者参考。

| # | 原文描述 | 实际情况 | 修正位置 | 影响 |
|---|---|---|---|---|
| F-1 | P1 输入 `trading_plan_default.json` 含顶层 `orders` | `orders` 在 `trading_plan.orders` 下，不是顶层 key。实际顶层 7 key：`plan_metadata, trading_plan, signals, trader_evidence, trade_gate, diagnostics, plan_inputs` | §5.2 输入 | 取数路径错误 |
| F-2 | P1 输入 `market_env_daily_facts_last.json` 当作数据文件 | 它是 pointer 文件，真实数据需通过 `files_by_index_symbol.{symbol}.path` 解引用到 CSV | §5.2 输入 | 直接读会拿到 manifest |
| F-3 | P1/P2 假设 `trading_plan_governed_default.json` 始终存在 | 仅从 2026-01-08 起存在，之前日期无此文件 | §5.2、§6.2 输入 | 需 fallback 逻辑 |
| F-4 | P3 API key 从 `config/ai_assistant_config.json` 读取 | 该文件无 API key 字段，key 应从环境变量读取 | §7.2 | 运行时找不到 key |
| F-5 | P3 prompt 模板放 `config/prompts/` | 该目录不存在，需新建 | §7.2 | 路径不存在 |
| F-6 | P0 调度器集成描述为"每日收盘后运行" | 调度器是真正的 DAG 依赖系统，需指定 `depends_on`/`dependent_tasks` 和 DAG 插入位置 | §4.3 | 不指定依赖会执行顺序不确定 |
| F-7 | P0-2/P2-1 数据结构放 `share/types` 未指定类型 | `share/types` 统一使用 `@dataclass`，`governance_types.py` 已存在但为空 | §4.5、§6.4 工作项 | 类型系统不一致 |
| F-8 | UI 侧边栏分类写为"交易决策"和"治理与复盘" | 实际分类为 `["交易", "数据", "训练", "系统工具"]`（`page_factory.py:294`），不存在"交易决策"和"治理与复盘"分类 | §8b.2、§8b.3 | 页面注册时分类不匹配，侧边栏不显示 |
