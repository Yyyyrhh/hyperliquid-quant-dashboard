# Hyperliquid Quant Starter

**English** | [简体中文](./README.zh-CN.md)

An open-source, cross-platform, **pluggable** quantitative trading starter kit featuring:

- **Plug-and-Play Strategy Interface (`strategy_base.py`)**: Implement a single `BaseStrategy.on_bars(bars, ctx)` method returning `dict[str, TargetPosition]` and generic `StrategySignal` metrics — load any strategy dynamically via `--strategy` or `STRATEGY_SPEC`.
- **Strictly Causal Data Hygiene (`data_hygiene.py`)**: Backward-only higher-timeframe alignment (`merge_asof` on `close_ts`), disconnect gap detection, and rolling MAD return winsorization with zero look-ahead bias.
- **Decoupled Execution Engine (`execution.py`)**: Clean `TargetPosition` → `OrderIntent` diffing, no-trade deadband to prevent fee-burning micro-rebalances, spread-aware maker/taker routing, and a conservative square-root market-impact friction model.
- **Pluggable Exchange Adapter (`exchange_adapter.py`)**: Clean `ExchangeAdapter` boundary separating strategy/intent generation from venue I/O. Ships with `MockExchangeAdapter` (full OHLCV bars, zero keys) and `HyperliquidAdapterSkeleton` (ready to wire `hyperliquid-python-sdk` for live trading).
- **Multi-Symbol Backtest Runner (`backtest_demo.py`)**: Load your own `.csv` or `.parquet` OHLCV file/directory (single- or multi-symbol), or omit `--data` to run on synthetic data with injected spikes and gaps.
- **Live Bilingual Web Dashboard (`web_dashboard.py`, `web_ui/index.html`)**: FastAPI monitoring UI defaulting to **English** with **Simplified Chinese (`zh-CN`)** built in. Renders arbitrary strategy `metrics` dynamically and supports **hot language switching** without restarting.
- **Cross-Platform One-Click Deployment**: `Dockerfile`, `docker-compose.yml`, `start.sh` (Linux/macOS), and `start.bat` (Windows).

> **Disclaimer**: This repository is strictly for educational, research, and engineering reference. It runs in **Mock Demo Mode** using simulated data and requires no exchange API keys. Nothing here constitutes financial advice.

---

## Project Structure

```text
hyperliquid-quant-starter/
├── config.py             # Shared config, STRATEGY_SPEC, SYMBOLS, and runtime state
├── i18n.py               # Hot-swappable localization catalog (en / zh-CN)
├── strategy_base.py      # Minimal BaseStrategy contract + dynamic loader
├── data_hygiene.py       # Causal OHLCV sanitizer & higher-TF aligner
├── execution.py          # Decoupled rebalance diff, deadband & friction model
├── exchange_adapter.py   # ExchangeAdapter ABC, MockExchangeAdapter & Hyperliquid stub
├── demo_strategy.py      # Reference EMA crossover strategy (inherits BaseStrategy)
├── backtest_demo.py      # Multi-symbol causal backtest runner (CSV/Parquet or synthetic)
├── web_dashboard.py      # FastAPI dashboard backend (/api/state, /api/lang, controls)
├── web_ui/index.html     # Dark-mode dashboard with generic metrics & EN | 中文 toggle
├── run_demo.py           # Mock simulation loop + Web UI entry point (:8090)
├── Dockerfile
├── docker-compose.yml
├── start.sh              # Linux / macOS one-click launcher
├── start.bat             # Windows one-click launcher (CRLF ASCII)
├── requirements.txt
└── .env.example
```

---

## Drop In Your Own Strategy (1 Minute)

Create any file, e.g. `my_strategy.py`, inheriting from `BaseStrategy`:

