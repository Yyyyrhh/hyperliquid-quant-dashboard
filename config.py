"""Configuration and shared runtime state for Hyperliquid Quant Starter."""

from __future__ import annotations

import os
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

SUPPORTED_LANGS = ("en", "zh-CN")
DEFAULT_LANG = os.getenv("APP_LANG", "en")
if DEFAULT_LANG not in SUPPORTED_LANGS:
    DEFAULT_LANG = "en"

WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("WEB_PORT", "8090"))
WEB_TOKEN = os.getenv("WEB_DASHBOARD_TOKEN", "CHANGE_ME_DEMO_TOKEN")
DEMO_EQUITY = float(os.getenv("DEMO_EQUITY", "10000.0"))
DEMO_SYMBOLS = tuple(
    s.strip().upper()
    for s in os.getenv("SYMBOLS", "BTC,ETH,SOL,ARB").split(",")
    if s.strip()
)
LOOP_INTERVAL_SEC = float(os.getenv("LOOP_INTERVAL_SEC", "3.0"))
STRATEGY_SPEC = os.getenv("STRATEGY_SPEC", "demo_strategy:EmaCrossoverStrategy")


@dataclass(frozen=True)
class DataHygieneConfig:
    """Parameters for strictly causal OHLCV cleaning and gap detection."""

    mad_window: int = 60
    mad_clip_mult: float = 5.0
    max_gap_bars: int = 3


@dataclass(frozen=True)
class ExecutionConfig:
    """Parameters for decoupled rebalance diffing and friction modeling."""

    deadband_weight_ratio: float = 0.15
    deadband_abs_weight: float = 0.03
    max_spread_pct: float = 0.0020
    default_half_spread: float = 0.00025
    maker_fee_rate: float = 0.00015
    taker_fee_rate: float = 0.00045
    slippage_vol_k: float = 0.50


@dataclass(frozen=True)
class PortfolioLimits:
    """Minimal sizing limits used by the execution engine skeleton."""

    min_order_notional_usd: float = 25.0


STATE_LOCK = threading.Lock()

RUNTIME_STATE: dict = {
    "lang": DEFAULT_LANG,
    "is_paused": False,
    "mode": "DEMO_MOCK",
    "strategy_name": "EmaCrossoverStrategy",
    "status_key": "status_running",
    "status_params": {},
    "last_update": "--",
    "tick_count": 0,
    "start_equity": DEMO_EQUITY,
    "current_equity": DEMO_EQUITY,
    "total_unrealized_pnl": 0.0,
    "positions": {},       # coin -> dict
    "signals": {},         # coin -> generic dict {coin, price, direction, target_weight, metrics}
    "pending_closes": deque(),
    "equity_curve": deque(maxlen=120),
    "logs": deque(maxlen=120),
}


def get_lang() -> str:
    with STATE_LOCK:
        lang = str(RUNTIME_STATE.get("lang", DEFAULT_LANG))
        return lang if lang in SUPPORTED_LANGS else "en"


def set_lang(lang: str) -> str:
    normalized = "zh-CN" if str(lang).lower().startswith("zh") else "en"
    with STATE_LOCK:
        RUNTIME_STATE["lang"] = normalized
    return normalized


def push_log_event(
    level: str,
    tag: str,
    title_key: str,
    detail_key: str = "",
    params: dict | None = None,
) -> None:
    """Store language-neutral log events so the UI can hot-swap language without restarting."""
    ts = datetime.now().strftime("%H:%M:%S")
    with STATE_LOCK:
        RUNTIME_STATE["logs"].appendleft(
            {
                "time": ts,
                "level": level,
                "tag": tag,
                "title_key": title_key,
                "detail_key": detail_key,
                "params": params or {},
            }
        )
