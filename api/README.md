# 本地 API 配置

实际配置文件是本目录内隐藏的 `.env`。在 Finder 中按 **Command + Shift + .** 显示隐藏文件，用代码编辑器打开。不要把它上传到 GitHub或发到聊天里。

`ORS_API_KEY`、`TFL_APP_KEY`、`GEMINI_API_KEY`、`DEEPSEEK_API_KEY` 已从指定文件读取并配置。当前默认 `LLM_PROVIDER=deepseek`，`DEEPSEEK_MODEL=deepseek-flash`，保留 `GEMINI_MODEL=gemini-3.1-flash-lite`。修改后保存并重启网站。

| 配置 | 用途 | 当前是否使用 |
| --- | --- | --- |
| ORS_API_KEY | openrouteservice 地点搜索、轮椅、步行及行车路线 | 是 |
| TFL_APP_KEY | TfL Unified API | 是：公共交通行程、站点设施及故障 |
| TFL_APP_ID | TfL 账号若提供则填；是否需要以具体服务为准 | 后续 |
| DEEPSEEK_API_KEY | DeepSeek 对话理解 | 默认使用 |
| DEEPSEEK_MODEL | DeepSeek 接口模型名 | deepseek-flash |
| GEMINI_API_KEY | Google Gemini 对话理解 | 可切换 |
| GEMINI_MODEL / OPENAI_MODEL | 各提供商独立模型配置 | 配置密钥与型号后显示选项 |
| LLM_PROVIDER | deepseek、gemini、openai、auto 或 local | 当前为 deepseek |
| OPENAI_API_KEY | 可选替代提供商凭据 | 当前留空 |
| LLM_MODEL | 兼容旧版单模型配置 | 建议使用各提供商独立的 MODEL 字段 |
| STORAGE_BACKEND | sqlite（本地）或 firestore（云端） | 已实现 |
| PUBLIC_BASE_URL | 公网 HTTPS 域名；Render 默认从平台环境变量读取 | 已实现 |
| STREET_MANAGER_ENABLED | 启用已实现的 SNS 接收接口，默认 false | 已实现 |
| STREET_MANAGER_ALLOWED_TOPICS | 可选 DfT 生产主题子集，逗号分隔 | 已实现 |
| GOOGLE_CLOUD_PROJECT | Firestore 所在项目 ID | 云端必填 |
| GOOGLE_APPLICATION_CREDENTIALS | 服务器服务账号 JSON 的绝对路径 | Render 必填 |
| APP_ENVIRONMENT / BETA_PASSWORD | beta 模式与测试访问密码 | 云端必填 |

Street Manager 使用 AWS SNS 事件订阅，不需要在此填写通用 API key。接收、验签、订阅确认和保存已实现；官方订阅、公网联调及路线匹配仍待完成。部署步骤见 [部署说明](../docs/DEPLOYMENT.md)。

## 对话模型切换

对话输入框底部的“模型”菜单可切换 DeepSeek、Gemini 和基础助手；配置 OpenAI 密钥及型号后也会显示。浏览器仅保存模型选择，聊天内容仍只保留在当前页面。切换保留地点、路线与偏好；进行中的回复会取消，后续消息使用新模型。模型失败时使用基础助手并显示提示，不自动改用其他付费模型。

2026-10-21 核对官方文档：`deepseek-flash` 当前对应 DeepSeek-V4.1-Flash-1017，价格低于 Pro。该名称是滚动别名，后续可能更新版本。参考 [官方型号与价格](https://api-docs.deepseek.com/quick_start/pricing/)。本项目使用非思考模式执行结构化意图提取，减少响应等待与输出用量；路线事实仍由导航接口提供。

首次复制项目时，实际密钥不会跟随 Git。将根目录 `.env.example` 复制为此处 `.env` 再填写 ORS key。环境变量优先于文件；同时存在根目录 `.env` 和这里的 `.env` 时，以这里为准。

## 公交和施工数据从哪里获取

1. **公交、地铁和换乘**：已有 `TFL_APP_KEY` 可用于本项目的 Journey / StopPoint 查询，不需要另申请公交专用 key。账户与订阅入口：[TfL API Portal](https://api-portal.tfl.gov.uk/)。当前使用全程免台阶、少步行条件，查询上下车与换乘站故障；保留设施原始信息，不把静态电梯记录当作实时可用证明。
2. **施工与临时道路管理**：从 [GOV.UK：Find and use roadworks data](https://www.gov.uk/guidance/find-and-use-roadworks-data) 的 “Create an API account” 申请 Street Manager 开放数据访问。官方要求姓名、机构名称、邮箱、电话和接收事件的 API endpoint。按真实身份填写；若申请必须提供公网 endpoint，需要先部署接收服务。不要填写 `127.0.0.1`，它不能接收外部事件。
3. **订阅接入**：按照 [Street Manager 官方开发文档](https://department-for-transport-streetmanager.github.io/street-manager-docs/) 确认订阅与通知验证方式，再配置主题和公网回调。当前 `.env.example` 已留 `PUBLIC_BASE_URL`、`STREET_MANAGER_ALLOWED_TOPICS`；将 `STREET_MANAGER_ENABLED=true` 后启用接收；仅在公网接口通过部署检查后填写官方申请表。
4. **站内电梯、入口与下车点**：[TfL 开放数据目录](https://tfl.gov.uk/info-for/open-data-users/our-open-data?intcmp=3671) 与 [无障碍行程指南](https://tfl.gov.uk/transport-accessibility/plan-an-accessible-journey) 可作为下一步数据入口。当前 StopPoint 能返回部分电梯、指定入口和设施记录，但无法据此计算“最近可用电梯”、合法无障碍停车位置或附近道路可通行比例。需带坐标和方向/平台关联的入口、电梯、路缘与宽度数据；有缺失就保持未知。

施工事件通常说明位置、时间、状态及交通管理类型，不能直接等同于人行道剩余宽度。接入后先显示与路线相交的施工风险，再对明确禁止通行的路段尝试重算；没有路宽数据时不得编造数值。

打车模式当前是行车路线与上下车确认步骤，不下单、不查价，也不证明有可用无障碍车辆。
