#!/usr/bin/env python3
"""
Seed the cost_history DynamoDB table with realistic demo data.

Useful for previewing the dashboard before the daily collector has gathered
real cost data. Generates ~30 days of synthetic spend across common AWS services
with realistic distributions and a couple of injected anomalies.

Usage:
    export AWS_PROFILE=your-profile
    export TABLE_NAME=aws-cost-opt-dev-cost-history
    python scripts/seed_demo_data.py
"""

import os
import sys
import time
import random
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3

SERVICES = [
    ("Amazon Elastic Compute Cloud - Compute", "us-east-1", 22.0, 4.0),
    ("Amazon Relational Database Service",     "us-east-1", 12.5, 2.0),
    ("Amazon Simple Storage Service",          "us-east-1",  6.8, 0.8),
    ("AWS Lambda",                              "us-east-1",  0.45, 0.1),
    ("Amazon DynamoDB",                         "us-east-1",  2.1, 0.3),
    ("Amazon CloudFront",                       "global",     1.7, 0.3),
    ("Amazon Elastic Container Service",        "us-east-1",  4.2, 0.6),
    ("Amazon CloudWatch",                       "us-east-1",  1.9, 0.2),
    ("Amazon Virtual Private Cloud",            "us-east-1",  3.5, 0.4),
    ("AWS Key Management Service",              "us-east-1",  0.3, 0.05),
    ("Amazon Route 53",                         "global",     0.55, 0.1),
    ("AWS Data Transfer",                       "us-east-1",  2.8, 0.6),
    ("Amazon Elastic Block Store",              "us-east-1",  5.2, 0.5),
    ("Amazon API Gateway",                      "us-east-1",  0.85, 0.15),
    ("Amazon Bedrock",                          "us-east-1",  3.4, 1.2),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", default=os.environ.get("TABLE_NAME"))
    parser.add_argument("--account", default=os.environ.get("ACCOUNT_ID"))
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    if not args.table:
        print("ERROR: --table or TABLE_NAME env var required", file=sys.stderr)
        sys.exit(1)

    if not args.account:
        sts = boto3.client("sts")
        args.account = sts.get_caller_identity()["Account"]

    print(f"Seeding {args.days} days of demo data into {args.table} (account={args.account})")

    ddb = boto3.resource("dynamodb", region_name=args.region)
    table = ddb.Table(args.table)
    ttl = int(time.time()) + (90 * 86400)

    today = datetime.now(timezone.utc).date()
    random.seed(42)

    written = 0
    with table.batch_writer() as batch:
        for d in range(args.days):
            date = today - timedelta(days=args.days - d)
            for service, region, mean, std in SERVICES:
                # Daily noise
                cost = max(0.05, random.gauss(mean, std))

                # Inject an anomaly: EC2 spike on day 25, S3 drop on day 28
                if "Compute" in service and d == 25:
                    cost = mean * 3.5
                if "Simple Storage" in service and d == 28:
                    cost = mean * 0.2

                pk = f"ACCOUNT#{args.account}"
                sk = f"DATE#{date}#SERVICE#{service}#REGION#{region}"

                batch.put_item(Item={
                    "pk": pk,
                    "sk": sk,
                    "service": service,
                    "region": region,
                    "date": str(date),
                    "cost_usd": Decimal(str(round(cost, 4))),
                    "usage_qty": Decimal(str(round(random.uniform(10, 1000), 2))),
                    "usage_unit": "Hrs",
                    "granularity": "DAILY",
                    "ttl": ttl,
                })
                written += 1

    print(f"Wrote {written} demo cost records.")


if __name__ == "__main__":
    main()
