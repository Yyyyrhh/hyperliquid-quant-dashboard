"""Minimal pluggable Strategy interface and dynamic loader."""

from __future__ import annotations

import importlib
import importlib.util
import inspect
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TYPE_CHECKING

from execution import TargetPosition

if TYPE_CHECKING:
    import pandas as pd


@dataclass(frozen=True)
class StrategyContext:
    """Runtime snapshot passed to a strategy on every decision bar/tick."""

    equity: float
    current_sizes: dict[str, float]
    prices: dict[str, float]
    timestamp: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StrategySignal:
    """
    Generic dashboard- and logger-friendly signal record returned by any strategy.

    Unlike strategy-specific fields (e.g., fast_ema/slow_ema), `metrics` holds
    arbitrary key/value numbers or short strings that the Web UI renders dynamically.
    """

    coin: str
    direction: int                      # +1 long, -1 short, 0 flat
    target_weight: float
    price: float
    forecast: float = 0.0
    hard_sl_pct: float = 0.02
    metrics: dict[str, Any] = field(default_factory=dict)


class BaseStrategy(ABC):
    """
    Contract every custom strategy implements to plug directly into both
    `run_demo.py` and `backtest_demo.py`.

    Input:
        bars: dict mapping symbol -> sanitized/raw OHLCV DataFrame containing
              columns `open_ts`, `close_ts`, `o`, `h`, `l`, `c`, `v`
              (and `c_clean` when passed through `data_hygiene.sanitize_ohlcv`).
        ctx:  StrategyContext containing current equity, positions, and mid prices.

    Output:
        targets: dict[symbol, TargetPosition] fed into `ExecutionEngine`.
        signals: dict[symbol, StrategySignal] rendered by the dashboard/logs.
    """

    name: str = ""

    @property
    def strategy_name(self) -> str:
        return self.name or self.__class__.__name__

    @abstractmethod
    def on_bars(
        self,
        bars: dict[str, "pd.DataFrame"],
        ctx: StrategyContext,
    ) -> tuple[dict[str, TargetPosition], dict[str, StrategySignal]]:
        """Compute target positions and generic signal diagnostics for the current step."""
        raise NotImplementedError


def _find_strategy_class(module: Any, class_name: str | None) -> type[BaseStrategy]:
    if class_name:
        cls = getattr(module, class_name, None)
        if cls is None:
            raise ValueError(f"Strategy class '{class_name}' not found in module '{module.__name__}'.")
        if not (inspect.isclass(cls) and issubclass(cls, BaseStrategy) and cls is not BaseStrategy):
            raise TypeError(f"'{class_name}' must be a concrete subclass of BaseStrategy.")
        return cls

    candidates = [
        obj
        for _, obj in inspect.getmembers(module, inspect.isclass)
        if issubclass(obj, BaseStrategy) and obj is not BaseStrategy and not inspect.isabstract(obj)
    ]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError(f"No BaseStrategy subclass found in module '{module.__name__}'.")
    names = ", ".join(c.__name__ for c in candidates)
    raise ValueError(
        f"Multiple BaseStrategy subclasses found in '{module.__name__}' ({names}). "
        f"Specify one explicitly with '<module>:<ClassName>'."
    )


def load_strategy(spec: str, **kwargs: Any) -> BaseStrategy:
    """
    Dynamically load and instantiate a BaseStrategy subclass.

    Supported formats:
    - "demo_strategy:EmaCrossoverStrategy"   (module:class)
    - "demo_strategy"                        (auto-detect single subclass)
    - "path/to/my_strategy.py:MyStrategy"    (file path:class)
    - "path/to/my_strategy.py"               (file path, auto-detect single subclass)
    """
    raw = (spec or "").strip()
    if not raw:
        raise ValueError("Strategy spec must not be empty.")

    # Handle Windows drive paths (e.g., C:\path\strat.py:MyClass) cleanly
    if raw.endswith(".py") or (".py:" in raw):
        if ".py:" in raw:
            file_part, class_name = raw.rsplit(":", 1)
        else:
            file_part, class_name = raw, None
        path = Path(file_part).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Strategy file not found: {path}")
        mod_name = f"_user_strategy_{path.stem}"
        module_spec = importlib.util.spec_from_file_location(mod_name, path)
        if module_spec is None or module_spec.loader is None:
            raise ImportError(f"Could not create module spec for {path}")
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
    else:
        if ":" in raw:
            mod_name, class_name = raw.split(":", 1)
        else:
            mod_name, class_name = raw, None
        module = importlib.import_module(mod_name)

    cls = _find_strategy_class(module, class_name)
    return cls(**kwargs)
