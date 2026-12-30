# 作业小助手 · study-tracker

本地部署、单家庭的小学生课后任务与学情跟踪工具。家长把老师 / 教练发在群里的通知原文粘进来，AI 拆成任务清单；之后按「编排 → 执行 → 复盘 → 调整」循环跑：孩子按天计时、打勾，家长在周计划里编排课表与负荷，复盘页出周报 / 月报并修正下一轮；孩子端用灵宠养成把「做得好」变成可累积的长期目标。

- **架构**：FastAPI + PostgreSQL + 原生 HTML/CSS/JS。不引入前端框架 / ORM（迁移用手写版本化迁移器）。
- **数据**：存在本机 PostgreSQL 实例（默认 docker 容器 `study-pg`），不上传任何服务器。
- **AI**：两条通道二选一，由 `AI_PROVIDER` 决定——云端 MiniMax 国内站（默认，Key 走环境变量）或本机 LM Studio 里的本地模型（原文不出本机）。**通道未配置时 AI 解析不可用，其余功能全部正常。** 只做通知结构化，不做解题 / 批改。
- **角色**：同一页面内切换孩子端 / 家长端；孩子端看任务、计时、灵宠，家长端编排计划、看统计、管设置。

---

## 1. 功能组成

九个页面，每个页面有独立 URI，可直接打开 / 收藏 / 分享：

| URI | 页面 | 默认角色 | 作用 |
|---|---|---|---|
| `#/board` | 今日 | 共用 | 按日展示进度、待完成 / 已收尾 / 选做分区；计时、改状态、录实际用时、看逾期、晚间三问与每日小结 |
| `#/entry` | 登记 | 家长 | 粘贴通知原文 → AI 解析 → 预览表逐条确认 → 批量入库；支持快速添加培训 / 习惯任务与项目模板 |
| `#/list` | 日历 | 共用 | 月历汇总，点日期看当天详情（含各科用时与当天课外班）；家长端可切「完成情况 / 用时热力图」，孩子端是贴纸册收集册；右上角可进周计划 |
| `#/week` | 周计划 | 家长 | 一周七天的课表、计划项与总负荷；标出超载 / 时段冲突，确认后一键生成本周任务 |
| `#/review` | 复盘 | 共用 | 本周 / 上周 / 本月 / 上月用时与估时偏差、图表；本周课后周报 / 本月月报；孩子端为成长成绩单 |
| `#/pet` | 灵宠 | 孩子 | 九尾狐养成：孵化、喂养、神秘商人、证书墙；圆满后可重开新灵狐 |
| `#/gems` | 宝石 | 家长 | 学习宝石余额、A+ 奖励与手动发放 / 撤销 |
| `#/atlas` | 图鉴 | 家长 | 九尾狐 1~9 尾形态一览（只读） |
| `#/settings` | 设置 | 家长 | 年级、各科 / 各类型预估用时、放学 / 晚餐时间、每日负荷上限、项目管理、家长 PIN、护眼模式 |

> 直接访问 `http://127.0.0.1:8876/board`（不带 `#`）也能打开对应页，后端做了同路径兜底。

### 核心流程

```
① 编排: 粘贴老师 / 教练通知 → AI 拆分 → 预览确认入库 → 周计划编排课表 / 计划项 / 负荷
② 执行: 孩子计时打勾 → 晚间三问 + 每日小结
③ 复盘: 周日复盘 + 本周课后周报 / 本月月报，看各科用时与估时偏差
④ 调整: 据复盘修正下周计划与预估用时，进入下一轮
```

### 作业状态与任务类型

| 状态 | 含义 |
|---|---|
| `todo` | 待完成 |
| `doing` | 进行中（计时中） |
| `done` | 完成 |
| `skipped` | 跳过（算已收尾，但不算完成） |

任务分三类：`subject`（学科作业）、`training`（钢琴 / 篮球等培训项目）、`habit`（阅读 / 整理书包等习惯）。统一进同一张任务表与同一个看板。`is_optional` 标记选做，**进度条的分子分母都只算必做**。

### 页面能力

