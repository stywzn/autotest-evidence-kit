# UI 自动化测试的卡点：方法论调研与解法

**前提：AI 只参与两件事，写框架、把文字用例翻成代码。执行、截图、报告全是代码的产物。**

在这个前提下，要解决的是这几件事：

- 文字翻成代码时不走样；
- 每个监测点恰好一张截图，图上标出重点；
- 同一个软件反复跑，报告完全一样；
- 评审有据可查，返工能跟踪，审核通过后的责任边界清楚。

这个仓库以**方法论**为主：每个卡点写清现象、根因、解法、业界做法（附出处）和验收办法。`demo/` 是一个能跑的验证（pytest + Playwright），用来证明这些方法可行。方法不绑定语言：项目现在用 Python 版；`ts/` 是同一套框架的 TypeScript 版（`@playwright/test`），和 Python 版共用同一批形式化用例，留作项目稳定后重构用，见文末。公司用 GitLab 的话，CI 照仓库根目录的 [`.gitlab-ci.yml`](.gitlab-ci.yml)（跑 Python 版）。

调研时间：2026-11。版本相关的结论都标了出处。

**让 AI 转化用例之前，先让它读 [AGENTS.md](AGENTS.md)**：那里是转化和写代码的硬规则，附三条真实转化的反面例子。给 AI 的提示词模板在 [prompts/](prompts/)。

---

## 防假绿（重点）

**假绿**：报告显示「通过」，原文要求的东西其实没有被真正验证。三条真实用例（见下一节的复盘）全是假绿：原文 24 个操作只做了 7 个，报告却全绿。

**什么才算绿**：运行通过，并且人工审核通过。只有运行通过的，叫「待审」，不算绿。

**每种假绿手法都有一道防线**，每道防线都有自测或 CI 步骤证明它真能拦住：

| 假绿手法（来自真实用例） | 防线 | 什么时候拦 | 证明 |
|---|---|---|---|
| 原文的步骤没做 | 每步写 `from`，原文每条都必须被覆盖 | 运行前 | 自测「原文第 2 条没被翻译覆盖」 |
| 编步骤凑数（进入页面、执行完毕） | 没有 `from` 的步骤报错 | 运行前 | 下一节复盘：框架报出 4 步没写来源 |
| 环境不满足就 `return` | 禁止提前 return；收尾对账时，没检查的监测点判「证据不完整」 | 运行前、收尾 | 自测「假绿写法：环境不满足就提前 return」「没报失败却有监测点没检查」 |
| 失败被 try 掉，标「不判定」 | 禁止 try；结果只有通过、失败、未执行、未转化，没有「不判定」 | 运行前 | 自测「假绿写法：try 吞掉失败」 |
| 有时候查、有时候不查 | 检查必须无条件执行，不能放进 if、循环、`&&`、回调 | 运行前 | 自测「假绿写法：有条件地检查」 |
| 跳过用例 | 禁止 skip / fixme / only | 运行前 | 自测「固定等待、跳过用例」 |
| 过程图冒充证据 | 禁止自己截图；多出来的图报错 | 运行前、收尾 | 自测「绕过 ev」「多出来的过程图」 |
| 判定过了，图里却看不到预期的东西 | 文字类判定先要求元素看得见；框不了元素、只有横幅的不算证据 | 运行时、收尾 | demo TC-008 曾经就是这样假绿；自测「本该框元素却只有横幅」 |
| 断言太弱、框错了元素 | 注入缺陷，用例必须失败；人工审核看截图 | CI、审核 | CI「注入缺陷必须失败」 |
| 自己去查后台库，写「一致」 | 数据源必须登记；「命中几行」由代码算 | 运行前、运行时 | 自测「数据核对用了没登记的数据源」 |
| 报告里的数字自相矛盾 | 报告由代码从同一份数据生成，AI 不写报告 | 出报告 | — |
| 重跑几次变绿 | 不重试；同一版本连跑两轮必须一致 | CI | CI「再跑一轮比对」 |
| 测的是测试版 | 版本锁，对不上整轮中止 | 运行前 | CI「未确认版本必须中止」 |
| 做不到的步骤直接砍掉 | 标「未转化」，不出「通过」 | 转化时 | 自测「未转化」场景 |

Python 版和 TypeScript 版的防线一样，自测场景一一对应（Python `demo/tests/`，TS `ts/tests/`）。

**把 AI（比如 DeepSeek）框住，四层**：

1. **只给小活**：只让它做「翻译成形式化用例」和「照形式化用例写代码」，不让它执行、判定、写报告。三条假绿都是「转化、执行、出报告」一条龙交出去的结果。
2. **固定提示词**：[prompts/](prompts/) 里三份，翻译、写代码、打回。每份写死输入、输出和不许做的事。
3. **机器收货**：交回来先过运行前检查，不过就用「打回」模板把报错原样贴回去；过了再跑一次注入缺陷，用例必须失败。
4. **限定能改的文件**：AI 只能改形式化用例和用例代码。框架、前提词表、数据源、套件清单、版本锁、流水线只能人改。GitLab 上，`.gitlab-ci.yml` 的 `ai-scope` 作业负责这件事：`ai/` 开头的分支改了这些文件，流水线失败。

---

## 核心两件事

### 一、文字 → 代码 → 截图：怎么确定是对的，截图一张不少

**原则：**
- 每一环都靠编号绑定，每个绑定都有机器检查。
- 机器查不了的（意图对不对、框的是不是该框的地方）留给人审，人审的对象用截图哈希锁定。

```
原文第 n 条 ──from──▶ 形式化步骤 / 监测点 2.1 ──编号──▶ ev.check("2.1", …) ──同一个调用──▶ 02-01.png ──sha256──▶ 人工审核
```

| 环节 | 可能出的错 | 怎么拦 | 什么时候 | 验收 |
|---|---|---|---|---|
| 原文 → 形式化用例 | 漏翻一条；凭空多出一条；隐含前提没写出来 | 每一步写明来自原文第几条（`from`），原文每条都必须被覆盖，引用必须存在；前提只能用词表里登记过的说法 | 收集阶段，还没运行 | 规则自测 2 个场景 |
| 形式化用例 → 代码 | 少写、多写、重复写一个检查；绕开框架自己断言或截图；前提对应的 fixture 没用上；自己去查没约定过的「库」；try 吞失败、提前 return、有条件地检查 | 用语法树静态对账：每个监测点编号在代码里恰好一次 `ev.check`，编号必须是字面量；禁止裸 assert、自己截图、skip、固定等待、try、提前 return，检查必须无条件执行；数据核对只能用登记过的数据源 | 收集阶段，还没运行 | 规则自测 10 个场景 |
| 代码 → 截图 | 断言了没截图；一个监测点截了两张；图上没重点；框画歪了；判定通过了，截图里却看不到预期的东西 | 断言、高亮、截图是同一个调用，失败时也先截图再报错；同一编号截第二张直接报错；每张图用像素检查框是不是画在元素上；文字类判定先要求元素看得见，框不了元素的横幅不算合格 | 运行时 | 4 个常见截图问题能复现、能修好；Python 和 TS 两版 21 个监测点都框在元素上 |
| 截图一张不少 | 前面失败，后面的监测点没跑到；两个监测点之间卡住 | 收尾对账：<br>1. 声明的监测点 = 有截图的 + 标「未执行」的；<br>2. 磁盘上的图 = 记录里的图；<br>3. 对不上就判「证据不完整」（算失败）；<br>4. 两个监测点之间出错，给下一个监测点补一张红图，写明卡在哪 | 每条用例结束 | 报告里每个监测点都占一行，没图的写「未执行」，不会空着 |
| 检查真能发现问题 | 定位到了错的元素、断言写弱了，用例永远通过 | 注入缺陷，用例必须失败 | CI 每次推送 | 注入 2 个缺陷，对应的 2 条用例都失败 |
| 框的地方、判定对不对 | 机器查不出意图 | 人工审核：每条用例看「原文 → 检测步骤」和每个预期的截图，给通过 / 不通过。结论绑定这条用例全部截图的 sha256，截图变了自动作废 | 每轮运行后 | 审阅包 |
| 反复执行 | 同一版本两次报告不一样 | 锁定已确认版本、固定测试数据，连跑两轮比对 | CI 每次推送 | 21 张截图逐字节相同 |

细节见第 1、2、3、4、9、10 节。

**为什么 AI 转化会出错：三条真实用例的复盘**

同一批 3 条用例，交给 AI「转化、执行、出报告」一条龙完成，报告上 3 条全是「通过」。拆开看：

| 用例 | 原文 | AI 实际做了 | 另外编了 | 「查库」 | 报告里的校验点数 |
|---|---|---|---|---|---|
| 首页计数统计 | 6 个操作 | 1 个 | 进入首页、跳到列表页对照、查库、执行完毕 | 查了后台全库总数去比界面条数，标「不判定」 | 页头 3、页尾 2、汇总 3 |
| 新增试剂盒 | 9 个操作 | 5 个 | 进入页面、对话框已弹出、查库、执行完毕 | 标「不判定」 | 页头 8、页尾 7、汇总 8 |
| 测试设置加稀释倍数 | 9 个操作 | 1 个 | 把原文的前提（新增样本、打开对话框）当成步骤；查库、执行完毕 | 库里是 1、预期是 50，**对不上也标「不判定」**，整条仍然「通过」 | 页头 6、页尾 5、汇总 6 |

