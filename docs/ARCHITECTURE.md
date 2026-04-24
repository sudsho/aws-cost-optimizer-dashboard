# Architecture

## Overview

The AWS Cost Optimizer Dashboard is a fully serverless application that ingests AWS cost data, detects anomalies, and produces actionable, AI-generated optimization recommendations. The entire stack is provisioned through Terraform and consists of four Lambda functions, two DynamoDB tables, an API Gateway, an EventBridge schedule, an SNS alerting topic, and a static dashboard hosted on S3 + CloudFront.

## Component Diagram

```
                       ┌─────────────────────┐
                       │   AWS Cost          │
                       │   Explorer (CE)     │
                       └──────────┬──────────┘
                                  │ daily pull
                                  ▼
       ┌──────────────┐   ┌─────────────────┐   ┌──────────────────┐
       │ EventBridge  │──▶│ Lambda          │──▶│ DynamoDB         │
       │ (cron)       │   │ cost_collector  │   │ cost-history     │
       └──────────────┘   └─────────────────┘   └────────┬─────────┘
                                                         │
                              ┌──────────────────────────┴───┐
                              │                              │
                              ▼                              ▼
                  ┌─────────────────────┐        ┌─────────────────────┐
                  │ Lambda              │        │ Lambda              │
                  │ cost_analyzer       │        │ recommendations     │
                  │ (z-score anomaly)   │        │ (Bedrock / Claude)  │
                  └──────────┬──────────┘        └──────────┬──────────┘
                             │                              │
                             ▼                              ▼
                       ┌──────────┐               ┌─────────────────┐
                       │   SNS    │               │ DynamoDB        │
                       │ alerts   │               │ recommendations │
                       └──────┬───┘               └─────────┬───────┘
                              │                             │
                ┌─────────────┴────────┐                    │
                ▼                      ▼                    │
           ┌────────┐              ┌───────┐                │
           │ Email  │              │ Slack │                │
           └────────┘              └───────┘                │
                                                            │
                                                            │
            ┌────────────┐    ┌─────────────┐    ┌──────────┴──────┐
            │ CloudFront │───▶│ S3 dashboard│    │                 │
            └─────┬──────┘    └─────────────┘    │                 │
                  │                              │                 │
                  ▼                              ▼                 │
            ┌──────────┐    ┌─────────────┐  ┌─────────────────┐  │
            │ Browser  │───▶│ API Gateway │─▶│ Lambda api      │──┘
            │          │◀───│             │◀─│                 │
            └──────────┘    └─────────────┘  └─────────────────┘
```

## Data Flow

### Daily Collection (06:00 UTC)
1. EventBridge cron rule triggers `cost_collector`.
2. Collector calls Cost Explorer's `GetCostAndUsage` API for the previous day, grouped by SERVICE × REGION.
3. Each line item is written to `cost-history` (DynamoDB) with a 90-day TTL.
4. Collector also calls `GetCostForecast` to project month-end spend; if it exceeds the configured budget, an SNS alert fires.

### Daily Analysis (07:00 UTC)
1. EventBridge triggers `cost_analyzer`.
2. Analyzer queries the last 30 days of cost data per service.
3. For each service with sufficient history, computes a rolling z-score; values above threshold (default 2.5) are flagged as anomalies.
4. Computes top services, week-over-week deltas, and idle-resource candidates.
5. If any anomalies exist, publishes a summary to SNS.

### Weekly Recommendations (Mondays 08:00 UTC)
1. EventBridge triggers `recommendations`.
2. Lambda aggregates the last 30 days of cost data into a structured summary.
3. The summary is sent to Amazon Bedrock (Claude 3 Sonnet) along with a system prompt that instructs the model to act as a FinOps consultant.
4. The model returns a JSON object with prioritized recommendations.
5. Results are persisted to the `recommendations` table.

### Dashboard
1. User browser loads the static dashboard from CloudFront → S3.
2. JavaScript calls API Gateway endpoints; API Gateway proxies to the `api` Lambda.
3. `api` Lambda queries DynamoDB and returns JSON responses.
4. User can click "Generate Fresh Recommendations" which async-invokes the `recommendations` Lambda for an on-demand run.

## DynamoDB Schema

### `cost-history` table

| Attribute | Type | Description |
|-----------|------|-------------|
| `pk` | String (HASH) | `ACCOUNT#<account_id>` |
| `sk` | String (RANGE) | `DATE#<yyyy-mm-dd>#SERVICE#<service>#REGION#<region>` |
| `service` | String | Service name (also GSI hash key) |
| `region` | String | AWS region |
| `date` | String | yyyy-mm-dd (also GSI range key) |
| `cost_usd` | Number (Decimal) | Unblended cost |
| `usage_qty` | Number | Usage quantity |
| `usage_unit` | String | Unit (Hrs, GB, etc) |
| `ttl` | Number | Epoch seconds for TTL eviction |

GSI: `ServiceDateIndex` (service, date) — supports queries like "all costs for EC2 over the last 60 days".

### `recommendations` table

| Attribute | Type | Description |
|-----------|------|-------------|
| `rec_id` | String (HASH) | `REC#<timestamp>#<uuid>` |
| `account_id` | String | AWS account ID |
| `generated_at` | String | ISO-8601 timestamp (GSI hash key) |
| `summary` | String | Model-generated summary |
| `recommendations` | List | Array of recommendation objects |
| `cost_context` | Map | Snapshot of cost data used as input |
| `ttl` | Number | TTL for auto-eviction (30 days) |

## Security

- **IAM roles** are scoped per-Lambda with least-privilege policies.
- **DynamoDB tables** are encrypted at rest (AES-256) with point-in-time recovery enabled.
- **API Gateway** has throttling (50 burst / 25/s rate) and CloudWatch logging enabled.
- **CloudFront** uses Origin Access Control (OAC) so the S3 bucket is fully private.
- **Bedrock** access is restricted to a single specified model ARN.
- **SNS** topic uses the AWS-managed KMS key for encryption.

## Reliability

- DynamoDB: PAY_PER_REQUEST billing handles bursty writes; PITR enabled.
- Lambda: idempotent design — re-runs on the same day overwrite the same items.
- CloudWatch alarms fire on Lambda errors and API 5xx rates.
- SNS subscriptions ensure a human is always notified of failures.

## Cost (production scale)

For an environment monitoring an account with ~$100k/month spend:

| Service | Monthly cost |
|---------|--------------|
| Lambda (4 functions, ~30 invocations) | ~$0.05 |
| DynamoDB (PAY_PER_REQUEST, ~10 MB) | ~$0.50 |
| API Gateway (~50K requests) | ~$0.18 |
| S3 + CloudFront | ~$0.75 |
| Bedrock (4 weekly + ad-hoc invokes) | ~$0.40 |
| CloudWatch Logs | ~$0.10 |
| **Total** | **~$2/month** |

## Extension Points

- **Multi-account**: Add a Cost Explorer cross-account role and iterate over linked accounts in `cost_collector`.
- **Tag-based grouping**: Extend the collector to also `GroupBy` cost allocation tags.
- **Slack interactive messages**: Replace the raw webhook with a small Lambda that posts Block Kit messages.
- **Forecasting**: Add a Prophet/SARIMA-based forecast Lambda for finer-grained predictions.
- **Cost categorization**: Use Bedrock to auto-tag spend by environment/team based on resource ARNs.