```python
import pandas as pd
from execution import TargetPosition
from strategy_base import BaseStrategy, StrategyContext, StrategySignal


class MyRsiStrategy(BaseStrategy):
    def on_bars(
        self,
        bars: dict[str, pd.DataFrame],
        ctx: StrategyContext,
    ) -> tuple[dict[str, TargetPosition], dict[str, StrategySignal]]:
        targets, signals = {}, {}
        for coin, df in bars.items():
            # Full OHLCV columns are guaranteed: open_ts, close_ts, o, h, l, c, v (and c_clean)
            close = df["c_clean"] if "c_clean" in df.columns else df["c"]
            delta = close.diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = (-delta.clip(upper=0)).rolling(14).mean().replace(0, 1e-9)
            rsi = float((100 - 100 / (1 + gain / loss)).iloc[-1])

            direction = 1 if rsi < 30 else (-1 if rsi > 70 else 0)
            weight = direction * 0.20
            px = ctx.prices.get(coin, float(df["c"].iloc[-1]))

            signals[coin] = StrategySignal(
                coin=coin,
                direction=direction,
                target_weight=weight,
                price=px,
                metrics={"rsi14": round(rsi, 2)},
            )
            if direction != 0 and ctx.equity > 0 and px > 0:
                targets[coin] = TargetPosition(coin=coin, target_size=(ctx.equity * weight) / px)

        return targets, signals
```

Run it immediately in **both** the live mock dashboard and the backtester:

```bash
# Live mock demo + Web dashboard
python run_demo.py --strategy my_strategy.py:MyRsiStrategy --symbols BTC,ETH,SOL

# Or set STRATEGY_SPEC=my_strategy.py:MyRsiStrategy in .env
```

`load_strategy()` supports `module:Class`, `module` (single subclass auto-detect), `path/to/file.py:Class`, and `path/to/file.py`.

---

## Multi-Symbol Backtesting (CSV / Parquet / Synthetic)

```bash
# Offline synthetic multi-symbol demo (default)
python backtest_demo.py

# Single CSV/Parquet file (auto-splits if a `symbol` or `coin` column exists)
python backtest_demo.py --strategy my_strategy.py:MyRsiStrategy --data ./data/btc_1h.csv

# Directory of <SYMBOL>.csv / <SYMBOL>.parquet files
python backtest_demo.py --strategy my_strategy.py:MyRsiStrategy --data ./data/ohlcv_dir --symbols BTC,ETH,SOL
```

Required columns: `open_ts` (optional), `close_ts` (or `date`), `o`/`open`, `h`/`high`, `l`/`low`, `c`/`close`, `v`/`volume`.
The backtest slices strictly up to the previous closed bar before calling `strategy.on_bars(...)` and computes rolling realized volatility causally for the market-impact friction model.

---

## Wiring Live Trading (`exchange_adapter.py`)

`ExecutionEngine` only produces `OrderIntent` objects — it never sends orders directly. To go live on Hyperliquid:

1. Install optional SDK dependencies:
   ```bash
   pip install hyperliquid-python-sdk eth-account
   ```
2. Implement the methods in `HyperliquidAdapterSkeleton` inside [exchange_adapter.py](exchange_adapter.py):
   - `fetch_ohlcv`, `fetch_bbo`, `fetch_account_state`
   - `execute_intents`, `cancel_all`, `reconcile`
3. Replace `MockExchangeAdapter` with your concrete adapter in the worker loop.

---

## Quick Start (Mock Demo + Dashboard)

### Option 1: Docker Compose (Recommended)

```bash
cp .env.example .env
docker compose up -d --build
```

### Option 2: Linux / macOS

```bash
chmod +x start.sh
./start.sh
```

### Option 3: Windows

Double-click `start.bat` (requires Python 3.10+ with `Add Python to PATH` checked).

Open your browser at: **http://127.0.0.1:8090**

- Click **`EN` / `中文`** in the header at any time to hot-swap both the Web UI and backend status/log messages **without restarting**.
- Enter `WEB_DASHBOARD_TOKEN` (default `CHANGE_ME_DEMO_TOKEN` in `.env`) to test Pause/Resume or manual position close.

---

## Hot-Swappable i18n Architecture

Backend workers push **language-neutral event keys** (`title_key`, `detail_key`, `params`) into `RUNTIME_STATE["logs"]` via `push_log_event(...)`. Whenever `POST /api/lang` switches between `en` and `zh-CN`, `GET /api/state` immediately re-renders statuses and historical log items on the fly — zero restarts, zero lost state.

---

## Need More? (Open Core)

This open-source starter contains the pluggable strategy contract, causal data hygiene, execution skeleton, exchange adapter interface, deployment templates, and bilingual dashboard.

- **Custom exchange integrations** (Hyperliquid / Binance / OKX / Bybit), custom strategy development, or production dashboards: feel free to reach out.
- **Full private V8 multi-factor quantitative engine** (private GitHub repository with Read access): available upon inquiry.

---

## License

MIT — see [LICENSE](LICENSE).