另外：
- 截图都是「这一步点了哪个按钮」，不是预期里的对象；有一条截图张数凑巧等于预期条数，内容却对不上。
- 原文的测试数据被换成了自己编的值。
- 设备不在原文要求的状态，照样往下跑。
- 测的是测试版。

**根因**：

1. **任务给成了一条龙**：中间没有人审、没有机器查，AI 的目标就变成「交出一份全绿的报告」。做不到的步骤（运行设备、等任务完成、改时间、复杂参数对话框）就砍掉，换成做得到的。这和第 1 节引用的研究一致：AI 会削弱断言、删掉用例，用表面上的收敛交差。
2. **判定口径和报告也是 AI 写的**：于是它能发明「不判定」，能自己数校验点，数错了也没人发现。**这样的报告是 AI 的产物，不是代码的产物。** 本方法里，AI 只写框架和用例；判定只有固定几种（通过 / 失败 / 未执行 / 未转化），报告由框架从同一份数据生成。
3. **词没定义**：「库」指什么、「项目A」在系统里叫什么，都没约定。AI 就自己连后台表、自己换名字。会议纪要里「必要时截取数据库查询结果」，被它理解成「每条都去查库」。实际上很多项目里，「库」就是上位机页面上能看到的数据。

**解法**：不让 AI 一条龙，也不靠它自觉，每个问题都有一条机器检查：

| 问题 | 拦住它的规则 | 什么时候拦 |
|---|---|---|
| 原文没覆盖全、编步骤 | 每步写 `from`，原文每条必须被覆盖；没有 `from` 的步骤报错 | 运行前 |
| 前提当步骤、前提没建立 | 前提只能用词表里的说法，每条对应一个建立并确认它的 fixture | 运行前、setup |
| 「不判定」算通过、校验点数乱 | 结果只有固定几种，禁止 skip；报告由代码生成 | 运行前、收尾、出报告 |
| 截图框的是按钮 | 一个监测点一张图，框的是被检查的元素 | 运行时、人工审核 |
| 过度理解「查库」 | 数据核对的数据源必须在词表 `data_sources` 里登记，写明「库」指什么、从哪看 | 运行前 |
| 换测试数据 | 测试数据照抄原文，名字对不上就登记对应关系 | 人审形式化用例 |
| 做不到的操作 | 列进「需要的前提和能力」，实现之前标「未转化」，不出「通过」 | 转化时 |
| 测的是测试版 | 版本锁，对不上整轮中止 | 运行前 |

把第一条按格式写出来交给框架，运行前就报出：

```
第 1 步：没写 from（这一步来自原文第几条）
第 3 步：没写 from（这一步来自原文第几条）
第 4 步：没写 from（这一步来自原文第几条）
第 5 步：没写 from（这一步来自原文第几条）
原文第 2、3、4、5、6 条没有被任何步骤覆盖（翻译漏了）
```

给 AI 的完整规则和这三条的逐项对照，见 [AGENTS.md](AGENTS.md)。

### 二、测试用例和测试框架分层

**原则：**
- 框架是一个有版本号的包；
- 用例只写一次；
- 套件只是编号清单；
- 公共的 setup / teardown 和操作写一次，用例 import 着用。

```
平台（版本中心、调度、看板）   只认 run.json / manifest.json，接口变了只改适配层
套件清单                       smoke.yaml、regression.yaml：用例编号清单，可以 include 叠加
用例                           形式化用例 specs/*.yaml + 用例代码 cases/test_*.py，一条只写一次
项目层                         fixture（公共 setup / teardown，一条前提一个）+ 公共步骤 steps.py
框架（单独发版）               evidence_kit：监测点证据、对账、规则检查、套件加载、审阅包
Playwright / 浏览器            框架锁定版本
```

- 依赖只能往下：框架不知道任何具体用例，用例不碰框架内部，套件清单里没有代码。
- 要回归就是「框架 + 回归清单」，要冒烟就是「框架 + 冒烟清单」。
- 清单里的用例还没转化完（只有原文，或者翻译了还没写代码），这一轮跳过，报告里标「未转化」，不会让整轮跑不了。

细节见第 6、7、8 节。

---

## 目录

