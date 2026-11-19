# 「小伴」AI 桌宠 · 产品需求文档（精简版）

<!-- tag: 精简版 · v0.3 -->
<!-- footer: 小伴 · 产品需求文档 v0.3 -->

> 一句话：一个趴在桌面角落的小家伙，替老人记住该记的事，替子女看见该看见的异常。

| 项目 | 内容 |
|---|---|
| 版本 | v0.3（精简版） |
| 日期 | 2026-11-18 |
| 用途 | 大学生软件创新大赛 · 参赛原型 |
| 文档范围 | 用户画像与痛点、三大场景流程、隐私与“不打扰”机制、视觉提示词 |
| 不在本文档内 | 详细交互稿、接口文档、测试用例、商业模式 |

---

## 1. 产品定位

**为谁做**：60 岁以上、居家为主、能独立使用电脑但“怕点错”的老人；以及他们的异地子女。

**解决什么**：老人每天要处理的信息（通知、账单、挂号、快递、社区消息）散落在好几个 App 里，看完就忘；同时，诈骗电话和短信是他们最怕、也最不好意思开口求助的事。子女想关心，却只剩下“吃了吗”。

**怎么解决**：以桌面悬浮窗的桌宠形态常驻，用“少一步”的交互完成信息归档与风险拦截，并给子女一条“不侵入”的安心通道。

**不做什么**（和做什么同样重要）：

- 不做全屏助手，不抢焦点，不常驻摄像头与麦克风
- 不做大模型闲聊消耗时长，陪伴只做“短、暖、有落点”
- 不做健康诊断，不做资金操作，不全量读取相册与通讯录
- 不做子女端的“监控面板”

**形态约束**：Windows 桌面悬浮窗，默认 220×220 px 置顶，可拖拽，可贴边收起为一枚小圆点；空闲时 CPU < 3%、内存 < 300 MB；断电断网时核心场景仍可用。

---

## 2. 核心用户画像与痛点

### 2.1 主画像 · 王阿姨，68 岁，独居，退休教师

- **设备**：Windows 笔记本 + 安卓手机，会用微信、会视频通话
- **一天**：早上买菜，下午看电视，晚上和女儿视频
- **一天里的信息**：社区群通知（体检、停水）、快递短信、电费账单、挂号成功短信、老同学转发的养生文章
- **痛点**：
  1. **看见就忘**——信息在微信里刷过去就找不回来了，纸质通知放桌上被压住
  2. **不敢问**——怕麻烦孩子，也怕被说“这么简单都不会”
  3. **怕被骗**——接到“社保局”电话会紧张，又不好意思直接挂
  4. **字太小、按钮太多**——现有 App 的适老化只是放大字号，流程还是那么长

> 一句话洞察：老人缺的不是功能，是“不费力的下一步”。

### 2.2 主画像 · 李女士，36 岁，异地工作，王阿姨的女儿

- 每天想打个电话，但除了“吃了吗”不知道还能说什么
- 给妈妈装过定位、装过摄像头，被一句“你监视我”顶了回来
- **痛点**：
  1. 想关心，但缺少“具体的话头”和“值得担心的事由”
  2. 装了设备反而更焦虑：一天几十条提醒，全是噪音
  3. 真出事时信息是碎的：电话打不通，不知道该找谁

### 2.3 次要画像 · 老陈，62 岁，刚退休，信息能力强

会用网盘、会装软件，是家里的“技术支持”。价值在于：他是早期种子用户和口碑节点，同时对隐私与性能最敏感，是“不打扰”设计的试金石。

### 2.4 痛点归纳

| 层次 | 老人的痛点 | 子女的痛点 | 现有方案为什么不行 |
|---|---|---|---|
| 信息层 | 信息散、看完就忘、到期才想起 | 不知道爸妈这周有什么事 | 备忘录要自己录入，日历不会用 |
| 安全层 | 分不清真假、怕被骗、不敢挂电话 | 不在身边，往往事后才知道 | 反诈 App 只弹警告，不教下一步 |
| 情感层 | 孤独，但不愿承认 | 想关心，又怕变成打扰 | 摄像头与定位带来“监控感”，被抵触 |

---

## 3. 三大核心场景

