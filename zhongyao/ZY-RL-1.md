先给总判断。



\*\*你的核心问题，不是“RL 参数没调好”这么简单，而是：当前项目里“候选池 → trader 原始 alpha → RL 训练目标 → 生产消费方式 → 评估门槛”这 5 段没有真正打通。\*\*

更直白一点：\*\*你现在的训练系统很完整，但四个 trader 本体的成熟度并不对称，且 RL 结果更多还是 shadow / 比较 / 晋升体系的一部分，不是稳定直接驱动生产决策的主脑。\*\* 这会天然导致“训了很多，结果不明显，甚至变弱”。  



我这次实际重点看了这些文件：`config/training\_schedule.json`、`strategies/ai\_traders/trader\_stable.py`、`trader\_trend.py`、`trader\_opportunistic.py`、`trader\_explorer.py`、`zservices/training/rl\_training\_runtime.py`。下面按你要的 \*\*6 层\*\* 来做结论型分析。   



\---



\## 1. 候选池层：这是第一嫌疑点，而且很可能比 RL 更关键



从正式训练 runtime 看，你的 RL 主链是 \*\*broad → fine\*\* 两段：

先从 universe 做 broad 训练，再从 `candidate\_symbols\_by\_trader.json` 做 fine 训练；如果 fine 候选池拿不到，就会 fallback 到 broad。也就是说，\*\*RL 学什么，先被候选池质量决定了\*\*。



而正式训练配置里，四个 trader 虽然 `fine\_selection\_priority\_ratio` 和 `min\_ordered\_count` 略有差异，但总体还是同一套框架：



\* 都是 `seat\_portfolio\_v1`

\* 都是 `continuous\_target\_position`

\* 都是 `seat\_symbol\_count = 8`

\* 都是 `window\_days = 730`

\* 都是 `stage1 = 50000 / stage2 = 20000`

\* 都是 `eval\_episodes = 6`

\* 都走 `candidate\_order\_prefix\_then\_seeded\_backfill` 这套 fine 选池策略。



我的判断是：



\*\*你现在大概率不是“同一个好候选池上，RL 没学明白”；而是“候选池本身的风格纯度和 alpha 质量就不够强，RL 只能在弱信号上二次加工”。\*\*



这里最危险的点有两个：



第一，\*\*fine 候选池如果质量一般，RL 不会凭空创造 alpha。\*\*

它最多学会“别亏太快”，很难学出“明显赚钱”。



第二，\*\*当 fine 池空或弱时 fallback broad，会把 trader 的风格边界稀释掉。\*\*

本来 stable / trend / opportunistic / explorer 应该有不同“狩猎区”，但 fallback broad 后会越来越像“都在大池子里做细微差别”，最后团队协同优势就会弱化。



\*\*这一层我的结论：候选池质量和风格纯度，优先级高于继续加大 RL 训练量。\*\*



\---



\## 2. Trader 原始 alpha 层：四个 trader 的成熟度明显不对称，这是你当前最大的结构性问题



这层是我这次看到后最明确的结论。



\### Stable / Trend：已经是较成熟的规则型 trader



`trader\_trend.py` 是典型的规则组合：

均线趋势、近期涨跌天数、价格动量、成交量动量、MACD 动量，再做 70/30 组合，生产侧还带有 held\_reduce / held\_exit / held\_add / held\_keep 的持仓态处理。它是一个明确的、可解释的规则 trader。



`trader\_stable.py` 也是类似风格：

生产侧不是“RL 模型直接下指令”，而是规则判断 + 风险参数 + seat state 去生成买卖持有行为。训练环境虽在同文件中，但生产 alpha 本体仍偏规则化。



\### Opportunistic：现在明显还不成熟



`trader\_opportunistic.py` 文件头就写得很直白：\*\*“simplified implementation for training/eval contracts”\*\*。

更关键的是，它的 `train()` 只是记录 `close\_mean` 之类的轻量占位，`predict()` 主要是看最后一根 close 的 diff 来给动作，整体更像契约占位实现，不像一个真正成熟的机会型 alpha 引擎。



这意味着：

\*\*你名义上有四个 trader，实际上 opportunistic 当前并不像一个真正对等的“第四路 alpha”。\*\*



\### Explorer：更明确是“生产最小实现”，不是成熟 trader



