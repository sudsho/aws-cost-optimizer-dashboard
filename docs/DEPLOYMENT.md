# Deployment Guide

## Prerequisites

| Tool | Version |
|------|---------|
| Terraform | >= 1.6 |
| AWS CLI | >= 2.13 |
| Python | >= 3.11 |
| Bash | (any modern POSIX shell) |
| zip | (system) |

You also need:
- An AWS account with admin or sufficiently scoped permissions to create IAM roles, Lambda functions, API Gateway, DynamoDB, S3, CloudFront, EventBridge, and SNS resources.
- Bedrock model access for `anthropic.claude-3-sonnet-20240229-v1:0` enabled in the AWS console (Bedrock → Model access → Manage model access).

## Step-by-step

### 1. Configure AWS credentials

```bash
aws configure
# or use SSO:
aws configure sso
```

Verify:

```bash
aws sts get-caller-identity
```

### 2. Set Terraform variables

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`:

```hcl
aws_region         = "us-east-1"
environment        = "dev"
alert_email        = "you@example.com"
slack_webhook_url  = "https://hooks.slack.com/services/..."  # optional
monthly_budget_usd = 500
```

### 3. Deploy

From the project root:

```bash
./scripts/deploy.sh
```

This will:
1. Package each Lambda function as a zip.
2. Run `terraform init` and `terraform plan`.
3. Prompt you to confirm.
4. Apply the plan.
5. Print the dashboard URL and API URL.

### 4. Confirm SNS subscription

Within ~1 minute of `terraform apply` completing, check the email inbox for `alert_email`. There will be a confirmation message from AWS — click the link to confirm.

### 5. Trigger the first collection (optional)

By default, the cost collector runs daily at 06:00 UTC. To populate the dashboard immediately:

```bash
aws lambda invoke \
  --function-name aws-cost-opt-dev-cost-collector \
  --payload '{}' \
  /tmp/out.json && cat /tmp/out.json
```

Or seed demo data for testing:

```bash
export TABLE_NAME=$(terraform output -raw dynamodb_table_name)
python ../scripts/seed_demo_data.py
```

### 6. Generate first recommendations

```bash
aws lambda invoke \
  --function-name aws-cost-opt-dev-recommendations \
  --payload '{"lookback_days": 30}' \
  /tmp/out.json && cat /tmp/out.json
```

Then refresh the dashboard.

### 7. Open the dashboard

Get the URL from Terraform output:

```bash
terraform output -raw dashboard_url
```

Open it in your browser.

## Updating

After making code changes:

```bash
./scripts/deploy.sh
```

Terraform's `archive_file` will detect changed source code and update the Lambda functions. Frontend changes are detected via `etag` on the S3 objects.

## Tear down

```bash
./scripts/teardown.sh
```

This destroys all resources. The S3 bucket is configured with `force_destroy = true` so versioned objects won't block destruction.

## Troubleshooting

### "Bedrock model access denied"
You need to enable model access in the AWS Bedrock console for `anthropic.claude-3-sonnet-20240229-v1:0`. This is a one-time per-region setting.

### "Cost Explorer returned no data"
Cost Explorer takes ~24h to populate after enabling. New accounts may need to wait or use the demo data seeder to preview the dashboard.

### "Lambda timeout"
The recommendations Lambda has a 120s timeout because Bedrock calls can be slow. If you still hit timeouts, increase `timeout` in `terraform/lambda.tf`.

### "CORS errors in browser"
The API Gateway is configured to allow `*` origins. If you're hitting CORS errors, verify that:
- The OPTIONS method on `/{proxy+}` exists (`terraform apply` should create it).
- Your browser isn't caching an old preflight response — try an incognito window.

### "S3 bucket name already exists"
The bucket name uses a random suffix to avoid collisions. If you somehow still hit this, delete the existing bucket or change `random_id.suffix.byte_length`.

## CI/CD

A GitHub Actions workflow at `.github/workflows/ci.yml` runs:
- Python lint (ruff) on all Lambda code
- Terraform format check and validate
- A dry-run package of all Lambda zips

To enable auto-deploy on push to `main`, add an OIDC role and uncomment the `deploy` job in the workflow file.
