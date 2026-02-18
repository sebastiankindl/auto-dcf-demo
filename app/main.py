"""
AutoDCF — Streamlit Application.

Professional DCF valuation dashboard with:
  - Ticker input + assumptions sidebar
  - Historical financials
  - Forecast table
  - DCF breakdown & equity bridge
  - Sensitivity heatmap
  - Data provenance panel
  - Excel export
"""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
import os
import sys

# Ensure autodcf package is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from autodcf.pipeline import run_valuation, export_to_excel, ValuationResult
from autodcf.core.forecast import ForecastAssumptions


# ── Page Config ──────────────────────────────────────────────
st.set_page_config(
    page_title="AutoDCF — Enterprise Valuation",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ───────────────────────────────────────────────
st.markdown("""
<style>
    .main .block-container {
        padding-top: 1.5rem;
        max-width: 1200px;
    }
    .metric-card {
        background: linear-gradient(135deg, #1e3a5f 0%, #0d2137 100%);
        border-radius: 12px;
        padding: 20px;
        color: white;
        text-align: center;
        margin-bottom: 10px;
    }
    .metric-card h3 {
        margin: 0;
        font-size: 0.85rem;
        opacity: 0.8;
        font-weight: 400;
    }
    .metric-card h1 {
        margin: 5px 0 0 0;
        font-size: 1.8rem;
        font-weight: 700;
    }
    .upside-positive { color: #00d4aa; }
    .upside-negative { color: #ff6b6b; }
    div[data-testid="stMetric"] {
        background-color: #0e1117;
        border: 1px solid #262730;
        border-radius: 8px;
        padding: 15px;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 6px 6px 0 0;
        padding: 8px 20px;
    }
</style>
""", unsafe_allow_html=True)

# ── Header ───────────────────────────────────────────────────
st.markdown("# AutoDCF")
st.markdown("##### Enterprise Valuation via Unlevered DCF")

# ── Sidebar ──────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## Inputs")
    
    ticker = st.text_input("Ticker Symbol", value="AAPL", max_chars=10).upper().strip()
    current_price = st.number_input("Current Stock Price ($)", min_value=0.01, value=230.0, step=1.0)
    
    st.markdown("---")
    st.markdown("### WACC & Terminal Value")
    
    wacc = st.slider("WACC (%)", min_value=4.0, max_value=20.0, value=10.0, step=0.25) / 100.0
    
    terminal_method = st.selectbox("Terminal Value Method", ["Perpetuity Growth", "Exit Multiple"])
    terminal_method_key = "perpetuity_growth" if terminal_method == "Perpetuity Growth" else "exit_multiple"
    
    if terminal_method_key == "perpetuity_growth":
        terminal_growth = st.slider("Terminal Growth Rate (%)", min_value=0.0, max_value=5.0, value=2.5, step=0.25) / 100.0
        exit_multiple = 12.0
    else:
        terminal_growth = 0.025
        exit_multiple = st.number_input("Exit EV/EBITDA Multiple", min_value=1.0, max_value=50.0, value=12.0, step=0.5)
    
    st.markdown("---")
    st.markdown("### Assumption Overrides")
    
    use_custom = st.checkbox("Override Forecast Assumptions", value=False)
    
    custom_assumptions = ForecastAssumptions()
    if use_custom:
        rev_growth = st.slider("Revenue Growth (%)", -10.0, 30.0, 10.0, 0.5) / 100.0
        ebit_margin = st.slider("EBIT Margin (%)", 0.0, 60.0, 28.0, 0.5) / 100.0
        tax_rate = st.slider("Tax Rate (%)", 0.0, 45.0, 15.0, 0.5) / 100.0
        custom_assumptions.revenue_growth_rate = rev_growth
        custom_assumptions.ebit_margin = ebit_margin
        custom_assumptions.tax_rate = tax_rate
    
    st.markdown("---")
    run_btn = st.button("Run Valuation", type="primary", use_container_width=True)


# ── Main Content ─────────────────────────────────────────────
if run_btn or "result" in st.session_state:
    if run_btn:
        with st.spinner(f"Fetching SEC data and running DCF for {ticker}..."):
            try:
                result = run_valuation(
                    ticker=ticker,
                    wacc=wacc,
                    terminal_growth_rate=terminal_growth,
                    terminal_method=terminal_method_key,
                    exit_multiple=exit_multiple,
                    current_price=current_price,
                    assumptions=custom_assumptions if use_custom else None,
                )
                st.session_state["result"] = result
            except Exception as e:
                st.error(f"Valuation failed: {e}")
                st.stop()
    
    result: ValuationResult = st.session_state["result"]
    dcf = result.dcf

    # ── Validation Warnings ──────────────────────────────────
    all_issues = result.input_validation.issues + result.forecast_validation.issues
    if all_issues:
        for issue in all_issues:
            if issue.level == "error":
                st.error(f"**{issue.field}**: {issue.message}")
            elif issue.level == "warning":
                st.warning(f"**{issue.field}**: {issue.message}")

    # ── Top Metrics ──────────────────────────────────────────
    st.markdown(f"### {result.company_name} ({result.ticker})")
    
    cols = st.columns(5)
    with cols[0]:
        st.metric("Enterprise Value", f"${dcf.enterprise_value/1e9:.1f}B")
    with cols[1]:
        st.metric("Equity Value", f"${dcf.equity_value/1e9:.1f}B")
    with cols[2]:
        st.metric("Fair Value/Share", f"${dcf.fair_value_per_share:.2f}")
    with cols[3]:
        st.metric("Current Price", f"${current_price:.2f}")
    with cols[4]:
        upside = dcf.upside_pct or 0
        st.metric("Upside/Downside", f"{upside:+.1f}%",
                  delta=f"{upside:+.1f}%",
                  delta_color="normal" if upside >= 0 else "inverse")

    # ── Tabs ─────────────────────────────────────────────────
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "Historical", "Forecast", "DCF Breakdown", 
        "Sensitivity", "Data Sources", "Export"
    ])

    # ── Tab 1: Historical ────────────────────────────────────
    with tab1:
        st.subheader("Historical Financial Statements ($M)")
        
        hist_data = []
        for stmt in result.historical:
            row = {
                "Fiscal Year": f"FY{stmt.fiscal_year}",
                "Revenue": stmt.revenue.value / 1e6,
                "EBIT": stmt.operating_income.value / 1e6,
                "Net Income": stmt.net_income.value / 1e6,
            }
            if stmt.depreciation_amortization:
                row["D&A"] = stmt.depreciation_amortization.value / 1e6
            if stmt.capex:
                row["CapEx"] = abs(stmt.capex.value) / 1e6
            if stmt.ebitda:
                row["EBITDA"] = stmt.ebitda / 1e6
            row["EBIT Margin"] = f"{stmt.operating_income.value / stmt.revenue.value * 100:.1f}%"
            hist_data.append(row)
        
        hist_df = pd.DataFrame(hist_data).set_index("Fiscal Year")
        
        # Format numbers
        num_cols = [c for c in hist_df.columns if c != "EBIT Margin"]
        for c in num_cols:
            hist_df[c] = hist_df[c].apply(lambda x: f"{x:,.0f}" if pd.notna(x) else "-")
        
        st.dataframe(hist_df, use_container_width=True)
        
        # Revenue chart
        rev_chart_data = pd.DataFrame({
            "Year": [f"FY{s.fiscal_year}" for s in result.historical],
            "Revenue ($B)": [s.revenue.value / 1e9 for s in result.historical],
        })
        fig = px.bar(rev_chart_data, x="Year", y="Revenue ($B)",
                     title="Revenue Trend",
                     color_discrete_sequence=["#1e3a5f"])
        fig.update_layout(template="plotly_dark", height=350)
        st.plotly_chart(fig, use_container_width=True)

        st.markdown("#### Historical Metrics Used for Forecast")
        metrics_df = pd.DataFrame({
            "Metric": list(result.historical_metrics.keys()),
            "Value": [f"{v:.4f}" for v in result.historical_metrics.values()],
        })
        st.dataframe(metrics_df, use_container_width=True, hide_index=True)

    # ── Tab 2: Forecast ──────────────────────────────────────
    with tab2:
        st.subheader("5-Year Forecast ($M)")
        
        fc_data = []
        for fy in result.forecast:
            fc_data.append({
                "Year": f"FY{fy.year}E",
                "Revenue": f"{fy.revenue/1e6:,.0f}",
                "Growth": f"{fy.revenue_growth*100:.1f}%",
                "EBIT": f"{fy.ebit/1e6:,.0f}",
                "EBIT Margin": f"{fy.ebit_margin*100:.1f}%",
                "NOPAT": f"{fy.nopat/1e6:,.0f}",
                "(+) D&A": f"{fy.da/1e6:,.0f}",
                "(-) CapEx": f"{fy.capex/1e6:,.0f}",
                "(-) dNWC": f"{fy.delta_nwc/1e6:,.0f}",
                "UFCF": f"{fy.ufcf/1e6:,.0f}",
            })
        
        fc_df = pd.DataFrame(fc_data).set_index("Year")
        st.dataframe(fc_df, use_container_width=True)
        
        # UFCF chart
        ufcf_chart = pd.DataFrame({
            "Year": [f"FY{fy.year}E" for fy in result.forecast],
            "UFCF ($B)": [fy.ufcf / 1e9 for fy in result.forecast],
        })
        fig = px.bar(ufcf_chart, x="Year", y="UFCF ($B)",
                     title="Projected Unlevered Free Cash Flow",
                     color_discrete_sequence=["#00d4aa"])
        fig.update_layout(template="plotly_dark", height=350)
        st.plotly_chart(fig, use_container_width=True)

    # ── Tab 3: DCF Breakdown ─────────────────────────────────
    with tab3:
        st.subheader("DCF Valuation Breakdown")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("#### Discounted Cash Flows ($M)")
            dcf_rows = []
            for i, fy in enumerate(result.forecast):
                dcf_rows.append({
                    "Year": f"FY{fy.year}E",
                    "UFCF": f"{fy.ufcf/1e6:,.0f}",
                    "Discount Factor": f"{dcf.discount_factors[i]:.4f}" if dcf.discount_factors else "-",
                    "PV of UFCF": f"{dcf.pv_each_fcf[i]/1e6:,.0f}" if dcf.pv_each_fcf else "-",
                })
            st.dataframe(pd.DataFrame(dcf_rows).set_index("Year"), use_container_width=True)
        
        with col2:
            st.markdown("#### Enterprise Value Bridge")
            bridge = [
                ("PV of Cash Flows", dcf.pv_fcfs),
                ("PV of Terminal Value", dcf.pv_terminal_value),
                ("Enterprise Value", dcf.enterprise_value),
            ]
            for label, val in bridge:
                st.markdown(f"**{label}:** ${val/1e9:.1f}B")
            
            st.markdown("---")
            st.markdown("#### Equity Bridge")
            eq_bridge = [
                ("Enterprise Value", dcf.enterprise_value),
                ("(-) Total Debt", -dcf.total_debt),
                ("(+) Cash", dcf.cash_and_equivalents),
                ("Equity Value", dcf.equity_value),
            ]
            for label, val in eq_bridge:
                st.markdown(f"**{label}:** ${val/1e9:.1f}B")
            
            st.markdown(f"**Diluted Shares:** {dcf.diluted_shares/1e9:.2f}B")
            st.markdown(f"### Fair Value per Share: ${dcf.fair_value_per_share:.2f}")

        # EV composition pie
        fig = go.Figure(data=[go.Pie(
            labels=["PV of FCFs", "PV of Terminal Value"],
            values=[dcf.pv_fcfs, dcf.pv_terminal_value],
            hole=0.45,
            marker_colors=["#1e3a5f", "#00d4aa"],
        )])
        fig.update_layout(
            title="EV Composition",
            template="plotly_dark",
            height=350,
        )
        st.plotly_chart(fig, use_container_width=True)

    # ── Tab 4: Sensitivity ───────────────────────────────────
    with tab4:
        st.subheader("Sensitivity Analysis — Fair Value per Share ($)")
        
        if result.sensitivity_table and result.wacc_range and result.growth_range:
            sens_df = pd.DataFrame(
                result.sensitivity_table,
                index=[f"{w:.1%}" for w in result.wacc_range],
                columns=[f"{g:.2%}" for g in result.growth_range],
            )
            sens_df.index.name = "WACC"
            
            # Heatmap
            fig = go.Figure(data=go.Heatmap(
                z=result.sensitivity_table,
                x=[f"{g:.2%}" for g in result.growth_range],
                y=[f"{w:.1%}" for w in result.wacc_range],
                colorscale="RdYlGn",
                text=[[f"${v:.0f}" if not np.isnan(v) else "N/A" for v in row] for row in result.sensitivity_table],
                texttemplate="%{text}",
                textfont={"size": 11},
                hovertemplate="WACC: %{y}<br>Growth: %{x}<br>Fair Value: %{text}<extra></extra>",
            ))
            fig.update_layout(
                title="Fair Value per Share — WACC vs Terminal Growth",
                xaxis_title="Terminal Growth Rate",
                yaxis_title="WACC",
                template="plotly_dark",
                height=450,
                yaxis=dict(autorange="reversed"),
            )
            st.plotly_chart(fig, use_container_width=True)
            
            st.markdown("#### Raw Table")
            st.dataframe(sens_df, use_container_width=True)
        else:
            st.info("Sensitivity table not generated.")

    # ── Tab 5: Data Sources ──────────────────────────────────
    with tab5:
        st.subheader("Data Provenance — Audit Trail")
        st.markdown(f"**Entity:** {result.company_name}")
        st.markdown(f"**CIK:** {result.cik}")
        st.markdown(f"**Data Source:** SEC EDGAR (data.sec.gov)")
        
        prov_data = []
        for stmt in result.historical:
            base = {
                "Fiscal Year": stmt.fiscal_year,
                "Period End": str(stmt.period_curr),
            }
            for field_name in ["revenue", "operating_income", "net_income", 
                               "depreciation_amortization", "capex",
                               "cash_and_equivalents", "total_debt"]:
                fact = getattr(stmt, field_name, None)
                if fact and hasattr(fact, "concept"):
                    prov_data.append({
                        **base,
                        "Line Item": field_name.replace("_", " ").title(),
                        "XBRL Concept": fact.concept,
                        "Value": f"${fact.value:,.0f}",
                        "Unit": fact.unit,
                        "Filing Accession": fact.source,
                        "Date Filed": str(fact.date_filed) if fact.date_filed else "-",
                    })
        
        if prov_data:
            st.dataframe(pd.DataFrame(prov_data), use_container_width=True, hide_index=True)
        else:
            st.info("No provenance data available.")

    # ── Tab 6: Export ────────────────────────────────────────
    with tab6:
        st.subheader("Export Valuation Model")
        
        export_path = os.path.join(os.path.dirname(__file__), "..", "reports", f"{result.ticker}_valuation.xlsx")
        
        if st.button("Generate Excel Workbook", type="primary"):
            with st.spinner("Generating Excel..."):
                export_to_excel(result, export_path)
            st.success(f"Excel saved to: `{os.path.abspath(export_path)}`")
            
            # Offer download
            with open(export_path, "rb") as f:
                st.download_button(
                    label="Download Excel",
                    data=f,
                    file_name=f"{result.ticker}_valuation.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

else:
    st.info("Enter a ticker symbol and click **Run Valuation** to begin.")
    
    st.markdown("""
    ### How it Works
    
    1. **Data Retrieval** — Fetches financial statements from SEC EDGAR (10-K filings)
    2. **Normalization** — Maps XBRL tags to standard line items with audit trail
    3. **Forecasting** — Projects 5 years of UFCF using historical heuristics
    4. **DCF Valuation** — Discounts cash flows using WACC + Terminal Value
    5. **Equity Bridge** — Derives Fair Value per Share
    
    ---
    
    **Formula:**
    
    `UFCF = EBIT × (1 - Tax Rate) + D&A - CapEx - ΔNWC`
    
    `EV = Σ PV(UFCF) + PV(Terminal Value)`
    
    `Equity Value = EV - Net Debt`
    
    `Fair Value / Share = Equity Value / Diluted Shares`
    """)
