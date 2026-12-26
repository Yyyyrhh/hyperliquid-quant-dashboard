"""Entry point: runs mock simulation loop + pluggable strategy + FastAPI Web UI."""

from __future__ import annotations

import argparse
import threading
import time
from datetime import datetime

import uvicorn

from config import (
    DEMO_EQUITY,
    DEMO_SYMBOLS,
    ExecutionConfig,
    LOOP_INTERVAL_SEC,
    PortfolioLimits,
    RUNTIME_STATE,
    STATE_LOCK,
    STRATEGY_SPEC,
    WEB_HOST,
    WEB_PORT,
    push_log_event,
)
from data_hygiene import sanitize_ohlcv
from exchange_adapter import MockExchangeAdapter
from execution import ExecutionEngine
from strategy_base import BaseStrategy, StrategyContext, load_strategy
import web_dashboard


def demo_worker(
    strategy: BaseStrategy,
    symbols: tuple[str, ...],
    interval_sec: float,
    step_sec: int = 3600,
) -> None:
    """Simulated market loop using full OHLCV bars — zero exchange keys required."""
    adapter = MockExchangeAdapter(symbols=symbols, initial_equity=DEMO_EQUITY, step_sec=step_sec)
    exec_engine = ExecutionEngine(ExecutionConfig(), PortfolioLimits())

    push_log_event(
        "INFO",
        "SYS",
        "log_startup_title",
        "log_startup_detail",
        {"strategy": strategy.strategy_name},
    )
    with STATE_LOCK:
        RUNTIME_STATE["strategy_name"] = strategy.strategy_name
        RUNTIME_STATE["status_key"] = "status_running"
        RUNTIME_STATE["status_params"] = {"tick": 0}
        RUNTIME_STATE["equity_curve"].append(
            {"time": datetime.now().strftime("%H:%M:%S"), "equity": DEMO_EQUITY}
        )

    while True:
        time.sleep(interval_sec)
        with STATE_LOCK:
            if RUNTIME_STATE["is_paused"]:
                continue
            pending = list(RUNTIME_STATE["pending_closes"])
            RUNTIME_STATE["pending_closes"].clear()

        for coin in pending:
            adapter.positions.pop(coin, None)

        tick = adapter.step_market()
        mid_prices, spreads_pct = adapter.fetch_bbo(symbols)
        equity, current_sizes = adapter.fetch_account_state()

        # Fetch complete OHLCV frames and sanitize causally before passing to strategy
        bars = {}
        for sym in symbols:
            raw_df = adapter.fetch_ohlcv(sym, interval="1h", limit=80)
            clean_df, _ = sanitize_ohlcv(raw_df, step_sec=step_sec)
            if not clean_df.empty:
                bars[sym] = clean_df

        ctx = StrategyContext(
            equity=equity,
            current_sizes=current_sizes,
            prices=mid_prices,
            timestamp=time.time(),
        )
        targets, strat_signals = strategy.on_bars(bars, ctx)

        signals_map: dict[str, dict] = {}
        for sym, sig in strat_signals.items():
            signals_map[sym] = {
                "coin": sig.coin,
                "price": round(sig.price, 4),
                "direction": sig.direction,
                "target_weight": round(sig.target_weight, 4),
                "metrics": sig.metrics,
            }

        intents = exec_engine.plan_rebalances(
            current_sizes=current_sizes,
            targets=targets,
            mid_prices=mid_prices,
            spreads_pct=spreads_pct,
            equity=equity,
        )

        results = adapter.execute_intents(intents)
        for intent, res in zip(intents, results):
            if res.status == "FILLED":
                push_log_event(
                    "TRADE",
                    intent.coin,
                    "log_rebalance_title",
                    "log_rebalance_detail",
                    {
                        "action": intent.action,
                        "side": intent.side,
                        "size": abs(intent.delta_size),
                        "coin": intent.coin,
                        "notional": abs(intent.delta_notional_usd),
                        "style": intent.order_style,
                    },
                )

        total_upnl = adapter.mark_to_market()
        equity, _ = adapter.fetch_account_state()
        now_str = datetime.now().strftime("%H:%M:%S")
        with STATE_LOCK:
            RUNTIME_STATE["tick_count"] = tick
            RUNTIME_STATE["last_update"] = now_str
            RUNTIME_STATE["current_equity"] = round(equity, 2)
            RUNTIME_STATE["total_unrealized_pnl"] = round(total_upnl, 2)
            RUNTIME_STATE["positions"] = {k: dict(v) for k, v in adapter.positions.items()}
            RUNTIME_STATE["signals"] = signals_map
            RUNTIME_STATE["status_key"] = "status_running"
            RUNTIME_STATE["status_params"] = {"tick": tick}
            RUNTIME_STATE["equity_curve"].append(
                {"time": now_str, "equity": round(equity + total_upnl, 2)}
            )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Hyperliquid Quant Starter demo loop + Web UI.")
    parser.add_argument(
        "--strategy",
        default=STRATEGY_SPEC,
        help="Strategy spec: module:Class or path/to/file.py:Class (env: STRATEGY_SPEC).",
    )
    parser.add_argument(
        "--symbols",
        default=",".join(DEMO_SYMBOLS),
        help="Comma-separated symbols (env: SYMBOLS).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=LOOP_INTERVAL_SEC,
        help="Loop interval in seconds (env: LOOP_INTERVAL_SEC).",
    )
    parser.add_argument("--host", default=WEB_HOST, help="Dashboard bind host.")
    parser.add_argument("--port", type=int, default=WEB_PORT, help="Dashboard bind port.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    symbols = tuple(s.strip().upper() for s in args.symbols.split(",") if s.strip())
    strategy = load_strategy(args.strategy)

    t = threading.Thread(
        target=demo_worker,
        args=(strategy, symbols, args.interval),
        daemon=True,
    )
    t.start()
    print(
        f"[Hyperliquid Quant Starter] Strategy: {strategy.strategy_name} "
        f"| Symbols: {', '.join(symbols)} | Dashboard: http://{args.host}:{args.port}"
    )
    uvicorn.run(web_dashboard.app, host=args.host, port=args.port, log_level="warning")
