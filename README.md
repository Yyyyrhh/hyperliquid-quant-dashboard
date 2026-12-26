# Hyperliquid Quant Starter

**English** | [简体中文](./README.zh-CN.md)

An open-source, cross-platform quantitative trading engineering starter kit featuring:

- **Strictly Causal Data Hygiene (`data_hygiene.py`)**: Backward-only higher-timeframe alignment (`merge_asof` on `close_ts`), disconnect gap detection, and rolling MAD return winsorization with zero look-ahead bias.
- **Decoupled Execution Engine (`execution.py`)**: Clean `TargetPosition` → `OrderIntent` diffing, no-trade deadband to prevent fee-burning micro-rebalances, spread-aware maker/taker routing, and a conservative square-root market-impact friction model.
- **Educational Demo Strategy & Backtest (`demo_strategy.py`, `backtest_demo.py`)**: Minimal dual-EMA crossover example running completely offline on synthetic OHLCV bars (with injected spikes and gaps to showcase data cleaning).
- **Live Bilingual Web Dashboard (`web_dashboard.py`, `web_ui/index.html`)**: FastAPI monitoring UI defaulting to **English** with **Simplified Chinese (`zh-CN`)** built in. Switch languages **hot in real time** directly from the top navigation bar — both UI labels and existing backend event logs update instantly **without restarting the process**.
- **Cross-Platform One-Click Deployment**: `Dockerfile`, `docker-compose.yml`, `start.sh` (Linux/macOS), and `start.bat` (Windows).

> **Disclaimer**: This repository is strictly for educational, research, and engineering reference. It runs in **Mock Demo Mode** using simulated data and requires no exchange API keys. Nothing here constitutes financial advice.

---

## Project Structure

```text
hyperliquid-quant-starter/
├── config.py             # Shared config, dataclasses, and language-neutral runtime state
├── i18n.py               # Hot-swappable localization catalog (en / zh-CN)
├── data_hygiene.py       # Causal OHLCV sanitizer & higher-TF aligner
├── execution.py          # Decoupled rebalance diff, deadband & friction model
├── demo_strategy.py      # Minimal EMA crossover educational example
├── backtest_demo.py      # Offline demo backtest runner with metrics
├── web_dashboard.py      # FastAPI dashboard backend (/api/state, /api/lang, controls)
├── web_ui/index.html     # Dark-mode dashboard with EN | 中文 hot-swap toggle
├── run_demo.py           # Mock simulation loop + Web UI entry point (:8090)
├── Dockerfile
├── docker-compose.yml
├── start.sh              # Linux / macOS one-click launcher
├── start.bat             # Windows one-click launcher (CRLF ASCII)
├── requirements.txt
└── .env.example
```

---

## Quick Start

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

## Run the Offline Demo Backtest

```bash
source .venv/bin/activate   # Windows: .venv\Scripts\activate
python backtest_demo.py
```

---

## Hot-Swappable i18n Architecture

Backend workers push **language-neutral event keys** (`title_key`, `detail_key`, `params`) into `RUNTIME_STATE["logs"]` via `push_log_event(...)`. Whenever `POST /api/lang` switches between `en` and `zh-CN`, `GET /api/state` immediately re-renders statuses and historical log items on the fly — zero restarts, zero lost state.

---

## Need More? (Open Core)

This open-source starter contains the reusable data, execution, deployment, and dashboard infrastructure with a minimal EMA demo strategy.

- **Custom exchange integrations** (Hyperliquid / Binance / OKX / Bybit), custom strategy development, or production dashboards: feel free to reach out.
- **Full private V8 multi-factor quantitative engine** (private GitHub repository with Read access): available upon inquiry.

---

## License

MIT — see [LICENSE](LICENSE).
