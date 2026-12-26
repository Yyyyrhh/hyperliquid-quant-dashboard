"""Decoupled Execution Engine: rebalance diff, no-trade deadband, and friction model."""

from __future__ import annotations

import math
from dataclasses import dataclass

from config import ExecutionConfig, PortfolioLimits


@dataclass(frozen=True)
class TargetPosition:
    """Minimal target position contract passed from any strategy into ExecutionEngine."""

    coin: str
    target_size: float
    forecast: float = 0.0
    hard_sl_pct: float = 0.02


@dataclass(frozen=True)
class OrderIntent:
    coin: str
    action: str                  # "OPEN", "CLOSE", "INCREASE", "DECREASE", "FLIP"
    side: str                    # "BUY" or "SELL"
    delta_size: float            # Signed base-asset delta (+ buy, - sell)
    delta_notional_usd: float    # Signed USD delta
    target_size: float
    current_size: float
    order_style: str             # "MAKER_ALO" or "TAKER_IOC"
    hard_sl_pct: float
    reason: str


class ExecutionEngine:
    """
    Completely decoupled from strategy/alpha generation:
    1. Compares current position vs target position.
    2. Applies a no-trade deadband to avoid fee-burning micro-rebalances.
    3. Chooses spread-aware maker vs taker order style.
    4. Models transaction cost and square-root market impact for backtesting.
    """

    def __init__(
        self,
        exec_cfg: ExecutionConfig | None = None,
        limits: PortfolioLimits | None = None,
    ):
        self.exec_cfg = exec_cfg or ExecutionConfig()
        self.limits = limits or PortfolioLimits()

    def plan_rebalances(
        self,
        current_sizes: dict[str, float],
        targets: dict[str, TargetPosition],
        mid_prices: dict[str, float],
        spreads_pct: dict[str, float],
        equity: float,
        sz_decimals: dict[str, int] | None = None,
    ) -> list[OrderIntent]:
        """Compute minimal set of OrderIntents after applying deadband & spread guards."""
        intents: list[OrderIntent] = []
        if equity <= 0.0:
            return intents

        sz_map = sz_decimals or {}
        all_coins = sorted(set(current_sizes.keys()) | set(targets.keys()))

        for coin in all_coins:
            cur_sz = float(current_sizes.get(coin, 0.0))
            tgt = targets.get(coin)
            tgt_sz = float(tgt.target_size) if tgt is not None else 0.0
            mid = float(mid_prices.get(coin, 0.0))
            if mid <= 0.0:
                continue

            cur_w = (cur_sz * mid) / equity
            tgt_w = (tgt_sz * mid) / equity
            delta_w = tgt_w - cur_w
            delta_sz = tgt_sz - cur_sz
            delta_notional = delta_sz * mid

            if abs(delta_sz) <= 1e-12:
                continue

            is_full_close = (abs(cur_sz) > 1e-12) and (abs(tgt_sz) <= 1e-12)
            is_flip = (cur_sz * tgt_sz) < 0.0

            if not is_full_close and not is_flip:
                rel_threshold = max(
                    abs(tgt_w) * self.exec_cfg.deadband_weight_ratio,
                    self.exec_cfg.deadband_abs_weight,
                )
                if abs(delta_w) < rel_threshold:
                    continue
                if abs(delta_notional) < self.limits.min_order_notional_usd:
                    continue

            spread = float(spreads_pct.get(coin, self.exec_cfg.default_half_spread * 2.0))
            if (not is_full_close) and spread > self.exec_cfg.max_spread_pct:
                continue

            dec = int(sz_map.get(coin, 4))
            rounded_delta = round(delta_sz, dec)
            if abs(rounded_delta) <= 0.0:
                continue

            if is_full_close:
                action = "CLOSE"
                order_style = "MAKER_ALO" if spread >= 0.0005 else "TAKER_IOC"
                reason = "target_flat_exit"
            elif is_flip:
                action = "FLIP"
                order_style = "MAKER_ALO"
                reason = f"forecast_flip({tgt.forecast:+.2f})"
            elif abs(cur_sz) <= 1e-12:
                action = "OPEN"
                order_style = "MAKER_ALO"
                reason = f"new_target(F={tgt.forecast:+.2f},w={tgt_w:+.2f})"
            elif abs(tgt_sz) > abs(cur_sz):
                action = "INCREASE"
                order_style = "MAKER_ALO"
                reason = f"scale_up(dw={delta_w:+.2f})"
            else:
                action = "DECREASE"
                order_style = "MAKER_ALO"
                reason = f"scale_down(dw={delta_w:+.2f})"

            intents.append(
                OrderIntent(
                    coin=coin,
                    action=action,
                    side="BUY" if rounded_delta > 0 else "SELL",
                    delta_size=rounded_delta,
                    delta_notional_usd=round(rounded_delta * mid, 2),
                    target_size=tgt_sz,
                    current_size=cur_sz,
                    order_style=order_style,
                    hard_sl_pct=tgt.hard_sl_pct if tgt else 0.02,
                    reason=reason,
                )
            )
        return intents

    def estimate_trade_friction_usd(
        self,
        delta_notional_usd: float,
        realized_vol_1h: float,
        bar_dollar_volume: float,
        is_taker: bool = False,
        half_spread: float | None = None,
    ) -> float:
        """
        Transaction-cost & market-impact model:
        Cost = |Notional| * (fee_rate + half_spread_cost + k_slip * sigma_1h * sqrt(|Notional| / ADV_1h))
        """
        notional = abs(float(delta_notional_usd))
        if notional <= 0.0:
            return 0.0

        hs = self.exec_cfg.default_half_spread if half_spread is None else max(float(half_spread), 0.0)
        fee_rate = self.exec_cfg.taker_fee_rate if is_taker else self.exec_cfg.maker_fee_rate
        spread_cost = hs if is_taker else (hs * 0.35)

        adv = max(float(bar_dollar_volume), notional * 20.0, 50_000.0)
        sigma = max(float(realized_vol_1h), 0.003)
        impact_slip = self.exec_cfg.slippage_vol_k * sigma * math.sqrt(notional / adv)
        total_rate = fee_rate + spread_cost + impact_slip
        return notional * total_rate
