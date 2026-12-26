"""Causal Data Hygiene Layer: zero look-ahead alignment, anomaly & gap filtering."""

from __future__ import annotations

import numpy as np
import pandas as pd

from config import DataHygieneConfig


def normalize_ohlcv_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize column names from REST feeds (o/h/l/c/v) or standard OHLCV frames."""
    out = df.copy()
    rename_map = {
        "open": "o",
        "high": "h",
        "low": "l",
        "close": "c",
        "volume": "v",
    }
    for src, dst in rename_map.items():
        if src in out.columns and dst not in out.columns:
            out[dst] = out[src]
    return out


def sanitize_ohlcv(
    df: pd.DataFrame,
    step_sec: int,
    cfg: DataHygieneConfig | None = None,
) -> tuple[pd.DataFrame, dict[str, int | bool]]:
    """
    Strictly causal OHLCV sanitizer:
    1. Enforces monotonic ascending `close_ts` and deduplicates repeated bars.
    2. Drops non-positive prices, inverted OHLC bars, and zero-volume bars.
    3. Detects feed disconnect gaps (> max_gap_bars * step_sec).
    4. Produces a causally MAD-winsorized return & close series (`c_clean`) for feature
       estimation without altering true tradable execution prices (`o`, `h`, `l`, `c`).
    """
    cfg = cfg or DataHygieneConfig()
    stats: dict[str, int | bool] = {
        "raw_rows": 0,
        "dropped_invalid": 0,
        "zero_vol_bars": 0,
        "winsorized_bars": 0,
        "gap_count": 0,
        "has_recent_gap": False,
    }
    if df is None or df.empty:
        return pd.DataFrame(), stats

    work = normalize_ohlcv_columns(df)
    stats["raw_rows"] = len(work)

    if "close_ts" not in work.columns:
        if "date" in work.columns:
            ts = pd.to_datetime(work["date"], utc=True)
            work["open_ts"] = (ts - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()
            work["close_ts"] = work["open_ts"] + float(step_sec)
        else:
            raise ValueError("OHLCV DataFrame must contain `close_ts` or `date` column.")

    for col in ("o", "h", "l", "c", "v", "close_ts"):
        work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.dropna(subset=["o", "h", "l", "c", "v", "close_ts"])
    work = work.sort_values("close_ts").drop_duplicates(subset=["close_ts"], keep="last").reset_index(drop=True)

    # Filter non-positive prices & OHLC structural anomalies
    valid_px = (work["o"] > 0) & (work["h"] > 0) & (work["l"] > 0) & (work["c"] > 0)
    valid_ohlc = (
        (work["h"] >= work[["o", "c"]].max(axis=1) * 0.999999)
        & (work["l"] <= work[["o", "c"]].min(axis=1) * 1.000001)
        & (work["h"] >= work["l"])
    )
    zero_vol = work["v"] <= 0
    stats["zero_vol_bars"] = int(zero_vol.sum())
    keep_mask = valid_px & valid_ohlc & (~zero_vol)
    stats["dropped_invalid"] = int((~keep_mask).sum())
    work = work.loc[keep_mask].reset_index(drop=True)

    if len(work) < 5:
        return work, stats

    # Detect disconnect gaps
    ts_diff = work["close_ts"].diff()
    gap_mask = ts_diff > (float(step_sec) * cfg.max_gap_bars * 1.05)
    stats["gap_count"] = int(gap_mask.sum())
    stats["has_recent_gap"] = bool(gap_mask.iloc[-3:].any()) if len(gap_mask) >= 3 else False
    work["is_post_gap"] = gap_mask.fillna(False)

    # Causal rolling MAD winsorization on log returns (for robust indicator estimation)
    raw_ret = np.log(work["c"] / work["c"].shift(1)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    med = raw_ret.shift(1).rolling(cfg.mad_window, min_periods=15).median()
    mad = (raw_ret.shift(1) - med).abs().rolling(cfg.mad_window, min_periods=15).median()
    scale = (1.4826 * mad).clip(lower=1e-4)
    upper = med + cfg.mad_clip_mult * scale
    lower = med - cfg.mad_clip_mult * scale

    clipped_ret = raw_ret.where(med.isna(), raw_ret.clip(lower=lower, upper=upper))
    stats["winsorized_bars"] = int(((clipped_ret - raw_ret).abs() > 1e-12).sum())
    work["ret_raw"] = raw_ret
    work["ret_clean"] = clipped_ret
    work["c_clean"] = work["c"].iloc[0] * np.exp(clipped_ret.cumsum())
    return work, stats


def align_higher_timeframe_causal(
    df_base: pd.DataFrame,
    df_higher: pd.DataFrame,
    cols: list[str],
    suffix: str,
) -> pd.DataFrame:
    """
    Strictly backward-only `merge_asof` on `close_ts`.
    Guarantees that at base bar close `t`, only higher-timeframe bars with
    `higher.close_ts <= t` are visible (zero look-ahead bias).
    """
    if df_base.empty or df_higher.empty:
        out = df_base.copy()
        for col in cols:
            out[f"{col}{suffix}"] = np.nan
        return out

    left = df_base.sort_values("close_ts").reset_index(drop=True)
    right = df_higher[["close_ts", *cols]].sort_values("close_ts").drop_duplicates("close_ts", keep="last")
    rename_cols = {c: f"{c}{suffix}" for c in cols}
    right = right.rename(columns=rename_cols)
    return pd.merge_asof(left, right, on="close_ts", direction="backward")
