# Streamlit Demo App

Interactive demo of the AWS Cost Optimizer Dashboard. Same features as the production version (KPIs, charts, anomaly detection, GenAI recommendations) but runs against synthetic cost data — no AWS deployment required.

## Run locally

```bash
cd streamlit_app
pip install -r requirements.txt
streamlit run app.py
```

The app opens at http://localhost:8501.

## Deploy to Streamlit Community Cloud (free)

1. Push this repo to GitHub (already done if you're reading this on GitHub).
2. Go to https://share.streamlit.io and sign in with GitHub.
3. Click "New app".
4. Choose this repository, the `main` branch, and set:
   - **Main file path**: `streamlit_app/app.py`
5. Click "Deploy".

The app will be live at `https://<your-name>-aws-cost-optimizer-dashboard.streamlit.app` within ~2 minutes.

### Optional: enable live AI recommendations

By default, the demo shows curated example recommendations. To get real Claude-generated recommendations:

1. Get an API key from https://console.anthropic.com
2. In the deployed app's settings (Manage app → Settings → Secrets), add:

   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   ```

3. Restart the app — recommendations are now generated live by Claude 3.5 Sonnet.

Alternatively, users can paste their own API key in the sidebar at runtime (it's never stored).

## Files

- `app.py` — Streamlit UI with 4 tabs (Overview, Anomalies, AI Recs, What-If)
- `data_generator.py` — Synthetic cost data generator (mirrors the production schema)
- `llm_advisor.py` — Claude integration with mock fallback
- `requirements.txt` — Python dependencies