**今日**：家长端是数据卡 + 可批量操作的任务台，孩子端是大任务卡 + 星星罐。支持一键计时、录入实际用时、截止提醒、逾期任务可见、每天 30 秒晚间三问（难度 / 专注 / 情绪）和每晚小结。

**登记**：粘贴文本后 AI 解析成表格，含科目、选做、预计用时、置信度、原文片段，可逐条勾选、改字段、删草稿行。另有无需通知的「快速添加」，可直接把培训 / 习惯任务加进今天；常用项目提供模板。

**日历**：月历按月汇总（必做 / 选做分开计数），点日期看详情。家长端可切「用时热力图」按当天总用时上色，一眼找出最花时间的那几天。

**孩子端贴纸册（收集册）**：日历格子分五态——贴好啦 / 还差一点 / 贴纸位 / 休息日 / 待揭晓，未来日期显示剪影与「N 项」角标。贴纸有美食 / 宇宙两套主题 × 8 款，按日期轮换、颜色跟学科色走；每累计 10 枚完整贴纸拼成一页（第 10 枚金边），点「拆礼物」领 1 颗能量石放进背包（跨月累计不清零，回退完成不倒扣）。收集条显示本页进度、累计枚数与最长连续，主题可在「美食 / 宇宙」间每月一换；孩子端不再显示家长口径的底部三行图例。

**周计划**（家长端专属）：7 列周视图，显示每天负荷、课表时段、计划项与作业统计；今天是粉框，超载是琥珀边。固定课表按纵向时间轴排版，撞车的时段错开并标红。先维护每周重复的计划项，再预览确认生成本周任务。

**复盘**：本周 / 上周 / 本月 / 上月四个周期，给出每日各科用时、各科占比、估时偏差与规则建议；本周额外展示课后周报（完成 / 时间 / 卡点 / 趋势 / 建议 / 教练一句话），本月展示月报卡。孩子端是勋章墙 + 成长成绩单。

**灵宠 / 宝石 / 图鉴**：宝石与星星双轨——星星按完成发（每天封顶），宝石只来自作业评 A+ 或家长手动发放。宝石可在神秘商人处兑换能量石、神秘蛋、创世雷，用于孵化与喂养九尾狐；每到 3 / 5 / 7 / 9 尾发一张毕业证书，证书永久收藏，圆满后可重开新灵狐；家长端图鉴可查看 1~9 尾形态。

- **宝石页布局**：家长端「宝石」页页签为「宝石发放（默认）/ 活动管理 / 操作审计」，对应地址 `#/gems/grant`、`#/gems/activity`、`#/gems/audit`，可直接复制链接打开对应页签；顶部显示余额、今日已发、本周已发，并在节前 2 天出现节日提醒卡（元旦 / 儿童节 / 国庆节 / 圣诞节 + 2026~2030 农历春节 / 元宵 / 端午 / 中秋），可一键套用活动模板；发宝石时可指定发放日期（默认今天，可选今天及以前用于补发，例如今天补记昨天的练琴）；「最近发放」只列发放记录（默认 6 条可展开，可撤销），原「审计日志」并入操作审计页底部的折叠「余额变动流水」。
- **宝石活动 · 幸运转盘**：家长端「宝石」页 → 「活动管理」页签配置转盘（奖品、概率、每日次数、活动期总次数、起止日期、活动皮肤：圣诞主题 / 元旦新年），表单与历史默认折叠；可先「测试抽奖」按所选皮肤预览效果再发布；孩子端「灵宠」页与「今日」页顶部都会出现横幅，进行中时点进去按活动皮肤渲染转盘抽奖（元旦新年为红金舞台 + 灯笼 + 金屑），已发布但未开始时只显示不可点击的活动预告横幅（提前看到预告但不能参与）；中奖的宝石直接进宝石罐，账本与审计日志留痕。
- **操作审计**：家长端「宝石」页 → 「操作审计」页签（仅家长可见）只列发放给孩子的宝石（家长发放 / A+ 奖励），支持按开始/结束日期、事由（设置页配置的事由 + A+ 奖励）、科目（语文 / 数学 / 英语）筛选，汇总笔数与宝石总数，并按日期 / 科目 / 事由小计；支持导出 CSV、打印、以及家长端内「出示给孩子看」只读全屏模式（孩子端无入口）。

