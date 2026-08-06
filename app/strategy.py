from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Order:
    symbol: str
    side: str
    quantity: int
    order_type: str = "market"
    limit_price: float | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        self.symbol = str(self.symbol)
        self.side = self.side.lower()
        if self.side not in {"buy", "sell"}:
            raise ValueError("side must be buy or sell")
        self.quantity = int(self.quantity)
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")


@dataclass
class StrategyContext:
    cash: float
    positions: dict[str, int] = field(default_factory=dict)
    available_positions: dict[str, int] = field(default_factory=dict)
    avg_prices: dict[str, float] = field(default_factory=dict)
    equity: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def position(self, symbol: str) -> int:
        return int(self.positions.get(symbol, 0))

    def available(self, symbol: str) -> int:
        return int(self.available_positions.get(symbol, 0))


class Strategy:
    """User strategy contract. Signals are executed at the next bar open."""

    name = "Custom Strategy"
    description = ""
    execution_mode = "portfolio"

    def on_start(self, context: StrategyContext) -> None:
        pass

    def on_day(self, context: StrategyContext, timestamp, current_bars: dict[str, dict[str, Any]]) -> list[Order]:
        raise NotImplementedError

    def on_finish(self, context: StrategyContext) -> None:
        pass


class StrategyLoader:
    @staticmethod
    def from_source(source: str) -> Strategy:
        namespace: dict[str, Any] = {"Strategy": Strategy, "Order": Order, "StrategyContext": StrategyContext}
        exec(compile(source, "<strategy>", "exec"), namespace, namespace)
        factory = namespace.get("create_strategy")
        if callable(factory):
            strategy = factory()
        else:
            candidates = [value for value in namespace.values() if isinstance(value, type) and issubclass(value, Strategy) and value is not Strategy]
            if not candidates:
                raise ValueError("策略代码必须定义 Strategy 子类或 create_strategy()")
            strategy = candidates[-1]()
        if not isinstance(strategy, Strategy):
            raise TypeError("策略实例必须继承 Strategy")
        return strategy

    @staticmethod
    def from_file(path: str | Path) -> Strategy:
        return StrategyLoader.from_source(Path(path).read_text(encoding="utf-8"))


SMA_CROSS_SOURCE = '''from app.strategy import Strategy, Order\n\nclass SmaCrossStrategy(Strategy):\n    name = "双均线择时"\n\n    def __init__(self, symbol="600000", fast=5, slow=20, quantity=100):\n        self.symbol = symbol\n        self.fast = fast\n        self.slow = slow\n        self.quantity = quantity\n        self.history = []\n\n    def on_day(self, context, timestamp, current_bars):\n        bar = current_bars.get(self.symbol)\n        if not bar:\n            return []\n        self.history.append(float(bar["close"]))\n        if len(self.history) < self.slow:\n            return []\n        fast = sum(self.history[-self.fast:]) / self.fast\n        slow = sum(self.history[-self.slow:]) / self.slow\n        held = context.position(self.symbol)\n        if fast > slow and held == 0:\n            return [Order(self.symbol, "buy", self.quantity, reason="fast_ma_above_slow_ma")]\n        if fast < slow and held > 0:\n            return [Order(self.symbol, "sell", held, reason="fast_ma_below_slow_ma")]\n        return []\n\ndef create_strategy():\n    return SmaCrossStrategy()\n'''


ROTATION_SOURCE = '''from app.strategy import Strategy, Order\n\nclass MomentumRotationStrategy(Strategy):\n    name = "多标的动量轮动"\n\n    def __init__(self, lookback=20, holdings=2):\n        self.lookback = lookback\n        self.holdings = holdings\n        self.history = {}\n\n    def on_day(self, context, timestamp, current_bars):\n        for symbol, bar in current_bars.items():\n            self.history.setdefault(symbol, []).append(float(bar["close"]))\n        if any(len(values) < self.lookback + 1 for values in self.history.values()):\n            return []\n        ranked = sorted(\n            ((symbol, values[-1] / values[-self.lookback - 1] - 1) for symbol, values in self.history.items()),\n            key=lambda item: item[1], reverse=True\n        )\n        target = {symbol for symbol, _ in ranked[:self.holdings]}\n        orders = []\n        for symbol, quantity in list(context.positions.items()):\n            if quantity and symbol not in target:\n                orders.append(Order(symbol, "sell", quantity, reason="rotation_exit"))\n        equity_per_name = context.equity / max(len(target), 1)\n        for symbol in target:\n            price = current_bars[symbol]["close"]\n            desired = int(equity_per_name / price / 100) * 100\n            if desired > context.position(symbol):\n                orders.append(Order(symbol, "buy", desired - context.position(symbol), reason="rotation_entry"))\n        return orders\n\ndef create_strategy():\n    return MomentumRotationStrategy()\n'''


MACD_ZERO_SOURCE = '''from app.strategy import Strategy, Order\n\nclass MacdZeroStrategy(Strategy):\n    name = "MACD 零轴 6/13/5"\n    description = "MACD 柱值大于 0 买入，小于 0 卖出；短周期 6、长周期 13、信号周期 5"\n    execution_mode = "per_symbol"\n\n    def __init__(self, short_period=6, long_period=13, signal_period=5):\n        self.short_period = short_period\n        self.long_period = long_period\n        self.signal_period = signal_period\n        self.state = {}\n\n    def _macd(self, symbol, close):\n        state = self.state.get(symbol)\n        if state is None:\n            state = {"short": close, "long": close, "signal": 0.0}\n            self.state[symbol] = state\n            return 0.0\n        short_alpha = 2.0 / (self.short_period + 1)\n        long_alpha = 2.0 / (self.long_period + 1)\n        signal_alpha = 2.0 / (self.signal_period + 1)\n        state["short"] = close * short_alpha + state["short"] * (1 - short_alpha)\n        state["long"] = close * long_alpha + state["long"] * (1 - long_alpha)\n        dif = state["short"] - state["long"]\n        state["signal"] = dif * signal_alpha + state["signal"] * (1 - signal_alpha)\n        return 2 * (dif - state["signal"])\n\n    def on_day(self, context, timestamp, current_bars):\n        orders = []\n        for symbol, bar in current_bars.items():\n            close = float(bar["close"])\n            macd = self._macd(symbol, close)\n            held = context.position(symbol)\n            if macd > 0 and held == 0:\n                quantity = int(context.cash / max(close, 1e-9) / 100) * 100\n                if quantity > 0:\n                    orders.append(Order(symbol, "buy", quantity, reason="macd_above_zero"))\n            elif macd < 0 and held > 0:\n                orders.append(Order(symbol, "sell", held, reason="macd_below_zero"))\n        return orders\n\ndef create_strategy():\n    return MacdZeroStrategy()\n'''
