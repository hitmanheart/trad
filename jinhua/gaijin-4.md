云端复盘归因层，涉及到外部。输出什么给云端，云端反馈什么（提示词控制？），拿回来的数据，如何用都需要想好



对，这一层不能随便接。

你提的问题非常关键，真正难点不只是“能不能调云端”，而是这 4 件事必须先设计清楚：



1\. \*\*本地到底发什么给云端\*\*

2\. \*\*云端被要求产出什么，不允许乱说什么\*\*

3\. \*\*拿回来的内容哪些只读，哪些可以写回系统\*\*

4\. \*\*如何防止云端把你系统带偏\*\*



结合你当前项目，我建议把“云端复盘归因层”设计成一个\*\*严格受控的只读分析器\*\*，不要一开始让它直接改权重、改计划、改配置。因为你当前项目的本地 SSOT、offline eval、promotion evidence 已经很强，云端最适合做的是\*\*解释、归因、压缩认知负担\*\*，而不是替你改系统。



我给你一套可落地的设计。



\---



\## 一、先定边界：云端复盘归因层的职责



它只做三件事：



\* 读取本地整理好的复盘包

\* 生成结构化归因结论

\* 产出“建议”，而不是直接执行变更



它\*\*不做\*\*这些事：



\* 不直接读你全库原始数据

\* 不直接改 trader 权重

\* 不直接改配置文件

\* 不直接晋升/淘汰模型

\* 不直接覆盖第二天计划



也就是说，它的定位是：



\*\*高级复盘分析顾问，而不是自动控制器\*\*



这点非常重要。



\---



\## 二、本地发给云端什么：不要发全量数据，只发“复盘案卷”



你最不应该做的是：



\* 把大量原始 K 线全发上去

\* 把整份 trading plan / offline eval / promotion evidence 原样拼接发上去

\* 让云端自己从海量 JSON 里找重点



这样成本高、噪音大、结果不稳定。



正确做法是：

本地先做一个 \*\*`review\_case\_pack`\*\*，发给云端的是这个“案卷”。



\### 这个案卷建议分 7 个区块



\### 1. case\_meta



标识这次复盘对象是谁。



例如：



\* `as\_of\_date`

\* `next\_trade\_date`

\* `window\_end`

\* `plan\_run\_id`

\* `offline\_eval\_run\_id`

\* `promotion\_evidence\_run\_id`

\* `review\_scope`（default / trader / whole\_team）



作用：让云端知道它在复盘哪一天、哪次计划、哪份评估。



\---



\### 2. market\_plan\_summary



把“当时系统怎么看市场”压成短摘要。



建议包括：



\* 市场阶段判断

\* 主线/次主线判断

\* team arbitration 的核心偏向

\* 当时 market\_env 的 headline facts

\* 当时最大风险提示



这部分很多内容可从现有 plan diagnostics 和 market env evidence 里提出来。`trading\_plan\_generation\_service.py` 已经围绕 market env、team signals、position sizing、team diagnostics 组织计划，所以这类摘要本地完全能整理出来。



\---



\### 3. selected\_targets\_summary



把“计划里实际最看好的票”整理出来。



每只票建议给：



\* `symbol`

\* `owner\_trader`

\* `score/priority`

\* `signal\_action`

\* `target\_position`

\* `reasoning\_summary`（本地尽量短）

\* `entry\_guard\_summary`

\* `exit\_guard\_summary`



只保留前 1–3 只核心票，别发太多。



\---



\### 4. realized\_outcome\_summary



把复盘结果压成可比较的结果事实。



建议包括：



\* 次日收益

\* 3日收益

\* 5日收益

\* 最大回撤

\* 是否触发买点

\* 是否触发失效条件

\* 是否跑赢 equal weight

\* 是否跑赢当前 baseline

\* 是否出现明显偏离预期



这部分很多内容本地 offline eval 已经在做，只是需要按“单次复盘案卷”的口径提炼。`trading\_plan\_offline\_evaluation\_service.py` 已经是基于本地 plan 的可回放评估服务，还会抽出执行与拒单等摘要。



\---



\### 5. execution\_and\_constraint\_summary



这是很关键的一块，专门告诉云端：



“这次不好，不一定是判断错，也可能是执行约束导致的。”



建议包括：



\* 订单是否真正生成

\* 显式卖出是否落单

\* 减仓是否落单

\* 是否因为 T+1 / 资金不足 / 一手约束 / 涨跌停导致受限

