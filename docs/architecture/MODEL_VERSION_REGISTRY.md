<!--
文件路径：docs/architecture/MODEL_VERSION_REGISTRY.md
文件名：MODEL_VERSION_REGISTRY.md
文件职责：集中记录项目内主要训练模型/校准模型的正式版本、候选版本、版本差异、升级同步清单与历史命名漂移说明。
-->

# MODEL_VERSION_REGISTRY

## 0）文档目标

- 我们想做什么（目标）
  - 给 `LGBM / RL / market_env / sector_env / supervised baseline` 建立统一版本总表。
- 为什么要做（贴近赚钱）
  - 版本号如果散落在 README、脚本、测试、manifest 各处，新窗口 AI 很容易拿错模型、看错训练结果，直接影响“这版到底更会不会赚钱”的判断。
- 做完如何判断有没有用（可执行验收）
  - 新开窗口只看 `README.md` + 本文档，就能回答：当前正式版本是什么、候选版本是什么、改版本必须同步哪些文件。

## 1）总原则

- 版本治理三层结构（强约束）
  - `README.md`
    - 只放“当前正式版本入口 + 本文档链接 + 升级同步提醒”
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
    - 负责完整演进史、版本差异、同步清单
  - `share/contracts/model_version_contracts.py`
    - 负责代码级 SSOT 常量
  - `share/contracts/stock_selection_feature_supply_registry.py`
    - 负责特征供给方式与就绪状态 SSOT（人话：告诉新 AI 某个特征是提前派生、共享历史，还是只能临时算）

- 升级版本时必须同步的内容
  - 文档：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、当前 fix 文档
  - 配置：正式 `config/*.json`
  - 代码：训练入口 / manifest 落盘 / compare 或 adopt
  - 测试：契约测试 / 默认值测试 / manifest 留痕测试

## 2）当前正式版本入口

- `stock_selection_lgbm_ranker`
  - 状态：`shadow_candidate`
  - 当前设计版本：`stock_selection_lgbm_fix_ml_1_v1`
  - 当前特征版本：`stock_selection_features_v5`
  - 当前标签族版本：`label_v6`
  - 人话：这是下午新版 LGBM 设计，但还要靠 compare 证据决定能不能晋升正式主链。
  - 当前供给状态提醒（2026-03-26）
    - `stock_behavior`：业务上属正式主链，但当前本地派生层需先补物化
    - `sector` 热度/资金流：当前先按 `candidate/partial` 管理，不直接作为 formal gate 硬依赖

- `stock_selection_supervised`
  - 状态：`formal_baseline`
  - 当前设计版本：`stock_selection_supervised_baseline_v1`
  - 当前特征版本：`stock_selection_supervised_features_v1`
  - 当前标签版本：`label_v2_open_open_h5`
  - 人话：这是保底基线，用来对照，不是长期主链。

- `rl_trader_training`
  - 状态：`formal_plus_candidate`
  - 历史兼容版本：`d1_observation_v3`
  - 当前正式版本：`d1_observation_v4`
  - 当前最全候选版本：`d1_observation_v5`
  - 人话：`v4` 是当前正式主线；`v5` 在 `v4` 基础上增加股性 5 维，是当前最全输入版本。

- `market_env_training`
  - 状态：`formal`
  - 当前模型家族版本：`market_env_kmeans_transformer_v1`
  - 当前特征口径版本：`market_env_feature_profile_v1`
  - 当前 manifest 版本：`market_env_training_manifest_v1`
  - 人话：动态的 `model_version_id` 表示“这一轮具体产物”，这里的 family/version 表示“训练语义族”。

- `sector_env_training`
  - 状态：`formal`
  - 当前校准版本：`sector_env_calibration_v1`
  - 当前 summary 特征版本：`sector_summary_features_v1`
  - 当前 manifest 版本：`sector_env_training_manifest_v1`
  - 人话：这是板块环境轻量校准，不是另一个重模型。

## 3）版本差异一览

### 3.1 `stock_selection_lgbm_ranker`

- `stock_selection_features_v2`
  - 以基础 OHLCV 排序特征为主
- `stock_selection_features_v3`
  - 增加基本面 / 行业 / 融资融券
- `stock_selection_features_v4`
  - 增加财务 PIT、更多正式 SSOT 特征
