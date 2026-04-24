"""
GenAI cost advisor.

Uses the Anthropic API directly when an API key is available (so the live
Streamlit demo can produce real recommendations without AWS deployment).
Falls back to a curated set of mock recommendations when no key is set,
so the dashboard always has something interesting to show.
"""

import os
import json
from typing import Dict, List


SYSTEM_PROMPT = """You are an expert AWS FinOps consultant. Given a customer's recent AWS cost data, identify the highest-impact cost-optimization opportunities and produce concrete, prioritized recommendations.

For each recommendation provide:
- title: short action-oriented headline (under 80 chars)
- service: the AWS service involved
- priority: HIGH | MEDIUM | LOW
- estimated_monthly_savings_usd: realistic dollar estimate
- effort: LOW | MEDIUM | HIGH (engineering hours)
- rationale: 2-3 sentence explanation grounded in the data shown
- actions: array of 2-5 specific implementation steps

Focus on these categories: rightsizing EC2/RDS, EBS volume cleanup, S3 lifecycle policies, NAT Gateway alternatives, idle Load Balancers, Reserved Instance / Savings Plan opportunities, unused Elastic IPs, CloudWatch log retention, data transfer reduction, SageMaker endpoint scaling.

Respond ONLY with valid JSON in this exact shape:
{
  "summary": "1-2 sentence high-level overview of the cost picture",
  "recommendations": [ ... ]
}

Do not invent services that aren't in the input data. Be conservative with savings estimates."""


