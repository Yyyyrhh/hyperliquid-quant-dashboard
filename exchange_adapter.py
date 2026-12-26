"""Pluggable Exchange Adapter interface + Mock adapter + Hyperliquid skeleton."""

from __future__ import annotations

import math
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Sequence

from execution import OrderIntent


@dataclass(frozen=True)
class ExecutionResult:
    """Result returned by an ExchangeAdapter after submitting an OrderIntent."""

    coin: str
    action: str
    side: str
    requested_size: float
    filled_size: float
    avg_price: float
    status: str                  # "FILLED", "PARTIAL", "REJECTED", "DRY_RUN"
    order_id: str = ""
    fee_usd: float = 0.0
    message: str = ""


class ExchangeAdapter(ABC):
    """
    Minimal boundary between the strategy/ExecutionEngine and any exchange venue.

    `ExecutionEngine` only produces `OrderIntent` objects; concrete adapters handle
    market data fetching, order submission, cancellation, and position reconciliation.
    """

    @abstractmethod
    def fetch_ohlcv(self, symbol: str, interval: str = "1h", limit: int = 80) -> Any:
        """Return a DataFrame with columns: open_ts, close_ts, o, h, l, c, v."""
        raise NotImplementedError

    @abstractmethod
    def fetch_bbo(self, symbols: Sequence[str]) -> tuple[dict[str, float], dict[str, float]]:
        """Return (mid_prices, spreads_pct) keyed by symbol."""
        raise NotImplementedError

    @abstractmethod
    def fetch_account_state(self) -> tuple[float, dict[str, float]]:
        """Return (equity_usd, current_signed_sizes)."""
        raise NotImplementedError

    @abstractmethod
    def execute_intents(self, intents: Sequence[OrderIntent]) -> list[ExecutionResult]:
        """Submit OrderIntents to the venue and return execution results."""
        raise NotImplementedError

    @abstractmethod
    def cancel_all(self, symbol: str | None = None) -> int:
        """Cancel open orders for one symbol (or all symbols if None). Returns count."""
        raise NotImplementedError

    @abstractmethod
    def reconcile(self) -> dict[str, Any]:
        """Reconcile local tracked positions/orders with venue ground truth."""
        raise NotImplementedError


