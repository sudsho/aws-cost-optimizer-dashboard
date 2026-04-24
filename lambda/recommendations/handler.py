"""
Recommendations Lambda - GenAI-powered cost optimization advisor

Calls Amazon Bedrock (Claude 3 Sonnet) with a structured prompt containing
recent cost data, anomalies, and idle resource candidates. The model returns
prioritized, plain-English recommendations with estimated monthly savings.

Triggered:
  - Weekly via EventBridge (default)
  - On-demand via API Gateway
"""

import os
import json
import logging
import uuid
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

bedrock = boto3.client("bedrock-runtime", region_name=os.environ.get("BEDROCK_REGION", "us-east-1"))
ddb = boto3.resource("dynamodb")
sts = boto3.client("sts")

COST_TABLE = os.environ["COST_HISTORY_TABLE"]
RECS_TABLE = os.environ["RECOMMENDATIONS_TABLE"]
MODEL_ID = os.environ["BEDROCK_MODEL_ID"]
TTL_DAYS = 30


SYSTEM_PROMPT = """You are an expert AWS FinOps consultant. Given a customer's recent AWS cost data, your job is to identify the highest-impact cost-optimization opportunities and produce concrete, prioritized recommendations.

For each recommendation, provide:
- title: short action-oriented headline (under 80 chars)
- service: AWS service involved
- priority: HIGH | MEDIUM | LOW
- estimated_monthly_savings_usd: realistic dollar estimate
- effort: LOW | MEDIUM | HIGH (engineering hours)
- rationale: 2-3 sentence explanation grounded in the data shown
- actions: array of 2-5 specific implementation steps

Focus on these categories: rightsizing EC2/RDS, EBS volume cleanup, S3 lifecycle policies, NAT Gateway alternatives, idle Load Balancers, Reserved Instance / Savings Plan opportunities, unused Elastic IPs, CloudWatch log retention, data transfer reduction.

Respond ONLY with valid JSON in this exact shape:
{
  "summary": "1-2 sentence high-level overview of the cost picture",
  "recommendations": [ ... ]
}

Do not invent services that aren't in the input data. Be conservative with savings estimates."""


def lambda_handler(event, context):
    try:
        account_id = sts.get_caller_identity()["Account"]
        lookback_days = int(event.get("lookback_days", 30)) if isinstance(event, dict) else 30

        cost_summary = build_cost_summary(account_id, lookback_days)

        if not cost_summary["services"]:
            return {"status": "no_data"}

        prompt = build_user_prompt(cost_summary)
        bedrock_response = invoke_bedrock(prompt)
        recommendations = parse_response(bedrock_response)

        rec_id = save_recommendations(account_id, recommendations, cost_summary)

        logger.info("Generated %d recommendations (rec_id=%s)",
                    len(recommendations.get("recommendations", [])), rec_id)

        return {
            "status": "ok",
            "rec_id": rec_id,
            "recommendation_count": len(recommendations.get("recommendations", [])),
            "summary": recommendations.get("summary", ""),
        }
    except Exception:
        logger.exception("Recommendation generation failed")
        raise


def build_cost_summary(account_id, lookback_days):
    """Aggregate the last N days of cost data into a model-friendly summary."""
    table = ddb.Table(COST_TABLE)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=lookback_days)

    pk = f"ACCOUNT#{account_id}"
    items = []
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
        items.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break

    # Aggregate by service
    by_service = defaultdict(lambda: {"total_usd": 0.0, "regions": set(), "days": set()})
    for item in items:
        svc = item["service"]
        by_service[svc]["total_usd"] += float(item["cost_usd"])
        by_service[svc]["regions"].add(item["region"])
        by_service[svc]["days"].add(item["date"])

    services = []
    for svc, data in sorted(by_service.items(), key=lambda x: x[1]["total_usd"], reverse=True):
        if data["total_usd"] < 1.0:
            continue
        services.append({
            "service": svc,
            "total_usd_30d": round(data["total_usd"], 2),
            "avg_daily_usd": round(data["total_usd"] / max(len(data["days"]), 1), 2),
            "regions": sorted(data["regions"]),
            "active_days": len(data["days"]),
        })

    return {
        "account_id": account_id,
        "period_days": lookback_days,
        "total_spend_usd": round(sum(s["total_usd_30d"] for s in services), 2),
        "services": services[:25],
    }


def build_user_prompt(cost_summary):
    """Format the cost summary into a clear prompt for the model."""
    return f"""Here is the AWS cost data for the last {cost_summary['period_days']} days:

Total spend: ${cost_summary['total_spend_usd']:,.2f}

Top services by spend:
{json.dumps(cost_summary['services'], indent=2)}

Based on this data, generate cost-optimization recommendations. Prioritize the highest-impact opportunities first. Remember: respond with valid JSON only."""


def invoke_bedrock(user_prompt):
    """Call Bedrock with the prompt and return the parsed text response."""
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "temperature": 0.2,
        "system": SYSTEM_PROMPT,
        "messages": [
            {"role": "user", "content": user_prompt}
        ]
    })

    logger.info("Invoking Bedrock model %s", MODEL_ID)
    response = bedrock.invoke_model(
        modelId=MODEL_ID,
        body=body,
        contentType="application/json",
        accept="application/json",
    )

    payload = json.loads(response["body"].read())
    text_blocks = payload.get("content", [])
    if not text_blocks:
        raise RuntimeError("Empty response from Bedrock")

    return text_blocks[0].get("text", "")


def parse_response(raw_text):
    """Extract JSON from Bedrock's response, handling markdown fences if present."""
    text = raw_text.strip()
    if text.startswith("```"):
        # strip ``` fences
        lines = text.split("\n")
        text = "\n".join(line for line in lines if not line.strip().startswith("```"))

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find a JSON object anywhere in the response
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])
        raise


def save_recommendations(account_id, recommendations, cost_summary):
    """Persist recommendations to DynamoDB."""
    table = ddb.Table(RECS_TABLE)
    rec_id = f"REC#{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}#{uuid.uuid4().hex[:8]}"
    ttl = int(time.time()) + (TTL_DAYS * 86400)

    item = {
        "rec_id": rec_id,
        "account_id": account_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": recommendations.get("summary", ""),
        "recommendations": json.loads(
            json.dumps(recommendations.get("recommendations", [])),
            parse_float=Decimal,
        ),
        "cost_context": json.loads(
            json.dumps({
                "total_spend_usd": cost_summary["total_spend_usd"],
                "period_days": cost_summary["period_days"],
                "service_count": len(cost_summary["services"]),
            }),
            parse_float=Decimal,
        ),
        "ttl": ttl,
    }
    table.put_item(Item=item)
    return rec_id