\* team seat budget 是否限制了 trader

\* team exposure 是否导致拥挤约束



你现有 offline eval 和 promotion evidence 里已经有大量这类字段，本地提炼后喂给云端，会大幅降低它瞎归因的概率。



\---



\### 6. governance\_summary



告诉云端，本地治理层最后怎么判断这件事。



建议包括：



\* profitability\_gate\_status

\* execution\_sanity\_status

\* recommendation.decision

\* recommendation.reason

\* blockers

\* held\_add gate 状态（如 relevant）



这块来自 `promotion\_evidence\_service.py` 最合适。因为这个模块明确就是把 offline eval 转成“建议级证据”，而不是自动改生产行为。



\---



\### 7. local\_hypothesis\_candidates



这块是本地先给云端几个候选解释，不是让它盲猜。



例如：



\* `market\_regime\_mismatch`

\* `mainline\_continuation\_failed`

\* `target\_selection\_bias`

\* `execution\_constraint\_distortion`

\* `seat\_budget\_overconstrained`

\* `risk\_gate\_overblocking`

\* `signal\_quality\_insufficient`



这些只是候选标签，不是结论。

这样做的目的是把云端思考范围约束在你关心的问题空间里。



\---



\## 三、云端要反馈什么：必须是结构化输出，不要只要一段作文



你如果只让云端“帮我复盘”，结果会飘。

一定要要求\*\*固定 JSON 输出\*\*，而且字段语义写死。



我建议云端返回 5 类结果。



\### 1. root\_cause\_assessment



这是主结论。



建议格式：



\* `primary\_cause`

\* `secondary\_causes`

\* `confidence`

\* `evidence\_used`



其中 `primary\_cause` 只能从固定枚举里选，比如：



\* `market\_judgement\_error`

\* `mainline\_judgement\_error`

\* `target\_selection\_error`

\* `execution\_constraint\_issue`

\* `position\_sizing\_issue`

\* `exit\_logic\_issue`

\* `not\_enough\_evidence`

\* `outcome\_within\_expected\_variance`



这样就不会每次发明一套新说法。



\---



\### 2. attribution\_breakdown



让云端分配权重，但这个权重只用于解释，不直接驱动系统。



例如：



\* `market\_factor`: 0.35

\* `selection\_factor`: 0.30

\* `execution\_factor`: 0.20

\* `sizing\_factor`: 0.10

\* `randomness\_factor`: 0.05



总和 1.0。



这非常有用，因为你以后可以统计：



\* 最近错误更多来自市场判断，还是来自个股选择

\* 最近是不是执行约束问题被高估成模型问题



\---



\### 3. reusable\_lessons



让云端提炼“可复用经验”，但每条必须结构化。



例如每条 lesson 包含：



\* `lesson\_id`

\* `lesson\_text`

\* `scope`

\* `applicable\_when`

\* `do\_not\_apply\_when`

\* `severity`

\* `suggested\_memory\_bucket`



这决定了后面怎么写入 pattern memory。



\---



\### 4. next\_cycle\_adjustments



这是最关键的落地字段，但只允许给“建议”，不允许直接改系统。



例如：



\* `trader\_weight\_adjustment\_suggestion`

\* `market\_regime\_caution\_suggestion`

\* `selection\_filter\_adjustment\_suggestion`

\* `execution\_review\_suggestion`



每条建议都要包括：



\* `type`

\* `target`

\* `direction`

\* `reason`

\* `apply\_mode`



其中 `apply\_mode` 只能是：



\* `observe\_only`

\* `manual\_review\_required`



一开始不要出现 `auto\_apply`。



\---



\### 5. narrative\_summary



最后给你一段人类可读总结。



作用只是方便你看，不作为系统写回的唯一依据。



\---



\## 四、提示词怎么控：一定要让云端“像法官一样只看案卷，不许自己查案”



这个提示词思路很关键。



\### 核心原则



\#### 1. 只许基于输入案卷判断



禁止引入输入中没有的外部事实和市场消息。



\#### 2. 不许替系统拍板改配置



只能给建议，不能输出“必须自动降权”这种命令式内容。



\#### 3. 必须区分“证据支持”与“推测”



让它显式标注：



\* 哪些结论直接被输入支持

\* 哪些只是合理推断

\* 哪些证据不足



\#### 4. 优先判断“是不是执行约束问题”



防止把订单没落地误判成模型判断错。



