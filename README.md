# AWS Cost Optimizer Dashboard

A production-grade serverless platform that monitors AWS spend, identifies optimization opportunities, and generates actionable recommendations using Amazon Bedrock (GenAI). Built with Terraform, Lambda, API Gateway, DynamoDB, and a vanilla JS dashboard.

## 🚀 Live Demo

**Try the interactive Streamlit demo →** _(deploy link will go here once published)_

The Streamlit app showcases all dashboard features (KPIs, charts, anomaly detection, GenAI recommendations) using synthetic cost data — no AWS account or deployment needed.

[See `streamlit_app/`](./streamlit_app/) for the demo source. The full production version (Terraform + Lambda + Bedrock) is documented below.

---

## Features

- **Automated cost ingestion** from AWS Cost Explorer (daily snapshots stored in DynamoDB)
- **Multi-dimensional analysis**: by service, by region, by tag, by linked account
- **Anomaly detection** with rolling z-score and seasonal decomposition
- **GenAI recommendations** powered by Amazon Bedrock (Claude) — converts raw cost data into prioritized, plain-English action items
- **Real-time dashboard** with charts (Chart.js) and filterable tables
- **Slack/Email alerts** when projected month-end spend exceeds budget thresholds
- **Fully serverless** — pay-per-use, no idle infrastructure
- **Infrastructure as Code** — single `terraform apply` to deploy the entire stack

## Architecture

```
┌──────────────┐    ┌─────────────┐    ┌──────────────┐
│ EventBridge  │───▶│   Lambda    │───▶│  DynamoDB    │
│ (daily cron) │    │ Cost        │    │ cost-history │
└──────────────┘    │ Collector   │    └──────┬───────┘
                    └─────────────┘           │
                                              ▼
┌──────────────┐    ┌─────────────┐    ┌──────────────┐
│   Browser    │───▶│ API Gateway │───▶│   Lambda     │
│  Dashboard   │◀───│   (REST)    │◀───│   API        │
└──────────────┘    └─────────────┘    └──────┬───────┘
                                              │
                          ┌───────────────────┴────┐
                          ▼                        ▼
                    ┌───────────┐          ┌──────────────┐
                    │  Lambda   │          │   Lambda     │
                    │ Analyzer  │          │ Recommender  │
                    │ (anomaly) │          │ (Bedrock)    │
                    └───────────┘          └──────────────┘
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| IaC | Terraform 1.6+ |
| Compute | AWS Lambda (Python 3.11) |
| API | API Gateway REST |
| Storage | DynamoDB (on-demand) |
| Static Hosting | S3 + CloudFront |
| GenAI | Amazon Bedrock (Claude 3 Sonnet) |
| Monitoring | CloudWatch Logs + Metrics |
| Notifications | SNS (email + Slack webhook) |
| Frontend | Vanilla JS + Chart.js + Tailwind |
| CI/CD | GitHub Actions |

## Quick Start

### Prerequisites
- AWS account with admin or scoped IAM credentials
- Terraform >= 1.6
- AWS CLI configured (`aws configure`)
- Python 3.11+
- Bedrock model access enabled for `anthropic.claude-3-sonnet-20240229-v1:0`

### Deploy

```bash
# 1. Clone
git clone https://github.com/sudsho/aws-cost-optimizer-dashboard.git
cd aws-cost-optimizer-dashboard

# 2. Configure
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
# Edit terraform.tfvars: set alert_email, budget_threshold, etc.

# 3. Package Lambdas
./scripts/package_lambdas.sh

# 4. Deploy
cd terraform
terraform init
terraform plan
terraform apply

# 5. Open the dashboard URL printed in outputs
```

### Teardown

```bash
./scripts/teardown.sh
```

## Project Structure

```
.
├── terraform/              # IaC - provisions all AWS resources
│   ├── main.tf
│   ├── lambda.tf
│   ├── api_gateway.tf
│   ├── dynamodb.tf
│   ├── iam.tf
│   ├── s3_cloudfront.tf
│   ├── eventbridge.tf
│   ├── sns.tf
│   ├── variables.tf
│   ├── outputs.tf
│   └── terraform.tfvars.example
├── lambda/                 # Lambda function source code
│   ├── cost_collector/     # Pulls Cost Explorer data daily
│   ├── cost_analyzer/      # Anomaly detection
│   ├── recommendations/    # Bedrock-powered insights
│   └── api/                # REST API for the dashboard
├── frontend/               # Static dashboard (S3-hosted)
├── streamlit_app/          # Interactive Streamlit demo (free hosting)
├── scripts/                # Deploy / package / teardown helpers
├── docs/                   # Architecture, deployment, API docs
└── .github/workflows/      # CI: lint, test, package
```

## Cost

This project itself is designed to be cheap to run:

| Service | Estimated Monthly Cost |
|---------|------------------------|
| Lambda (4 functions, 1 invoke/day each) | ~$0.00 (free tier) |
| DynamoDB (on-demand, < 1 GB) | ~$0.25 |
| API Gateway (< 10K requests/month) | ~$0.04 |
| S3 + CloudFront | ~$0.50 |
| Bedrock (~30 invocations/month) | ~$0.30 |
| **Total** | **~$1.10/month** |

## Documentation

- [Architecture deep-dive](docs/ARCHITECTURE.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [API reference](docs/API.md)
- [GenAI prompt design](docs/GENAI.md)

## License

MIT — see [LICENSE](LICENSE)

## Author

Sudhanshu Srivastava — [@sudsho](https://github.com/sudsho)
