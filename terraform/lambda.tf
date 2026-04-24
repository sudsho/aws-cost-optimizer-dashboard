locals {
  lambda_dist_dir = "${path.module}/../lambda"
}

# ---------- Cost Collector ----------
data "archive_file" "cost_collector" {
  type        = "zip"
  source_dir  = "${local.lambda_dist_dir}/cost_collector"
  output_path = "${path.module}/.dist/cost_collector.zip"
  excludes    = ["__pycache__", "*.pyc", "tests"]
}

resource "aws_cloudwatch_log_group" "cost_collector" {
  name              = "/aws/lambda/${local.name_prefix}-cost-collector"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "cost_collector" {
  function_name    = "${local.name_prefix}-cost-collector"
  role             = aws_iam_role.cost_collector.arn
  handler          = "handler.lambda_handler"
  runtime          = var.lambda_runtime
  memory_size      = var.lambda_memory_mb
  timeout          = var.lambda_timeout_seconds
  filename         = data.archive_file.cost_collector.output_path
  source_code_hash = data.archive_file.cost_collector.output_base64sha256

  environment {
    variables = {
      COST_HISTORY_TABLE = aws_dynamodb_table.cost_history.name
      SNS_TOPIC_ARN      = aws_sns_topic.alerts.arn
      MONTHLY_BUDGET_USD = tostring(var.monthly_budget_usd)
      LOG_LEVEL          = "INFO"
    }
  }

  depends_on = [aws_cloudwatch_log_group.cost_collector]
}

# ---------- Cost Analyzer ----------
data "archive_file" "cost_analyzer" {
  type        = "zip"
  source_dir  = "${local.lambda_dist_dir}/cost_analyzer"
  output_path = "${path.module}/.dist/cost_analyzer.zip"
  excludes    = ["__pycache__", "*.pyc", "tests"]
}

resource "aws_cloudwatch_log_group" "cost_analyzer" {
  name              = "/aws/lambda/${local.name_prefix}-cost-analyzer"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "cost_analyzer" {
  function_name    = "${local.name_prefix}-cost-analyzer"
  role             = aws_iam_role.cost_analyzer.arn
  handler          = "handler.lambda_handler"
  runtime          = var.lambda_runtime
  memory_size      = var.lambda_memory_mb
  timeout          = var.lambda_timeout_seconds
  filename         = data.archive_file.cost_analyzer.output_path
  source_code_hash = data.archive_file.cost_analyzer.output_base64sha256

  environment {
    variables = {
      COST_HISTORY_TABLE       = aws_dynamodb_table.cost_history.name
      SNS_TOPIC_ARN            = aws_sns_topic.alerts.arn
      ANOMALY_THRESHOLD_ZSCORE = tostring(var.anomaly_threshold_zscore)
      LOG_LEVEL                = "INFO"
    }
  }

  depends_on = [aws_cloudwatch_log_group.cost_analyzer]
}

# ---------- Recommendations (Bedrock GenAI) ----------
data "archive_file" "recommendations" {
  type        = "zip"
  source_dir  = "${local.lambda_dist_dir}/recommendations"
  output_path = "${path.module}/.dist/recommendations.zip"
  excludes    = ["__pycache__", "*.pyc", "tests"]
}

resource "aws_cloudwatch_log_group" "recommendations" {
  name              = "/aws/lambda/${local.name_prefix}-recommendations"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "recommendations" {
  function_name    = "${local.name_prefix}-recommendations"
  role             = aws_iam_role.recommendations.arn
  handler          = "handler.lambda_handler"
  runtime          = var.lambda_runtime
  memory_size      = 1024 # Bedrock calls benefit from more memory
  timeout          = 120  # Bedrock can take a while
  filename         = data.archive_file.recommendations.output_path
  source_code_hash = data.archive_file.recommendations.output_base64sha256

  environment {
    variables = {
      COST_HISTORY_TABLE     = aws_dynamodb_table.cost_history.name
      RECOMMENDATIONS_TABLE  = aws_dynamodb_table.recommendations.name
      BEDROCK_MODEL_ID       = var.bedrock_model_id
      BEDROCK_REGION         = var.aws_region
      LOG_LEVEL              = "INFO"
    }
  }

  depends_on = [aws_cloudwatch_log_group.recommendations]
}

# ---------- API Lambda ----------
data "archive_file" "api" {
  type        = "zip"
  source_dir  = "${local.lambda_dist_dir}/api"
  output_path = "${path.module}/.dist/api.zip"
  excludes    = ["__pycache__", "*.pyc", "tests"]
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.name_prefix}-api"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "api" {
  function_name    = "${local.name_prefix}-api"
  role             = aws_iam_role.api.arn
  handler          = "handler.lambda_handler"
  runtime          = var.lambda_runtime
  memory_size      = var.lambda_memory_mb
  timeout          = 30
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256

  environment {
    variables = {
      COST_HISTORY_TABLE        = aws_dynamodb_table.cost_history.name
      RECOMMENDATIONS_TABLE     = aws_dynamodb_table.recommendations.name
      RECOMMENDATIONS_FUNCTION  = aws_lambda_function.recommendations.function_name
      LOG_LEVEL                 = "INFO"
    }
  }

  depends_on = [aws_cloudwatch_log_group.api]
}
