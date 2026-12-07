"""tools/search.py — web and news search via DuckDuckGo (free, no API key)."""

from typing import Annotated

from core.tools import tool


def _ddg(kind: str, query: str, max_results: int, **options) -> list[dict]:
    """DuckDuckGo is free but flaky: retry once, and treat "no results" as an empty list."""
    from ddgs import DDGS
    for attempt in range(2):
        try:
            with DDGS() as ddgs:
                return list(getattr(ddgs, kind)(query, max_results=max_results, **options))
        except Exception as e:
            if "no results" in str(e).lower():
                if attempt == 0:
                    continue
                return []
            if attempt == 1:
                raise
    return []


def text_search(query: str, max_results: int = 3) -> list[dict]:
    """Raw web results: [{title, body, href}]. Raises on network errors."""
    return _ddg("text", query, max_results)


def news_search(query: str, max_results: int = 5, timelimit: str | None = None) -> list[dict]:
    """Raw news results: [{title, body, source, url, date}]. timelimit: 'd', 'w' or 'm'."""
    return _ddg("news", query, max_results, **({"timelimit": timelimit} if timelimit else {}))


def format_results(results: list[dict], heading: str) -> str:
    lines = [heading]
    for i, r in enumerate(results, 1):
        source = r.get("source") or r.get("href") or r.get("url") or ""
        body = f" — {r['body']}" if r.get("body") else ""
        lines.append(f"{i}. {r.get('title', 'No title')}{body} ({source})")
    return "\n".join(lines)


@tool("Search the web for facts, how-tos, or anything that needs up-to-date or specific information.")
def web_search(
    query: Annotated[str, "The search query."],
    max_results: Annotated[int, "Number of results, 1-5."] = 3,
) -> str:
    results = text_search(query, max(1, min(max_results, 5)))
    if not results:
        return f"No results found for '{query}'."
    return format_results(results, f"Web results for '{query}':")


@tool("Search recent news articles about a specific topic, person, or event.")
def search_news(
    query: Annotated[str, "News topic to search for."],
    max_results: Annotated[int, "Number of articles, 1-10."] = 5,
) -> str:
    results = news_search(query, max(1, min(max_results, 10)))
    if not results:
        return f"No news found for '{query}'."
    return format_results(results, f"Latest news about '{query}':")
