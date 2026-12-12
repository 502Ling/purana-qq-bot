# PURANA_ECUST

> 自主设计的 **QQ 机器人代理网关（Agent Gateway）** —— 把 QQ 消息智能分流到「本地命令 / 本地 AI 网关 / 学校大模型网关」三路，双协议支持，生产可用。Python 从零实现，仅依赖 QQ 官方开放平台协议。

**技术栈**：Python · asyncio · QQ 开放平台官方 WebSocket · OpenAI 兼容 API

**核心特性**：
- 🔀 **智能路由门房**：以 `router.py` 纯函数做消息分流——斜杠命令本地处理、普通对话转发 AI 网关、特定命令直连裸模型，职责单一、可测试
- ⚡ **并发不堵**：消息后台并发分发（同人严格保序），慢消息先回执后答复（`msg_seq` 续接），体验流畅
- 🔒 **权限与防刷**：命令权限分层 + 滑动窗口限流，非管理员动作被严格约束
- ♻️ **健壮连接**：心跳 / 断线重连 / 鉴权 token 缓存，长连接稳定
- 🔧 **兵器级工程配套**：开发自动重载（崩溃退避拉起）、隐藏后台常驻、错误日志分档提示、连通性诊断脚本

**定位**：这是**自研的 QQ 机器人底座**（门房架构）。真正的"人格/记忆/工具"由转发到的 AI 网关承担，本仓库负责连接、路由、并发行、权限、运维。

---

## 架构

```
手机QQ → QQ 开放平台 ──WebSocket──▶ 本程序
                                     ├─ "/" 开头    → bot/commands.py   本地命令，不回
                                     ├─ 其他消息     → bot/agent.py  → localhost:18789  本地 AI 网关（人格/记忆/工具）
                                     └─ /models 等   → bot/ecust.py  → ECUST 大模型网关（裸模型，可配人设）
```

三条路的职责划分：
- **本地命令** —— 快、稳、不算模型，适合状态/诊断类
- **本地 AI 网关**（默认主路）—— 完整人格 + 记忆 + 工具调用
- **ECUST 裸模型**（可选）—— 不经网关直连学校大模型，按 openid 记住上文，供实验/切换/兜底

## 目录

```
run.py              入口
dev.py              开发用：改代码自动重启
dev.bat             双击就能跑 dev.py
check_models.py     诊断：测 ECUST 各模型连通性
selftest.py         离线自测（复读机 + B站解析 + 开关，不联网）
bot/
  config.py         读 .env
  log.py            UTF-8 日志（本机 GBK 坑）
  router.py         分流判断（纯函数）
  commands.py       斜杠命令表 / 权限
  dispatch.py       消息并发分发（同人保序）
  reply.py          先回执后答复（慢消息不冷场）
  ratelimit.py      滑动窗口限流（/raw 防刷）
  repeat.py         群复读（连续同文本 + 多人 → 复读）
  push.py           定时推送（到点发文字，不烧 token）
  bili.py           B站分享识别（找链接 → 查接口 → 发卡片）
  keys.py           Esc 键监听（优雅退出）
  agent.py          转发给本地 AI 网关（= 人格）
  ecust.py          直连学校网关（裸模型，可配人设）
  history.py        按用户存的对话历史（给裸模型记住上文）
  qq/
    auth.py         取 token + 缓存
    gateway.py      取 WS 地址
    client.py       长连接：心跳 / 事件 / 重连
    api.py          发私聊 / 群消息 / 图文卡片
    mentions.py     群消息 @ 占位符识别与剥离
```

## 跑起来

```powershell
cd D:\CIC\QQbot\PURANA_ECUST
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe run.py
```

跑起来后，在终端按 **Esc** 即可优雅退出（`Ctrl+C` 也可以）。

## 开发（自动重启）

懒得每次手动关了再开？用监督进程：

```powershell
.\venv\Scripts\python.exe dev.py     # 或直接双击 dev.bat
```

