variable "aws_region" {
  description = "AWS region to deploy resources"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Short name used as a prefix for resources"
  type        = string
  default     = "aws-cost-opt"
}

variable "environment" {
  description = "Deployment environment (dev/staging/prod)"
  type        = string
  default     = "dev"
}

variable "owner" {
  description = "Owner tag applied to all resources"
  type        = string
  default     = "platform-team"
}

variable "alert_email" {
  description = "Email address to receive cost anomaly alerts"
  type        = string
}

variable "slack_webhook_url" {
  description = "Optional Slack incoming webhook URL for alerts"
  type        = string
  default     = ""
  sensitive   = true
}

variable "monthly_budget_usd" {
  description = "Monthly budget threshold in USD - alerts fire when projected spend exceeds this"
  type        = number
  default     = 500
}

variable "anomaly_threshold_zscore" {
  description = "Z-score threshold above which a daily spend is flagged as anomalous"
  type        = number
  default     = 2.5
}

variable "lambda_runtime" {
  description = "Python runtime for Lambda functions"
  type        = string
  default     = "python3.11"
}

variable "lambda_memory_mb" {
  description = "Memory allocated to Lambda functions"
  type        = number
  default     = 512
}

variable "lambda_timeout_seconds" {
  description = "Lambda execution timeout"
  type        = number
  default     = 60
}

variable "bedrock_model_id" {
  description = "Bedrock model ID used for GenAI recommendations"
  type        = string
  default     = "anthropic.claude-3-sonnet-20240229-v1:0"
}

variable "cost_collection_schedule" {
  description = "EventBridge cron expression for daily cost collection"
  type        = string
  default     = "cron(0 6 * * ? *)" # 6 AM UTC daily
}

variable "enable_cloudfront" {
  description = "Whether to put CloudFront in front of the dashboard S3 bucket"
  type        = bool
  default     = true
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 14
}
