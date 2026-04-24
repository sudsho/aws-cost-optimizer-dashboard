data "aws_iam_policy_document" "lambda_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# ---------- Cost Collector ----------
resource "aws_iam_role" "cost_collector" {
  name               = "${local.name_prefix}-collector-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

data "aws_iam_policy_document" "cost_collector" {
  statement {
    sid     = "ReadCostExplorer"
    actions = [
      "ce:GetCostAndUsage",
      "ce:GetCostForecast",
      "ce:GetDimensionValues",
      "ce:GetTags",
      "ce:GetReservationUtilization",
      "ce:GetSavingsPlansUtilization"
    ]
    resources = ["*"]
  }

  statement {
    sid       = "WriteCostHistory"
    actions   = ["dynamodb:PutItem", "dynamodb:BatchWriteItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.cost_history.arn]
  }

  statement {
    sid       = "PublishAlerts"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }

  statement {
    sid     = "Logs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogGroup"]
    resources = ["arn:aws:logs:*:*:*"]
  }
}

resource "aws_iam_role_policy" "cost_collector" {
  role   = aws_iam_role.cost_collector.id
  policy = data.aws_iam_policy_document.cost_collector.json
}

# ---------- Cost Analyzer ----------
resource "aws_iam_role" "cost_analyzer" {
  name               = "${local.name_prefix}-analyzer-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

data "aws_iam_policy_document" "cost_analyzer" {
  statement {
    sid       = "ReadCostHistory"
    actions   = ["dynamodb:Query", "dynamodb:Scan", "dynamodb:GetItem"]
    resources = [
      aws_dynamodb_table.cost_history.arn,
      "${aws_dynamodb_table.cost_history.arn}/index/*"
    ]
  }

  statement {
    sid       = "PublishAlerts"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }

  statement {
    sid     = "Logs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogGroup"]
    resources = ["arn:aws:logs:*:*:*"]
  }
}

resource "aws_iam_role_policy" "cost_analyzer" {
  role   = aws_iam_role.cost_analyzer.id
  policy = data.aws_iam_policy_document.cost_analyzer.json
}

# ---------- Recommendations (Bedrock) ----------
resource "aws_iam_role" "recommendations" {
  name               = "${local.name_prefix}-recommendations-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

data "aws_iam_policy_document" "recommendations" {
  statement {
    sid     = "InvokeBedrock"
    actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [
      "arn:aws:bedrock:${var.aws_region}::foundation-model/${var.bedrock_model_id}"
    ]
  }

  statement {
    sid       = "ReadCostHistory"
    actions   = ["dynamodb:Query", "dynamodb:Scan", "dynamodb:GetItem"]
    resources = [
      aws_dynamodb_table.cost_history.arn,
      "${aws_dynamodb_table.cost_history.arn}/index/*"
    ]
  }

  statement {
    sid       = "WriteRecommendations"
    actions   = ["dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.recommendations.arn]
  }

  statement {
    sid     = "Logs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogGroup"]
    resources = ["arn:aws:logs:*:*:*"]
  }
}

resource "aws_iam_role_policy" "recommendations" {
  role   = aws_iam_role.recommendations.id
  policy = data.aws_iam_policy_document.recommendations.json
}

# ---------- API Lambda ----------
resource "aws_iam_role" "api" {
  name               = "${local.name_prefix}-api-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid     = "ReadAllTables"
    actions = ["dynamodb:Query", "dynamodb:Scan", "dynamodb:GetItem"]
    resources = [
      aws_dynamodb_table.cost_history.arn,
      "${aws_dynamodb_table.cost_history.arn}/index/*",
      aws_dynamodb_table.recommendations.arn,
      "${aws_dynamodb_table.recommendations.arn}/index/*"
    ]
  }

  statement {
    sid       = "InvokeRecommender"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.recommendations.arn]
  }

  statement {
    sid     = "Logs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogGroup"]
    resources = ["arn:aws:logs:*:*:*"]
  }
}

resource "aws_iam_role_policy" "api" {
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}
