"""
tools/news.py — top headlines from Google News RSS (free, no API key),
with DuckDuckGo News as the fallback.
"""

import logging
import xml.etree.ElementTree as ET
from typing import Annotated, Literal

import requests

import config
from core.tools import tool
from tools.search import format_results, news_search

log = logging.getLogger(__name__)

Category = Literal["general", "world", "nation", "business", "technology",
                   "entertainment", "sports", "science", "health"]


def _google_news(category: str, country: str, max_articles: int) -> list[dict]:
    cc = country.upper()
    section = "" if category == "general" else f"/headlines/section/topic/{category.upper()}"
    url = f"https://news.google.com/rss{section}?hl=en-{cc}&gl={cc}&ceid={cc}:en"
    response = requests.get(url, timeout=5)
    response.raise_for_status()

    articles = []
    for item in ET.fromstring(response.content).findall("./channel/item")[:max_articles]:
        source = item.findtext("source") or ""
        title = item.findtext("title") or ""
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        articles.append({"title": title, "body": "", "source": source, "url": item.findtext("link") or ""})
    return articles


def fetch_headlines(category: str = "general", country: str = config.NEWS_COUNTRY, max_articles: int = 5) -> list[dict]:
    """Headlines as [{title, body, source, url}]."""
    try:
        if articles := _google_news(category, country, max_articles):
            return articles
    except (requests.RequestException, ET.ParseError) as e:
        log.warning(f"⚠️  Google News unavailable ({e}); using DuckDuckGo")
    topic = "" if category == "general" else f"{category} "
    return news_search(f"latest {topic}news {country.upper()}", max_results=max_articles, timelimit="d")


@tool("Get the latest top news headlines, optionally for a category or country.")
def get_top_headlines(
    category: Annotated[Category, "News category."] = "general",
    country: Annotated[str, f"Two-letter country code. Default '{config.NEWS_COUNTRY}'."] = config.NEWS_COUNTRY,
    max_articles: Annotated[int, "Number of headlines, 1-10."] = 5,
) -> str:
    articles = fetch_headlines(category, country.lower().strip()[:2], max(1, min(max_articles, 10)))
    if not articles:
        return "No headlines found right now."
    return format_results(articles, f"Top {category} headlines:")
