# 部署与域名选择

核对日期：2026-11-11。

域名是网站地址；服务器或托管平台负责运行 Python 网站和接收 Street Manager HTTPS 通知。单独购买域名不能恢复被暂停的 Render 服务，也不能消除服务器流量费用。可先使用平台提供的 HTTPS 地址，之后再绑定域名。[Cloudflare 域名注册](https://developers.cloudflare.com/registrar/)

| 选择 | 成本和适用情况 | 需要准备 |
| --- | --- | --- |
| Google Cloud Run | 有按请求计费的免费额度；CPU、内存、互联网流量、构建和数据库费用仍需分别核算。现有 Docker 网站可复用。 | 给现有 Google 项目启用计费；优先选与 Firestore 相同的 europe-west2。 |
| DigitalOcean VPS | Basic 1 GiB 机器公开价格 $6/月，含 1000 GiB 传输；税费、备份、其他服务另计。适合愿意维护服务器的持续运行测试版。 | 注册账号和支付方式，部署 Docker、HTTPS、备份和系统更新。 |
| Oracle Always Free | 有免费 VM，但存在地区容量不足和闲置资源回收条件；不宜当作无需维护的稳定接收服务。 | Oracle 账号、账号验证、可用区域容量和 Linux 运维。 |
| 留在 Render | 迁移工作最少；仍须处理本月额度耗尽。压缩不能解除已发生的暂停。绑定付款方式后可能产生额外费用。 | 按账户后台确认计费和服务实例方案。 |

来源：[Cloud Run 价格与同区域传输](https://cloud.google.com/run/pricing)、[DigitalOcean 价格](https://www.digitalocean.com/pricing/droplets)、[Oracle 免费资源限制](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)、[Render 流量规则](https://render.com/docs/outbound-bandwidth)。

Cloud Run 可复用现有 navigation-606 和 Firestore；Google 同区域资源之间的传输不收取 Cloud Run 网络传输费，但数据库操作仍有独立额度/费用。应设置最小实例 0、初期最大实例 1 并验证进程内路线会话的冷启动行为。预算提醒不是硬性费用上限。迁移前需接受 Google 计费，不等同于保证免费。

本项目需要 Python 后端和持久数据存储；仅把静态网页放到 GitHub Pages 不能运行导航接口、模型调用或通知接收。Cloudflare Workers 需要额外验证/改造当前 Python 与地理库环境，不能作为直接上传现有 Docker 的替代。

如果更换接收网址，需要让 Street Manager 更新 endpoint 并确认新订阅；不能只修改网页链接。拥有自己的固定域名可减少以后迁移时的地址变化。API 密钥可迁到新服务的密钥配置中，不应放在域名记录、前端或 GitHub；部分服务若设置了来源/IP限制，需要相应调整。