class MockExchangeAdapter(ExchangeAdapter):
    """
    In-memory mock venue generating complete synthetic OHLCV bars.
    Used by `run_demo.py` so users can test any strategy offline with zero API keys.
    """

    _DEFAULT_PRICES = {"BTC": 94500.0, "ETH": 3420.0, "SOL": 195.0, "ARB": 0.92}

    def __init__(
        self,
        symbols: Sequence[str],
        initial_equity: float = 10_000.0,
        step_sec: int = 3600,
        history_len: int = 80,
        warmup_bars: int = 45,
        seed: int = 2026,
    ):
        self.symbols = tuple(symbols)
        self.equity = float(initial_equity)
        self.step_sec = int(step_sec)
        self.history_len = int(history_len)
        self._rng = random.Random(seed)
        self._tick = 0
        self._order_seq = 0
        self.positions: dict[str, dict[str, Any]] = {}
        self._bars: dict[str, list[dict[str, float]]] = {}
        self._spreads_pct: dict[str, float] = {s: 0.0005 for s in self.symbols}
        self._init_bars(warmup_bars)

    def _init_bars(self, warmup_bars: int) -> None:
        now_ts = int(time.time())
        start_close = now_ts - warmup_bars * self.step_sec
        for sym in self.symbols:
            p = self._DEFAULT_PRICES.get(sym, 100.0)
            bars: list[dict[str, float]] = []
            for i in range(warmup_bars):
                close_ts = float(start_close + (i + 1) * self.step_sec)
                bars.append(self._make_bar(p, close_ts, drift=0.0))
                p = bars[-1]["c"]
            self._bars[sym] = bars

    def _make_bar(self, prev_close: float, close_ts: float, drift: float) -> dict[str, float]:
        o = prev_close
        ret = drift + self._rng.gauss(0.0, 0.0045)
        c = max(o * (1.0 + ret), 0.01)
        h = max(o, c) * (1.0 + self._rng.uniform(0.0004, 0.004))
        l = min(o, c) * (1.0 - self._rng.uniform(0.0004, 0.004))
        v = self._rng.uniform(20_000.0, 180_000.0)
        return {
            "open_ts": close_ts - self.step_sec,
            "close_ts": close_ts,
            "o": round(o, 4),
            "h": round(h, 4),
            "l": round(l, 4),
            "c": round(c, 4),
            "v": round(v, 2),
        }

    def step_market(self) -> int:
        """Advance all symbols by one simulated bar."""
        self._tick += 1
        for sym in self.symbols:
            last = self._bars[sym][-1]
            # Mild oscillating drift so trend/reversion strategies both trigger during demos
            drift = math.sin(self._tick / 7.0 + len(sym)) * 0.0018
            new_bar = self._make_bar(last["c"], last["close_ts"] + self.step_sec, drift=drift)
            self._bars[sym].append(new_bar)
            if len(self._bars[sym]) > self.history_len:
                self._bars[sym] = self._bars[sym][-self.history_len:]
        return self._tick

    def fetch_ohlcv(self, symbol: str, interval: str = "1h", limit: int = 80) -> Any:
        import pandas as pd

        rows = self._bars.get(symbol, [])[-limit:]
        return pd.DataFrame(rows)

    def fetch_bbo(self, symbols: Sequence[str]) -> tuple[dict[str, float], dict[str, float]]:
        mids = {s: float(self._bars[s][-1]["c"]) for s in symbols if s in self._bars}
        spreads = {s: self._spreads_pct.get(s, 0.0005) for s in symbols if s in self._bars}
        return mids, spreads

    def fetch_account_state(self) -> tuple[float, dict[str, float]]:
        sizes = {c: float(p["size"]) for c, p in self.positions.items()}
        return float(self.equity), sizes

    def execute_intents(self, intents: Sequence[OrderIntent]) -> list[ExecutionResult]:
        mids, _ = self.fetch_bbo(self.symbols)
        results: list[ExecutionResult] = []
        for intent in intents:
            coin = intent.coin
            px = mids.get(coin, 0.0)
            if px <= 0.0:
                results.append(
                    ExecutionResult(
                        coin=coin,
                        action=intent.action,
                        side=intent.side,
                        requested_size=abs(intent.delta_size),
                        filled_size=0.0,
                        avg_price=0.0,
                        status="REJECTED",
                        message="Missing mark price",
                    )
                )
                continue

            self._order_seq += 1
            if intent.action == "CLOSE":
                old = self.positions.pop(coin, None)
                if old:
                    self.equity += (px - old["entry_price"]) * old["size"]
            else:
                old = self.positions.get(coin)
                if old:
                    self.equity += (px - old["entry_price"]) * old["size"]
                new_size = (old["size"] if old else 0.0) + intent.delta_size
                if abs(new_size) <= 1e-8:
                    self.positions.pop(coin, None)
                else:
                    self.positions[coin] = {
                        "coin": coin,
                        "size": round(new_size, 4),
                        "side": "LONG" if new_size > 0 else "SHORT",
                        "entry_price": round(px, 4),
                        "mark_price": round(px, 4),
                        "notional_usd": round(abs(new_size) * px, 2),
                        "unrealized_pnl": 0.0,
                    }

            results.append(
                ExecutionResult(
                    coin=coin,
                    action=intent.action,
                    side=intent.side,
                    requested_size=abs(intent.delta_size),
                    filled_size=abs(intent.delta_size),
                    avg_price=px,
                    status="FILLED",
                    order_id=f"MOCK-{self._order_seq}",
                )
            )
        return results

    def mark_to_market(self) -> float:
        mids, _ = self.fetch_bbo(self.symbols)
        total_upnl = 0.0
        for coin, pos in self.positions.items():
            px = mids.get(coin, pos["mark_price"])
            upnl = (px - pos["entry_price"]) * pos["size"]
            pos["mark_price"] = round(px, 4)
            pos["notional_usd"] = round(abs(pos["size"]) * px, 2)
            pos["unrealized_pnl"] = round(upnl, 2)
            total_upnl += upnl
        return total_upnl

    def cancel_all(self, symbol: str | None = None) -> int:
        return 0

    def reconcile(self) -> dict[str, Any]:
        return {
            "ok": True,
            "venue": "MOCK",
            "equity": round(self.equity, 2),
            "open_positions": len(self.positions),
        }


class HyperliquidAdapterSkeleton(ExchangeAdapter):
    """
    Reference skeleton for wiring live Hyperliquid trading via `hyperliquid-python-sdk`.

    Install optional dependency when going live:
        pip install hyperliquid-python-sdk eth-account

    Then implement each method below using `Info` and `Exchange` clients.
    """

    def __init__(self, account_address: str = "", private_key: str = "", testnet: bool = True):
        self.account_address = account_address
        self.private_key = private_key
        self.testnet = testnet

    def _not_ready(self, method: str) -> None:
        raise NotImplementedError(
            f"HyperliquidAdapterSkeleton.{method}() is a reference stub. "
            "Install `hyperliquid-python-sdk` and wire your Info/Exchange client before live trading."
        )

    def fetch_ohlcv(self, symbol: str, interval: str = "1h", limit: int = 80) -> Any:
        self._not_ready("fetch_ohlcv")

    def fetch_bbo(self, symbols: Sequence[str]) -> tuple[dict[str, float], dict[str, float]]:
        self._not_ready("fetch_bbo")

    def fetch_account_state(self) -> tuple[float, dict[str, float]]:
        self._not_ready("fetch_account_state")

    def execute_intents(self, intents: Sequence[OrderIntent]) -> list[ExecutionResult]:
        self._not_ready("execute_intents")

    def cancel_all(self, symbol: str | None = None) -> int:
        self._not_ready("cancel_all")

    def reconcile(self) -> dict[str, Any]:
        self._not_ready("reconcile")
