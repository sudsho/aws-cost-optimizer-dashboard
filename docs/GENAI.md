# GenAI Design Notes

This project uses Amazon Bedrock (Claude 3 Sonnet) to convert raw AWS cost data into actionable, prioritized recommendations. This doc explains the prompt design, output format, and trade-offs.

## Why GenAI for cost optimization?

Cost data on its own is just numbers. Identifying *what to do about it* historically required either:
1. A human FinOps analyst combing through AWS Cost Explorer / Compute Optimizer reports, or
2. Brittle, hard-coded rules ("if EC2 spend > X, suggest reserved instances") that don't generalize well.

A foundation model can reason over heterogeneous cost data, recognize patterns across services, weigh trade-offs (effort vs. savings), and produce coherent prose recommendations — all in seconds, for a fraction of a cent.

## Prompt design

### System prompt (role + format constraints)

The system prompt establishes:
- **Persona**: "expert AWS FinOps consultant"
- **Output schema**: strict JSON with required fields per recommendation
- **Domain constraints**: focus on specific high-impact categories (rightsizing, EBS cleanup, RIs, etc.)
- **Anti-hallucination rule**: "Do not invent services that aren't in the input data"
- **Conservatism rule**: "Be conservative with savings estimates"

### User prompt (data payload)

Each invocation includes:
- Total spend over the lookback window
- Top 25 services by spend, with total + average daily + regions + active days

We deliberately exclude raw line items — Claude doesn't need them and they bloat the context window.

### Structured output

We instruct the model to return JSON only. The Lambda's `parse_response` function handles:
- Markdown code-fence stripping (```json ... ```)
- Fallback bracket-finding if the model wraps the JSON in prose

### Temperature

Set to **0.2** — low enough for consistent, grounded responses, high enough that the model can produce varied wording across runs.

### Token budget

`max_tokens: 4096` is plenty for ~10–15 detailed recommendations. The 30-day cost summary input is typically 3–4 KB.

## Output schema

```typescript
{
  summary: string,            // 1-2 sentence overview
  recommendations: Array<{
    title: string,            // < 80 chars, action-oriented
    service: string,          // AWS service involved
    priority: "HIGH" | "MEDIUM" | "LOW",
    estimated_monthly_savings_usd: number,
    effort: "LOW" | "MEDIUM" | "HIGH",
    rationale: string,        // 2-3 sentences citing the data
    actions: string[]         // 2-5 concrete steps
  }>
}
```

## Cost per invocation

- Input tokens: ~1,500 (system + cost summary)
- Output tokens: ~2,000 (10–15 recommendations)
- At Claude 3 Sonnet pricing (~$3/M input, $15/M output): **~$0.035 per run**

For a weekly schedule + occasional ad-hoc refreshes, this stays well under $1/month.

## Why Claude 3 Sonnet specifically?

- **Good reasoning** for the analytical task (vs. Haiku, which is lighter)
- **Good cost-to-quality ratio** (vs. Opus, which is overkill here)
- **Bedrock-hosted** = no separate API key, IAM-based auth, data stays in the AWS region

You can swap the model by setting `bedrock_model_id` in `terraform.tfvars`. The same Anthropic message format works for any Claude family model.

## Failure modes & mitigations

| Failure | Mitigation |
|---------|-----------|
| Model returns malformed JSON | `parse_response` falls back to bracket-finding; if that fails, the Lambda raises and an alarm fires |
| Bedrock service unavailable | Lambda errors → CloudWatch alarm → SNS alert |
| Recommendations cite a service not in the data | System prompt explicitly forbids this; rare in practice with temperature 0.2 |
| Prompt injection via cost data | Cost data comes from AWS APIs, not user input — low risk |

## Prompt iteration tips

If you want to tune the recommendations:

1. Edit `SYSTEM_PROMPT` in `lambda/recommendations/handler.py`.
2. Re-deploy with `./scripts/deploy.sh`.
3. Manually trigger a run: `aws lambda invoke --function-name aws-cost-opt-dev-recommendations --payload '{}' /tmp/out.json`.
4. Inspect the result in DynamoDB or via the dashboard.

Things you might want to tweak:
- Add company-specific context ("we run primarily in us-east-1, all dev workloads use Spot")
- Restrict to specific categories ("only suggest changes that don't require code changes")
- Change the priority schema ("use P0/P1/P2 instead of HIGH/MEDIUM/LOW")