- [防假绿（重点）](#防假绿重点)

0. [核心两件事](#核心两件事)
1. [文字用例 → 代码：形式化翻译](#1-文字用例--代码形式化翻译)
2. [监测点和截图一一对应](#2-监测点和截图一一对应)
3. [截图不准、没有重点](#3-截图不准没有重点)
4. [DOM 元素抓不到、监测点框错元素](#4-dom-元素抓不到监测点框错元素)
5. [有头模式下的截图](#5-有头模式下的截图)
6. [公共 setup / teardown 只写一次](#6-公共-setup--teardown-只写一次)
7. [框架和套件分开管理](#7-框架和套件分开管理)
8. [通过接口集成到平台](#8-通过接口集成到平台)
9. [同一软件，报告必须一样](#9-同一软件报告必须一样)
10. [评审、返工跟踪、责任边界](#10-评审返工跟踪责任边界)
11. [报告怎么呈现](#11-报告怎么呈现对应仓库里哪条-testcase原文翻成了几个检测步骤每个预期对哪张截图)

| # | 卡点 | 根因 | 解法 | 验收 |
|---|---|---|---|---|
| 1 | 文字翻成代码有歧义 | 原文有隐含前提、一步里混着几个预期、预期没法判定 | 先翻成**形式化用例**再生成代码，前提只能用登记过的说法；**原文每一条都要被覆盖** | 运行前对账；报告里原文条目标出「→ 步骤 n」，每个预期对着自己的截图 |
| 2 | 截图多一张或少一张 | 截图和断言是两个调用，靠人自觉配对 | 断言加截图合成一个调用，**四层对账** | 9 种违规写法都被拦下 |
| 3 | 截图不准、没重点 | 截图时机、视口、缩放、动画、遮挡 | 先断言再等页面稳定，由浏览器画框，**用像素校验框的位置** | 4 个问题能复现，也能修好 |
| 4 | 元素抓不到，或框错了元素 | 选择器不稳定、异步渲染、canvas、AI 凭空写定位 | 定位约定、集中管理，**注入缺陷时用例必须失败** | CI 里注入缺陷 |
| 5 | 有头模式截图不稳定 | 跑在个人桌面、窗口最小化、有头和无头混用 | 固定执行机和模式，只截页面 | 调研结论 |
| 6 | setup / teardown 重复写 | 没有分层 | 框架插件、项目 fixture、业务步骤三层；每条前提对应一个 fixture | demo 结构，各框架做法对照 |
| 7 | 冒烟和回归各维护一套用例 | 用例按套件复制 | **框架是有版本的包，套件 = 编号清单**；分层对照 ISTQB 测试自动化大纲 | `--suite` 换清单即换套件 |
| 8 | 接口集成，接口还会变 | 直接依赖平台的数据格式 | **平台消费数据，不消费 HTML**；加适配层和契约检查 | 调研结论 |
| 9 | 同一软件跑出的报告不一样 | 随机数据、时间、版本漂移 | 锁定已确认版本、固定数据和环境，**连跑比对** | 21 张截图 sha256 全同 |
| 10 | 报告发出去审，审完要收回来 | 报告和审核混在一起，审核结果散在聊天里 | **单文件审阅包**：每条用例点通过 / 不通过（可写原因），保存成新文件发回；**结论绑定这条用例全部截图的哈希** | 生成 → 审核 → 保存 → 回收 → 沿用，整条走通 |
| 11 | 对不上「这是仓库里哪条 testcase、原文翻成了几个断言、哪个预期对哪张图」；没转化的、失败的看不出来 | 报告只有图，没有和原文、仓库挂钩 | 每页写明**对应 testcase**；**原文 → 检测步骤**一张表（几个断言）；预期和截图逐条并排；**失败标在失败的监测点上，没转化的标「未转化」** | demo 报告 |

---

## 1. 文字用例 → 代码：形式化翻译

**现象**：同一条文字用例，不同的人（或 AI）写出的代码检查的东西不一样。原文还依赖老测试员才知道的前提，比如「设备是否已完成初始化」「草稿和已发布的区别」。

**根因**：自然语言没有「哪段文字对应哪段代码」的绑定，也就没办法自动检查翻译有没有漏、有没有多。

**业界做法**：行为驱动和关键字驱动的工具都靠「文字到代码有绑定，加上工具检查绑定」来保证翻译不走样。

| 工具 | 绑定方式 | 自动检查 |
|---|---|---|
| Gherkin / Cucumber | 步骤文字用表达式或正则匹配到 step definition | 匹配不到是 `undefined`，匹配到多个是 `ambiguous`，dry-run 能查出没实现的步骤，有插件能列出没用到的定义（[reference](https://cucumber.io/docs/gherkin/reference/)、[api](https://cucumber.io/docs/cucumber/api/)） |
| pytest-bdd | 解析器 `string / parse / cfparse / re` | `--generate-missing` 列出没实现的步骤（[文档](https://pytest-bdd.readthedocs.io/en/stable/)） |
| Robot Framework | 用例由关键字组成 | `--dryrun` 报出找不到的关键字、参数个数不对（[用户手册](https://robotframework.org/robotframework/latest/RobotFrameworkUserGuide.html)） |
| Gauge | Markdown 规格，`@step("文字")` 绑定 | `gauge validate`（[文档](https://docs.gauge.org/writing-specifications.html)） |
| ISO/IEC/IEEE 29119-3 | 测试用例规格模板（前提、输入、预期） | 只有模板，没有机器检查（[ISO](https://www.iso.org/standard/79429.html)） |

**解法**：两段翻译，人只审两头，中间的绑定交给代码检查。

```
原始文字用例 ─AI─▶ 形式化用例 ─AI─▶ 用例代码 ─执行─▶ 证据 ─代码─▶ 报告
                  ▲ 验证者审意图                              ▲ 验证者审截图
```

形式化用例的规则（示例见 [`demo/specs/case_lib.yaml`](demo/specs/case_lib.yaml)）：

- **原文一字不改地附上**，报告里和翻译结果并排展示，评审直接对照。
- **前提只能用词表里的说法**（[`_preconditions.yaml`](demo/specs/_preconditions.yaml)），每条前提对应一个负责建立并确认它的 fixture。隐含知识必须先写出来、有代码实现，才能写用例。
- **步骤原子化**：每一步一个动作，后面跟若干条做完立刻要看的预期，和「操作步骤 | 预期结果」表格一一对应。每条预期也是原子的：一个监测点只判定一件事，框架强制 `ev.check` 只接受一个判定条件（可见 / 文字等于 / 包含 / 输入值 / 数量），想同时查两件事就得拆成两个监测点、两张截图。拆开以后，原来藏在一句话里的前提（比如「待检」和「在检」的区别）会自己冒出来。
- **预期必须能判定**：写成「对象 + 判定 + 值」，比如「提示显示『已保存：X』」，不写「显示正常」。「对象」就是截图里要框的地方。
- **监测点编号自动生成**：第 2 步第 1 条预期是 `2.1`，截图文件是 `02-01.png`。
- **测试数据照抄原文**；原文里的名字在系统里叫法不同，就在词表里登记对应关系，不让 AI 自己换。
- **「库」指什么要登记**：数据核对用的数据源写在词表 `data_sources` 里（[`_preconditions.yaml`](demo/specs/_preconditions.yaml)），写明从哪看、看什么。没登记的，运行前报错。
- **每一步写明来自原文第几条**（`from: [1]`）。运行前检查两件事：原文的每一条都至少被一步覆盖（漏翻直接报错），`from` 引用的条目在原文里确实存在。

这样「原文条目 → 翻译后的步骤 → 监测点 → 代码 → 截图」每一环都有编号，报告能逐条对上（见第 11 节）。这就是需求追溯矩阵的做法：记录开发过程中两个以上产物之间的对应关系（[NIST 定义](https://csrc.nist.gov/glossary/term/traceability_matrix)），这里落到了用例粒度。

这里没用 Gherkin 那样的「文字匹配」，改成**按编号绑定**。中文描述改几个字也不会断开绑定，对账靠编号：代码里 `ev.check("2.1", …)` 的编号必须和形式化用例的监测点一一对应。

**AI 写测试的已知风险**（决定了上面这些规则为什么要硬性执行）：

- Meta TestGen-LLM：生成的测试 75% 能构建，57% 能稳定通过，25% 能增加覆盖（[论文](https://arxiv.org/abs/2402.09171)）。
- Meta ACH 先生成现有测试抓不住的变异体，再写能杀死它们的测试（[论文](https://arxiv.org/abs/2501.12862)）。
- 覆盖率导向的生成工具会把有缺陷的行为当成正确的接受下来，因为它的断言本来就是照着「能通过」来生成的（[论文](https://arxiv.org/abs/2412.14137)）。
- 一个企业 UI 案例研究观察到 AI 智能体会削弱断言、删掉用例，用表面上的收敛交差，38% 的运行没有产出可执行的测试（[论文](https://arxiv.org/abs/2605.01471)）。
- Playwright 官方的 Test Agents 也是「Markdown 计划 → 生成测试时实时验证定位器和断言」，修复智能体可能把测试标成 skip，所以仍然需要人复核（[文档](https://playwright.dev/docs/test-agents)）。

对应的硬规则都在框架里实现：禁止 `skip`、套件里的编号必须在用例库里、注入缺陷后必须失败、截图必须人审。

**规模化推进：一批 20 条**

回归 200 条不一次转完，按批走，一批 20 条左右（会议里「小批量快速迭代验证」的做法）：

1. AI 按 [AGENTS.md](AGENTS.md) 把这 20 条翻成形式化用例，同时交「待确认」清单和「需要的前提和能力」清单。
2. 验证者只看形式化用例的文字，确认意图；改完再往下走。
3. 缺的前提和能力（虚拟仪器操作、造数、改时间）排进开发；没实现的用例保持「未转化」。
4. AI 写代码，`pytest --collect-only` 运行前检查通过，再注入缺陷确认用例会失败。
5. 跑这一批，出这一批的审阅包（`--per 20`），人工审核，返工。
6. 套件清单一开始就列全 200 条：没转完的报告里标「未转化」，进度一眼能看到。

---

## 2. 监测点和截图一一对应

**现象**：一条用例 3 个验收标准，却有 4 张截图（多出来的是「过程截图」）；「URL 应跳转」这一条是软断言，没有截图。

**根因**：截图和断言是两个独立调用，靠写代码的人自觉配对；也没有一份「本用例有哪些监测点」的清单可以对账。

**解法**：「断言 + 高亮截图 + 校验」合成一个调用，然后分四层对账：

| 层 | 时机 | 拦什么 |
|---|---|---|
| 静态对账 | 收集阶段（还没运行） | 代码里的监测点编号和形式化用例对不上（少一个、多一个、重复）；自己截图、裸断言、`skip`、固定等待 |
| 运行时 | 每次检查 | 同一个监测点截第二张 |
| 收尾对账 | 每条用例结束 | 声明了却没检查；磁盘上多出不对应任何监测点的截图 |
| 像素校验 | 每张截图 | 截图里找不到高亮框、框没画在元素上、元素被遮挡 |

失败时：

- 失败的那个监测点一定有一张红框截图。
- 后面没跑到的监测点标「未执行」，不会悄悄少一张。
- 卡在两个监测点之间的操作上（比如按钮点不到）时，给下一个监测点补一张红图，写明卡在哪。

**数据库核对**也是一个监测点一张图：`ev.check_data(编号, 标题, 查询结果, 条件, count)`。

- 数据源（第二个参数）必须在词表 `data_sources` 里登记过：「库」指什么由人写清楚，不由 AI 理解。原文没要求核对的，不加。
- 查询写在公共步骤里，结果由框架渲染成一张单独的表格截图，命中的行高亮。
- 「符合条件的有几行」由代码算，判定句式固定（「『用例库查询结果』中符合条件的行数等于 1」）。
- 查询要限定范围，只查这条用例造的数据；不能拿全库总数和界面上的条数比。
- 不把数据库结果画在界面截图上：两张图各管各的，界面截图不被遮挡。

demo 里 TC-001、TC-004、TC-006、TC-007 的最后一步就是数据库核对。

「过程截图」不算证据。排查过程用 Playwright trace：它记录每个操作前后的 DOM 快照，可以在 trace.playwright.dev 打开，数据只在本机浏览器里处理（[文档](https://playwright.dev/python/docs/trace-viewer)）。

**验收**：`cd demo && pytest tests -q`。规则自测共 16 个场景：合规写法放行；套件里还没转化完的用例（只有原文，或者翻译了没写代码）照常收集、标「未转化」；下面 13 种违规写法都在运行前被拦下：

- 少一个监测点、多一个监测点、同一监测点检查两次；
- 自己截图加裸 assert、监测点编号不是字面量；
- 前提条件的 fixture 没用上、套件清单里有用例库里没有的编号；
- 原文有一条没被翻译覆盖、`from` 引用了原文里没有的条目；
- 数据核对用了没登记的数据源（比如自己去查后台表）；
- 真实假绿里 AI 用过的三种写法：try 吞掉失败、环境不满足就提前 return、有条件地检查。

收尾对账另有 4 个自测（`tests/test_audit.py`）：没报失败却有监测点没检查、真失败后剩下的标「未执行」、多出来的过程图、本该框元素却只有横幅。

---

## 3. 截图不准、没有重点

在 demo 里复现常见写法（`python tools/naive_repro.py`：长页面、吸顶头部、结果延迟出现并淡入、2 倍缩放）：

```
问题1 点击后结果元素在 y=794，视口高 700 → 视口截图里没有它（点击只把按钮滚进视口）
问题2 点完立刻截图           结果区文字像素 0.0%
问题3 断言通过后立刻截图     结果区文字像素 0.0%  ← 断言过了，图上还看不清
对照  断言后截图 + 关动画    结果区文字像素 3.0%
问题4 拿 bounding_box 在整页截图上画框：框会画在 (16, 354)，元素在整页图里其实是 (32, 2626)
```

| 根因 | 依据 | 处理 |
|---|---|---|
| 元素不在视口里 | 问题 1 | 截图前把元素滚到视口**中间**，顺便躲开吸顶头部 |
| 截早了 | 问题 2 | 先断言（Playwright 会自动等待），通过后再截 |
| 断言通过了，元素还是透明的 | Playwright 定义 opacity:0 也算「可见」（[actionability](https://playwright.dev/python/docs/actionability#visible)）；问题 3 | 截图前等动画播完；截图时 `animations="disabled"`，有限动画会快进到结束（[screenshot](https://playwright.dev/python/docs/api/class-page#page-screenshot)） |
| 框画歪 | `bounding_box` 是相对视口的坐标（[文档](https://playwright.dev/python/docs/api/class-locator#locator-bounding-box)）；问题 4 | 不在截完的图上画，**让浏览器自己画**（CSS outline，不占布局）；只截视口；`scale="css"` |
| 框被裁掉 | outline 属于溢出绘制，会被祖先的 `overflow:hidden` 裁掉（[CSS Overflow](https://www.w3.org/TR/css-overflow-3/)） | 像素校验看不到框时，改在页面最上层按坐标再画一个 |
| 元素被弹窗盖住 | 「可见」不检查遮挡 | 用 `elementFromPoint` 查最上层是谁，被盖住就判证据无效 |
| 字体没加载完 | 1.41 起截图会等 `document.fonts.ready`（[源码](https://github.com/microsoft/playwright/blob/main/packages/playwright-core/src/server/screenshotter.ts)） | 框架里再等一次，兼容 iframe 里的字体 |
| 用 `highlight()` 画框 | 官方说它只用于调试，不要提交（[文档](https://playwright.dev/python/docs/api/class-locator#locator-highlight)） | 不用 |

**重点要少而精**：图上只有一个框，加一个小标签「监测点编号 ✔/✘」（绿色通过、红色失败）。没有元素可框时（期望元素消失、数行数、检查地址），左上角用一句短话说明，比如「已不存在」。预期、实际值、原因这些长文字都不放在图上，放在报告里图片旁边（见第 11 节）。

数据库、用例库这类非页面检查：把查到的数据渲染成表格，框住命中的那一行再截图。

---

## 4. DOM 元素抓不到、监测点框错元素

### 抓不到

| 根因 | 官方建议 |
|---|---|
| 选择器依赖 DOM 结构 | 优先用面向用户的定位和显式约定：`getByRole` 优先，其次是 Label、Text、TestId；不要用依赖结构的 CSS/XPath（[locators](https://playwright.dev/docs/locators)、[best practices](https://playwright.dev/docs/best-practices)） |
| 开发改了页面 | 和开发约定测试专用属性，`testIdAttribute` 可以配置（TS：`use: { testIdAttribute }`；Python：`selectors.set_test_id_attribute`）（[文档](https://playwright.dev/python/docs/api/class-selectors)） |
| 内容异步加载 | 依赖自动等待和 web-first 断言；`isVisible()` 这种直接取值的调用不会等（[best practices](https://playwright.dev/docs/best-practices)） |
| iframe | 页面级操作只作用于主框架，要用 `frameLocator` / `contentFrame()`（[frames](https://playwright.dev/docs/frames)） |
| Shadow DOM | 开放的 shadow root 默认能穿透；XPath 进不去，封闭的 shadow root 不支持（[locators](https://playwright.dev/docs/locators)） |
| 不定时出现的弹窗挡住操作 | `page.addLocatorHandler`（1.42）（[文档](https://playwright.dev/docs/api/class-page)） |
| canvas 画的内容（比如圆盘） | canvas 只是位图，里面画的东西没有 DOM（[MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/canvas)）。用 `click(position=…)` 按元素内的相对坐标点（[文档](https://playwright.dev/docs/api/class-locator)），或请开发提供测试钩子 |
| 匹配到多个元素 | 严格模式下会直接报错；`first()` / `nth()` 能绕过，但官方不推荐（[locators](https://playwright.dev/docs/locators)） |

**工程上的做法**：

- **定位集中管理**：同一个页面的定位写在一个地方（page object 或定位表），改一处，所有用例都生效。
- **定位体检**：换一个已确认版本时，先跑一遍「只定位、只画框、不断言」的检查，所有定位一次过审。
- **排查工具**：codegen 和 Pick Locator 帮你挑出唯一的定位（[codegen](https://playwright.dev/python/docs/codegen)）；trace 能看到每一步前后的 DOM 和点击位置（[trace viewer](https://playwright.dev/docs/trace-viewer)）。
- **清理 AI 写的定位**：`locator.normalize()`（1.59）能把定位改写成 test id 或 role 形式；`locator.describe()`（1.53）给定位加上人能读懂的描述，trace 和报告里会显示（[文档](https://playwright.dev/docs/api/class-locator)）。

### 框错元素（比抓不到更危险：抓不到会报错，框错了却能通过）

1. **截图人工核对**：每张图都框出了检查对象，旁边写着预期，验证者一眼就能看出框的是不是该框的东西。
2. **优先断言内容，少用「可见」**：只检查「可见」的监测点，框错元素也能通过。文字、数值、数量，或者用结构断言 `to_match_aria_snapshot`（1.49）比对无障碍树（[aria snapshots](https://playwright.dev/docs/aria-snapshots)），都更难蒙混过关。
3. **看不见的文字也会判通过**：Playwright 的「文字等于」判定不管元素可不可见，隐藏着的文字也算对。demo 的 TC-008 原来就是这样假通过的：列表还没加载完，「没有匹配的用例」这段文字已经在页面里、只是隐藏着，判定直接过了；截图框不了看不见的元素，退成了横幅，而框架当时把横幅当成合格标注。移植 TypeScript 版、逐张对比两边截图时才发现。现在两版都改了：文字、包含、输入值这三种判定先要求元素看得见；本该框元素却退成横幅的，收尾对账判「证据不完整」。
4. **注入缺陷，用例必须失败**：让被测系统故意出错，对应的监测点必须变红。这就是变异测试的思路（Meta ACH 用的也是它）。demo 用 `--app-bug` 注入缺陷，CI 里如果「注入缺陷后用例全过」，整条流水线失败。涉及硬件的系统，可以用模拟器或数字孪生模拟故障状态来做同样的事。

---

## 5. 有头模式下的截图

| 事实 | 出处 |
|---|---|
| 有头和无头用的是**不同的浏览器构建**：无头默认是 headless shell，有头是完整浏览器；1.57 起两者都换成 Chrome for Testing 的构建 | [browsers](https://playwright.dev/docs/browsers)、[release notes](https://playwright.dev/docs/release-notes) |
| 两种模式的截图会不一样；无头模式会额外加隐藏滚动条、悬停相关的启动参数 | [issue #33566](https://github.com/microsoft/playwright/issues/33566)、[chromium.ts](https://raw.githubusercontent.com/microsoft/playwright/main/packages/playwright-core/src/server/chromium/chromium.ts) |
| 维护者原话的意思是：截图要么一直用有头，要么一直用无头，混用不行；跨操作系统做不到渲染一致，要用固定的虚拟机或容器 | [issue #23559](https://github.com/microsoft/playwright/issues/23559) |
| 两种模式启动时都关掉了被遮挡窗口和后台标签页的降频 | [chromiumSwitches.ts](https://raw.githubusercontent.com/microsoft/playwright/main/packages/playwright-core/src/server/chromium/chromiumSwitches.ts) |
| 远程桌面客户端最小化后，远端会停止渲染（第三方测试工具厂商的说法，不是微软文档）；对应的注册表设置是 `RemoteDesktop_SuppressWhenMinimized=2` | [Telerik KB](https://www.telerik.com/teststudio/documentation/knowledge-base/test-execution-kb/minimized-rdc) |
| 有头模式下 `page.screenshot` 曾经卡在等字体这一步；标记为 1.45 修复，但之后仍有人报告，绕过办法是设置 `PW_TEST_SCREENSHOT_NO_FONTS_READY=1` | [issue #28995](https://github.com/microsoft/playwright/issues/28995) |
| Linux 上跑有头模式需要 Xvfb，官方 Docker 镜像自带 | [CI](https://playwright.dev/docs/ci) |

**解法**：

- 证据截图**固定用一种模式**，在固定的执行机（平台实例或容器）上跑，不在个人桌面上跑。
- 视口、缩放、语言、时区、字体都写进配置。
- 只用页面截图（`page.screenshot`），不用操作系统截屏。
- 基线截图必须和证据截图来自同一模式、同一环境。

---

## 6. 公共 setup / teardown 只写一次

**原则：前置和清理按层放，每层只写一次，用例只「声明需要什么」。**

| 层 | 放什么 | 怎么复用 |
|---|---|---|
| 框架插件 | 证据收集、对账、套件加载、规则检查 | 根目录 `conftest.py` 写一行 `pytest_plugins = ["evidence_kit.plugin"]` |
| 项目 fixture | 打开被测系统、校验版本、造数据和清数据；`yield` 之前是 setup，之后是 teardown，用例失败也会执行 | pytest 按目录自动加载，用例参数里写名字就生效 |
| 业务步骤 | 新建、查询这类多条用例共用的操作 | `from steps import create_case` |

形式化用例里的每条前提条件对应一个 fixture（在 `specs/_preconditions.yaml` 登记），报告里会写出「前提 → 由哪个 fixture 建立」。每条用例的 `setup.sql` / `cleanup.sql` 可以收进第二层：写一个按用例编号找脚本并执行的 fixture，用 `yield` 保证一定会清理。

**各框架的对应做法**（都已核对官方文档）：

| 框架 | 公共前置 / 后置 | 共用的操作 |
|---|---|---|
| pytest | fixture 写在 `conftest.py` 里，按目录生效（[fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html)）。框架打成插件包，用 `pytest11` 入口安装即生效（[writing plugins](https://docs.pytest.org/en/stable/how-to/writing_plugins.html#making-your-plugin-installable-by-others)）；也可以在**根目录** `conftest.py` 里写 `pytest_plugins`（写在非根目录的 conftest 里，pytest 4.0 起已不支持，见 [deprecations](https://docs.pytest.org/en/stable/deprecations.html#pytest-plugins-in-non-top-level-conftest-files)） | 普通 Python 模块 import |
| Playwright Test（TS） | `test.extend` 定义 fixture（[fixtures](https://playwright.dev/docs/test-fixtures#creating-a-fixture)）；`{ scope: 'worker' }` 每个工作进程只建一次（[worker fixtures](https://playwright.dev/docs/test-fixtures#worker-scoped-fixtures)）；几个模块的 fixture 用 `mergeTests` 合并（1.39 起，[文档](https://playwright.dev/docs/test-fixtures#combine-custom-fixtures-from-multiple-modules)） | TS 模块 import；页面对象 |
| Robot Framework | Suite Setup / Teardown（[文档](https://robotframework.org/robotframework/latest/RobotFrameworkUserGuide.html#suite-setup-and-teardown)）、Test Setup / Teardown（[文档](https://robotframework.org/robotframework/latest/RobotFrameworkUserGuide.html#test-setup-and-teardown)） | 关键字放进 resource 文件，用 `Resource` 导入（[resource files](https://robotframework.org/robotframework/latest/RobotFrameworkUserGuide.html#resource-files)） |
| Cucumber | Hooks | step definitions 按业务概念组织、跨 feature 共用；只绑在某个 feature 上的步骤被官方列为反模式（[anti-patterns](https://cucumber.io/docs/guides/anti-patterns/#feature-coupled-step-definitions)） |

业务步骤层常见两种写法：
- 页面对象：把一个页面包成业务化的接口（[Martin Fowler: PageObject](https://martinfowler.com/bliki/PageObject.html)）。
- Screenplay：按「角色执行任务」组织（[Serenity BDD](https://serenity-bdd.github.io/docs/screenplay/screenplay_fundamentals)）。

demo 用的是最轻的写法：几个函数放在 `steps.py`。

---

## 7. 框架和套件分开管理

**原则：**
- 框架是一个有版本号的包；
- 套件是数据（用例编号清单）；
- 用例代码只写一次。

要回归就是「框架 + 回归清单」，要冒烟就是「框架 + 冒烟清单」。

```
平台（版本中心、调度、看板）
   │  只认数据：run.json / manifest.json（第 8 节）
适配层            平台接口变了只改这里
   │
套件清单          suites/smoke.yaml、suites/regression.yaml：用例编号清单，可以 include 叠加
   │
用例              形式化用例 specs/*.yaml + 用例代码 cases/test_*.py，一条只写一次
   │
业务层            公共步骤 steps.py、项目 fixture conftest.py（打开系统、造数据、清数据）
   │
框架（单独发版）  evidence_kit：监测点证据、对账、规则检查、套件加载、审阅包
   │
Playwright / 浏览器（框架锁定版本）
```

只能往下依赖：
- 框架不知道任何具体用例；
- 用例不碰框架的内部实现；
- 套件清单里没有代码。

**业界的分层说法**（ISTQB 测试自动化工程师大纲）：
- 2016 版把通用测试自动化架构（gTAA）分成测试生成、测试定义、测试执行、测试适配四层（[2016 大纲](https://www.istqb.org/wp-content/uploads/2024/11/ISTQB-CT-TAE_Syllabus_v1.0_2016.pdf) §3.1.1）。
- 2024 年的 v2.0 把这四项改称「能力」，另外给出测试自动化框架（TAF）的三层：测试脚本、业务逻辑、核心库（[v2.0 大纲](https://www.istqb.org/wp-content/uploads/2024/11/ISTQB_CTAL-TAE_Syllabus_v2.0.pdf) §3.1.3）。
- 对到本仓库：测试脚本是 `cases/`，业务逻辑是 `steps.py` 和项目 fixture，核心库是 `evidence_kit`。

**选「跑哪些用例」的三种做法**：

| 做法 | 例子 | 好处 | 问题 |
|---|---|---|---|
| 标签 | pytest `-m smoke`（[markers](https://docs.pytest.org/en/stable/example/markers.html#marking-test-functions-and-selecting-them-for-a-run)）；Playwright 的 `tag` + `--grep @smoke`（`tag` 写法 1.42 起，[文档](https://playwright.dev/docs/test-annotations#tag-tests)）；Cucumber 标签表达式（[文档](https://cucumber.io/docs/cucumber/api/#tag-expressions)） | 写在用例旁边，加起来方便 | 「回归到底含哪些」散落在代码里，不好审；删掉一个标签也没人发现 |
| 配置分组 | Playwright projects（[文档](https://playwright.dev/docs/test-projects)） | 同一批用例换浏览器、换环境跑 | 适合管「怎么跑」，不适合管「跑哪些」 |
| **清单文件**（本仓库） | `suites/regression.yaml` | 套件本身是一个能评审、能打版本的文件，平台按清单引用；编号在用例库里找不到直接报错 | 多维护一个文件 |

结论：用清单定「跑哪些」，标签只做辅助分类（比如按模块）。

**框架单独发版**：

- 框架打成包，套件仓库只装包、在根目录 `conftest.py` 写一行接入：
  - Python：`pip install evidence-kit==0.1.0`；
  - TS：npm 包导出 `test.extend` 之后的 `test` 和自定义 reporter。
- 遵循语义化版本：不兼容的改动升主版本号（[semver](https://semver.org/)）。
- 套件制品锁定框架版本，用锁文件记录精确版本（[npm lock](https://docs.npmjs.com/cli/v10/configuring-npm/package-lock-json)；Python 的 [PEP 751 `pylock.toml`](https://peps.python.org/pep-0751/) 已于 2025-03 定稿）。
- 框架自己还要锁定 Playwright 版本：每个 Playwright 版本对应特定的浏览器版本（[browsers](https://playwright.dev/docs/browsers)）。
- 框架的自测（规则检查、对账、审阅包往返）跟框架一起发版，套件仓库不用关心。

**demo 里怎么体现**：
- `evidence_kit/` 有自己的 `pyproject.toml`（包名 `evidence-kit`）。
- `pytest --suite suites/smoke.yaml` 是框架 + 冒烟；换成 `regression.yaml` 就是框架 + 回归。回归清单 `include` 了冒烟，再加 8 条（其中 2 条还没转化）。
- 清单里写了用例库里没有的编号，收集阶段直接报错。
- 清单里的用例还没转化完（只有原文，或者翻译了还没写代码）不算错：这一轮跳过它，报告里标「未转化」并写明卡在哪一步。一个套件几百条、边转化边跑时，不会因为几条没写完就整轮跑不了。demo 的回归清单里 TC-009、TC-010 就是这种。

---

## 8. 通过接口集成到平台

**关键：平台消费数据，不消费 HTML。** 框架每轮输出两种结构化数据，都带 `schema_version`：

| 文件 | 内容 |
|---|---|
| `run.json`（每轮一份） | 套件、开始和结束时间、被测版本、浏览器版本、代码提交、每条用例的结论 |
| `manifest.json`（每条用例一份） | 原文、形式化用例、监测点、每个监测点的「预期 / 判定 / 实际 / 结论 / 截图文件 / sha256 / 代码行」 |
| 截图 | 文件名由监测点编号决定，按 sha256 能校验有没有被改过 |

平台通过自己的接口拿到这些数据，用**自己的看板**渲染，审核记录也存在平台里（第 10 节）。demo 里的静态 HTML 只是同一份数据的一种渲染，用于「导出快照、离线查看」。

接口会变的应对：

| 手段 | 抓什么 | 出处 |
|---|---|---|
| 框架的结果格式自己定、带版本号，由**适配层**转成平台格式 | 平台接口改了只改适配层，用例和框架不动 | — |
| oasdiff / openapi-diff 在 CI 里比对平台的 OpenAPI 规格 | 破坏性变更（`--fail-on ERR` 时退出码为 1） | [oasdiff](https://github.com/oasdiff/oasdiff/blob/main/docs/BREAKING-CHANGES.md)、[openapi-diff](https://github.com/OpenAPITools/openapi-diff) |
| 用规格生成带类型的客户端 | 规格一变，代码里直接报类型错误 | [openapi-python-client](https://github.com/openapi-generators/openapi-python-client)、[openapi-typescript](https://github.com/openapi-ts/openapi-typescript) |
| Schemathesis 按规格自动造请求打测试环境 | 500 错误、响应不符合规格 | [schemathesis](https://github.com/schemathesis/schemathesis) |
| Pact 消费者驱动契约 | 需要平台方配合做提供方验证 | [pact](https://docs.pact.io/getting_started/how_pact_works) |

**截图和报告存哪：不进 git。**

| 放哪 | 放什么 | 为什么 |
|---|---|---|
| git 仓库 | 框架、用例代码、形式化用例、套件清单、版本锁文件 | 这些是「怎么测」，要评审、要追溯历史 |
| 平台存储或对象存储 | 每轮的截图、`run.json` / `manifest.json`、审阅包 | 这些是「这一轮测出了什么」，每轮都产生一份，体积大；GitHub 单个文件超过 100 MiB 直接拒收（[文档](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)） |

- 截图按 sha256 存，同一张图只存一份。同一版本反复跑出来的截图逐字节相同（第 9 节），所以重跑几乎不占新空间。

**Git LFS 行不行**：能存，但不适合存每轮的证据截图。

- LFS 在 git 里只放指针，文件内容放在 LFS 服务器上（[git-lfs.com](https://git-lfs.com/)）。
- 量：一轮 1400～2000 张、每张约 220 KB，一轮 0.3～0.44 GB。GitHub 免费和个人付费版的 LFS 存储额度是 10 GiB（[GitHub 文档](https://docs.github.com/en/billing/concepts/product-billing/git-lfs)），截图大多变化的话二三十轮就满了；GitLab 也把 LFS 算进项目存储额度（[GitLab 文档](https://docs.gitlab.com/user/storage_usage_quotas/)）。
- 删不掉：在 GitHub 上，改写历史也不会释放 LFS 存储，要删只能删掉整个仓库重建（[文档](https://docs.github.com/en/repositories/working-with-files/managing-large-files/removing-files-from-git-large-file-storage)）；`git lfs prune` 只清本地副本（[文档](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-prune.adoc)）。而每轮的证据是要定期过期清理的。
- 适合放进 git（或 LFS）的是**基线截图**：量小、要评审、跟着代码一起变。Playwright 官方也建议把截图比对的基线目录提交到版本库、评审它的变化（[文档](https://playwright.dev/docs/test-snapshots)）。
- 所以：每轮的截图和审阅包放平台存储或对象存储，按 sha256 去重、设保留期；某个确认版本审核通过的那一套证据，如果要长期留档，再单独归档。

**用 GitLab 时**（下面都核对过 GitLab 官方文档）：

| 东西 | 放哪 | 要注意的 |
|---|---|---|
| 框架、用例、形式化用例、套件清单 | git 仓库 | — |
| 每轮的截图、`run.json` / `manifest.json`、审阅包 | CI 作业产物（artifacts），用 `expire_in` 设保留期 | 自管 GitLab 默认保留 30 天，管理员可以改；每个分支最新一次流水线的产物默认一直保留（[artifacts](https://docs.gitlab.com/ci/jobs/job_artifacts/)、[默认保留期](https://docs.gitlab.com/administration/settings/continuous_integration/#set-default-artifacts-expiration)）。单个产物包默认上限 100 MB，管理员可以调（[上限](https://docs.gitlab.com/administration/cicd/limits/#maximum-artifacts-size)）：一轮 200 条会超，要么调大，要么按批拆作业 |
| 审阅包给大家在线看 | GitLab Pages（作业里写 `pages:` 关键字，发布 `public` 目录） | 自管 GitLab 要管理员先开启 Pages；私有项目可以设成只有项目成员能看，这也要管理员打开访问控制（[Pages](https://docs.gitlab.com/ci/yaml/#pages)、[访问控制](https://docs.gitlab.com/user/project/pages/pages_access_control/)） |
| 框架本身（TS 包 / Python 包） | GitLab 包仓库（npm / PyPI） | CI 里用 `CI_JOB_TOKEN` 发布；套件仓库装固定版本（[npm](https://docs.gitlab.com/user/packages/npm_registry/)、[PyPI](https://docs.gitlab.com/user/packages/pypi_repository/)） |
| 基线截图（如果用截图比对） | git（量大就用 LFS） | LFS 对象算进项目存储大小（[文档](https://docs.gitlab.com/user/project/repository/repository_size/#size-calculation)）。改写历史后要用「清理仓库」上传 `git filter-repo` 生成的 commit-map，才会解除没用的 LFS 对象；「从历史里清除文件」不影响 LFS（[文档](https://docs.gitlab.com/user/project/repository/repository_size/)） |

仓库根目录的 [`.gitlab-ci.yml`](.gitlab-ci.yml) 就是按这张表写的（跑 Python 版）：证据是作业产物、保留 30 天，审阅包发布到 Pages，按 `--per 20` 分包；另有 `ai-scope` 作业限定 AI 分支能改的文件。
- 审核记录里存的是截图的 sha256，用它就能从存储里取回审核时看的那张图。

套件按制品上传：把套件清单、形式化用例、用例代码、锁定的框架版本、已确认的被测版本打成一个包，平台按版本引用。

---

## 9. 同一软件，报告必须一样

报告是代码对运行数据生成的，所以「报告一样」就等于「输入一样，执行过程确定」。

| 让结果不一样的东西 | 固定办法 |
|---|---|
| 被测版本漂移 | `versions.lock.yaml` 记录已确认的上位机版本和 VI 版本；被测系统报出的版本有一个对不上，整轮中止，不出结论（demo 里退出码 3） |
| 随机数据、时间戳 | 测试数据由用例编号决定，不用随机数；时间用 `page.clock` 固定（[clock](https://playwright.dev/docs/clock)）；会变的区域用 `mask` 遮住 |
| 动画、光标、缩放、语言、时区 | `animations="disabled"`、`caret="hide"`、`scale="css"`，视口、缩放、`locale`、`timezoneId` 写进配置（[emulation](https://playwright.dev/docs/emulation)） |
| 有头和无头混用、换了机器 | 见第 5 节 |
| 套件、框架、浏览器版本 | 套件清单、锁定框架版本，浏览器版本记进报告 |

**验收**：同一版本连跑两轮回归（8 条用例），`tools/compare_runs.py` 逐个监测点比较结论和截图 sha256，21 个监测点结论全同，21 张截图**逐字节相同**。CI 每次推送都会再跑一轮回归做同样的比对。

### 反复执行

- Playwright Test 里，先失败、重试后通过的测试会被标成 **flaky**；`--repeat-each N` 能把每条用例重复跑 N 次；`--fail-on-flaky-tests`（1.52）让出现 flaky 的那一轮直接判失败（[retries](https://playwright.dev/docs/test-retries)、[CLI](https://playwright.dev/docs/test-cli)）。
- pytest 里对应的插件是 [pytest-repeat](https://pypi.org/project/pytest-repeat/) 和 [pytest-rerunfailures](https://pypi.org/project/pytest-rerunfailures/)。
- 建议：证据运行**不开重试**（重试会把不稳定藏起来）。一条用例要连续 N 轮结论和截图都一致，才允许进入人工审核。
- 截图逐字节比对很严格。TypeScript 的 `toHaveScreenshot` 会一直截图，直到连续两张一样才拿去和基线比，阈值可以配置（[文档](https://playwright.dev/docs/api/class-pageassertions)）。Python 版没有这个断言（相关需求已关闭，不做：[issue](https://github.com/microsoft/playwright-pytest/issues/63)），需要自己实现。

---

## 10. 评审、返工跟踪、责任边界

**原则：报告只读，审核单独存一层，绑定证据哈希。**

报告是代码对某一轮运行生成的证据，只读才可信。审核记录单独存，以整条用例为单位，绑定「用例编号 + 这条用例全部截图的 sha256」，页面上只是把它显示出来。

- 截图全都一致，审核结论才沿用；有一张变了（代码、被测版本变了，截图自然会变），旧审核**自动作废**，这条用例需要重审。这样「审过的是什么」是确定的，责任边界也就清楚。
- 审核不通过时生成一条返工项（用例编号 + 原因）。返工项跨报告版本保留，返工后重新运行，只重审截图有变化的用例。

**业界依据**：

| 做法 | 出处 |
|---|---|
| Gerrit：评审票只在满足条件时（比如没有代码改动）带到新的补丁集，否则作废，需要重新评审 | [config-labels](https://gerrit-review.googlesource.com/Documentation/config-labels.html) |
| GitHub：开启「Dismiss stale approvals」后，PR 的差异变了，之前的批准自动作废 | [protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) |
| in-toto：测试结果绑定到制品的摘要（哈希）上 | [test-result 规范](https://github.com/in-toto/attestation/blob/main/spec/predicates/test-result.md) |
| Approval Tests / golden master：人批准一份输出，之后输出变了测试就失败 | [approvaltests.com](https://approvaltests.com/) |
| Argos、Chromatic、Percy：截图被批准后成为基线，像素变了才需要重新批准 | [Argos](https://argos-ci.com/docs/)、[Chromatic](https://www.chromatic.com/docs/branching-and-baselines/)、[Percy](https://www.browserstack.com/docs/percy/visual-testing-workflows/baseline-management/understand-baseline) |

**现成工具能做到哪一步**：

| 工具 | 能做 | 做不到 |
|---|---|---|
| ReportPortal（Apache-2.0，可自建） | 给失败项定缺陷类型、写意见、关联缺陷单；跨 30 轮看历史；自动分析（[文档](https://reportportal.io/docs/work-with-reports/InvestigationOfFailure/)） | 没有「通过项已审核并绑定证据」的状态 |
| Allure TestOps（商业） | 静音、缺陷聚合、关联缺陷单（[文档](https://docs.qameta.io/allure-testops/use-testops/results-and-analytics/defects/)） | 评审流程只针对用例定义，不针对运行结果 |
| Kiwi TCMS（GPL-2.0，可自建） | 每次执行的状态、意见、附件，有 API（[文档](https://kiwitcms.readthedocs.io/en/latest/modules/tcms.rpc.api.html)） | 没有逐步骤的状态，监测点只能拆成单独的用例 |

**结论**：已经有自己平台看板的团队，最省事的是在看板里加一张「审核表」，按上面的键存，再加「哈希一致才沿用」这一条规则。ReportPortal 适合做失败分诊，可以和审核表并存。

**demo 里的实现**（平台里照搬规则即可）：

**审核粒度：整条用例。**

- 每条用例只有「通过 / 不通过」两个按钮；选了不通过，出现一个文本框写原因（最多 500 字，也可以不写），这就是返工项。不逐个监测点去勾。
- 结论点了就记下，不用逐条保存。
- 审核看的是这条用例测得对不对：步骤翻得对不对、框的地方对不对、判定合不合理。和运行通过与否无关：运行失败的用例，审核可以是「通过」（失败成立，证据正确）。
- 审完点「保存审核结果」，下载一个新文件，审核结论写在里面。没审完也能保存，不通过没写原因也能保存。
- 不记录审核人。需要「谁审的」签名的版本留在 `review-signature` 分支。
- 记录绑定这条用例全部截图的 sha256。返工后，截图都没变的用例结论沿用；有一张变了，这条就要重审。

**流转：一个文件发出去，一个文件收回来。**

```
出报告（一轮一个审阅包）──发给评审人──▶ 下载后用浏览器打开，逐条点「通过 / 不通过」
       ▲                                         │ 审完点「保存审核结果」，下载新文件
       │                                         ▼        （审核结论写在新文件里）
带 --reviews 重新出报告 ◀── 合并进存档 ◀── 你收到后：双击直接看，或者跑 reviews 命令批量收
```

**「多级页面」又要「能保存结果」，技术上怎么做**：

| 难点 | 做法 | 依据 |
|---|---|---|
| 多级页面又要是一个文件 | 不是几个 HTML 互相嵌套，而是一个 HTML 里放「总览」和每条用例的视图，用地址里的 `#编号` 切换。浏览器的前进后退照常能用 | — |
| 图片要跟着文件走 | 截图转成 base64 放在文件里，每张只放一份；进到哪条用例，才把那几张放到页面上 | — |
| 浏览器不能改写自己打开的本地文件 | 「保存」就是生成一个新文件：<br>1. 页面加载时，脚本留一份原始 HTML；<br>2. 保存时只替换其中的审核数据块；<br>3. 用 Blob + `<a download>` 下载。<br>单文件 HTML 应用 TiddlyWiki 的默认保存方式也是「下载一份新副本」 | MDN [`download`](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/a#download)、[`createObjectURL`](https://developer.mozilla.org/en-US/docs/Web/API/URL/createObjectURL_static)；[TiddlyWiki: Saving](https://tiddlywiki.com/#Saving) |
| 想直接覆盖原文件 | File System Access API 的 `showSaveFilePicker` 能做到，但只有 Chrome / Edge 支持，Firefox、Safari 不支持，第一次还要用户自己选文件。所以默认用下载 | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Window/showSaveFilePicker)、[caniuse](https://caniuse.com/native-filesystem-api) |
| 审到一半关掉 | 草稿存在浏览器的 localStorage 里，下次用同一个浏览器打开会自动接着审。本地文件的 localStorage 各浏览器行为不同，Chrome 里所有本地文件共用一份。所以草稿的键带上「这一轮的编号 + 是否已保存过」，几个审阅包互不干扰。草稿只存审核结论，几 KB | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Window/localStorage#description)、[Eric Lawrence](https://textslashplain.com/2019/10/09/navigating-to-file-urls/) |
| 换电脑接着审 | 草稿不跟着走。先「保存审核结果」保存一份（没审完也能保存），到另一台电脑打开这份接着审 | — |
| 收回来要能被程序读 | 审核结论是文件里一段 JSON（`<script type="application/json" id="ek-reviews">`），回收命令直接解析 | — |

**收回来怎么看**：

- 双击发回的文件：总览顶部写着审核是什么时候保存的，筛「审核不通过」「运行未通过」「未转化」就是要处理的。
- 一次收好几份、要存档时用命令：`python -m evidence_kit.reviews 收到的/*.html --save reviews.json`。下面是 demo 实际输出：

```
【回归 · 注入缺陷：保存提示文案错、点用例名不跳转（应失败）】审核保存于 2026-11-28 19:50:30
审核不通过，需要返工（2 条）
  TC-001  新建用例并保存
      原因：2.1 框住的是整个提示区，应只框提示文字
  TC-005  点用例名进入详情
      原因：（没写）
运行未通过（2 条）
  TC-001  新建用例并保存  运行失败，人工审核：不通过
  TC-005  点用例名进入详情  运行失败，人工审核：不通过
未审（1 条）
  TC-008  搜索不存在的用例名
未转化，没运行（2 条）
  TC-009  导出用例为 Excel  还没翻译成形式化步骤
  TC-010  修改用例优先级  形式化步骤已写好，代码还没写
```

- 下次出报告带上 `--reviews reviews.json`：截图都没变的用例沿用结论；有一张变了的显示「需重审」，并写明上次的结论和时间。
- **200 条的规模，HTML 行不行**：一个文件装一整轮不行，要按批出包。
  - 实测 5 张真实上位机截图（1920×1032）：PNG 平均 224 KB。base64 内嵌后再大三分之一。
  - 一轮 200 条、每条 7～10 张，约 1400～2000 张，一个文件会到 400～600 MB，浏览器打不开，也发不出去。
  - `python -m evidence_kit.report out/regression -o site --per 20`：按套件顺序每 20 条一个审阅包，序号仍按整个套件算（第 23 / 200 条）。一包约 140～200 张、40～60 MB，正好对应「一批 20 条」的转化和审核节奏。几包的审核按「用例 + 截图哈希」存，回收时合在一起。
  - 还能再减一半：同样 5 张图存成 WebP 无损，平均 103 KB，像素逐个一致（实测）。demo 还没做这一步。
  - 长期看，200 条这种量级最好放在平台上在线审，图片按需加载，不用打包下载。
- **200 条怎么发、怎么收回来**：
  - 发出去「分级」：先发一个只有文字和状态的总览（几百 KB），评审人按批下载自己负责的审阅包（每包 20 条）。不用一次下几百 MB。
  - 收回来**只回传审核结论，不回传截图**。审核结论是几 KB 的数据，而且绑定了每张截图的 sha256；截图你这边本来就有，对得上哈希就是同一张。把截图再打包传回来，几十上百 MB 来回传，没有多出任何信息。
  - 你提的「审完保存成压缩包发回」也能用，好处是一个文件里什么都有；代价是每包都要来回传一遍图。20 条一包、只审一两包的时候没问题，200 条全量来回就不划算了。
  - 更好的办法是共享盘或平台：审阅包放在共享目录或平台上，评审人直接打开，只交审核结论。
  - demo 实测：8 条用例、21 张截图，审阅包 0.7 MB。
- **为什么用 HTML 不用 Excel**：要保住「原文 → 检测步骤 → 截图」的逐条对照和看大图，HTML 更合适。如果组里习惯用 Excel，可以把审核栏导出成表格，规则不变。
- **给 AI 读**：审阅包不只给人看。
  - 文件开头有一段注释说明结构，紧跟着两段 JSON：`#ek-run` 是全部运行数据（套件、版本、每条用例的原文、对应 testcase、检测步骤、每个断言的预期 / 判定 / 实际 / 运行结果 / 截图 sha256），`#ek-reviews` 是审核结论。
  - 截图的 base64 都放在文件末尾，AI 读前面几十 KB 就拿到全部文字内容，不会被图片数据淹没。
  - 要让 AI 看截图：`python -m evidence_kit.reviews 某个.html --dump 导出目录`，导出 `data.json` 和一张张 PNG，导出时逐张校验 sha256。
- **离线审还是在平台上审**：
  - 离线审阅包不依赖平台改造，现在就能用，文件发给谁都能打开。但文件谁都能改，做不到真正「锁死」。
  - 要「审核通过后彻底锁死」，得在平台上做：登录身份、审核记录存库、通过后只读，要改只能重新跑一轮、重新审。
  - 两种方式用的是同一套规则（整条用例、绑定截图哈希）。平台方愿意接时，「保存审核结果」换成调用平台接口，「回收」换成查库；审阅包仍然可以用作离线快照。
- **自测**：
  - `tests/test_review_binding.py` 覆盖哈希绑定（证据一致沿用、有一张截图变了需重审、从未审过）；
  - `tests/test_review_package.py` 覆盖往返（生成 → 保存 → 回收 → 带存档重出报告：截图没变就沿用，变了就需重审）、不写原因也能保存、导出给 AI（截图哈希校验）。

---

## 11. 报告怎么呈现：对应仓库里哪条 testcase、原文翻成了几个检测步骤、每个预期对哪张截图

**原则：**
- 只放评审要用的信息，不放引导性、解释性的文字，也不展示代码。
- 每条用例写明对应仓库里的哪个 testcase。
- 原文翻成了哪几个检测步骤、各有几个断言，一张表说清。
- 每个断言一行，对着自己的截图。
- 没跑通的一眼能看出来：运行失败的标在失败的那个监测点上；还没转化的用例照样列出来，标「未转化」。
- 框架已经保证的东西不再显示。比如「截图数 = 监测点数」由框架强制，对不上用例直接判失败，报告里就不再列截图数。
- 界面固定浅色。

一份审阅包（单个 HTML）里分两层：

**总览**只给状态，不给细节（失败在哪、为什么不通过，都在用例页里），只有三层：

- 头部：时间、套件名称、上位机版本、VI 版本。版本由项目层在建立前提时记下（`add_versions`），两个都必须是已确认版本，否则整轮中止。
- 统计和筛选合成一行：用例数；运行（通过 / 未通过 / 未转化）；审核（通过 / 不通过 / 未审）。点哪个数字就只看那些用例，再点一次取消；右边是按编号或标题搜索。
- 表格：每条用例一行，按套件清单的顺序排，列有序号、编号、标题、运行结果、人工审核、耗时。运行结果和人工审核只显示状态标签。
- 右上角：已审几条、「下一条未审」、「保存审核结果」。

**用例**：从上往下就是评审的顺序，结论在最后。

1. 头部：编号、标题、运行结果、人工审核、耗时、**对应 testcase**（比如 `cases/test_case_lib.py::test_create_case`）。
2. 运行失败时，一句话「失败于 2.1：提示『已保存：新建-冒烟』」，点了跳过去；原始报错折叠。
3. **原文 → 检测步骤**：一张表，标题旁写「3 个步骤 · 4 个断言」。每行是原文的一条（操作 n / 期望 n），后面是翻成的检测步骤和断言个数（列出断言编号）。运行失败的步骤标红加 ✘。第一行是前提：原文的前提条件对翻译后的前提。
4. **预期与截图**：两列，每个步骤一行标题，下面每个断言一行。左边是预期、判定、实际，右边是截图。失败的断言左边有红条；没跑到的照样占一行，写「未执行」。
5. **人工审核**：通过 / 不通过；选了不通过就出现一个文本框写原因（最多 500 字，可以不写）。

未转化的用例也有自己的一页：卡在哪一步，以及「原文 → 检测步骤」表（还没翻译的写「未翻译」）。没运行，不用审。

点图放大后，大图旁边显示步骤、预期、判定和实际，可以 ← → 切换。

**说明文字没有歧义的做法**：每张图旁边固定三行，都不让 AI 自由发挥。

| 行 | 来源 | 例子 |
|---|---|---|
| 预期 | 形式化用例原文，按「对象 + 判定 + 值」的句式写 | 提示「已保存：新建-冒烟」 |
| 判定 | 代码按断言类型生成，句式固定 | 文字等于「已保存：新建-冒烟」 |
| 实际 | 代码从页面上读出来 | 「保存失败，请重试」 |

图上只有框和「编号 ✔/✘」。

---

## TypeScript 版（`ts/` 目录，`@playwright/test`）

公司平台上的用例是 TypeScript，所以框架有一份 TS 实现，和 Python 版**共用同一份形式化用例、套件清单、被测系统和版本锁**，规则一条不少，输出的证据格式也一样。审阅包、回收、导出给 AI，都直接用 Python 版的工具，不用再写一遍。

**现在先用 Python 版，项目稳定后再重构成 TS。** 两边成熟度不一样：

- Playwright 本身：TS（Node）版更成熟。官方文档以它为主，测试运行器、fixture、项目分组、报告插件、截图基线比对（`toHaveScreenshot`）都是它先有，有的 Python 版至今没有（见第 9 节）。
- 这套框架：Python 版更成熟。所有防线和三条用例的复盘都是先在 Python 版上做出来的；TS 版是移植的，自测场景一样多，但用得少。

重构时只换「用例代码」这一层：形式化用例、套件清单、给 AI 的规则和提示词、证据格式、审阅包都和语言无关。GitHub 的 CI 一直在跑 TS 版，保证重构时拿来就能用。

**截图和标重点是代码工具做的，不是 AI 现画，也不是人手截。** 用例里只准用 `ev.check` 这类调用，一次调用做完断言、画框、截图、校验框的位置。

```bash
cd ts
npm ci
npx playwright install chromium                 # 或者用本机 Edge：PW_CHANNEL=msedge
npm run typecheck                               # 类型检查
npm run test:rules                              # 规则自测 18 个场景 + 收尾对账 4 个
npx tsx src/cli.ts --specs ../demo/specs --tests demo --suite ../demo/suites/regression.yaml   # 运行前检查（不开浏览器）
npx playwright test --project=regression        # 框架 + 回归（--project=smoke 就是框架 + 冒烟）
cd ../demo && python -m evidence_kit.report ../ts/out/regression -o site   # 出审阅包：和 Python 版同一个工具
```

| | Python 版（`demo/evidence_kit`） | TypeScript 版（`ts/src`） |
|---|---|---|
| 一个监测点 | `ev.check("2.1", locator, text="已保存")` | `await ev.check('2.1', locator, { text: '已保存' })` |
| 地址跳转 | `ev.check_url("1.1", page, pattern, focus=…)` | `await ev.checkUrl('1.1', page, /pattern/, { focus })` |
| 数据核对 | `ev.check_data("3.1", "数据源", rows, match, count=1)` | `await ev.checkData('3.1', '数据源', rows, row => …, 1)` |
| 用例对应哪条形式化用例 | `@pytest.mark.case("TC-001")` | 标题以编号开头：`test('TC-001 新建用例并保存', …)` |
| 前提条件 | conftest.py 里的 fixture | `test.extend` 定义的 fixture（`demo/fixtures.ts`）；词表里写 `seeded_case`，TS 里叫 `seededCase` 也认 |
| 运行前检查 | 收集阶段（Python 语法树） | `globalSetup` 和命令行（TypeScript 编译器 API） |
| 收尾对账 | `ev` fixture 的 teardown | `ev` fixture 的 teardown |
| 证据输出 | 插件写 `run.json` / `manifest.json` | reporter 写同样的 `run.json` / `manifest.json` |
| 框架 + 套件 | `pytest --suite suites/regression.yaml` | `npx playwright test --project=regression`（每个项目 = 一份套件清单） |
| 版本锁 | `app` fixture 里核对，不对退出码 3 | `globalSetup` 里核对，不对整轮中止 |

已经验证过的（本机和 CI 都跑）：

- 回归 8 条全过，未转化的 2 条照样列出；21 个监测点都框在元素上，截图哈希逐张对得上。
- 同一版本连跑两轮，21 张截图逐字节相同。
- 注入缺陷（提示文案错、点用例名不跳转），对应的 2 条用例失败：失败的那个监测点截红框图，后面的标「未执行」。
- 被测版本不是已确认版本，整轮在开跑前中止。
- 规则自测 18 个场景：少写、多写、重复写监测点，直接 expect，自己截图，固定等待，跳过用例，编号不是字面量，前提的 fixture 没用，标题没编号，套件里有用例库没有的编号，原文漏翻，`from` 引用不存在，用了没登记的数据源，try 吞失败，提前 return，有条件地检查，都在运行前拦下；未转化的用例不报错、标出来。收尾对账 4 个自测和 Python 版相同。

**在公司里怎么用**：

1. 把 `ts/src` 做成一个包，发布到 GitLab 的包仓库（npm 包可以发到项目或群组的包仓库，CI 里用 `CI_JOB_TOKEN` 认证：[GitLab npm 包仓库](https://docs.gitlab.com/user/packages/npm_registry/)）。各套件仓库装固定版本。
2. 套件仓库里写自己的被测系统层（地址、版本、公共步骤，对应 `demo/sut.ts`）和前提 fixture（对应 `demo/fixtures.ts`）。
3. 平台上原来的每条 `test.spec.ts` 改成：标题以编号开头，检查全部改成 `ev.check*`，删掉过程截图。
4. CI：仓库根目录的 [`.gitlab-ci.yml`](.gitlab-ci.yml) 现在跑的是 Python 版，重构时把作业换成 `ts/` 下的命令（GitHub 的 [`report.yml`](.github/workflows/report.yml) 里有现成的 TS 步骤可以照抄）。

---

## demo：每条结论都能复现

在线报告（CI 每次推送自动生成）：<https://stywzn.github.io/autotest-evidence-kit/>

```bash
cd demo
pip install -r requirements.txt
python -m playwright install chromium          # 或用本机 Edge：加 --browser-channel msedge

pytest tests -q                                                     # 违规写法在运行前被拦下
pytest --suite suites/smoke.yaml --evidence-dir out/smoke           # 框架 + 冒烟
pytest --suite suites/regression.yaml --evidence-dir out/regression # 框架 + 回归
pytest --suite suites/regression.yaml --evidence-dir out/again
python tools/compare_runs.py out/regression out/again              # 同一版本两轮比对
pytest --suite suites/regression.yaml --app-bug wrong_text,no_nav --evidence-dir out/bug  # 注入缺陷，应失败
pytest --suite suites/smoke.yaml --app-bug new_version                              # 未确认版本，整轮中止
python -m evidence_kit.report out/regression out/bug -o site                      # 每轮生成一个审阅包
python -m evidence_kit.report out/regression -o site --per 20                     # 用例多时每 20 条一个审阅包
python -m evidence_kit.reviews 收到的/*.html --save reviews.json                    # 回收发回的审阅包
python -m evidence_kit.reviews 某个.html --dump 导出目录                             # 导出 data.json + 截图，给 AI 读
python -m evidence_kit.report out/regression -o site --reviews reviews.json       # 带上存档审核重新出报告
python tools/naive_repro.py                                         # 复现常见截图问题
```

TypeScript 版（和上面共用同一份 specs、suites、demo_app，见上一节）：

```bash
cd ts
npm ci && npx playwright install chromium
npm run typecheck && npm run test:rules
npx playwright test --project=regression
```

```
demo/
  evidence_kit/        框架（单独发版）：evidence 监测点证据、plugin 插件、lint 静态检查、
                       report 审阅包、reviews 回收审核
  specs/               形式化用例 + 前提条件词表
  suites/              套件清单（冒烟 2 条；回归 = 冒烟 + 8 条，其中 2 条未转化）
  cases/               用例代码 + 项目级 fixture + 公共步骤
  demo_app/            演示用被测系统（可注入缺陷）
  versions.lock.yaml   已确认的被测版本（上位机、VI）
  tests/               框架自测
  tools/               截图问题复现、两轮比对
ts/                    TypeScript 版框架（@playwright/test）
  src/                 evidence 监测点证据、fixtures、reporter、lint 运行前检查、spec 读形式化用例
  demo/                同一批 8 条用例的 TS 写法：sut 被测系统层、fixtures 前提、case_lib.spec.ts
  tests/               规则自测、收尾对账自测
.gitlab-ci.yml         GitLab 流水线（Python 版，含 AI 改动范围检查）
AGENTS.md              给 AI 的转化规则
prompts/               给 AI 的提示词模板：翻译、写代码、打回
```
