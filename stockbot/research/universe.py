"""Candidate universe and pair generation.

Start small and economically sensible: pairs trading works best between
instruments with a shared driver (same sector/industry, or an ETF and a close
substitute). Brute-forcing all O(n^2) pairs of a huge universe invites spurious
cointegration, so we group by theme and only test within-group pairs.
"""

from __future__ import annotations

from itertools import combinations

# Themed groups of liquid, economically related US equities/ETFs. Pairs are
# only formed within a group. Extend or replace with your own research universe.
UNIVERSE_GROUPS: dict[str, list[str]] = {
    "mega_tech": ["AAPL", "MSFT", "GOOGL", "AMZN", "META"],
    "semis": ["NVDA", "AMD", "INTC", "AVGO", "QCOM"],
    "banks": ["JPM", "BAC", "WFC", "C", "GS"],
    "energy": ["XOM", "CVX", "COP", "SLB", "EOG"],
    "etf_broad": ["SPY", "IVV", "VOO", "QQQ", "DIA"],
    "etf_sector": ["XLK", "XLF", "XLE", "XLV", "XLY"],
    "auto": ["GM", "F", "TSLA"],
    "retail": ["WMT", "TGT", "COST", "HD", "LOW"],
}


def all_symbols() -> list[str]:
    seen: list[str] = []
    for group in UNIVERSE_GROUPS.values():
        for sym in group:
            if sym not in seen:
                seen.append(sym)
    return seen


def candidate_pairs() -> list[tuple[str, str]]:
    """Within-group symbol pairs to test for cointegration."""
    pairs: list[tuple[str, str]] = []
    for group in UNIVERSE_GROUPS.values():
        pairs.extend(combinations(group, 2))
    return pairs
