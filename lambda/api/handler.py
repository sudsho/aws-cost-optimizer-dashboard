"""
API Lambda - serves the dashboard frontend

Routes:
  GET  /health                       liveness check
  GET  /costs/summary                aggregated spend (last 30 days)
  GET  /costs/by-service?days=N      per-service breakdown
  GET  /costs/timeseries?days=N      daily totals
  GET  /costs/top?days=N&limit=K     top K services
  GET  /recommendations/latest       most recent Bedrock recommendation set
  POST /recommendations/refresh      trigger a new recommendation run
"""

import os
import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

ddb = boto3.resource("dynamodb")
lambda_client = boto3.client("lambda")
sts = boto3.client("sts")

COST_TABLE = os.environ["COST_HISTORY_TABLE"]
RECS_TABLE = os.environ["RECOMMENDATIONS_TABLE"]
RECS_FUNCTION = os.environ["RECOMMENDATIONS_FUNCTION"]


CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Content-Type": "application/json",
}


class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


def lambda_handler(event, context):
    method = event.get("httpMethod", "GET")
    path = event.get("path", "/")
    qs = event.get("queryStringParameters") or {}

    logger.info("Request: %s %s qs=%s", method, path, qs)

    try:
        if method == "OPTIONS":
            return ok({})

        # routing
        if path == "/health" or path.endswith("/health"):
            return ok({"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()})

        if path.endswith("/costs/summary"):
            return ok(handle_summary(int(qs.get("days", 30))))

        if path.endswith("/costs/by-service"):
            return ok(handle_by_service(int(qs.get("days", 30))))

        if path.endswith("/costs/timeseries"):
            return ok(handle_timeseries(int(qs.get("days", 30))))

        if path.endswith("/costs/top"):
            return ok(handle_top(int(qs.get("days", 7)), int(qs.get("limit", 10))))

        if path.endswith("/recommendations/latest"):
            return ok(handle_latest_recs())

        if path.endswith("/recommendations/refresh") and method == "POST":
            return ok(handle_refresh_recs())

        return error(404, f"Unknown route: {method} {path}")

    except Exception as exc:
        logger.exception("Request failed")
        return error(500, str(exc))


# --------- handlers ---------

def handle_summary(days):
    rows = load_cost_history(days)
    total = sum(float(r["cost_usd"]) for r in rows)
    by_day = defaultdict(float)
    services = set()
    for r in rows:
        by_day[r["date"]] += float(r["cost_usd"])
        services.add(r["service"])

    daily_avg = total / max(days, 1)
    return {
        "period_days": days,
        "total_usd": round(total, 2),
        "daily_avg_usd": round(daily_avg, 2),
        "service_count": len(services),
        "data_points": len(rows),
    }


def handle_by_service(days):
    rows = load_cost_history(days)
    by_service = defaultdict(float)
    for r in rows:
        by_service[r["service"]] += float(r["cost_usd"])

    services = [
        {"service": s, "total_usd": round(c, 2), "pct_of_total": 0}
        for s, c in by_service.items()
    ]
    grand_total = sum(s["total_usd"] for s in services) or 1
    for s in services:
        s["pct_of_total"] = round((s["total_usd"] / grand_total) * 100, 1)
    services.sort(key=lambda x: x["total_usd"], reverse=True)

    return {"period_days": days, "services": services}


def handle_timeseries(days):
    rows = load_cost_history(days)
    by_day = defaultdict(float)
    for r in rows:
        by_day[r["date"]] += float(r["cost_usd"])

    series = sorted(
        ({"date": d, "cost_usd": round(c, 2)} for d, c in by_day.items()),
        key=lambda x: x["date"],
    )
    return {"period_days": days, "series": series}


def handle_top(days, limit):
    rows = load_cost_history(days)
    by_service = defaultdict(float)
    for r in rows:
        by_service[r["service"]] += float(r["cost_usd"])

    top = sorted(
        ({"service": s, "total_usd": round(c, 2)} for s, c in by_service.items()),
        key=lambda x: x["total_usd"], reverse=True,
    )[:limit]

    return {"period_days": days, "limit": limit, "top": top}


def handle_latest_recs():
    table = ddb.Table(RECS_TABLE)
    # Scan with limit and sort by generated_at descending. For a real
    # high-traffic workload we'd use a proper GSI query.
    resp = table.scan(Limit=20)
    items = resp.get("Items", [])
    if not items:
        return {"recommendations": [], "summary": "No recommendations generated yet."}

    items.sort(key=lambda x: x.get("generated_at", ""), reverse=True)
    latest = items[0]
    return {
        "rec_id": latest.get("rec_id"),
        "generated_at": latest.get("generated_at"),
        "summary": latest.get("summary", ""),
        "recommendations": latest.get("recommendations", []),
        "cost_context": latest.get("cost_context", {}),
    }


def handle_refresh_recs():
    """Async invoke the recommendations Lambda."""
    lambda_client.invoke(
        FunctionName=RECS_FUNCTION,
        InvocationType="Event",
        Payload=json.dumps({"trigger": "api-refresh", "lookback_days": 30}),
    )
    return {"status": "triggered", "message": "Recommendation refresh started. Check back in ~30 seconds."}


# --------- helpers ---------

def load_cost_history(days):
    account_id = sts.get_caller_identity()["Account"]
    table = ddb.Table(COST_TABLE)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days)
    pk = f"ACCOUNT#{account_id}"

    rows = []
    last_key = None
    while True:
        kwargs = {
            "KeyConditionExpression": Key("pk").eq(pk) &
                                      Key("sk").between(
                                          f"DATE#{start}",
                                          f"DATE#{end}#~"
                                      )
        }
        if last_key:
            kwargs["ExclusiveStartKey"] = last_key
        resp = table.query(**kwargs)
        rows.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break

    return rows


def ok(body):
    return {
        "statusCode": 200,
        "headers": CORS_HEADERS,
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def error(code, message):
    return {
        "statusCode": code,
        "headers": CORS_HEADERS,
        "body": json.dumps({"error": message}),
    }