**设置**：年级、各科 / 各作业类型预估用时、放学 / 晚餐时间、每日负荷上限（周计划「超载」的判断线）、项目管理、家长 PIN、护眼模式。

**导出**：设置页可导出全部数据 JSON；接口另提供本周作业清单 CSV（UTF-8 BOM，可直接用 Excel 打开打印）。

---

## 2. 环境要求

| 项 | 值 |
|---|---|
| OS | WSL2 / Linux / macOS |
| Python | 3.12+ |
| 依赖 | `fastapi` `pydantic` `requests` `uvicorn` `psycopg[binary]`（见 `requirements.txt`） |
| 数据库 | PostgreSQL 16。默认用 docker 容器 `study-pg`（`127.0.0.1:5434`），也可用已有实例并改 `DATABASE_URL` |
| Node | 运行服务不需要。只有跑前端集成测试（jsdom）时才需要，见 §6 |

> WSL2 用户的 pip 可能报 `externally-managed-environment`，加 `--break-system-packages`，或用虚拟环境（见下）。

---

## 3. 部署

```bash
#   docker run -d --name study-pg --restart unless-stopped \
#     -e POSTGRES_USER=study -e POSTGRES_PASSWORD=你自己的密码 \
#     -e POSTGRES_DB=study_tracker -p 127.0.0.1:5434:5432 \
#     -v study-pg-data:/var/lib/postgresql/data \
#     --health-cmd="pg_isready -U study -d study_tracker" \
#     --health-interval=5s --health-timeout=3s --health-retries=5 \
#     --health-start-period=10s postgres:16-alpine
#
#   ⚠️ 密码自己定, 别用示例值。定好后把同一个密码填进 .env 的 DATABASE_URL
#      (见下面第 2 步) —— 真实密码只写在 .env, 不进版本库。
#
#   healthcheck 不是装饰。容器 "Up" 不代表数据库能连: Docker 抢不到宿主端口
#   时会**静默丢弃端口发布**, 容器照样 Up 但连不上。healthcheck 让 docker ps
#   直接显示 healthy / unhealthy, 不用再猜。
#
#   要改容器配置只能重建 (Docker 不给已有容器加参数), 数据在具名卷
#   study-pg-data 里, 重建不碰卷 —— 但重建前先备份:
#     pg_dump -h 127.0.0.1 -p 5434 -U study -d study_tracker -Fc -f backup.dump
#   重建后核对行数与内容指纹, 再删旧容器 (见 docs/06-服务启动与自愈.md)。

# 1. 装依赖
pip install --break-system-packages -r requirements.txt

# 或者用虚拟环境（推荐，不污染系统 Python）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# 之后所有命令都在这个环境里跑，或用 .venv/bin/python 代替 python3

# 2. 准备配置
cp .env.example .env
$EDITOR .env          # 填 DATABASE_URL（数据库连接串，含你自定的密码）与 MINIMAX_API_KEY，见第 4 节

# 3. 启动
bash service.sh start
```

首次启动会自动建表（版本化迁移）并写入默认设置，数据落在 PostgreSQL 的 `study_tracker` 库。

---

## 4. 配置

配置有两个来源：**系统环境变量优先**，其次 `.env`（项目根目录，已 gitignore）。

`.env.example` 是完整模板，逐项说明：

