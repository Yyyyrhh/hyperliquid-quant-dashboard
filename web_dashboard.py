"""FastAPI dashboard backend with live hot-swappable i18n (English default / zh-CN)."""

from __future__ import annotations

import os
from typing import Optional
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from config import (
    RUNTIME_STATE,
    STATE_LOCK,
    SUPPORTED_LANGS,
    WEB_TOKEN,
    get_lang,
    push_log_event,
    set_lang,
)
from i18n import lang_display_name, t

app = FastAPI(title="Hyperliquid Quant Starter Dashboard")


class LangPayload(BaseModel):
    lang: str


class ActionPayload(BaseModel):
    coin: str


def verify_token(x_token: Optional[str], lang: str) -> None:
    if x_token != WEB_TOKEN:
        raise HTTPException(status_code=401, detail=t("err_bad_token", lang))


def _render_logs(lang: str) -> list[dict]:
    with STATE_LOCK:
        raw_logs = list(RUNTIME_STATE["logs"])
    rendered = []
    for item in raw_logs:
        params = item.get("params", {})
        rendered.append(
            {
                "time": item["time"],
                "level": item["level"],
                "tag": item["tag"],
                "title": t(item["title_key"], lang, **params),
                "detail": t(item["detail_key"], lang, **params) if item.get("detail_key") else "",
            }
        )
    return rendered


@app.get("/api/lang")
def api_get_lang():
    lang = get_lang()
    return {"lang": lang, "supported": list(SUPPORTED_LANGS)}


@app.post("/api/lang")
def api_set_lang(payload: LangPayload):
    if payload.lang not in SUPPORTED_LANGS:
        raise HTTPException(status_code=400, detail=t("err_bad_lang", get_lang()))
    new_lang = set_lang(payload.lang)
    push_log_event(
        "INFO",
        "I18N",
        "log_lang_title",
        "log_lang_detail",
        {"lang_name": lang_display_name(new_lang, new_lang)},
    )
    return {"ok": True, "lang": new_lang}


@app.get("/api/state")
def api_get_state():
    lang = get_lang()
    with STATE_LOCK:
        status_text = t(
            RUNTIME_STATE["status_key"],
            lang,
            **RUNTIME_STATE.get("status_params", {}),
        )
        start_eq = float(RUNTIME_STATE["start_equity"])
        cur_eq = float(RUNTIME_STATE["current_equity"])
        pnl_pct = ((cur_eq - start_eq) / start_eq * 100.0) if start_eq > 0 else 0.0
        positions = list(RUNTIME_STATE["positions"].values())
        signals = list(RUNTIME_STATE["signals"].values())
        equity_curve = list(RUNTIME_STATE["equity_curve"])
        is_paused = bool(RUNTIME_STATE["is_paused"])
        last_update = str(RUNTIME_STATE["last_update"])
        tick_count = int(RUNTIME_STATE["tick_count"])
        total_upnl = float(RUNTIME_STATE["total_unrealized_pnl"])
        strategy_name = str(RUNTIME_STATE.get("strategy_name", "CustomStrategy"))

    return {
        "lang": lang,
        "app_title": t("app_title", lang),
        "app_subtitle": t("app_subtitle", lang),
        "mode_badge": t("mode_badge", lang),
        "strategy_name": strategy_name,
        "is_paused": is_paused,
        "status_text": status_text,
        "last_update": last_update,
        "tick_count": tick_count,
        "start_equity": round(start_eq, 2),
        "current_equity": round(cur_eq, 2),
        "pnl_usd": round(cur_eq - start_eq, 2),
        "pnl_pct": round(pnl_pct, 2),
        "total_unrealized_pnl": round(total_upnl, 2),
        "positions": positions,
        "signals": signals,
        "equity_curve": equity_curve,
        "logs": _render_logs(lang),
    }


@app.post("/api/toggle_pause")
def api_toggle_pause(x_token: Optional[str] = Header(default=None)):
    lang = get_lang()
    verify_token(x_token, lang)
    with STATE_LOCK:
        paused = not RUNTIME_STATE["is_paused"]
        RUNTIME_STATE["is_paused"] = paused
        if paused:
            RUNTIME_STATE["status_key"] = "status_paused"
            RUNTIME_STATE["status_params"] = {}
        else:
            RUNTIME_STATE["status_key"] = "status_running"
            RUNTIME_STATE["status_params"] = {"tick": RUNTIME_STATE["tick_count"]}
    push_log_event(
        "WARN" if paused else "INFO",
        "SYS",
        "log_paused_title" if paused else "log_resumed_title",
        "log_paused_detail" if paused else "log_resumed_detail",
    )
    return {"ok": True, "is_paused": paused}


@app.post("/api/close_position")
def api_close_position(payload: ActionPayload, x_token: Optional[str] = Header(default=None)):
    lang = get_lang()
    verify_token(x_token, lang)
    coin = payload.coin.upper().strip()
    with STATE_LOCK:
        if coin not in RUNTIME_STATE["positions"]:
            raise HTTPException(status_code=404, detail=t("err_no_pos", lang, coin=coin))
        RUNTIME_STATE["positions"].pop(coin, None)
        RUNTIME_STATE["pending_closes"].append(coin)
    push_log_event(
        "INFO",
        coin,
        "log_manual_close_title",
        "log_manual_close_detail",
        {"coin": coin},
    )
    return {"ok": True, "coin": coin}


@app.get("/", response_class=HTMLResponse)
def index():
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_ui", "index.html")
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())
