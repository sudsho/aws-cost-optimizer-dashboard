output "api_gateway_url" {
  description = "Invoke URL for the dashboard API"
  value       = "${aws_api_gateway_deployment.this.invoke_url}${aws_api_gateway_stage.this.stage_name}"
}

output "dashboard_url" {
  description = "Public URL of the dashboard"
  value       = var.enable_cloudfront ? "https://${aws_cloudfront_distribution.dashboard[0].domain_name}" : "http://${aws_s3_bucket.dashboard.bucket}.s3-website-${var.aws_region}.amazonaws.com"
}

output "dynamodb_table_name" {
  description = "Name of the DynamoDB cost history table"
  value       = aws_dynamodb_table.cost_history.name
}

output "sns_topic_arn" {
  description = "SNS topic ARN for alerts"
  value       = aws_sns_topic.alerts.arn
}

output "lambda_function_names" {
  description = "Names of all Lambda functions deployed"
  value = {
    collector       = aws_lambda_function.cost_collector.function_name
    analyzer        = aws_lambda_function.cost_analyzer.function_name
    recommendations = aws_lambda_function.recommendations.function_name
    api             = aws_lambda_function.api.function_name
  }
}

output "deployment_summary" {
  description = "Quick reference for what was deployed"
  value = {
    region       = var.aws_region
    environment  = var.environment
    api_url      = "${aws_api_gateway_deployment.this.invoke_url}${aws_api_gateway_stage.this.stage_name}"
    dashboard    = var.enable_cloudfront ? "https://${aws_cloudfront_distribution.dashboard[0].domain_name}" : "S3 website"
    bedrock_model = var.bedrock_model_id
  }
}
