这次沿着 `rl\_training\_runtime.py` 往下查后，问题比之前更聚焦了。



先给最重要的结论：



\## 结论



\*\*你说的“RL 自身正式回测和高预算回测都不赚钱”，从当前代码看，不是一个模糊体感，而是被 runtime 明确用一套偏严格的评估链路判出来的。\*\*

而且这套链路不只是看收益，还会同时看：



\* `profitability\_mean`

\* `risk\_adjusted\_return\_mean`

\* `max\_drawdown\_mean`

\* `win\_rate\_mean / positive\_day\_rate\_mean`

\* `trade\_win\_rate\_mean`

\* `turnover\_cost\_ratio`

\* `quality\_gate`

\* `evidence\_gate`

\* `compare\_score`

\* `promotion\_decision`。



换句话说，\*\*RL 单体不赚钱，不是“最后团队融合后才看出来”，而是在单体 runtime 自己的正式评估阶段就已经被压住了。\*\*



\---



\# 一、RL 单体是怎么被判定“不赚钱”的



从 `run\_scheduled\_trader\_rl\_training\_job(...)` 看，正式链路大致是：



\### 1. 先 broad 训练



\* 用 broad universe 训练 `stage1`。



\### 2. 再 fine 训练



\* 再切到 fine candidate pool 训练 `stage2`。



\### 3. 然后做 eval



\* `eval\_episodes` 默认 6

\* 在 `holdout\_map\_effective` 或 `fine\_map\_effective` 上评估。



\### 4. eval 产出一大堆 metrics



`\_eval\_once()` 返回的关键指标包括：



\* `profitability\_mean`

\* `profitability\_after\_fee\_estimate`

\* `max\_drawdown\_mean`

\* `risk\_adjusted\_return\_mean`

\* `win\_rate\_mean`

\* `positive\_day\_rate\_mean`

\* `trade\_win\_rate\_mean`

\* `buy\_execution\_diagnostics`

\* `sell\_execution\_diagnostics`

\* `risk\_response\_diagnostics`

\* `cost\_diagnostics`

\* `action\_diagnostics`。



\### 5. 然后过 quality gate



当前 runtime 里硬编码的最小门槛是：



\* `\_MIN\_PROFITABILITY = 0.001`

\* `\_MIN\_WIN\_RATE = 0.01`



也就是至少：



\* 盈利大于 0.1%

\* 胜率大于 1%



过不了就 `quality\_gate\_passed = False`。



\### 6. 再过 compare / promotion



接着会把 eval summary 做成 `challenger\_compare\_summary`，再算 `compare\_score`，再和 incumbent 比，最后给出：



\* `promote`

\* `keep\_incumbent`

\* 或其他决策。



所以现在可以明确：



> \*\*RL 单体正式回测不赚钱，是 runtime 自己就有一条严格的、结构化的判定链，不是你主观觉得差。\*\*



\---



\# 二、我现在更怀疑的根因：不是一处，而是 4 处叠加



看完这个 runtime 后，我觉得最危险的不是某一个 bug，而是\*\*多处设计一起把 RL 单体学坏或压平了\*\*。



\---



\## 1）评估口径本身很苛刻，而且不只看收益



runtime 不是简单看 `profitability\_mean > 0` 就算行。

它还会把：



\* 风险收益比

\* 最大回撤

\* 正收益率

\* trade win rate

\* turnover cost



一起打成 `compare\_score`。



这意味着一个策略就算有点盈利，也可能因为：



\* 回撤差

\* 手续费高

\* 换手太大

\* trade win rate 难看



而被判成不值得保留。



这件事本身不是坏事。

但它说明：



\*\*你当前 RL 单体不过关，不一定只是“没赚钱”，也可能是“赚得太脏”。\*\*



\---



\## 2）环境真实度太高，RL 本体难学



这次我更确定这一点。



`rl\_training\_runtime.py` 不只是包装训练流程，它里面内嵌的环境已经很重了，尤其 seat env：



\* 多 symbol

\* 当前持仓状态

\* 卖出优先级

\* T+1

