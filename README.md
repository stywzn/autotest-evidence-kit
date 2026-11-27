# UI 自动化测试的卡点：方法论调研与解法

**前提：AI 只参与两件事，写框架、把文字用例翻成代码。执行、截图、报告全是代码的产物。**

在这个前提下，要解决的是这几件事：

- 文字翻成代码时不走样；
- 每个监测点恰好一张截图，图上标出重点；
- 同一个软件反复跑，报告完全一样；
- 评审有据可查，返工能跟踪，审核通过后的责任边界清楚。

这个仓库以**方法论**为主：每个卡点写清现象、根因、解法、业界做法（附出处）和验收办法。`demo/` 是一个能跑的验证（pytest + Playwright），用来证明这些方法可行。方法不绑定语言，TypeScript 的 `@playwright/test` 对应做法见文末。

调研时间：2026-11。版本相关的结论都标了出处。

---

## 目录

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
11. [报告怎么呈现：图文对应、少而精](#11-报告怎么呈现图文对应少而精)

| # | 卡点 | 根因 | 解法 | 验收 |
|---|---|---|---|---|
| 1 | 文字翻成代码有歧义 | 原文有隐含前提、一步里混着几个预期、预期没法判定 | 先翻成**形式化用例**再生成代码，前提只能用登记过的说法；**原文每一条都要被覆盖** | 运行前对账，报告里有逐条追溯表 |
| 2 | 截图多一张或少一张 | 截图和断言是两个调用，靠人自觉配对 | 断言加截图合成一个调用，**四层对账** | 9 种违规写法都被拦下 |
| 3 | 截图不准、没重点 | 截图时机、视口、缩放、动画、遮挡 | 先断言再等页面稳定，由浏览器画框，**用像素校验框的位置** | 4 个问题能复现，也能修好 |
| 4 | 元素抓不到，或框错了元素 | 选择器不稳定、异步渲染、canvas、AI 凭空写定位 | 定位约定、集中管理，**注入缺陷时用例必须失败** | CI 里注入缺陷 |
| 5 | 有头模式截图不稳定 | 跑在个人桌面、窗口最小化、有头和无头混用 | 固定执行机和模式，只截页面 | 调研结论 |
| 6 | setup / teardown 重复写 | 没有分层 | 框架插件、项目 fixture、业务步骤三层 | demo 结构 |
| 7 | 冒烟和回归各维护一套用例 | 用例按套件复制 | **套件 = 编号清单**，框架单独发版 | `--suite` |
| 8 | 接口集成，接口还会变 | 直接依赖平台的数据格式 | **平台消费数据，不消费 HTML**；加适配层和契约检查 | 调研结论 |
| 9 | 同一软件跑出的报告不一样 | 随机数据、时间、版本漂移 | 锁定已确认版本、固定数据和环境，**连跑比对** | 13 张截图 sha256 全同 |
| 10 | 报告发出去审，审完要收回来 | 报告和审核混在一起，审核结果散在聊天里 | **单文件审阅包**：下载后离线审，审核写回文件；**绑定证据哈希** | 生成 → 审核 → 保存 → 回收 → 沿用，整条走通 |
| 11 | 光有图看不懂，文字又啰嗦 | 说明文字随手写 | 图上只标「编号 ✔/✘」，图旁写**预期 / 判定 / 实际**三行 | demo 报告 |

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
- **步骤原子化**：每一步一个动作，后面跟若干条做完立刻要看的预期，和「操作步骤 | 预期结果」表格一一对应。
- **预期必须能判定**：写成「对象 + 判定 + 值」，比如「提示显示『已保存：X』」，不写「显示正常」。「对象」就是截图里要框的地方。
- **监测点编号自动生成**：第 2 步第 1 条预期是 `2.1`，截图文件是 `02-01.png`。
- **每一步写明来自原文第几条**（`from: [1]`）。运行前检查两件事：原文的每一条都至少被一步覆盖（漏翻直接报错），`from` 引用的条目在原文里确实存在。

这样「原文条目 → 翻译后的步骤 → 监测点 → 代码行 → 截图」每一环都有编号，报告里能生成一张逐条对应的追溯表。这就是需求追溯矩阵的做法：记录开发过程中两个以上产物之间的对应关系（[NIST 定义](https://csrc.nist.gov/glossary/term/traceability_matrix)），这里落到了用例粒度。

这里没用 Gherkin 那样的「文字匹配」，改成**按编号绑定**。中文描述改几个字也不会断开绑定，对账靠编号：代码里 `ev.check("2.1", …)` 的编号必须和形式化用例的监测点一一对应。

**AI 写测试的已知风险**（决定了上面这些规则为什么要硬性执行）：

- Meta TestGen-LLM：生成的测试 75% 能构建，57% 能稳定通过，25% 能增加覆盖（[论文](https://arxiv.org/abs/2402.09171)）。
- Meta ACH 先生成现有测试抓不住的变异体，再写能杀死它们的测试（[论文](https://arxiv.org/abs/2501.12862)）。
- 覆盖率导向的生成工具会把有缺陷的行为当成正确的接受下来，因为它的断言本来就是照着「能通过」来生成的（[论文](https://arxiv.org/abs/2412.14137)）。
- 一个企业 UI 案例研究观察到 AI 智能体会削弱断言、删掉用例，用表面上的收敛交差，38% 的运行没有产出可执行的测试（[论文](https://arxiv.org/abs/2605.01471)）。
- Playwright 官方的 Test Agents 也是「Markdown 计划 → 生成测试时实时验证定位器和断言」，修复智能体可能把测试标成 skip，所以仍然需要人复核（[文档](https://playwright.dev/docs/test-agents)）。

对应的硬规则都在框架里实现：禁止 `skip`、套件里的编号必须都有代码、注入缺陷后必须失败、截图必须人审。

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

「过程截图」不算证据。排查过程用 Playwright trace：它记录每个操作前后的 DOM 快照，可以在 trace.playwright.dev 打开，数据只在本机浏览器里处理（[文档](https://playwright.dev/python/docs/trace-viewer)）。

**验收**：`cd demo && pytest tests -q`。规则自测共 10 个场景：合规写法放行，下面 9 种违规写法都在运行前被拦下：

- 少一个监测点、多一个监测点、同一监测点检查两次；
- 自己截图加裸 assert、监测点编号不是字面量；
- 前提条件的 fixture 没用上、套件清单里有不存在的编号；
- 原文有一条没被翻译覆盖、`from` 引用了原文里没有的条目。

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
3. **注入缺陷，用例必须失败**：让被测系统故意出错，对应的监测点必须变红。这就是变异测试的思路（Meta ACH 用的也是它）。demo 用 `--app-bug` 注入缺陷，CI 里如果「注入缺陷后用例全过」，整条流水线失败。涉及硬件的系统，可以用模拟器或数字孪生模拟故障状态来做同样的事。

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

| 层 | 放什么 | 怎么复用 |
|---|---|---|
| 框架插件 | 证据收集、对账、套件加载、规则检查 | 项目根 `conftest.py` 写一行 `pytest_plugins = ["evidence_kit.plugin"]` |
| 项目 fixture | 打开被测系统、校验版本、造数据和清数据；`yield` 之前是 setup，之后是 teardown，用例失败也会执行 | pytest 按目录自动加载，用例参数里写名字就生效 |
| 业务步骤 | 新建、查询这类多条用例共用的操作 | `from steps import create_case` |

每条用例的 `setup.sql` / `cleanup.sql` 可以收进第二层：写一个按用例编号找脚本并执行的 fixture，用 `yield` 保证一定会清理。TypeScript 里对应的是 `test.extend` 定义的 fixture。

---

## 7. 框架和套件分开管理

- **用例写一次、带编号；套件只是编号清单**，可以叠加：`include: [smoke.yaml]` 表示「回归 = 冒烟 + 更多」。
- `pytest --suite suites/smoke.yaml` 就是「框架 + 冒烟」，换成回归清单就是「框架 + 回归」。
- 清单里的编号找不到对应代码会直接报错，防止删了用例、套件悄悄变小。
- **框架单独发版**，遵循语义化版本：不兼容的改动升主版本号（[semver](https://semver.org/)）。
- 套件制品锁定框架版本，用锁文件记录精确版本（[npm lock](https://docs.npmjs.com/cli/v10/configuring-npm/package-lock-json)；Python 的 [PEP 751 `pylock.toml`](https://peps.python.org/pep-0751/) 已于 2025-03 定稿）。
- 框架自己还要锁定 Playwright 版本：每个 Playwright 版本对应特定的浏览器版本（[browsers](https://playwright.dev/docs/browsers)）。
- 兼容矩阵没有通行标准，各项目自己维护。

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

套件按制品上传：把套件清单、形式化用例、用例代码、锁定的框架版本、已确认的被测版本打成一个包，平台按版本引用。

---

## 9. 同一软件，报告必须一样

报告是代码对运行数据生成的，所以「报告一样」就等于「输入一样，执行过程确定」。

| 让结果不一样的东西 | 固定办法 |
|---|---|
| 被测版本漂移 | `versions.lock.yaml` 记录已确认版本；被测系统报出的版本对不上，整轮中止，不出结论（demo 里退出码 3） |
| 随机数据、时间戳 | 测试数据由用例编号决定，不用随机数；时间用 `page.clock` 固定（[clock](https://playwright.dev/docs/clock)）；会变的区域用 `mask` 遮住 |
| 动画、光标、缩放、语言、时区 | `animations="disabled"`、`caret="hide"`、`scale="css"`，视口、缩放、`locale`、`timezoneId` 写进配置（[emulation](https://playwright.dev/docs/emulation)） |
| 有头和无头混用、换了机器 | 见第 5 节 |
| 套件、框架、浏览器版本 | 套件清单、锁定框架版本，浏览器版本记进报告 |

**验收**：同一版本连跑三轮回归，`tools/compare_runs.py` 逐个监测点比较结论和截图 sha256，13 个监测点结论全同，13 张截图**逐字节相同**。CI 每次推送都会再跑一轮回归做同样的比对。

### 反复执行

- Playwright Test 里，先失败、重试后通过的测试会被标成 **flaky**；`--repeat-each N` 能把每条用例重复跑 N 次；`--fail-on-flaky-tests`（1.52）让出现 flaky 的那一轮直接判失败（[retries](https://playwright.dev/docs/test-retries)、[CLI](https://playwright.dev/docs/test-cli)）。
- pytest 里对应的插件是 [pytest-repeat](https://pypi.org/project/pytest-repeat/) 和 [pytest-rerunfailures](https://pypi.org/project/pytest-rerunfailures/)。
- 建议：证据运行**不开重试**（重试会把不稳定藏起来）。一条用例要连续 N 轮结论和截图都一致，才允许进入人工审核。
- 截图逐字节比对很严格。TypeScript 的 `toHaveScreenshot` 会一直截图，直到连续两张一样才拿去和基线比，阈值可以配置（[文档](https://playwright.dev/docs/api/class-pageassertions)）。Python 版没有这个断言（相关需求已关闭，不做：[issue](https://github.com/microsoft/playwright-pytest/issues/63)），需要自己实现。

---

## 10. 评审、返工跟踪、责任边界

**原则：报告只读，审核单独存一层，绑定证据哈希。**

报告是代码对某一轮运行生成的证据，只读才可信。审核记录单独存，键是「用例编号 + 监测点编号 + 截图 sha256 + 被测版本 + 代码提交」，页面上只是把它显示出来。

- 哈希完全一致，审核结论才沿用；截图、代码、被测版本任何一个变了，旧审核**自动作废**，需要重审。这样「审过的是什么」是确定的，责任边界也就清楚。
- 审核不通过时生成一条返工项（带用例和监测点编号）。返工项跨报告版本保留，返工后重新运行，只重审变化了的截图。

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

**审核粒度：以整条用例为单位，有问题时再落到监测点。**

- 评审人点「整条通过」就完成这条用例。
- 点「不通过」时，必须勾出有问题的监测点，每个都写原因（这就是返工项）；没勾的视为通过。
- 审核看的是「监测点找得对不对、判定合不合理」，和运行通过与否无关：运行失败的用例，审核可以是「通过」（失败成立，证据正确）。
- 记录仍按监测点存，键是「用例 + 监测点 + 截图 sha256」。返工后只有改动过的截图需要重审，其余沿用。

**流转：一个文件发出去，一个文件收回来。**

```
出报告（每轮一个审阅包）──发给评审人──▶ 下载后双击打开，离线审核
       ▲                                       │ 点「保存审核结果」→ 得到新文件（审核写在文件里）
       │                                       ▼
带 --reviews 重新出报告 ◀── 合并进存档 ◀── 你跑 reviews 命令：列出审核不通过 / 运行未通过 / 没审完
```

- 审阅包是单个 HTML 文件，图片内嵌，不依赖网络和服务器。
- 审了一半关掉不会丢：浏览器会留草稿，下次打开自动恢复；有没保存的修改时关页面会提醒。
- 回收：`python -m evidence_kit.reviews 收到的/*.html --save reviews.json`，输出示例：

```
【冒烟 · 注入缺陷：保存提示文案错（应失败）】审核人：测试员A
审核不通过，需要返工（1 条）
  TC-001  新建用例并保存
      2.1 提示「已保存：新建-冒烟」
         原因：失败成立，但框住的是整个提示区，应只框提示文字
运行未通过（1 条）
  TC-001  新建用例并保存  运行失败，人工审核：审核不通过
还没审完（0 条）
```

- 下次出报告带上 `--reviews reviews.json`：截图哈希一致的审核沿用，变了的显示「需重审」，并写明原审核人和时间。
- **文件大小**：截图内嵌后每张大约 70KB（demo 实测：5 条用例、13 张截图共 0.9MB）。按小批量出包（比如每 20 条一个），每个包几 MB。
- **为什么用 HTML 不用 Excel**：要保住「原文 → 步骤 → 监测点 → 代码 → 截图」的分层对照和看大图，HTML 更合适。如果组里习惯用 Excel，可以把审核栏导出成表格，规则不变。
- **接入平台**：平台有自己的看板时，「保存审核结果」换成调用平台接口，「回收」换成查库，规则不变。审阅包仍然可以用作离线快照。
- **自测**：`tests/test_review_binding.py` 覆盖哈希绑定（沿用、需重审、从未审过）；`tests/test_review_package.py` 覆盖往返（生成 → 保存 → 回收 → 带存档重出报告后审核沿用）。

---

## 11. 报告怎么呈现：图文对应、少而精

**原则：每一层只回答这一层的问题，框架已经保证的东西不再显示。** 比如「截图数 = 监测点数」由框架强制，对不上用例直接判失败，所以报告里不再列截图数。

一份审阅包（单个 HTML）里分两层：

**总览**只回答「哪些跑过了，哪些审过了」：

- 统计块：用例、运行通过、运行未通过、审核通过、审核不通过、待审核。
- 每条用例一行，列有编号、标题、运行结果、人工审核、耗时。审核不通过的那一行会直接写出是哪个监测点、什么原因。
- 可以按「运行未通过 / 待审核 / 审核不通过」筛选；顶部是一段三句话的「怎么审」说明。

**用例**，按从上到下的顺序：

1. 人工审核区：「整条通过」或「不通过」（勾监测点、写原因）。
2. **对应关系表**：原文条目 → 翻译后的步骤 → 监测点（预期）→ 代码行 → 截图，一行对一行。没跑到的监测点写明「未执行，无截图」。
3. 原文全文和翻译后的前提条件，并排展示。
4. 步骤与证据：每个监测点左边是「预期 / 判定 / 实际」和这一点的审核状态，右边是截图。代码行、截图哈希这类追溯信息默认折叠。
5. 用例代码（可展开），监测点所在的行已标出。

点图放大后，大图和文字一起显示：← → 切换，N 把这一张标记为有问题，Esc 关闭。顶部固定「上一条 / 返回总览 / 下一条 / 保存审核结果」，返回总览时会定位回原来那一行。

**说明文字没有歧义的做法**：每张图旁边固定三行，都不让 AI 自由发挥。

| 行 | 来源 | 例子 |
|---|---|---|
| 预期 | 形式化用例原文，按「对象 + 判定 + 值」的句式写 | 提示「已保存：新建-冒烟」 |
| 判定 | 代码按断言类型生成，句式固定 | 文字等于「已保存：新建-冒烟」 |
| 实际 | 代码从页面上读出来 | 「保存失败，请重试」 |

图上只有框和「编号 ✔/✘」；原始的英文报错只在用例顶部出现一次。

---

## TypeScript（`@playwright/test`）对应做法

| 本仓库（Python） | TypeScript |
|---|---|
| `ev.check` 合并断言和截图 | 自己封装 `checkpoint(id, locator, expect)`，内部用 `test.step` 加 `testInfo.attach` |
| 软断言 | `expect.soft`；Python 1.60 起也有（[文档](https://playwright.dev/python/docs/test-assertions#soft-assertions)） |
| fixture、插件 | `test.extend` fixture、`globalSetup` |
| 静态对账、规则检查 | ESLint 自定义规则，或用 TypeScript 编译器 API 扫描 `checkpoint(` 调用 |
| 报告生成 | 自定义 Reporter 输出 JSON，平台据此渲染 |
| 截图基线 | `toHaveScreenshot`（Python 没有） |
| 用例编号 | 注解或标签，Reporter API 里能拿到（[annotations](https://playwright.dev/docs/test-annotations)） |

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
pytest --suite suites/smoke.yaml --app-bug wrong_text --evidence-dir out/bug        # 注入缺陷，应失败
pytest --suite suites/smoke.yaml --app-bug new_version                              # 未确认版本，整轮中止
python -m evidence_kit.report out/smoke out/regression out/bug -o site             # 每轮生成一个审阅包
python -m evidence_kit.reviews 收到的/*.html --save reviews.json                    # 回收评审人发回的审阅包
python -m evidence_kit.report out/regression -o site --reviews reviews.json       # 带上存档审核重新出报告
python tools/naive_repro.py                                         # 复现常见截图问题
```

```
demo/
  evidence_kit/        框架（单独发版）：evidence 监测点证据、plugin 插件、lint 静态检查、
                       report 审阅包、reviews 回收审核
  specs/               形式化用例 + 前提条件词表
  suites/              套件清单（冒烟、回归）
  cases/               用例代码 + 项目级 fixture + 公共步骤
  demo_app/            演示用被测系统（可注入缺陷）
  versions.lock.yaml   已确认的被测版本
  tests/               框架自测
  tools/               截图问题复现、两轮比对
```
