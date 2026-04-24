"""
AWS Cost Optimizer Dashboard — Streamlit interactive demo.

Run locally:
    pip install -r requirements.txt
    streamlit run app.py

Or deploy free at https://share.streamlit.io
"""

import os
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from data_generator import (
    generate_cost_data,
    aggregate_by_service,
    aggregate_by_day,
    detect_anomalies,
    cost_summary,
)
from llm_advisor import get_recommendations


# ------------------------------------------------------------------ Setup

st.set_page_config(
    page_title="AWS Cost Optimizer Dashboard",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for a more polished look
st.markdown("""
<style>
    .main { padding-top: 1rem; }
    .stMetric {
        background: white;
        padding: 1rem;
        border-radius: 8px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.06);
        border-left: 4px solid #FF9900;
    }
    h1 { color: #232F3E; }
    .ai-banner {
        background: linear-gradient(135deg, #6366f1, #8b5cf6);
        color: white;
        padding: 1rem 1.5rem;
        border-radius: 8px;
        margin-bottom: 1rem;
    }
    .rec-card {
        background: white;
        border: 1px solid #e5e7eb;
        border-radius: 8px;
        padding: 1.25rem;
        margin-bottom: 0.75rem;
    }
    .priority-high { color: #dc2626; font-weight: 600; }
    .priority-medium { color: #b45309; font-weight: 600; }
    .priority-low { color: #0369a1; font-weight: 600; }
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ Cached data

@st.cache_data(ttl=3600)
def load_cost_data(seed: int = 42):
    return generate_cost_data(days=90, seed=seed)


# ------------------------------------------------------------------ Sidebar

with st.sidebar:
    st.markdown("## ⚙️ Controls")

    period = st.selectbox(
        "Lookback period",
        options=[7, 14, 30, 60, 90],
        index=2,
        format_func=lambda x: f"Last {x} days",
    )

    monthly_budget = st.number_input(
        "Monthly budget (USD)",
        min_value=100,
        max_value=100_000,
        value=10_000,
        step=500,
    )

    anomaly_threshold = st.slider(
        "Anomaly z-score threshold",
        min_value=1.0,
        max_value=4.0,
        value=2.0,
        step=0.1,
        help="Lower = more sensitive (more anomalies flagged)",
    )

    seed = st.number_input(
        "Random seed (for demo data)",
        min_value=1,
        max_value=999,
        value=42,
        help="Change to generate a different cost pattern",
    )

    st.divider()
    st.markdown("### 🔑 GenAI Settings")
    api_key_input = st.text_input(
        "Anthropic API Key (optional)",
        value="",
        type="password",
        help="Paste your Anthropic API key to get LIVE Claude-powered recommendations. Otherwise, curated demo recommendations are shown.",
    )
    api_key = api_key_input or os.environ.get("ANTHROPIC_API_KEY") or st.secrets.get("ANTHROPIC_API_KEY", "") if hasattr(st, "secrets") else api_key_input

    st.divider()
    st.markdown(
        "### 📦 About\n"
        "This is the **interactive demo** of an AWS Cost Optimizer "
        "Dashboard. The production version uses Lambda + API Gateway + "
        "DynamoDB + Bedrock — see the [GitHub repo]"
        "(https://github.com/sudsho/aws-cost-optimizer-dashboard).\n\n"
        "**Data shown is synthetic** but realistic in shape and distribution."
    )


# ------------------------------------------------------------------ Header

col_title, col_status = st.columns([3, 1])
with col_title:
    st.title("💰 AWS Cost Optimizer Dashboard")
    st.caption(
        "Real-time spend analysis · Anomaly detection · GenAI-powered recommendations"
    )
with col_status:
    st.markdown(" ")
    st.markdown(
        f"<div style='text-align:right;color:#6b7280;font-size:13px;'>"
        f"Last updated: {date.today().isoformat()}</div>",
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------------ Load data

rows = load_cost_data(seed=seed)
by_service = aggregate_by_service(rows, days=period)
timeseries = aggregate_by_day(rows, days=period)
anomalies = detect_anomalies(
    [r for r in rows if r["date"] >= (date.today() - timedelta(days=period)).isoformat()],
    threshold=anomaly_threshold,
)

total_spend = sum(s["total_usd"] for s in by_service)
daily_avg = total_spend / max(period, 1)
projected_month = daily_avg * 30


# ------------------------------------------------------------------ KPI row

k1, k2, k3, k4 = st.columns(4)

with k1:
    st.metric(
        "Total Spend",
        f"${total_spend:,.2f}",
        f"Last {period} days",
    )

with k2:
    st.metric(
        "Daily Average",
        f"${daily_avg:,.2f}",
        f"${daily_avg * 7:,.0f}/week",
    )

with k3:
    delta = projected_month - monthly_budget
    delta_pct = (delta / monthly_budget) * 100
    st.metric(
        "Projected Month",
        f"${projected_month:,.0f}",
        f"{delta_pct:+.1f}% vs budget",
        delta_color="inverse",
    )

with k4:
    st.metric(
        "Anomalies Detected",
        len(anomalies),
        f"z-score ≥ {anomaly_threshold}",
        delta_color="inverse",
    )


# ------------------------------------------------------------------ Tabs

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Overview",
    "🚨 Anomalies",
    "🤖 AI Recommendations",
    "💡 What-If Calculator",
])


# ============================================ TAB 1: Overview

with tab1:
    c1, c2 = st.columns([1.6, 1])

    with c1:
        st.markdown("#### Daily Spend Trend")
        df_ts = pd.DataFrame(timeseries)
        df_ts["date"] = pd.to_datetime(df_ts["date"])

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df_ts["date"], y=df_ts["cost_usd"],
            mode="lines", name="Daily Cost",
            line=dict(color="#2563eb", width=2),
            fill="tozeroy", fillcolor="rgba(37,99,235,0.1)",
        ))
        fig.add_hline(
            y=monthly_budget / 30,
            line_dash="dash", line_color="#dc2626",
            annotation_text=f"Daily budget threshold (${monthly_budget/30:.0f})",
            annotation_position="top right",
        )
        fig.update_layout(
            height=350, margin=dict(l=0, r=0, t=10, b=0),
            xaxis_title=None, yaxis_title="USD",
            hovermode="x unified", showlegend=False,
            plot_bgcolor="white",
        )
        st.plotly_chart(fig, use_container_width=True)

    with c2:
        st.markdown("#### Spend by Service")
        df_svc = pd.DataFrame(by_service[:8])
        # add an 'Other' bucket
        if len(by_service) > 8:
            other = sum(s["total_usd"] for s in by_service[8:])
            df_svc = pd.concat([
                df_svc,
                pd.DataFrame([{"service": "Other", "total_usd": other, "pct_of_total": 0}]),
            ], ignore_index=True)

        df_svc["short_name"] = df_svc["service"].str.replace("Amazon ", "", regex=False).str.replace("AWS ", "", regex=False)

        fig2 = px.pie(
            df_svc, values="total_usd", names="short_name",
            hole=0.5,
            color_discrete_sequence=px.colors.sequential.Blues_r,
        )
        fig2.update_traces(textposition="outside", textinfo="percent+label")
        fig2.update_layout(
            height=350, margin=dict(l=0, r=0, t=10, b=0),
            showlegend=False,
        )
        st.plotly_chart(fig2, use_container_width=True)

    st.markdown("#### Top Services by Spend")
    df_top = pd.DataFrame(by_service[:10])
    df_top.index = df_top.index + 1
    df_top.index.name = "Rank"
    df_top["total_usd"] = df_top["total_usd"].apply(lambda x: f"${x:,.2f}")
    df_top["pct_of_total"] = df_top["pct_of_total"].apply(lambda x: f"{x}%")
    df_top.columns = ["Service", "Total Spend", "% of Total"]
    st.dataframe(df_top, use_container_width=True)


# ============================================ TAB 2: Anomalies

with tab2:
    if not anomalies:
        st.success(f"✅ No anomalies detected at z-score ≥ {anomaly_threshold}. "
                   f"Try lowering the threshold in the sidebar to see less-extreme deviations.")
    else:
        st.markdown(f"### 🚨 {len(anomalies)} anomaly/anomalies detected")
        st.caption(f"Daily spend deviating more than {anomaly_threshold} standard deviations from the rolling mean")

        for a in anomalies[:10]:
            arrow = "↗️" if a["direction"] == "spike" else "↘️"
            color = "#dc2626" if a["direction"] == "spike" else "#0369a1"
            change_pct = ((a["latest_cost"] - a["mean_cost"]) / a["mean_cost"]) * 100

            with st.container():
                c1, c2, c3, c4 = st.columns([3, 1.2, 1.2, 1.5])
                c1.markdown(f"**{arrow} {a['service']}**")
                c1.caption(f"on {a['date']}")
                c2.metric("Daily cost", f"${a['latest_cost']:.2f}")
                c3.metric("Typical", f"${a['mean_cost']:.2f}")
                c4.metric("Deviation", f"{change_pct:+.0f}%", f"z={a['zscore']}")
                st.divider()


# ============================================ TAB 3: AI Recommendations

with tab3:
    st.markdown(
        '<div class="ai-banner">'
        '<strong>🤖 GenAI-Powered Recommendations</strong><br>'
        'Powered by Claude (Anthropic). The production version uses '
        'Amazon Bedrock; this demo uses the Anthropic API directly.'
        '</div>',
        unsafe_allow_html=True,
    )

    if "recs" not in st.session_state:
        st.session_state.recs = None

    col_btn1, col_btn2, _ = st.columns([1, 1, 3])
    if col_btn1.button("🔄 Generate Recommendations", type="primary"):
        with st.spinner("Analyzing cost data..."):
            summary = cost_summary(rows, days=period)
            st.session_state.recs = get_recommendations(summary, api_key=api_key)

    if col_btn2.button("📋 Show Demo Recommendations"):
        from llm_advisor import MOCK_RECOMMENDATIONS
        st.session_state.recs = {**MOCK_RECOMMENDATIONS, "_source": "demo"}

    recs = st.session_state.recs

    if recs:
        source = recs.get("_source", "unknown")
        if "live" in source:
            st.success(f"✨ Live recommendations from Claude")
        elif "fallback" in source:
            st.warning(f"⚠️ {source} — showing demo recommendations")
        else:
            st.info("📋 Demo recommendations (paste your Anthropic API key in the sidebar for live ones)")

        # Summary
        st.markdown("### Summary")
        st.markdown(f"> {recs.get('summary', '')}")

        # Stats
        rec_list = recs.get("recommendations", [])
        if rec_list:
            total_savings = sum(r.get("estimated_monthly_savings_usd", 0) for r in rec_list)
            high_priority = sum(1 for r in rec_list if r.get("priority") == "HIGH")

            s1, s2, s3 = st.columns(3)
            s1.metric("Total recommendations", len(rec_list))
            s2.metric("Estimated monthly savings", f"${total_savings:,.0f}")
            s3.metric("High-priority items", high_priority)

            st.divider()

            # Sort by priority then savings
            priority_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
            rec_list_sorted = sorted(
                rec_list,
                key=lambda x: (
                    priority_order.get(x.get("priority", "LOW"), 3),
                    -x.get("estimated_monthly_savings_usd", 0),
                ),
            )

            for rec in rec_list_sorted:
                priority = rec.get("priority", "MEDIUM")
                p_color = {
                    "HIGH": "🔴",
                    "MEDIUM": "🟡",
                    "LOW": "🔵",
                }.get(priority, "⚪")
                effort = rec.get("effort", "MEDIUM")
                savings = rec.get("estimated_monthly_savings_usd", 0)

                with st.expander(
                    f"{p_color} **{rec.get('title', 'Recommendation')}**  ·  "
                    f"~${savings:,.0f}/mo  ·  {effort.title()} effort",
                    expanded=(priority == "HIGH"),
                ):
                    cs1, cs2 = st.columns([3, 1])
                    cs1.markdown(f"**Service**: {rec.get('service', 'AWS')}")
                    cs1.markdown(f"**Priority**: <span class='priority-{priority.lower()}'>{priority}</span>",
                                 unsafe_allow_html=True)
                    cs2.markdown(f"**Monthly savings**: ~${savings:,.0f}")
                    cs2.markdown(f"**Effort**: {effort}")

                    st.markdown("**Why this matters:**")
                    st.markdown(rec.get("rationale", ""))

                    actions = rec.get("actions", [])
                    if actions:
                        st.markdown("**Implementation steps:**")
                        for i, action in enumerate(actions, 1):
                            st.markdown(f"{i}. {action}")
    else:
        st.info("👆 Click **Generate Recommendations** to get AI-powered cost optimization suggestions based on your current cost data.")


# ============================================ TAB 4: What-If Calculator

with tab4:
    st.markdown("### 💡 What-If Savings Calculator")
    st.caption("Estimate annual savings from common optimization strategies")

    cwf1, cwf2 = st.columns(2)

    with cwf1:
        st.markdown("#### Compute Optimization")
        ec2_rightsizing = st.slider("EC2 rightsizing savings", 0, 40, 25,
                                    help="Typical: 20-30% via Compute Optimizer") / 100
        savings_plan = st.slider("Savings Plan coverage", 0, 80, 50,
                                 help="% of EC2 spend on Savings Plans") / 100
        sp_discount = 0.27  # typical 1yr no-upfront

    with cwf2:
        st.markdown("#### Storage & Transfer")
        s3_lifecycle = st.slider("S3 lifecycle policy savings", 0, 60, 35,
                                 help="% reduction on infrequent-access data") / 100
        ebs_cleanup = st.slider("EBS cleanup", 0, 40, 15,
                                help="% reduction from removing orphaned volumes") / 100

    # Calculate
    ec2_spend = next((s["total_usd"] for s in by_service if "Compute" in s["service"]), 0)
    s3_spend = next((s["total_usd"] for s in by_service if "Simple Storage" in s["service"]), 0)
    ebs_spend = next((s["total_usd"] for s in by_service if "Block Store" in s["service"]), 0)

    # period -> annualize
    annual_factor = 365 / period

    ec2_savings = ec2_spend * annual_factor * (ec2_rightsizing + savings_plan * sp_discount)
    s3_savings = s3_spend * annual_factor * s3_lifecycle
    ebs_savings = ebs_spend * annual_factor * ebs_cleanup

    total_annual_savings = ec2_savings + s3_savings + ebs_savings
    current_annual = total_spend * annual_factor

    st.divider()

    rc1, rc2, rc3 = st.columns(3)
    rc1.metric("Current annual run rate", f"${current_annual:,.0f}")
    rc2.metric("Estimated annual savings", f"${total_annual_savings:,.0f}",
               f"{(total_annual_savings/current_annual*100):.1f}% reduction")
    rc3.metric("Optimized run rate", f"${current_annual - total_annual_savings:,.0f}")

    # Breakdown
    st.markdown("#### Savings Breakdown")
    breakdown_df = pd.DataFrame([
        {"Category": "EC2 Rightsizing + Savings Plans", "Annual Savings": ec2_savings},
        {"Category": "S3 Lifecycle Policies", "Annual Savings": s3_savings},
        {"Category": "EBS Cleanup", "Annual Savings": ebs_savings},
    ])
    fig_bar = px.bar(
        breakdown_df, y="Category", x="Annual Savings",
        orientation="h", color="Category",
        color_discrete_sequence=["#2563eb", "#16a34a", "#f59e0b"],
    )
    fig_bar.update_layout(height=250, showlegend=False, margin=dict(l=0, r=0, t=10, b=0))
    fig_bar.update_xaxes(tickprefix="$", tickformat=",.0f")
    st.plotly_chart(fig_bar, use_container_width=True)


# ------------------------------------------------------------------ Footer

st.divider()
st.markdown(
    "<div style='text-align:center;color:#6b7280;font-size:13px;padding:1rem 0;'>"
    "Built with Terraform · Lambda · API Gateway · DynamoDB · Bedrock · "
    "<a href='https://github.com/sudsho/aws-cost-optimizer-dashboard'>GitHub</a>"
    "</div>",
    unsafe_allow_html=True,
)