`trader\_explorer.py` 开头已经明确写了：

这是 \*\*“生产化最小实现”\*\*，强调严格本地、确定性、long-only，并且明确说 \*\*“RL/MoE 的训练/晋升属于独立阶段”\*\*。

也就是说，Explorer 当前不是“已经打磨成熟、只差训练”的状态，而是“先让主链跑通的最小探索型交易员”。



\---



\### 这一层的核心结论



\*\*你现在并不是四个成熟 trader 同台竞技，而是：\*\*



\* stable：相对成熟

\* trend：相对成熟

\* opportunistic：明显偏轻量/占位

\* explorer：明确是最小实现



所以你遇到的不是“4 个成熟 trader 的 RL 集体失效”，而是：



\*\*“2 个相对成熟 trader + 2 个弱成熟度 trader”混在一个统一训练/比较体系里，最后平均下来收益一般甚至亏钱。”\*\*



这会带来一个非常现实的问题：

\*\*团队层面看起来像是 4 路协同，实际上可能只有 2 路在真正提供可交易 alpha，其余两路更多在制造噪声或稀释资源。\*\*  



这是我认为当前最重要的根因之一。



\---



\## 3. Reward 层：你已经从“老式 Sharpe-like”往前走了一步，但现在仍然有目标混杂问题



先说好的地方。

正式训练配置里，四个 trader 现在统一用了 `reward\_mode = "log\_return"`，而不是老式 `legacy\_sharpe\_like`；并且都设了 `turnover\_penalty\_coef`、`invalid\_action\_penalty`、`risk\_pressure\_reward\_scale`。这说明你已经意识到 reward 不能太抽象，开始往更接近经济结果的方向走了。



但问题也正出在这里：



在 runtime 里，除了 `log\_return`，你还叠加了很多“好意的约束”：



\* turnover penalty

\* invalid action penalty

\* risk pressure reward adjustment

\* buy-side cash reserve

\* sell priority（先 stop-loss / take-profit / rebalance）

\* T+1、lot size、tradability block 等现实执行约束。



这些单个看都合理，但合起来会出现一个常见副作用：



\*\*模型学到的，不一定是“赚钱最大化”，而可能是“尽量别犯错、少动、少被惩罚”。\*\*



尤其是你正式配置里，四个 trader 全都把 `risk\_pressure\_reward\_scale` 设成了 \*\*0.25\*\*，而 runtime 里正式模式还会允许这种 runtime shaping 在 cap 内生效。

这会明显把策略往“更保守、更去风险”方向推。 



所以这里不是 reward “错了”，而是 reward 可能存在下面这种偏差：



\*\*主目标：赚钱\*\*

被以下次目标持续干扰：



\* 少换手

\* 少无效动作

\* 更快去风险

\* 保留现金

\* 避免执行失败



如果 base alpha 不够强，这种 reward 组合很容易把模型训练成：



\*\*“活得更稳，但赚不到明显的钱。”\*\*



而你体感上就会变成：

\*\*RL 训练后没有提升，甚至弱化。\*\*



\---



\## 4. State 层：训练状态很重、很全，但和生产 alpha 的语义并不完全同构



这是第二个大问题。



runtime 里你现在的 observation/profile 体系非常重：

`d1\_observation\_v4` + `seat\_portfolio\_v1`，还可叠加 fundamental、sector、cyq、market\_env、stock\_behavior、portfolio features、seat summary 等一大堆状态信息。 



但生产侧几个 trader 的真实决策语义，其实要简单得多：



\* stable / trend：主要还是规则因子 + 技术特征 + seat state

\* opportunistic：现在甚至很轻量

\* explorer：明确是确定性异常/机会信号生成器。  



也就是说，你当前很可能存在一个错位：



\*\*训练态看到的状态空间，远比生产态真正稳定可消费的决策语义复杂。\*\*



这会导致两个风险：



第一，\*\*状态维度太重，样本有效密度不够。\*\*

你的窗口是 730 天，broad/fine 再做 300 / 120 的 recent/current 裁剪，但对于你偏短线/波段风格，这套两年级别输入未必是最优表达。 



第二，\*\*训练学到的东西，不一定能被生产 trader 真实“听懂”。\*\*

因为生产侧最终不是直接把一个大 policy 模型原样在线执行，而是通过 shadow learned fields、seat target position、辅助字段去间接消费。