| 变量 | 默认 | 说明 |
|---|---|---|
| `AI_PROVIDER` | `minimax` | 首次启动写入设置表的初始解析通道：`minimax`（云端 `MiniMax-M3.1-Flash`）或 `lmstudio`（本机 LM Studio `nanbeige`）。之后在设置页「AI 解析通道」切换即可即时生效、无需重启，且设置页选择优先于本变量；写错的值按 `minimax` 处理并打警告日志 |
| `MINIMAX_API_KEY` | 空 | 云端通道**必填**才有 AI。从 [MiniMax 控制台](https://platform.minimax.cn) 获取。留空则云端通道不可用（设置页可切到本地通道），手动录入仍可用 |
| `MINIMAX_MODEL` | `MiniMax-M3.1-Flash` | 云端模型版本（调用层会按模型名自动适配 M3.1 的 `thinking: adaptive` + `reasoning_effort: low`；旧 `MiniMax-M3` 仍兼容） |
| `MINIMAX_API_BASE` | `https://api.minimax.cn/v1` | 官方 OpenAI 兼容入口（走 `/chat/completions`）；旧根地址 `https://api.minimaxi.com` 仍兼容并自动拼旧端点 |
| `MINIMAX_TIMEOUT` | `120` | 单次调用超时（秒）。内部还有 1 次退避重试，最坏约 `120 + 2 + 120 = 242s` |
| `LMSTUDIO_API_BASE` | `http://127.0.0.1:1234/v1` | 本地通道生效时使用。LM Studio 的 OpenAI 兼容服务地址，写不写 `/v1` 都行。**WSL2 里访问 Windows 宿主机上的 LM Studio 要把 `127.0.0.1` 换成 `host.docker.internal`** |
| `LMSTUDIO_MODEL` | `nanbeige` | 本地模型名。LM Studio 支持简写模糊匹配（`nanbeige` 会命中已加载的 `nanbeige4.3-3b`）；完整 id 用 `curl {base}/models` 查 |
| `LMSTUDIO_API_KEY` | 空 | 可选。LM Studio 默认不校验鉴权，留空就不会发 `Authorization` 头 |
| `LMSTUDIO_TIMEOUT` | `180` | 单次调用超时（秒）。本地小模型可能比云端慢，内部同样有 1 次退避重试 |
| LM Studio 上下文长度 | 模型加载设置里选 `16K`（实际显示 16128） | 本应用用 `/v1/chat/completions`，请求里不能指定 context，需要在 LM Studio 加载模型时设置。单日录入（实测 9.21 样本输入 2254 tokens + 输出 1015 tokens）16K 足够；上限 10000 字的超长粘贴建议 32K |
| `HOST` | `127.0.0.1` | 监听地址。**改成 `0.0.0.0` 才能被局域网其他设备访问** |
| `PORT` | `8876` | 监听端口。与 `run.sh` / `service.sh` / `app/config.py` 一致。**8765 已被 serve_gallery.py 占用，不要改回** |
| `DATABASE_URL` | 无默认，**必填** | 数据库连接串（`postgresql://用户:密码@主机:端口/库名`）。**密码只写在 `.env`，代码与本文档都不留明文**；`.env.example` 里是占位符 `CHANGE_ME`。生产 / 远端换这一行即可 |
| `TEST_DATABASE_URL` | 由 `DATABASE_URL` 派生的 `study_tracker_test` | 测试专用库，避免清表影响真实数据 |
| `DB_WAIT_SECONDS` | `120` | 启动时等 PostgreSQL 就绪的最长秒数。专门用来熬过 Docker Desktop 开机到容器 ready 那几十秒 |
| `DB_INIT_ATTEMPTS` | `5` | 应用侧 `init_db()` 的连接重试次数（指数退避）。用完仍失败就报错退出 |
| `DB_INIT_RETRY_DELAY` | `1` | 应用侧重试的初始退避秒数（逐次翻倍） |

`.env` 解析规则：按 `KEY=VALUE` 逐行，跳过空行与 `#` 注释，不支持引号嵌套；**已存在的系统环境变量不会被 `.env` 覆盖**。

> 关于 `thinking` 深度（仅云端通道）：`MiniMax-M3.1-Flash` 只接受 `thinking: {"type": "adaptive"}`（传 `disabled` 会被 400 拒绝，报 `requires adaptive thinking`），因此调用层对 M3.1 系列固定发 `adaptive` + `reasoning_effort: "low"`（降档省时省 token，不传 `temperature`）。旧的 `MiniMax-M3` 仍按原契约发 `thinking: {"type": "disabled"}` + `temperature: 0.2`。
>
> 本地通道（LM Studio）**不发** `thinking` —— llama.cpp 不认这个字段；改为发 LM Studio 自己的 `reasoning_effort: "none"` 关闭思考。实测 `nanbeige4.3-3b` 在 9.21 真实样本上：不关思考超过 180s 超时，关掉后 `reasoning_tokens=0`、约 10s 返回。本地思考模型的推理过程即使出现在响应的 `reasoning_content` 里，解析也只读 `content`；万一 `<think>...</think>` 混进正文，会在取 JSON 之前先剥掉。

---

## 5. 启动 / 停止

推荐用 `service.sh` 管理。它用 `setsid` 让服务脱离终端，关掉终端或断开 SSH 都不会带走服务。

```bash
bash service.sh start              # 后台启动，默认 127.0.0.1:8876
bash service.sh status             # 运行状态 + 健康检查
bash service.sh logs --lines 100   # 看最近日志
bash service.sh restart            # 重启
bash service.sh stop               # 优雅停止（先 SIGTERM，10s 超时才升级 SIGKILL）

bash service.sh start --port 9000  # 换端口
bash service.sh start --host 0.0.0.0   # 允许局域网访问
bash service.sh start --foreground # 前台跑，Ctrl+C 退出
bash service.sh --help             # 全部参数
```

不带参数直接执行 `bash service.sh` 等同于 `status`。

### PM2 托管（开机自启）

服务也可以交给 PM2 监督（崩溃自动拉起 + 开机自启）：

```bash
pm2 start ecosystem.config.js     # 参数在版本库里, 别写在命令行
pm2 save                          # 持久化进程列表, 重启后自动拉起
pm2 logs study-tracker --lines 100
```

**启动顺序不用你操心**：Docker Desktop 开机比服务慢是常事。`pm2-start.sh` 会在起 uvicorn 之前先等数据库就绪（`scripts/wait_for_db.py`，默认最多等 `DB_WAIT_SECONDS=120` 秒），等待期间进程一直活着，数据库一就绪就自动开始服务，不需要人工干预。

> ⚠️ 别把这套改成"崩了让 PM2 重启"：连接被拒是瞬时的，进程 1 秒内就死，PM2 默认 15 次重试 2 秒内烧光后**永久不再重试**（实测根因修好后也不会自己起来）。`ecosystem.config.js` 里的 `min_uptime` / `max_restarts` / 退避参数都是为这条链配的，改之前先读那里的注释。

### 前台启动（调试用）

```bash
bash run.sh                        # 默认 127.0.0.1:8876
bash run.sh --port 9000
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8876
```

### 运行时产物

都在 `run/`（已 gitignore）：

| 文件 | 内容 |
|---|---|
| `run/service.pid` | 进程 PID |
| `run/service.env` | 实际运行的 HOST / PORT |
| `run/service.log` | stdout + stderr |

`service.sh` 有两处安全设计：停止前会校验 PID 确实是本项目的 uvicorn 进程，避免 PID 被系统回收后误杀无关进程；启动后会等健康检查通过才算成功。

### 局域网访问

```bash
bash service.sh start --host 0.0.0.0 --port 8876
# 另一台设备访问 http://<本机IP>:8876/
```

WSL2 下 Windows 侧需要一条端口转发（`0.0.0.0:8876 → <WSL IP>:8876`）。WSL 每次重启后内部 IP 可能变化，因此配了自动刷新：

- WSL 启动钩子：`/etc/wsl.conf` 的 `[boot] command` 调用 `/usr/local/bin/study-tracker-portproxy-refresh.sh`（项目内留档：[scripts/study-tracker-portproxy-refresh.sh](scripts/study-tracker-portproxy-refresh.sh)）
- 钩子按需触发 Windows 计划任务 `StudyTracker Portproxy Refresh`（最高权限），执行 `C:\Scripts\study-tracker-portproxy-refresh.ps1`，按当前 WSL IP 重建 portproxy 并确保防火墙规则 `study-tracker 8876 (WSL)` 已启用
- 刷新日志：`%USERPROFILE%\study-tracker-portproxy-refresh.log`

> ⚠️ 服务**没有任何鉴权**，改 `0.0.0.0` 等于把数据开放给同网段。仅在可信网络（如家里 WiFi）这么做，且不要暴露到公网。
>
> 另：WSL2 下若 shell 里有 `HTTPS_PROXY`，Python `requests` 会把 `127.0.0.1` 的请求也发给代理并收到 502。访问本机服务需设 `NO_PROXY=127.0.0.1,localhost`（`service.sh` 已内置）。

---

## 6. 测试

```bash
# 1. 先装前端集成测试依赖 (仅 jsdom, 一次即可; 依赖声明在 package.json)
npm install

# 2. 跑测试
python3 -m pytest tests/ -q

# 单独跑纯 JS 回归用例 (不需要 jsdom, 只用 Node 内置模块)
npm run test:js
```

`tests/conftest.py` 会为每个测试分配独立临时数据库并默认关闭真实 AI 调用，所以跑测试不会动你的数据、也不会消耗 token。

覆盖范围：多租户基座与迁移、AI Prompt 与 JSON 解析、入库与去重、看板与进度口径、月历汇总、日结与晚间三问、训练打卡、周计划 / 课表 / 负荷、周报与月报、双角色与星星徽章、孩子端贴纸册收集册（五态 / 收集条 / 拆礼物 / 主题）、灵宠 / 宝石 / 商店 / 证书墙、设置与导出、前端渲染与路由（Node + jsdom）。

> **为什么 `package.json` 要入库**：jsdom 用例是 `pytest.mark.skipif` 保护的 —— 没装 jsdom 时它们**静默 skip**，pytest 依然显示全绿，但前端断言一条都没跑。依赖声明入库后，`npm install` 一步就能补齐。若看到 `-rs` 输出里成片的 `SKIPPED ... 需要 node 与 jsdom`，就是这一步没做。

> `tests/e2e/test_real_ai_parsing.py` 是**手工脚本不是 pytest 用例**（文件内无 `test_` 函数，pytest 收集到 0 条）——它会真打当前配置的 AI 通道（云端消耗额度，本地不消耗），故刻意不转成 pytest。需真实打 AI 时用 `python3 tests/e2e/test_real_ai_parsing.py` 手工跑。

---

## 7. API 速查

### 作业与看板

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（`ai_reachable` 仅表示 Key 已配置，不会真发请求） |
| POST | `/api/parse` | AI 解析通知原文 |
| POST | `/api/assignments/batch` | 批量入库 |
| POST | `/api/assignments/quick` | 快速添加单条任务（培训 / 习惯） |
| GET | `/api/assignments?date=YYYY-MM-DD` | 按日期查 |
| GET | `/api/assignments/calendar?year=&month=` | 按月汇总（必做 / 选做分开计数） |
| PATCH | `/api/assignments/{id}/status` | 切换状态 |
| PATCH | `/api/assignments/{id}/completion` | 录实际用时 |
| PATCH | `/api/assignments/{id}/optional` | 改选做标记 |
| PATCH | `/api/assignments/{id}` | 编辑字段 |
| DELETE | `/api/assignments/{id}` | 删除 |
| GET | `/api/board/today` | 今日看板（`?fallback_rest_day=true` 供孩子端：周末/假期当天无作业时默认回退到最近有作业的日期） |
| GET | `/api/board?date=YYYY-MM-DD` | 指定日期看板 |
| GET | `/api/board/dates?limit=3` | 最近 N 个日期，**"今天"永远在第一位** |

### 项目、日结与训练

| 方法 | 路径 | 说明 |
|---|---|---|
| GET / POST | `/api/projects` | 项目列表 / 新建 |
| PATCH / DELETE | `/api/projects/{id}` | 改名 / 归档 |
| GET | `/api/project-templates` | 钢琴 / 篮球 / 羽毛球 / 阅读 / 习惯模板 |
| GET | `/api/daily-wrap?date=` | 某天小结 + 晚间三问 |
| POST | `/api/daily-wrap` | 保存晚间三问 |
| GET / POST | `/api/training-logs` | 训练打卡查询 / 新建 |

### 周计划

| 方法 | 路径 | 说明 |
|---|---|---|
| GET / POST | `/api/schedule-slots` | 固定课表查询 / 新建 |
| PATCH / DELETE | `/api/schedule-slots/{id}` | 改 / 删课表时段 |
| GET / POST | `/api/plan-items` | 每周重复计划项查询 / 新建 |
| PATCH / DELETE | `/api/plan-items/{id}` | 改 / 删计划项 |
| GET | `/api/week-plan?date=` | 一周课表 + 计划项 + 负荷 + 冲突 |
| POST | `/api/week-plan/generate?date=` | 按计划项生成本周任务 |

### 复盘与报告

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/analytics/review?period=current\|last\|month\|last_month&month=YYYY-MM` | 估时偏差（本周 / 上周 / 本月 / 上月） |
| GET | `/api/analytics/review-time?period=current\|last\|month\|last_month&month=YYYY-MM` | 每日各科用时统计 |
| GET | `/api/weekly-report?date=` | 本周课后周报 |
| GET | `/api/monthly-report?month=YYYY-MM` | 本月 / 指定月份月报 |

### 设置、导出与孩子端

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/settings` | 读设置 |
| PATCH | `/api/settings/{key}` | 改设置（含 `daily_load_limit`） |
| GET | `/api/export` | 导出全部数据（JSON 下载） |
| GET | `/api/export/assignments.csv?date=` | 本周作业清单 CSV（UTF-8 BOM） |
| GET / POST | `/api/kid/stars`、`/api/kid/stars/grant`、`/api/kid/stars/redeem` | 星星余额 / 发放 / 兑换 |
| GET | `/api/kid/medals` | 勋章墙 |
| GET / POST / DELETE | `/api/kid/pin`、`/api/kid/pin/status`、`/api/kid/pin/verify` | 家长 PIN 设置 / 状态 / 校验 |
| GET / POST / DELETE | `/api/kid/gems`、`/api/kid/gems/a-plus`、`/api/kid/gems/bonus` | 学习宝石余额 / A+ 奖励 / 手动发放与撤销 |
| GET / POST | `/api/kid/pet`、`/api/kid/pet/feed`、`/api/kid/pet/hatch`、`/api/kid/pet/restart` | 灵宠查询 / 喂养 / 孵化 / 重开 |
| GET / POST | `/api/kid/shop`、`/api/kid/shop/buy` | 商店商品 / 购买 |
| GET | `/api/kid/stickers/summary?year=&month=` | 贴纸册摘要：累计贴纸、页码 / 页进度、可拆页数、当月金边日期、最长连续 |
| POST | `/api/kid/stickers/pages/claim` | 拆一页礼物：+1 颗能量石（`energy_stone`）进背包，幂等 / 并发安全 |

交互式文档：`http://127.0.0.1:8876/docs`（FastAPI 自带）。

错误响应统一为 `{"error": {"code": "...", "message": "..."}}`。错误码前缀：`1xxx` 输入错误 / `4xxx` 业务规则 / `5xxx` 服务端异常。

---

## 8. 目录结构

```
study-tracker/
├── app/
│   ├── main.py           # FastAPI 入口 + 静态资源 + 前端路径兜底
│   ├── config.py         # 环境变量、默认配置、校历、项目模板
│   ├── db.py             # PostgreSQL 连接与版本化迁移入口
│   ├── migrations/       # 版本化迁移（schema_meta / dry-run / 事务回滚）
│   ├── models.py         # pydantic DTO
│   ├── prompts.py        # AI Prompt 模板
│   ├── ai_client.py      # AI 调用（MiniMax 云端 / LM Studio 本地）+ JSON 健壮解析
│   ├── errors.py         # 统一错误响应
│   ├── seed.py           # 启动时写入默认设置
│   ├── services/         # 业务逻辑（作业/复盘/日结/训练/周计划/报告/孩子端/导出/设置）
│   ├── routers/          # API 路由
│   └── static/
│       ├── index.html
│       ├── app.js        # 前端主逻辑 + hash 路由
│       ├── dual.js       # 双角色 / 孩子端 / 家长端差异
│       ├── pet.js        # 灵宠 / 宝石 / 图鉴
│       ├── charts.js     # 图表封装
│       ├── styles.css
│       ├── pet.css
│       ├── assets/       # 美术素材
│       └── vendor/       # flatpickr + echarts（本地，不走 CDN）
├── tests/                # pytest（含 Node + jsdom 前端用例）
├── scripts/              # 数据导入 / 里程碑验证等运维脚本
├── data/study.db         # 历史 SQLite 归档，仅导入用，运行时不再读写
├── run/                  # PID / 日志，不入库
├── docs/                 # 功能设计、页面设计、交接说明、里程碑验证
├── .env.example
├── requirements.txt
├── run.sh                # 前台启动
├── service.sh            # 服务管理
└── README.md
```

---

## 9. 数据与安全

- `MINIMAX_API_KEY` / `LMSTUDIO_API_KEY` 只从环境变量 / `.env` 读，**不入代码、不打印、不出现在日志或错误响应里**
- `.env`、`data/study.db`、`run/`、`tmp/`、`artifacts/` 均已 gitignore
- 健康检查只返回 `ai_reachable: bool`
- 数据在本机 PostgreSQL 实例中；`AI_PROVIDER=minimax` 时除 AI 解析请求外无任何外发，`AI_PROVIDER=lmstudio` 时通知原文只发往本机 LM Studio、**不出本机**
- 通道选择是显式的：本地服务连不上时直接报错，**不会**悄悄改用云端把原文发出去
- 家长 PIN 以 PBKDF2 哈希存储，不保存明文；孩子端切家长端需校验
- 当前是**单家庭**模型：数据按 `family_id` / `child_id` 收口，但还没有登录、邀请成员和多孩子切换

**备份**：`pg_dump "$DATABASE_URL" -Fc -f study_tracker.dump`。或访问 `/api/export` 导出 JSON。

**恢复**：`pg_restore -d "$DATABASE_URL" --clean --if-exists study_tracker.dump`（先停服务）。

---

## 10. 故障排查

| 症状 | 处理 |
|---|---|
| 启动提示 `MINIMAX_API_KEY 未配置` | 是警告不是错误，服务正常启动，仅 AI 解析不可用 |
| 本地模型报 `AI 请求失败: ConnectionError` | LM Studio 没启动或没开 Local Server；WSL2 里 `LMSTUDIO_API_BASE` 的 `127.0.0.1` 要换成 `host.docker.internal`。错误文案里会带实际请求的地址 |
| 本地模型报 `AI 返回 HTTP 404` 且提示 model not found | `LMSTUDIO_MODEL` 与 LM Studio 里的模型 id 对不上，用 `curl {LMSTUDIO_API_BASE}/models` 查实际 id |
| `/api/health` 返回 `ai_reachable: false` | 同上 |
| `pip install` 报 externally-managed | 加 `--break-system-packages`，或用 venv |
| 端口被占 | `bash service.sh start --port 9000` |
| 进度条数字看着不对 | 进度分子分母都只算必做；选做单独统计。若出现 `settled > required` 那是不变式被破坏，属 bug |
| WSL2 访问 502 | 代理拦截，设 `NO_PROXY=127.0.0.1,localhost` |
| 数据库锁死 | 关掉所有可能占用 DB 的进程 |
| 启动报 "数据库未就绪" | 服务会自己等 `DB_WAIT_SECONDS` 秒；仍失败就按提示逐条查：容器在不在 → 端口发布没 → 端口通不通 → `.env` 连接串对不对 |
| `docker ps` 显示 `study-pg` 在跑, 但连不上 | 看 healthcheck 那一列: `unhealthy` 或 `starting` 很久 = 数据库真没就绪; 显示 `healthy` 却连不上, 多半是**端口没发布**：`docker inspect -f '{{json .NetworkSettings.Ports}}' study-pg`，是 `{}` 或只有 `{"5432/tcp":[]}` 就是没发布（容器 Up 也会这样），跑 `docker restart study-pg` |
| PM2 里 `study-tracker` 显示 `errored` | PM2 烧光重启预算后**不会自己再试**。`pm2 restart study-tracker` 手动拉起，再用 `pm2 logs study-tracker --err` 看它当时为什么退出 |

日志：`bash service.sh logs --lines 200` 或看 `run/service.log`。

---

## 11. v1 边界

已实现：统一任务池（学科 / 培训 / 习惯）、看板与计时、日结三问、训练打卡、周课表与负荷、周计划生成、周报 / 月报、双角色与星星徽章、孩子端贴纸册收集册、灵宠 / 宝石 / 商店 / 证书墙、图表复盘、JSON / CSV 导出。

未实现：账号登录、多家庭 / 多家长协作、多孩子切换、云端同步、微信订阅消息 / 推送、图片 OCR、支付与会员、AI 解题 / 批改、排行榜。设计取舍见 `docs/01-功能设计.md`。
