# Daily cost collection trigger
resource "aws_cloudwatch_event_rule" "daily_cost_collection" {
  name                = "${local.name_prefix}-daily-collection"
  description         = "Triggers cost collector once a day"
  schedule_expression = var.cost_collection_schedule
}

resource "aws_cloudwatch_event_target" "daily_cost_collection" {
  rule      = aws_cloudwatch_event_rule.daily_cost_collection.name
  target_id = "cost-collector-lambda"
  arn       = aws_lambda_function.cost_collector.arn
}

resource "aws_lambda_permission" "eventbridge_collector" {
  statement_id  = "AllowEventBridgeInvokeCollector"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.cost_collector.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily_cost_collection.arn
}

# Analyzer runs 1 hour after collector
resource "aws_cloudwatch_event_rule" "daily_analyzer" {
  name                = "${local.name_prefix}-daily-analyzer"
  description         = "Runs anomaly analysis daily after cost collection"
  schedule_expression = "cron(0 7 * * ? *)" # 7 AM UTC
}

resource "aws_cloudwatch_event_target" "daily_analyzer" {
  rule      = aws_cloudwatch_event_rule.daily_analyzer.name
  target_id = "cost-analyzer-lambda"
  arn       = aws_lambda_function.cost_analyzer.arn
}

resource "aws_lambda_permission" "eventbridge_analyzer" {
  statement_id  = "AllowEventBridgeInvokeAnalyzer"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.cost_analyzer.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily_analyzer.arn
}

# Weekly recommendations refresh (Mondays 8 AM UTC)
resource "aws_cloudwatch_event_rule" "weekly_recommendations" {
  name                = "${local.name_prefix}-weekly-recs"
  description         = "Refreshes Bedrock-generated recommendations weekly"
  schedule_expression = "cron(0 8 ? * MON *)"
}

resource "aws_cloudwatch_event_target" "weekly_recommendations" {
  rule      = aws_cloudwatch_event_rule.weekly_recommendations.name
  target_id = "recommendations-lambda"
  arn       = aws_lambda_function.recommendations.arn

  input = jsonencode({
    trigger    = "scheduled-weekly"
    lookback_days = 30
  })
}

resource "aws_lambda_permission" "eventbridge_recommendations" {
  statement_id  = "AllowEventBridgeInvokeRecommendations"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.recommendations.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.weekly_recommendations.arn
}
