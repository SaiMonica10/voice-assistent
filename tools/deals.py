"""
tools/deals.py — best current prices/offers, via web search (no scraping, no paid API).
"""

from typing import Annotated

from core.tools import tool
from tools.search import format_results, text_search

DEAL_QUERIES = [
    "{query} best deals discount site:amazon.in",
    "{query} best price offer site:flipkart.com",
    "{query} lowest price India today",
]


@tool("Find current deals, discounts, or the best price online for a product.")
def find_deals(query: Annotated[str, "Product to find deals on, e.g. 'wireless earbuds'."]) -> str:
    results, errors = [], 0
    for template in DEAL_QUERIES:
        try:
            results.extend(text_search(template.format(query=query), max_results=2))
        except Exception:
            errors += 1
    if not results:
        return "Deal search failed — no internet?" if errors == len(DEAL_QUERIES) else f"No deals found for '{query}'."
    return format_results(results, f"Deals found for '{query}':")
