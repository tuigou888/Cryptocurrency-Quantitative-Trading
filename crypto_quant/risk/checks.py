"""Pure functions for stop-loss and take-profit checks.

Shared between RiskManager and EnhancedRiskManager to eliminate duplication.
"""


def check_stop_loss(entry_price: float, current_price: float, side: str, stop_loss_pct: float) -> bool:
    """Check if stop loss should be triggered."""
    if side == "long":
        loss_pct = (entry_price - current_price) / entry_price
        return loss_pct >= stop_loss_pct
    elif side == "short":
        loss_pct = (current_price - entry_price) / entry_price
        return loss_pct >= stop_loss_pct
    return False


def check_take_profit(entry_price: float, current_price: float, side: str, take_profit_pct: float) -> bool:
    """Check if take profit should be triggered."""
    if side == "long":
        profit_pct = (current_price - entry_price) / entry_price
        return profit_pct >= take_profit_pct
    elif side == "short":
        profit_pct = (entry_price - current_price) / entry_price
        return profit_pct >= take_profit_pct
    return False