\* tradability 检查

\* 停牌/涨跌停 snapshot

\* A 股买入整手 100 股

\* buy reallocation

\* cash reserve

\* risk pressure summary

\* stop\_loss / take\_profit 风险压力

\* reward 里再叠 turnover / invalid action / risk pressure shaping。



这其实已经不是一个“简单 RL 环境”，而是一个\*\*接近实盘约束的大环境\*\*。



这对真实交易是对的。

但对 RL 学习难度来说，就是非常重的负担。



所以这里有一个很现实的判断：



> \*\*如果 base alpha 不够强、reward 不够准、动作不够好表达，这样的环境很容易直接把 RL 学成平庸甚至无效策略。\*\*



\---



\## 3）你的 runtime 已经在主动怀疑“动作塌缩”



这一点特别关键。



`\_eval\_once()` 里专门做了 `action\_diagnostics`，会统计：



\* `action\_counts`

\* `action\_rates`

\* `hold\_collapse\_suspected`

\* `action\_collapse\_suspected`

\* `action\_collapse\_action`

\* 甚至还有 bucket action usage / continuous action usage。



这说明作者自己都很清楚一个危险：



> \*\*RL 可能学成几乎只输出某一种动作。\*\*



尤其 runtime 里明写了：



\* `hold\_collapse\_suspected: hold\_rate >= 0.98`

\* `action\_collapse\_suspected: max\_rate >= 0.98`。



也就是说，系统已经在防：



\* 几乎全 hold

\* 几乎全 buy

\* 几乎全 sell



这和你当前“训出来不赚钱”的现象非常一致。

我现在高度怀疑至少一部分 trader 的 RL 策略，出现了某种程度的\*\*动作塌缩或准塌缩\*\*。



\---



\## 4）reward 不是只看赚钱，还在强烈惩罚“执行不漂亮”



runtime 传给环境的 reward 参数包括：



\* `reward\_mode`

\* `turnover\_penalty\_coef`

\* `invalid\_action\_penalty`

\* `risk\_pressure\_reward\_scale`。



而且 formal 模式下，`risk\_pressure\_reward\_scale` 还有 cap。



这说明当前 reward 设计是典型的：



\*\*“想让它赚钱，同时又不要太丑、不要太危险、不要乱动。”\*\*



问题是：



> 如果 base alpha 不够强，这种 reward 很容易把 RL 训练成“保守但没 edge”的策略。



所以我现在更明确地认为：



\*\*你现在 RL 单体不赚钱，很可能不是训练没跑起来，而是 reward + 环境 +动作表达一起把它导向了过于保守/塌缩/低 edge 的局部最优。\*\*



\---



\# 三、这次最关键的新发现：runtime 自己已经在暴露“RL 为什么不赚钱”的证据



这很重要，因为意味着你后面不需要纯靠猜。



我现在看到 runtime 已经会落很多非常有用的事实型诊断：



\## 1. `action\_diagnostics`



你可以直接看：



\* hold 比例是不是接近 98%

\* buy/sell 比例是否失衡

\* 是否几乎只输出一种动作

\* symbol touched vs symbol traded。



\## 2. `trade\_execution`



你可以看：



\* buy attempts / executed / blocked

\* sell attempts / executed / blocked

\* block reasons 是什么。



这能回答：

\*\*是模型不想交易，还是想交易但被规则挡住。\*\*



\## 3. `buy\_execution\_diagnostics`



你可以看：



\* partial fill

\* zero fill

\* lot size blocked

\* fill ratio。



这能回答：

\*\*是 A 股执行约束把它搞坏了，还是策略本身就差。\*\*



\## 4. `sell\_execution\_diagnostics`



你可以看：



\* stop\_loss / take\_profit / rebalance 的卖出分布

\* trade\_win\_rate

\* realized\_pnl\_ratio\_mean。



这能回答：

\*\*卖出逻辑有没有实质改善。\*\*



\## 5. `risk\_response\_diagnostics`



你可以看：



\* stop\_loss seen count

\* de-risking count

\* adding\_risk count

