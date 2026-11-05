# London Access

**Conversational accessibility navigation for London.**

面向轮椅使用者与行动不便人群的伦敦出行助手：用自然语言表达需求，比较路线，并持续调整出行偏好。

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![Status](https://img.shields.io/badge/Status-Beta_in_development-64748b)

![London Access 界面](docs/interface.png)

## 项目简介

普通路线查询往往从起点、终点和交通方式开始。London Access 还关注用户为什么这样出行：今天推轮椅是否吃力、能接受多远的接驳、是否愿意换乘，以及哪些无障碍信息仍需确认。

用户可以在对话中补充这些需求，助手会结合本次查询到的候选路线进行解释、比较与建议。地图、表单与对话共用路线和偏好状态。

**当前状态：** 网站已部署为受密码保护的 Render 测试版，Street Manager 三类官方订阅已确认并接收真实通知。本版本将道路动态加入地图、路线风险比较和助手证据；覆盖范围限于订阅以来收到的数据。

## 中英文界面

页面右上角可选择 **中文 / English**，浏览器会记住选择。页面控件、路线说明和新产生的助手回复使用所选语言；切换语言保留已选地点、路线、偏好和聊天记录。已有消息、地点名称、地图地名和交通公告保留原文。语言切换不会额外调用模型或重新查询路线。

## 主要功能

| 功能 | 当前实现 |
| --- | --- |
| 四种出行方式 | 轮椅、步行、公交／地铁、出租车／网约车行车路线 |
| 地点确认 | 搜索伦敦地点、地图选点、使用当前位置 |
| 对话式规划 | 理解出行意图，追问缺失信息，保留连续对话中的偏好 |
| 偏好调整 | 少换乘、少接驳，以及明确的距离和换乘次数限制 |
| 方案分析 | 根据当前候选解释用时、接驳、换乘与已知通行风险 |
| 方案选择 | 用户明确要求后，同步切换页面和地图中的候选方案 |
| 公共交通 | TfL 免台阶行程查询，站点设施和故障信息检查 |
| 模型切换 | DeepSeek、Gemini、基础助手；配置后可使用 OpenAI 适配器 |
| 道路动态 | DfT SNS 验签、订阅、持久化；地图展示当前与未来七天事件 |
| 沿途施工分析 | 40 米邻近检查、施工状态与时间过滤、候选风险比较、对话解释 |
| 测试版访问控制 | 共享访问密码、持久化请求限额、受验证的独立通知入口 |

出租车模式提供行车方案，不提供预约、实时价格或车辆轮椅位确认。道路事件的空间邻近不代表路线被阻断；本版本不自动生成或保证可通行的绕行路线。

## 实时道路信息

地图的“道路动态”开关显示施工、活动与 Section 58 开挖限制。标记可展开查看来源、时间与人行道信息，路线下方同时提供文字详情。综合与轮椅推荐考虑沿线风险；指定“最快”“最少换乘”时保留该首要指标。助手依据同一批服务器记录解释方案。

地图在页面可见时每 60 秒检查更新，服务端目录缓存最多 120 秒。新通知不会静默改变已选路线，可点击“重新分析路线”重新查询。超过 24 小时没有收到数据会标记可能过期；无事件记录不代表道路已被现场验证。公共交通只匹配地面接驳和公交段，打车还核对所选起终点附近；实际停靠点仍需确认。

## 对话示例

```text
用户：我想从 Waterloo 去 British Museum，今天推轮椅比较吃力。
助手：补充出行方式与接驳偏好，帮助确认具体起终点。

用户：优先少换乘，接驳最多 500 米。
助手：更新偏好，并在查询后比较当前候选；缺少距离证据时说明无法确认。

用户：第二个方案为什么更适合我？
助手：结合当前方案的接驳、换乘、用时和站点信息解释差别。

用户：就选换乘最少的那个。
助手：应用相应候选，并同步更新地图。
```

以上描述交互流程，具体路线和回复取决于实际查询结果。大模型负责需求理解、追问与解释；路线坐标、数值和候选条件来自导航接口及后端校验。

## 技术栈

| 层级 | 技术与职责 |
| --- | --- |
| 前端 | HTML、CSS、原生 JavaScript；无需 Node.js 构建步骤 |
| 地图 | Leaflet 1.9.4、OpenStreetMap 瓦片 |
| 后端 | Python 3.12、FastAPI、Uvicorn |
| 外部服务 | httpx；ORS 路线与地点搜索、TfL Journey / StopPoint |
| 对话模型 | DeepSeek、Gemini、可选 OpenAI；结构化输出与本地降级 |
| 参数与配置 | Pydantic、pydantic-settings、环境变量 |
| 通知安全 | cryptography、AWS SNS RSA 签名验证 |
| 持久化 | 本地 SQLite；云端 Firestore Standard |
| 空间分析 | pyproj 转换英国国家格网坐标，Shapely 匹配点、线、面与路线 |
| 开发与部署 | uv、pytest、Docker、Render Blueprint |

网页入口是 [`src/london_nav/static/index.html`](src/london_nav/static/index.html)。FastAPI 同时提供网页、静态资源和 API，因此无需单独部署前端服务。

```mermaid
flowchart LR
    User[用户：对话与地图] --> App[FastAPI]
    App --> Routing[ORS / TfL]
    App --> Model[所选大模型]
    App --> Store[SQLite / Firestore]
    DfT[Street Manager / AWS SNS] --> Verify[签名验证与事件接收]
    Verify --> Store
```

## 本地运行

准备 Python 3.12 与 [uv](https://docs.astral.sh/uv/getting-started/installation/)，然后在仓库目录运行：

```sh
uv sync --frozen
cp .env.example api/.env
```

编辑 `api/.env`，填写所需服务的密钥，然后启动：

```sh
uv run --frozen uvicorn london_nav.app:app --host 127.0.0.1 --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。macOS 也可运行 `start.command`。修改配置后需要重启。

| 配置 | 用途 |
| --- | --- |
| `ORS_API_KEY` | 地点搜索、轮椅／步行／行车路线 |
| `TFL_APP_KEY` | 公共交通行程及站点信息 |
| `DEEPSEEK_API_KEY` | DeepSeek 对话与方案分析 |
| `GEMINI_API_KEY` | Gemini 对话与方案分析 |
| `LLM_PROVIDER` | 默认模型提供商；可设 `local` 使用基础助手 |
| `STREET_MANAGER_ENABLED` | 是否启用施工通知接收，默认关闭 |
| `STORAGE_BACKEND` | `sqlite` 或 `firestore` |

没有模型密钥时仍可使用基础助手；真实路线查询需要相应导航服务凭据。完整配置见 [API 配置说明](api/README.md)。

## Street Manager 接入

- 通知地址：`POST /api/street-manager/notifications`。
- 接收状态：`GET /api/street-manager/status`，云端需要测试版访问凭据。
- 只接受允许列表中的 DfT 官方生产主题，验证 SNS 签名后才处理消息或确认订阅。
- 同一通知重复送达不会重复计数；施工对象按 `event_time` 更新，`version` 仅作为来源字段保存。
- 无法解析的内容保留原始消息，数据库保存失败返回可重试错误。
- 目前积累订阅后的事件，不代表已拥有完整历史数据，也不代表已完成路线施工风险检查。

申请入口：[Street Manager Open Data](https://www.manage-roadworks.service.gov.uk/open-data-onboarding)。必须先获得可用的公网 HTTPS 接收地址，再填写 endpoint。

## 部署到 Render

仓库包含 `Dockerfile`、`render.yaml` 及 Firestore 配置，目标方案为 **Render Free Web Service + Firestore Spark 免费额度**。网站和通知接口共用一个服务。

Render 免费服务会休眠，本地磁盘也不持久；因此云端配置强制使用外部 Firestore。首次访问可能等待唤醒，通知投递与重试需完成实际验收。免费额度不足时也可能暂停服务。

配置步骤、凭据位置与上线检查见 [部署说明](docs/DEPLOYMENT.md)。当前仅准备部署文件，不表示网站已上线。

## 开发与测试

```sh
uv sync --frozen --extra dev
uv run --extra dev pytest -q
```

测试覆盖路线与对话状态、模型错误与重试、方案选择、真实 RSA 签名验证、重复与乱序通知、访问控制及请求限额。Firestore 测试使用真实 Python SDK 与本地 gRPC 测试服务；它不能替代真实云数据库和公网订阅验收。

前端交互测试使用 Node.js 24+ 和 pnpm，仅开发测试需要；运行网站无需 Node.js。

```bash
pnpm install --frozen-lockfile
pnpm test
```

这些测试覆盖中英文切换、刷新语言记忆、草稿和历史保留、路线选择与有效期、进行中的对话请求，以及外部原文保留。

## 项目结构

```text
src/london_nav/
├── app.py                 # 网页与 API 入口
├── dialogue.py            # 模型适配与对话规划
├── decision_support.py    # 当前方案比较与选择
├── transport.py           # TfL 公共交通与站点检查
├── ors.py                 # ORS 地点与路线
├── street_manager.py      # 施工事件接收与去重
├── sns.py                 # SNS 验签与订阅确认
├── storage.py             # SQLite / Firestore 事务存储
├── deployment.py          # 测试版认证与请求限额
└── static/                # index.html、样式、交互和地图资源
tests/                     # 自动化测试
deploy/                    # 云端启动与数据库配置
docs/                      # 使用、部署和功能规划
api/                       # 配置说明；真实密钥不纳入版本控制
Dockerfile
render.yaml
.env.example
pyproject.toml
uv.lock
```

## 数据与隐私

密钥仅由服务器读取。`.env`、服务账号 JSON、数据库、日志和本地运行目录不应提交到 GitHub。云端采用受邀测试用户的共享访问密码，并限制导航和对话请求数；这不是完整的用户账号系统。

地点查询与路线坐标会发送给相应导航服务；选择大模型后，对话及必要的路线摘要会发送给该提供商。浏览器直接请求 OpenStreetMap 瓦片。用户行程上下文只在实例内短期缓存，刷新或服务重启后可能需要重新查询。

## 当前边界与后续计划

无障碍路线取决于上游数据的覆盖与时效。道路宽度、建筑入口、站内通道和路缘信息可能缺失；免台阶查询条件不等于对整段旅程的现场确认。

- [x] 多种出行方式、地图与对话联动。
- [x] 连续偏好、当前方案分析与明确指令下的方案选择。
- [x] Street Manager 通知验证与持久化接收接口。
- [ ] Render 测试部署及官方订阅联调。
- [ ] 施工事件的伦敦区域筛选、历史补齐与路线空间匹配。
- [ ] 根据可用数据完善入口、电梯与无障碍上下车点建议。
- [ ] 更多真实场景测试、可访问性测试和用户反馈。

尚未接入实时拥挤度、精确电梯坐标、可用轮椅位和实时人行道剩余宽度。缺失信息保留为未知。

## 数据来源与致谢

- [OpenStreetMap](https://www.openstreetmap.org/copyright)：地图数据与瓦片；地图数据 © OpenStreetMap contributors。
- [Leaflet](https://leafletjs.com/)：地图组件，第三方许可证随本地资源保留。
- [openrouteservice](https://openrouteservice.org/)：地点搜索及道路路线。
- [Transport for London](https://tfl.gov.uk/info-for/open-data-users/)：公共交通行程、设施与故障信息。
- [DfT Street Manager](https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/)：施工事件订阅协议。
- [Accessipath](https://github.com/AdamTabakov/Accessipath)：项目展示与无障碍信息表达的参考；本项目的实现与功能范围以本仓库为准。