- 保存任意 `.py` / `.env` → **自动重启**（venv / __pycache__ / data 不监视）
- 轮询间隔 1 秒（遍历时已剪掉 venv，一次扫描 ~0.3ms，基本无开销；想改就改 `dev.py` 的 `POLL`）
- 子进程崩了自动拉起，且**退避重试**（1→2→4→8→16→30s 封顶，连崩 5 次会提醒）
- 子进程**正常退出（如 `/restart`）→ 1 秒后直接拉起**，不当崩溃处理
- 按 **Esc** 退出（会关掉子进程）
- 子进程里的 Esc 退出会被自动禁用（注入 `PURANA_NO_ESC=1`），免得两个进程抢键盘

配置在 `.env`（照着 `.env.example` 填；`.env` 不进 git）。

## 命令

本地命令（不转发）：

- 公开：`/test502`、`/time`、`/help`、`/raw`、`/forget`（可用 `PUBLIC_COMMANDS` 改）
- 仅管理员：`/echo`、`/models`、`/model`、`/ping`、`/restart`

非管理员发管理类命令会被拒；`/raw` 对非管理员有防刷（`RAW_RATE_LIMIT` / `RAW_RATE_WINDOW`，默认 3 次/60 秒）。

裸模型命令（打学校网关，回复**不是本机人格**，但会记住上文）：

- `/models` — 列出 ECUST 可用模型
- `/model [名字]` — 查看 / 切换当前 ECUST 模型（按 openid 记忆）
- `/raw <内容>` — 用当前 ECUST 模型回答（带上下文，最近 20 条）
- `/ping` — 测当前 ECUST 模型连通性（不记入上下文）
- `/bili` — 查看 / 开关本群的 B站识别（仅管理员）
- `/push` — 查看 / 开关定时推送（总闸 + 单个目标，仅管理员）
- `/whoami` — 显示你的 openid（加管理员白名单用）
- `/restart` — 重启机器人（仅管理员；无白名单时所有人都是管理员）

对话历史存在 `data/ecust_history.json`；人设可用 `.env` 的 `ECUST_SYSTEM_PROMPT` 配。

## 群聊功能

### 复读机（`bot/repeat.py`）

群里没人 @ 机器人、也没人发 B 站链接的普通消息 → 喂给复读机：

- 连续 `REPEAT_MIN_COUNT` 条**完全相同**的文本，且**至少 2 个不同的人**发过 → 触发
  （一个人单刷不算；默认 3 条）
- 触发后不立即发，等 `REPEAT_DELAY` 秒（默认 30）；期间同群出现**不同文本** → 取消
  （话题继续了就不追）
- **同一串只复读一次**，之后继续发相同内容不再触发，直到出现别的文本
- 每个群各自维护状态，互不串扰

⚠️ 复读走的是**主动消息**（不带 `msg_id`）：官方群被动回复窗口只有 5 分钟，
复读本身是延后触发的，早过期了。主动消息受频控限制（未认证 30/qpm、单群 20/qpm）。

### B站分享识别（`bot/bili.py`）

消息里带 B 站链接 → 自动查视频信息 → 回复**纯文本**：

```
某视频标题
UP：某某某　时长：3:21
BV1GUH56pEHj
```

- **BV 号单独一行、不加任何前缀** → 在 QQ 里双击就能复制 → 粘到 B 站 APP 里直接搜
- **默认不带 URL**：QQ 会把 bilibili.com 的链接渲染成小程序预览（点进去是 B 站小程序，
  不是 APP），而这里的目的就是拿到能复制的 BV 号。需要链接时置 `BILI_LINK=1`
- 想发图文卡片（带封面）置 `BILI_CARD=1`（默认 0）
- 官方协议**没有** OneBot 那套 `raw_message` / CQ 码，所以不能照抄那套解析。
  这里的做法是**在事件数据里到处找链接**：`content` / `ark_data.fields.jump_url` /
  `msg_elements[]`（引用消息）/ `attachments[].url`
