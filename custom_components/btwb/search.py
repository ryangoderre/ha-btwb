"""Search the stored workout history (for the sidebar panel).

Plain Python (no Home Assistant imports) so it can be unit tested.

Searches workout name, description and notes. Every word of the query must
appear (in any order, case and accents ignored), so "back squat" finds
"Back Squat : 5-5-5" and notes mentioning both words.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any
import unicodedata


def normalize(text: str) -> str:
    """Lower case without accents: "Crème" -> "creme"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def search_text(result: dict[str, Any]) -> str:
    """What a result is searched by."""
    return normalize(
        "\n".join(result.get(k) or "" for k in ("workout", "description", "notes"))
    )


def search(
    results: Iterable[dict[str, Any]],
    texts: dict[str, str],
    query: str = "",
    start: str | None = None,
    end: str | None = None,
    rx: bool | None = None,
) -> list[dict[str, Any]]:
    """Matching results, newest first.

    ``texts`` maps session ID -> search_text(result) (cached by the store).
    ``start`` / ``end`` are ISO dates, both inclusive. ``rx`` True keeps
    Rx'd results, False scaled ones, None both.
    """
    words = normalize(query).split()
    hits = [
        r
        for r in results
        if (not start or r["date"] >= start)
        and (not end or r["date"] <= end)
        and (rx is None or r.get("rx") is rx)
        and all(w in texts.get(r["id"], "") for w in words)
    ]
    # Same day: the later-logged session first (session IDs grow over time).
    hits.sort(key=lambda r: (r["date"], int(r["id"])), reverse=True)
    return hits
