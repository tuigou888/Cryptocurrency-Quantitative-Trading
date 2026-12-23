"""Performance benchmarks backed by live OKX market data.

The benchmark never synthesises candles: every measurement runs against real
OHLCV rows fetched from the configured public exchange (OKX by default).
"""

import time

import numpy as np
import pandas as pd

from strategy.ma_cross import MACrossStrategy
from backtest.engine import BacktestEngine
from execution.simulator import ExecutionSimulator
from risk.enhanced_manager import EnhancedRiskManager
from data.processor import VectorizedDataProcessor
from strategy.base import Signal, SignalType
from exchange.base import OrderType, OrderSide
from config.constants import TradingConstants
from dashboard.common import fetch_real_market_data


def load_reference_data(min_bars: int = 2000) -> pd.DataFrame:
    """Fetch real OKX hourly candles (paginated) for all benchmarks."""
    days = max(1, int(np.ceil(min_bars / 24)) + 1)
    df = fetch_real_market_data(days=days, timeframe="1h")
    if len(df) < min_bars:
        raise RuntimeError(
            f"OKX returned only {len(df)} candles, need at least {min_bars}"
        )
    return df.tail(min_bars).copy()


def benchmark_data_processor(data: pd.DataFrame) -> dict:
    n_bars = len(data)
    frame = data.reset_index(drop=True)

    start = time.perf_counter()
    VectorizedDataProcessor.add_indicators(frame)
    elapsed = time.perf_counter() - start

    return {
        "operation": "add_indicators",
        "n_bars": n_bars,
        "elapsed_ms": elapsed * 1000,
        "bars_per_second": n_bars / elapsed,
    }


def benchmark_backtest_engine(data: pd.DataFrame) -> dict:
    n_bars = len(data)
    strategy = MACrossStrategy(fast_period=10, slow_period=30)
    engine = BacktestEngine(strategy, data.copy(), initial_capital=10000)

    start = time.perf_counter()
    result = engine.run()
    elapsed = time.perf_counter() - start

    return {
        "operation": "backtest_engine",
        "n_bars": n_bars,
        "n_trades": len(result.trades),
        "elapsed_ms": elapsed * 1000,
        "bars_per_second": n_bars / elapsed,
    }


def benchmark_execution_simulator(data: pd.DataFrame) -> dict:
    simulator = ExecutionSimulator(exchange_id=TradingConstants.DEFAULT_EXCHANGE)
    closes = data["close"].to_numpy(dtype=float)
    n_orders = len(closes)

    start = time.perf_counter()
    for i, price in enumerate(closes):
        side = OrderSide.BUY if i % 2 == 0 else OrderSide.SELL
        simulator.simulate_order(side, OrderType.MARKET, float(price), 0.1)
    elapsed = time.perf_counter() - start

    return {
        "operation": "execution_simulator",
        "n_orders": n_orders,
        "elapsed_ms": elapsed * 1000,
        "orders_per_second": n_orders / elapsed,
    }


def benchmark_risk_manager(data: pd.DataFrame) -> dict:
    rm = EnhancedRiskManager()
    closes = data["close"].to_numpy(dtype=float)
    signals = [
        Signal(
            signal_type=SignalType.BUY if i % 2 == 0 else SignalType.SELL,
            symbol=TradingConstants.DEFAULT_SYMBOL,
            price=float(price),
            amount=0.1,
        )
        for i, price in enumerate(closes[:100])
    ]

    equity = 10000
    n_checks = 10000

    start = time.perf_counter()
    for i in range(n_checks):
        rm.check_signal(signals[i % len(signals)], equity)
    elapsed = time.perf_counter() - start

    return {
        "operation": "risk_manager_check",
        "n_checks": n_checks,
        "elapsed_ms": elapsed * 1000,
        "checks_per_second": n_checks / elapsed,
    }


def benchmark_crossover_detection(data: pd.DataFrame) -> dict:
    close = pd.Series(data["close"].to_numpy(dtype=float))
    n_points = len(close)
    fast = close.rolling(10).mean()
    slow = close.rolling(30).mean()

    start = time.perf_counter()
    VectorizedDataProcessor.detect_crossover(fast, slow)
    elapsed = time.perf_counter() - start

    return {
        "operation": "crossover_detection",
        "n_points": n_points,
        "elapsed_ms": elapsed * 1000,
        "points_per_second": n_points / elapsed,
    }


def main():
    print("=" * 70)
    print("Cryptocurrency Quantitative Trading Platform - Performance Benchmark")
    print("=" * 70)

    data = load_reference_data(2000)
    print(
        f"Using {len(data)} real OKX hourly candles "
        f"({data.index[0]} ~ {data.index[-1]})\n"
    )

    benchmarks = [
        ("Data Processor", benchmark_data_processor(data)),
        ("Backtest Engine", benchmark_backtest_engine(data)),
        ("Execution Simulator", benchmark_execution_simulator(data)),
        ("Risk Manager (10000 checks)", benchmark_risk_manager(data)),
        ("Crossover Detection", benchmark_crossover_detection(data)),
    ]

    print(f"\n{'Component':<35} {'Operation':<25} {'Time (ms)':<12} {'Rate':<20}")
    print("-" * 70)

    for name, result in benchmarks:
        if "n_bars" in result:
            rate = f"{result['bars_per_second']:.0f} bars/sec"
        elif "n_orders" in result:
            rate = f"{result['orders_per_second']:.0f} orders/sec"
        elif "n_checks" in result:
            rate = f"{result['checks_per_second']:.0f} checks/sec"
        elif "n_points" in result:
            rate = f"{result['points_per_second']:.0f} points/sec"
        else:
            rate = "N/A"

        print(f"{name:<35} {result['operation']:<25} {result['elapsed_ms']:<12.2f} {rate:<20}")

    print("-" * 70)
    print("\nBenchmark completed successfully!")


if __name__ == "__main__":
    main()