### 3.1 场景一 · 信息整理：从“散落的一句话”到“到期能办的卡片”

<!-- fig: assets/flow-1-info.png | 图 1 · 场景一：信息整理主流程 -->

**用户故事**：王阿姨在社区群看到“周五上午 9 点，社区医院免费体检，带身份证”，刷过去就忘了。小伴看见了，问她一句，帮她记下，周五早上提醒她。

**触发条件**：授权范围内的系统通知、剪贴板文本、用户主动粘贴或拖入的截图。

```mermaid
flowchart TD
    A["信息散落在微信 / 短信 / 相册截图 / 纸质通知"] --> B["桌宠待机，按授权读取通知与剪贴板"]
    B --> C{"能变成一件「要办的事」吗？"}
    C -- 否 --> X["静默丢弃：不提示、不入库"]
    C -- 是 --> D["气泡轻提示：「周五 9 点体检，要记下吗？」"]
    D --> E["老人点「记一下」→ 端侧抽取字段"]
    E --> F["生成待办卡片 → 桌面收纳册"]
    F --> G["提前 1 天 / 当天各提醒 1 次"]
    G --> H["办完打勾，或一键转发子女"]
    classDef quiet fill:#F5F3EE,stroke:#C9C4BA,color:#7A766E,stroke-dasharray: 4 3
    classDef done fill:#E7F4EC,stroke:#4C9A6A,color:#26262E
    class X quiet
    class H done
```

**关键设计**：

- 只做“可办理”的信息：有明确时间、地点或动作的（体检、缴费、取件、挂号、开会、生日）
- 一句话确认，绝不问第二遍；8 秒无操作自动收起
- 卡片只有四个字段：什么事、什么时候、在哪、要带什么
- 支持语音查问“我这周有啥事”，回答是一句话加一张卡

**异常与兜底**：

- 识别不确定 → 不主动问，进“待确认”列表，等用户自己打开
- 时间冲突 → 只提示冲突，不自动改期
- 同类提醒连续被忽略 2 次 → 该类目静默 7 天

**成功指标**：卡片创建率、到期完成率、提醒后 24 小时内被处理的比例。

### 3.2 场景二 · 反诈拦截：从“可疑”到“有人陪着处理”

<!-- fig: assets/flow-2-fraud.png | 图 2 · 场景二：反诈拦截主流程 -->

**用户故事**：王阿姨接到“社保局”电话，说她的医保卡异常，要她共享屏幕操作。小伴跳到屏幕中间说“先别转”，并帮她拨通女儿的电话。

**触发条件**：来电号码命中风险库、短信或微信里出现链接、屏幕共享请求、端侧识别到“转账 / 验证码 / 安全账户”等高危话术。

```mermaid
flowchart TD
    A["陌生来电 / 短信带链接 / 对方要求共享屏幕"] --> B["端侧风险打分：号码库 + 话术特征 + 高危动作"]
    B --> C{"是不是高风险？"}
    C -- 否 --> X["低风险只记录；中风险桌宠靠近，不弹窗"]
    C -- 是 --> D["强打断：跳到屏幕中间，大字号 + 语音「先别转」"]
    D --> E["三个大按钮：96110 / 呼叫子女 / 10 分钟冷静期"]
    E --> F["子女收到脱敏告警：只有「疑似诈骗 + 时间」"]
    F --> G["子女回拨，远程陪着老人走完流程"]
    G --> H["事件归档，24 小时内只回访 1 次"]
    classDef quiet fill:#F5F3EE,stroke:#C9C4BA,color:#7A766E,stroke-dasharray: 4 3
    classDef risk fill:#FDECEA,stroke:#D9483B,color:#26262E
    classDef done fill:#E7F4EC,stroke:#4C9A6A,color:#26262E
    class X quiet
    class D,E risk
    class H done
```

**关键设计**：

- 三级响应，只有“高风险”才打断：低风险记录，中风险桌宠靠近加气泡，高风险全屏遮罩加语音
- 打断时必须给“下一步”：96110、找子女、冷静 10 分钟，三选一，不做没有出口的警告
- 冷静期不是锁死：老人可随时取消，但每次取消都会记录并脱敏告知子女
- 不说教：24 小时内只回访 1 次，不反复讲道理

