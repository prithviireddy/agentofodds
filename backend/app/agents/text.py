"""Trimming helpers for cosmetic output limits (length and count).

Over-long text and over-long lists are trimmed rather than failed. Correctness rules stay strict
in the agents that call these helpers.
"""
import re

ELLIPSIS = "…"
_WHITESPACE = re.compile(r"\s")


def trim(text: str, limit: int) -> str:
    """Return text unchanged when it fits; otherwise cut at a word boundary and append an ellipsis.

    The result is never longer than limit.
    """
    if len(text) <= limit:
        return text
    room = limit - len(ELLIPSIS)
    if room <= 0:
        return ELLIPSIS[:limit]
    head = text[:room]
    if not text[room].isspace():
        breaks = list(_WHITESPACE.finditer(head))
        if breaks:
            head = head[:breaks[-1].start()]
    head = head.rstrip() or text[:room].rstrip() or text[:room]
    return head + ELLIPSIS


def first(items: list, n: int) -> list:
    """Keep the first n items of a list."""
    return list(items[:n])
