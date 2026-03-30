# market12 因子研究报告

- 生成时间（北京时间）：`2026-03-30T10:07:23+08:00`
- 研究范围：`market12_factor_probe`
- 特征口径：`index_core_v2`
- 指数：`000001.SH`
- 日期范围：`2022-11-16 -> 2026-03-27`
- 推荐候选：`volume_ratio, volatility_percentile, volatility_trend, volume_trend`

## 排名

- `1. volume_ratio`：score=`1.609252`，冗余惩罚=`0.2166`，样本数=`795`
  - `forward_return_5d`：spread=`-2.029410`，corr=`-0.1323`，top=`0.003887`，bottom=`2.033297`
  - `forward_return_10d`：spread=`-2.040267`，corr=`-0.1325`，top=`0.005020`，bottom=`2.045287`
  - `forward_return_20d`：spread=`-2.092853`，corr=`-0.1325`，top=`0.014931`，bottom=`2.107784`
- `2. volatility_percentile`：score=`1.471323`，冗余惩罚=`0.2700`，样本数=`795`
  - `forward_return_5d`：spread=`-2.002524`，corr=`-0.0511`，top=`0.006146`，bottom=`2.008670`
  - `forward_return_10d`：spread=`-2.004628`，corr=`-0.0513`，top=`0.007587`，bottom=`2.012215`
  - `forward_return_20d`：spread=`-2.039133`，corr=`-0.0516`，top=`0.014558`，bottom=`2.053691`
- `3. volatility_trend`：score=`0.010767`，冗余惩罚=`0.0505`，样本数=`794`
  - `forward_return_5d`：spread=`0.012750`，corr=`-0.0005`，top=`0.004409`，bottom=`-0.008341`
  - `forward_return_10d`：spread=`0.010192`，corr=`-0.0006`，top=`0.006346`，bottom=`-0.003846`
  - `forward_return_20d`：spread=`0.011079`，corr=`-0.0006`，top=`0.010998`，bottom=`-0.000081`
- `4. volume_trend`：score=`0.009579`，冗余惩罚=`0.1795`，样本数=`795`
  - `forward_return_5d`：spread=`0.003012`，corr=`-0.0033`，top=`0.005903`，bottom=`0.002890`
  - `forward_return_10d`：spread=`0.009314`，corr=`-0.0030`，top=`0.009540`，bottom=`0.000226`
  - `forward_return_20d`：spread=`0.022695`，corr=`-0.0027`，top=`0.019250`，bottom=`-0.003445`
- `5. price_volume_correlation`：score=`0.008084`，冗余惩罚=`0.0692`，样本数=`795`
  - `forward_return_5d`：spread=`-0.007751`，corr=`-0.0231`，top=`-0.001650`，bottom=`0.006101`
  - `forward_return_10d`：spread=`-0.012327`，corr=`-0.0232`，top=`-0.003615`，bottom=`0.008712`
  - `forward_return_20d`：spread=`-0.005978`，corr=`-0.0231`，top=`-0.000210`，bottom=`0.005768`