**异常与兜底**：

- 误报 → 一键“这是熟人”，加入白名单，并让老人看到“我记住了”
- 漏报 → 事后可在“安全记录”里回看，并支持一键举报
- 通话中腾不出手 → 语音指令“小伴，帮我打给孩子”

**成功指标**：高危事件阻断率、误报率（目标 < 5%）、老人主动发起“找子女”的比例。

### 3.3 场景三 · 子女关怀：把“监控感”换成“有回应的小事”

<!-- fig: assets/flow-3-care.png | 图 3 · 场景三：子女关怀主流程 -->

**用户故事**：李女士每周收到一张“安心日报”：妈妈这周完成了 5 件事、按时吃药 6 天、有一次没回应提醒。她点“打个电话”，小伴在妈妈那头轻轻提醒：“闺女想你了。”

**触发条件**：子女端绑定后按设定节奏运行；异常事件即时触发。

```mermaid
flowchart TD
    A["子女用手机扫一下，绑定「爸妈的桌宠」"] --> B["设定关怀项、免打扰时段、提醒频率"]
    B --> C["桌宠每天汇总「今日小结」：完成 / 未响应 / 风险"]
    C --> D{"有需要子女知道的异常吗？"}
    D -- 否 --> X["每周 1 次「安心日报」，不推送"]
    D -- 是 --> E["即时推送子女，并给出 1 个具体建议动作"]
    E --> F["老人这头：桌宠陪着聊两句，一键「找孩子」"]
    F --> G["子女点「已联系」，事件闭环"]
    classDef quiet fill:#F5F3EE,stroke:#C9C4BA,color:#7A766E,stroke-dasharray: 4 3
    classDef caution fill:#FDECEA,stroke:#D9483B,color:#26262E
    classDef done fill:#E7F4EC,stroke:#4C9A6A,color:#26262E
    class X quiet
    class E caution
    class G done
```

**关键设计**：

- 默认安静：日报“可查不推送”，只有异常才推
- 只给结论与动作，不给原始数据（详见 4.6）
- 老人有一票否决权：任一关怀项，老人可单独关闭，子女端显示“已关闭”而不是“未完成”
- 反向连接：子女发起关怀后，老人收到的是“陪伴”，不是“任务”

**异常与兜底**：

- 长时间未响应 → 先本地提醒，再通知子女，最后建议联系邻居或社区
- 子女查看过频 → 提示“本周已查看 12 次，要不要直接打个电话？”

**成功指标**：日报打开率、由日报触发的通话次数、“关闭关怀项”的比例（越低越好）。

---

## 4. 隐私安全与“不打扰”机制

这一章是产品的护栏：**能力越强，越要克制。**

### 4.1 数据分级：什么数据可以离开这台电脑

| 级别 | 数据 | 存放 | 是否上云 | 保留期 |
|---|---|---|---|---|
| L0 公开 | 天气、节假日、通用反诈话术库 | 本地缓存 | 只读同步 | 7 天 |
| L1 低敏 | 待办标题、提醒时间、完成状态 | 本地加密库 | 可选（端到端加密） | 90 天 |
| L2 敏感 | 截图原文、通知原文、通话号码 | 仅本地，加密 | 永不上传 | 处理后即删（默认 24 小时） |
| L3 极敏 | 身份证号、银行卡、验证码、人脸、声纹 | 不采集 | 不上传 | 不存储 |

原则：**L2 只在本机变成“结论”，上云的永远只是结论。**

### 4.2 端侧优先架构

- 识别、抽取、风险打分全部由端侧小模型完成（量化后 < 1.5 GB，可离线）
- 云端只做两件事：模型更新、子女端加密消息中转（不含内容）
- 断网可用：核心三场景在无网状态下仍能运行，只失去子女推送
- 提供“离线模式”总开关：一键断开所有云连接，功能降级但可用

### 4.3 不打扰四原则

1. **静默是默认值**：所有主动提示默认关闭，用户开启后才工作；不确定就不说话。
2. **注意力预算**：每天主动打扰不超过 3 次；单次不超过 8 秒；连续 2 次被忽略，当天不再主动出现。
3. **渐进披露**：先动作（桌宠歪头），再气泡（一句话），最后才是全屏——全屏只留给 P0。
4. **可撤回、可解释**：任何一次提醒都能撤回，并能回答“你为什么提醒我”。

