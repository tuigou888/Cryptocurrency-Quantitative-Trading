import json
import logging
from flask import Blueprint, jsonify, request

from dashboard.auth import require_auth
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
from dashboard.common import (
    MarketDataUnavailable,
    run_backtest,
    fetch_real_market_data,
    market_data_source,
)
from dashboard.cache import chart_cache, backtest_cache
from dashboard.validators import (
    ValidationError,
    validate_int_param,
    validate_float_param,
    validate_string_param,
)
from portfolio import account_service
from portfolio.account_analytics import (
    build_account_risk,
    build_account_monthly_returns,
    resolve_account_config,
)
from strategy.params import StrategyParamError, strategy_kwargs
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


def _strategy_params(strategy_id):
    """Parse and validate optional strategy params from a JSON query param."""
    raw = request.args.get("params")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        raise ValidationError("params", "策略参数必须是合法的 JSON 对象", raw)
    if not isinstance(parsed, dict):
        raise ValidationError("params", "策略参数必须是 JSON 对象", parsed)
    try:
        return strategy_kwargs(strategy_id, parsed)
    except StrategyParamError as e:
        raise ValidationError(e.field, str(e), getattr(e, "value", None))


def _params_key(params):
    return json.dumps(params, sort_keys=True, ensure_ascii=False) if params else ""


def _get_backtest_result(strategy_id, days, capital, params=None):
    result = backtest_cache.get(strategy_id, days, capital, params=params)
    if result is None:
        result, _ = run_backtest(strategy_id, days, capital, **(params or {}))
        backtest_cache.set(strategy_id, days, capital, result, params=params)
    return result


@chart_bp.route("/equity_curve")
def api_equity_curve():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    downsample = _downsample_param()
    params = _strategy_params(strategy_id)

    cache_key = f"equity_curve:{strategy_id}:{days}:{capital}:{downsample}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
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
    params = _strategy_params(strategy_id)

    cache_key = f"drawdown:{strategy_id}:{days}:{capital}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
    response = build_drawdown(result)
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/monthly_heatmap")
def api_monthly_heatmap():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    params = _strategy_params(strategy_id)

    cache_key = f"monthly_heatmap:{strategy_id}:{days}:{capital}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
    response = build_monthly_returns_heatmap(result)
    df = fetch_real_market_data(days)
    response["data"]["source"] = market_data_source(
        df, TradingConstants.DEFAULT_SYMBOL, "1h",
    )
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/pnl_distribution")
def api_pnl_distribution():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    params = _strategy_params(strategy_id)

    cache_key = f"pnl_distribution:{strategy_id}:{days}:{capital}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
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
    params = _strategy_params(strategy_id)

    cache_key = f"returns:{strategy_id}:{days}:{capital}:{freq}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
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
    response["data"]["source"] = market_data_source(df, symbol, timeframe)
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
    params = _strategy_params(strategy_id)

    cache_key = f"risk:{strategy_id}:{days}:{capital}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
    charts = build_risk_charts(result)
    df = fetch_real_market_data(days)
    charts["source"] = market_data_source(
        df, TradingConstants.DEFAULT_SYMBOL, "1h",
    )
    response = {"code": 0, "data": charts, "message": "ok"}
    chart_cache.set(cache_key, response)
    return jsonify(response)


@chart_bp.route("/bundle")
def api_bundle():
    strategy_id = _strategy_param()
    days = _days_param()
    capital = _capital_param()
    params = _strategy_params(strategy_id)

    cache_key = f"bundle:{strategy_id}:{days}:{capital}:{_params_key(params)}"
    cached = chart_cache.get(cache_key)
    if cached:
        return jsonify(cached)

    result = _get_backtest_result(strategy_id, days, capital, params)
    df = fetch_real_market_data(days)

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
            "total_fees": round(
                sum(float(t.commission or 0) for t in result.trades), 4
            ),
        },
        "equity_curve": build_equity_curve(result, initial_capital=capital)["data"],
        "drawdown": build_drawdown(result)["data"],
        "monthly_heatmap": build_monthly_returns_heatmap(result)["data"],
        "pnl_distribution": build_pnl_distribution(result)["data"],
        "kline": build_kline_chart(df)["data"],
        "source": market_data_source(df, TradingConstants.DEFAULT_SYMBOL, "1h"),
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
            "commission": round(t.commission, 4),
        })

    response = {"code": 0, "data": bundle, "message": "ok"}
    chart_cache.set(cache_key, response)
    return jsonify(response)


def _account_config_id() -> str:
    config_id = validate_string_param(
        request.args.get("config_id"), "config_id", default="",
    )
    if config_id and resolve_account_config(config_id) is None:
        raise ValidationError("config_id", f"交易所配置不存在: {config_id}", config_id)
    return config_id


@chart_bp.route("/account_risk")
@require_auth
def api_account_risk():
    config_id = _account_config_id()
    days = validate_int_param(
        request.args.get("days"), "days", min_val=1, max_val=365, default=365,
    )
    try:
        data = build_account_risk(config_id or None, days)
    except account_service.AccountSnapshotError as e:
        return jsonify({"code": 503, "error": str(e), "message": str(e)}), 503
    return jsonify({"code": 0, "data": data, "message": "ok"})


@chart_bp.route("/account_monthly")
@require_auth
def api_account_monthly():
    config_id = _account_config_id()
    days = validate_int_param(
        request.args.get("days"), "days", min_val=1, max_val=365, default=365,
    )
    try:
        data = build_account_monthly_returns(config_id or None, days)
    except account_service.AccountSnapshotError as e:
        return jsonify({"code": 503, "error": str(e), "message": str(e)}), 503
    return jsonify({"code": 0, "data": data, "message": "ok"})
