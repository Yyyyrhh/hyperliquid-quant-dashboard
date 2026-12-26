"""Multi-symbol, strictly causal backtest runner with CSV/Parquet loading & pluggable strategies."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from config import DataHygieneConfig, ExecutionConfig, PortfolioLimits, STRATEGY_SPEC
from data_hygiene import sanitize_ohlcv
from execution import ExecutionEngine
from strategy_base import BaseStrategy, StrategyContext, load_strategy


def generate_synthetic_ohlcv(bars: int = 600, start_price: float = 100.0, seed: int = 42) -> pd.DataFrame:
    """Generate realistic synthetic 1h OHLCV bars (with injected spike & gap) for offline testing."""
    rng = np.random.default_rng(seed)
    ts0 = 1_735_689_600  # 2025-01-01T00:00:00Z
    step = 3600
    drift = np.sin(np.linspace(0, 6 * np.pi, bars)) * 0.0018
    shocks = rng.normal(0.0, 0.009, size=bars)
    rets = drift + shocks
    if bars > 260:
        rets[250] += 0.14
    if bars > 630:
        rets[620] -= 0.12

    close = start_price * np.exp(np.cumsum(rets))
    open_ = np.roll(close, 1)
    open_[0] = start_price
    high = np.maximum(open_, close) * (1.0 + rng.uniform(0.0005, 0.006, size=bars))
    low = np.minimum(open_, close) * (1.0 - rng.uniform(0.0005, 0.006, size=bars))
    volume = rng.uniform(20_000, 180_000, size=bars)
    close_ts = np.arange(bars) * step + ts0 + step

    df = pd.DataFrame(
        {
            "open_ts": close_ts - step,
            "close_ts": close_ts,
            "o": open_,
            "h": high,
            "l": low,
            "c": close,
            "v": volume,
        }
    )
    if bars > 420:
        df = df.drop(index=[410, 411, 412, 413]).reset_index(drop=True)
    return df


def _read_table(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix in (".parquet", ".pq"):
        return pd.read_parquet(path)
    raise ValueError(f"Unsupported data file format '{path.suffix}'. Use .csv or .parquet.")


def load_ohlcv_data(
    data_path: str | None,
    symbols: list[str] | None = None,
    bars: int = 600,
) -> dict[str, pd.DataFrame]:
    """
    Load single- or multi-symbol OHLCV data:
    - If `data_path` is None: generate synthetic demo data.
    - If `data_path` is a file (.csv/.parquet):
      * if a `symbol` or `coin` column exists, split into multiple symbols;
      * otherwise load as a single symbol (first of `symbols` or file stem).
    - If `data_path` is a directory: load `<SYMBOL>.csv` / `<SYMBOL>.parquet` files.
    """
    if not data_path:
        names = symbols or ["BTC", "ETH"]
        seeds = [42, 108, 2026, 777]
        starts = {"BTC": 94500.0, "ETH": 3420.0, "SOL": 195.0, "ARB": 0.92}
        return {
            sym: generate_synthetic_ohlcv(
                bars=bars,
                start_price=starts.get(sym, 100.0),
                seed=seeds[i % len(seeds)],
            )
            for i, sym in enumerate(names)
        }

    p = Path(data_path).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"Data path not found: {p}")

    if p.is_file():
        df = _read_table(p)
        sym_col = "symbol" if "symbol" in df.columns else ("coin" if "coin" in df.columns else None)
        if sym_col:
            out: dict[str, pd.DataFrame] = {}
            wanted = set(symbols) if symbols else None
            for sym, grp in df.groupby(sym_col):
                sym_str = str(sym).upper()
                if wanted and sym_str not in wanted:
                    continue
                out[sym_str] = grp.drop(columns=[sym_col]).reset_index(drop=True)
            if not out:
                raise ValueError(f"No matching symbols found in {p}.")
            return out
        name = symbols[0].upper() if symbols else p.stem.upper()
        return {name: df}

    # Directory mode: SYMBOL.csv / SYMBOL.parquet
    out = {}
    wanted = {s.upper() for s in symbols} if symbols else None
    for file in sorted(p.iterdir()):
        if file.suffix.lower() not in (".csv", ".parquet", ".pq"):
            continue
        sym = file.stem.upper()
        if wanted and sym not in wanted:
            continue
        out[sym] = _read_table(file)
    if not out:
        raise ValueError(f"No CSV/Parquet OHLCV files found in directory: {p}")
    return out


def run_backtest(
    datasets: dict[str, pd.DataFrame],
    strategy: BaseStrategy,
    initial_equity: float = 10_000.0,
    step_sec: int = 3600,
    warmup_bars: int = 30,
    lookback_bars: int = 200,
) -> dict:
    """Run a strictly causal, multi-symbol backtest over OHLCV datasets."""
    clean_map: dict[str, pd.DataFrame] = {}
    hygiene_stats: dict[str, dict] = {}
    vol_map: dict[str, pd.Series] = {}

    for sym, raw_df in datasets.items():
        clean_df, stats = sanitize_ohlcv(raw_df, step_sec=step_sec, cfg=DataHygieneConfig())
        hygiene_stats[sym] = stats
        if clean_df.empty:
            continue
        clean_map[sym] = clean_df
        vol_map[sym] = clean_df["ret_clean"].rolling(24, min_periods=5).std().fillna(0.01)

    if not clean_map:
        raise ValueError("No valid OHLCV bars remain after data hygiene sanitization.")

    all_ts = sorted(set().union(*(df["close_ts"].tolist() for df in clean_map.values())))
    exec_engine = ExecutionEngine(ExecutionConfig(), PortfolioLimits())

    # Index dataframes by close_ts position for fast causal slicing
    indexed_ts: dict[str, list[float]] = {s: df["close_ts"].tolist() for s, df in clean_map.items()}
    pos_ptr: dict[str, int] = {s: -1 for s in clean_map}
    last_close: dict[str, float] = {}
    positions: dict[str, float] = {}

    equity = float(initial_equity)
    total_friction = 0.0
    total_turnover = 0.0
    trade_count = 0
    eq_curve: list[float] = []

    for step_idx, ts in enumerate(all_ts):
        # Advance pointers for bars closing at this timestamp & capture previous state for strategy
        prev_slices: dict[str, pd.DataFrame] = {}
        active_prices: dict[str, float] = {}
        bar_vols: dict[str, float] = {}
        bar_dvols: dict[str, float] = {}

        for sym, df in clean_map.items():
            ts_list = indexed_ts[sym]
            prev_i = pos_ptr[sym]
            if prev_i >= 0:
                start_i = max(0, prev_i + 1 - lookback_bars)
                prev_slices[sym] = df.iloc[start_i : prev_i + 1]

            next_i = prev_i + 1
            if next_i < len(ts_list) and ts_list[next_i] == ts:
                row = df.iloc[next_i]
                px = float(row["c"])
                if sym in last_close and abs(positions.get(sym, 0.0)) > 1e-12:
                    equity += positions[sym] * (px - last_close[sym])
                last_close[sym] = px
                active_prices[sym] = px
                bar_vols[sym] = float(vol_map[sym].iloc[next_i])
                bar_dvols[sym] = float(row["v"]) * px
                pos_ptr[sym] = next_i
            elif sym in last_close:
                active_prices[sym] = last_close[sym]

        if step_idx >= warmup_bars and prev_slices:
            ctx = StrategyContext(
                equity=equity,
                current_sizes=dict(positions),
                prices=active_prices,
                timestamp=float(ts),
            )
            targets, _ = strategy.on_bars(prev_slices, ctx)

            intents = exec_engine.plan_rebalances(
                current_sizes={k: v for k, v in positions.items() if abs(v) > 1e-12},
                targets=targets,
                mid_prices=active_prices,
                spreads_pct={s: 0.0005 for s in active_prices},
                equity=equity,
            )
            for intent in intents:
                sym = intent.coin
                friction = exec_engine.estimate_trade_friction_usd(
                    delta_notional_usd=intent.delta_notional_usd,
                    realized_vol_1h=bar_vols.get(sym, 0.01),
                    bar_dollar_volume=bar_dvols.get(sym, 100_000.0),
                    is_taker=(intent.order_style == "TAKER_IOC"),
                )
                equity -= friction
                total_friction += friction
                total_turnover += abs(intent.delta_notional_usd)
                new_sz = positions.get(sym, 0.0) + intent.delta_size
                if abs(new_sz) <= 1e-12:
                    positions.pop(sym, None)
                else:
                    positions[sym] = new_sz
                trade_count += 1

        eq_curve.append(equity)

    eq_s = pd.Series(eq_curve)
    rets = eq_s.pct_change().dropna()
    bars_per_year = max((365 * 86400) / float(step_sec), 1.0)
    sharpe = (rets.mean() / rets.std()) * math.sqrt(bars_per_year) if len(rets) > 1 and rets.std() > 0 else 0.0
    max_dd = float(((eq_s / eq_s.cummax()) - 1.0).min()) if not eq_s.empty else 0.0
    total_ret = (equity / initial_equity) - 1.0

    return {
        "strategy": strategy.strategy_name,
        "symbols": list(clean_map.keys()),
        "hygiene_stats": hygiene_stats,
        "initial_equity": initial_equity,
        "final_equity": round(equity, 2),
        "total_return_pct": round(total_ret * 100.0, 2),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "sharpe_annualized": round(float(sharpe), 2),
        "trade_count": trade_count,
        "total_turnover_usd": round(total_turnover, 2),
        "total_friction_usd": round(total_friction, 2),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Causal multi-symbol backtest runner.")
    parser.add_argument(
        "--strategy",
        default=STRATEGY_SPEC,
        help="Strategy spec: module:Class or path/to/file.py:Class.",
    )
    parser.add_argument(
        "--data",
        default=None,
        help="Path to CSV/Parquet file or directory of <SYMBOL>.csv/.parquet files. Omit for synthetic demo data.",
    )
    parser.add_argument(
        "--symbols",
        default=None,
        help="Optional comma-separated symbol filter (e.g. BTC,ETH).",
    )
    parser.add_argument("--step-sec", type=int, default=3600, help="Bar duration in seconds (default: 3600).")
    parser.add_argument("--equity", type=float, default=10_000.0, help="Initial equity in USD.")
    parser.add_argument("--bars", type=int, default=600, help="Synthetic bar count when --data is omitted.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] if args.symbols else None
    strategy = load_strategy(args.strategy)
    datasets = load_ohlcv_data(args.data, symbols=symbols, bars=args.bars)
    result = run_backtest(datasets, strategy=strategy, initial_equity=args.equity, step_sec=args.step_sec)

    print("=== Hyperliquid Quant Starter | Backtest Report ===")
    print(f"Strategy           : {result['strategy']}")
    print(f"Symbols            : {', '.join(result['symbols'])}")
    print(f"Data Hygiene Stats : {result['hygiene_stats']}")
    print(f"Initial Equity     : ${result['initial_equity']:,.2f}")
    print(f"Final Equity       : ${result['final_equity']:,.2f}")
    print(f"Total Return       : {result['total_return_pct']:+.2f}%")
    print(f"Max Drawdown       : {result['max_drawdown_pct']:.2f}%")
    print(f"Annualized Sharpe  : {result['sharpe_annualized']:.2f}")
    print(f"Rebalance Trades   : {result['trade_count']}")
    print(f"Turnover / Friction: ${result['total_turnover_usd']:,.2f} / ${result['total_friction_usd']:,.2f}")
