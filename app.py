import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

from data import fetch_data, TICKERS
from analysis import compute_analytics, rand_selloff
from backtest import backtest_sma, trade_log, worst_days

st.set_page_config(page_title="JSE + Rand Dashboard", layout="wide", initial_sidebar_state="expanded")


Forest = "#1B4332"
Green = "#2D6A4F"
MID_Green = "#52B788"
Lime = "#84CC16"
Lime_SOFT = "#B5E48C"
Grey = "#6B7280"
Grey_SOFT = "#9CA3AF"
INK = "#1F2937"
hairline = "#E3E8E3"
GRID = "#EAEFEA"

COLORWAY = [Forest, Lime, MID_Green, Grey, Green, Grey_SOFT, Lime_SOFT, "#374151"]

ASSET_LABELS = {
    "USDZAR": "USD/ZAR",
    "StandardBank": "Standard Bank",
    "Satrix40": "Satrix 40",
}
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] { font-family: 'Inter', 'Source Sans Pro', sans-serif; }
    body { margin: 0; padding: 0; }

    [data-testid="stAppViewContainer"] { background: #F6F8F6; padding-top: 0 !important; }
    [data-testid="stHeader"]           { background: transparent; }

    [data-testid="stMainBlockContainer"],
    .block-container {
        padding-top: 1.2rem !important;
    }

    [data-testid="stSidebar"] {
        background: #EDF2ED;
        border-right: 1px solid #DFE6DF;
    }

    h1, h2, h3 { color: #1B4332 !important; letter-spacing: -0.01em; }

    .hero { padding: 0 0 0.2rem 0; }
    .hero .eyebrow {
        color: #4D7C0F;
        font-size: 0.72rem; font-weight: 700;
        letter-spacing: 0.16em; text-transform: uppercase;
        margin-bottom: 0.4rem;
    }
    .hero h1 { font-size: 2.05rem; font-weight: 800; margin: 0; color: #1B4332; }
    .hero h1 .accent { color: #65A30D; }
    .hero p  { color: #6B7280; margin: 0.45rem 0 0 0; font-size: 0.97rem; max-width: 46rem; }
    .hero .rule {
        height: 3px; width: 72px; background: #84CC16;
        border-radius: 99px; margin-top: 0.85rem; margin-bottom: 0.4rem;
    }

    div[data-testid="stMetric"] {
        background: #FFFFFF;
        border: 1px solid #E5EAE7;
        border-radius: 14px;
        padding: 1.15rem 1.25rem;
        min-height: 7.4rem;
        display: flex;
        flex-direction: column;
        justify-content: flex-start;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        transition: box-shadow 0.15s ease, border-color 0.15s ease;
    }
    div[data-testid="stMetric"]:hover {
        border-color: #D4DDD8;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
    }
    [data-testid="stMetricLabel"],
    [data-testid="stMetricLabel"] > div,
    [data-testid="stMetricLabel"] p {
        color: #64748B !important;
        font-size: 0.8rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.01em;
        min-height: 2.2rem;
        line-height: 1.35 !important;
    }
    [data-testid="stMetricValue"] {
        color: #1B4332;
        font-size: 1.85rem !important;
        font-weight: 700;
        letter-spacing: -0.02em;
        line-height: 1.15 !important;
    }
    [data-testid="stMetricDelta"] {
        font-size: 0.78rem !important;
        font-weight: 600 !important;
    }
    [data-testid="stMetricLabel"] svg {
        fill: #94A3B8;
    }
    [data-testid="stMetricLabel"] svg:hover {
        fill: #52B788;
    }

    .stTabs { margin-top: 1.5rem; }
    .stTabs [data-baseweb="tab-list"] { gap: 0.25rem; border-bottom: 1px solid #DFE6DF; }
    .stTabs [data-baseweb="tab"] {
        color: #6B7280; font-weight: 600;
        padding: 0.55rem 1.1rem;
        border-radius: 10px 10px 0 0;
    }
    .stTabs [data-baseweb="tab"]:hover { color: #1B4332; background: #EDF2ED; }
    .stTabs [aria-selected="true"]     { color: #1B4332 !important; }
    .stTabs [data-baseweb="tab-highlight"] { background-color: #84CC16; }
    .stTabs [data-baseweb="tab-border"]    { background-color: transparent; }

    [data-testid="stCaptionContainer"] { color: #8A9490; }
    hr { border-color: #E3E8E3; }

    [data-testid="stHeader"] {
        position: absolute !important;
        top: 0 !important;
        left: 0 !important;
        z-index: 999 !important;
        background: transparent !important;
        height: 0 !important;
        min-height: 0 !important;
        pointer-events: none;
    }
    [data-testid="stExpandSidebarButton"] {
        pointer-events: auto !important;
        margin: 8px !important;
        background: rgba(255,255,255,0.9) !important;
        border: 1px solid #DFE6DF !important;
        border-radius: 50% !important;
        box-shadow: 0 2px 8px rgba(0,0,0,0.08) !important;
    }
    [data-testid="stExpandSidebarButton"] svg {
        fill: #1B4332 !important;
        color: #1B4332 !important;
    }
    [data-testid="stExpandSidebarButton"] svg path {
        fill: #1B4332 !important;
    }
    [data-testid="stToolbarActions"],
    [data-testid="stMainMenu"] {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def style_fig(fig, height=430):
    fig.update_layout(
        template="plotly_white",
        colorway=COLORWAY,
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, 'Source Sans Pro', sans-serif", size=13, color=Grey),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="white", bordercolor=hairline, font=dict(color=INK)),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            title_text="",
        ),
        margin=dict(l=8, r=8, t=42, b=8),
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=hairline,
        title_text="",
        tickfont=dict(color=Grey_SOFT),
    )
    fig.update_yaxes(
        gridcolor=GRID, zeroline=False, title_text="", tickfont=dict(color=Grey_SOFT)
    )
    return fig


def safe_last(series, fmt="{:.2f}", default="–"):
    return fmt.format(series.iloc[-1]) if not series.empty else default


def safe_pct_change(series):
    s = series.dropna()
    return f"{s.iloc[-1] / s.iloc[-2] - 1:+.2%}" if len(s) > 1 else None


st.markdown(
    """
    <div class="hero">
      <h1>JSE <span class="accent">&amp;</span> Rand Dashboard</h1>
      <p>Rand hedges vs SA&nbsp;Inc - relative performance, volatility, currency
         correlation and a simple SMA crossover backtest on the Satrix&nbsp;40.</p>
      <div class="rule"></div>
    </div>
    """,
    unsafe_allow_html=True,
)


with st.sidebar:
    st.header("Settings")
    start_date = st.date_input("Start date", value=pd.to_datetime("2019-01-01"))
    selected_stocks = st.multiselect(
        "JSE stocks to display",
        options=[k for k in TICKERS if k not in ("USDZAR", "Satrix40")],
        default=["Naspers", "StandardBank", "Anglo", "Shoprite"],
    )
    st.caption("Prices are cached per start date - change it to refetch.")


@st.cache_data
def load_all(start):
    prices = fetch_data(start=str(start))
    returns, vol, ma, corr_hedge, corr_sa = compute_analytics(prices)
    return prices, returns, vol, ma, corr_hedge, corr_sa


with st.spinner("Fetching prices…"):
    prices, returns, vol, ma, corr_hedge, corr_sa = load_all(start_date)

if prices.empty:
    st.error("No data returned from Yahoo Finance. Please try again later or choose an earlier start date.")
    st.stop()

satrix = prices["Satrix40"].dropna()
zar = prices["USDZAR"].dropna()
hedge_corr_now = corr_hedge.dropna()

k1, k2, k3, k4 = st.columns(4)

k1.metric(
    "Satrix 40 close (ZAR)",
    safe_last(satrix, "{:,.2f}"),
    safe_pct_change(satrix)
)

k2.metric(
    "USD/ZAR",
    safe_last(zar, "{:.2f}"),
    safe_pct_change(zar),
    delta_color="inverse"
)

k3.metric(
    "Satrix 40 · period return",
    f"{satrix.iloc[-1] / satrix.iloc[0] - 1:+.1%}" if len(satrix) > 1 else "–",
    help="Total return since the selected start date."
)

k4.metric(
    "Rand‑hedge FX correlation (60d)",
    safe_last(hedge_corr_now, "{:.2f}"),
    help="Rolling 60‑day correlation between the rand‑hedge basket and USD/ZAR returns…"
)
st.write("")

tab1, tab2, tab3 = st.tabs(["Price & Trends", "Volatility & Correlation", "Backtest"])

with tab1:
    st.subheader("Normalised prices")
    st.caption(
        "Each series rebased to 1.0 at the start date for a clean relative comparison."
    )
    if selected_stocks:
        subset = prices[selected_stocks].dropna(how='all')
        if not subset.empty:
            norm = subset.div(subset.iloc[0])
            fig1 = px.line(norm)
            fig1.update_traces(line_width=2)
            st.plotly_chart(style_fig(fig1), use_container_width=True)
        else:
            st.info("Selected stocks have no data for the chosen period.")
    else:
        st.info("Pick at least one stock in the sidebar to draw this chart.")

    st.divider()

with tab2:
    st.subheader("30-day rolling volatility")
    st.caption("Annualised standard deviation of daily returns.")
    if selected_stocks:
        fig_vol = px.line(vol[selected_stocks])
        fig_vol.update_traces(line_width=2)
        st.plotly_chart(style_fig(fig_vol), use_container_width=True)
    else:
        st.info("Pick at least one stock in the sidebar to draw this chart.")

    st.divider()

    st.subheader("Rolling 60-day correlation with USD/ZAR returns")
    corr_df = pd.DataFrame(
        {
            "Rand Hedges (Naspers, Anglo)": corr_hedge,
            "SA Inc (Banks, Shoprite)": corr_sa,
        }
    ).dropna()
    fig_corr = go.Figure()
    fig_corr.add_trace(
        go.Scatter(
            x=corr_df.index,
            y=corr_df["Rand Hedges (Naspers, Anglo)"],
            name="Rand Hedges (Naspers, Anglo)",
            line=dict(color=MID_Green, width=2),
        )
    )
    fig_corr.add_trace(
        go.Scatter(
            x=corr_df.index,
            y=corr_df["SA Inc (Banks, Shoprite)"],
            name="SA Inc (Banks, Shoprite)",
            line=dict(color=Grey, width=2),
        )
    )
    fig_corr.add_hline(y=0, line_dash="dot", line_color=Grey_SOFT, line_width=1)
    st.plotly_chart(style_fig(fig_corr), use_container_width=True)
    st.caption(
        "Above zero = the stock rises when the rand weakens (a rand hedge). "
        "Naspers and Anglo tend to benefit from a weaker rand, while banks and "
        "Shoprite often show weaker or negative correlation."
    )

    st.divider()

    st.subheader("Rand sell-off snapshot")
    selloff_period, selloff_returns = rand_selloff(prices)
    if selloff_period is None:
        st.info("Not enough history to identify a rand sell-off month.")
    else:
        selloff_view = pd.DataFrame(
            {
                "Asset": [ASSET_LABELS.get(k, k) for k in selloff_returns.index],
                "Return": [f"{v:+.1%}" for v in selloff_returns],
            }
        )
        st.caption(
            f"Largest monthly USD/ZAR rise in the selected period: "
            f"{selloff_period.strftime('%B %Y')}. Asset returns over the same month."
        )
        st.dataframe(selloff_view, hide_index=True, use_container_width=True)

with tab3:
    st.subheader("50/200 SMA crossover backtest - Satrix 40")
    backtest_df, metrics = backtest_sma(ma)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Buy & Hold CAGR", f"{metrics['Buy & Hold']['CAGR']:.2%}")
    c2.metric(
        "Strategy CAGR",
        f"{metrics['Strategy']['CAGR']:.2%}",
        f"{metrics['Strategy']['CAGR'] - metrics['Buy & Hold']['CAGR']:+.2%} vs B&H",
    )
    c3.metric("Buy & Hold max drawdown", f"{metrics['Buy & Hold']['Max Drawdown']:.2%}")
    c4.metric("Strategy max drawdown", f"{metrics['Strategy']['Max Drawdown']:.2%}")

    st.divider()

    st.subheader("Equity curve")
    fig_eq = go.Figure()
    fig_eq.add_trace(
        go.Scatter(
            x=backtest_df.index,
            y=backtest_df["bh_equity"],
            name="Buy & Hold",
            line=dict(color=Grey_SOFT, width=1.8),
        )
    )
    fig_eq.add_trace(
        go.Scatter(
            x=backtest_df.index,
            y=backtest_df["strat_equity"],
            name="SMA Crossover",
            line=dict(color=Forest, width=2.4),
        )
    )
    st.plotly_chart(style_fig(fig_eq), use_container_width=True)
    st.caption(
        "Long when the 50-day SMA is above the 200-day; 0.3% transaction cost "
        "per trade with next-day execution."
    )

    st.divider()

    st.subheader("Trade log")
    st.caption(
        "Entries and exits execute at the close after the signal. Returns are "
        "gross of the 0.3% transaction cost applied in the equity curve."
    )
    trades = trade_log(backtest_df)
    if trades.empty:
        st.info("No trades in the selected period.")
    else:
        trades_view = trades.copy()
        trades_view["Entry"] = trades_view["Entry"].dt.strftime("%Y-%m-%d")
        trades_view["Exit"] = (
            trades_view["Exit"].dt.strftime("%Y-%m-%d").fillna("Open")
        )
        trades_view["Entry price"] = trades_view["Entry price"].map(
            lambda x: f"{x:,.2f}"
        )
        trades_view["Exit price"] = trades_view["Exit price"].map(
            lambda x: f"{x:,.2f}" if pd.notna(x) else "–"
        )
        trades_view["Return"] = trades_view["Return"].map(lambda x: f"{x:+.1%}")
        st.dataframe(trades_view, hide_index=True, use_container_width=True)

    st.divider()

    st.subheader("Sell-off exposure - worst 5 trading days")
    st.caption(
        "Worst Satrix 40 days in the sample, and whether the strategy held the "
        "index on that day."
    )
    worst_view = worst_days(backtest_df)
    worst_view["Date"] = worst_view["Date"].dt.strftime("%Y-%m-%d")
    worst_view["Satrix 40 return"] = worst_view["Satrix 40 return"].map(
        lambda x: f"{x:+.2%}"
    )
    st.dataframe(worst_view, hide_index=True, use_container_width=True)
