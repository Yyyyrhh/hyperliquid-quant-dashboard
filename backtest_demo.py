"""Self-contained demo backtest showcasing causal data hygiene + EMA demo + ExecutionEngine."""

from __future__ import annotations

import math
import numpy as np
import pandas as pd

from config import DataHygieneConfig, ExecutionConfig, PortfolioLimits
from data_hygiene import sanitize_ohlcv
from demo_strategy import EmaCrossoverStrategy
from execution import ExecutionEngine, TargetPosition


def generate_synthetic_ohlcv(bars: int = 1000, start_price: float = 100.0, seed: int = 42) -> pd.DataFrame:
    """Generate realistic synthetic 1h OHLCV bars (with injected spike & gap) for offline testing."""
    rng = np.random.default_rng(seed)
    ts0 = 1_735_689_600  # 2025-01-01T00:00:00Z
    step = 3600
    drift = np.sin(np.linspace(0, 6 * np.pi, bars)) * 0.0018
    shocks = rng.normal(0.0, 0.009, size=bars)
    rets = drift + shocks
    # Inject two extreme spikes to demonstrate MAD winsorization
    rets[250] += 0.14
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
    # Drop 4 consecutive bars to demonstrate disconnect gap detection
    df = df.drop(index=[410, 411, 412, 413]).reset_index(drop=True)
    return df


def run_backtest(df_raw: pd.DataFrame, initial_equity: float = 10_000.0) -> dict:
    clean_df, hygiene_stats = sanitize_ohlcv(df_raw, step_sec=3600, cfg=DataHygieneConfig())
    strat = EmaCrossoverStrategy(fast_span=12, slow_span=26, entry_gap_pct=0.001, max_weight_per_asset=0.50)
    sig_df = strat.compute_signals(clean_df)
    exec_engine = ExecutionEngine(ExecutionConfig(), PortfolioLimits())

    equity = initial_equity
    pos_size = 0.0
    total_friction = 0.0
    total_turnover = 0.0
    trade_count = 0
    eq_curve = []

    for i in range(1, len(sig_df)):
        row = sig_df.iloc[i]
        prev = sig_df.iloc[i - 1]
        px = float(row["c"])
        prev_px = float(prev["c"])

        # Mark-to-market PnL from prior bar's close to current close
        equity += pos_size * (px - prev_px)

        # Target weight computed strictly from prior closed bar (no look-ahead)
        target_w = int(prev["signal"]) * strat.max_weight_per_asset
        tgt_size = (equity * target_w) / px if px > 0 else 0.0

        targets = {}
        if abs(tgt_size) > 1e-12:
            targets["DEMO"] = TargetPosition(coin="DEMO", target_size=tgt_size, forecast=float(prev["signal"]))

        intents = exec_engine.plan_rebalances(
            current_sizes={"DEMO": pos_size} if abs(pos_size) > 1e-12 else {},
            targets=targets,
            mid_prices={"DEMO": px},
            spreads_pct={"DEMO": 0.0005},
            equity=equity,
        )
        for intent in intents:
            dollar_vol = float(row["v"]) * px
            friction = exec_engine.estimate_trade_friction_usd(
                delta_notional_usd=intent.delta_notional_usd,
                realized_vol_1h=0.01,
                bar_dollar_volume=dollar_vol,
                is_taker=(intent.order_style == "TAKER_IOC"),
            )
            equity -= friction
            total_friction += friction
            total_turnover += abs(intent.delta_notional_usd)
            pos_size += intent.delta_size
            trade_count += 1

        eq_curve.append(equity)

    eq_s = pd.Series(eq_curve)
    rets = eq_s.pct_change().dropna()
    sharpe = (rets.mean() / rets.std()) * math.sqrt(8760) if rets.std() > 0 else 0.0
    max_dd = float(((eq_s / eq_s.cummax()) - 1.0).min()) if not eq_s.empty else 0.0
    total_ret = (equity / initial_equity) - 1.0

    return {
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


if __name__ == "__main__":
    raw = generate_synthetic_ohlcv()
    result = run_backtest(raw)
    print("=== Hyperliquid Quant Starter | Demo Backtest Report ===")
    print(f"Data Hygiene Stats : {result['hygiene_stats']}")
    print(f"Initial Equity     : ${result['initial_equity']:,.2f}")
    print(f"Final Equity       : ${result['final_equity']:,.2f}")
    print(f"Total Return       : {result['total_return_pct']:+.2f}%")
    print(f"Max Drawdown       : {result['max_drawdown_pct']:.2f}%")
    print(f"Annualized Sharpe  : {result['sharpe_annualized']:.2f}")
    print(f"Rebalance Trades   : {result['trade_count']}")
    print(f"Turnover / Friction: ${result['total_turnover_usd']:,.2f} / ${result['total_friction_usd']:,.2f}")