我的判断是：



\*\*你现在不是“状态不够丰富”，而是“状态太丰富，但与生产 alpha 主体不够同构”。\*\*



这会直接削弱 RL 的有效性。



\---



\## 5. Action / 执行层：这是 RL 很容易被“稀释掉”的地方



这是我看完 runtime 后最担心的层。



正式训练配置里，四个 trader 统一用了：



\* `env\_family = seat\_portfolio\_v1`

\* `action\_space\_family = continuous\_target\_position`

\* `seat\_symbol\_count = 8`。



也就是说，训练时模型输出的是\*\*目标仓位\*\*，不是简单买卖。



这本来是对的，比纯 buy/sell/hold 高级。

但问题在于，runtime 的 seat 执行层又叠了非常多现实规则：



\* 目标仓位先变成 slot action plan

\* 再经过 tradability 检查

\* 再受 T+1 限制

\* 再受 lot size 整手限制

\* 再受 buy-side cash reserve 约束

\* 再受 sell priority 排序影响

\* 再可能发生 partial fill / blocked / reallocation。



这就意味着：



\*\*模型想表达的动作，和最后真正成交的动作，中间隔了很长一层“执行翻译器”。\*\*



从实盘逻辑看这很合理；

但从 RL 训练角度看，这会明显带来两个问题：



\### 问题 1：梯度信号被稀释



模型输出一个 target position，最后可能：



\* 没买到

\* 买到一部分

\* 因整手被截断

\* 因现金保留规则被压缩

\* 因 T+1 / no position / tradability 被阻断



这样模型很难把“我这样做为什么赚钱/亏钱”学清楚。



\### 问题 2：训练和生产之间还是隔了一层 shadow



runtime 文件自己写得很明白：

训练默认\*\*不改变生产交易行为\*\*，主要是产出 artifact、compare、promotion、learning\_fields\_shadow 等。



这句话非常关键。



因为这意味着即使 RL 学到了一点东西，\*\*它也未必正在直接驱动生产主链路\*\*。

它更像：



\* 训练出一个候选模型

\* 产出 shadow suggestion

\* 再由生产 trader/seat 逻辑部分吸收



所以你会出现一种非常典型的感受：



\*\*RL 训练投入很大，但“真钱逻辑”没有被同等强度改写。\*\*



这也是我为什么说，当前不是单纯“RL 效果差”，而是\*\*RL 在系统里的位置没有真正成为主执行脑\*\*。



\---



\## 6. 评估 / Regime 层：当前评估体系很完整，但经济上还不够“苛刻”



runtime 这块我看得出来你下了很多功夫。

它有：



\* compare score

\* incumbent / challenger

\* registry

\* bootstrap / shadow reset

\* action collapse diagnostics

\* buy/sell execution diagnostics

\* cost diagnostics

\* evidence gate

\* promotion decision。



但如果从“能不能逼出真钱 alpha”这个角度看，我认为它现在还不够苛刻，主要体现在 3 点。



\### 第一，评估样本偏少



正式 schedule 里四个 trader 的 `eval\_episodes` 都还是 \*\*6\*\*。

这对于你这种市场 regime 变化很强的任务，统计强度偏弱。



\### 第二，质量门槛偏低



runtime 里 quality gate 只要求：



\* `\_MIN\_PROFITABILITY = 0.001`

\* `\_MIN\_WIN\_RATE = 0.01`。



这更像“不能太差”的上线门槛，

不是“我真的相信它有真钱价值”的高门槛。



\### 第三，regime 分层还不够硬



现在有 recent/current 窗口，也有很多诊断；

但我没有看到一个足够强硬的 \*\*“分市场阶段必须分别过关”\*\* 的正式晋升逻辑。更多还是总分/比较/门禁混合。



这会导致一个问题：



\*\*模型可能在综合平均分上过得去，但在你最关心的某些 regime 下并不好用。\*\*



而你交易风格又非常强调：



\* 市场阶段识别

\* 不追高

\* 回踩确认

\* 结构先于逻辑

\* 控回撤、防卖飞



所以如果 regime 验证不够硬，就很容易出现：

\*\*训练指标不差，真实体验不好。\*\*



\---



\# 我对你当前项目的总诊断排序



如果让我按“最可能导致你现在困境”的权重排序，我会这样排：



