import logging
from flask import Blueprint, jsonify, request

from dashboard.chart_service import (
    build_equity_curve,
    build_drawdown,
    build_monthly_returns_heatmap,
    build_pnl_distribution,
    build_returns_bar,
    build_kline_chart,
    build_compare_charts,
    build_risk_charts,
    _lttb_downsample,
)
from dashboard.common import MarketDataUnavailable, run_backtest, fetch_real_market_data
from dashboard.cache import chart_cache, backtest_cache
from dashboard.validators import (
    ValidationError,
    validate_int_param,
    validate_float_param,
    validate_string_param,
)
from strategy.registry import StrategyRegistry
from config.constants import TradingConstants
from dashboard.constants import finite_round

logger = logging.getLogger(__name__)

chart_bp = Blueprint("chart_v1", __name__, url_prefix="/api/v1/charts")

VALID_RETURN_FREQS = ("daily", "weekly", "monthly")


@chart_bp.errorhandler(ValidationError)
def handle_validation_error(error):
    return jsonify({"code": 400, "error": error.message, "field": error.field}), 400


def _strategy_param(default="ma_cross"):
    strategy_id = validate_string_param(
        request.args.get("strategy_id"),
        "strategy_id",
        allowed_values=StrategyRegistry.list_ids(),
        default=default,
    )
    return strategy_id


def _days_param():
    return validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)


def _capital_param():
    return validate_float_param(
        request.args.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )


def _downsample_param():
    return validate_int_param(
        request.args.get("downsample"), "downsample", min_val=0, max_val=10000, default=0
    )


def _get_backtest_result(strategy_id, days, capital):
    result = backtest_cache.get(strategy_id, days, capital)
    if result is None:
        result, _ = run_backtest(strategy_id, days, capital)
        backtest_cache.set(strategy_id, days, capital, result)
    return result


@chart_bp.route("/equity_curve")
def api_equity_curve():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    downsample = _downsample_param()

    cache_key = f"equity_curve:{strategy_id}:{days}:{capital}:{downsample}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    data = build_equity_curve(result, initial_capital=capital)

    if downsample > 0 and data["data"]["series"]:
        for s in data["data"]["series"]:
            if len(s.get("data", [])) > downsample:
                x = data["data"]["x_axis"]["data"]
                y = s["data"]
                new_x, new_y = _lttb_downsample(x, y, downsample)
                s["data"] = new_y
                if s == data["data"]["series"][0]:
                    data["data"]["x_axis"]["data"] = new_x

    chart_cache.set(cache_key, data)
    return jsonify(data)


@chart_bp.route("/drawdown")
def api_drawdown():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()

    cache_key = f"drawdown:{strategy_id}:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    response = build_drawdown(result)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/monthly_heatmap")
def api_monthly_heatmap():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()

    cache_key = f"monthly_heatmap:{strategy_id}:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    response = build_monthly_returns_heatmap(result)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/pnl_distribution")
def api_pnl_distribution():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()

    cache_key = f"pnl_distribution:{strategy_id}:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    response = build_pnl_distribution(result)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/returns")
def api_returns():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    freq = validate_string_param(
        request.args.get("freq"), "freq", allowed_values=list(VALID_RETURN_FREQS), default="daily"
    )

    cache_key = f"returns:{strategy_id}:{days}:{capital}:{freq}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    response = build_returns_bar(result, freq)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/kline")
def api_kline():
    days = validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)
    symbol = validate_string_param(
        request.args.get("symbol"), "symbol", default=TradingConstants.DEFAULT_SYMBOL
    )
    timeframe = validate_string_param(
        request.args.get("timeframe"), "timeframe",
        allowed_values=["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w"],
        default="1h",
    )

    cache_key = f"kline:{days}:{symbol}:{timeframe}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    df = fetch_real_market_data(days, symbol, timeframe)
    response = build_kline_chart(df, symbol)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/compare")
def api_compare():
    days = validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)
    capital = validate_float_param(
        request.args.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )

    cache_key = f"compare:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    charts = build_compare_charts(days, capital)
    response = {"code": 0, "data": charts, "message": "ok"}
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/risk")
def api_risk():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()

    cache_key = f"risk:{strategy_id}:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital)
    charts = build_risk_charts(result)
    response = {"code": 0, "data": charts, "message": "ok"}
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/bundle")
def api_bundle():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()

    cache_key = f"bundle:{strategy_id}:{days}:{capital}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result, df = run_backtest(strategy_id, days, capital)
    backtest_cache.set(strategy_id, days, capital, result)

    bundle = {
        "metrics": {
            "total_return_pct": round(result.total_return_pct, 2),
            "sharpe_ratio": round(result.sharpe_ratio, 2),
            "max_drawdown_pct": round(result.max_drawdown_pct, 2),
            "win_rate": round(result.win_rate, 1),
            "profit_factor": finite_round(result.profit_factor),
            "total_trades": result.total_trades,
            "initial_capital": round(result.initial_capital, 2),
            "final_capital": round(result.final_capital, 2),
        },
        "equity_curve": build_equity_curve(result, initial_capital=capital)["data"],
        "drawdown": build_drawdown(result)["data"],
        "monthly_heatmap": build_monthly_returns_heatmap(result)["data"],
        "pnl_distribution": build_pnl_distribution(result)["data"],
        "kline": build_kline_chart(df)["data"],
        "trades": [],
    }

    for t in result.trades:
        bundle["trades"].append({
            "id": len(bundle["trades"]) + 1,
            "side": t.side,
            "entry_time": str(t.entry_time),
            "exit_time": str(t.exit_time),
            "entry_price": round(t.entry_price, 2),
            "exit_price": round(t.exit_price, 2),
            "pnl": round(t.pnl, 2),
            "pnl_pct": round(t.pnl_pct, 2),
        })

    response = {"code": 0, "data": bundle, "message": "ok"}
    chart_cache.set(cache_key, response)
    return jsonify(response)