\#### 5. 必须允许“这次不该强行归因”



有时候结果只是随机波动，不要逼它每次都讲大道理。



\---



\## 五、拿回来的数据怎么用：分三级使用，不要一锅端



这是最关键的系统安全问题。



\### 第一级：只读展示层



直接用于：



\* 每日复盘页面

\* 周复盘摘要

\* 你个人阅读



这一层风险最低。



\---



\### 第二级：经验写回层



只把一部分字段写入 memory。



建议只写入：



\* `primary\_cause`

\* `secondary\_causes`

\* `reusable\_lessons`

\* `confidence`

\* `case\_id`



不要把 narrative 全文直接当记忆。



\#### 写回时再做一次本地过滤



例如：



\* 置信度低于 0.6 不写 pattern memory

\* `not\_enough\_evidence` 只写 case memory，不写 pattern memory

\* 同类 lesson 连续出现 3 次以上，再升级成强经验



\---



\### 第三级：策略影响层



这是最危险的一层，一开始要严格限制。



我建议前期只允许云端结论进入：



\* `manual\_review\_queue`

\* `observation\_flags`

\* `next\_day\_briefing\_cautions`



不允许直接进入：



\* 自动改权重

\* 自动改 trader 配置

\* 自动晋升/淘汰模型

\* 自动覆盖交易计划



也就是说，前期云端复盘结论最多只产生：

\*\*“观察标签”和“人工建议”\*\*



\---



\## 六、我建议你一开始把“云端反馈”拆成三种可用性等级



\### A 级：展示可用



可以直接展示给你看。



条件：



\* JSON 合法

\* 字段齐全



\### B 级：可写入 case memory



条件：



\* 主因明确

\* 证据引用完整

\* 置信度达标



\### C 级：可进入 pattern memory 候选



条件：



\* 不是单次偶然

\* lesson 可复用

\* 与历史 pattern 不冲突

\* 至少重复验证过



这样可以防止云端一句“像是市场判断错”就直接变成系统规则。



\---



\## 七、实际落地时，建议增加一个“本地二次审查器”



建议新增一个很小的模块：



\### `cloud\_review\_result\_guard.py`



它做这些事：



\* 校验返回 JSON 格式

\* 校验枚举值是否合法

\* 校验 attribution 权重和是否为 1

\* 校验是否存在未授权字段

\* 校验是否越权输出 `auto\_apply`

\* 校验 confidence 是否在范围内



如果不合法：



\* 标记为 `invalid\_cloud\_review\_result`

\* 不写 memory

\* 只保留原始返回文本供排查



这个模块非常必要。



\---



\## 八、按你当前项目，我建议第一版先只做这条闭环



\### 本地



`review\_case\_pack\_service.py`

生成 `review\_case\_pack.json`



\### 云端



`cloud\_review\_reasoning\_service.py`

输入 pack，输出 `cloud\_review\_result.json`



\### 本地守卫



`cloud\_review\_result\_guard.py`

审查结果



\### 本地写回



`review\_memory\_service.py`

只写 case memory 和少量 pattern candidate



这就够了。



\---



\## 九、我建议的第一版 JSON 形状



\### 发给云端的输入



顶层建议：



\* `case\_meta`

\* `market\_plan\_summary`

\* `selected\_targets\_summary`

\* `realized\_outcome\_summary`

\* `execution\_and\_constraint\_summary`

\* `governance\_summary`

\* `local\_hypothesis\_candidates`



\### 云端返回



顶层建议：



\* `root\_cause\_assessment`

\* `attribution\_breakdown`

\* `reusable\_lessons`

\* `next\_cycle\_adjustments`

\* `narrative\_summary`



结构尽量小，字段尽量固定。



\---



\## 十、最终原则



我替你压缩成一句话：



\*\*云端不是来替你系统做决定的，而是来把你本地已经很强的事实层，转译成更高质量的归因和经验。\*\*



这套设计里：



\* 本地负责真相

\* 云端负责解释

\* 本地再负责筛选和写回



这样最稳，也最适合你当前项目。



下一步我建议直接进入具体设计，不再泛谈。

我可以直接给你一版：



\*\*`review\_case\_pack.json` 字段草案 v1\*\*

我会按你当前仓库已有产物，逐字段写明：



\* 字段名

\* 含义

\* 从哪个现有文件/节点提取

\* 是否必填

\* 是否发给云端

\* 是否允许写回 memory



