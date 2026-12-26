"""Minimal educational EMA Crossover strategy implementing BaseStrategy."""

from __future__ import annotations

from dataclasses import dataclass
import pandas as pd

from execution import TargetPosition
from strategy_base import BaseStrategy, StrategyContext, StrategySignal


@dataclass(frozen=True)
class DemoSignal:
    coin: str
    direction: int       # +1 long, -1 short, 0 flat
    fast_ema: float
    slow_ema: float
    target_weight: float
    price: float


class EmaCrossoverStrategy(BaseStrategy):
    """
    Textbook dual-EMA trend-following demo strategy:
    - Fast EMA > Slow EMA by threshold -> LONG (+target_weight)
    - Fast EMA < Slow EMA by threshold -> SHORT (-target_weight)
    - Otherwise -> FLAT (0.0)

    To plug in your own strategy, copy this class into a new `.py` file,
    inherit from `BaseStrategy`, and implement `on_bars(bars, ctx)`.
    """

    name = "EmaCrossoverStrategy"

    def __init__(
        self,
        fast_span: int = 8,
        slow_span: int = 20,
        entry_gap_pct: float = 0.0005,
        max_weight_per_asset: float = 0.22,
        hard_sl_pct: float = 0.02,
    ):
        self.fast_span = fast_span
        self.slow_span = slow_span
        self.entry_gap_pct = entry_gap_pct
        self.max_weight_per_asset = max_weight_per_asset
        self.hard_sl_pct = hard_sl_pct

    def compute_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Append `ema_fast`, `ema_slow`, and `signal` columns to a sanitized OHLCV frame."""
        out = df.copy()
        price_col = "c_clean" if "c_clean" in out.columns else "c"
        out["ema_fast"] = out[price_col].ewm(span=self.fast_span, adjust=False).mean()
        out["ema_slow"] = out[price_col].ewm(span=self.slow_span, adjust=False).mean()
        rel_gap = (out["ema_fast"] - out["ema_slow"]) / out["ema_slow"].replace(0, pd.NA)
        out["signal"] = 0
        out.loc[rel_gap > self.entry_gap_pct, "signal"] = 1
        out.loc[rel_gap < -self.entry_gap_pct, "signal"] = -1
        return out

    def latest_signal(self, coin: str, df: pd.DataFrame) -> DemoSignal:
        sig_df = self.compute_signals(df)
        last = sig_df.iloc[-1]
        direction = int(last["signal"])
        return DemoSignal(
            coin=coin,
            direction=direction,
            fast_ema=float(last["ema_fast"]),
            slow_ema=float(last["ema_slow"]),
            target_weight=direction * self.max_weight_per_asset,
            price=float(last["c"]),
        )

    def on_bars(
        self,
        bars: dict[str, pd.DataFrame],
        ctx: StrategyContext,
    ) -> tuple[dict[str, TargetPosition], dict[str, StrategySignal]]:
        """Unified BaseStrategy entrypoint used by both run_demo.py and backtest_demo.py."""
        targets: dict[str, TargetPosition] = {}
        signals: dict[str, StrategySignal] = {}

        for coin, df in bars.items():
            if df is None or df.empty:
                continue
            sig = self.latest_signal(coin, df)
            gap_pct = ((sig.fast_ema - sig.slow_ema) / sig.slow_ema * 100.0) if sig.slow_ema else 0.0
            signals[coin] = StrategySignal(
                coin=coin,
                direction=sig.direction,
                target_weight=sig.target_weight,
                price=sig.price,
                forecast=float(sig.direction),
                hard_sl_pct=self.hard_sl_pct,
                metrics={
                    "ema_fast": round(sig.fast_ema, 4),
                    "ema_slow": round(sig.slow_ema, 4),
                    "gap_pct": round(gap_pct, 3),
                },
            )
            px = ctx.prices.get(coin, sig.price)
            if sig.direction != 0 and ctx.equity > 0 and px > 0:
                tgt_sz = (ctx.equity * sig.target_weight) / px
                targets[coin] = TargetPosition(
                    coin=coin,
                    target_size=tgt_sz,
                    forecast=float(sig.direction),
                    hard_sl_pct=self.hard_sl_pct,
                )

        return targets, signals