- `stock_selection_features_v5`
  - 在 `v4` 基础上增加：
    - 市场阶段
    - 板块热度
    - 股性
    - 风险收益比
  - 人话：更贴近“少吃大亏、抓住大肉”的真钱语义。

### 3.2 `rl_trader_training`

- `d1_observation_v1`
  - `technical + sector + cyq`
  - 不含市场环境
- `d1_observation_v2`
  - 在历史阶段引入市场环境，但当时板块口径仍较早期
- `d1_observation_v3`
  - 历史兼容命名，旧正式主线名称
  - 现保留为“历史 artifact 兼容”用，不再作为新默认版本号
- `d1_observation_v4`
  - 当前正式主线
  - 固定包含：
    - `technical=21`
    - `sector=14`
    - `cyq=4`
    - `market_env=6`
    - `portfolio=5`
    - `seat_position_context=7`
    - `seat_summary=13`
- `d1_observation_v5`
  - `v4 + stock_behavior=5`
  - 新增：
    - `amplitude_mean_20d`
    - `turnover_spike_freq_20d`
    - `return_skew_20d`
    - `crash_tail_ratio_20d`
    - `gap_up_freq_20d`
  - 人话：这是当前最全 observation。

### 3.3 `stock_selection_supervised`

- `stock_selection_supervised_features_v1`
  - 当前 4 个基础特征：
    - `avg_amount_60d`
    - `avg_volume_60d`
    - `volatility_20d`
    - `return_20d`
  - 人话：只做最简单、最稳定的 baseline。

### 3.4 `market_env_training`

- `market_env_kmeans_transformer_v1`
  - 本地指数 OHLCV → 特征工程 → 聚类标签映射
- `market_env_feature_profile_v1`
  - 当前正式特征画像口径
- `market_env_training_manifest_v1`
  - 当前训练 manifest 稳定字段口径

### 3.5 `sector_env_training`

- `sector_env_calibration_v1`
  - 基于本地板块 summary facts 做轻量校准
- `sector_summary_features_v1`
  - 当前板块 summary 输入口径
- `sector_env_training_manifest_v1`
  - 当前 manifest 稳定字段口径

## 4）历史命名漂移说明（必须读）

- `RL` 当前最容易脑裂
  - 旧产物里大量仍写 `d1_observation_v3`
  - 但从 `2026-03-25` 起，项目新规范把旧正式主线重命名为 `d1_observation_v4`
  - 同时把“加入股性 5 维”的最全 observation 命名为 `d1_observation_v5`
  - 人话：历史 run 不追改名，但新训练/新文档/新测试必须按 `v4/v5` 新规范。

## 5）升级同步清单（必须全部完成）

- `stock_selection_lgbm_ranker`
  - `README.md`
  - `fix-ml-1.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
  - `zservices/training/moe_training_runtime.py`
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - `share/contracts/stock_selection_feature_supply_registry.py`
  - `zservices/trading/stock_selection_moe_weekly_compare_service.py`
  - `zservices/trading/stock_selector_config_registry.py`
  - 相关测试

- `rl_trader_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `config/training_schedule.json`
  - `zservices/training/rl_training_runtime_observation.py`
  - `strategies/ai_traders/trader_stable_observation.py`
  - `tools/run_rl_training_from_schedule.py`
  - 相关 RL howto 文档
  - 相关测试

- `stock_selection_supervised`
  - `README.md`
  - `zservices/training/moe_training_runtime.py`
  - 相关备份与 manifest 说明

- `market_env_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `zservices/market_env/training_runtime.py`
  - `zservices/market_env/daily_facts_runtime.py`

- `sector_env_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `zservices/market_env/sector_env_training_runtime.py`

## 6）建议给新窗口 AI 的最短阅读顺序

- 第一步：看 `README.md` 的“当前正式模型版本入口”
- 第二步：看本文件 `MODEL_VERSION_REGISTRY.md`
- 第三步：看 `share/contracts/model_version_contracts.py`
- 第四步：看 `share/contracts/stock_selection_feature_supply_registry.py`
- 第五步：再去看对应训练入口

## 7）验收标准

- 文档验收
  - `README.md` 有入口
  - 本文档能列清当前正式/候选版本
- 代码验收
  - 主要训练产物 manifest 能写出对应语义版本
- 交接验收
  - 新窗口 AI 只看入口文档，就能说对“当前正式版本 + 最新候选版本 + 升级同步点”
