"""Minimal educational EMA Crossover demo strategy (replaces proprietary alpha)."""

from __future__ import annotations

from dataclasses import dataclass
import pandas as pd


@dataclass(frozen=True)
class DemoSignal:
    coin: str
    direction: int       # +1 long, -1 short, 0 flat
    fast_ema: float
    slow_ema: float
    target_weight: float
    price: float


class EmaCrossoverStrategy:
    """
    Textbook dual-EMA trend-following demo strategy:
    - Fast EMA > Slow EMA by threshold -> LONG (+target_weight)
    - Fast EMA < Slow EMA by threshold -> SHORT (-target_weight)
    - Otherwise -> FLAT (0.0)
    """

    def __init__(
        self,
        fast_span: int = 12,
        slow_span: int = 26,
        entry_gap_pct: float = 0.001,
        max_weight_per_asset: float = 0.25,
    ):
        self.fast_span = fast_span
        self.slow_span = slow_span
        self.entry_gap_pct = entry_gap_pct
        self.max_weight_per_asset = max_weight_per_asset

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