- 短链（b23.tv）跟一次 302 拿 BV 号（只读 Location，不下载页面）；结果按短链缓存
- 拿不到封面 / 卡片发失败 → 自动退回纯文本，**不会让整条消息发不出去**

开关（`.env`）：

| 变量 | 作用 |
| --- | --- |
| `BILI_ENABLE` | 总闸，`0/false/off` = 全关 |
| `BILI_MODE` | `black`（默认，默认开）/ `white`（默认关，只开名单里的群） |
| `BILI_OFF_GROUPS` | 黑名单初值（群 openid，逗号分隔） |
| `BILI_ONLY_GROUPS` | 白名单初值 |
| `BILI_CARD` | `1` = 发图文卡片；默认 `0` = 发纯文本 |
| `BILI_LINK` | `1` = 回复里带完整 URL；默认 `0` |

名单持久化在 `data/bili_off.json`，运行时用 `/bili on` / `/bili off` 改（仅管理员）。
私聊不受按群开关影响（只看总闸）。

### 富媒体 / 看图（`bot/media.py` + `bot/attachments.py`）

发图、收图、模型看图，三条链路都通了（QQ 官方协议 `msg_type=7`）。

#### 发图

- `/image <图片网址>` —— 发一张公网可访问的图（域名要在白名单里）
- `/image <图片名>` —— 发 `data/images/` 目录里固定放的图（.png/.jpg）
- **模型回复里出现「单独一行的图片网址」→ 自动把图发出去**（网址从文本里删掉，避免重复）

内部流程（两步，不能省）：

1. 上传：`POST /v2/{users|groups}/{id}/files` → 拿 `file_info`（不透明串，直接透传）
2. 发送：`POST /v2/{users|groups}/{id}/messages`，`msg_type=7` + `media.file_info`

⚠️ **file_info 有 ttl**（响应里 `ttl: 300` = 5 分钟后失效，0 = 长期），**不能缓存复用**，
每次发图都现传现发。单聊和群聊的上传接口互相隔离（群上传的只能发群）。

上传方式三种，按大小自动选：

- **URL 上传**：传公网 URL，QQ 服务端去下载（适合模型给的图）
- **二进制直传**：base64，**上限 5MB**（适合本地小图）
- **分片上传**：>5MB 走这条（预上传 → 逐片 PUT → 确认 → 合并）

格式限制：图片只认 png/jpg（gif/webp 会 850019）→ 自动降级成 `file_type=4`（文件）发出去；
语音只认 silk/mp3/wav，视频只认 mp4。

#### 收图 + 看图（视觉模型）

用户发来的图在 `attachments[]` 里（content 只有文字）→ 下载 → 转 data URL →
喂给 ECUST 的视觉模型（`.env` 的 `VISION_MODEL`）。

- 实测 ECUST 上 **glm-4.7 / qwen3.5 能看图**，deepseek-v4.1-flash 不行
- 本地 OpenClaw 网关（agent 主路）的模型不支持多模态 → 带图的消息自动改走 ECUST 视觉模型
- 图只认官方 CDN 域名（白名单，防 SSRF），单张 ≤5MB，最多 3 张

#### 配置（.env）

| 变量 | 作用 |
| --- | --- |
| `MEDIA_ENABLE` | 富媒体总闸，`0` = 关掉发图 |
| `VISION_MODEL` | 看图用的视觉模型（留空 = 不开看图） |
| `IMAGE_DOMAINS` | 出站图片允许的域名（逗号分隔，默认 qq 系 + bilibili） |
| `IMAGE_DIR` | 固定图片目录（/image 命令用，默认 data/images） |

> 为什么 /image 只发图、不转发用户发的图给 agent：OpenClaw 那边的模型不吃多模态，
> 转过去只会得到一句「看不太清」。用户发图想看，直接带文字问就行（走 VISION_MODEL）。

