"""
Cost Collector Lambda

Pulls daily cost data from AWS Cost Explorer and writes it to DynamoDB.
Runs once per day via EventBridge. Stores raw line items by service/region/tag,
plus a daily aggregate row for quick lookups.

Schema (DynamoDB cost_history table):
    pk           = "ACCOUNT#<account_id>"
    sk           = "DATE#<yyyy-mm-dd>#SERVICE#<service>"
    service      = service name (GSI hash key)
    date         = yyyy-mm-dd (GSI range key)
    region       = AWS region
    cost_usd     = decimal cost
    usage_qty    = decimal quantity
    usage_unit   = unit string
    granularity  = DAILY
    ttl          = epoch seconds (90 days out)
"""

import os
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

ce = boto3.client("ce")
ddb = boto3.resource("dynamodb")
sns = boto3.client("sns")
sts = boto3.client("sts")

TABLE_NAME = os.environ["COST_HISTORY_TABLE"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
MONTHLY_BUDGET_USD = float(os.environ.get("MONTHLY_BUDGET_USD", "500"))
TTL_DAYS = 90


def lambda_handler(event, context):
    """Entry point. Pulls yesterday's cost data and stores it."""
    try:
        account_id = sts.get_caller_identity()["Account"]
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=1)

        logger.info("Collecting costs for %s -> %s (account %s)", start, end, account_id)

        items = fetch_cost_by_service(start, end)
        write_to_dynamodb(account_id, items)

        # Forecast spend for the rest of the month
        forecast = fetch_month_forecast(end)
        if forecast and forecast > MONTHLY_BUDGET_USD:
            send_budget_alert(forecast, MONTHLY_BUDGET_USD)

        return {
            "status": "ok",
            "items_written": len(items),
            "forecast_month_usd": forecast,
            "date": str(start),
        }

    except Exception as exc:
        logger.exception("Cost collection failed")
        notify_failure(str(exc))
        raise


def fetch_cost_by_service(start, end):
    """Query Cost Explorer for daily cost grouped by service & region."""
    paginator_args = {
        "TimePeriod": {"Start": str(start), "End": str(end)},
        "Granularity": "DAILY",
        "Metrics": ["UnblendedCost", "UsageQuantity"],
        "GroupBy": [
            {"Type": "DIMENSION", "Key": "SERVICE"},
            {"Type": "DIMENSION", "Key": "REGION"},
        ],
    }

    items = []
    next_token = None
    while True:
        if next_token:
            paginator_args["NextPageToken"] = next_token
        resp = ce.get_cost_and_usage(**paginator_args)

        for result in resp.get("ResultsByTime", []):
            date = result["TimePeriod"]["Start"]
            for group in result.get("Groups", []):
                service, region = group["Keys"]
                cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
                qty = float(group["Metrics"]["UsageQuantity"]["Amount"])
                unit = group["Metrics"]["UsageQuantity"].get("Unit", "")

                if cost < 0.001:
                    # skip noise rows ($0.00 line items make the table huge)
                    continue

                items.append({
                    "date": date,
                    "service": service,
                    "region": region,
                    "cost_usd": cost,
                    "usage_qty": qty,
                    "usage_unit": unit,
                })

        next_token = resp.get("NextPageToken")
        if not next_token:
            break

    logger.info("Fetched %d cost line items", len(items))
    return items


def fetch_month_forecast(today):
    """Forecast total cost for the current month using Cost Explorer."""
    end_of_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    if today >= end_of_month:
        return None

    try:
        resp = ce.get_cost_forecast(
            TimePeriod={"Start": str(today), "End": str(end_of_month)},
            Metric="UNBLENDED_COST",
            Granularity="MONTHLY",
        )
        forecast = float(resp["Total"]["Amount"])
        logger.info("Month-end forecast: $%.2f", forecast)
        return forecast
    except ClientError as e:
        logger.warning("Forecast not available: %s", e)
        return None


def write_to_dynamodb(account_id, items):
    """Batch-write cost items to DynamoDB."""
    table = ddb.Table(TABLE_NAME)
    ttl = int(time.time()) + (TTL_DAYS * 86400)

    with table.batch_writer() as batch:
        for item in items:
            pk = f"ACCOUNT#{account_id}"
            sk = f"DATE#{item['date']}#SERVICE#{item['service']}#REGION#{item['region']}"

            batch.put_item(Item={
                "pk": pk,
                "sk": sk,
                "service": item["service"],
                "region": item["region"],
                "date": item["date"],
                "cost_usd": Decimal(str(round(item["cost_usd"], 4))),
                "usage_qty": Decimal(str(round(item["usage_qty"], 4))),
                "usage_unit": item["usage_unit"],
                "granularity": "DAILY",
                "ttl": ttl,
            })


def send_budget_alert(forecast, budget):
    """Publish SNS alert when projected spend exceeds budget."""
    pct_over = ((forecast - budget) / budget) * 100
    msg = (
        f"AWS spend forecast EXCEEDS budget\n\n"
        f"Projected month-end: ${forecast:,.2f}\n"
        f"Monthly budget:      ${budget:,.2f}\n"
        f"Over by:             {pct_over:.1f}%\n\n"
        f"Visit the dashboard to view top-spending services and recommendations."
    )
    sns.publish(
        TopicArn=SNS_TOPIC_ARN,
        Subject="[AWS Cost Optimizer] Budget threshold exceeded",
        Message=msg,
    )
    logger.info("Sent budget alert (forecast=$%.2f)", forecast)


def notify_failure(err_msg):
    """Best-effort failure notification."""
    try:
        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject="[AWS Cost Optimizer] Collector run FAILED",
            Message=f"Cost collector lambda failed:\n\n{err_msg}",
        )
    except Exception:
        logger.exception("Failed to send failure notification")
