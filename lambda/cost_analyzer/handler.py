"""
Cost Analyzer Lambda

Detects anomalous daily spend using a rolling z-score over the last 30 days,
per service. Flags any day where (cost - mean) / std > threshold.

Also computes:
- Top 10 services by spend (last 7 days)
- Week-over-week % change per service
- Idle resource candidates (services with negligible usage but recurring cost)

Publishes a summary to SNS when anomalies are found.
"""

import os
import json
import logging
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

ddb = boto3.resource("dynamodb")
sns = boto3.client("sns")
sts = boto3.client("sts")

TABLE_NAME = os.environ["COST_HISTORY_TABLE"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
ZSCORE_THRESHOLD = float(os.environ.get("ANOMALY_THRESHOLD_ZSCORE", "2.5"))
LOOKBACK_DAYS = 30


def lambda_handler(event, context):
    account_id = sts.get_caller_identity()["Account"]
    today = datetime.now(timezone.utc).date()
    lookback_start = today - timedelta(days=LOOKBACK_DAYS)

    logger.info("Analyzing costs from %s to %s", lookback_start, today)

    rows = load_cost_history(account_id, lookback_start, today)
    if not rows:
        logger.warning("No cost data found - skipping analysis")
        return {"status": "no_data"}

    by_service = group_by_service(rows)
    anomalies = detect_anomalies(by_service, ZSCORE_THRESHOLD)
    top_services = top_n_by_spend(by_service, n=10)
    wow_changes = week_over_week(by_service)
    idle = idle_candidates(by_service)

    summary = {
        "account_id": account_id,
        "analysis_date": str(today),
        "anomalies": anomalies,
        "top_services_7d": top_services,
        "wow_changes": wow_changes,
        "idle_candidates": idle,
        "total_services_analyzed": len(by_service),
    }

    if anomalies:
        publish_anomaly_alert(anomalies)

    logger.info("Analysis complete: %d anomalies, %d idle candidates",
                len(anomalies), len(idle))
    return summary


def load_cost_history(account_id, start_date, end_date):
    """Query DynamoDB for all cost rows in the date range."""
    table = ddb.Table(TABLE_NAME)
    pk = f"ACCOUNT#{account_id}"

    rows = []
    last_key = None
    while True:
        kwargs = {
            "KeyConditionExpression": Key("pk").eq(pk) &
                                      Key("sk").between(
                                          f"DATE#{start_date}",
                                          f"DATE#{end_date}#~"
                                      ),
        }
        if last_key:
            kwargs["ExclusiveStartKey"] = last_key

        resp = table.query(**kwargs)
        rows.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break

    return rows


def group_by_service(rows):
    """Returns dict: { service: { date: total_cost } }"""
    out = defaultdict(lambda: defaultdict(float))
    for r in rows:
        service = r["service"]
        date = r["date"]
        cost = float(r["cost_usd"])
        out[service][date] += cost
    return out


def detect_anomalies(by_service, threshold):
    """Find services where today's cost deviates significantly from the mean."""
    anomalies = []
    for service, daily in by_service.items():
        values = list(daily.values())
        if len(values) < 7:
            continue # not enough history

        # use last day as the candidate
        latest_date = max(daily.keys())
        latest_cost = daily[latest_date]
        history = [v for d, v in daily.items() if d != latest_date]

        if len(history) < 5:
            continue

        mean = statistics.mean(history)
        try:
            stdev = statistics.stdev(history)
        except statistics.StatisticsError:
            continue

        if stdev == 0 or mean < 1.0:
            continue # ignore tiny services

        zscore = (latest_cost - mean) / stdev

        if abs(zscore) >= threshold:
            anomalies.append({
                "service": service,
                "date": latest_date,
                "latest_cost": round(latest_cost, 2),
                "mean_cost": round(mean, 2),
                "zscore": round(zscore, 2),
                "direction": "spike" if zscore > 0 else "drop",
            })

    # sort by absolute z-score
    anomalies.sort(key=lambda x: abs(x["zscore"]), reverse=True)
    return anomalies


def top_n_by_spend(by_service, n=10):
    """Top services by total spend over the last 7 days."""
    seven_days_ago = (datetime.now(timezone.utc).date() - timedelta(days=7))
    totals = []
    for service, daily in by_service.items():
        recent = sum(v for d, v in daily.items()
                     if datetime.strptime(d, "%Y-%m-%d").date() >= seven_days_ago)
        if recent > 0:
            totals.append({"service": service, "total_7d_usd": round(recent, 2)})

    totals.sort(key=lambda x: x["total_7d_usd"], reverse=True)
    return totals[:n]


def week_over_week(by_service):
    """Compute % change comparing last 7 days vs prior 7 days."""
    today = datetime.now(timezone.utc).date()
    this_week_start = today - timedelta(days=7)
    last_week_start = today - timedelta(days=14)

    changes = []
    for service, daily in by_service.items():
        this_week = sum(v for d, v in daily.items()
                        if last_week_start < datetime.strptime(d, "%Y-%m-%d").date() <= today and
                        datetime.strptime(d, "%Y-%m-%d").date() > this_week_start)
        last_week = sum(v for d, v in daily.items()
                        if last_week_start < datetime.strptime(d, "%Y-%m-%d").date() <= this_week_start)

        if last_week < 1:
            continue

        pct = ((this_week - last_week) / last_week) * 100
        if abs(pct) >= 20: # only report meaningful shifts
            changes.append({
                "service": service,
                "this_week_usd": round(this_week, 2),
                "last_week_usd": round(last_week, 2),
                "change_pct": round(pct, 1),
            })

    changes.sort(key=lambda x: abs(x["change_pct"]), reverse=True)
    return changes[:15]


def idle_candidates(by_service):
    """Services with steady but low cost - potential idle resources."""
    candidates = []
    for service, daily in by_service.items():
        values = list(daily.values())
        if len(values) < 14:
            continue
        mean = statistics.mean(values)
        # Steady low-cost = candidate (e.g., idle EBS volumes, NAT gateways)
        if 0.5 < mean < 5.0 and statistics.stdev(values) < (mean * 0.2):
            candidates.append({
                "service": service,
                "avg_daily_usd": round(mean, 2),
                "monthly_estimate_usd": round(mean * 30, 2),
            })
    return candidates


def publish_anomaly_alert(anomalies):
    """Send SNS notification with the top 5 anomalies."""
    top5 = anomalies[:5]
    lines = [f"Detected {len(anomalies)} cost anomaly/anomalies\n"]
    for a in top5:
        arrow = "↑" if a["direction"] == "spike" else "↓"
        lines.append(
            f"  {arrow} {a['service']}: ${a['latest_cost']:.2f} "
            f"(avg ${a['mean_cost']:.2f}, z={a['zscore']:.1f}) on {a['date']}"
        )
    lines.append("\nVisit the dashboard for full details and GenAI recommendations.")

    sns.publish(
        TopicArn=SNS_TOPIC_ARN,
        Subject=f"[AWS Cost Optimizer] {len(anomalies)} cost anomaly/anomalies detected",
        Message="\n".join(lines),
    )
