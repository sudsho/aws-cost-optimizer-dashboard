"""
Realistic mock AWS cost data generator.

Produces 90 days of synthetic cost data across common AWS services with
realistic distributions, weekday/weekend seasonality, and a few injected
anomalies so the dashboard has interesting patterns to display.

The output mirrors the schema produced by the real Cost Explorer collector,
so this same data shape works with the AWS-deployed version too.
"""

import random
from datetime import date, timedelta
from collections import defaultdict
from typing import Dict, List


# (service, primary_region, mean_daily_usd, stddev, weekend_factor)
SERVICES = [
    ("Amazon Elastic Compute Cloud - Compute", "us-east-1", 78.0,  9.0,  0.55),
    ("Amazon Relational Database Service",     "us-east-1", 42.5,  4.0,  0.85),
    ("Amazon Simple Storage Service",          "us-east-1", 28.8,  2.5,  0.95),
    ("AWS Lambda",                              "us-east-1",  3.2,  0.6,  0.65),
    ("Amazon DynamoDB",                         "us-east-1",  9.4,  1.1,  0.75),
    ("Amazon CloudFront",                       "global",     7.7,  1.4,  1.10),
    ("Amazon Elastic Container Service",        "us-east-1", 18.2,  2.1,  0.60),
    ("Amazon CloudWatch",                       "us-east-1",  6.9,  0.5,  0.95),
    ("Amazon Virtual Private Cloud",            "us-east-1", 14.5,  0.8,  1.00),
    ("AWS Key Management Service",              "us-east-1",  1.3,  0.15, 0.95),
    ("Amazon Route 53",                         "global",     0.95, 0.10, 1.00),
    ("AWS Data Transfer",                       "us-east-1", 11.8,  2.6,  0.70),
    ("Amazon Elastic Block Store",              "us-east-1", 22.2,  1.5,  0.95),
    ("Amazon API Gateway",                      "us-east-1",  3.85, 0.55, 0.65),
    ("Amazon Bedrock",                          "us-east-1", 14.4,  3.2,  0.80),
    ("Amazon Elastic Load Balancing",           "us-east-1",  8.4,  0.6,  0.90),
    ("Amazon SageMaker",                        "us-east-1", 31.5,  6.0,  0.45),
    ("AWS Secrets Manager",                     "us-east-1",  0.85, 0.08, 1.00),
    ("Amazon ElastiCache",                      "us-east-1", 15.6,  1.2,  0.95),
    ("AWS Glue",                                "us-east-1",  5.4,  1.5,  0.50),
]


def generate_cost_data(days: int = 90, seed: int = 42) -> List[Dict]:
    """Generate `days` of realistic synthetic cost rows."""
    random.seed(seed)
    today = date.today()
    rows = []

    for day_offset in range(days):
        d = today - timedelta(days=days - day_offset - 1)
        is_weekend = d.weekday() >= 5

        for service, region, mean, std, wf in SERVICES:
            base = mean * (wf if is_weekend else 1.0)
            cost = max(0.05, random.gauss(base, std))

            # Inject a clear EC2 spike 3 days ago
            if "Compute" in service and day_offset == days - 3:
                cost = mean * 2.8

            # Bedrock usage growing over time (realistic adoption pattern)
            if service == "Amazon Bedrock":
                growth = 1.0 + (day_offset / days) * 0.6
                cost *= growth

            # SageMaker has occasional training runs (3x spike every ~10 days)
            if service == "Amazon SageMaker" and day_offset % 11 == 5:
                cost *= 3.0

            # Slow upward drift on EBS (forgotten volumes accumulating)
            if service == "Amazon Elastic Block Store":
                cost += day_offset * 0.08

            rows.append({
                "date": d.isoformat(),
                "service": service,
                "region": region,
                "cost_usd": round(cost, 4),
            })

    return rows


def aggregate_by_service(rows: List[Dict], days: int = None) -> List[Dict]:
    """Sum spend per service over the period."""
    if days is not None:
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        rows = [r for r in rows if r["date"] >= cutoff]

    by_service = defaultdict(float)
    for r in rows:
        by_service[r["service"]] += r["cost_usd"]

    total = sum(by_service.values()) or 1
    out = [
        {
            "service": svc,
            "total_usd": round(c, 2),
            "pct_of_total": round((c / total) * 100, 1),
        }
        for svc, c in by_service.items()
    ]
    out.sort(key=lambda x: x["total_usd"], reverse=True)
    return out


def aggregate_by_day(rows: List[Dict], days: int = None) -> List[Dict]:
    """Sum spend per day."""
    if days is not None:
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        rows = [r for r in rows if r["date"] >= cutoff]

    by_day = defaultdict(float)
    for r in rows:
        by_day[r["date"]] += r["cost_usd"]

    return sorted(
        ({"date": d, "cost_usd": round(c, 2)} for d, c in by_day.items()),
        key=lambda x: x["date"],
    )


def detect_anomalies(rows: List[Dict], threshold: float = 2.0) -> List[Dict]:
    """Simple z-score anomaly detection per service."""
    import statistics

    by_service_day = defaultdict(lambda: defaultdict(float))
    for r in rows:
        by_service_day[r["service"]][r["date"]] += r["cost_usd"]

    anomalies = []
    for service, daily in by_service_day.items():
        values = list(daily.values())
        if len(values) < 7:
            continue

        latest_date = max(daily.keys())
        latest_cost = daily[latest_date]
        history = [v for d, v in daily.items() if d != latest_date]

        if not history:
            continue
        mean = statistics.mean(history)
        try:
            stdev = statistics.stdev(history)
        except statistics.StatisticsError:
            continue
        if stdev == 0 or mean < 1.0:
            continue

        z = (latest_cost - mean) / stdev
        if abs(z) >= threshold:
            anomalies.append({
                "service": service,
                "date": latest_date,
                "latest_cost": round(latest_cost, 2),
                "mean_cost": round(mean, 2),
                "zscore": round(z, 2),
                "direction": "spike" if z > 0 else "drop",
            })

    anomalies.sort(key=lambda x: abs(x["zscore"]), reverse=True)
    return anomalies


def cost_summary(rows: List[Dict], days: int = 30) -> Dict:
    """Build a summary suitable for the LLM prompt."""
    by_svc = aggregate_by_service(rows, days)
    total = sum(s["total_usd"] for s in by_svc)
    return {
        "period_days": days,
        "total_spend_usd": round(total, 2),
        "services": [
            {
                "service": s["service"],
                "total_usd_30d": s["total_usd"],
                "avg_daily_usd": round(s["total_usd"] / max(days, 1), 2),
                "pct_of_total": s["pct_of_total"],
            }
            for s in by_svc[:25]
        ],
    }
