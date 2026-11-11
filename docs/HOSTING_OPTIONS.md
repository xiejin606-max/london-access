# Hosting and domain options

Reviewed on **11 November 2026**. This is a comparison of deployment choices, not a commitment to a paid plan. Check current provider pricing before changing services.

A domain provides a website address. Hosting runs the Python application and receives Street Manager HTTPS notifications. A domain purchase alone does not supply a server or additional network transfer. The beta can use a platform-provided HTTPS address; a custom domain can be added later. See [Cloudflare Registrar](https://developers.cloudflare.com/registrar/).

> 中文说明：域名是地址，托管平台负责运行网站。购买域名不会增加服务器流量，也不会解除托管平台的暂停状态。

## Options

| Option | Cost model and fit | Preparation |
| --- | --- | --- |
| Keep Render | Least migration work. The current project keeps Hobby and Free compute, with a payment method for excess usage. Free-instance sleep still applies. | Monitor Billing and Metrics; treat workspace, compute and bandwidth as separate charges. |
| Google Cloud Run | Request-based free allowances are available; CPU, memory, public egress, builds and database usage still need separate accounting. The Docker application can be reused. | Enable Google Cloud billing; prefer the same region as Firestore, currently `europe-west2`. |
| DigitalOcean VPS | At review time, the Basic 1 GiB plan lists $6/month with 1,000 GiB transfer; tax, backups and other services are separate. Suitable for a small always-running deployment with server maintenance. | Account and payment method, Docker, HTTPS, backups and operating-system updates. |
| Oracle Always Free | Free VMs are available subject to regional capacity and idle-resource reclamation rules. | Account verification, available capacity and Linux administration. |
| Cloudflare Workers / Containers | Workers require compatibility checks for this Python/geospatial stack. Containers can reuse a Docker runtime but have their own paid-plan and usage requirements. | Validate the execution environment, entry point, persistent storage and usage pricing before migration. |

Sources: [Render bandwidth](https://render.com/docs/outbound-bandwidth), [Cloud Run pricing](https://cloud.google.com/run/pricing), [DigitalOcean pricing](https://www.digitalocean.com/pricing/droplets), [Oracle free-resource limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Cloudflare Python packages](https://developers.cloudflare.com/workers/languages/python/packages/) and [Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/).

## Current Render arrangement

The workspace remains **Hobby** and the web service remains on **Free compute**. A payment method was added to resume service after the included outbound allowance was exhausted. At review time, Hobby includes 5 GB/month and public-internet overage is $0.15/GB. Upgrading the workspace to Pro is a separate decision from buying paid compute or paying for extra bandwidth.

HTTP gzip and Firestore payload compression are enabled. They reduce transfer size, not the number of database operations. Actual monthly charges depend on use. [Render's Free-instance rules](https://render.com/docs/free) still apply.

## Migration considerations

Cloud Run can reuse the existing Google Cloud project and Firestore. Same-region transfer between supported Google Cloud resources has no Cloud Run network transfer charge, but database operations have separate quotas and pricing. An initial minimum of zero instances and a maximum of one can limit scaling while testing; verify cold starts and the application's in-memory journey context. Budget alerts are not a hard spending cap.

The project needs a Python backend and persistent storage. GitHub Pages alone cannot run its navigation endpoints, model calls or SNS receiver. Workers are not a direct replacement for the existing Linux Docker environment without compatibility work.

Changing the receiver URL requires Street Manager to update the endpoint and a new subscription confirmation. Updating a README link is insufficient. A stable custom domain can reduce future endpoint changes, but its traffic must still reach the correct verified receiver.

Keep API keys in the destination platform's secret configuration. Update any provider-side origin or IP restrictions that apply. If compressed Firestore records already exist, **every service that can resume against that database must include the compatible decoder**, including an old Render service that might restart when its allowance resets.