MOCK_RECOMMENDATIONS = {
    "summary": "Spend is dominated by EC2, SageMaker, and RDS in us-east-1. Several optimization opportunities exist in compute rightsizing, storage cleanup, and reserved capacity commitments.",
    "recommendations": [
        {
            "title": "Rightsize EC2 instances - several are over-provisioned",
            "service": "Amazon Elastic Compute Cloud - Compute",
            "priority": "HIGH",
            "estimated_monthly_savings_usd": 620.00,
            "effort": "MEDIUM",
            "rationale": "EC2 is the largest line item at ~34% of total spend. Recent 30-day trend shows steady utilization patterns suggesting workloads can fit on smaller instance types. AWS Compute Optimizer typically identifies 20-30% savings via rightsizing.",
            "actions": [
                "Enable AWS Compute Optimizer in the account",
                "Export Compute Optimizer recommendations CSV",
                "Test smaller instance types for top 5 candidates in non-prod",
                "Apply rightsizing during a scheduled maintenance window",
                "Re-evaluate after 2 weeks to confirm performance is unaffected",
            ],
        },
        {
            "title": "Purchase Compute Savings Plans for steady workloads",
            "service": "Amazon Elastic Compute Cloud - Compute",
            "priority": "HIGH",
            "estimated_monthly_savings_usd": 480.00,
            "effort": "LOW",
            "rationale": "Daily EC2 spend is consistent enough to support a 1-year Compute Savings Plan covering ~70% of baseline usage. Savings Plans typically reduce on-demand costs by 27% with no operational changes.",
            "actions": [
                "Analyze the last 90 days of EC2 usage in Cost Explorer",
                "Use the Savings Plans recommendation engine to size the commitment",
                "Start with a 1-year No Upfront plan to limit risk",
                "Monitor coverage % weekly for the first month",
            ],
        },
        {
            "title": "Set S3 lifecycle policies on infrequently accessed data",
            "service": "Amazon Simple Storage Service",
            "priority": "MEDIUM",
            "estimated_monthly_savings_usd": 145.00,
            "effort": "LOW",
            "rationale": "S3 spend is significant and growing. Most buckets default to Standard storage even though log/backup data is accessed rarely. S3 Intelligent-Tiering or Glacier transitions reduce per-GB costs by 40-90%.",
            "actions": [
                "Run S3 Storage Lens to identify cold data",
                "Enable Intelligent-Tiering on logs/backup buckets",
                "Add lifecycle rules to transition data >90 days old to Glacier IR",
                "Set abort-incomplete-multipart-upload rule for all buckets",
            ],
        },
        {
            "title": "Right-size SageMaker endpoints during off-hours",
            "service": "Amazon SageMaker",
            "priority": "MEDIUM",
            "estimated_monthly_savings_usd": 320.00,
            "effort": "MEDIUM",
            "rationale": "SageMaker is the 4th largest cost driver with visible 3x spikes every ~10 days indicating training runs, plus persistent endpoint costs. Auto-scaling endpoints down during low-traffic hours yields immediate savings.",
            "actions": [
                "Identify which endpoints have <30% utilization in CloudWatch",
                "Configure endpoint auto-scaling with a minimum of 1 instance",
                "Migrate suitable workloads to Serverless Inference",
                "Schedule training jobs during Spot-eligible hours",
            ],
        },
        {
            "title": "Clean up orphaned EBS volumes and old snapshots",
            "service": "Amazon Elastic Block Store",
            "priority": "MEDIUM",
            "estimated_monthly_savings_usd": 95.00,
            "effort": "LOW",
            "rationale": "EBS spend shows a slow upward drift pattern characteristic of orphaned volumes accumulating after instance termination. Older-than-180-day snapshots also contribute to growing storage charges.",
            "actions": [
                "Run a script to list all EBS volumes in 'available' state",
                "Tag volumes with owner/purpose; delete untagged after 7 days",
                "Set up Recycle Bin for safe deletion",
                "Add a snapshot lifecycle policy to expire snapshots >90 days",
            ],
        },
        {
            "title": "Replace NAT Gateway with VPC endpoints for AWS API calls",
            "service": "AWS Data Transfer",
            "priority": "MEDIUM",
            "estimated_monthly_savings_usd": 180.00,
            "effort": "MEDIUM",
            "rationale": "Data transfer costs are notable and are often dominated by NAT Gateway charges for traffic to S3, DynamoDB, and other AWS services. VPC Gateway Endpoints (free) and Interface Endpoints (cheap) eliminate this charge for AWS API traffic.",
            "actions": [
                "Identify top traffic destinations using VPC Flow Logs",
                "Create Gateway Endpoints for S3 and DynamoDB (no cost)",
                "Create Interface Endpoints for high-traffic services",
                "Update route tables to use the endpoints",
            ],
        },
        {
            "title": "Reduce CloudWatch log retention to a sane default",
            "service": "Amazon CloudWatch",
            "priority": "LOW",
            "estimated_monthly_savings_usd": 45.00,
            "effort": "LOW",
            "rationale": "Many CloudWatch log groups default to 'Never expire' which causes unbounded storage growth. Most operational logs only need 14-30 days of retention; longer-term retention should go to S3 with lifecycle.",
            "actions": [
                "List all log groups with no retention policy",
                "Set retention to 14 days for application logs",
                "Set retention to 30 days for audit/security logs",
                "Export critical logs to S3 with Glacier transition for compliance",
            ],
        },
        {
            "title": "Consolidate underutilized RDS instances",
            "service": "Amazon Relational Database Service",
            "priority": "LOW",
            "estimated_monthly_savings_usd": 220.00,
            "effort": "HIGH",
            "rationale": "RDS is the second-largest cost driver. Multi-AZ, oversized instances are common; some non-prod databases may be candidates for Aurora Serverless v2 which scales to near-zero during idle periods.",
            "actions": [
                "Audit RDS Performance Insights for low-utilization instances",
                "Migrate dev/staging databases to Aurora Serverless v2",
                "Right-size production instances based on actual peak metrics",
                "Consider Reserved Instances for workloads stable over 12+ months",
            ],
        },
    ],
}


def get_recommendations(cost_summary: Dict, api_key: str = None) -> Dict:
    """
    Returns recommendations dict with the same shape as the production Lambda.

    If ANTHROPIC_API_KEY (or passed-in api_key) is available, calls the real
    Claude API. Otherwise returns curated mock recommendations.
    """
    key = api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_API_KEY")

    if not key:
        return {**MOCK_RECOMMENDATIONS, "_source": "mock"}

    try:
        from anthropic import Anthropic

        client = Anthropic(api_key=key)
        user_prompt = (
            f"Here is the AWS cost data for the last {cost_summary['period_days']} days:\n\n"
            f"Total spend: ${cost_summary['total_spend_usd']:,.2f}\n\n"
            f"Top services by spend:\n"
            f"{json.dumps(cost_summary['services'], indent=2)}\n\n"
            f"Generate cost-optimization recommendations. Respond with valid JSON only."
        )

        message = client.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.2,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        text = message.content[0].text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(line for line in lines if not line.strip().startswith("```"))

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}") + 1
            parsed = json.loads(text[start:end])

        parsed["_source"] = "live"
        return parsed

    except Exception as exc:
        # Fall back to mock data if anything goes wrong
        return {**MOCK_RECOMMENDATIONS, "_source": f"mock (fallback: {type(exc).__name__})"}
