# API Reference

Base URL: `${API_URL}` (printed by `terraform output api_gateway_url`)

All responses are JSON. CORS is enabled for `*`. No authentication is required by default — for production, attach an API Gateway authorizer.

## Endpoints

### `GET /health`

Liveness check.

**Response 200**
```json
{
  "status": "healthy",
  "timestamp": "2026-04-23T18:42:11.123Z"
}
```

---

### `GET /costs/summary?days=30`

Aggregate cost summary over the period.

**Query params**
- `days` (int, default 30) — lookback window

**Response 200**
```json
{
  "period_days": 30,
  "total_usd": 6842.51,
  "daily_avg_usd": 228.08,
  "service_count": 14,
  "data_points": 1832
}
```

---

### `GET /costs/by-service?days=30`

Per-service breakdown.

**Response 200**
```json
{
  "period_days": 30,
  "services": [
    {
      "service": "Amazon Elastic Compute Cloud - Compute",
      "total_usd": 2341.55,
      "pct_of_total": 34.2
    },
    ...
  ]
}
```

---

### `GET /costs/timeseries?days=30`

Daily cost totals — used by the line chart.

**Response 200**
```json
{
  "period_days": 30,
  "series": [
    { "date": "2026-03-25", "cost_usd": 218.42 },
    { "date": "2026-03-26", "cost_usd": 234.15 },
    ...
  ]
}
```

---

### `GET /costs/top?days=7&limit=10`

Top services by spend.

**Query params**
- `days` (int, default 7)
- `limit` (int, default 10)

**Response 200**
```json
{
  "period_days": 7,
  "limit": 10,
  "top": [
    { "service": "Amazon Elastic Compute Cloud - Compute", "total_usd": 567.20 },
    ...
  ]
}
```

---

### `GET /recommendations/latest`

Most recent set of GenAI recommendations.

**Response 200**
```json
{
  "rec_id": "REC#20260423T080000#a1b2c3d4",
  "generated_at": "2026-04-23T08:00:00.000Z",
  "summary": "Spend is dominated by EC2 in us-east-1...",
  "recommendations": [
    {
      "title": "Rightsize 12 over-provisioned EC2 instances",
      "service": "Amazon Elastic Compute Cloud - Compute",
      "priority": "HIGH",
      "estimated_monthly_savings_usd": 480.00,
      "effort": "MEDIUM",
      "rationale": "EC2 spend is the top line item at 34% of total...",
      "actions": [
        "Run AWS Compute Optimizer to identify candidates",
        "Test rightsizing recommendations in non-prod for 1 week",
        "Apply rightsizing during a maintenance window"
      ]
    }
  ],
  "cost_context": {
    "total_spend_usd": 6842.51,
    "period_days": 30,
    "service_count": 14
  }
}
```

---

### `POST /recommendations/refresh`

Async-invoke the recommendations Lambda. Returns immediately.

**Response 200**
```json
{
  "status": "triggered",
  "message": "Recommendation refresh started. Check back in ~30 seconds."
}
```

The dashboard polls `/recommendations/latest` after 30 seconds to display the new set.

## Error responses

```json
{ "error": "Unknown route: GET /foo" }
```

Status codes:
- `200` — success
- `400` — bad request (e.g., invalid query param)
- `404` — unknown route
- `500` — internal error (check CloudWatch logs)

## Rate limits

Default API Gateway throttling: **50 burst / 25 requests per second** per stage. Adjust in `terraform/api_gateway.tf` if needed.
