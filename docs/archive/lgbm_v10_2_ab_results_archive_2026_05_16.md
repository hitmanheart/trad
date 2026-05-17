# 文件路径：docs/archive/lgbm_v10_2_ab_results_archive_2026_05_16.md
# 文件名：lgbm_v10_2_ab_results_archive_2026_05_16.md
# 文件职责：记录 LGBM v10.2A / v10.2B 候选特征 paired-control 长跑结果，防止后续误读或重复跑；只作结果归档，不再作为执行计划使用。

# LGBM v10.2A / v10.2B A/B 长跑结果（归档）

## 结论小结（北京时间 2026-05-16 05:59）

- 已连续跑完 A、B 两组 paired-control：A = `v6 + relative_strength_20d + volume_ratio_10d`；B = `v6 + structure_pullback_quality + structure_distribution_risk_score`。
- A 数据质量通过，但 explorer 明显变差，整体不建议作为共享正式候选直接保留。
- B 数据质量通过，四个 trader 前排真钱层全部改善，stable/trend 的综合总分也明显改善；B 是本轮更值得保留的候选方向。
- 本轮未执行 `--auto-adopt`，未写正式 latest/adopt/registry 指针。
- 本文件仅保留结果结论，不再承担后续执行计划职责。

## 运行口径

- 首选 `scheduler_iofast` 启动时失败，原因是该容器文件系统只读，stock_behavior preflight 需要补写 `/app/trad_data/unified/derived/stock_behavior/daily/20260514_stock_behavior.csv`。
- 有效长跑改用 Docker `app` 容器完成。
- A 独立 cache：`/tmp/selector_quality_repair/shared_dataset_build_cache_v10_2a_20260516`
- B 独立 cache：`/tmp/selector_quality_repair/shared_dataset_build_cache_v10_2b_20260516`

## 数据质量验收

| 组别 | 候选字段 | 有效特征数 | 覆盖率 | soft drop / data_quality_alerts |
|---|---:|---:|---:|---|
| A | `relative_strength_20d` | v6 + 2 | 100.0000% | 无 |
| A | `volume_ratio_10d` | v6 + 2 | 100.0000% | 无 |
| B | `structure_pullback_quality` | v6 + 2 | 99.9783% | 无 |
| B | `structure_distribution_risk_score` | v6 + 2 | 99.9783% | 无 |

## A：v10.2A market heat

- Pair：`pair_20260516_v10_2a_market_heat_v1`
- Baseline run：`selector_quality_repair__20260515T164314Z`
- Candidate run：`selector_quality_repair__20260515T180157Z`
- Candidate manifest：`/app/runtime_data/stock_selection_lgbm_ranker/2026-05-16_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260516_020158.json`
- Readiness：`observe_or_blocked_by_pair_delta`
- 结论：不建议作为共享正式候选直接保留。stable 改善很大，但 explorer 前排和综合都显著变差。

| Trader | top10 baseline -> candidate | top10 delta | total baseline -> candidate | total delta |
|---|---:|---:|---:|---:|
| stable | -0.127418 -> 0.056697 | +0.184115 | -0.044422 -> 0.009583 | +0.054005 |
| trend | -0.091515 -> -0.087631 | +0.003884 | -0.028333 -> -0.027922 | +0.000411 |
| opportunistic | -0.039954 -> -0.023272 | +0.016682 | -0.010965 -> -0.008378 | +0.002588 |
| explorer | -0.049064 -> -0.075052 | -0.025988 | -0.008870 -> -0.018228 | -0.009358 |

## B：v10.2B structure

- Pair：`pair_20260516_v10_2b_structure_v1`
- Baseline run：`selector_quality_repair__20260515T191939Z`
- Candidate run：`selector_quality_repair__20260515T203719Z`
- Candidate manifest：`/app/runtime_data/stock_selection_lgbm_ranker/2026-05-16_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260516_043720.json`
- Readiness：`manual_adopt_candidate`
- 结论：建议保留为下一步主候选方向。四个 trader 前排真钱层全部改善；stable/trend 的综合改善最强，opportunistic/explorer 综合仍在噪声带但没有明显伤害。

| Trader | top10 baseline -> candidate | top10 delta | total baseline -> candidate | total delta |
|---|---:|---:|---:|---:|
| stable | -0.127418 -> -0.082520 | +0.044897 | -0.044422 -> -0.027779 | +0.016643 |
| trend | -0.091515 -> 0.041688 | +0.133203 | -0.028333 -> 0.013733 | +0.042066 |
| opportunistic | -0.040065 -> -0.027883 | +0.012182 | -0.011029 -> -0.010745 | +0.000284 |
| explorer | -0.049064 -> -0.039007 | +0.010056 | -0.008870 -> -0.008281 | +0.000588 |

## 下一步建议

- 推荐方案：围绕 B 做 v10.2B 复核，不要把 A 的热门强度字段并回共享候选。
- 验收重点：复核 B 的 feature importance、分 horizon 表现、以及 2026 近期窗口是否由少数日期驱动。
- 不建议：直接重跑 v10.1 或 A+B 综合；此前 v10.1 已显示“给更多高置信字段但交易更差”，本轮 A 也再次证明字段增加不等于收益增加。
