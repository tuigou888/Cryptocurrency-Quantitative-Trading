"""Translate exchange errors into actionable Chinese messages."""


class OrderPlacementUncertain(Exception):
    """Raised when an order submission timed out and its state is unknown.

    The caller must reconcile by client order id before retrying; blindly
    retrying a placement can create a duplicate order.
    """

    def __init__(self, message: str, client_order_id: str = ""):
        super().__init__(message)
        self.client_order_id = client_order_id

ERROR_HINTS = {
    "50123": (
        "OKX API Key 没有该币种的交易权限（50123）。请在 OKX「模拟盘 → API」中编辑该 Key，"
        "在交易币种/Crypto 列表中勾选要交易的币种（如 BTC、ETH，或选择全部），"
        "或重新创建包含该币种的模拟盘 API Key，然后在项目里更新配置。"
    ),
    "50120": "OKX API Key 权限不足（50120），请检查是否勾选「交易」权限。",
    "50101": "API Key 与当前环境不匹配（50101）：模拟盘 Key 只能配合沙盒模式使用，实盘 Key 只能配合实盘模式使用。",
    "50113": "OKX API 签名无效（50113），请检查 Secret 是否正确。",
    "50114": "OKX API 鉴权失败（50114），请检查 API Key 与 Passphrase 是否正确。",
    "51010": (
        "OKX 当前账户模式不支持该请求（51010）。合约交易需要账户为合约模式（acctLv=2）"
        "并使用单向持仓（net_mode）。"
    ),
}

ERROR_MARKERS = {
    "50123": "trading permission for the Crypto",
}


def describe_exchange_error(error) -> str:
    """Return a user-facing message for known exchange errors.

    Matches both the numeric OKX code and a textual marker so the hint is
    shown even when ccxt wraps the error in a different exception class.
    """
    raw = str(error)
    for code, hint in ERROR_HINTS.items():
        marker = ERROR_MARKERS.get(code)
        if code in raw or (marker and marker in raw):
            return f"{hint}（原始错误：{raw}）"
    return raw