\* avg\_de\_risk\_ratio。



这能回答：

\*\*当风险信号出现时，RL 是在减风险，还是还在加风险。\*\*



\## 6. `cost\_diagnostics`



它不仅算了 fee，还会估：



\* `estimated\_fees\_ratio\_of\_notional`

\* `estimated\_fee\_impact\_on\_profitability`

\* `profitability\_after\_fee\_estimate`。



这能回答：

\*\*是策略本身没 edge，还是 edge 被费用吃没。\*\*



这非常关键。

也就是说，你现在不是没工具，而是工具已经在代码里，只是你需要按这些诊断去读。



\---



\# 四、我现在对“RL 为什么不赚钱”的概率排序



结合这次查到的 runtime，我会把可能性排序更新成这样：



\## 第一嫌疑：动作塌缩或近塌缩



证据：

runtime 专门做了 `hold\_collapse\_suspected` / `action\_collapse\_suspected`。



这说明这是高发问题。

如果你的正式回测里：



\* hold\_rate 超高

\* 或某一动作占比接近 98%



那 RL 不赚钱就很好理解了。



\## 第二嫌疑：策略有动作，但执行失败过多



证据：

runtime 记录了大量 `blocked` / `lot\_size\_blocked` / `zero\_fill` / `invalid\_action`。



这会出现一种情况：



\* 策略表面上很积极

\* 实际真正成交很少

\* 收益自然起不来



\## 第三嫌疑：手续费/换手把 edge 吃掉



证据：

runtime 明确估算了 fee impact。



所以如果：



\* profitability\_mean 勉强正

\* profitability\_after\_fee\_estimate 变差甚至转负



那说明不是没有 alpha，而是 alpha 太薄。



\## 第四嫌疑：reward 把策略推向“稳但不赚”



证据：

reward\_mode + invalid action penalty + turnover penalty + risk pressure shaping 全都叠上了。



这很可能导致：



\* 风险动作看起来漂亮

\* 但总收益不行



\---



\# 五、所以你现在最该做的，不是改路线 A，而是抓三类具体证据



如果让我现在给你最有价值的调研方向，不是继续泛泛分析，而是直接盯这三类结果：



\## 1. 动作分布证据



看每个 trader 的：



\* `action\_rates`

\* `hold\_collapse\_suspected`

\* `action\_collapse\_action`

\* `bucket\_action\_usage` 或 `continuous\_action\_usage`。



这是第一优先级。

因为如果动作已经塌了，后面别的都不用谈。



\## 2. 成交执行证据



看：



\* `buy\_execution\_diagnostics`

\* `trade\_execution`

\* `lot\_size\_blocked`

\* `fill\_ratio\_total`

\* `blocked reasons`。



这是第二优先级。

因为这能区分：



\* 是策略错

\* 还是表达和执行之间断层



\## 3. 净收益证据



看：



\* `profitability\_mean`

\* `profitability\_after\_fee\_estimate`

\* `turnover\_cost\_ratio`

\* `trade\_win\_rate\_mean`。



这是第三优先级。

因为这能区分：



\* 策略根本没 edge

\* 还是 edge 太薄被成本吃掉



\---



\# 六、我现在对你项目的最新判断



经过这轮 deeper 查，我会把当前根因总结成一句话：



> \*\*你的 RL 单体问题，已经不是“训练有没有接到生产”或“team 是否稀释收益”的层面，而是 runtime 自己就在用一套相当真实、相当严格的环境和评估链路，测出了 RL policy 本体缺乏稳定可保留的 edge。\*\*



更进一步说：



\* \*\*路线 A 我仍然认同\*\*

\* \*\*外层 Bayes/Kelly 也不是当前第一嫌疑\*\*

\* \*\*当前第一问题，是 RL 本体 policy 在正式评估里就没有通过“赚钱且不太脏”的门槛\*\*



\---



\# 七、下一步我建议最值得做什么



这一步最值钱的，不是再看更多架构文件，而是：



\*\*直接去抓某次具体 RL run 的 manifest / eval diagnostics，按真实结果做“尸检”。\*\*





