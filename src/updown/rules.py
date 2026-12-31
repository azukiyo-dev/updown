"""The rules of the Up or Down markets that a simulation has to respect."""

ASSETS = {
    "btc": "Bitcoin",
    "eth": "Ethereum",
    "sol": "Solana",
    "xrp": "XRP",
    "doge": "Dogecoin",
    "bnb": "BNB",
    "hype": "Hyperliquid",
}
MINUTES = (5, 15)

# The result compares two averages of 60 prices: the one at the end of the market
# and the one at its start, called the price to beat. An average published at time t
# covers the seconds t - 62 to t - 3.
AVERAGE = 60
AVERAGE_LAG = 3

FEE = 0.07
SMALLEST_ORDER = 1.0  # dollars
ORDER_DELAY = 0.2  # seconds between a decision and its execution
CHAIN_DELAY = 5.0  # seconds to turn a dollar into one Up and one Down, or back


def fee(price: float, shares: float = 1.0) -> float:
    """What the buyer or the seller of an immediate order pays."""
    return round(FEE * price * (1 - price) * shares, 5)


def slug(asset: str, minutes: int, start: int) -> str:
    return f"{asset}-updown-{minutes}m-{start}"


def current_start(minutes: int, now: float) -> int:
    length = minutes * 60
    return int(now) // length * length


def other(side: str) -> str:
    return "down" if side == "up" else "up"
