"""One rating scale for the whole app: Chess.com rapid.

Lichess numbers run much higher, above all for newer players. The table is from
https://chessgoals.com/rating-comparison/ (July 2026), which compares people who play
on both sites. It lists both against Chess.com blitz; the two columns are joined here.
"""

from bisect import bisect_left

# Lichess rating -> Chess.com rapid rating, by Lichess speed.
RAPID = (
    (1290, 815), (1360, 905), (1425, 995), (1490, 1085), (1555, 1170), (1615, 1255),
    (1680, 1340), (1740, 1420), (1795, 1500), (1850, 1580), (1905, 1655), (1960, 1730),
    (2015, 1800), (2065, 1870), (2115, 1935), (2165, 1995), (2215, 2055), (2260, 2110),
    (2310, 2165), (2355, 2215), (2400, 2260),
)  # fmt: skip
BLITZ = (
    (1090, 815), (1160, 905), (1225, 995), (1290, 1085), (1360, 1170), (1425, 1255),
    (1490, 1340), (1555, 1420), (1620, 1500), (1685, 1580), (1755, 1655), (1820, 1730),
    (1885, 1800), (1950, 1870), (2015, 1935), (2080, 1995), (2145, 2055), (2210, 2110),
    (2275, 2165), (2340, 2215), (2410, 2260),
)  # fmt: skip
LOWEST = 100


def from_lichess(rating: float, speed: str) -> float:
    """A Lichess rating on our scale. Beyond the table, the nearest slope carries on.

    Bullet uses the blitz column and classical the rapid one, which is approximate.
    """
    table = BLITZ if speed in ("bullet", "blitz") else RAPID
    at = min(max(1, bisect_left(table, (rating, 0))), len(table) - 1)
    (x0, y0), (x1, y1) = table[at - 1], table[at]
    return max(LOWEST, y0 + (rating - x0) * (y1 - y0) / (x1 - x0))


def to_lichess(rating: float) -> float:
    """The other way round, for Lichess rapid. Puzzle ratings sit close to that scale."""
    at = min(max(1, bisect_left([y for _, y in RAPID], rating)), len(RAPID) - 1)
    (x0, y0), (x1, y1) = RAPID[at - 1], RAPID[at]
    return x0 + (rating - y0) * (x1 - x0) / (y1 - y0)