### 4.4 打扰分级

| 级别 | 场景 | 表现 | 频率上限 |
|---|---|---|---|
| P0 打断 | 高风险诈骗、正在进行的转账或屏幕共享 | 全屏遮罩 + 语音 + 三个大按钮 | 不设限（仅真实高危） |
| P1 提醒 | 今天到期的待办、吃药 | 桌宠动作 + 气泡，8 秒自动收起 | 3 次 / 天 |
| P2 告知 | 周报、已完成的归档 | 托盘红点，不弹窗 | 1 次 / 天 |
| P3 静默 | 低风险信息、识别失败 | 只写本地日志，不呈现 | 不主动出现 |

免打扰：默认 21:30–07:30 静默（P0 除外）；检测到会议或全屏应用时，自动降级为 P2。

### 4.5 权限清单（最小必要）

| 权限 | 用途 | 是否必需 | 拒绝后的降级 |
|---|---|---|---|
| 通知读取 | 识别快递、账单、挂号短信 | 可选 | 只能手动粘贴 |
| 剪贴板 | 识别用户复制的时间与地址 | 可选 | 手动输入 |
| 屏幕截图 | 反诈时判断是否在共享屏幕 | 可选 | 仅靠话术特征 |
| 麦克风 | 语音指令（唤醒词本地识别） | 可选 | 纯点击操作 |
| 通讯录 | **永不申请** | — | — |
| 相册 | **永不申请**（仅处理用户主动拖入的图片） | — | — |

### 4.6 子女端“可见性”边界

| 可以看见 | 不可以看见 |
|---|---|
| 待办完成情况（数量与状态） | 待办的具体内容 |
| 用药打卡（是 / 否） | 聊天记录、通话录音 |
| 风险事件等级与时间 | 短信原文、转账金额 |
| 老人主动发起的“找孩子” | 位置轨迹、实时屏幕 |
| 关怀项的开与关 | 老人关闭它的原因 |

一句话：**子女看到的是“结论和动作”，不是“数据和过程”。**

### 4.7 合规与可审计

- 遵循《个人信息保护法》：单独同意、最小必要、可撤回、可导出、可删除
- 首次启动三屏说明（做什么 / 不做什么 / 数据去哪），一屏一确认，可跳过但会记录
- 本地“隐私日志”：每一次数据被谁、在什么场景读取，老人和子女都能查
- 所有主动提示可回溯：“这条提醒是基于哪条信息”，点开即可看到来源与删除入口
- 适老化：字号不小于 18 pt，对比度不低于 4.5:1，所有操作用“一屏一步”完成，并支持语音

---

## 5. 关键指标

| 类型 | 指标 | 首版目标 |
|---|---|---|
| 北极星 | 每周被完成的信息任务数（人均） | ≥ 3 |
| 价值 | 高危事件被成功阻断次数 | 记录并在评审中展示 |
| 体验 | 主动提醒的接受率（未忽略、未关闭） | ≥ 60% |
| 克制 | 日均主动打扰次数 | ≤ 2 |
| 信任 | 关闭主动提醒的用户比例 | ≤ 10% |
| 留存 | 次周留存 | ≥ 45% |

---

## 6. 风险与取舍

| 风险 | 影响 | 应对 |
|---|---|---|
| 识别不准、误报打扰 | 老人关掉主动提醒，产品失效 | 高置信度才提示；不确定进“待确认”；误报一键纠正 |
| 反诈误拦熟人来电 | 信任崩塌 | 白名单 + 冷静期可取消 + 事后解释 |
| 端侧模型太重 | 老电脑跑不动 | 量化 + 按需加载 + 低敏云端兜底 |
| 子女端变成监控 | 老人抵触、卸载 | 可见性边界写进产品，默认最严 |
| 老人不会安装、不会授权 | 冷启动失败 | 子女远程协助 + 扫码一键配置 |

---

## 7. 原型期节奏

