# Render 免费测试版部署

## 状态与顺序

先将不含凭据的项目代码上传 GitHub 私有仓库，再连接 Render。仓库提供部署配置，尚未完成真实公网验收；不得把准备好文件视为已经上线。

方案为一个 Render Free Web Service，托管 FastAPI 网页和 Street Manager HTTPS 接收接口；Firestore Standard 保存施工通知、订阅状态和测试版请求限额。无需购买域名。

## 1. 准备 Firestore

在 [Firebase 控制台](https://console.firebase.google.com/) 使用 Spark 免费方案：

1. 创建项目，记录项目 ID。
2. 创建 **Firestore 标准版**数据库，ID 为 `(default)`，区域建议 `europe-west2 (London)`。
3. 选择生产模式，保持客户端规则 `allow read, write: if false;`。后端通过服务账号 IAM 权限访问，不需要公开数据库规则。
4. 不启用需要 Blaze 的备份、PITR 或付费扩展。

在数据库的“索引 → 单字段 → 添加豁免”中，对集合组 `nav_documents` 的字段 `payload` 关闭索引。本项目按文档 ID 读写，不搜索原始消息字段。对应声明在 `deploy/firestore.indexes.json`；`firebase.json` 也可供已配置的 Firebase CLI 使用。

## 2. 准备服务器身份

在同一项目的 [Google Cloud 服务账号页面](https://console.cloud.google.com/iam-admin/serviceaccounts) 创建专用服务账号，例如 `render-navigation`，授予 **Cloud Datastore User**（`roles/datastore.user`）。不要授予 Owner 或 Editor，也不需要管理 Gemini 项目的权限。

为该账号创建 JSON 密钥并保存在本机 `api/firestore-service-account.json`。该目录和凭据文件名已被 Git 忽略。JSON 是服务器凭据，不应粘贴进 README、聊天、网页前端或 GitHub。

若组织政策禁止创建长期密钥，应使用平台支持的工作负载身份方案；不要关闭组织限制来绕过它。

## 3. 创建 Render 服务

推荐首次采用 **New → Web Service**，连接已上传的私有仓库；仅向 Render 授权需要部署的仓库。

- Runtime：Docker。
- Region：Frankfurt。
- Instance Type：Free。
- Dockerfile：`./Dockerfile`。
- Root Directory：留空（发布仓库根目录就是网站项目）。
- Health Check：`/health`。
- 自动部署可先关闭，检查通过后再手动部署。

也可使用 `render.yaml` Blueprint。Blueprint 不包含真实密钥；由于服务启动必须验证数据库，若尚未添加 Secret File，首次部署会失败。添加凭据后重新部署即可，不应通过关闭访问控制或改用临时 SQLite 绕过检查。

配置环境变量：

| 变量 | 内容 |
| --- | --- |
| `APP_ENVIRONMENT` | `beta` |
| `STORAGE_BACKEND` | `firestore` |
| `GOOGLE_CLOUD_PROJECT` | Firebase 项目 ID |
| `FIRESTORE_DATABASE` | `(default)`，可省略 |
| `GOOGLE_APPLICATION_CREDENTIALS` | `/etc/secrets/firestore-service-account.json` |
| `STREET_MANAGER_ENABLED` | `true` |
| `BETA_USERNAME` | `tester` 或自定义用户名，不能含冒号 |
| `BETA_PASSWORD` | 至少 20 字符的随机密码；Blueprint 可自动生成 |
| `ORS_API_KEY` / `TFL_APP_KEY` | 已申请的导航服务密钥 |
| `DEEPSEEK_API_KEY` / `GEMINI_API_KEY` | 要启用的模型密钥 |
| `LLM_PROVIDER` | `deepseek`，或其他已配置提供商 |
| `DEEPSEEK_MODEL` | `deepseek-flash` |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` |

在 Render **Environment → Secret Files** 中添加 `firestore-service-account.json`，内容为服务器身份的 JSON。文件在运行时挂载到 `/etc/secrets/`；Docker 构建上下文不包含本地凭据。

`PUBLIC_BASE_URL` 默认使用 Render 提供的 `RENDER_EXTERNAL_URL`。若以后使用自定义域名，应显式设置为实际 HTTPS 来源，例如 `https://example.com`，不包含路径或参数。

## 4. 上线验收

1. `/health` 返回成功。启动阶段会验证数据库读取和写入；配置错误时拒绝启动。
2. 首页在未登录时要求访问密码，输入测试凭据后能加载地图、表单和模型选项。
3. 分别测试真实地点搜索、轮椅路线、公交行程，以及已配置模型的对话和方案解释。
4. 登录后读取 `/api/street-manager/status`，确认 enabled 为 true；收到真实通知前计数应为 0。
5. 使用无签名的请求测试通知地址，应被拒绝。不要为了测试开放任意主题或关闭验签。
6. 重新部署服务后，数据库中的测试限额和已接收事件应保留。
7. 等待免费实例自然休眠，再检查网页冷启动和真实 SNS 投递；记录重试结果。

项目尚未提供完整账号系统，浏览器使用 HTTP Basic 共享测试凭据。不要把测试密码放进 URL。

## 5. 申请 Street Manager 订阅

在官方 [Open Data onboarding](https://www.manage-roadworks.service.gov.uk/open-data-onboarding) 填写真实身份信息和公网 endpoint：

```text
https://你的服务名.onrender.com/api/street-manager/notifications
```

默认允许官方生产 Permit、Activity 和 Section 58 主题。SNS 确认消息通过签名和 URL 检查后，服务自动确认订阅；无效来源不会触发确认链接。接收状态应逐步出现 confirmed 和真实事件计数。

消息体最多 512 KiB。保存完成后才返回成功，临时网络／数据库错误返回 503。内层数据不能解析时保留原文；对象按事件时间更新，不能把 schema version 当成施工修订号。

数据覆盖仅从订阅开始。当前接收整个所订阅主题，尚未按伦敦筛选；全国通知量可能很快消耗免费数据库额度。上线后先观察事件计数、Firestore 用量和 SNS 投递，不能假定项目小就必然不会超额。

## 请求限额与免费额度

应用默认对所有测试用户合计限制：对话每分钟 4 次、每天 150 次；地点搜索与路线相关接口合计每分钟 30 次、每天 500 次。对应环境变量为 `BETA_CHAT_PER_MINUTE`、`BETA_CHAT_PER_DAY`、`BETA_NAVIGATION_PER_MINUTE`、`BETA_NAVIGATION_PER_DAY`。日窗口以 UTC 计算，与模型提供商的额度重置时间不必一致。

这是应用请求次数上限，不是模型 token、重试次数或费用上限。模型服务的独立计费与额度仍适用。

Render Free 会在闲置约 15 分钟后休眠，唤醒约需一分钟；本地磁盘不持久，工作区共享 750 免费实例小时/月。免费 PostgreSQL 会到期，因此本方案不依赖它。[Render 免费实例说明](https://render.com/docs/free)

Firestore Standard 免费额度包括 1 GiB 存储、每日 50,000 次读取与 20,000 次写入，每项目仅一个数据库享有免费额度。一次新通知通常产生多次读写；事务重试、状态查询和应用限额也消耗数据库操作。Spark 超限可能停止服务，不能保证持续接收所有通知。[Firestore 配额](https://firebase.google.com/docs/firestore/quotas)

SNS 重试耗尽后可能丢弃消息；需要更高可靠性时，应增加可靠缓冲或常驻接收服务，而不是用定时访问绕过免费平台休眠。[SNS 重试说明](https://docs.aws.amazon.com/sns/latest/dg/sns-message-delivery-retries.html)

## 故障定位

- **启动失败／健康检查失败**：核对项目 ID、数据库是否已创建、Secret File 名称、服务账号角色及访问密码长度。
- **网站要求密码但回调失败**：确认填写的是 notifications 地址，检查数据库与上游连接；不要在 endpoint 中添加访问密码。
- **403**：通常为来源、主题、签名或订阅链接不合法；保留拒绝行为。
- **503**：读取／写入失败、上游暂不可用或接口未启用；查看不含消息正文的错误类型日志。
- **429**：应用请求限额或外部服务额度不足；按实际来源处理。

目前接收成功不等于已完成路线施工匹配，页面不应因此宣称道路通行状态已经完整核实。