> **降级链**：`/help` 出图失败 / 没装 Pillow / 发图总闸关了 → 自动退回纯文本，
> 命令不会因为出不了图就失败。

### 随机图片池（`bot/pool.py`）

表情包、壁纸这类图多又记不住名字的场景 —— 把图丢进**子目录**就行，不用改代码。

```
data/pool/            ← 池根目录（POOL_DIR）
├── 表情包/           ← 一个子目录 = 一个池子
│   ├── 开心.png
│   └── 无语.jpg
├── 壁纸/
│   └── 渐变.png
└── 猫/
```

| 命令 | 作用 |
| --- | --- |
| `/img <池子名>` | 随机发一张池子里的图 |
| `/img` | 用默认池子（`POOL_DEFAULT`）随机发一张 |
| `/img list` | 列出所有池子（名字 + 张数） |

实现要点：

- **只有 png/jpg/jpeg 能当图片发** —— QQ 官方图片接口不收 gif/webp/bmp。
  扫描时把它们单独归类，池子里只有 gif 时会明确提示「转成 png/jpg 才行」，
  而不是发一张发不出去的文件糊弄过去
- **别名**：`.env` 的 `POOL_ALIASES`（`表情=表情包`），免得为了一个常用池子专门改目录名
- **模糊匹配**：`/img 表情` 能命中唯一的「表情包」；有歧义时会列候选
- **不连着重图**：同一池子连续抽两次不会抽到同一张（池里只有一张时除外）
- **扫描带缓存**（5 秒 TTL）：刚丢进去的图最多 5 秒后能抽到，**不用重启机器人**
- **防刷**：非管理员限流（`POOL_RATE_LIMIT` / `POOL_RATE_WINDOW`），
  发图会占 QQ 的主动消息频次

#### 配置（.env）

| 变量 | 作用 |
| --- | --- |
| `POOL_DIR` | 池根目录（默认 data/pool） |
| `POOL_ALIASES` | 别名映射，`别名=子目录名`，逗号分隔 |
| `POOL_DEFAULT` | `/img` 不带参数时用哪个池子（留空 = 必须带池子名） |
| `POOL_RATE_LIMIT` | 非管理员每人每窗口最多抽几次（默认 5） |
| `POOL_RATE_WINDOW` | 限流窗口秒数（默认 60） |

> 池子目录在 `data/` 下面（已 gitignore）—— 不会进仓库，也不会让别人 clone 时带上你的表情包。

### 文字转图片（`bot/render.py`）

QQ 的纯文本消息又窄又长，长内容看着费劲。把文字渲染成一张图发出去，体验好得多。

#### 怎么用

- `/help` —— **默认就回图片**（502 定的：手机上看着舒服）
- `/help text` —— 纯文本版（方便复制）
- `/asimg <文字>` —— 把任意文字渲染成图片（**仅管理员**，防刷屏）

渲染效果：深色卡片 + 标题栏 + 自动折行。

#### 实现要点

- **Pillow 是可选依赖**：没装也不影响机器人启动（模块顶层不硬 import）
- **emoji 会被剔掉**：雅黑渲染不了 emoji，会变成豆腐块（□）
- **中英混排不拆词**：中文逐字可断行，英文单词整体不拆（避免 `hel` + `lo`）
- 只用 Windows 自带字体（雅黑 / 雅黑 Bold），不额外拉字体文件
- **字体强制同源**：正文和标题锁同一个字体家族（雅黑 Regular + Bold），
  不各自 fallback —— 否则看着像两种字体
- **强制转简体**：Windows 自带 `LCMapStringW`，不管源文本繁简，出来都是简体
- **渲染缓存**：按内容哈希命名，同一份内容只渲染一次（`/help` 每次都调但内容固定）

#### 配置（.env）

| 变量 | 作用 |
| --- | --- |
| `ASIMG_TITLE` | `/asimg` 渲染时的标题（留空 = 不显示标题栏） |
| `RENDER_THEME` | 配色：`dark`（默认）/ `light` |
| `RENDER_DIR` | 渲染缓存目录（默认 data/render_cache） |

