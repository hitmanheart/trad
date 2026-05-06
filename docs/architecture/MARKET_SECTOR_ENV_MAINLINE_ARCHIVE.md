# 文件路径：docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件名：MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件职责：归档 Market / Sector 环境输入增强主线的当前正式口径、关键边界与只读历史背景。

# Market / Sector Env 当前主线归档

## 1）结论小结
- 当前 MarketEnv / SectorEnv 的正式定位是 `facts-only` 输入层：只描述市场阶段、趋势、波动、板块热度、强度、资金流和持续性，不给买卖答案。
- 当前正式 RL 主线仍只有 `zservices/training/rl_training_runtime.py`；MarketEnv / SectorEnv 不得成为第二个交易大脑。
- 当前正式 observation 已收口到 `d1_observation_v9_sector13` 这一类当前主线口径；本文早期提到的 `d1_observation_v5 / v8_sector10` 只按历史阶段语境理解。
- `fix-marketenv-gpt.md / fix-sectorenv-gpt.md` 的剩余有效信息已并入本文；后续默认只看本文、`README.md`、`PROJECT_CONTRACTS.md`、`MODEL_VERSION_REGISTRY.md` 和代码事实。

## 2）当前正式语义
- MarketEnv 当前正式 active profile 是 `index_core_v5`；旧 `index_core_v2 / v3 / v4` 只用于历史回放、对照验证或未来 challenger 解释，不作为当前正式默认。
- MarketEnv 内部入模特征契约已收口为 `expanded_v1`；旧 `baseline_v1` 只作为历史遗留产物解释，不得进入正式加载链路。
- SectorEnv 当前价值是给 RL / 治理链提供板块 facts 和验证闭环，不是给 trader 直接下达行业/概念买卖建议。
- 训练和策略生成只允许消费“最新已发布环境模型 + 当日 facts”，不得在交易调用链里临时触发训练。

## 3）允许进入 RL 的 facts
- 市场事实：当前只允许使用 `probability_distribution` 展开的 `market_env_prob_* / market_env_probability_* / market_env_*_axis_score_candidate` 概率市场描述；早期旧 6 数值字段已退役，不得恢复为当前 RL observation、LGBM、交易计划或仓位输入。
- 板块事实：板块涨跌、换手、成分数量、行业/概念资金流、资金流平衡、板块热度、强度、持续性、广度与集中度等成熟 facts。
- 当前板块 facts 的正式提供入口以 `zservices/sector/sector_feature_provider.py` 与正式 observation builder 为准。
- 数据源只认本地 SSOT：`index_daily / ths_daily / ths_index / ths_member / sector_moneyflow_ind / sector_moneyflow_cnt` 等已落盘数据。

## 4）禁止边界
- 禁止把 `market_suggested_cap_factor / market_recommended_position_size / market_env_trader_suggestion` 或同语义建议型字段重新喂给 trader RL。
- 禁止让 MarketEnv 直接输出仓位建议、trader 建议、风险 cap 或买卖指令。
- 禁止把 `trading_plan_generation_service_market_env.py`、`market_env_trader_weight_calibration_service.py`、`market_env_gating_adapter.py` 等治理/监控/MoE 适配能力误接成 RL 正式输入主线。
- 禁止为了新增环境特征绕过 `README.md / PROJECT_CONTRACTS.md / RL_MAINLINE_GUIDE.md / MODEL_VERSION_REGISTRY.md` 的版本和契约更新。
- 禁止因为历史文档写过某个 phase 或候选实验，就直接恢复旧脚本、旧字段或第二套模型入口。

## 5）当前入口与产物
- RL 训练入口：`zservices/training/rl_training_runtime.py`。
- MarketEnv 训练侧 helper：`zservices/training/rl_training_runtime_market_env.py`。
- MarketEnv 服务：`zservices/market_env/market_env_judge_service.py` 与 `zcore/market_env/feature_engineering.py`。
- Sector facts 提供器：`zservices/sector/sector_feature_provider.py`。
- 周度串行工作流：scheduler 先更新 `market_env_training`，再更新 `sector_env_training`，最后创建本周 RL 训练任务。
- 验收看三层：训练输入覆盖率、环境/板块模型质量与覆盖率、`offline_eval / promotion_evidence / phase25` 的正式赚钱证据。
- MarketEnv 日级事实 pointer：`runtime_data/market_env_daily_facts_last.json` 的 `files_by_index_symbol` 是多指数覆盖入口；同一 `model_version_id + lookback_days` 下，单指数增量刷新不得删除 pointer 中已有的其他指数条目，只能更新本次请求指数并保留已有可追溯文件。
- 当前正式多指数验证候选集合优先按 `000300.SH / 000905.SH / 000001.SH / 000852.SH` 读取；若未来扩展指数，只扩展 `index_universe` 与验证报告，不新增第二套 MarketEnv 主链。

## 6）历史背景
- 本文历史阶段中的 Phase 0 / A / B / C / D / E 只保留来路说明，不再作为待执行施工清单。
- `d1_observation_v5` 曾承接早期市场/板块 facts；`d1_observation_v8_sector10` 曾作为上一阶段正式口径；当前读法以 `d1_observation_v9_sector13` 和 `MODEL_VERSION_REGISTRY.md` 为准。
- 旧弱板块资金流字段、旧 MarketEnv profile、旧建议型字段和旧 MoE 适配路径都只能用于解释历史产物，不得恢复为当前正式主线。
- 若未来要重开更强环境模型路线，必须基于新的正式证据重新立项，说明新增 facts 的业务价值、输入契约、Docker 验证和赚钱验收方式。

## 7）停止条件
- 如果新增字段只是更复杂但不能证明高必要性、高业务价值、且不替 RL 决策，则停止进入 observation。
- 如果证据只能说明字段覆盖率提高，但 `offline_eval / promotion_evidence / phase25` 没有形成收益质量或稳定性改善，则只能保留为只读观察。
- 如果任何方案需要恢复建议型字段或第二交易大脑，则不进入当前主线。
