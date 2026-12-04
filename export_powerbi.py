"""Export the dashboard's analysis as Power BI star-schema tables.

Usage:
    python export_powerbi.py --start 2019-01-01 --out powerbi/data

Power BI
only receives clean dimension and fact tables, so the backtest and rolling
correlations do not have to be reimplemented in DAX.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from analysis import compute_analytics
from backtest import backtest_sma, trade_log, worst_days
from data import fetch_data

RAND_HEDGES = ["Naspers", "Anglo"]
SA_INC = ["StandardBank", "Shoprite", "Nedbank", "FirstRand"]

# ticker -> (display name, series/group, sort order)
TICKER_META = {
    "USDZAR": ("USD/ZAR", "USD/ZAR", 40),
    "Satrix40": ("Satrix 40", "Satrix 40", 30),
    "Naspers": ("Naspers", "Rand hedges", 10),
    "Anglo": ("Anglo", "Rand hedges", 11),
    "StandardBank": ("Standard Bank", "SA Inc", 20),
    "Shoprite": ("Shoprite", "SA Inc", 21),
    "Nedbank": ("Nedbank", "SA Inc", 22),
    "FirstRand": ("FirstRand", "SA Inc", 23),
}

# series -> (type, sort order)
SERIES_META = {
    "Rand hedges": ("Group", 10),
    "SA Inc": ("Group", 20),
    "Satrix 40": ("Index", 30),
    "USD/ZAR": ("FX", 40),
}

STRATEGIES = ["Buy & Hold", "SMA Crossover"]


def _clean_index(prices):
    prices = prices.sort_index().copy()
    prices.index = pd.to_datetime(prices.index)
    if prices.index.tz is not None:
        prices.index = prices.index.tz_localize(None)
    prices.index.name = "date"
    return prices


def _monthly_tables(prices):
    """Build month-level dimensions and facts using complete months only."""
    periods = prices.index.to_period("M")
    last_dates = prices.index.to_series().groupby(periods).max()
    monthly_last = prices.groupby(periods).last()

    # Drop a currently-forming month; a partial month would distort rankings.
    complete = [
        period
        for period in monthly_last.index
        if (period.end_time.normalize() - last_dates.loc[period].normalize()).days
        <= 3
    ]
    monthly_last = monthly_last.loc[sorted(complete)].sort_index()

    month_start_all = monthly_last.index.to_timestamp()
    dim_month = pd.DataFrame(
        {
            "month_start": month_start_all,
            "year": month_start_all.year,
            "quarter": "Q" + month_start_all.quarter.astype(str),
            "month": month_start_all.month,
            "month_name": month_start_all.strftime("%B"),
            "month_key": month_start_all.strftime("%Y-%m"),
            "year_month": month_start_all.strftime("%b %Y"),
        }
    )

    if len(monthly_last) < 2:
        return (
            dim_month,
            pd.DataFrame(columns=["month_start", "ticker", "monthly_return"]),
            pd.DataFrame(
                columns=[
                    "month_start",
                    "usdzar_return",
                    "usdzar_close",
                    "move_rank",
                ]
            ),
            pd.DataFrame(
                columns=[
                    "month_start",
                    "series",
                    "monthly_return",
                    "index_level",
                ]
            ),
            pd.DataFrame(columns=["series", "year", "annual_return"]),
        )

    monthly_ret = monthly_last.pct_change().dropna(how="all")
    month_start = monthly_ret.index.to_timestamp()

    # Stock-level monthly returns, one row per stock-month.
    ret = monthly_ret.copy()
    ret.index = month_start
    ret.index.name = "month_start"
    fact_monthly = (
        ret.reset_index()
        .melt(id_vars="month_start", var_name="ticker", value_name="monthly_return")
        .dropna(subset=["monthly_return"])
    )

    # USD/ZAR monthly move and a rank (1 = largest rand sell-off).
    fact_fx = pd.DataFrame(
        {
            "month_start": month_start,
            "usdzar_return": monthly_ret["USDZAR"].values,
            "usdzar_close": monthly_last["USDZAR"]
            .reindex(monthly_ret.index)
            .values,
        }
    )
    fact_fx = fact_fx.dropna(subset=["usdzar_return"]).copy()
    fact_fx["move_rank"] = (
        fact_fx["usdzar_return"].rank(ascending=False, method="first").astype(int)
    )
    fact_fx = fact_fx.sort_values("month_start")

    # Equal-weight group series plus the index and rand benchmarks.
    series = pd.DataFrame(
        {
            "Rand hedges": monthly_ret[RAND_HEDGES].mean(axis=1).values,
            "SA Inc": monthly_ret[SA_INC].mean(axis=1).values,
            "Satrix 40": monthly_ret["Satrix40"].values,
            "USD/ZAR": monthly_ret["USDZAR"].values,
        },
        index=month_start,
    )
    series.index.name = "month_start"

    fact_series = (
        series.reset_index()
        .melt(id_vars="month_start", var_name="series", value_name="monthly_return")
        .dropna(subset=["monthly_return"])
        .sort_values(["series", "month_start"])
        .reset_index(drop=True)
    )
    fact_series["index_level"] = 100 * (
        1 + fact_series["monthly_return"]
    ).groupby(fact_series["series"]).cumprod()

    # Add a 100 baseline for each series so line charts start at the sample open.
    baselines = fact_series.groupby("series", as_index=False)["month_start"].min()
    baselines["monthly_return"] = float("nan")
    baselines["index_level"] = 100.0
    fact_series = (
        pd.concat([baselines[fact_series.columns], fact_series], ignore_index=True)
        .sort_values(["series", "month_start"])
        .reset_index(drop=True)
    )

    annual_source = fact_series.dropna(subset=["monthly_return"]).copy()
    annual_source["year"] = annual_source["month_start"].dt.year
    fact_series_annual = (
        annual_source.groupby(["series", "year"])["monthly_return"]
        .apply(lambda values: (1 + values).prod() - 1)
        .rename("annual_return")
        .reset_index()
    )

    return dim_month, fact_monthly, fact_fx, fact_series, fact_series_annual


def _dimensions(prices):
    dates = pd.date_range(
        prices.index.min().normalize(),
        prices.index.max().normalize(),
        freq="D",
    )
    dim_date = pd.DataFrame({"date": dates})
    dim_date["year"] = dim_date["date"].dt.year
    dim_date["quarter"] = "Q" + dim_date["date"].dt.quarter.astype(str)
    dim_date["month"] = dim_date["date"].dt.month
    dim_date["month_name"] = dim_date["date"].dt.strftime("%B")
    dim_date["month_key"] = dim_date["date"].dt.strftime("%Y-%m")
    dim_date["year_month"] = dim_date["date"].dt.strftime("%b %Y")
    dim_date["month_start"] = dim_date["date"].dt.to_period("M").dt.to_timestamp()
    dim_date["weekday"] = dim_date["date"].dt.strftime("%a")
    dim_date["is_trading_day"] = dim_date["date"].isin(
        prices.index.normalize()
    ).astype(int)

    dim_ticker = pd.DataFrame(
        [
            {
                "ticker": ticker,
                "asset": meta[0],
                "asset_group": meta[1],
                "sort_order": meta[2],
            }
            for ticker, meta in TICKER_META.items()
        ]
    )

    dim_series = pd.DataFrame(
        [
            {
                "series": series,
                "series_type": meta[0],
                "sort_order": meta[1],
            }
            for series, meta in SERIES_META.items()
        ]
    )

    dim_strategy = pd.DataFrame(
        {
            "strategy": STRATEGIES,
            "sort_order": [1, 2],
            "description": [
                "Buy and hold the Satrix 40",
                "Long only when MA50 > MA200",
            ],
        }
    )

    years = range(prices.index.min().year, prices.index.max().year + 1)
    dim_year = pd.DataFrame(
        {
            "year": list(years),
            "year_label": [str(year) for year in years],
            "sort_order": list(years),
        }
    )

    return dim_date, dim_year, dim_ticker, dim_series, dim_strategy


def _fact_prices(prices):
    daily_ret = prices.pct_change()
    close = (
        prices.reset_index()
        .melt(id_vars="date", var_name="ticker", value_name="close")
        .sort_values(["date", "ticker"])
    )
    ret = (
        daily_ret.reset_index()
        .melt(id_vars="date", var_name="ticker", value_name="daily_return")
        .sort_values(["date", "ticker"])
    )
    return close.merge(ret, on=["date", "ticker"], how="left").reset_index(drop=True)


def _fact_equity(backtest_df):
    frames = []
    for strategy, equity_col in [
        ("Buy & Hold", "bh_equity"),
        ("SMA Crossover", "strat_equity"),
    ]:
        equity = backtest_df[equity_col]
        drawdown = equity / equity.cummax() - 1
        frames.append(
            pd.DataFrame(
                {
                    "date": backtest_df.index,
                    "strategy": strategy,
                    "equity": equity.values,
                    "drawdown": drawdown.values,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _fact_trades(backtest_df):
    columns = [
        "trade_id",
        "ticker",
        "strategy",
        "entry_date",
        "entry_price",
        "exit_date",
        "exit_price",
        "gross_return",
        "days_held",
        "status",
    ]
    trades = trade_log(backtest_df)
    if trades.empty:
        return pd.DataFrame(columns=columns)

    trades = trades.reset_index(drop=True)
    trades.insert(0, "trade_id", range(1, len(trades) + 1))
    trades["ticker"] = "Satrix40"
    trades["strategy"] = "SMA Crossover"
    trades["status"] = trades["Exit"].isna().map({True: "Open", False: "Closed"})
    trades = trades.rename(
        columns={
            "Entry": "entry_date",
            "Entry price": "entry_price",
            "Exit": "exit_date",
            "Exit price": "exit_price",
            "Return": "gross_return",
            "Days": "days_held",
        }
    )
    trades["entry_date"] = pd.to_datetime(trades["entry_date"]).dt.strftime(
        "%Y-%m-%d"
    )
    trades["exit_date"] = pd.to_datetime(trades["exit_date"]).dt.strftime(
        "%Y-%m-%d"
    )
    for column in ["entry_price", "exit_price", "gross_return"]:
        trades[column] = pd.to_numeric(trades[column], errors="coerce")
    trades["days_held"] = pd.to_numeric(trades["days_held"], errors="coerce").astype(
        "Int64"
    )
    return trades[columns]


def _fact_worst_days(backtest_df):
    columns = [
        "rank",
        "date",
        "ticker",
        "strategy",
        "satrix_return",
        "position",
        "position_label",
    ]
    worst = worst_days(backtest_df)
    if worst.empty:
        return pd.DataFrame(columns=columns)

    worst = worst.reset_index(drop=True)
    worst.insert(0, "rank", range(1, len(worst) + 1))
    worst["ticker"] = "Satrix40"
    worst["strategy"] = "SMA Crossover"
    worst["position"] = (worst["Strategy position"] == "Long").astype(int)
    worst = worst.rename(
        columns={
            "Date": "date",
            "Satrix 40 return": "satrix_return",
            "Strategy position": "position_label",
        }
    )
    worst["date"] = pd.to_datetime(worst["date"]).dt.strftime("%Y-%m-%d")
    return worst[columns]


def _write_tables(tables, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, frame in tables.items():
        path = out_dir / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8", date_format="%Y-%m-%d")
        counts[name] = len(frame)
        print(f"  {path.name:<28} {len(frame):>7,} rows")
    return counts


def export_all(start="2019-01-01", out_dir="powerbi/data"):
    """Compute the analysis and write the Power BI tables. Returns the tables."""
    prices = _clean_index(fetch_data(start=str(start)))

    if prices.empty:
        raise SystemExit("No price data returned from Yahoo Finance.")

    _, _, ma, corr_hedge, corr_sa = compute_analytics(prices)

    if ma.dropna().empty:
        raise SystemExit(
            "Not enough history for the 200-day SMA backtest. "
            "Choose an earlier start date."
        )

    backtest_df, metrics = backtest_sma(ma)

    dim_date, dim_year, dim_ticker, dim_series, dim_strategy = _dimensions(prices)
    dim_month, fact_monthly, fact_fx, fact_series, fact_series_annual = (
        _monthly_tables(prices)
    )

    corr = pd.concat(
        [
            corr_hedge.rename("correlation_60d")
            .to_frame()
            .assign(series="Rand hedges"),
            corr_sa.rename("correlation_60d").to_frame().assign(series="SA Inc"),
        ]
    )
    corr.index.name = "date"
    fact_corr = (
        corr.reset_index()[["date", "series", "correlation_60d"]]
        .dropna()
        .reset_index(drop=True)
    )

    fact_equity = _fact_equity(backtest_df)

    positions = backtest_df[["signal", "position"]].copy()
    positions["position"] = positions["position"].fillna(0)
    positions = positions.astype({"signal": int, "position": int})
    positions.index.name = "date"
    fact_positions = positions.reset_index()
    fact_positions["strategy"] = "SMA Crossover"
    fact_positions["position_label"] = fact_positions["position"].map(
        {1: "Long", 0: "Flat"}
    )
    fact_positions = fact_positions[
        ["date", "strategy", "signal", "position", "position_label"]
    ]

    fact_trades = _fact_trades(backtest_df)
    fact_worst = _fact_worst_days(backtest_df)

    metric_rows = []
    for strategy in STRATEGIES:
        metric_key = "Strategy" if strategy == "SMA Crossover" else strategy
        metric_rows.append(
            {
                "strategy": strategy,
                "cagr": metrics[metric_key]["CAGR"],
                "max_drawdown": metrics[metric_key]["Max Drawdown"],
            }
        )
    fact_metrics = pd.DataFrame(metric_rows)

    tables = {
        "dim_date": dim_date,
        "dim_month": dim_month,
        "dim_year": dim_year,
        "dim_ticker": dim_ticker,
        "dim_series": dim_series,
        "dim_strategy": dim_strategy,
        "fact_prices_daily": _fact_prices(prices),
        "fact_monthly_returns": fact_monthly,
        "fact_fx_monthly": fact_fx,
        "fact_series_monthly": fact_series,
        "fact_series_annual": fact_series_annual,
        "fact_rolling_corr": fact_corr,
        "fact_equity": fact_equity,
        "fact_positions": fact_positions,
        "fact_trades": fact_trades,
        "fact_worst_days": fact_worst,
        "fact_metrics": fact_metrics,
    }

    out_dir = Path(out_dir)
    counts = _write_tables(tables, out_dir)

    manifest = {
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "requested_start": str(start),
        "data_start": prices.index.min().strftime("%Y-%m-%d"),
        "data_end": prices.index.max().strftime("%Y-%m-%d"),
        "tables": counts,
    }
    (out_dir / "_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(f"\nWrote {len(tables)} tables to {out_dir.resolve()}")
    return tables


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Export star-schema CSVs for the Power BI report."
    )
    parser.add_argument(
        "--start",
        default="2019-01-01",
        help="Price history start date (default: 2019-01-01).",
    )
    parser.add_argument(
        "--out",
        default="powerbi/data",
        help="Output directory (default: powerbi/data).",
    )
    args = parser.parse_args(argv)
    export_all(start=args.start, out_dir=args.out)


if __name__ == "__main__":
    main()