> 装 Pillow：`pip install Pillow`。装不上也不影响其他功能，只是没有图片版命令。

### Phigros 工具（`bot/phigros/`）

查曲、查谱面、发曲绘。**不需要账号、不需要存档、不需要学校 API、也不联网。**

| 命令 | 作用 |
| --- | --- |
| `/pgr song <曲名\|别名\|作曲>` | 查曲 |
| `/pgr random [难度]` | 随机来一首（EZ/HD/IN/AT） |
| `/pgr hardest [难度] [N]` | 定数最高的 N 首（默认 IN 前 5） |
| `/pgr notes <曲名> [难度]` | 音符分布（tap/drag/hold/flick） |
| `/pgr cover <曲名> [难度]` | 发曲绘图片 |
| `/pgr alias <曲名> <别名>` | 加手动别名（仅管理员） |

#### 数据来源：单源共享，不复制

曲库（`songs.csv` / `charts.csv`）和曲绘（331 张 PNG，772MB）**不复制**，
直接引用一份共享的数据 —— 由 `.env` 的 `PGR_DATA_ROOT` 指定：

```
PGR_DATA_ROOT=/path/to/your/phigros-data
```

该目录下要有 `resources/phigros/` 和 `resources/Illustration/`。

**为什么这样设计**：

- 复制一份 = 双份维护 + 多占 772MB（曲绘）—— 不可取
- 引用 = 一处维护，所有部署看到的永远是同一份数据
- **代码里不写死机器路径** —— 真实路径在 `.env`（不进 git），
  所以提交上去不含任何本地路径，别人 clone 下来填自己的路径即可

> ⚠️ **以后的演进路线**（502 定的）：把曲库数据单独挪到中立目录，
> 让所有部署**都**引用它。因为代码走的是配置驱动，
> **搬家时只改 `.env` 一行，代码不用动**。

#### 移植时的改动

1. **路径不写死** —— 原来硬编码 `resources/`，现在从 `PGR_DATA_ROOT` 解析
2. **砍掉依赖存档的子命令** —— bind / unbind / refresh / info / b30 / b30img /
   rks / score / grade 全部没搬（要登录 + 拉云端存档，牵扯账号体系）
3. **发图走官方协议** —— 官方接口只认 `msg_type=7`
   （复用富媒体管道；大图自动走分片上传，>5MB）
4. **不发合并转发** —— 官方协议那套接口这次不碰，文字直接回

曲绘是**只读**的，绝不写共享目录。唯一的写操作是 `/pgr alias`
（往共享 CSV 追加别名 —— 写的是同一份，所以两边互相可见）。

### 定时推送（`bot/push.py`）

到点自动发一段文字，**不烧 token**（纯 asyncio 定时器，常驻进程内）。

| 变量 | 作用 |
| --- | --- |
| `PUSH_ENABLE` | 总闸，`0/false/off` = 全关（运行时也能用 `/push` 改） |
| `PUSH_TIMES` | 触发时刻，逗号分隔，如 `09:00,14:00`；留空 = 不启用 |
| `PUSH_WEEKDAYS` | 星期，`1`=周一 … `7`=周日，支持 `1-5` 或 `1,3,5` |
| `PUSH_TARGET` | 目标，`group:<群openid>` 或 `c2c:<私聊openid>`，多个用逗号分隔 |
| `PUSH_TEXT` | 推送文案；留空 = 用内置的 DeepSeek 错峰提醒 |

开关（和 B 站那套同构，运行时改**不用重启**）：

| 命令 | 作用 |
| --- | --- |
| `/push` | 看状态：总闸 + 每个目标的开/关 |
| `/push on` / `/push off` | 开关**总闸**（一次关掉所有目标） |
| `/push off <序号>` / `/push on <序号>` | 开关**单个目标**（序号从 1 开始） |
| `/push off group:<openid>` | 同上，直接写完整目标串 |