| 阶段 | 周期 | 交付 |
|---|---|---|
| M1 | 2 周 | 桌宠悬浮窗 + 待机 / 思考动画 + 基础托盘 |
| M2 | 3 周 | 信息整理闭环：识别 → 卡片 → 提醒 |
| M3 | 3 周 | 反诈三级响应 + 子女端绑定与日报 |
| M4 | 2 周 | 隐私中心 + 全链路走查 + 演示脚本 |

---

## 附录 · Midjourney 3D 桌宠提示词

五条提示词采用“同一角色 + 同一套材质光影 + 同一构图”的写法：第 1 条出角色基准图，第 2–5 条分别对应待机、思考、警报、温馨四种状态，用基准图做角色参考即可保持形象统一。

### A.1 通用风格串（每条都必须带）

**角色描述** `CREATURE`：a palm-sized round dumpling-shaped desktop pet, two big glossy dark eyes with warm highlights, tiny stubby arms and feet, a small leaf-shaped antenna on top of its head, a tiny stitched smile, no clothes

**材质光影** `STYLE`：soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream and apricot palette with a single teal accent, soft studio softbox lighting with gentle rim light, subtle contact shadow, clean pure white seamless background, centered composition, generous negative space, high detail, octane render, 8k

**统一负面词** `--no`：text, watermark, logo, extra limbs, extra characters, busy background, photorealistic human, harsh shadows

### A.2 五条提示词

**01 · 角色基准图（先出这张，作为后续的角色参考）**

> character design reference sheet, the same `CREATURE`, shown in front view, three-quarter view and side view, plus one face close-up, arranged in a clean grid, `STYLE`, product presentation sheet, consistent proportions and volume, no labels --ar 3:2 --style raw --v 7 --no text, watermark, logo, labels, extra characters, busy background

**02 · 正常待机**

> the `CREATURE` sitting calmly at the bottom-right corner of a tidy desktop, idle pose, gently blinking, antenna glowing faint teal, soft breathing posture, a warm morning sunbeam from the left, light oak desk surface with a soft contact shadow, shallow depth of field, cozy and calm mood, desktop pet UI asset, `STYLE` --ar 1:1 --style raw --v 7 --cref `<01 的图片链接>` --cw 100 --no text, watermark, logo, extra limbs, busy background

**03 · 认真思考**

> the `CREATURE` sitting with one stubby arm resting on its chin, head tilted, eyes looking up and to the left, three tiny floating dots above its head, small translucent amber holographic cards orbiting slowly around it, warm amber inner glow, focused but friendly expression, `STYLE` --ar 1:1 --style raw --v 7 --cref `<01 的图片链接>` --cw 100 --no text, watermark, logo, extra limbs, busy background

**04 · 警报闪烁**

> the `CREATURE` in alert state, leaning forward protectively, eyes wide and glowing warm red, antenna flashing red, a translucent pulsing red warning ring around its body, a small glowing shield hologram in front of it, urgent but not frightening, red-orange rim light, `STYLE` --ar 1:1 --style raw --v 7 --cref `<01 的图片链接>` --cw 100 --no text, watermark, logo, extra limbs, busy background

**05 · 温馨互动**

> the `CREATURE` hugging a tiny glowing heart with both stubby arms, eyes closed in happy curved arcs, faint blush on its cheeks, soft peach-pink glow, warm bokeh in the background, tender and safe feeling, `STYLE` --ar 1:1 --style raw --v 7 --cref `<01 的图片链接>` --cw 100 --no text, watermark, logo, extra limbs, busy background

### A.3 使用要点

- **锁角色**：v7 用 `--oref <url> --ow 100`，v6.1 用 `--cref <url> --cw 100`，强度不够就调到 100–150
- **锁风格**：另存一张最满意的待机图作 `--sref <url>`，`--sw 60` 起调；同一套 `--seed` 有助于构图稳定
- **锁色板**：奶油 `#F7E3C9`、杏 `#F0B07A`、青 `#5FA8A0`、警报红 `#E4573F`，四张图不要出现新色相
- **出图后**：去背成透明 PNG，统一裁切为 512×512，桌面端按 25 fps 播放四帧循环
- **一致性自检**：四张图并排看，头身比、眼睛间距、天线角度、材质高光必须一致；不一致就回到 01 重出基准图