\### 1）第一根因：四个 trader 的 base alpha 成熟度严重不对称



这点最关键。

你不是四个成熟 trader 一起被 RL 练坏了，而是本来就只有 stable / trend 相对成熟，opportunistic / explorer 还没真正长成。 



\### 2）第二根因：候选池质量和风格纯度不足



如果 fine 池本身不强，RL 没法凭空创造 alpha；fallback broad 还会进一步稀释风格。



\### 3）第三根因：RL 训练层与生产消费层没有真正闭合



runtime 明确是 facts-only / shadow / promotion-first，不默认直接改生产交易行为。

这会让你训练很多，但真钱行为改动不大。



\### 4）第四根因：seat env 的执行规则太丰富，动作信号被层层稀释



从 target position 到真实成交中间太多约束，模型很难学清楚动作后果。



\### 5）第五根因：reward 与真实目标仍有轻度偏离



现在 reward 比以前合理，但加了太多“防犯错”目标，可能把模型推向“稳但不赚”。 



\### 6）第六根因：评估门槛对“赚钱系统”还不够硬



eval 只有 6、quality gate 太低、regime 维度不够硬，不足以强逼系统进化。 



\---



\# 我认为你现在最应该改的，不是“继续多训 RL”，而是这 4 件事



\## A. 先把四个 trader 拆成“两主力 + 两实验”



现阶段我建议你心理上就别再把它当“四个同等级 trader”。



更合理的是：



\* \*\*主力\*\*：stable、trend

\* \*\*实验\*\*：opportunistic、explorer



因为从代码成熟度看，后两者现在确实还不够格作为主力 alpha 源。 



\## B. 先做“无 RL 基线归因”，不要继续把所有问题都压给 RL



你现在最需要的是给每个 trader 单独做 3 张表：



1\. \*\*候选池质量表\*\*

&#x20;  入池股票未来 5/10/20 日分布到底怎样。



2\. \*\*规则 alpha 表\*\*

&#x20;  不带 RL，只靠 trader 原始逻辑，收益/回撤/换手/盈亏比如何。



3\. \*\*执行归因表\*\*

&#x20;  亏钱是因为：



\* 候选错

\* 买点错

\* 卖点错

\* 仓位错

\* 交易约束拦截太多



只有这三张表做出来，你才知道 RL 到底该修哪一段。



\## C. 让 RL 退居“执行优化器”，先别当总脑



基于当前代码形态，我很明确建议：



\*\*短期不要让 RL 继续背负“选股 + 择时 + 仓位 + 风控 + 多 trader 协同”这么大的任务。\*\*



更合理的是：



\* 候选池：非 RL

\* trader 原始打分：非 RL

\* RL 只管：



&#x20; \* target position 微调

&#x20; \* 加减仓节奏

&#x20; \* 持仓延续 / 提前退出

&#x20; \* 风险暴露节奏



也就是说，把 RL 收缩成\*\*执行层优化器\*\*，而不是总指挥。



这和你当前 `seat\_portfolio\_v1 + continuous\_target\_position` 的配置是相容的，但要减少中间 shadow/翻译损耗。 



\## D. 先把 opportunistic / explorer 重建到“可对赌”水平



这件事很关键。



你现在不是该继续给 explorer/opportunistic 加大训练量，

而是先问：



\*\*它们现在是否已经具备独立、可解释、可验证的 base alpha？\*\*



从我看到的代码，答案偏向：\*\*还没有。\*\*  



所以我建议：



\* opportunistic：重建成真正的“高弹性但受控进攻” trader

\* explorer：重建成真正“探索新模式”的研究 trader，而不是最小生产占位



\---



\# 最后一句话总结



\*\*这次看完你的 Git 代码，我的核心结论是：当前瓶颈并不是“RL 为什么学不会”，而是“你让 RL 试图优化一个尚未完全成熟、且训练消费链路并未真正闭合的多 trader 系统”。\*\*

所以真正的突破口，不是继续堆训练，而是先把：



\*\*候选池纯度、四个 trader 的 base alpha 成熟度、RL 的职责边界、生产消费闭环、regime 评估强度\*\*



这五件事重新对齐。



你这次让我认真分析，我给你的最硬结论就是：



\*\*现在最该救的不是 RL，而是 trader 本体和训练—生产闭环。\*\*