状态存在 `data/push_switch.json`，**文件里的值优先于 `.env`** ——
想回到 `.env` 的设置就删掉这个文件。

⚠️ **目标用的是 openid，不是 QQ 号**（官方协议和 OneBot 不一样）。
群 openid 在 `data/logs/purana.log` 里搜「收到群聊 group=」能看到。

> 功能来自 Nico_21599 的同名模块（那边走 OneBot，目标是 QQ 号）。
> 搬过来时改了：目标支持多个、文本超 400 字自动截断、目标格式认不出来直接丢弃
> （宁可不发，也别把消息发到莫名其妙的地方）。

当前用途：DeepSeek 错峰定价提醒。高峰时段 = UTC 01:00–04:00 / 06:00–10:00
（周一至周五，不含法定节假日）= 北京时间 **09:00–12:00 / 14:00–18:00**，
其余时段（含周末、节假日）半价。

### 群里发命令

群里**不 @ 机器人**也能发命令（可用 `GROUP_COMMAND_ENABLE=0` 关掉）：

- **管理员**（群主 / 群管理员 / openid 白名单）→ 任何命令都响应
- **其他人** → 只响应 `GROUP_COMMANDS` 里列的公开命令（默认 `help,time,choose,echo,whoami`）
- 不在允许范围内的 → **静默忽略**（不在群里刷屏说「只有管理员能用」）

| 变量 | 作用 |
| --- | --- |
| `GROUP_COMMAND_ENABLE` | 总闸，`0` = 群里只能 @ 机器人用命令 |
| `GROUP_COMMANDS` | 其他人在群里能用的公开命令（逗号分隔） |

> 注：群里不 @ 时，**未知命令和无权限的命令都静默**（不刷「未知命令 /xxx」这种提示）。
> @ 机器人时仍然会正常提示。

### 管理员怎么判（两条路，任一成立就算）

1. **群角色**：官方事件的 `author.member_role` 是 `owner`（群主）/ `admin`（管理员）
   → 直接就是管理员。群里最可靠的判据。
2. **openid 白名单**：`.env` 的 `ADMIN_OPENID`，**可以写多个**（逗号分隔）。

⚠️ 官方协议里同一个人在**私聊和群里是两个不同的 openid**（私聊 `user_openid` /
群里 `member_openid`），只有 `author.id` 是跨场景稳定的。所以白名单比对时会拿
`author.id` / `user_openid` / `member_openid` 三个候选值去撞，填哪个都能命中。

不确定自己的 openid 就在 QQ 里发 `/whoami`，会把当前能拿到的所有标识都列出来。

### 群聊上下文隔离

群里按 `group_openid:member_openid` 隔离 session_key，不同群、不同人都不串上下文。

### 群消息的协议限制

- **GROUP_MESSAGE_CREATE**（不 @ 的群消息）需要群主在 QQ 里开启「机器人可获取的群聊消息范围 = 全部消息」，
  否则服务端根本不推这个事件 —— 复读机和 B站识别都依赖它
- 群 @ 机器人（GROUP_AT_MESSAGE_CREATE）永远可用

## 并发与响应（为什么不会堵）

- **并发分发**（`bot/dispatch.py`）：消息收到就丢后台 task，收消息的循环不被堵；
  **不同人并行**（`MAX_CONCURRENT` 封顶），**同一个人仍严格按顺序**（每人一把锁）
- **先回执后答复**（`bot/reply.py`）：`ACK_AFTER` 秒内没算完，就先回一句 `ACK_TEXT`（`msg_seq=1`），
  正式回复再发（`msg_seq=2`）。快消息不会多这一条

## 诊断

报 `fetch_network / upstream=172.17.0.2:3000 / aborted` 这类错，说明是**学校网关到它上游模型**那段断了（超时/负载），不是本地代码。测一下哪个模型活着：

