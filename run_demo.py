"""Entry point: runs mock demo simulation loop + FastAPI Web UI with hot-swappable i18n."""

from __future__ import annotations

import math
import random
import threading
import time
from datetime import datetime

import pandas as pd
import uvicorn

from config import (
    DEMO_EQUITY,
    DEMO_SYMBOLS,
    ExecutionConfig,
    LOOP_INTERVAL_SEC,
    PortfolioLimits,
    RUNTIME_STATE,
    STATE_LOCK,
    WEB_HOST,
    WEB_PORT,
    push_log_event,
)
from demo_strategy import EmaCrossoverStrategy
from execution import ExecutionEngine, TargetPosition
import web_dashboard


def _init_price_histories() -> dict[str, list[float]]:
    base = {"BTC": 94500.0, "ETH": 3420.0, "SOL": 195.0, "ARB": 0.92}
    rng = random.Random(2026)
    histories: dict[str, list[float]] = {}
    for sym in DEMO_SYMBOLS:
        p = base.get(sym, 100.0)
        series = []
        for _ in range(40):
            p *= 1.0 + rng.gauss(0.0, 0.004)
            series.append(round(p, 4))
        histories[sym] = series
    return histories


def demo_worker() -> None:
    """Simulated market loop — zero exchange keys required."""
    rng = random.Random()
    histories = _init_price_histories()
    strategy = EmaCrossoverStrategy(fast_span=8, slow_span=20, entry_gap_pct=0.0005, max_weight_per_asset=0.22)
    exec_engine = ExecutionEngine(ExecutionConfig(), PortfolioLimits())

    push_log_event("INFO", "SYS", "log_startup_title", "log_startup_detail")
    with STATE_LOCK:
        RUNTIME_STATE["status_key"] = "status_running"
        RUNTIME_STATE["status_params"] = {"tick": 0}
        RUNTIME_STATE["equity_curve"].append({"time": datetime.now().strftime("%H:%M:%S"), "equity": DEMO_EQUITY})

    tick = 0
    while True:
        time.sleep(LOOP_INTERVAL_SEC)
        with STATE_LOCK:
            if RUNTIME_STATE["is_paused"]:
                continue

        tick += 1
        mid_prices: dict[str, float] = {}
        signals_map: dict[str, dict] = {}
        targets: dict[str, TargetPosition] = {}

        with STATE_LOCK:
            equity = float(RUNTIME_STATE["current_equity"])
            current_positions = dict(RUNTIME_STATE["positions"])

        for sym in DEMO_SYMBOLS:
            last_p = histories[sym][-1]
            # Slight oscillating drift so EMA crossovers happen naturally during demo
            drift = math.sin(tick / 7.0 + len(sym)) * 0.0018
            new_p = max(last_p * (1.0 + drift + rng.gauss(0.0, 0.0045)), 0.01)
            histories[sym].append(round(new_p, 4))
            if len(histories[sym]) > 80:
                histories[sym] = histories[sym][-80:]
            mid_prices[sym] = histories[sym][-1]

            df = pd.DataFrame({"c": histories[sym]})
            sig = strategy.latest_signal(sym, df)
            signals_map[sym] = {
                "coin": sym,
                "price": round(sig.price, 4),
                "fast_ema": round(sig.fast_ema, 4),
                "slow_ema": round(sig.slow_ema, 4),
                "direction": sig.direction,
                "target_weight": round(sig.target_weight, 4),
            }

            if sig.direction != 0 and equity > 0:
                tgt_sz = (equity * sig.target_weight) / sig.price
                targets[sym] = TargetPosition(coin=sym, target_size=tgt_sz, forecast=float(sig.direction))

        current_sizes = {c: float(p["size"]) for c, p in current_positions.items()}
        intents = exec_engine.plan_rebalances(
            current_sizes=current_sizes,
            targets=targets,
            mid_prices=mid_prices,
            spreads_pct={s: 0.0005 for s in DEMO_SYMBOLS},
            equity=equity,
        )

        # Apply simulated fills
        total_upnl = 0.0
        for intent in intents:
            coin = intent.coin
            px = mid_prices[coin]
            if intent.action == "CLOSE":
                old = current_positions.pop(coin, None)
                if old:
                    equity += (px - old["entry_price"]) * old["size"]
            else:
                old = current_positions.get(coin)
                if old:
                    equity += (px - old["entry_price"]) * old["size"]
                new_size = (old["size"] if old else 0.0) + intent.delta_size
                if abs(new_size) <= 1e-8:
                    current_positions.pop(coin, None)
                else:
                    current_positions[coin] = {
                        "coin": coin,
                        "size": round(new_size, 4),
                        "side": "LONG" if new_size > 0 else "SHORT",
                        "entry_price": round(px, 4),
                        "mark_price": round(px, 4),
                        "notional_usd": round(abs(new_size) * px, 2),
                        "unrealized_pnl": 0.0,
                    }
            push_log_event(
                "TRADE",
                coin,
                "log_rebalance_title",
                "log_rebalance_detail",
                {
                    "action": intent.action,
                    "side": intent.side,
                    "size": abs(intent.delta_size),
                    "coin": coin,
                    "notional": abs(intent.delta_notional_usd),
                    "style": intent.order_style,
                },
            )

        # Update mark-to-market unrealized PnL
        for coin, pos in current_positions.items():
            px = mid_prices.get(coin, pos["mark_price"])
            upnl = (px - pos["entry_price"]) * pos["size"]
            pos["mark_price"] = round(px, 4)
            pos["notional_usd"] = round(abs(pos["size"]) * px, 2)
            pos["unrealized_pnl"] = round(upnl, 2)
            total_upnl += upnl

        now_str = datetime.now().strftime("%H:%M:%S")
        with STATE_LOCK:
            RUNTIME_STATE["tick_count"] = tick
            RUNTIME_STATE["last_update"] = now_str
            RUNTIME_STATE["current_equity"] = round(equity, 2)
            RUNTIME_STATE["total_unrealized_pnl"] = round(total_upnl, 2)
            RUNTIME_STATE["positions"] = current_positions
            RUNTIME_STATE["signals"] = signals_map
            RUNTIME_STATE["status_key"] = "status_running"
            RUNTIME_STATE["status_params"] = {"tick": tick}
            RUNTIME_STATE["equity_curve"].append({"time": now_str, "equity": round(equity + total_upnl, 2)})


if __name__ == "__main__":
    t = threading.Thread(target=demo_worker, daemon=True)
    t.start()
    print(f"[Hyperliquid Quant Starter] Web Dashboard: http://{WEB_HOST}:{WEB_PORT}")
    uvicorn.run(web_dashboard.app, host=WEB_HOST, port=WEB_PORT, log_level="warning")