```powershell
.\venv\Scripts\python.exe check_models.py              # 测 .env 的默认模型
.\venv\Scripts\python.exe check_models.py glm-5.3      # 测指定模型（可多个）
.\venv\Scripts\python.exe check_models.py --all        # 测所有对话模型
```

QQ 里也可以用 `/ping` 快测当前模型。

## 后台常驻（关掉 VSCode 也照跑）

双击 **`run_hidden.vbs`** 即可：以隐藏窗口后台启动（先跑 `run.cmd` → `dev.py` → `run.py`）。
Windows 的 vbs 把进程挂在一个隐藏控制台上。

- 启动：双击 `run_hidden.vbs`
- 停止：双击 `stop.cmd`（隐藏运行后没有 Esc 可用）
- 看状态：双击 `status.cmd`（在看跑不跑 + 两个日志的尾巴）
- 看日志：双击 `logs.cmd`（实时滚 `purana.log`）；`logs.cmd dev` 看 `data\dev.log`
- 日志：`data\dev.log`（监督进程输出，UTF-8）+ `data\logs\purana.log`（bot 自己，UTF-8，2MB × 5 份轮转）

⚠️ `.cmd` / `.vbs` 里**只能写纯 ASCII**：cmd 按 GBK 读批处理，UTF-8 中文会把行读乱（已踩：stop.cmd 报“此时不应有 )”）。中文只出现在程序输出里。

⚠️ 切换时先停旧的再起新的——同一个 AppID 只能有一个消费者。

想开机/登录自启，可建计划任务（需管理员确认）：

```
schtasks /create /tn "PURANA_ECUST Bot" /tr "wscript.exe \"D:\CIC\QQbot\PURANA_ECUST\run_hidden.vbs\"" /sc onlogon
```

## ⚠️ 切换注意

同一个 AppID 只能有**一个**消费者。启动本程序前，先停掉 OpenClaw 的 qqbot 插件，
否则两边抢消息、消息可能被处理两遍。

顺序：写好看好 → 停 C# bot → 停插件 → 起本程序。

## 已完成 / 待办

- [x] 骨架 + 鉴权 + 长连接 + 心跳 + 重连
- [x] 斜杠命令本地处理
- [x] 非命令消息转发本地 AI 网关（按 openid 分会话）
- [x] ECUST 裸模型命令（/models /model /raw /forget /ping，带上下文记忆）
- [x] 连通性诊断脚本 check_models.py
- [x] Esc 优雅退出（bot/keys.py）
- [x] 开发自动重启（dev.py / dev.bat，带崩溃退避）
- [x] /restart 命令（管理员；带 dev.py 时交给它拉起，否则 os.execv）
- [x] 并发分发 + 先回执（bot/dispatch.py / bot/reply.py）
- [x] 命令权限分层（PUBLIC_COMMANDS）+ /raw 防刷（bot/ratelimit.py）
- [x] 后台常驻：run_hidden.vbs / run.cmd / stop.cmd / logs.cmd / status.cmd
- [x] 错误日志带到点：异常类型 / 用时 / 响应片段 + 给用户的提示语分档（超时/5xx/4xx 各说各的）
- [x] 群聊地基：群消息收发 / @ 剥离 / 管理员权限 / 引用回复（REFIDX）/ 群上下文隔离
- [x] 群复读机（bot/repeat.py）+ 离线自测（selftest.py）
- [x] B站分享识别（bot/bili.py）+ 图文卡片发送 + /bili 按群开关
- [ ] 图片 / 富媒体消息（msg_type=7，需先上传 file_info）
- [ ] 人设管理 /system、/forget、/balance
- [x] 定时推送（bot/push.py，从 Nico_21599 搬过来，适配官方协议的 openid 目标）
- [x] 定时推送开关（/push：总闸 + 按目标，改完不用重启）

## 官方协议明确做不到的（别再设计）

- 群聊表情表态 —— 官方仅频道支持
- 合并转发 —— 群/私聊都没有这个接口
- 戳一戳 —— 无接口